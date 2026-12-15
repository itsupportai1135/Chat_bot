"""Schema-resilient Excel/CSV ingestion, cleaning, incremental upsert, and rollback engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any
import uuid

import duckdb
import pandas as pd

from database.schema import (
    DEFAULT_DB_PATH,
    LEGACY_BRANCH,
    SYSTEM_TABLES,
    VALID_BRANCHES,
    duckdb_connection,
    initialize_database,
    make_physical_table,
    normalize_branch,
    quote_table_ref,
)

RESERVED_META_COLS = {"_batch_id", "_upload_timestamp"}
DATE_COL_HINTS = ("date", "dt", "_on", "_at")
MISSING_STR_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-"}
PK_NAME_HINTS = (
    "id",
    "code",
    "no",
    "num",
    "number",
    "sku",
    "part",
    "item",
    "po",
    "so",
    "invoice",
    "voucher",
    "batch",
    "serial",
    "key",
)


@dataclass
class IngestionResult:
    """Structured summary returned after ingesting an Excel/CSV upload."""

    batch_id: str
    table_name: str
    department: str
    file_name: str
    primary_key_col: str
    rows_total: int
    rows_inserted: int
    rows_updated: int
    added_columns: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "COMPLETED"
    branch: str = LEGACY_BRANCH


@dataclass
class RollbackResult:
    """Structured summary returned after rolling back a batch."""

    batch_id: str
    table_name: str
    rows_deleted: int
    rows_restored: int
    status: str = "ROLLED_BACK"
    branch: str = LEGACY_BRANCH


def sanitize_identifier(name: Any, fallback_prefix: str = "col") -> str:
    """Normalize an arbitrary column or table name into a safe snake_case SQL identifier."""
    raw = str(name or "").strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    if not cleaned:
        cleaned = fallback_prefix
    if cleaned[0].isdigit():
        cleaned = f"{fallback_prefix}_{cleaned}"
    return cleaned


def infer_table_and_department(file_name: str, columns: list[str]) -> tuple[str, str]:
    """Automatically infer clean DuckDB table_name and department from file name & column headers."""
    stem = Path(file_name).stem
    # Strip trailing date/version suffixes like _2026_12_03, _v2, (1), _final
    base_stem = re.sub(r"([_\-\s]+(\d{4}[-_]\d{1,2}[-_]\d{1,2}|\d{6,8}|v\d+|final|copy|new|\(\d+\)))+$", "", stem, flags=re.I)
    clean_tbl = sanitize_identifier(base_stem or stem, fallback_prefix="erp_data")
    if clean_tbl in SYSTEM_TABLES:
        clean_tbl = f"erp_{clean_tbl}"

    combined = f"{stem.lower()} {' '.join(columns).lower()}"
    if any(k in combined for k in ("store", "inventory", "stock", "warehouse", "bin", "opening_stock", "closing_stock")):
        dept = "Store Inventory"
    elif any(k in combined for k in ("purchase", "procurement", "po_", "po_no", "po_number", "vendor", "supplier", "grn")):
        dept = "Purchase Orders"
    elif any(k in combined for k in ("sales", "dispatch", "so_", "so_no", "so_number", "customer", "invoice", "billing", "partycode", "inv_type", "jwrate", "cgst_amt")):
        dept = "Sales & Dispatch"
    elif any(k in combined for k in ("production", "rejection", "scrap", "machine", "shift", "assembly", "defect")):
        dept = "Production"
    else:
        dept = "General ERP"

    return clean_tbl, dept


def _quote_ident(ident: str) -> str:
    """Safely quote a validated SQL identifier for DuckDB."""
    escaped = ident.replace('"', '""')
    return f'"{escaped}"'


def _deduplicate_columns(columns: list[str]) -> tuple[list[str], list[str]]:
    """Sanitize and deduplicate column names, avoiding reserved metadata names."""
    seen: dict[str, int] = {}
    result: list[str] = []
    warnings: list[str] = []

    for idx, col in enumerate(columns):
        base = sanitize_identifier(col, fallback_prefix=f"col_{idx + 1}")
        if base in RESERVED_META_COLS:
            base = f"src{base}"
            warnings.append(f"Renamed reserved column '{col}' to '{base}'.")
        count = seen.get(base, 0) + 1
        seen[base] = count
        final_name = base if count == 1 else f"{base}_{count}"
        if final_name != base:
            warnings.append(f"Deduplicated column '{col}' to '{final_name}'.")
        result.append(final_name)

    return result, warnings


def _detect_header_row(raw_no_header: pd.DataFrame, max_scan: int = 60) -> int | None:
    """Locate the real header row index when top Excel/CSV rows are blank or banners."""
    best_idx: int | None = None
    best_score = -1

    limit = min(len(raw_no_header), max_scan)
    for idx in range(limit):
        vals = raw_no_header.iloc[idx].tolist()
        non_null = 0
        text_labels = 0
        for v in vals:
            if pd.isna(v):
                continue
            s = str(v).strip()
            if not s or s.lower() in MISSING_STR_TOKENS:
                continue
            non_null += 1
            if isinstance(v, str) and not re.fullmatch(r"-?\d+(\.\d+)?", s):
                text_labels += 1
        if non_null < 2:
            continue
        score = text_labels * 2 + non_null
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def _detect_csv_header_line(file_path: Path, max_scan: int = 60) -> int | None:
    """Scan raw CSV lines to find the widest text-rich header row when top lines are ragged."""
    import csv as _csv

    best_idx: int | None = None
    best_score = -1
    with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = _csv.reader(f)
        for idx, row in enumerate(reader):
            if idx >= max_scan:
                break
            non_null = 0
            text_labels = 0
            for cell in row:
                s = cell.strip()
                if not s or s.lower() in MISSING_STR_TOKENS:
                    continue
                non_null += 1
                if not re.fullmatch(r"-?\d+(\.\d+)?", s):
                    text_labels += 1
            if non_null < 2:
                continue
            score = text_labels * 2 + non_null
            if score > best_score:
                best_score = score
                best_idx = idx
    return best_idx


def _read_tabular_file(file_path: Path, sheet_name: str | int = 0) -> pd.DataFrame:
    """Load an .xlsx, .xls, or .csv file into a raw DataFrame, promoting misplaced headers."""
    if not file_path.exists():
        raise FileNotFoundError(f"Upload file not found: {file_path}")

    suffix = file_path.suffix.lower()

    if suffix == ".csv":
        try:
            df = pd.read_csv(file_path, dtype=object)
            cols = list(df.columns)
            unnamed_cnt = sum(
                1 for c in cols if str(c).strip() == "" or str(c).strip().lower().startswith("unnamed:")
            )
            if not cols or (unnamed_cnt / len(cols)) >= 0.5 or len(cols) <= 3:
                hdr_idx = _detect_csv_header_line(file_path)
                if hdr_idx is not None and hdr_idx > 0:
                    df = pd.read_csv(file_path, dtype=object, skiprows=hdr_idx)
            return df
        except pd.errors.ParserError:
            hdr_idx = _detect_csv_header_line(file_path)
            if hdr_idx is not None:
                return pd.read_csv(file_path, dtype=object, skiprows=hdr_idx)
            raise

    def _read_excel_with_header(hdr: int | None) -> pd.DataFrame:
        if suffix in {".xlsx", ".xlsm"}:
            return pd.read_excel(file_path, sheet_name=sheet_name, engine="openpyxl", header=hdr)
        if suffix == ".xls":
            return pd.read_excel(file_path, sheet_name=sheet_name, header=hdr)
        raise ValueError(f"Unsupported file format '{suffix}'. Expected .xlsx, .xls, or .csv.")

    df = _read_excel_with_header(0)
    cols = list(df.columns)
    unnamed_cnt = sum(
        1 for c in cols if str(c).strip() == "" or str(c).strip().lower().startswith("unnamed:")
    )
    if cols and ((unnamed_cnt / len(cols)) >= 0.5 or len(cols) <= 3):
        probe = _read_excel_with_header(None)
        header_idx = _detect_header_row(probe)
        if header_idx is not None and header_idx > 0:
            df = _read_excel_with_header(header_idx)
    return df


def _looks_like_excel_serial_date(series: pd.Series, col_name: str) -> bool:
    """Detect numeric Excel serial dates (e.g., 46323.0) in date-named columns."""
    if not any(hint in col_name for hint in ("date", "dt")):
        return False
    non_null = series.dropna()
    if non_null.empty:
        return False
    nums = pd.to_numeric(non_null, errors="coerce")
    if nums.isna().mean() > 0.2:
        return False
    valid = nums.dropna()
    return bool(not valid.empty and ((valid >= 20000) & (valid <= 70000)).mean() >= 0.8)


def _looks_like_date_series(series: pd.Series, col_name: str) -> bool:
    """Determine whether an object/datetime series represents calendar dates."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return True

    non_null = series.dropna()
    if non_null.empty:
        return False

    sample = non_null.astype(str).str.strip()
    sample = sample[~sample.str.lower().isin(MISSING_STR_TOKENS)]
    if sample.empty:
        return False

    if sample.str.fullmatch(r"-?\d+(\.\d+)?").all():
        return False

    has_date_hint = any(hint in col_name for hint in DATE_COL_HINTS)
    has_sep = sample.str.contains(r"[-/]", regex=True).mean() >= 0.7
    if not (has_date_hint or has_sep):
        return False

    parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    return float(parsed.notna().mean()) >= 0.8


