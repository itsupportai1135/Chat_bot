"""Unit tests for strict read-only Oracle sync validation, specs, migration, and Admin API."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.main import create_app
from backend.oracle_sync import (
    OracleSyncConfig,
    OracleSyncService,
    _validate_read_only_oracle_sql,
    build_hrbl_dataset_specs,
)
from database.schema import BRANCH_HRBL, duckdb_connection


def run_all_tests() -> None:
    # 1. Strict SQL read-only validator
    assert _validate_read_only_oracle_sql("SELECT * FROM TESTHRBL.INVOICE").startswith("SELECT")
    assert _validate_read_only_oracle_sql("WITH c AS (SELECT 1 FROM DUAL) SELECT * FROM c").startswith("WITH")
    for bad in (
        "DELETE FROM TESTHRBL.INVOICE",
        "UPDATE TESTHRBL.INVOICE SET TOTAL = 0",
        "INSERT INTO TESTHRBL.INVOICE VALUES (1)",
        "DROP TABLE TESTHRBL.INVOICE",
        "ALTER TABLE TESTHRBL.INVOICE ADD X INT",
        "BEGIN NULL; END;",
    ):
        try:
            _validate_read_only_oracle_sql(bad)
            raise AssertionError(f"Expected ValueError for write/DDL query: {bad}")
        except ValueError:
            pass
    print("[PASS] (1) Oracle read-only SQL guardrail verified.")

    # 2. Specs strictly cover Sales (INVOICE) and Purchase (MRN) for UC2
    specs = build_hrbl_dataset_specs("TESTHRBL", "UC2")
    assert [s.table_name for s in specs] == ["hrbl_sales", "hrbl_purchase"]
    assert all("UC2" in s.sql for s in specs)
    print("[PASS] (2) HRBL UC2 Sales & Purchase SQL specs verified.")

    # 3. Admin Oracle sync endpoints & legacy migration without touching external Oracle
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "ora_unit.duckdb"
        app = create_app(
            db_path=db_path,
            uploads_dir=tmp / "uploads",
            llm_provider="mock",
            enable_oracle_auto_sync=False,
        )
        client = TestClient(app)

        assert client.get("/api/admin/oracle-sync/status").status_code == 401
        assert client.post("/api/admin/oracle-sync/now").status_code == 401
        assert client.patch("/api/admin/oracle-sync/schedule", json={"interval_minutes": 10}).status_code == 401

        token = client.post("/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        st_res = client.get("/api/admin/oracle-sync/status", headers=headers)
        assert st_res.status_code == 200, st_res.text
        st_body = st_res.json()
        assert st_body["read_only"] is True
        assert "password" not in json.dumps(st_body).lower().replace('"password_configured"', "")

        sch_res = client.patch(
            "/api/admin/oracle-sync/schedule",
            headers=headers,
            json={"auto_refresh_enabled": False, "interval_minutes": 30},
        )
        assert sch_res.status_code == 200, sch_res.text
        assert sch_res.json()["auto_refresh_enabled"] is False
        assert sch_res.json()["interval_minutes"] == 30

        # Test legacy hrbl_sales_chatbot -> hrbl_sales / hrbl_purchase user & QA memory migration
        with duckdb_connection(db_path, read_only=False) as conn:
            conn.execute(
                """
                INSERT INTO learned_qa_memory (branch, normalized_question, sample_question, generated_sql, tables_used, is_verified)
                VALUES (?, 'total sale', 'Total sale?', 'SELECT SUM(amount) FROM "hrbl_sales_chatbot";', '["hrbl_sales_chatbot"]', TRUE);
                """,
                [BRANCH_HRBL],
            )
            cfg = OracleSyncConfig.from_env()
            OracleSyncService._migrate_legacy_hrbl_artifacts(conn, cfg)
            migrated_sql = conn.execute(
                "SELECT generated_sql FROM learned_qa_memory WHERE branch = ?;",
                [BRANCH_HRBL],
            ).fetchone()[0]
            assert '"hrbl_sales"' in migrated_sql
            assert "hrbl_sales_chatbot" not in migrated_sql
    print("[PASS] (3) Oracle Sync Admin API, schedule updates & legacy memory migration verified.")
    print("\nALL ORACLE SYNC UNIT TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
