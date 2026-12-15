"""Verification tests for daily self-learning memory, glossary teaching, feedback loop, and unseen queries."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth import UserContext, create_access_token
from backend.chat_engine import ChatEngine, SQLGuardrailError
from backend.etl_engine import ETLEngine
from backend.main import create_app


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "learning_test.duckdb"
        etl = ETLEngine(db_path=db_path)

        # Seed Store Inventory + Sales Orders with unseen column names (warehouse_location, unit_cost, region)
        store_xlsx = tmp / "store.xlsx"
        pd.DataFrame(
            {
                "Item_Code": ["ITM-001", "ITM-002", "ITM-003", "ITM-004"],
                "Item_Name": ["MS Steel Rod", "Hydraulic Oil 68", "Copper Coil", "Bearing 6205"],
                "Category": ["Raw Metal", "Lubricant", "Electrical", "Mechanical"],
                "Warehouse_Location": ["Rack-A1", "Drum-D1", "Rack-B1", "Rack-A1"],
                "Current_Stock": [15, 120, 45, 8],
                "Reorder_Level": [30, 50, 40, 20],
                "Unit_Cost": [520.0, 240.0, 780.0, 310.0],
            }
        ).to_excel(store_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(store_xlsx, "store_inventory", "Store Inventory", "Item_Code")

        sales_xlsx = tmp / "sales.xlsx"
        pd.DataFrame(
            {
                "SO_Number": ["SO-101", "SO-102", "SO-103"],
                "SO_Date": ["2026-11-28", "2026-11-29", "2026-11-30"],
                "Customer_Name": ["Bosch India", "Bajaj Auto", "Bosch India"],
                "Item_Code": ["ITM-001", "ITM-002", "ITM-003"],
                "Region": ["West", "North", "West"],
                "Total_Amount": [28000.0, 54000.0, 42000.0],
            }
        ).to_excel(sales_xlsx, index=False, engine="openpyxl")
        etl.ingest_file(sales_xlsx, "sales_orders", "Sales & Dispatch", "SO_Number")

        chat = ChatEngine(db_path=db_path, llm_provider="mock")

        # ------------------------------------------------------------------
        # 1. Unseen Questions in Offline/Mock Mode (columns, values, groupings, joins)
        # ------------------------------------------------------------------
        r_val = chat.ask("Hydraulic Oil 68 ka current_stock kitna hai?")
        assert r_val.execution_status == "SUCCESS", r_val.error
        assert len(r_val.rows) == 1
        assert r_val.rows[0].get("current_stock") == 120 or r_val.rows[0].get("sum_current_stock") == 120.0

        r_grp = chat.ask("warehouse_location wise current_stock")
        assert r_grp.execution_status == "SUCCESS", r_grp.error
        assert len(r_grp.rows) >= 2
        assert "warehouse_location" in r_grp.rows[0]

        r_reg = chat.ask("region wise sales")
        assert r_reg.execution_status == "SUCCESS", r_reg.error
        assert any(row.get("region") == "West" for row in r_reg.rows)

        r_avg = chat.ask("average unit_cost")
        assert r_avg.execution_status == "SUCCESS", r_avg.error
        assert "avg_unit_cost" in r_avg.rows[0]
        assert abs(float(r_avg.rows[0]["avg_unit_cost"]) - 462.5) < 0.1

        r_cust = chat.ask("Bosch India ke total sales kitne hain?")
        assert r_cust.execution_status == "SUCCESS", r_cust.error
        assert float(r_cust.rows[0]["total_sale"]) == 70000.0

        r_join = chat.ask("Join store and sales orders across item_code")
        assert r_join.execution_status == "SUCCESS", r_join.error
        assert len(r_join.rows) >= 3
        print("[PASS] 1. Unseen questions (values, dynamic group-by, numeric agg, cross-table join) verified.")

        # ------------------------------------------------------------------
        # 2. In-Chat Teaching + Glossary Enrichment
        # ------------------------------------------------------------------
        r_teach = chat.ask("Yaad rakho: kachcha maal matlab Raw Metal", actor="admin")
        assert r_teach.execution_status == "SUCCESS"
        assert r_teach.learned_from == "chat_taught"

        r_use_term = chat.ask("kachcha maal category me kitne items hain?")
        assert r_use_term.execution_status == "SUCCESS", r_use_term.error
        assert r_use_term.learned_from == "glossary"
        assert r_use_term.rows[0].get("unique_items") == 1 or len(r_use_term.rows) == 1
        print("[PASS] 2. In-chat teaching & learned glossary enrichment verified.")

        # ------------------------------------------------------------------
        # 3. Daily Memory Recording, Thumbs-Up Reuse, Thumbs-Down Flagging & RBAC
        # ------------------------------------------------------------------
        assert r_reg.memory_id is not None
        fb_up = chat.record_feedback(
            question="region wise sales",
            memory_id=r_reg.memory_id,
            is_helpful=True,
            actor="management",
        )
        assert fb_up["verified"] is True

        r_reg_repeat = chat.ask("region wise sales")
        assert r_reg_repeat.execution_status == "SUCCESS"
        assert r_reg_repeat.learned_from == "verified_memory"

        # RBAC check: store_user must NOT reuse sales_orders verified memory!
        r_rbac = chat.ask("region wise sales", actor="store_user", allowed_tables=["store_inventory"])
        assert r_rbac.learned_from != "verified_memory"

        # Thumbs-down must unverify auto/user-verified memory so it stops short-circuiting
        fb_down = chat.record_feedback(
            question="region wise sales",
            memory_id=r_reg.memory_id,
            is_helpful=False,
            correction_note="Exclude cancelled orders",
            actor="user",
        )
        assert fb_down["is_helpful"] is False
        r_after_down = chat.ask("region wise sales")
        assert r_after_down.learned_from != "verified_memory"
        print("[PASS] 3. Daily memory, feedback confidence, RBAC isolation & thumbs-down unverify verified.")

        # ------------------------------------------------------------------
        # 4. Few-Shot & Glossary Injection into LLM Prompt
        # ------------------------------------------------------------------
        captured_prompts: list[str] = []

        def spy_llm(_sys: str, user_prompt: str) -> str:
            captured_prompts.append(user_prompt)
            if "Active Database Schema:" in user_prompt:
                return "SELECT region, ROUND(SUM(COALESCE(total_amount, 0)), 2) AS total_sale FROM sales_orders GROUP BY 1;"
            return "West total sale is ₹70,000."

        llm_chat = ChatEngine(db_path=db_path, custom_llm_fn=spy_llm)
        llm_chat.teach_qa_pair(
            "West vs North sales breakdown",
            "SELECT region, SUM(COALESCE(total_amount, 0)) AS total_sale FROM sales_orders GROUP BY region;",
            actor="admin",
        )
        r_llm = llm_chat.ask("Give me kachcha maal and North region breakdown")
        assert r_llm.execution_status == "SUCCESS"
        assert any("Learned Company Terminology" in p for p in captured_prompts)
        assert any("Value Hints:" in p for p in captured_prompts)
        print("[PASS] 4. Glossary, learned memory few-shot & value hints injection into LLM verified.")

        # ------------------------------------------------------------------
        # 5. FastAPI Learning & Feedback Endpoints + Auth Protection
        # ------------------------------------------------------------------
        app = create_app(db_path=db_path, uploads_dir=tmp / "uploads", llm_provider="mock")
        client = TestClient(app)

        # System tables must remain blocked in SQL guardrail
        try:
            from backend.chat_engine import validate_sql_query
            validate_sql_query("SELECT * FROM learned_qa_memory;")
            raise AssertionError("Guardrail failed to block learned_qa_memory")
        except SQLGuardrailError:
            pass

        # Unauthenticated requests fail (401); approved non-admin gets 403 on Admin routes
        assert client.get("/api/admin/learning").status_code == 401
        assert client.post("/api/chat", json={"question": "What is total West region sales?"}).status_code == 401

        admin_tok = client.post("/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_tok}"}

        reg_staff = client.post(
            "/auth/register",
            json={
                "full_name": "Sales Viewer",
                "username": "sales_viewer",
                "email": "sales@alfacotec.com",
                "password": "Password@123",
                "requested_department": "sales",
            },
        )
        assert reg_staff.status_code == 201
        staff_id = reg_staff.json()["user"]["user_id"]
        client.post(
            f"/api/admin/users/{staff_id}/approve",
            headers=admin_headers,
            json={"role": "user", "access_mode": "selected", "allowed_tables": ["sales_orders"]},
        )
        staff_tok = client.post("/auth/login", json={"username": "sales_viewer", "password": "Password@123"}).json()["access_token"]
        staff_headers = {"Authorization": f"Bearer {staff_tok}"}
        assert client.get("/api/admin/learning", headers=staff_headers).status_code == 403

        teach_res = client.post(
            "/api/admin/learning/teach-qa",
            headers=admin_headers,
            json={
                "question": "What is total West region sales?",
                "sql_query": "SELECT ROUND(SUM(COALESCE(total_amount, 0)), 2) AS west_sale FROM sales_orders WHERE region = 'West';",
            },
        )
        assert teach_res.status_code == 200, teach_res.text
        assert teach_res.json()["preview_rows"][0]["west_sale"] == 70000.0

        chat_taught = client.post(
            "/api/chat",
            headers=staff_headers,
            json={"question": "What is total West region sales?"},
        )
        assert chat_taught.status_code == 200
        assert chat_taught.json()["learned_from"] == "verified_memory"
        assert chat_taught.json()["data"][0]["west_sale"] == 70000.0

        fb_api = client.post(
            "/api/chat/feedback",
            headers=staff_headers,
            json={
                "question": "What is total West region sales?",
                "memory_id": chat_taught.json()["memory_id"],
                "is_helpful": True,
            },
        )
        assert fb_api.status_code == 200
        assert fb_api.json()["verified"] is True

        summary_res = client.get("/api/admin/learning", headers=admin_headers)
        assert summary_res.status_code == 200
        summary = summary_res.json()
        assert summary["stats"]["total_learned_queries"] >= 1
        assert summary["stats"]["total_glossary_rules"] >= 1
        print("[PASS] 5. FastAPI learning, feedback, teach-qa & auth protection verified.")
        print("\nALL DAILY LEARNING & UNSEEN QUESTION TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