def _clean_dataframe(df_raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Clean raw Excel/CSV data: drop empty rows/unnamed blanks, strip text, standardize dates."""
    warnings: list[str] = []
    df = df_raw.copy()

    unnamed_blank_cols = [
        col
        for col in df.columns
        if str(col).strip().lower().startswith("unnamed:") and df[col].isna().all()
    ]
    if unnamed_blank_cols:
        df = df.drop(columns=unnamed_blank_cols)
        warnings.append(f"Dropped {len(unnamed_blank_cols)} completely blank unnamed column(s).")

    sanitized_cols, col_warnings = _deduplicate_columns(list(df.columns))
    warnings.extend(col_warnings)
    df.columns = sanitized_cols

    for col in df.columns:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            df[col] = df[col].map(
                lambda v: (
                    None
                    if pd.isna(v)
                    else (None if isinstance(v, str) and v.strip().lower() in MISSING_STR_TOKENS else (v.strip() if isinstance(v, str) else v))
                )
            )

    before_rows = len(df)
    df = df.dropna(how="all").reset_index(drop=True)
    dropped_rows = before_rows - len(df)
    if dropped_rows > 0:
        warnings.append(f"Dropped {dropped_rows} completely empty row(s).")

    for col in df.columns:
        series = df[col]
        if series.isna().all():
            warnings.append(f"Column '{col}' contains only blank cells; storing as VARCHAR NULL.")
            df[col] = pd.Series([None] * len(df), dtype=object)
            continue

        if _looks_like_excel_serial_date(series, col):
            num_dt = pd.to_numeric(series, errors="coerce")
            parsed_dt = pd.to_datetime(num_dt, unit="D", origin="1899-12-30", errors="coerce")
            df[col] = parsed_dt.dt.date.where(parsed_dt.notna(), None)
            continue

        if _looks_like_date_series(series, col):
            parsed_dt = pd.to_datetime(series, errors="coerce", format="mixed")
            df[col] = parsed_dt.dt.date.where(parsed_dt.notna(), None)
            continue

        if pd.api.types.is_bool_dtype(series):
            df[col] = series.astype("boolean")
            continue

        if pd.api.types.is_integer_dtype(series):
            df[col] = series.astype("Int64")
            continue

        if pd.api.types.is_float_dtype(series):
            df[col] = series.astype("Float64")
            continue

        non_null_str = series.dropna().astype(str).str.strip()
        if not non_null_str.empty:
            no_commas = non_null_str.str.replace(",", "", regex=False)
            has_leading_zero_code = no_commas.str.fullmatch(r"0\d+").any()
            if not has_leading_zero_code:
                numeric_vals = pd.to_numeric(no_commas, errors="coerce")
                if numeric_vals.notna().all():
                    if (numeric_vals % 1 == 0).all():
                        coerced = pd.to_numeric(
                            series.map(lambda v: str(v).replace(",", "").strip() if pd.notna(v) else None),
                            errors="coerce",
                        )
                        df[col] = coerced.astype("Int64")
                    else:
                        coerced = pd.to_numeric(
                            series.map(lambda v: str(v).replace(",", "").strip() if pd.notna(v) else None),
                            errors="coerce",
                        )
                        df[col] = coerced.astype("Float64")
                    continue

    return df, warnings


def _build_row_key_df(df: pd.DataFrame) -> pd.DataFrame:
    """Attach a deterministic `_row_key` primary key column based on row contents."""
    out_df = df.copy()
    if "_row_key" in out_df.columns:
        out_df = out_df.drop(columns=["_row_key"])

    seen_hashes: dict[str, int] = {}
    row_keys: list[str] = []
    for _, row in out_df.iterrows():
        raw_payload = "|".join("" if pd.isna(v) else str(v).strip() for v in row.tolist())
        base_hash = hashlib.sha1(raw_payload.encode("utf-8")).hexdigest()[:16]
        occ = seen_hashes.get(base_hash, 0) + 1
        seen_hashes[base_hash] = occ
        row_keys.append(base_hash if occ == 1 else f"{base_hash}_{occ}")

    out_df.insert(0, "_row_key", row_keys)
    return out_df


def detect_primary_key(df: pd.DataFrame) -> tuple[str, pd.DataFrame, str | None]:
    """Automatically analyze DataFrame columns to pick a 100% unique non-null Primary Key."""
    n_rows = len(df)
    if n_rows == 0:
        raise ValueError("Cannot detect primary key on an empty dataset.")

    preferred_candidates: list[str] = []
    other_candidates: list[str] = []

    for col in df.columns:
        if col in RESERVED_META_COLS:
            continue
        series = df[col]
        if series.isna().any():
            continue
        if str(series.dtype) == "Float64" or pd.api.types.is_float_dtype(series):
            continue
        str_vals = series.astype(str).str.strip()
        if (str_vals == "").any():
            continue
        if str_vals.nunique(dropna=False) == n_rows:
            tokens = set(col.split("_"))
            if tokens & set(PK_NAME_HINTS) or any(h in col for h in ("code", "id", "number", "sku", "key")):
                preferred_candidates.append(col)
            else:
                other_candidates.append(col)

    if preferred_candidates:
        chosen = preferred_candidates[0]
        return chosen, df, f"Auto-detected primary key column: '{chosen}'."

    if other_candidates:
        chosen = other_candidates[0]
        return chosen, df, f"Auto-detected unique primary key column: '{chosen}'."

    out_df = _build_row_key_df(df)
    return (
        "_row_key",
        out_df,
        "No single 100% unique column found; auto-generated '_row_key' primary key.",
    )


def _infer_duckdb_type(series: pd.Series) -> str:
    """Map a cleaned pandas Series to a DuckDB SQL column type."""
    dtype = series.dtype
    if str(dtype) == "boolean" or pd.api.types.is_bool_dtype(dtype):
        return "BOOLEAN"
    if str(dtype) == "Int64" or pd.api.types.is_integer_dtype(dtype):
        return "BIGINT"
    if str(dtype) == "Float64" or pd.api.types.is_float_dtype(dtype):
        return "DOUBLE"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "DATE"

    non_null = series.dropna()
    if not non_null.empty and all(isinstance(v, date) and not isinstance(v, datetime) for v in non_null):
        return "DATE"
    return "VARCHAR"


def _widen_type(existing_type: str, incoming_type: str) -> str:
    """Choose a compatible wider DuckDB type when schema values evolve."""
    e = existing_type.upper()
    i = incoming_type.upper()
    if e == i:
        return e
    if {e, i} == {"BIGINT", "DOUBLE"} or {e, i} == {"INTEGER", "DOUBLE"}:
        return "DOUBLE"
    return "VARCHAR"


def _json_safe(val: Any) -> Any:
    """Convert Python/pandas/DuckDB values to JSON-serializable primitives."""
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if pd.isna(val) if not isinstance(val, (list, dict, str, bytes)) else False:
        return None
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.isoformat()
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d")
    if hasattr(val, "item"):
        return val.item()
    return val


def _to_staging_dataframe(df: pd.DataFrame, table_cols_types: dict[str, str]) -> pd.DataFrame:
    """Prepare a DataFrame with plain Python/numpy values compatible with DuckDB column types."""
    out = pd.DataFrame(index=df.index)
    for col, sql_type in table_cols_types.items():
        if col not in df.columns:
            out[col] = None
            continue

        s = df[col]
        t = sql_type.upper()
        if t == "DATE":
            out[col] = s.map(
                lambda v: None if v is None or pd.isna(v) else (v.strftime("%Y-%m-%d") if isinstance(v, (date, datetime)) else str(v))
            )
        elif t in {"BIGINT", "INTEGER"}:
            out[col] = pd.to_numeric(s, errors="coerce").astype("Int64")
        elif t == "DOUBLE":
            out[col] = pd.to_numeric(s, errors="coerce").astype("float64")
        elif t == "BOOLEAN":
            out[col] = s.astype("boolean")
        else:
            out[col] = s.map(
                lambda v: None if v is None or pd.isna(v) else (v.strftime("%Y-%m-%d") if isinstance(v, date) and not isinstance(v, datetime) else str(v))
            )
    return out


class ETLEngine:
    """Manages dynamic DuckDB table creation, schema evolution, upsert, and rollback."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        initialize_database(self.db_path)

    def _connect(self):
        return duckdb_connection(self.db_path, read_only=False)

    def _log_audit(
        self,
        conn: duckdb.DuckDBPyConnection,
        event_type: str,
        actor: str,
        status: str,
        details: str,
        branch: str = LEGACY_BRANCH,
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_logs (branch, event_type, actor, execution_status, details)
            VALUES (?, ?, ?, ?, ?);
            """,
            [branch, event_type, actor, status, details],
        )

    def _get_table_columns(self, conn: duckdb.DuckDBPyConnection, physical_table: str) -> dict[str, str]:
        rows = conn.execute(f"DESCRIBE {quote_table_ref(physical_table)};").fetchall()
        return {row[0]: str(row[1]).upper() for row in rows}

    def _table_exists(
        self,
        conn: duckdb.DuckDBPyConnection,
        table_name: str,
        branch: str = LEGACY_BRANCH,
    ) -> bool:
        schema_name = branch if branch in VALID_BRANCHES else "main"
        row = conn.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = ? AND table_name = ?;",
            [schema_name, table_name],
        ).fetchone()
        return bool(row and row[0] > 0)

    def _find_matching_existing_table(
        self,
        conn: duckdb.DuckDBPyConnection,
        incoming_cols: list[str],
        branch: str = LEGACY_BRANCH,
    ) -> tuple[str, str, str] | None:
        """Find an existing registered table within the same branch whose columns strongly match."""
        incoming_set = {c for c in incoming_cols if c not in RESERVED_META_COLS and c != "_row_key"}
        if not incoming_set:
            return None

        rows = conn.execute(
            "SELECT table_name, department, primary_key_col, column_schema_json "
            "FROM dataset_registry WHERE branch = ?;",
            [branch],
        ).fetchall()

        best_match: tuple[float, str, str, str] | None = None
        for tbl, dept, pk_col, schema_json in rows:
            try:
                cols = json.loads(schema_json) if schema_json else []
                existing_set = {
                    c["column_name"]
                    for c in cols
                    if c["column_name"] not in RESERVED_META_COLS and c["column_name"] != "_row_key"
                }
                if not existing_set:
                    continue
                overlap = len(incoming_set & existing_set)
                union = len(incoming_set | existing_set)
                jaccard = overlap / union if union else 0.0
                if jaccard >= 0.65 and (best_match is None or jaccard > best_match[0]):
                    best_match = (jaccard, str(tbl), str(dept), str(pk_col))
            except Exception:
                continue

        if best_match:
            return best_match[1], best_match[2], best_match[3]
        return None

    def _get_registered_meta(
        self,
        conn: duckdb.DuckDBPyConnection,
        table_name: str,
        branch: str = LEGACY_BRANCH,
    ) -> tuple[str | None, str | None]:
        row = conn.execute(
            "SELECT department, primary_key_col FROM dataset_registry WHERE branch = ? AND table_name = ?;",
            [branch, table_name],
        ).fetchone()
        if row:
            return (str(row[0]) if row[0] else None, str(row[1]) if row[1] else None)
        return None, None

    def _update_registry(
        self,
        conn: duckdb.DuckDBPyConnection,
        table_name: str,
        department: str,
        pk_col: str,
        now_ts: datetime,
        branch: str = LEGACY_BRANCH,
    ) -> None:
        phys_table = make_physical_table(branch, table_name)
        cols = self._get_table_columns(conn, phys_table)
        schema_payload = [
            {"column_name": c, "data_type": t, "is_primary_key": c == pk_col}
            for c, t in cols.items()
        ]
        conn.execute(
            """
            INSERT OR REPLACE INTO dataset_registry
                (branch, table_name, physical_table, department, primary_key_col, column_schema_json, last_updated)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            [branch, table_name, phys_table, department, pk_col, json.dumps(schema_payload), now_ts],
        )

    def ingest_file(
        self,
        file_path: str | Path,
        table_name: str | None = None,
        department: str | None = None,
        primary_key_col: str | None = None,
        uploaded_by: str = "admin",
        sheet_name: str | int = 0,
        branch: str | None = None,
    ) -> IngestionResult:
        """Auto-detect table, department, and PK if omitted; clean, evolve schema, and upsert within branch."""
        src_path = Path(file_path)
        raw_df = _read_tabular_file(src_path, sheet_name=sheet_name)
        # Strip timestamp prefix (YYYYMMDD_HHMMSS_) if saved in uploads folder
        clean_display_name = re.sub(r"^\d{8}_\d{6}_", "", src_path.name)
        clean_branch = normalize_branch(branch, allow_legacy=True) if branch is not None else LEGACY_BRANCH
        return self._ingest_raw_dataframe(
            raw_df,
            display_name=clean_display_name,
            table_name=table_name,
            department=department,
            primary_key_col=primary_key_col,
            uploaded_by=uploaded_by,
            sync_mode="upsert",
            audit_event="UPLOAD_INGEST",
            branch=clean_branch,
        )

    def ingest_records(
        self,
        records: list[dict[str, Any]],
        *,
        table_name: str,
        department: str = "auto",
        primary_key_col: str = "auto",
        source_name: str | None = None,
        uploaded_by: str = "erp_api",
        sync_mode: str = "upsert",
        branch: str | None = None,
    ) -> IngestionResult:
        """Clean, evolve schema, and upsert/replace JSON ERP records pushed via REST API within branch."""
        if not isinstance(records, list) or not records:
            raise ValueError("Payload 'records' must contain at least one record object.")
        if not all(isinstance(r, dict) for r in records):
            raise ValueError("Every item in 'records' must be a JSON object.")

        clean_mode = (sync_mode or "upsert").strip().lower()
        if clean_mode not in {"upsert", "replace"}:
            raise ValueError("Invalid sync_mode (expected 'upsert' or 'replace').")

        raw_df = pd.DataFrame(records)
        display_name = (source_name or f"{table_name}_api_sync.json").strip() or "erp_api_sync.json"
        clean_branch = normalize_branch(branch, allow_legacy=True) if branch is not None else LEGACY_BRANCH
        return self._ingest_raw_dataframe(
            raw_df,
            display_name=display_name,
            table_name=table_name,
            department=department,
            primary_key_col=primary_key_col,
            uploaded_by=uploaded_by,
            sync_mode=clean_mode,
            audit_event="API_SYNC_INGEST",
            branch=clean_branch,
        )

    def _ingest_raw_dataframe(
        self,
        raw_df: pd.DataFrame,
        *,
        display_name: str,
        table_name: str | None = None,
        department: str | None = None,
        primary_key_col: str | None = None,
        uploaded_by: str = "admin",
        sync_mode: str = "upsert",
        audit_event: str = "UPLOAD_INGEST",
        branch: str = LEGACY_BRANCH,
    ) -> IngestionResult:
        """Shared ETL pipeline for both file uploads and JSON API pushes, strictly isolated by branch."""
        batch_id = f"batch_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        now_ts = datetime.now(timezone.utc).replace(tzinfo=None)

        cleaned_df, warnings = _clean_dataframe(raw_df)
        clean_display_name = display_name

        if cleaned_df.empty:
            raise ValueError(f"Source '{clean_display_name}' contains no data rows after cleaning.")
        inferred_tbl, inferred_dept = infer_table_and_department(
            clean_display_name, list(cleaned_df.columns)
        )

        raw_tbl_arg = (table_name or "").strip()
        raw_dept_arg = (department or "").strip()
        raw_pk_arg = (primary_key_col or "").strip()

        is_auto_tbl = raw_tbl_arg.lower() in {"", "auto", "none", "null"}
        is_auto_dept = raw_dept_arg.lower() in {"", "auto", "none", "null"}
        is_auto_pk = raw_pk_arg.lower() in {"", "auto", "none", "null"}

        existing_pk: str | None = None
        existing_dept: str | None = None

        with self._connect() as conn:
            if branch in VALID_BRANCHES:
                conn.execute(f"CREATE SCHEMA IF NOT EXISTS {quote_table_ref(branch)};")
            if is_auto_tbl:
                matched = self._find_matching_existing_table(conn, list(cleaned_df.columns), branch=branch)
                if matched:
                    clean_table, existing_dept, existing_pk = matched
                    warnings.append(f"Matched existing table '{clean_table}' by column schema.")
                else:
                    clean_table = inferred_tbl
                    warnings.append(f"Auto-created table name '{clean_table}' from file.")
            else:
                clean_table = sanitize_identifier(raw_tbl_arg, fallback_prefix="dataset")
                if self._table_exists(conn, clean_table, branch=branch):
                    existing_dept, existing_pk = self._get_registered_meta(conn, clean_table, branch=branch)

        if clean_table in SYSTEM_TABLES:
            raise ValueError(f"Table name '{clean_table}' is reserved for system tracking.")

        phys_table = make_physical_table(branch, clean_table)
        q_table = quote_table_ref(phys_table)
        final_department = (
            existing_dept or inferred_dept if is_auto_dept else raw_dept_arg
        )

        # Determine Primary Key
        if is_auto_pk:
            if existing_pk and existing_pk in cleaned_df.columns:
                clean_pk = existing_pk
                warnings.append(f"Using existing table primary key: '{clean_pk}'.")
            elif existing_pk == "_row_key":
                clean_pk = "_row_key"
                cleaned_df = _build_row_key_df(cleaned_df)
                warnings.append("Using existing table '_row_key' primary key.")
            else:
                clean_pk, cleaned_df, pk_note = detect_primary_key(cleaned_df)
                if pk_note:
                    warnings.append(pk_note)
        else:
            clean_pk = sanitize_identifier(raw_pk_arg, fallback_prefix="id")

        if clean_pk not in cleaned_df.columns:
            with self._connect() as conn:
                self._log_audit(
                    conn,
                    "UPLOAD_REJECTED",
                    uploaded_by,
                    "FAILED",
                    f"Missing primary key '{clean_pk}' in file '{clean_display_name}' for table '{clean_table}'.",
                    branch=branch,
                )
            raise ValueError(
                f"Primary key column '{clean_pk}' not found in '{clean_display_name}'."
            )

        pk_series = cleaned_df[clean_pk]
        if pk_series.isna().any():
            null_count = int(pk_series.isna().sum())
            with self._connect() as conn:
                self._log_audit(
                    conn,
                    "UPLOAD_REJECTED",
                    uploaded_by,
                    "FAILED",
                    f"Null primary keys ({null_count}) in '{clean_display_name}' for '{clean_table}'.",
                    branch=branch,
                )
            raise ValueError(f"Primary key column '{clean_pk}' contains {null_count} null/blank value(s).")

        pk_dups = pk_series[pk_series.astype(str).duplicated()].unique().tolist()
        if pk_dups:
            with self._connect() as conn:
                self._log_audit(
                    conn,
                    "UPLOAD_REJECTED",
                    uploaded_by,
                    "FAILED",
                    f"Duplicate primary keys {pk_dups[:5]} in '{clean_display_name}' for '{clean_table}'.",
                    branch=branch,
                )
            raise ValueError(f"Primary key column '{clean_pk}' contains duplicate key(s): {pk_dups[:5]}")

        inferred_types = {col: _infer_duckdb_type(cleaned_df[col]) for col in cleaned_df.columns}
        if inferred_types[clean_pk] not in {"VARCHAR", "BIGINT"}:
            inferred_types[clean_pk] = "VARCHAR"

        added_columns: list[str] = []
        missing_columns: list[str] = []

        with self._connect() as conn:
            if branch in VALID_BRANCHES:
                conn.execute(f"CREATE SCHEMA IF NOT EXISTS {quote_table_ref(branch)};")
            conn.execute("BEGIN TRANSACTION;")
            try:
                if not self._table_exists(conn, clean_table, branch=branch):
                    col_defs = []
                    for col, sql_type in inferred_types.items():
                        constraint = " PRIMARY KEY" if col == clean_pk else ""
                        col_defs.append(f"{_quote_ident(col)} {sql_type}{constraint}")
                    col_defs.append('"_batch_id" VARCHAR NOT NULL')
                    col_defs.append('"_upload_timestamp" TIMESTAMP NOT NULL')
                    create_sql = f"CREATE TABLE {q_table} ({', '.join(col_defs)});"
                    conn.execute(create_sql)
                    added_columns = list(inferred_types.keys())
                else:
                    existing_cols = self._get_table_columns(conn, phys_table)
                    for col, inc_type in inferred_types.items():
                        if col not in existing_cols:
                            conn.execute(
                                f"ALTER TABLE {q_table} "
                                f"ADD COLUMN {_quote_ident(col)} {inc_type};"
                            )
                            added_columns.append(col)
                        else:
                            if cleaned_df[col].isna().all():
                                continue
                            wider = _widen_type(existing_cols[col], inc_type)
                            if wider != existing_cols[col] and col != clean_pk:
                                conn.execute(
                                    f"ALTER TABLE {q_table} "
                                    f"ALTER COLUMN {_quote_ident(col)} TYPE {wider};"
                                )
                                warnings.append(
                                    f"Widened column '{col}' type from {existing_cols[col]} to {wider}."
                                )

                    for col in existing_cols:
                        if col in RESERVED_META_COLS:
                            continue
                        if col not in cleaned_df.columns:
                            missing_columns.append(col)

                    if missing_columns:
                        warnings.append(
                            f"Missing existing column(s) filled with NULL: {', '.join(missing_columns)}."
                        )

                table_cols_types = self._get_table_columns(conn, phys_table)
                business_cols_types = {
                    c: t for c, t in table_cols_types.items() if c not in RESERVED_META_COLS
                }

                for m_col in missing_columns:
                    cleaned_df[m_col] = None

                staging_df = _to_staging_dataframe(cleaned_df, business_cols_types)
                staging_df["_batch_id"] = batch_id
                staging_df["_upload_timestamp"] = now_ts

                ordered_cols = list(table_cols_types.keys())
                staging_df = staging_df[ordered_cols]

                conn.register("_etl_staging", staging_df)

                q_pk = _quote_ident(clean_pk)
                if sync_mode == "replace":
                    existing_cur = conn.execute(f"SELECT * FROM {q_table};")
                    existing_col_names = [desc[0] for desc in existing_cur.description]
                    existing_rows_raw = existing_cur.fetchall()
                    previous_rows = [
                        {col: _json_safe(val) for col, val in zip(existing_col_names, row)}
                        for row in existing_rows_raw
                    ]
                    rows_updated = len(previous_rows)
                    rows_total = len(staging_df)
                    rows_inserted = rows_total
                    conn.execute(f"DELETE FROM {q_table};")
                else:
                    existing_cur = conn.execute(
                        f"""
                        SELECT t.*
                        FROM {q_table} AS t
                        INNER JOIN _etl_staging AS s
                            ON CAST(t.{q_pk} AS VARCHAR) = CAST(s.{q_pk} AS VARCHAR);
                        """
                    )
                    existing_col_names = [desc[0] for desc in existing_cur.description]
                    existing_rows_raw = existing_cur.fetchall()

                    previous_rows = [
                        {col: _json_safe(val) for col, val in zip(existing_col_names, row)}
                        for row in existing_rows_raw
                    ]
                    rows_updated = len(previous_rows)
                    rows_total = len(staging_df)
                    rows_inserted = rows_total - rows_updated

                    if rows_updated > 0:
                        conn.execute(
                            f"""
                            DELETE FROM {q_table}
                            WHERE CAST({q_pk} AS VARCHAR) IN (
                                SELECT CAST({q_pk} AS VARCHAR) FROM _etl_staging
                            );
                            """
                        )

                cols_sql = ", ".join(_quote_ident(c) for c in ordered_cols)
                conn.execute(
                    f"INSERT INTO {q_table} ({cols_sql}) SELECT {cols_sql} FROM _etl_staging;"
                )
                conn.unregister("_etl_staging")

                conn.execute(
                    """
                    INSERT INTO upload_history (
                        batch_id, branch, table_name, department, file_name, primary_key_col,
                        rows_inserted, rows_updated, status, previous_rows_json,
                        uploaded_by, upload_timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'COMPLETED', ?, ?, ?);
                    """,
                    [
                        batch_id,
                        branch,
                        clean_table,
                        final_department,
                        clean_display_name,
                        clean_pk,
                        rows_inserted,
                        rows_updated,
                        json.dumps(previous_rows),
                        uploaded_by,
                        now_ts,
                    ],
                )
                self._update_registry(conn, clean_table, final_department, clean_pk, now_ts, branch=branch)
                self._log_audit(
                    conn,
                    audit_event,
                    uploaded_by,
                    "SUCCESS",
                    json.dumps(
                        {
                            "batch_id": batch_id,
                            "branch": branch,
                            "table_name": clean_table,
                            "department": final_department,
                            "file_name": clean_display_name,
                            "primary_key_col": clean_pk,
                            "sync_mode": sync_mode,
                            "rows_inserted": rows_inserted,
                            "rows_updated": rows_updated,
                            "added_columns": added_columns,
                            "missing_columns": missing_columns,
                            "warnings": warnings,
                        }
                    ),
                    branch=branch,
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

        return IngestionResult(
            batch_id=batch_id,
            table_name=clean_table,
            department=final_department,
            file_name=clean_display_name,
            primary_key_col=clean_pk,
            rows_total=rows_total,
            rows_inserted=rows_inserted,
            rows_updated=rows_updated,
            added_columns=added_columns,
            missing_columns=missing_columns,
            warnings=warnings,
            branch=branch,
        )

    def rollback_batch(self, batch_id: str, rolled_back_by: str = "admin") -> RollbackResult:
        """Undo a specific upload batch by deleting inserted rows and restoring previous row snapshots."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(branch, 'main'), table_name, primary_key_col, status, previous_rows_json
                FROM upload_history
                WHERE batch_id = ?;
                """,
                [batch_id],
            ).fetchone()

            if not row:
                raise ValueError(f"Batch ID '{batch_id}' not found in upload_history.")

            branch, table_name, pk_col, status, prev_json = row
            branch = str(branch or LEGACY_BRANCH)
            if status == "ROLLED_BACK":
                raise ValueError(f"Batch ID '{batch_id}' has already been rolled back.")

            if not self._table_exists(conn, table_name, branch=branch):
                raise ValueError(f"Target table '{table_name}' no longer exists.")

            phys_table = make_physical_table(branch, table_name)
            q_table = quote_table_ref(phys_table)
            q_pk = _quote_ident(pk_col)
            table_cols = list(self._get_table_columns(conn, phys_table).keys())
            previous_rows: list[dict[str, Any]] = json.loads(prev_json) if prev_json else []

            conn.execute("BEGIN TRANSACTION;")
            try:
                count_row = conn.execute(
                    f'SELECT COUNT(*) FROM {q_table} WHERE "_batch_id" = ?;',
                    [batch_id],
                ).fetchone()
                rows_deleted = int(count_row[0]) if count_row else 0

                conn.execute(
                    f'DELETE FROM {q_table} WHERE "_batch_id" = ?;',
                    [batch_id],
                )

                rows_restored = 0
                if previous_rows:
                    cols_sql = ", ".join(_quote_ident(c) for c in table_cols)
                    placeholders = ", ".join(["?"] * len(table_cols))
                    insert_sql = f"INSERT INTO {q_table} ({cols_sql}) VALUES ({placeholders});"

                    for prev_row in previous_rows:
                        pk_val = prev_row.get(pk_col)
                        exists_newer = conn.execute(
                            f"SELECT COUNT(*) FROM {q_table} WHERE CAST({q_pk} AS VARCHAR) = ?;",
                            [str(pk_val)],
                        ).fetchone()
                        if exists_newer and exists_newer[0] > 0:
                            continue

                        values = [prev_row.get(col) for col in table_cols]
                        conn.execute(insert_sql, values)
                        rows_restored += 1

                conn.execute(
                    "UPDATE upload_history SET status = 'ROLLED_BACK' WHERE batch_id = ?;",
                    [batch_id],
                )
                self._log_audit(
                    conn,
                    "BATCH_ROLLBACK",
                    rolled_back_by,
                    "SUCCESS",
                    json.dumps(
                        {
                            "batch_id": batch_id,
                            "branch": branch,
                            "table_name": table_name,
                            "rows_deleted": rows_deleted,
                            "rows_restored": rows_restored,
                        }
                    ),
                    branch=branch,
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

        return RollbackResult(
            batch_id=batch_id,
            table_name=table_name,
            rows_deleted=rows_deleted,
            rows_restored=rows_restored,
            branch=branch,
        )

    def delete_dataset(
        self,
        table_name: str,
        deleted_by: str = "admin",
        uploads_dir: Path | None = None,
        branch: str | None = None,
    ) -> dict[str, Any]:
        """Completely drop an uploaded Excel dataset table from its branch, unregister it, and clean stored files."""
        protected = {t.lower() for t in SYSTEM_TABLES}
        clean_name = table_name.strip().split(".")[-1]
        if not clean_name or clean_name.lower() in protected:
            raise ValueError(f"System table '{table_name}' cannot be deleted.")

        resolved_branch = normalize_branch(branch, allow_legacy=True) if branch is not None else None

        with self._connect() as conn:
            if resolved_branch is None:
                matches = conn.execute(
                    "SELECT branch, department, physical_table FROM dataset_registry WHERE table_name = ?;",
                    [clean_name],
                ).fetchall()
                if len(matches) == 1:
                    resolved_branch = str(matches[0][0])
                elif len(matches) > 1:
                    raise ValueError(f"Dataset '{clean_name}' exists in multiple branches; specify branch.")
                else:
                    resolved_branch = LEGACY_BRANCH

            reg = conn.execute(
                "SELECT department, physical_table FROM dataset_registry WHERE branch = ? AND table_name = ?;",
                [resolved_branch, clean_name],
            ).fetchone()
            exists = self._table_exists(conn, clean_name, branch=resolved_branch)
            if not reg and not exists:
                raise ValueError(f"Dataset '{clean_name}' was not found.")

            phys_table = str(reg[1]) if (reg and reg[1]) else make_physical_table(resolved_branch, clean_name)
            q_table = quote_table_ref(phys_table)

            file_rows = conn.execute(
                "SELECT DISTINCT file_name FROM upload_history WHERE branch = ? AND table_name = ?;",
                [resolved_branch, clean_name],
            ).fetchall()
            tracked_files = [str(r[0]) for r in file_rows if r and r[0]]

            rows_removed = 0
            if exists:
                cnt_res = conn.execute(f"SELECT COUNT(*) FROM {q_table};").fetchone()
                rows_removed = int(cnt_res[0]) if cnt_res else 0

            conn.execute("BEGIN TRANSACTION;")
            try:
                conn.execute(f"DROP TABLE IF EXISTS {q_table};")
                conn.execute(
                    "DELETE FROM dataset_registry WHERE branch = ? AND table_name = ?;",
                    [resolved_branch, clean_name],
                )
                conn.execute(
                    "UPDATE upload_history SET status = 'DELETED', previous_rows_json = NULL "
                    "WHERE branch = ? AND table_name = ? AND status != 'DELETED';",
                    [resolved_branch, clean_name],
                )
                self._log_audit(
                    conn,
                    "DATASET_DELETED",
                    deleted_by,
                    "SUCCESS",
                    json.dumps(
                        {
                            "branch": resolved_branch,
                            "table_name": clean_name,
                            "department": str(reg[0]) if reg else "",
                            "rows_removed": rows_removed,
                            "tracked_files": tracked_files,
                        }
                    ),
                    branch=resolved_branch,
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

        deleted_files: list[str] = []
        if uploads_dir and Path(uploads_dir).exists():
            root = Path(uploads_dir)
            search_root = (root / resolved_branch) if (resolved_branch in VALID_BRANCHES and (root / resolved_branch).exists()) else root
            other_branch_dirs = {
                (root / b).resolve()
                for b in VALID_BRANCHES
                if b != resolved_branch and (root / b).exists()
            }
            tracked_lower = {f.lower() for f in tracked_files}
            for base_dir in dict.fromkeys([search_root, root]):
                for p in base_dir.rglob("*"):
                    if not p.is_file():
                        continue
                    if any(ob in p.resolve().parents for ob in other_branch_dirs):
                        continue
                    stripped = re.sub(r"^\d{8}_\d{6}_", "", p.name).lower()
                    if p.name.lower() in tracked_lower or stripped in tracked_lower or p.stem.lower() == clean_name.lower():
                        try:
                            p.unlink()
                            deleted_files.append(p.name)
                        except OSError:
                            pass

        return {
            "branch": resolved_branch,
            "table_name": clean_name,
            "rows_removed": rows_removed,
            "deleted_files": deleted_files,
            "status": "DELETED",
        }