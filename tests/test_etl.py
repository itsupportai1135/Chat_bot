"""Verification tests for the schema-resilient ETL engine (initial load, evolution/upsert, rollback)."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sys
import tempfile

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.etl_engine import ETLEngine


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "test_erp.duckdb"
        engine = ETLEngine(db_path=db_path)

        # ------------------------------------------------------------------
        # (a) Initial Load with raw Excel quirks (spaces, mixed dates, blanks)
        # ------------------------------------------------------------------
        batch1_xlsx = tmp / "store_day1.xlsx"
        df_day1 = pd.DataFrame(
            {
                "Item Code ": [" ITM-001 ", "ITM-002", None, "ITM-003"],
                "Item Name": [" Steel Rod ", "Copper Wire", None, "Bearing 6205"],
                "Stock Qty": [100, 250, None, 40],
                "Last Receipt Date": ["2026-12-01", "02/12/2026", None, "2026-11-30"],
                "Remarks": ["Main rack", "Spool A", None, ""],
                "Unnamed: 5": [None, None, None, None],
            }
        )
        df_day1.to_excel(batch1_xlsx, index=False, engine="openpyxl")

        res1 = engine.ingest_file(
            file_path=batch1_xlsx,
            table_name="store_inventory",
            department="Store Inventory",
            primary_key_col="Item Code",
            uploaded_by="admin_test",
        )
        assert res1.rows_total == 3, f"Expected 3 cleaned rows, got {res1.rows_total}"
        assert res1.rows_inserted == 3
        assert res1.rows_updated == 0
        assert res1.primary_key_col == "item_code"

        with duckdb.connect(str(db_path)) as conn:
            rows1 = conn.execute(
                "SELECT item_code, item_name, stock_qty, last_receipt_date, remarks, _batch_id "
                "FROM store_inventory ORDER BY item_code;"
            ).fetchall()
            assert len(rows1) == 3
            assert rows1[0][0] == "ITM-001" and rows1[0][1] == "Steel Rod"
            assert rows1[0][2] == 100
            assert rows1[0][3] == date(2026, 12, 1)
            assert rows1[1][3] == date(2026, 2, 12) or rows1[1][3] == date(2026, 12, 2)
            assert rows1[2][4] is None  # blank string normalized to NULL
            assert rows1[0][5] == res1.batch_id

            reg = conn.execute(
                "SELECT primary_key_col, column_schema_json FROM dataset_registry WHERE table_name = 'store_inventory';"
            ).fetchone()
            assert reg is not None and reg[0] == "item_code"
            reg_cols = [c["column_name"] for c in json.loads(reg[1])]
            assert "unnamed_5" not in reg_cols
            assert "_batch_id" in reg_cols and "_upload_timestamp" in reg_cols

        print("[PASS] (a) Initial load & cleaning verified.")

        # ------------------------------------------------------------------
        # (b) Incremental Upsert + New Column Addition + Missing Column Handling
        # ------------------------------------------------------------------
        batch2_xlsx = tmp / "store_day2.xlsx"
        # Updates ITM-001, inserts ITM-004, adds 'Warehouse Bin', drops 'Remarks'
        df_day2 = pd.DataFrame(
            {
                "Item Code": ["ITM-001", "ITM-004"],
                "Item Name": ["Steel Rod (Revised)", "Hydraulic Valve"],
                "Stock Qty": [175, 15],
                "Last Receipt Date": ["2026-12-03", "2026-12-03"],
                "Warehouse Bin": ["A-12", "B-04"],
            }
        )
        df_day2.to_excel(batch2_xlsx, index=False, engine="openpyxl")

        res2 = engine.ingest_file(
            file_path=batch2_xlsx,
            table_name="store_inventory",
            department="Store Inventory",
            primary_key_col="item_code",
            uploaded_by="admin_test",
        )
        assert res2.rows_total == 2
        assert res2.rows_inserted == 1
        assert res2.rows_updated == 1
        assert "warehouse_bin" in res2.added_columns
        assert "remarks" in res2.missing_columns
        assert any("Missing existing column(s)" in w for w in res2.warnings)

        with duckdb.connect(str(db_path)) as conn:
            rows2 = conn.execute(
                "SELECT item_code, item_name, stock_qty, remarks, warehouse_bin, _batch_id "
                "FROM store_inventory ORDER BY item_code;"
            ).fetchall()
            assert len(rows2) == 4
            # ITM-001 updated by batch 2
            assert rows2[0] == ("ITM-001", "Steel Rod (Revised)", 175, None, "A-12", res2.batch_id)
            # ITM-002 untouched from batch 1 (new column is NULL)
            assert rows2[1] == ("ITM-002", "Copper Wire", 250, "Spool A", None, res1.batch_id)
            # ITM-004 inserted by batch 2
            assert rows2[3] == ("ITM-004", "Hydraulic Valve", 15, None, "B-04", res2.batch_id)

            reg2 = conn.execute(
                "SELECT column_schema_json FROM dataset_registry WHERE table_name = 'store_inventory';"
            ).fetchone()
            reg_cols2 = [c["column_name"] for c in json.loads(reg2[0])]
            assert "warehouse_bin" in reg_cols2

        # Primary Key Protection checks
        bad_dup_xlsx = tmp / "bad_dup.xlsx"
        pd.DataFrame({"Item Code": ["ITM-001", "ITM-001"], "Item Name": ["A", "B"]}).to_excel(
            bad_dup_xlsx, index=False, engine="openpyxl"
        )
        try:
            engine.ingest_file(bad_dup_xlsx, "store_inventory", "Store Inventory", "item_code")
            raise AssertionError("Expected duplicate primary key rejection")
        except ValueError as exc:
            assert "duplicate" in str(exc).lower()

        bad_null_xlsx = tmp / "bad_null.xlsx"
        pd.DataFrame({"Item Code": ["ITM-005", None], "Item Name": ["A", "B"]}).to_excel(
            bad_null_xlsx, index=False, engine="openpyxl"
        )
        try:
            engine.ingest_file(bad_null_xlsx, "store_inventory", "Store Inventory", "item_code")
            raise AssertionError("Expected null primary key rejection")
        except ValueError as exc:
            assert "null" in str(exc).lower()

        print("[PASS] (b) Incremental upsert, schema evolution, missing column NULL-fill, and PK guards verified.")

        # ------------------------------------------------------------------
        # (c) Batch Rollback
        # ------------------------------------------------------------------
        rb = engine.rollback_batch(res2.batch_id, rolled_back_by="admin_test")
        assert rb.batch_id == res2.batch_id
        assert rb.rows_deleted == 2
        assert rb.rows_restored == 1
        assert rb.status == "ROLLED_BACK"

        with duckdb.connect(str(db_path)) as conn:
            rows_after_rb = conn.execute(
                "SELECT item_code, item_name, stock_qty, remarks, warehouse_bin, _batch_id "
                "FROM store_inventory ORDER BY item_code;"
            ).fetchall()
            assert len(rows_after_rb) == 3
            # ITM-001 restored to exact Batch 1 state
            assert rows_after_rb[0] == ("ITM-001", "Steel Rod", 100, "Main rack", None, res1.batch_id)
            assert all(r[0] != "ITM-004" for r in rows_after_rb)

            hist_status = conn.execute(
                "SELECT status FROM upload_history WHERE batch_id = ?;", [res2.batch_id]
            ).fetchone()[0]
            assert hist_status == "ROLLED_BACK"

            audit_events = [
                r[0]
                for r in conn.execute("SELECT event_type FROM audit_logs ORDER BY log_id;").fetchall()
            ]
            assert "UPLOAD_INGEST" in audit_events
            assert "UPLOAD_REJECTED" in audit_events
            assert "BATCH_ROLLBACK" in audit_events

        print("[PASS] (c) Batch rollback and audit logging verified.")
        print("\nALL ETL ENGINE TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
