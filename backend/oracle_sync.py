"""Strict read-only Oracle 11g -> DuckDB ERP synchronization engine & scheduler."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any
import uuid

from dotenv import dotenv_values
import pandas as pd

from database.schema import (
    BRANCH_HRBL,
    DEFAULT_DB_PATH,
    PROJECT_ROOT,
    duckdb_connection,
    initialize_database,
    make_physical_table,
    quote_table_ref,
)

BRIDGE_JAVA_PATH = Path(__file__).resolve().parent / "oracle_bridge" / "OracleReadExporter.java"
DEFAULT_BRIDGE_CACHE_DIR = Path(__file__).resolve().parent / "oracle_bridge" / "classes"


def _exec(conn: Any, sql: str, params: list[Any] | None = None) -> list[tuple[Any, ...]]:
    """Execute SQL and drain result cursor so DuckDB 2.x never leaves an active cursor before register()."""
    cur = conn.execute(sql, params) if params is not None else conn.execute(sql)
    try:
        return cur.fetchall()
    except Exception:
        return []

_SAFE_IDENT_RE = re.compile(r"^[A-Za-z0-9_]+$")
_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|GRANT|REVOKE|EXEC|EXECUTE|CALL|BEGIN|DECLARE)\b",
    re.IGNORECASE,
)


def _load_env_mapping() -> dict[str, str]:
    env_file = PROJECT_ROOT / ".env"
    merged: dict[str, str] = {}
    if env_file.exists():
        for k, v in dotenv_values(env_file).items():
            if v is not None:
                merged[str(k)] = str(v)
    for k, v in os.environ.items():
        if v is not None and str(k).startswith("ORACLE_ERP_"):
            merged[str(k)] = str(v)
    return merged


def _validate_read_only_oracle_sql(sql: str) -> str:
    clean = str(sql or "").strip()
    if not clean:
        raise ValueError("Oracle SQL query cannot be empty.")
    stripped = re.sub(r"'(?:''|[^'])*'", "''", clean)
    upper = stripped.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only SELECT/WITH read-only Oracle queries are permitted.")
    m = _FORBIDDEN_SQL_RE.search(upper)
    if m:
        raise ValueError(f"Forbidden write/DDL keyword '{m.group(1)}' in Oracle query.")
    return clean


def find_java_toolchain() -> tuple[Path, Path, Path]:
    """Locate JDK javac/java executables and Oracle JDBC driver jar."""
    local_app = Path(os.environ.get("LOCALAPPDATA") or "")
    candidate_bins: list[Path] = []
    for env_key in ("ORACLE_JAVA_HOME", "JAVA_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidate_bins.append(Path(val) / "bin")

    which_java = shutil.which("java")
    if which_java:
        candidate_bins.append(Path(which_java).resolve().parent)

    if local_app:
        candidate_bins.extend(
            [
                local_app / "Android" / "jdk-21" / "bin",
                local_app / "Android" / "Studio" / "jbr" / "bin",
            ]
        )

    javac_path: Path | None = None
    java_path: Path | None = None
    for bdir in candidate_bins:
        jc = bdir / ("javac.exe" if os.name == "nt" else "javac")
        jv = bdir / ("java.exe" if os.name == "nt" else "java")
        if jc.exists() and jv.exists():
            javac_path = jc
            java_path = jv
            break

    if not javac_path or not java_path:
        raise RuntimeError(
            "Java JDK (javac/java) not found. Configure JAVA_HOME or ORACLE_JAVA_HOME."
        )

    jar_candidates: list[Path] = []
    env_jar = os.environ.get("ORACLE_JDBC_JAR", "").strip()
    if env_jar:
        jar_candidates.append(Path(env_jar))
    jar_candidates.extend(
        [
            Path(r"C:\oracle\product\10.2.0\db_1\jdbc\lib\ojdbc14.jar"),
            Path(r"C:\oracle\product\10.2.0\db_1\jdbc\lib\ojdbc6.jar"),
            Path(r"C:\oracle\product\10.2.0\db_1\jdbc\lib\ojdbc8.jar"),
        ]
    )
    jdbc_jar = next((p for p in jar_candidates if p.exists()), None)
    if not jdbc_jar:
        oracle_root = Path(r"C:\oracle")
        if oracle_root.exists():
            matches = sorted(oracle_root.rglob("ojdbc*.jar"))
            if matches:
                jdbc_jar = matches[0]

    if not jdbc_jar:
        raise RuntimeError("Oracle JDBC jar (ojdbc14.jar) not found on this machine.")

    return javac_path, java_path, jdbc_jar


@dataclass(frozen=True)
class OracleSyncConfig:
    host: str
    port: str
    service_name: str
    user: str
    password: str
    schema: str = "TESTHRBL"
    unitcode: str = "UC2"
    branch: str = BRANCH_HRBL
    auto_sync_enabled: bool = True
    interval_minutes: int = 15

    @classmethod
    def from_env(cls) -> "OracleSyncConfig":
        env = _load_env_mapping()
        host = env.get("ORACLE_ERP_HOST", "").strip()
        port = env.get("ORACLE_ERP_PORT", "1524").strip() or "1524"
        service = env.get("ORACLE_ERP_SERVICE_NAME", "ORCL").strip() or "ORCL"
        user = env.get("ORACLE_ERP_USER", "").strip()
        password = env.get("ORACLE_ERP_PASSWORD", "")
        schema = (env.get("ORACLE_ERP_SCHEMA", "TESTHRBL").strip() or "TESTHRBL").upper()
        unitcode = (env.get("ORACLE_ERP_UNITCODE", "UC2").strip() or "UC2").upper()

        if not _SAFE_IDENT_RE.fullmatch(schema):
            schema = "TESTHRBL"
        if not _SAFE_IDENT_RE.fullmatch(unitcode):
            unitcode = "UC2"

        raw_auto = env.get("ORACLE_ERP_AUTO_SYNC", "true").strip().lower()
        auto_enabled = raw_auto not in {"0", "false", "no", "off"}

        try:
            interval = int(env.get("ORACLE_ERP_SYNC_INTERVAL_MINUTES", "15").strip() or "15")
        except ValueError:
            interval = 15
        interval = max(1, min(interval, 1440))

        return cls(
            host=host,
            port=port,
            service_name=service,
            user=user,
            password=password,
            schema=schema,
            unitcode=unitcode,
            branch=BRANCH_HRBL,
            auto_sync_enabled=auto_enabled,
            interval_minutes=interval,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.host and self.user and self.password)

    def public_summary(self) -> dict[str, Any]:
        return {
            "configured": self.is_configured,
            "host": self.host,
            "port": self.port,
            "service_name": self.service_name,
            "user": self.user,
            "password_configured": bool(self.password),
            "source_schema": self.schema,
            "source_unitcode": self.unitcode,
            "target_branch": self.branch,
            "read_only": True,
        }


@dataclass(frozen=True)
class OracleDatasetSpec:
    table_name: str
    department: str
    source_label: str
    sql: str
    columns: tuple[tuple[str, str], ...]


def build_hrbl_dataset_specs(schema: str = "TESTHRBL", unitcode: str = "UC2") -> list[OracleDatasetSpec]:
    """Return strictly read-only Sales & Purchase SQL specs for TESTHRBL HRBL (UC2)."""
    if not _SAFE_IDENT_RE.fullmatch(schema) or not _SAFE_IDENT_RE.fullmatch(unitcode):
        raise ValueError("Invalid Oracle schema or unitcode identifier.")

    sales_sql = _validate_read_only_oracle_sql(
        f"""
        SELECT
            ROWIDTOCHAR(it.ROWID) AS "_row_key",
            i.INVOICECODE AS invoicecode,
            i.UNITCODE AS unitcode,
            u.UNITNAME AS unitname,
            i.FYCODE AS fycode,
            TO_CHAR(i.INVOICEDATE, 'YYYY-MM-DD') AS invoicedate,
            i.INV_NO AS inv_no,
            i.INV_TYPE AS inv_type,
            i.PARTYCODE AS partycode,
            p.PARTYNAME AS partyname,
            it.ITEMCODE AS itemcode,
            itm.ITEMNAME AS itemname,
            ityp.ITEMTYPE AS itemtype,
            i.AG_PO AS ag_po,
            i.CRDAYS AS crdays,
            NVL(it.QUANTITY, 0) AS quantity,
            NVL(it.IRATE, NVL(it.JWRATE, 0)) AS rate,
            it.JWRATE AS jwrate,
            NVL(it.AMOUNT, 0) AS amount,
            NVL(it.CGST_AMT, 0) AS cgst_amt,
            NVL(it.SGST_AMT, 0) AS sgst_amt,
            NVL(it.IGST_AMT, 0) AS igst_amt,
            NVL(i.SUBTOTAL, 0) AS subtotal,
            NVL(i.GRANDTOTALRUPEE, 0) AS grandtotalrupee
        FROM {schema}.INVOICE i
        JOIN {schema}.INVOICEITEMS it ON i.INVOICECODE = it.INVOICECODE
        LEFT JOIN {schema}.UNITMST u ON i.UNITCODE = u.UNITCODE
        LEFT JOIN {schema}.PARTYMST p ON i.PARTYCODE = p.PARTYCODE
        LEFT JOIN {schema}.ITEMMST itm ON it.ITEMCODE = itm.ITEMCODE
        LEFT JOIN {schema}.ITEMTYPEMST ityp ON itm.ITEMTYPECODE = ityp.ITEMTYPECODE
        WHERE i.UNITCODE = '{unitcode}'
          AND i.CANCELDATE IS NULL
        """
    )

    purchase_sql = _validate_read_only_oracle_sql(
        f"""
        SELECT
            ROWIDTOCHAR(mi.ROWID) AS "_row_key",
            m.MRNCODE AS mrncode,
            m.UNITCODE AS unitcode,
            u.UNITNAME AS unitname,
            m.FYCODE AS fycode,
            TO_CHAR(m.MRNDATE, 'YYYY-MM-DD') AS mrndate,
            m.CHALLANNO AS challanno,
            CASE
                WHEN UPPER(NVL(m.BILLTYPE, '')) = '57F4' THEN 'Job Work (I)'
                ELSE NVL(m.BILLTYPE, 'BILL')
            END AS trans_type,
            m.BILLTYPE AS billtype,
            m.MRNTYPE AS mrntype,
            m.PARTYCODE AS partycode,
            p.PARTYNAME AS partyname,
            mi.ITEMCODE AS itemcode,
            itm.ITEMNAME AS itemname,
            ityp.ITEMTYPE AS itemtype,
            NVL(mi.BILLQTY, 0) AS billqty,
            NVL(mi.QTYRECEIVED, 0) AS qtyreceived,
            NVL(mi.BILLRATE, NVL(mi.CLEAREDRATE, 0)) AS billrate,
            NVL(mi.BILLAMOUNT, NVL(mi.CLEAREDAMOUNT, 0)) AS value,
            NVL(mi.BILL_CGST_AMT, NVL(mi.CLEAR_CGST_AMT, 0)) AS cgst_amt,
            NVL(mi.BILL_SGST_AMT, NVL(mi.CLEAR_SGST_AMT, 0)) AS sgst_amt,
            NVL(mi.BILL_IGST_AMT, NVL(mi.CLEAR_IGST_AMT, 0)) AS igst_amt
        FROM {schema}.MATERIALRECEIPTNOTE m
        JOIN {schema}.MRNITEMS mi ON m.MRNCODE = mi.MRNCODE
        LEFT JOIN {schema}.UNITMST u ON m.UNITCODE = u.UNITCODE
        LEFT JOIN {schema}.PARTYMST p ON m.PARTYCODE = p.PARTYCODE
        LEFT JOIN {schema}.ITEMMST itm ON mi.ITEMCODE = itm.ITEMCODE
        LEFT JOIN {schema}.ITEMTYPEMST ityp ON itm.ITEMTYPECODE = ityp.ITEMTYPECODE
        WHERE m.UNITCODE = '{unitcode}'
        """
    )

    return [
        OracleDatasetSpec(
            table_name="hrbl_sales",
            department="Sales & Dispatch",
            source_label=f"Oracle {schema}.INVOICE ({unitcode})",
            sql=sales_sql,
            columns=(
                ("_row_key", "VARCHAR"),
                ("invoicecode", "VARCHAR"),
                ("unitcode", "VARCHAR"),
                ("unitname", "VARCHAR"),
                ("fycode", "VARCHAR"),
                ("invoicedate", "DATE"),
                ("inv_no", "VARCHAR"),
                ("inv_type", "VARCHAR"),
                ("partycode", "VARCHAR"),
                ("partyname", "VARCHAR"),
                ("itemcode", "VARCHAR"),
                ("itemname", "VARCHAR"),
                ("itemtype", "VARCHAR"),
                ("ag_po", "VARCHAR"),
                ("crdays", "DOUBLE"),
                ("quantity", "DOUBLE"),
                ("rate", "DOUBLE"),
                ("jwrate", "DOUBLE"),
                ("amount", "DOUBLE"),
                ("cgst_amt", "DOUBLE"),
                ("sgst_amt", "DOUBLE"),
                ("igst_amt", "DOUBLE"),
                ("subtotal", "DOUBLE"),
                ("grandtotalrupee", "DOUBLE"),
            ),
        ),
        OracleDatasetSpec(
            table_name="hrbl_purchase",
            department="Purchase Orders",
            source_label=f"Oracle {schema}.MATERIALRECEIPTNOTE ({unitcode})",
            sql=purchase_sql,
            columns=(
                ("_row_key", "VARCHAR"),
                ("mrncode", "VARCHAR"),
                ("unitcode", "VARCHAR"),
                ("unitname", "VARCHAR"),
                ("fycode", "VARCHAR"),
                ("mrndate", "DATE"),
                ("challanno", "VARCHAR"),
                ("trans_type", "VARCHAR"),
                ("billtype", "VARCHAR"),
                ("mrntype", "VARCHAR"),
                ("partycode", "VARCHAR"),
                ("partyname", "VARCHAR"),
                ("itemcode", "VARCHAR"),
                ("itemname", "VARCHAR"),
                ("itemtype", "VARCHAR"),
                ("billqty", "DOUBLE"),
                ("qtyreceived", "DOUBLE"),
                ("billrate", "DOUBLE"),
                ("value", "DOUBLE"),
                ("cgst_amt", "DOUBLE"),
                ("sgst_amt", "DOUBLE"),
                ("igst_amt", "DOUBLE"),
            ),
        ),
    ]


class OracleSyncService:
    """Coordinates read-only Oracle extraction, DuckDB atomic refresh, and auto-refresh scheduling."""

    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        bridge_cache_dir: Path = DEFAULT_BRIDGE_CACHE_DIR,
    ) -> None:
        self.db_path = Path(db_path)
        self.bridge_cache_dir = Path(bridge_cache_dir)
        initialize_database(self.db_path)
        self._ensure_meta_table()

        cfg = OracleSyncConfig.from_env()
        self._sync_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._auto_refresh_enabled: bool = cfg.auto_sync_enabled and cfg.is_configured
        self._interval_minutes: int = cfg.interval_minutes
        self._syncing: bool = False
        self._next_sync_at: datetime | None = None
        self._last_sync_summary: dict[str, Any] | None = self._load_latest_run()

    def _ensure_meta_table(self) -> None:
        with duckdb_connection(self.db_path, read_only=False) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS oracle_sync_runs (
                    run_id            VARCHAR PRIMARY KEY,
                    branch            VARCHAR NOT NULL,
                    source_schema     VARCHAR NOT NULL,
                    source_unitcode   VARCHAR NOT NULL,
                    trigger_type      VARCHAR NOT NULL,
                    triggered_by      VARCHAR NOT NULL,
                    status            VARCHAR NOT NULL,
                    tables_json       VARCHAR,
                    total_rows        INTEGER NOT NULL DEFAULT 0,
                    duration_ms       INTEGER NOT NULL DEFAULT 0,
                    error_message     VARCHAR,
                    started_at        TIMESTAMP NOT NULL,
                    completed_at      TIMESTAMP
                );
                """
            )

    def _load_latest_run(self) -> dict[str, Any] | None:
        try:
            with duckdb_connection(self.db_path, read_only=True) as conn:
                row = conn.execute(
                    """
                    SELECT run_id, branch, source_schema, source_unitcode, trigger_type,
                           triggered_by, status, tables_json, total_rows, duration_ms,
                           error_message, started_at, completed_at
                    FROM oracle_sync_runs
                    ORDER BY started_at DESC
                    LIMIT 1;
                    """
                ).fetchone()
                if not row:
                    return None
                return {
                    "run_id": row[0],
                    "branch": row[1],
                    "source_schema": row[2],
                    "source_unitcode": row[3],
                    "trigger_type": row[4],
                    "triggered_by": row[5],
                    "status": row[6],
                    "tables": json.loads(row[7]) if row[7] else [],
                    "total_rows": int(row[8] or 0),
                    "duration_ms": int(row[9] or 0),
                    "error_message": row[10],
                    "started_at": row[11].isoformat() if isinstance(row[11], datetime) else str(row[11]),
                    "completed_at": row[12].isoformat() if isinstance(row[12], datetime) else (str(row[12]) if row[12] else None),
                }
        except Exception:
            return None

    def _ensure_bridge_compiled(self) -> tuple[Path, Path, Path]:
        javac_path, java_path, jdbc_jar = find_java_toolchain()
        self.bridge_cache_dir.mkdir(parents=True, exist_ok=True)
        class_file = self.bridge_cache_dir / "OracleReadExporter.class"
        if not BRIDGE_JAVA_PATH.exists():
            raise FileNotFoundError(f"Java exporter source missing: {BRIDGE_JAVA_PATH}")

        needs_compile = (
            not class_file.exists()
            or BRIDGE_JAVA_PATH.stat().st_mtime > class_file.stat().st_mtime
        )
        if needs_compile:
            proc = subprocess.run(
                [str(javac_path), "-d", str(self.bridge_cache_dir), str(BRIDGE_JAVA_PATH)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"OracleReadExporter compile failed: {proc.stderr or proc.stdout}")
        return javac_path, java_path, jdbc_jar

    def _fetch_csv_exports(
        self,
        cfg: OracleSyncConfig,
        specs: list[OracleDatasetSpec],
        out_dir: Path,
    ) -> dict[str, Path]:
        _, java_path, jdbc_jar = self._ensure_bridge_compiled()
        cmd_args: list[str] = []
        csv_paths: dict[str, Path] = {}
        for spec in specs:
            csv_file = out_dir / f"{spec.table_name}.csv"
            csv_paths[spec.table_name] = csv_file
            cmd_args.extend([str(csv_file), _validate_read_only_oracle_sql(spec.sql)])

        child_env = os.environ.copy()
        child_env["ORACLE_ERP_HOST"] = cfg.host
        child_env["ORACLE_ERP_PORT"] = cfg.port
        child_env["ORACLE_ERP_SERVICE_NAME"] = cfg.service_name
        child_env["ORACLE_ERP_USER"] = cfg.user
        child_env["ORACLE_ERP_PASSWORD"] = cfg.password

        cp_sep = ";" if os.name == "nt" else ":"
        classpath = f"{self.bridge_cache_dir}{cp_sep}{jdbc_jar}"
        proc = subprocess.run(
            [str(java_path), "-cp", classpath, "OracleReadExporter", *cmd_args],
            env=child_env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "Oracle JDBC export failed").strip()
            if cfg.password:
                err = err.replace(cfg.password, "***")
            raise RuntimeError(err)

        return csv_paths

    @staticmethod
    def _load_typed_dataframe(csv_path: Path, spec: OracleDatasetSpec) -> pd.DataFrame:
        if not csv_path.exists():
            raise FileNotFoundError(f"Oracle export CSV missing: {csv_path}")

        df = pd.read_csv(csv_path, dtype=str, keep_default_na=True, na_values=["", "NULL", "null"])
        ordered_cols = [col for col, _ in spec.columns]
        for col, col_type in spec.columns:
            if col not in df.columns:
                df[col] = None
            if col_type == "DATE":
                df[col] = pd.to_datetime(df[col], errors="coerce").dt.date
            elif col_type == "DOUBLE":
                df[col] = pd.to_numeric(df[col], errors="coerce")
            else:
                df[col] = df[col].where(df[col].notna(), None)
                df[col] = df[col].map(lambda v: str(v).strip() if v is not None else None)
                df[col] = df[col].replace({"": None})

        df = df[ordered_cols]
        # Defensive dedup if an Oracle dimension table contains duplicate codes
        if "_row_key" in df.columns:
            df = df[df["_row_key"].notna()].drop_duplicates(subset=["_row_key"], keep="first")
        return df.reset_index(drop=True)

    @staticmethod
    def _migrate_legacy_hrbl_artifacts(conn: Any, cfg: OracleSyncConfig) -> None:
        """Retire old partial Oct-2026 Excel dataset so HRBL AI & KPIs reflect full live Oracle data."""
        legacy_tbl = "hrbl_sales_chatbot"
        phys_legacy = make_physical_table(cfg.branch, legacy_tbl)
        reg_hits = _exec(
            conn,
            "SELECT 1 FROM dataset_registry WHERE branch = ? AND table_name = ?;",
            [cfg.branch, legacy_tbl],
        )
        if reg_hits:
            _exec(conn, f"DROP TABLE IF EXISTS {quote_table_ref(phys_legacy)};")
            _exec(
                conn,
                "DELETE FROM dataset_registry WHERE branch = ? AND table_name = ?;",
                [cfg.branch, legacy_tbl],
            )
            _exec(
                conn,
                "UPDATE upload_history SET status = 'DELETED', previous_rows_json = NULL "
                "WHERE branch = ? AND table_name = ? AND status NOT IN ('DELETED', 'ROLLED_BACK');",
                [cfg.branch, legacy_tbl],
            )

        # Update any per-user table restrictions from old hrbl_sales_chatbot to synced HRBL tables
        user_rows = _exec(conn, "SELECT user_id, allowed_tables_json FROM users;")
        for uid, raw_json in user_rows:
            try:
                tbls = json.loads(raw_json) if raw_json else []
            except Exception:
                continue
            if not isinstance(tbls, list):
                continue
            lower_set = {str(t).strip().lower() for t in tbls}
            if f"{cfg.branch}.{legacy_tbl}" in lower_set or legacy_tbl in lower_set:
                new_tbls = [
                    t
                    for t in tbls
                    if str(t).strip().lower() not in {f"{cfg.branch}.{legacy_tbl}", legacy_tbl}
                ]
                for target_t in (f"{cfg.branch}.hrbl_sales", f"{cfg.branch}.hrbl_purchase"):
                    if target_t not in new_tbls:
                        new_tbls.append(target_t)
                _exec(
                    conn,
                    "UPDATE users SET allowed_tables_json = ? WHERE user_id = ?;",
                    [json.dumps(new_tbls), uid],
                )

        # Remap any saved learned_qa_memory referencing legacy hrbl_sales_chatbot -> hrbl_sales
        mem_rows = _exec(
            conn,
            "SELECT memory_id, generated_sql, tables_used FROM learned_qa_memory WHERE branch = ?;",
            [cfg.branch],
        )
        for mid, gen_sql, tbls_used in mem_rows:
            sql_s = str(gen_sql or "")
            tbls_s = str(tbls_used or "")
            if legacy_tbl in sql_s or legacy_tbl in tbls_s:
                new_sql = sql_s.replace(legacy_tbl, "hrbl_sales")
                new_tbls = tbls_s.replace(legacy_tbl, "hrbl_sales")
                _exec(
                    conn,
                    "UPDATE learned_qa_memory SET generated_sql = ?, tables_used = ? WHERE memory_id = ?;",
                    [new_sql, new_tbls, mid],
                )

    def sync_now(
        self,
        *,
        trigger_type: str = "manual",
        triggered_by: str = "admin",
    ) -> dict[str, Any]:
        """Execute a strict read-only Oracle sync for TESTHRBL HRBL (UC2) into DuckDB."""
        cfg = OracleSyncConfig.from_env()
        if not cfg.is_configured:
            raise RuntimeError("Oracle ERP credentials are not configured in .env.")

        if not self._sync_lock.acquire(blocking=False):
            raise RuntimeError("An Oracle ERP sync is already running. Please wait a moment.")

        run_id = f"ora_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        started_at = datetime.now(timezone.utc).replace(tzinfo=None)
        t0 = time.perf_counter()

        with self._state_lock:
            self._syncing = True

        try:
            specs = build_hrbl_dataset_specs(schema=cfg.schema, unitcode=cfg.unitcode)
            with tempfile.TemporaryDirectory(prefix="ora_sync_") as tmpdir:
                csv_map = self._fetch_csv_exports(cfg, specs, Path(tmpdir))
                frames: dict[str, pd.DataFrame] = {
                    spec.table_name: self._load_typed_dataframe(csv_map[spec.table_name], spec)
                    for spec in specs
                }

            now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
            synced_tables: list[dict[str, Any]] = []
            total_rows = 0

            with duckdb_connection(self.db_path, read_only=False) as conn:
                _exec(conn, f"CREATE SCHEMA IF NOT EXISTS {quote_table_ref(cfg.branch)};")
                _exec(conn, "BEGIN TRANSACTION;")
                try:
                    self._migrate_legacy_hrbl_artifacts(conn, cfg)

                    for spec in specs:
                        df = frames[spec.table_name]
                        phys_table = make_physical_table(cfg.branch, spec.table_name)
                        q_table = quote_table_ref(phys_table)
                        batch_id = f"{run_id}_{spec.table_name}"

                        staged = df.copy()
                        staged["_batch_id"] = batch_id
                        staged["_upload_timestamp"] = now_ts

                        conn.register("_ora_staging", staged)
                        _exec(conn, f"DROP TABLE IF EXISTS {q_table};")

                        col_defs = []
                        for col_name, col_type in spec.columns:
                            constraint = " PRIMARY KEY" if col_name == "_row_key" else ""
                            col_defs.append(f'"{col_name}" {col_type}{constraint}')
                        col_defs.append('"_batch_id" VARCHAR NOT NULL')
                        col_defs.append('"_upload_timestamp" TIMESTAMP NOT NULL')
                        _exec(conn, f"CREATE TABLE {q_table} ({', '.join(col_defs)});")

                        ordered_all = [c for c, _ in spec.columns] + ["_batch_id", "_upload_timestamp"]
                        cols_sql = ", ".join(f'"{c}"' for c in ordered_all)
                        _exec(conn, f"INSERT INTO {q_table} ({cols_sql}) SELECT {cols_sql} FROM _ora_staging;")
                        conn.unregister("_ora_staging")

                        # Update dataset_registry with exact schema & latest timestamp
                        schema_rows = _exec(conn, f"DESCRIBE {q_table};")
                        schema_payload = [
                            {
                                "column_name": str(r[0]),
                                "data_type": str(r[1]).upper(),
                                "is_primary_key": str(r[0]) == "_row_key",
                            }
                            for r in schema_rows
                        ]
                        _exec(
                            conn,
                            """
                            INSERT OR REPLACE INTO dataset_registry
                                (branch, table_name, physical_table, department, primary_key_col, column_schema_json, last_updated)
                            VALUES (?, ?, ?, ?, '_row_key', ?, ?);
                            """,
                            [
                                cfg.branch,
                                spec.table_name,
                                phys_table,
                                spec.department,
                                json.dumps(schema_payload),
                                now_ts,
                            ],
                        )

                        # Keep one clean active Oracle batch marker in upload_history (never store huge JSON snapshots)
                        _exec(
                            conn,
                            "UPDATE upload_history SET status = 'SUPERSEDED', previous_rows_json = NULL "
                            "WHERE branch = ? AND table_name = ? AND batch_id LIKE 'ora_%' AND status = 'COMPLETED';",
                            [cfg.branch, spec.table_name],
                        )
                        row_cnt = len(staged)
                        _exec(
                            conn,
                            """
                            INSERT INTO upload_history (
                                batch_id, branch, table_name, department, file_name, primary_key_col,
                                rows_inserted, rows_updated, status, previous_rows_json,
                                uploaded_by, upload_timestamp
                            ) VALUES (?, ?, ?, ?, ?, '_row_key', ?, 0, 'COMPLETED', NULL, ?, ?);
                            """,
                            [
                                batch_id,
                                cfg.branch,
                                spec.table_name,
                                spec.department,
                                spec.source_label,
                                row_cnt,
                                f"oracle:{triggered_by}",
                                now_ts,
                            ],
                        )

                        date_col = next((c for c, t in spec.columns if t == "DATE"), None)
                        date_range = None
                        if date_col and row_cnt > 0:
                            dr_rows = _exec(
                                conn,
                                f'SELECT MIN("{date_col}"), MAX("{date_col}") FROM {q_table};',
                            )
                            if dr_rows and dr_rows[0][0] and dr_rows[0][1]:
                                date_range = f"{str(dr_rows[0][0])[:10]} to {str(dr_rows[0][1])[:10]}"

                        total_rows += row_cnt
                        synced_tables.append(
                            {
                                "table_name": spec.table_name,
                                "department": spec.department,
                                "source": spec.source_label,
                                "rows": row_cnt,
                                "date_range": date_range,
                            }
                        )

                    duration_ms = round((time.perf_counter() - t0) * 1000)
                    _exec(
                        conn,
                        """
                        INSERT INTO oracle_sync_runs (
                            run_id, branch, source_schema, source_unitcode, trigger_type,
                            triggered_by, status, tables_json, total_rows, duration_ms,
                            error_message, started_at, completed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 'SUCCESS', ?, ?, ?, NULL, ?, ?);
                        """,
                        [
                            run_id,
                            cfg.branch,
                            cfg.schema,
                            cfg.unitcode,
                            trigger_type,
                            triggered_by,
                            json.dumps(synced_tables),
                            total_rows,
                            duration_ms,
                            started_at,
                            now_ts,
                        ],
                    )
                    _exec(
                        conn,
                        """
                        INSERT INTO audit_logs (branch, event_type, actor, execution_status, details)
                        VALUES (?, 'ORACLE_SYNC', ?, 'SUCCESS', ?);
                        """,
                        [
                            cfg.branch,
                            triggered_by,
                            json.dumps(
                                {
                                    "run_id": run_id,
                                    "schema": cfg.schema,
                                    "unitcode": cfg.unitcode,
                                    "trigger_type": trigger_type,
                                    "total_rows": total_rows,
                                    "duration_ms": duration_ms,
                                    "tables": synced_tables,
                                }
                            ),
                        ],
                    )
                    _exec(conn, "COMMIT;")
                except Exception:
                    _exec(conn, "ROLLBACK;")
                    raise

            summary = {
                "run_id": run_id,
                "branch": cfg.branch,
                "source_schema": cfg.schema,
                "source_unitcode": cfg.unitcode,
                "trigger_type": trigger_type,
                "triggered_by": triggered_by,
                "status": "SUCCESS",
                "tables": synced_tables,
                "total_rows": total_rows,
                "duration_ms": round((time.perf_counter() - t0) * 1000),
                "error_message": None,
                "started_at": started_at.isoformat(),
                "completed_at": now_ts.isoformat(),
            }
            with self._state_lock:
                self._last_sync_summary = summary
                if self._auto_refresh_enabled:
                    self._next_sync_at = datetime.now(timezone.utc) + timedelta(minutes=self._interval_minutes)
            return summary
        except Exception as exc:
            err_msg = str(exc)
            if cfg.password:
                err_msg = err_msg.replace(cfg.password, "***")
            duration_ms = round((time.perf_counter() - t0) * 1000)
            now_ts = datetime.now(timezone.utc).replace(tzinfo=None)
            try:
                with duckdb_connection(self.db_path, read_only=False) as conn:
                    conn.execute(
                        """
                        INSERT INTO oracle_sync_runs (
                            run_id, branch, source_schema, source_unitcode, trigger_type,
                            triggered_by, status, tables_json, total_rows, duration_ms,
                            error_message, started_at, completed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 'FAILED', '[]', 0, ?, ?, ?, ?);
                        """,
                        [
                            run_id,
                            cfg.branch,
                            cfg.schema,
                            cfg.unitcode,
                            trigger_type,
                            triggered_by,
                            duration_ms,
                            err_msg[:500],
                            started_at,
                            now_ts,
                        ],
                    )
                    conn.execute(
                        """
                        INSERT INTO audit_logs (branch, event_type, actor, execution_status, details)
                        VALUES (?, 'ORACLE_SYNC', ?, 'FAILED', ?);
                        """,
                        [cfg.branch, triggered_by, err_msg[:500]],
                    )
            except Exception:
                pass
            fail_summary = {
                "run_id": run_id,
                "branch": cfg.branch,
                "source_schema": cfg.schema,
                "source_unitcode": cfg.unitcode,
                "trigger_type": trigger_type,
                "triggered_by": triggered_by,
                "status": "FAILED",
                "tables": [],
                "total_rows": 0,
                "duration_ms": duration_ms,
                "error_message": err_msg,
                "started_at": started_at.isoformat(),
                "completed_at": now_ts.isoformat(),
            }
            with self._state_lock:
                self._last_sync_summary = fail_summary
            raise RuntimeError(err_msg) from exc
        finally:
            with self._state_lock:
                self._syncing = False
            self._sync_lock.release()

    def update_schedule(
        self,
        *,
        auto_refresh_enabled: bool | None = None,
        interval_minutes: int | None = None,
    ) -> dict[str, Any]:
        with self._state_lock:
            if interval_minutes is not None:
                self._interval_minutes = max(1, min(int(interval_minutes), 1440))
            if auto_refresh_enabled is not None:
                self._auto_refresh_enabled = bool(auto_refresh_enabled)
            if self._auto_refresh_enabled:
                self._next_sync_at = datetime.now(timezone.utc) + timedelta(minutes=self._interval_minutes)
            else:
                self._next_sync_at = None
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        cfg = OracleSyncConfig.from_env()
        recent_runs: list[dict[str, Any]] = []
        hrbl_tables: list[dict[str, Any]] = []
        try:
            with duckdb_connection(self.db_path, read_only=True) as conn:
                run_rows = conn.execute(
                    """
                    SELECT run_id, trigger_type, triggered_by, status, total_rows, duration_ms,
                           error_message, started_at, completed_at, tables_json
                    FROM oracle_sync_runs
                    ORDER BY started_at DESC
                    LIMIT 8;
                    """
                ).fetchall()
                for r in run_rows:
                    recent_runs.append(
                        {
                            "run_id": r[0],
                            "trigger_type": r[1],
                            "triggered_by": r[2],
                            "status": r[3],
                            "total_rows": int(r[4] or 0),
                            "duration_ms": int(r[5] or 0),
                            "error_message": r[6],
                            "started_at": r[7].isoformat() if isinstance(r[7], datetime) else str(r[7]),
                            "completed_at": r[8].isoformat() if isinstance(r[8], datetime) else (str(r[8]) if r[8] else None),
                            "tables": json.loads(r[9]) if r[9] else [],
                        }
                    )

                reg_rows = conn.execute(
                    """
                    SELECT table_name, physical_table, department, last_updated
                    FROM dataset_registry
                    WHERE branch = ?
                    ORDER BY table_name;
                    """,
                    [cfg.branch],
                ).fetchall()
                for tbl, phys, dept, lu in reg_rows:
                    q_tbl = quote_table_ref(str(phys or make_physical_table(cfg.branch, str(tbl))))
                    cnt = int(conn.execute(f"SELECT COUNT(*) FROM {q_tbl};").fetchone()[0] or 0)
                    hrbl_tables.append(
                        {
                            "table_name": str(tbl),
                            "department": str(dept),
                            "row_count": cnt,
                            "last_updated": lu.isoformat() if isinstance(lu, datetime) else str(lu),
                        }
                    )
        except Exception:
            pass

        with self._state_lock:
            return {
                **cfg.public_summary(),
                "syncing": self._syncing,
                "auto_refresh_enabled": self._auto_refresh_enabled,
                "interval_minutes": self._interval_minutes,
                "next_sync_at": self._next_sync_at.isoformat() if self._next_sync_at else None,
                "last_sync": self._last_sync_summary,
                "recent_runs": recent_runs,
                "hrbl_datasets": hrbl_tables,
            }

    def start_background_scheduler(self, *, run_initial_sync: bool = True) -> None:
        """Start daemon thread that keeps HRBL TESTHRBL data fresh automatically."""
        cfg = OracleSyncConfig.from_env()
        if not cfg.is_configured:
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _worker() -> None:
            if run_initial_sync and not self._stop_event.is_set():
                try:
                    self.sync_now(trigger_type="auto_startup", triggered_by="scheduler")
                except Exception:
                    pass
            while not self._stop_event.is_set():
                with self._state_lock:
                    enabled = self._auto_refresh_enabled
                    interval_min = self._interval_minutes
                    if enabled and self._next_sync_at is None:
                        self._next_sync_at = datetime.now(timezone.utc) + timedelta(minutes=interval_min)
                wait_sec = 5
                if enabled:
                    now_utc = datetime.now(timezone.utc)
                    with self._state_lock:
                        target = self._next_sync_at
                    if target and now_utc >= target:
                        try:
                            self.sync_now(trigger_type="auto_scheduled", triggered_by="scheduler")
                        except Exception:
                            with self._state_lock:
                                self._next_sync_at = datetime.now(timezone.utc) + timedelta(minutes=interval_min)
                self._stop_event.wait(wait_sec)

        self._thread = threading.Thread(target=_worker, name="oracle-erp-auto-sync", daemon=True)
        self._thread.start()

    def stop_background_scheduler(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
