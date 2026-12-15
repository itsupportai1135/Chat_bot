"""Verification tests for multi-branch isolation (Alfa Cotec ERP vs HRBL ALFA COTEC)."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile

import duckdb
from fastapi.testclient import TestClient
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.chat_engine import SQLGuardrailError, validate_sql_query
from backend.main import create_app


def _make_excel_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False, engine="openpyxl")
    buf.seek(0)
    return buf.read()


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "branch_test.duckdb"
        app = create_app(db_path=db_path, uploads_dir=tmp / "uploads", llm_provider="mock")
        client = TestClient(app)

        # Verify both DuckDB schemas exist on initialization
        with duckdb.connect(str(db_path), read_only=True) as conn:
            schemas = {
                r[0]
                for r in conn.execute("SELECT schema_name FROM information_schema.schemata;").fetchall()
            }
            assert "alfa_cotec_erp" in schemas
            assert "hrbl_alfa_cotec" in schemas

        admin_login = client.post("/auth/login", json={"username": "admin", "password": "admin123"}).json()
        admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}

        # Upload identically structured Sales Excel files separately into Alfa Cotec ERP and HRBL ALFA COTEC
        alfa_sales = _make_excel_bytes(
            pd.DataFrame(
                {
                    "Invoice_No": ["ACI-001", "ACI-002"],
                    "Invoice_Date": ["2026-12-04", "2026-12-05"],
                    "Party_Name": ["Alfa Customer A", "Alfa Customer B"],
                    "Amount": [100000.0, 50000.0],
                }
            )
        )
        hrbl_sales = _make_excel_bytes(
            pd.DataFrame(
                {
                    "Invoice_No": ["HRBL-001", "HRBL-002"],
                    "Invoice_Date": ["2026-12-04", "2026-12-05"],
                    "Party_Name": ["HRBL Customer X", "HRBL Customer Y"],
                    "Amount": [25000.0, 15000.0],
                }
            )
        )

        up_alfa = client.post(
            "/api/upload-excel",
            headers=admin_headers,
            files={"file": ("daily_sales.xlsx", alfa_sales, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"branch": "alfa_cotec_erp", "department": "auto", "table_name": "auto", "primary_key_col": "auto"},
        )
        assert up_alfa.status_code == 200, up_alfa.text
        assert up_alfa.json()["branch"] == "alfa_cotec_erp"
        assert up_alfa.json()["table_name"] == "daily_sales"

        # Auto-upload into HRBL with identical columns MUST create a separate table in hrbl_alfa_cotec schema
        up_hrbl = client.post(
            "/api/upload-excel",
            headers=admin_headers,
            files={"file": ("daily_sales.xlsx", hrbl_sales, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"branch": "hrbl_alfa_cotec", "department": "auto", "table_name": "auto", "primary_key_col": "auto"},
        )
        assert up_hrbl.status_code == 200, up_hrbl.text
        assert up_hrbl.json()["branch"] == "hrbl_alfa_cotec"
        assert up_hrbl.json()["table_name"] == "daily_sales"
        assert up_hrbl.json()["rows_inserted"] == 2
        assert up_hrbl.json()["rows_updated"] == 0  # must NOT merge with Alfa Cotec!

        # Verify physical isolation inside DuckDB schemas
        with duckdb.connect(str(db_path), read_only=True) as conn:
            alfa_sum = conn.execute("SELECT SUM(amount) FROM alfa_cotec_erp.daily_sales;").fetchone()[0]
            hrbl_sum = conn.execute("SELECT SUM(amount) FROM hrbl_alfa_cotec.daily_sales;").fetchone()[0]
            assert float(alfa_sum) == 150000.0
            assert float(hrbl_sum) == 40000.0

        # Dashboard KPIs must be strictly isolated per branch
        kpi_alfa = client.get("/api/dashboard-kpis?branch=alfa_cotec_erp", headers=admin_headers).json()
        kpi_hrbl = client.get("/api/dashboard-kpis?branch=hrbl_alfa_cotec", headers=admin_headers).json()
        assert kpi_alfa["tables"][0]["numeric_summaries"][0]["sum"] == 150000.0
        assert kpi_hrbl["tables"][0]["numeric_summaries"][0]["sum"] == 40000.0

        # Chatbot queries & learned memory must stay isolated per branch
        chat_alfa = client.post(
            "/api/chat",
            headers=admin_headers,
            json={"branch": "alfa_cotec_erp", "question": "What is total sale?"},
        )
        chat_hrbl = client.post(
            "/api/chat",
            headers=admin_headers,
            json={"branch": "hrbl_alfa_cotec", "question": "What is total sale?"},
        )
        assert chat_alfa.status_code == 200 and chat_hrbl.status_code == 200
        assert "1,50,000" in chat_alfa.json()["answer"] or "150000" in str(chat_alfa.json()["data"])
        assert "40,000" in chat_hrbl.json()["answer"] or "40000" in str(chat_hrbl.json()["data"])

        # Cross-branch SQL access must be blocked by SQL guardrail
        try:
            validate_sql_query(
                "SELECT * FROM alfa_cotec_erp.daily_sales;",
                allowed_tables=["daily_sales"],
                branch="hrbl_alfa_cotec",
            )
            raise AssertionError("Cross-branch SQL reference was not blocked!")
        except SQLGuardrailError:
            pass

        # Staff user assigned strictly to HRBL ALFA COTEC cannot access Alfa Cotec ERP
        reg = client.post(
            "/auth/register",
            json={
                "full_name": "HRBL Staff",
                "employee_id": "HRBL-101",
                "email": "hrbl101@alfacotec.com",
                "password": "Password@123",
                "requested_department": "sales",
                "requested_branch": "hrbl_alfa_cotec",
            },
        )
        assert reg.status_code == 201
        uid = reg.json()["user"]["user_id"]

        client.post(
            f"/api/admin/users/{uid}/approve",
            headers=admin_headers,
            json={
                "role": "user",
                "access_mode": "selected",
                "allowed_branches": ["hrbl_alfa_cotec"],
                "allowed_tables": ["hrbl_alfa_cotec.daily_sales"],
                "hidden_columns": {"hrbl_alfa_cotec.daily_sales": ["amount"]},
                "can_view_dashboard": True,
                "can_use_chatbot": True,
            },
        )
        staff_login = client.post("/auth/login", json={"employee_id": "HRBL-101", "password": "Password@123"}).json()
        staff_headers = {"Authorization": f"Bearer {staff_login['access_token']}"}
        assert staff_login["allowed_branches"] == ["hrbl_alfa_cotec"]

        # HRBL succeeds (and hides 'amount' column), Alfa Cotec ERP returns 403 Forbidden
        assert client.get("/api/datasets?branch=alfa_cotec_erp", headers=staff_headers).status_code == 403
        assert client.get("/api/dashboard-kpis?branch=alfa_cotec_erp", headers=staff_headers).status_code == 403
        assert client.post("/api/chat", headers=staff_headers, json={"branch": "alfa_cotec_erp", "question": "hi"}).status_code == 403

        hrbl_ds = client.get("/api/datasets?branch=hrbl_alfa_cotec", headers=staff_headers)
        assert hrbl_ds.status_code == 200
        hrbl_cols = {c["column_name"] for c in hrbl_ds.json()["datasets"][0]["columns"]}
        assert "amount" not in hrbl_cols
        assert "party_name" in hrbl_cols

        # Deleting HRBL dataset must NOT remove Alfa Cotec ERP dataset of the same table name
        del_hrbl = client.delete("/api/datasets/daily_sales?branch=hrbl_alfa_cotec", headers=admin_headers)
        assert del_hrbl.status_code == 200
        assert len(client.get("/api/datasets?branch=alfa_cotec_erp", headers=admin_headers).json()["datasets"]) == 1
        assert len(client.get("/api/datasets?branch=hrbl_alfa_cotec", headers=admin_headers).json()["datasets"]) == 0

        print("ALL MULTI-BRANCH ISOLATION TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
