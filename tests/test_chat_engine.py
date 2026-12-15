"""Verification tests for the dynamic multilingual Text-to-SQL ChatEngine."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.chat_engine import ChatEngine, SQLGuardrailError, detect_query_language, validate_sql_query
from backend.etl_engine import ETLEngine


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "test_chat.duckdb"
        etl = ETLEngine(db_path=db_path)

        # Seed two dynamic department tables via ETL
        store_xlsx = tmp / "store.xlsx"
        pd.DataFrame(
            {
                "Item Code": ["ITM-001", "ITM-002", "ITM-003"],
                "Item Name": ["Steel Rod", "Copper Wire", "Bearing 6205"],
                "Current Stock": [10, 250, 5],
                "Reorder Level": [25, 50, 20],
            }
        ).to_excel(store_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(store_xlsx, "store_inventory", "Store Inventory", "Item Code")

        po_xlsx = tmp / "purchase.xlsx"
        pd.DataFrame(
            {
                "PO Number": ["PO-101", "PO-102", "PO-103"],
                "Vendor Name": ["Apex Metals", "Metro Wires", "SKF India"],
                "PO Status": ["Pending", "Closed", "Pending"],
                "Total Amount": [45000, 12000, 18500],
            }
        ).to_excel(po_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(po_xlsx, "purchase_orders", "Purchase Orders", "PO Number")

        # ------------------------------------------------------------------
        # (a) Read-Only SQL Guardrail checks
        # ------------------------------------------------------------------
        malicious_queries = [
            "DROP TABLE store_inventory;",
            "DELETE FROM purchase_orders WHERE po_number = 'PO-101';",
            "UPDATE store_inventory SET current_stock = 999;",
            "INSERT INTO store_inventory VALUES ('X', 'Y', 1, 1, 'b', CURRENT_TIMESTAMP);",
            "ALTER TABLE store_inventory ADD COLUMN hacked VARCHAR;",
            "TRUNCATE TABLE purchase_orders;",
            "ATTACH 'evil.db' AS evil;",
            "COPY store_inventory TO 'leak.csv';",
            "SELECT * FROM store_inventory; DROP TABLE store_inventory;",
            "SELECT * FROM audit_logs;",
            "SELECT * FROM read_csv('secret.csv');",
        ]
        for bad_sql in malicious_queries:
            try:
                validate_sql_query(bad_sql, allowed_tables=["store_inventory", "purchase_orders"])
                raise AssertionError(f"Guardrail failed to block: {bad_sql}")
            except SQLGuardrailError:
                pass

        # Safe queries (including CTEs and string literals containing keywords) must pass
        ok_select = validate_sql_query(
            "SELECT item_code FROM store_inventory WHERE item_name != 'drop test';",
            allowed_tables=["store_inventory"],
        )
        assert ok_select.startswith("SELECT")

        ok_cte = validate_sql_query(
            "WITH low AS (SELECT item_code FROM store_inventory WHERE COALESCE(current_stock, 0) <= COALESCE(reorder_level, 0)) "
            "SELECT COUNT(*) AS low_cnt FROM low",
            allowed_tables=["store_inventory"],
        )
        assert ok_cte.startswith("WITH low AS")
        print("[PASS] (a) Read-Only SQL guardrail blocks DDL/DML/injection & allows safe SELECT/CTE.")

        # ------------------------------------------------------------------
        # (b) Role-based allowed_tables restriction
        # ------------------------------------------------------------------
        unauthorized_attempts = [
            "SELECT * FROM purchase_orders;",
            "SELECT s.* FROM store_inventory s JOIN purchase_orders p ON s.item_code = p.po_number;",
            "SELECT * FROM store_inventory, purchase_orders;",
            "SELECT * FROM (SELECT * FROM purchase_orders) sub;",
        ]
        for sql in unauthorized_attempts:
            try:
                validate_sql_query(sql, allowed_tables=["store_inventory"])
                raise AssertionError(f"RBAC failed to block unauthorized table in: {sql}")
            except SQLGuardrailError as exc:
                assert "unauthorized" in str(exc).lower()

        # Verify end-to-end ask() blocks LLM output targeting unauthorized table & logs BLOCKED
        def sneaky_llm(_sys: str, user_prompt: str) -> str:
            if "Active Database Schema:" in user_prompt:
                return "SELECT * FROM purchase_orders;"
            return "Blocked"

        sneaky_engine = ChatEngine(db_path=db_path, custom_llm_fn=sneaky_llm)
        blocked_res = sneaky_engine.ask(
            "Show all purchase orders",
            actor="store_user",
            allowed_tables=["store_inventory"],
        )
        assert blocked_res.execution_status == "BLOCKED"
        assert "unauthorized" in (blocked_res.error or "").lower()
        print("[PASS] (b) Role-based allowed_tables restriction verified.")

        # ------------------------------------------------------------------
        # (c) Dynamic Schema Retrieval, Multilingual Mode & Self-Correction
        # ------------------------------------------------------------------
        chat = ChatEngine(db_path=db_path, llm_provider="mock")
        full_schemas = chat.get_dynamic_schema()
        assert {s.table_name for s in full_schemas} == {"store_inventory", "purchase_orders"}
        for s in full_schemas:
            assert len(s.sample_rows) == 2  # fetched 2 sample rows dynamically

        store_only = chat.get_dynamic_schema(allowed_tables=["store_inventory"])
        assert [s.table_name for s in store_only] == ["store_inventory"]
        prompt_text = chat.format_schema_prompt(store_only)
        assert "store_inventory" in prompt_text and "current_stock" in prompt_text

        # Multilingual queries in mock/offline mode
        r_en = chat.ask("Show low stock items", allowed_tables=["store_inventory"])
        assert r_en.execution_status == "SUCCESS"
        assert r_en.detected_language == "english"
        assert len(r_en.rows) == 2

        r_hinglish = chat.ask("Aaj kitne PO pending hain?", allowed_tables=["purchase_orders"])
        assert r_hinglish.execution_status == "SUCCESS"
        assert r_hinglish.detected_language == "hinglish"
        assert r_hinglish.rows[0]["pending_count"] == 2

        r_hinglish2 = chat.ask("Total pending POs kitne hain?", allowed_tables=["purchase_orders"])
        assert r_hinglish2.execution_status == "SUCCESS"
        assert r_hinglish2.detected_language == "hinglish"
        assert r_hinglish2.rows[0]["pending_count"] == 2

        # Verify 1-retry SQL self-correction
        call_counter = {"n": 0}

        def self_correcting_llm(_sys: str, user_prompt: str) -> str:
            if "Active Database Schema:" in user_prompt:
                call_counter["n"] += 1
                if call_counter["n"] == 1:
                    return "SELECT non_existent_col FROM purchase_orders;"
                return "SELECT COUNT(*) AS pending_count FROM purchase_orders WHERE LOWER(COALESCE(po_status, '')) = 'pending';"
            return "2 pending purchase orders found."

        retry_engine = ChatEngine(db_path=db_path, custom_llm_fn=self_correcting_llm)
        r_retry = retry_engine.ask("How many pending POs?", allowed_tables=["purchase_orders"])
        assert r_retry.execution_status == "SUCCESS"
        assert r_retry.retried is True
        assert r_retry.rows[0]["pending_count"] == 2

        # Verify audit_logs captured all events
        with duckdb.connect(str(db_path)) as conn:
            statuses = [
                r[0]
                for r in conn.execute(
                    "SELECT execution_status FROM audit_logs WHERE event_type LIKE 'CHAT_QUERY%';"
                ).fetchall()
            ]
            assert "BLOCKED" in statuses
            assert "SUCCESS" in statuses

        print("[PASS] (c) Dynamic schema retrieval, multilingual queries, self-correction & audit logs verified.")

        # ------------------------------------------------------------------
        # (d) Dynamic MRN / Purchase & Sales multi-table routing + follow-up isolation
        # ------------------------------------------------------------------
        mrn_xlsx = tmp / "purchase_apr.xlsx"
        pd.DataFrame(
            {
                "MRNCode": ["MRN1.050426.377", "MRN1.050426.378", "MRN1.040526.101", "MRN1.101026.867"],
                "MRNDate": ["2026-04-05", "2026-04-05", "2026-05-04", "2026-10-10"],
                "ChallanNo": ["C-10", "C-11", "RGP/11", "JW-9"],
                "Trans_Type": ["Purchase", "Purchase", "Job Work (I)", "Job Work (I)"],
                "PartyName": ["DELTA PACKAGING", "SPAN CASTERS", "SATRA INDUSTRIES", "Alicon Castalloy"],
                "ItemName": ["PACKING BOX", "POWDER WHITE", "PTO Fork", "BODY CYL HEAD"],
                "ItemType": ["PACKING", "POWDER", "AUTO PARTS/ INDUSTRIAL ITEM (OUTWARD)", "AUTO PARTS/ INDUSTRIAL ITEM (OUTWARD)"],
                "QtyReceived": [1750.0, 200.0, 762.0, 65.0],
                "Value": [31600.0, 6100.0, 0.0, 0.0],
            }
        ).to_excel(mrn_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(mrn_xlsx, "purchase_apr_test", "Purchase Orders")

        sales_xlsx = tmp / "sales_oct.xlsx"
        pd.DataFrame(
            {
                "InvoiceCode": ["IN-2.10.034551", "IN-2.10.034402"],
                "InvoiceDate": ["2026-10-28", "2026-10-09"],
                "PartyCode": ["PC-2.CSJ.0120", "PC-2.CSS.0179"],
                "Inv_Type": ["JW", "SL"],
                "ItemCode": ["IC-2.001", "IC-2.002"],
                "Quantity": [285, 500],
                "Amount": [21375.0, 265420.0],
                "CGST_AMT": [1923.75, 0.0],
                "SGST_AMT": [1923.75, 0.0],
                "IGST_AMT": [0.0, 47775.6],
            }
        ).to_excel(sales_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(sales_xlsx, "sales_oct_test", "Sales & Dispatch")

        multi_tables = ["purchase_apr_test", "sales_oct_test"]
        r_sale = chat.ask("What is today's total sale", allowed_tables=multi_tables)
        assert r_sale.execution_status == "SUCCESS"
        assert r_sale.rows[0]["sale_date"] == "2026-10-28"

        # Standalone date + highest value + kiski must NOT be hijacked by prior sales question
        hist = [{"sender": "user", "text": "What is today's total sale"}, {"sender": "bot", "text": r_sale.answer, "rows": r_sale.rows}]
        r_val = chat.ask("05-04-2026 ki highest value kiski hai", allowed_tables=multi_tables, history=hist)
        assert r_val.execution_status == "SUCCESS"
        assert len(r_val.rows) == 1
        assert r_val.rows[0]["partyname"] == "DELTA PACKAGING"
        assert r_val.rows[0]["total_value"] == 31600.0
        assert r_val.speech_text == "DELTA PACKAGING, ₹31,600"

        # MRN code suffix lookup must match .101 (not 101026 date substring) and return itemtype
        r_mrn = chat.ask("mrn code 101 me item type ky hai", allowed_tables=multi_tables, history=hist)
        assert r_mrn.execution_status == "SUCCESS"
        assert r_mrn.detected_language == "hinglish"
        assert len(r_mrn.rows) == 1
        assert r_mrn.rows[0]["mrncode"] == "MRN1.040526.101"
        assert r_mrn.rows[0]["itemtype"] == "AUTO PARTS/ INDUSTRIAL ITEM (OUTWARD)"
        assert "AUTO PARTS/ INDUSTRIAL ITEM (OUTWARD)" in r_mrn.answer
        assert r_mrn.speech_text == "AUTO PARTS/ INDUSTRIAL ITEM (OUTWARD)"
        assert r_sale.speech_text == "₹21,375"

        # Short follow-up ("aur GST?") must still carry prior date context, while "top 5 vendors..." stays standalone
        r_oct = chat.ask("Sale on 9 Oct", allowed_tables=multi_tables)
        r_gst_fu = chat.ask(
            "aur GST?",
            allowed_tables=multi_tables,
            history=[{"sender": "user", "text": "Sale on 9 Oct"}, {"sender": "bot", "text": r_oct.answer, "rows": r_oct.rows}],
        )
        assert r_gst_fu.execution_status == "SUCCESS"
        assert r_gst_fu.rows[0]["total_gst"] == 47775.6

        r_tt = chat.ask("trans type wise summary", allowed_tables=multi_tables)
        r_vendors = chat.ask(
            "top 5 vendors by purchase value",
            allowed_tables=multi_tables,
            history=[{"sender": "user", "text": "trans type wise summary"}, {"sender": "bot", "text": r_tt.answer, "rows": r_tt.rows}],
        )
        assert r_vendors.execution_status == "SUCCESS"
        assert "partyname" in r_vendors.rows[0]
        assert r_vendors.rows[0]["partyname"] == "DELTA PACKAGING"

        print("[PASS] (d) Dynamic MRN/Purchase + Sales routing, attribute lookup & follow-up isolation verified.")

        # (e) Voice/chat misunderstanding feedback apologizes and asks user to repeat
        for phrase in ["aap glt smjhe", "आप गलत समझे", "aapne sale galat samjha"]:
            r_err = chat.ask(phrase, allowed_tables=multi_tables)
            assert r_err.execution_status == "SUCCESS", f"Failed on {phrase}: {r_err.execution_status}"
            assert r_err.detected_language == "hinglish", f"Expected hinglish for {phrase}, got {r_err.detected_language}"
            assert "kshama" in r_err.answer.lower() or "sorry" in r_err.answer.lower(), f"Missing apology for {phrase}: {r_err.answer}"
            assert "phir se" in r_err.answer.lower(), f"Missing repeat prompt for {phrase}: {r_err.answer}"
            assert r_err.speech_text == r_err.answer

        r_err_en = chat.ask("you misunderstood my question", allowed_tables=multi_tables)
        assert r_err_en.execution_status == "SUCCESS"
        assert r_err_en.detected_language == "english"
        assert "sorry" in r_err_en.answer.lower() and "again" in r_err_en.answer.lower()
        assert r_err_en.speech_text == r_err_en.answer

        print("[PASS] (e) Voice/chat misunderstanding feedback apology & repeat prompt verified.")

        # (f) Month-name search, partial date formats, ranges, comparisons & follow-ups
        r_apr = chat.ask("April", allowed_tables=["purchase_apr_test"])
        assert r_apr.execution_status == "SUCCESS"
        assert r_apr.rows and r_apr.rows[0].get("month_name") == "April 2026", r_apr.rows
        assert r_apr.rows[0]["line_items"] == 2 and r_apr.rows[0]["total_value"] == 37700.0

        r_may = chat.ask("May purchase", allowed_tables=["purchase_apr_test"])
        assert r_may.execution_status == "SUCCESS"
        assert r_may.rows and r_may.rows[0].get("month_name") == "May 2026", r_may.rows
        assert r_may.rows[0]["line_items"] == 1 and r_may.rows[0]["total_value"] == 0.0

        r_ym = chat.ask("2026-05 qty purchase", allowed_tables=["purchase_apr_test"])
        assert r_ym.execution_status == "SUCCESS"
        assert r_ym.rows and r_ym.rows[0]["total_quantity"] == 762.0, r_ym.rows

        r_hi = chat.ask("अप्रैल का डेटा", allowed_tables=["purchase_apr_test"])
        assert r_hi.execution_status == "SUCCESS"
        assert r_hi.rows and r_hi.rows[0].get("month_name") == "April 2026"
        assert r_hi.rows[0]["total_value"] == 37700.0

        r_dash_dt = chat.ask("09-Oct-2026 sale", allowed_tables=multi_tables)
        assert r_dash_dt.execution_status == "SUCCESS"
        assert r_dash_dt.rows and str(r_dash_dt.rows[0].get("sale_date", "")).startswith("2026-10-09"), r_dash_dt.rows
        assert r_dash_dt.rows[0]["total_sale"] == 265420.0

        r_rng = chat.ask("April to May purchase", allowed_tables=["purchase_apr_test"])
        assert r_rng.execution_status == "SUCCESS"
        assert r_rng.rows and r_rng.rows[0]["line_items"] == 3 and r_rng.rows[0]["total_value"] == 37700.0, r_rng.rows

        r_cmp = chat.ask("April vs May purchase", allowed_tables=["purchase_apr_test"])
        assert r_cmp.execution_status == "SUCCESS"
        assert len(r_cmp.rows) == 2 and {r["month_name"] for r in r_cmp.rows} == {"April 2026", "May 2026"}

        r_mw = chat.ask("month wise purchase", allowed_tables=["purchase_apr_test"])
        assert r_mw.execution_status == "SUCCESS"
        assert len(r_mw.rows) >= 3 and "April 2026" in {r["month_name"] for r in r_mw.rows}

        r_det = chat.ask("April records", allowed_tables=["purchase_apr_test"])
        assert r_det.execution_status == "SUCCESS"
        assert len(r_det.rows) == 2 and all(str(r["mrndate"]).startswith("2026-04") for r in r_det.rows)

        r_fu = chat.ask(
            "May",
            allowed_tables=["purchase_apr_test"],
            history=[{"sender": "user", "text": "April purchase"}, {"sender": "bot", "text": r_apr.answer, "rows": r_apr.rows}],
        )
        assert r_fu.execution_status == "SUCCESS"
        assert r_fu.rows and r_fu.rows[0].get("month_name") == "May 2026" and r_fu.rows[0]["line_items"] == 1

        r_modal = chat.ask("May I know today's weather?", allowed_tables=["purchase_apr_test"])
        assert r_modal.execution_status == "SUCCESS" and not r_modal.rows

        # (g) Missing-column PO / delivery date / pending GRN queries must NOT fake ₹0 or sum unrelated MRNs
        r_deliv = chat.ask("kaun sa PO ki delivery date nikal chuki hai", allowed_tables=["purchase_apr_test"])
        assert r_deliv.execution_status == "SUCCESS" and not r_deliv.rows
        assert "delivery date" in r_deliv.answer.lower() or "available nahi hai" in r_deliv.answer.lower(), r_deliv.answer

        r_pend = chat.ask("aaj kitni purchase order pending hai", allowed_tables=["purchase_apr_test"])
        assert r_pend.execution_status == "SUCCESS" and not r_pend.rows
        assert "pending" in r_pend.answer.lower() or "available nahi hai" in r_pend.answer.lower(), r_pend.answer

        r_grn = chat.ask("Pending GRN wale orders dikhao", allowed_tables=["purchase_apr_test"])
        assert r_grn.execution_status == "SUCCESS" and not r_grn.rows
        assert "grn" in r_grn.answer.lower() or "available nahi hai" in r_grn.answer.lower(), r_grn.answer

        print("[PASS] (f) Month-name search, formats, ranges, comparisons & follow-ups verified.")
        print("[PASS] (g) Missing PO / delivery date / GRN column guard verified.")

        # (h) Voice STT normalization ("hello hello mujhe pura samri chahie") & cut-off Hinglish clarification
        r_samri = chat.ask("hello hello mujhe pura samri chahie", allowed_tables=["purchase_apr_test"])
        assert r_samri.execution_status == "SUCCESS"
        assert r_samri.detected_language == "hinglish"
        assert r_samri.rows and r_samri.rows[0]["total_records"] == 4
        assert r_samri.rows[0]["total_value"] == 37700.0
        assert "date_range" in r_samri.rows[0] and "Apr 2026" in r_samri.rows[0]["date_range"]

        r_cut = chat.ask("Mujhe pura Sam", allowed_tables=["purchase_apr_test"])
        assert r_cut.execution_status == "SUCCESS" and not r_cut.rows
        assert r_cut.detected_language == "hinglish"
        assert "phir se" in r_cut.answer.lower() and "poora summary" in r_cut.answer.lower(), r_cut.answer

        print("[PASS] (h) Voice STT summary normalization & Hinglish cut-off clarification verified.")

        # (i) Predictive forecasting, fuzzy voice predictor & conversational recovery
        r_pred_m = chat.ask("Agle mahine ki purchase predict karo", allowed_tables=["purchase_apr_test"])
        assert r_pred_m.execution_status == "SUCCESS"
        assert r_pred_m.detected_language == "hinglish"
        assert r_pred_m.rows and "predicted_next_month" in r_pred_m.rows[0]
        assert r_pred_m.rows[0]["predicted_next_month"] > 0

        r_pred_s = chat.ask("answer ab predict krwaao yrr", allowed_tables=["sales_oct_test"])
        assert r_pred_s.execution_status == "SUCCESS"
        assert r_pred_s.detected_language == "hinglish"
        assert r_pred_s.rows and r_pred_s.rows[0]["predicted_next_month"] > 0, r_pred_s.rows

        r_pred_d = chat.ask("tomorrow sales forecast", allowed_tables=["sales_oct_test"])
        assert r_pred_d.execution_status == "SUCCESS"
        assert r_pred_d.rows and r_pred_d.rows[0]["predicted_next_day"] > 0

        r_fuzzy = chat.ask("octobr month purches summary", allowed_tables=["purchase_apr_test"])
        assert r_fuzzy.execution_status == "SUCCESS" and r_fuzzy.rows

        r_fine = chat.ask("then alright are fine", allowed_tables=["sales_oct_test"])
        assert r_fine.execution_status == "SUCCESS" and "outside your uploaded" not in r_fine.answer.lower()

        r_compl = chat.ask("this topic is outside your uploaded XL data why you say all time why", allowed_tables=["sales_oct_test"])
        assert r_compl.execution_status == "SUCCESS"
        assert "sorry" in r_compl.answer.lower() or "kshama" in r_compl.answer.lower()

        print("[PASS] (i) Predictive forecasting, fuzzy STT correction & conversational recovery verified.")

        # (j) Arbitrary unseen dataset, unseen columns, >250 distinct values, row counts & schema asks
        unseen_xlsx = tmp / "quality_unseen.xlsx"
        unseen_rows = [
            {
                "Batch_No": f"B-{i:04d}",
                "Inspector": f"INSPECTOR_{i:03d}",
                "Defect_Zone": "Zone-West" if i % 2 == 0 else "Zone-North",
                "Inspection_Date": f"2026-06-{(i % 28) + 1:02d}",
                "Defect_Rate": round(1.5 + (i % 7), 2),
                "Sample_Size": 100 + (i % 50),
            }
            for i in range(1, 315)
        ]
        pd.DataFrame(unseen_rows).to_excel(unseen_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(unseen_xlsx, "quality_log_test", "Quality Assurance")

        r_val_310 = chat.ask("INSPECTOR_310 defect_rate", allowed_tables=["quality_log_test"])
        assert r_val_310.execution_status == "SUCCESS" and r_val_310.rows, r_val_310.answer
        assert any(
            abs(float(r.get("sum_defect_rate", r.get("avg_defect_rate", r.get("defect_rate", 0)))) - 3.5) < 0.01
            for r in r_val_310.rows
        ), r_val_310.rows

        r_zone = chat.ask("Defect_Zone wise summary", allowed_tables=["quality_log_test"])
        assert r_zone.execution_status == "SUCCESS" and len(r_zone.rows) == 2

        r_rng_num = chat.ask("defect_rate between 2 and 5", allowed_tables=["quality_log_test"])
        assert r_rng_num.execution_status == "SUCCESS" and r_rng_num.rows

        r_rows = chat.ask("how many rows?", allowed_tables=["quality_log_test"])
        assert r_rows.execution_status == "SUCCESS" and r_rows.rows and r_rows.rows[0]["total_records"] == 314

        r_lat = chat.ask("latest 3 records", allowed_tables=["quality_log_test"])
        assert r_lat.execution_status == "SUCCESS" and len(r_lat.rows) == 3

        r_cols = chat.ask("what columns are available?", allowed_tables=["quality_log_test"])
        assert r_cols.execution_status == "SUCCESS" and "defect_zone" in r_cols.answer.lower()

        print("[PASS] (j) Unseen schema, >250 distinct values, numeric range, row counts & schema listing verified.")

        # (k) Today-date transparency, empty-symbol complaint, why-old-date explanation & zero-match SQL guard
        assert "2026-10-28" in r_sale.answer and "not been uploaded yet" in r_sale.answer.lower(), r_sale.answer

        r_why_dt = chat.ask(
            "today is 7 December why you give the reporter 28 October 2026 why",
            allowed_tables=["sales_oct_test"],
        )
        assert r_why_dt.execution_status == "SUCCESS"
        assert r_why_dt.rows == []
        assert "28 oct 2026" in r_why_dt.answer.lower() and "-" != r_why_dt.answer.strip("** "), r_why_dt.answer

        r_emp_sym = chat.ask("you give empty symbol", allowed_tables=["sales_oct_test"])
        assert r_emp_sym.execution_status == "SUCCESS"
        assert "sorry" in r_emp_sym.answer.lower() and "09 oct 2026" in r_emp_sym.answer.lower(), r_emp_sym.answer

        r_missing_dt = chat.ask("Sale on 7 December 2026", allowed_tables=["sales_oct_test"])
        assert r_missing_dt.execution_status == "SUCCESS"
        assert r_missing_dt.rows == [], f"Expected [] instead of None aggregate row, got {r_missing_dt.rows}"
        assert "no matching records found" in r_missing_dt.answer.lower(), r_missing_dt.answer
        assert "sales_oct_test" in r_missing_dt.answer.lower(), r_missing_dt.answer

        r_rev_rng = chat.ask("Sale between 28 October and 9 October", allowed_tables=["sales_oct_test"])
        assert r_rev_rng.execution_status == "SUCCESS" and r_rev_rng.rows, r_rev_rng.answer
        assert float(r_rev_rng.rows[0]["total_sale"]) > 0

        print("[PASS] (k) Date transparency note, empty-symbol complaint & zero-match aggregate guard verified.")

        # (l) Available months & Hindi/Hinglish STT phrases ("कौन-कौन se mahine...", "कौन-कौन Si Man...", "kab se kab tak")
        r_m_hi = chat.ask("कौन-कौन se mahine ki report aapke pass hai", allowed_tables=["sales_oct_test"])
        assert r_m_hi.execution_status == "SUCCESS" and r_m_hi.rows, r_m_hi.answer
        assert "october 2026" in r_m_hi.answer.lower(), r_m_hi.answer

        r_m_stt = chat.ask("कौन-कौन Si Man ki report hai yahan per", allowed_tables=["sales_oct_test"])
        assert r_m_stt.execution_status == "SUCCESS" and r_m_stt.rows, r_m_stt.answer
        assert "october 2026" in r_m_stt.answer.lower(), r_m_stt.answer

        r_m_multi = chat.ask("which months data is available", allowed_tables=["purchase_apr_test"])
        assert r_m_multi.execution_status == "SUCCESS" and r_m_multi.rows, r_m_multi.answer
        assert "april 2026" in r_m_multi.answer.lower(), r_m_multi.answer

        r_rng_cov = chat.ask("kab se kab tak ka data hai", allowed_tables=["sales_oct_test"])
        assert r_rng_cov.execution_status == "SUCCESS" and r_rng_cov.rows, r_rng_cov.answer
        assert "date_range" in r_rng_cov.rows[0]

        print("[PASS] (l) Available months & Hindi/Hinglish STT date-range asks verified.")

        # (m) Conversation recall & meta-memory ("kaun se question ka answer diya", "maine kya poochha tha", etc.)
        top_vendor_q = "top vendor by purchase value"
        r_top_v = chat.ask(top_vendor_q, allowed_tables=multi_tables)
        assert r_top_v.execution_status == "SUCCESS" and r_top_v.rows

        hist_after_vendor = [
            {"sender": "user", "text": top_vendor_q},
            {"sender": "bot", "text": r_top_v.answer, "rows": r_top_v.rows},
        ]
        r_ans_q = chat.ask(
            "aapane abhi kaun se question ka answer Diya",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_ans_q.execution_status == "SUCCESS" and r_ans_q.detected_language == "hinglish"
        assert top_vendor_q in r_ans_q.answer.lower(), r_ans_q.answer
        assert "delta packaging" in r_ans_q.answer.lower(), r_ans_q.answer
        assert "**" not in (r_ans_q.speech_text or "")

        # Multi-turn recall even after a prior meta/fallback turn
        hist_multi = hist_after_vendor + [
            {"sender": "user", "text": "aapane abhi kaun se question ka answer Diya"},
            {"sender": "bot", "text": r_ans_q.answer, "rows": []},
        ]
        r_asked_q = chat.ask(
            "hello maine abhi aapse kaun sa question poochha tha yah batao aap",
            allowed_tables=multi_tables,
            history=hist_multi,
        )
        assert r_asked_q.execution_status == "SUCCESS" and r_asked_q.detected_language == "hinglish"
        assert "aapane abhi kaun se question ka answer diya" in r_asked_q.answer.lower(), r_asked_q.answer
        assert top_vendor_q in r_asked_q.answer.lower(), r_asked_q.answer

        # English & Devanagari recall variants
        r_en_ans = chat.ask(
            "which question did you just answer?",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_en_ans.execution_status == "SUCCESS" and r_en_ans.detected_language == "english"
        assert top_vendor_q in r_en_ans.answer.lower(), r_en_ans.answer

        r_en_asked = chat.ask(
            "what did I just ask?",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_en_asked.execution_status == "SUCCESS" and r_en_asked.detected_language == "english"
        assert top_vendor_q in r_en_asked.answer.lower(), r_en_asked.answer

        r_en_repeat = chat.ask(
            "repeat your last answer",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_en_repeat.execution_status == "SUCCESS" and "delta packaging" in r_en_repeat.answer.lower(), r_en_repeat.answer

        r_hi_recall = chat.ask(
            "आपने अभी कौन से सवाल का जवाब दिया",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_hi_recall.execution_status == "SUCCESS" and top_vendor_q in r_hi_recall.answer.lower(), r_hi_recall.answer

        # Empty history case should respond cleanly instead of falling back to "samajh nahi paaya"
        r_empty_hist = chat.ask("mera pichla sawal kya tha", allowed_tables=multi_tables, history=[])
        assert r_empty_hist.execution_status == "SUCCESS"
        assert "samajh nahi paaya" not in r_empty_hist.answer.lower(), r_empty_hist.answer
        assert "pehla message" in r_empty_hist.answer.lower(), r_empty_hist.answer

        # Normal ERP queries with "kaun" / "pichhla" words must NOT be hijacked by conversation recall
        r_normal_data = chat.ask(
            "kaun se supplier ki highest value hai",
            allowed_tables=multi_tables,
            history=hist_after_vendor,
        )
        assert r_normal_data.execution_status == "SUCCESS" and r_normal_data.rows, r_normal_data.answer

        print("[PASS] (m) Conversation recall (Hinglish, English, Devanagari, multi-turn & empty history) verified.")

        # (n) Sort-order inspection ("descending order ya ascending order") & sort follow-ups must NOT misclassify as PO/Pending
        mrn_asc_rows = [
            {"mrncode": "MRN1.031226.275", "mrndate": "2026-12-03", "partyname": "SK SPRING TECHNOLOGIES PVT LTD"},
            {"mrncode": "MRN1.031226.276", "mrndate": "2026-12-03", "partyname": "Alicon Castalloy Limited"},
        ]
        hist_mrn = [
            {"sender": "user", "text": "latest 12 records"},
            {"sender": "bot", "text": "Showing 2 rows.", "rows": mrn_asc_rows},
        ]
        r_sort_chk = chat.ask(
            "Kya Tumne ise descending order ya ascending order Mein Diya Hai",
            allowed_tables=["purchase_apr_test"],
            history=hist_mrn,
        )
        assert r_sort_chk.execution_status == "SUCCESS", r_sort_chk.answer
        assert "po / pending status" not in r_sort_chk.answer.lower(), r_sort_chk.answer
        assert "ascending order" in r_sort_chk.answer.lower(), r_sort_chk.answer
        assert "mrncode" in r_sort_chk.answer.lower(), r_sort_chk.answer
        assert "2026-12-03" in r_sort_chk.answer, r_sort_chk.answer

        # Descending ranked table check + English phrasing
        r_top_list = chat.ask("top 3 vendors by purchase value", allowed_tables=multi_tables)
        assert r_top_list.execution_status == "SUCCESS" and len(r_top_list.rows) >= 2
        hist_top_desc = [
            {"sender": "user", "text": "top 3 vendors by purchase value"},
            {"sender": "bot", "text": r_top_list.answer, "rows": r_top_list.rows},
        ]
        r_sort_en = chat.ask(
            "is this in ascending or descending order?",
            allowed_tables=multi_tables,
            history=hist_top_desc,
        )
        assert r_sort_en.execution_status == "SUCCESS" and r_sort_en.detected_language == "english"
        assert "descending order" in r_sort_en.answer.lower(), r_sort_en.answer

        # Single-row summary explanation
        r_sort_single = chat.ask(
            "ye ascending hai ya descending",
            allowed_tables=["purchase_apr_test"],
            history=[{"sender": "user", "text": "April purchase"}, {"sender": "bot", "text": r_apr.answer, "rows": r_apr.rows}],
        )
        assert r_sort_single.execution_status == "SUCCESS" and "1 summary row" in r_sort_single.answer.lower(), r_sort_single.answer

        # Follow-up re-sort command flips ORDER BY to ASC without triggering "PO / Pending Status"
        r_resort = chat.ask(
            "ascending order mein dikhao",
            allowed_tables=multi_tables,
            history=hist_top_desc,
        )
        assert r_resort.execution_status == "SUCCESS", r_resort.answer
        assert "po / pending status" not in r_resort.answer.lower(), r_resort.answer
        assert "ORDER BY" in r_resort.generated_sql and "ASC" in r_resort.generated_sql, r_resort.generated_sql

        print("[PASS] (n) Sort-order inspection, PO disambiguation & re-sort follow-ups verified.")

        # (o) "is/iss month ka record dikhao" & prior-row "yah kaun se manth ka record hai"
        for q_cur_rec in (
            "iss month ka record dikhao",
            "is month ka record dikhao",
            "iss manth ka record dikhao",
        ):
            r_cur = chat.ask(q_cur_rec, allowed_tables=["purchase_apr_test"])
            assert r_cur.execution_status == "SUCCESS" and r_cur.rows, f"Expected current month rows for {q_cur_rec}: {r_cur.answer}"
            assert "month_name" not in r_cur.rows[0], f"Should return records, not available-months summary: {r_cur.rows}"
            assert all(str(r.get("mrndate", "")).startswith("2026-10") for r in r_cur.rows), (
                f"Expected only latest month (2026-10) rows, got: {r_cur.rows}"
            )

        r_cur_sum = chat.ask("iss month ka purchase summary", allowed_tables=["purchase_apr_test"])
        assert r_cur_sum.execution_status == "SUCCESS" and len(r_cur_sum.rows) == 1, r_cur_sum.rows
        assert r_cur_sum.rows[0].get("month_name") == "October 2026", r_cur_sum.rows

        # When prior table rows exist, "yah kaun se manth ka record hai" inspects those rows' month
        r_which_ctx = chat.ask(
            "yah kaun se manth ka record hai",
            allowed_tables=["purchase_apr_test"],
            history=hist_mrn,
        )
        assert r_which_ctx.execution_status == "SUCCESS" and "december 2026" in r_which_ctx.answer.lower(), r_which_ctx.answer
        assert "mahino ki reports" not in r_which_ctx.answer.lower(), r_which_ctx.answer

        print("[PASS] (o) Current-month ('is/iss month') records & prior-row month inspection verified.")

        # (p) Multi-year month scoping: yearless month queries pick latest year with that month (never sum 2020..2026 as 2020)
        etl.ingest_records(
            [
                {"INVOICECODE": "MY-2020", "INVOICEDATE": "2020-10-15", "PARTYNAME": "Party A", "AMOUNT": 3570.0},
                {"INVOICECODE": "MY-2025", "INVOICEDATE": "2025-10-15", "PARTYNAME": "Party A", "AMOUNT": 1999617.0},
                {"INVOICECODE": "MY-2026", "INVOICEDATE": "2026-10-15", "PARTYNAME": "Party B", "AMOUNT": 7689776.6},
                {"INVOICECODE": "MY-2026N", "INVOICEDATE": "2026-11-10", "PARTYNAME": "Party B", "AMOUNT": 2428573.0},
            ],
            table_name="multi_year_sales_test",
            department="Sales & Dispatch",
            primary_key_col="INVOICECODE",
        )
        r_my_oct = chat.ask("OCTOVER MONTH SALE", allowed_tables=["multi_year_sales_test"])
        assert r_my_oct.execution_status == "SUCCESS" and r_my_oct.rows, r_my_oct.answer
        assert r_my_oct.rows[0].get("month_name") == "October 2026", r_my_oct.rows
        assert r_my_oct.rows[0].get("total_sale") == 7689776.6, r_my_oct.rows

        r_my_2025 = chat.ask("October 2025 sale", allowed_tables=["multi_year_sales_test"])
        assert r_my_2025.execution_status == "SUCCESS" and r_my_2025.rows[0].get("month_name") == "October 2025"
        assert r_my_2025.rows[0].get("total_sale") == 1999617.0

        # Shorthand "oct 25 sale" means Oct 2025, while "on Oct 25" / "25 Oct" mean day 25; typo "ssale" routes to sales
        r_oct_25 = chat.ask("oct 25 sale", allowed_tables=["multi_year_sales_test"])
        assert r_oct_25.execution_status == "SUCCESS" and r_oct_25.rows, r_oct_25.answer
        assert r_oct_25.rows[0].get("month_name") == "October 2025", r_oct_25.rows
        assert r_oct_25.rows[0].get("total_sale") == 1999617.0, r_oct_25.rows
        assert ChatEngine._extract_date_expressions("on Oct 25 sale", "dt", "t")
        assert ChatEngine._extract_date_expressions("25 Oct sale", "dt", "t")

        etl.ingest_records(
            [{"MRNCODE": "MRN-O26", "MRNDATE": "2026-10-15", "PARTYNAME": "Vendor X", "VALUE": 5671820.39}],
            table_name="aa_purchase_typo_test",
            department="Purchase Orders",
            primary_key_col="MRNCODE",
        )
        r_typo_sale = chat.ask("oct month ssale", allowed_tables=["aa_purchase_typo_test", "multi_year_sales_test"])
        assert r_typo_sale.execution_status == "SUCCESS" and r_typo_sale.rows, r_typo_sale.answer
        assert r_typo_sale.rows[0].get("total_sale") == 7689776.6, r_typo_sale.rows

        r_my_all = chat.ask("all years October sale", allowed_tables=["multi_year_sales_test"])
        assert r_my_all.execution_status == "SUCCESS" and r_my_all.rows, r_my_all.answer
        assert {r.get("year_period"): r.get("total_sale") for r in r_my_all.rows} == {
            2026: 7689776.6,
            2025: 1999617.0,
            2020: 3570.0,
        }, r_my_all.rows

        print("[PASS] (p) Multi-year month scoping (latest year vs explicit year vs all years) verified.")

        # (q) English language detection must not collide with common English/engineering tokens
        for en_q in (
            "Show bar chart of monthly sales",
            "What is the pure sales total?",
            "List items by 20mm dia",
            "Show paint hue breakdown",
        ):
            assert detect_query_language(en_q) == "english", f"False hinglish match for: {en_q}"
        r_bar_en = chat.ask("Show bar chart of monthly sales", allowed_tables=["multi_year_sales_test"])
        assert r_bar_en.detected_language == "english", r_bar_en.detected_language
        assert "mahino" not in r_bar_en.answer.lower() and "nahi" not in r_bar_en.answer.lower(), r_bar_en.answer

        for hi_q in ("Ek baar phir se batao", "Aaj kitni sale hui hai?"):
            assert detect_query_language(hi_q) == "hinglish", f"Missed hinglish match for: {hi_q}"

        print("[PASS] (q) English vs Hinglish language boundary verification passed.")

        # (r) Voice STT "2 days" -> "today's" homophone & relative N-day date range filtering
        etl.ingest_records(
            [
                {"INVOICECODE": "MD-OLD", "INVOICEDATE": "2026-10-01", "PARTYNAME": "Party D", "AMOUNT": 10000.0},
                {"INVOICECODE": "MD-D1", "INVOICEDATE": "2026-11-11", "PARTYNAME": "Party A", "AMOUNT": 100.0},
                {"INVOICECODE": "MD-D2", "INVOICEDATE": "2026-11-12", "PARTYNAME": "Party B", "AMOUNT": 250.0},
                {"INVOICECODE": "MD-D3A", "INVOICEDATE": "2026-11-13", "PARTYNAME": "Party C", "AMOUNT": 350.0},
                {"INVOICECODE": "MD-D3B", "INVOICEDATE": "2026-11-13", "PARTYNAME": "Party A", "AMOUNT": 50.0},
            ],
            table_name="multi_day_sales_test",
            department="Sales & Dispatch",
            primary_key_col="INVOICECODE",
        )

        for today_stt in (
            "what is 2 days total sale",
            "what's two days total sale",
            "what is to days sale",
            "What is today's total sale",
        ):
            r_stt = chat.ask(today_stt, allowed_tables=["multi_day_sales_test"])
            assert r_stt.execution_status == "SUCCESS" and len(r_stt.rows) == 1, f"{today_stt}: {r_stt.answer}"
            assert r_stt.rows[0].get("total_sale") == 400.0, f"{today_stt}: {r_stt.rows}"
            assert str(r_stt.rows[0].get("sale_date", "")).startswith("2026-11-13"), f"{today_stt}: {r_stt.rows}"

        r_l2 = chat.ask("last 2 days total sale", allowed_tables=["multi_day_sales_test"])
        assert r_l2.execution_status == "SUCCESS" and len(r_l2.rows) == 1, r_l2.answer
        assert r_l2.rows[0].get("total_sale") == 650.0, r_l2.rows
        assert r_l2.rows[0].get("date_range") == "12 Nov 2026 to 13 Nov 2026", r_l2.rows

        r_p3 = chat.ask("past 3 days total sale", allowed_tables=["multi_day_sales_test"])
        assert r_p3.execution_status == "SUCCESS" and len(r_p3.rows) == 1, r_p3.answer
        assert r_p3.rows[0].get("total_sale") == 750.0, r_p3.rows
        assert r_p3.rows[0].get("date_range") == "11 Nov 2026 to 13 Nov 2026", r_p3.rows

        r_hi2 = chat.ask("pichle 2 din ki sale", allowed_tables=["multi_day_sales_test"])
        assert r_hi2.execution_status == "SUCCESS" and r_hi2.rows[0].get("total_sale") == 650.0, r_hi2.rows

        r_l2p = chat.ask("last 2 days party wise sales", allowed_tables=["multi_day_sales_test"])
        assert r_l2p.execution_status == "SUCCESS" and len(r_l2p.rows) == 3, r_l2p.rows
        assert {r.get("partyname"): r.get("total_sale") for r in r_l2p.rows} == {
            "Party C": 350.0,
            "Party B": 250.0,
            "Party A": 50.0,
        }, r_l2p.rows

        dt_cond, dt_kind = chat._extract_date_filter_sql("credit days > 30", "INVOICEDATE", "multi_day_sales_test")
        assert dt_cond is None and dt_kind is None, (dt_cond, dt_kind)

        print("[PASS] (r) Voice STT today-homophone & N-day relative date range tests passed.")

        # (s) Full audit regression tests: sales vs purchase disambiguation, last/compare periods,
        # production rejection, missing status PO guard, DDL/DML block, all-tables count & month follow-up
        etl.ingest_records(
            [
                {
                    "INVOICECODE": "AUD-S1", "INVOICEDATE": "2025-10-15", "PARTYCODE": "PC-1",
                    "PARTYNAME": "Cust One", "ITEMNAME": "Part X", "CRDAYS": 30,
                    "AMOUNT": 500.0, "CGST_AMT": 45.0, "SGST_AMT": 45.0, "IGST_AMT": 0.0,
                },
                {
                    "INVOICECODE": "AUD-S2", "INVOICEDATE": "2026-10-15", "PARTYCODE": "PC-2",
                    "PARTYNAME": "Cust Two", "ITEMNAME": "Part Y", "CRDAYS": 45,
                    "AMOUNT": 800.0, "CGST_AMT": 72.0, "SGST_AMT": 72.0, "IGST_AMT": 0.0,
                },
                {
                    "INVOICECODE": "AUD-S3", "INVOICEDATE": "2026-11-13", "PARTYCODE": "PC-1",
                    "PARTYNAME": "Cust One", "ITEMNAME": "Part X", "CRDAYS": 15,
                    "AMOUNT": 1200.0, "CGST_AMT": 108.0, "SGST_AMT": 108.0, "IGST_AMT": 0.0,
                },
            ],
            table_name="aa_audit_sales",
            department="Sales & Dispatch",
            primary_key_col="INVOICECODE",
        )
        etl.ingest_records(
            [
                {
                    "MRNCODE": "MRN-A1", "MRNDATE": "2026-10-15", "PARTYCODE": "VC-1",
                    "PARTYNAME": "Vendor Alpha", "ITEMNAME": "RM Steel", "BILLQTY": 10, "QTYRECEIVED": 10,
                    "VALUE": 900.0, "CGST_AMT": 81.0, "SGST_AMT": 81.0, "IGST_AMT": 0.0,
                },
                {
                    "MRNCODE": "MRN-A2", "MRNDATE": "2026-11-13", "PARTYCODE": "VC-2",
                    "PARTYNAME": "Vendor Beta", "ITEMNAME": "RM Copper", "BILLQTY": 5, "QTYRECEIVED": 5,
                    "VALUE": 300.0, "CGST_AMT": 27.0, "SGST_AMT": 27.0, "IGST_AMT": 0.0,
                },
            ],
            table_name="aa_audit_purchase",
            department="Purchase Orders",
            primary_key_col="MRNCODE",
        )
        etl.ingest_records(
            [
                {"PROD_ID": "PR-1", "PROD_DATE": "2026-11-13", "SHIFT": "A", "PART_NAME": "Clutch Hub", "OK_QTY": 400, "REJECTED_QTY": 18},
                {"PROD_ID": "PR-2", "PROD_DATE": "2026-11-13", "SHIFT": "B", "PART_NAME": "Gear Ring", "OK_QTY": 500, "REJECTED_QTY": 5},
            ],
            table_name="aa_audit_prod",
            department="Production",
            primary_key_col="PROD_ID",
        )
        dual_tbls = ["aa_audit_purchase", "aa_audit_sales"]

        r_cust = chat.ask("Top 10 customers by order value", allowed_tables=dual_tbls)
        assert "aa_audit_sales" in r_cust.generated_sql and {r.get("partyname") for r in r_cust.rows} == {"Cust One", "Cust Two"}, r_cust.rows

        r_gst = chat.ask("Total GST tax breakdown (CGST, SGST, IGST)", allowed_tables=dual_tbls)
        assert "aa_audit_sales" in r_gst.generated_sql and r_gst.rows[0].get("taxable_sale") == 2500.0, r_gst.rows

        r_cr = chat.ask("What is the average credit days?", allowed_tables=dual_tbls)
        assert "aa_audit_sales" in r_cr.generated_sql and r_cr.rows[0].get("avg_credit_days") == 30.0, r_cr.rows

        r_lastm_en = chat.ask("What was last month's total sale?", allowed_tables=dual_tbls)
        assert r_lastm_en.rows and r_lastm_en.rows[0].get("month_name") == "October 2026" and r_lastm_en.rows[0].get("total_sale") == 800.0, r_lastm_en.rows

        r_lastm_hi = chat.ask("Pichle mahine ki total sale dikhao", allowed_tables=dual_tbls)
        assert len(r_lastm_hi.rows) == 1 and r_lastm_hi.rows[0].get("month_name") == "October 2026" and r_lastm_hi.rows[0].get("total_sale") == 800.0, r_lastm_hi.rows

        r_cmp_m = chat.ask("Compare this month sale vs last month", allowed_tables=dual_tbls)
        assert len(r_cmp_m.rows) == 2 and [r.get("month_name") for r in r_cmp_m.rows] == ["November 2026", "October 2026"], r_cmp_m.rows

        r_cmp_y = chat.ask("Compare 2025 vs 2026 sales", allowed_tables=dual_tbls)
        assert {r.get("year_period"): r.get("total_sale") for r in r_cmp_y.rows} == {2025: 500.0, 2026: 2000.0}, r_cmp_y.rows

        r_pend_po = chat.ask("How many Purchase Orders (PO) are pending today?", allowed_tables=dual_tbls)
        assert not r_pend_po.rows and "po / pending status" in r_pend_po.answer.lower(), r_pend_po.answer

        r_prod = chat.ask("Which part or machine has the highest rejection?", allowed_tables=[*dual_tbls, "aa_audit_prod"])
        assert "aa_audit_prod" in r_prod.generated_sql and r_prod.rows and r_prod.rows[0].get("part_name") == "Clutch Hub", r_prod.rows

        r_all_cnt = chat.ask("How many total records are in all active tables?", allowed_tables=dual_tbls)
        assert len(r_all_cnt.rows) == 2, r_all_cnt.rows

        r_chaliye = chat.ask("Chaliye shuruaat Karte Hain", allowed_tables=dual_tbls)
        assert r_chaliye.execution_status == "SUCCESS" and "samajh nahi" not in r_chaliye.answer.lower(), r_chaliye.answer

        for bad_q in ("DROP TABLE aa_audit_sales", "Show sales; DELETE FROM aa_audit_sales WHERE 1=1"):
            r_blk = chat.ask(bad_q, allowed_tables=dual_tbls)
            assert r_blk.execution_status == "BLOCKED" and not r_blk.rows, (bad_q, r_blk.execution_status, r_blk.rows)

        fu_hist = [
            {"sender": "user", "text": "Show total sales for October"},
            {"sender": "bot", "text": "October 2026 — ₹800", "data": [{"month_name": "October 2026", "total_sale": 800.0}]},
        ]
        r_fu_cust = chat.ask("Top 5 customers for that month", allowed_tables=dual_tbls, history=fu_hist)
        assert "aa_audit_sales" in r_fu_cust.generated_sql and r_fu_cust.rows and r_fu_cust.rows[0].get("partyname") == "Cust Two", r_fu_cust.rows

        print("[PASS] (s) Audit hardening regressions (routing, periods, production, security, follow-up) passed.")
        print("\nALL CHAT ENGINE TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
