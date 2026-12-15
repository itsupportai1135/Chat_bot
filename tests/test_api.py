"""End-to-end FastAPI verification for auth, Admin approval, per-user dataset/column RBAC, upload & rollback."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth import UserContext, create_access_token
from backend.chat_engine import SQLGuardrailError, validate_sql_query
from backend.main import create_app


def _make_excel_bytes(df: pd.DataFrame, header: bool = True) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False, header=header, engine="openpyxl")
    buf.seek(0)
    return buf.read()


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        app = create_app(
            db_path=tmp / "api_test.duckdb",
            uploads_dir=tmp / "uploads",
            llm_provider="mock",
        )
        client = TestClient(app)

        # ------------------------------------------------------------------
        # (a) Full Application Auth Guard (401 without valid signed-in user)
        # ------------------------------------------------------------------
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/datasets").status_code == 401
        assert client.get("/api/dashboard-kpis").status_code == 401
        assert client.post("/api/chat", json={"question": "Show low stock items"}).status_code == 401
        assert client.post("/api/chat/feedback", json={"question": "hi", "is_helpful": True}).status_code == 401
        assert client.post("/api/tts", json={"text": "Hello", "lang": "en-IN", "gender": "male"}).status_code == 401
        assert client.get("/api/admin/users").status_code == 401

        store_bytes = _make_excel_bytes(
            pd.DataFrame(
                {
                    "Item Code": ["ITM-01", "ITM-02", "ITM-03"],
                    "Item Name": ["Steel Sheet", "Brass Nut", "Copper Coil"],
                    "Category": ["Raw Metal", "Fastener", "Raw Metal"],
                    "Current Stock": [15, 200, 8],
                    "Reorder Level": [20, 50, 15],
                }
            )
        )
        unauth_upload = client.post(
            "/api/upload-excel",
            files={"file": ("store.xlsx", store_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"department": "auto", "table_name": "auto", "primary_key_col": "auto"},
        )
        assert unauth_upload.status_code == 401
        assert client.get("/api/upload-history").status_code == 401
        assert client.post("/api/rollback/batch_fake").status_code == 401

        # Unknown / forged JWT user must be rejected with 401
        fake_token = create_access_token(UserContext(username="ghost_user", role="user"))
        assert client.get("/api/datasets", headers={"Authorization": f"Bearer {fake_token}"}).status_code == 401
        print("[PASS] (a) Full-app 401 protection on data, chat, TTS & admin routes verified.")

        # ------------------------------------------------------------------
        # (b) Admin Login & Dataset Uploads
        # ------------------------------------------------------------------
        bad_login = client.post("/auth/login", json={"username": "admin", "password": "wrong"})
        assert bad_login.status_code == 401

        admin_login = client.post("/auth/login", json={"username": "admin", "password": "admin123"})
        assert admin_login.status_code == 200
        admin_body = admin_login.json()
        assert admin_body["token_type"] == "bearer"
        assert admin_body["role"] == "admin"
        admin_headers = {"Authorization": f"Bearer {admin_body['access_token']}"}

        up_store = client.post(
            "/api/upload-excel",
            headers=admin_headers,
            files={"file": ("store_inventory.xlsx", store_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"department": "Store Inventory", "table_name": "store_inventory", "primary_key_col": "Item Code"},
        )
        assert up_store.status_code == 200, up_store.text
        assert up_store.json()["rows_inserted"] == 3

        banner_raw = pd.DataFrame(
            [
                [None, None, None, None],
                ["PO_Number", "Vendor_Name", "PO_Status", "Total_Amount"],
                ["PO-501", "Tata Steel", "Pending", 120000],
                ["PO-502", "Hindalco", "Closed", 85000],
            ]
        )
        po_banner_bytes = _make_excel_bytes(banner_raw, header=False)
        up_po = client.post(
            "/api/upload-excel",
            headers=admin_headers,
            files={"file": ("purchase_orders.xlsx", po_banner_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"department": "auto", "table_name": "auto", "primary_key_col": "auto"},
        )
        assert up_po.status_code == 200, up_po.text
        up_po_json = up_po.json()
        assert up_po_json["table_name"] == "purchase_orders"
        assert up_po_json["primary_key_col"] == "po_number"
        assert up_po_json["rows_inserted"] == 2
        print("[PASS] (b) Admin JWT login & multi-table Excel uploads verified.")

        # ------------------------------------------------------------------
        # (c) Employee ID Registration -> Pending Block -> Admin-Approved Data Scope
        # ------------------------------------------------------------------
        for weak_pw in ("password123", "PASSWORD@123", "Password@abc", "Password123"):
            weak_res = client.post(
                "/auth/register",
                json={
                    "full_name": "Weak Pass User",
                    "employee_id": "aci-999",
                    "email": "weak@alfacotec.com",
                    "password": weak_pw,
                    "requested_department": "purchase",
                },
            )
            assert weak_res.status_code == 400, f"Expected 400 for weak password '{weak_pw}', got {weak_res.status_code}"

        reg_res = client.post(
            "/auth/register",
            json={
                "full_name": "Rahul Sharma",
                "employee_id": "aci-101",
                "email": "rahul@alfacotec.com",
                "password": "Password@123",
                "requested_department": "purchase",
            },
        )
        assert reg_res.status_code == 201, reg_res.text
        reg_user = reg_res.json()["user"]
        assert reg_user["status"] == "pending"
        assert reg_user["employee_id"] == "ACI-101"
        uid = reg_user["user_id"]

        # Pending user cannot sign in until Admin approves
        pending_login = client.post("/auth/login", json={"employee_id": "ACI-101", "password": "Password@123"})
        assert pending_login.status_code == 403

        users_list = client.get("/api/admin/users", headers=admin_headers).json()
        assert users_list["pending_count"] == 1
        assert {d["table_name"] for d in users_list["available_datasets"]} == {"store_inventory", "purchase_orders"}

        # Admin approves Rahul strictly for purchase_orders ONLY, hiding total_amount column
        approve_res = client.post(
            f"/api/admin/users/{uid}/approve",
            headers=admin_headers,
            json={
                "role": "user",
                "access_mode": "selected",
                "allowed_tables": ["purchase_orders"],
                "hidden_columns": {"purchase_orders": ["total_amount"]},
                "can_view_dashboard": True,
                "can_use_chatbot": True,
            },
        )
        assert approve_res.status_code == 200, approve_res.text
        assert approve_res.json()["user"]["status"] == "approved"

        # Approved user logs in via Employee ID (case-insensitive) and returns Employee ID
        emp_login = client.post("/auth/login", json={"employee_id": "aci-101", "password": "Password@123"})
        assert emp_login.status_code == 200, emp_login.text
        assert emp_login.json()["employee_id"] == "ACI-101"

        # Email login also works cleanly
        user_login = client.post("/auth/login", json={"employee_id": "rahul@alfacotec.com", "password": "Password@123"})
        assert user_login.status_code == 200, user_login.text
        user_headers = {"Authorization": f"Bearer {user_login.json()['access_token']}"}
        assert user_login.json()["allowed_tables"] == ["purchase_orders"]

        # Non-admin JWT must receive 403 on all Admin endpoints
        assert client.get("/api/admin/users", headers=user_headers).status_code == 403
        assert client.get("/api/upload-history", headers=user_headers).status_code == 403
        assert client.post(f"/api/rollback/{up_po_json['batch_id']}", headers=user_headers).status_code == 403
        assert client.get("/api/datasets/purchase_orders/preview", headers=user_headers).status_code == 403
        assert client.get("/api/admin/reports", headers=user_headers).status_code == 403
        assert client.get("/api/admin/datasets/store_inventory/export", headers=user_headers).status_code == 403
        assert client.delete("/api/datasets/store_inventory", headers=user_headers).status_code == 403

        # Dashboard & Datasets only return Admin-approved table and visible columns
        ds_resp = client.get("/api/datasets", headers=user_headers).json()
        assert [d["table_name"] for d in ds_resp["datasets"]] == ["purchase_orders"]
        visible_po_cols = {c["column_name"] for c in ds_resp["datasets"][0]["columns"]}
        assert "total_amount" not in visible_po_cols
        assert "vendor_name" in visible_po_cols

        kpi_resp = client.get("/api/dashboard-kpis", headers=user_headers).json()
        assert kpi_resp["total_tables"] == 1
        assert kpi_resp["tables"][0]["table_name"] == "purchase_orders"
        assert all(ns["column"] != "total_amount" for ns in kpi_resp["tables"][0]["numeric_summaries"])

        # Guardrail blocks hidden columns & unauthorized tables
        try:
            validate_sql_query(
                "SELECT vendor_name, total_amount FROM purchase_orders;",
                allowed_tables=["purchase_orders"],
                hidden_columns={"purchase_orders": {"total_amount"}},
            )
            raise AssertionError("Guardrail failed to block hidden column!")
        except SQLGuardrailError:
            pass

        try:
            validate_sql_query("SELECT * FROM purchase_orders;", allowed_tables=["purchase_orders"], hidden_columns={"purchase_orders": {"total_amount"}})
            raise AssertionError("Guardrail failed to block SELECT * when columns are hidden!")
        except SQLGuardrailError:
            pass

        # Chatbot queries approved purchase data cleanly, and never leaks SQL to non-admin
        po_chat = client.post("/api/chat", headers=user_headers, json={"question": "How many pending POs?"})
        assert po_chat.status_code == 200
        assert po_chat.json()["sql_used"] == ""

        # Live permission update by Admin takes effect immediately on existing JWT!
        patch_res = client.patch(
            f"/api/admin/users/{uid}",
            headers=admin_headers,
            json={
                "allowed_tables": ["store_inventory"],
                "hidden_columns": {},
                "can_view_dashboard": False,
                "can_use_chatbot": True,
            },
        )
        assert patch_res.status_code == 200
        assert client.get("/api/dashboard-kpis", headers=user_headers).status_code == 403

        store_chat = client.post("/api/chat", headers=user_headers, json={"question": "Show low stock items"})
        assert store_chat.status_code == 200
        assert store_chat.json()["execution_status"] == "SUCCESS"
        assert len(store_chat.json()["data"]) == 2

        # Disabling user immediately blocks existing token
        disable_res = client.patch(f"/api/admin/users/{uid}", headers=admin_headers, json={"status": "disabled"})
        assert disable_res.status_code == 200
        assert client.get("/auth/me", headers=user_headers).status_code == 403
        assert client.post("/api/chat", headers=user_headers, json={"question": "Show low stock items"}).status_code == 403

        # Non-admin cannot delete users; primary admin cannot be deleted; deleting user revokes active JWT immediately
        assert client.delete(f"/api/admin/users/{uid}", headers=user_headers).status_code == 403
        all_users_before = client.get("/api/admin/users", headers=admin_headers).json()["users"]
        primary_admin = next(u for u in all_users_before if u["username"] == "admin")
        assert client.delete(f"/api/admin/users/{primary_admin['user_id']}", headers=admin_headers).status_code == 400

        del_res = client.delete(f"/api/admin/users/{uid}", headers=admin_headers)
        assert del_res.status_code == 200 and del_res.json()["deleted"] is True
        assert client.get("/auth/me", headers=user_headers).status_code == 401
        assert client.post("/api/chat", headers=user_headers, json={"question": "Show low stock items"}).status_code == 401
        assert client.get("/api/dashboard-kpis", headers=user_headers).status_code == 401
        assert all(u["user_id"] != uid for u in client.get("/api/admin/users", headers=admin_headers).json()["users"])
        assert client.delete(f"/api/admin/users/{uid}", headers=admin_headers).status_code == 404
        print("[PASS] (c) Registration, pending block, Admin approval, column hiding & live revocation/delete verified.")

        # ------------------------------------------------------------------
        # (d) Admin Export, Full Reports, Rollback & Dataset Delete
        # ------------------------------------------------------------------
        admin_chat = client.post("/api/chat", headers=admin_headers, json={"question": "Show low stock items"})
        assert admin_chat.status_code == 200
        chat_json = admin_chat.json()
        assert len(chat_json["data"]) == 2

        preview = client.get("/api/datasets/purchase_orders/preview", headers=admin_headers)
        assert preview.status_code == 200
        assert "po_number" in preview.json()["columns"]
        assert len(preview.json()["rows"]) == 2

        assert client.post("/api/export-excel", json={"columns": chat_json["columns"], "data": chat_json["data"]}).status_code == 401
        export_res = client.post(
            "/api/export-excel",
            headers=admin_headers,
            json={"columns": chat_json["columns"], "data": chat_json["data"]},
        )
        assert export_res.status_code == 200
        exported_df = pd.read_excel(io.BytesIO(export_res.content), engine="openpyxl")
        assert len(exported_df) == 2

        hist_res = client.get("/api/upload-history", headers=admin_headers)
        assert hist_res.status_code == 200
        assert len(hist_res.json()["history"]) == 2

        rb_res = client.post(f"/api/rollback/{up_po_json['batch_id']}", headers=admin_headers)
        assert rb_res.status_code == 200
        assert rb_res.json()["status"] == "ROLLED_BACK"
        assert rb_res.json()["rows_deleted"] == 2

        reports_res = client.get("/api/admin/reports", headers=admin_headers)
        assert reports_res.status_code == 200
        rep_json = reports_res.json()
        assert len(rep_json["datasets"]) == 2
        active_files = rep_json.get("active_excel_files", [])
        assert len(active_files) == 1
        assert active_files[0]["table_name"] == "store_inventory"
        assert active_files[0]["live_rows"] == 3
        assert active_files[0]["batch_id"] != up_po_json["batch_id"]

        ds_export = client.get("/api/admin/datasets/store_inventory/export", headers=admin_headers)
        assert ds_export.status_code == 200
        ds_export_df = pd.read_excel(io.BytesIO(ds_export.content), engine="openpyxl")
        assert len(ds_export_df) == 3

        all_rep = client.get("/api/admin/reports/export-all", headers=admin_headers)
        assert all_rep.status_code == 200
        xl = pd.ExcelFile(io.BytesIO(all_rep.content), engine="openpyxl")
        assert "Executive_Summary" in xl.sheet_names

        del_res = client.delete("/api/datasets/store_inventory", headers=admin_headers)
        assert del_res.status_code == 200
        assert del_res.json()["status"] == "DELETED"
        assert del_res.json()["rows_removed"] == 3
        after_ds = [d["table_name"] for d in client.get("/api/datasets", headers=admin_headers).json()["datasets"]]
        assert "store_inventory" not in after_ds

        print("[PASS] (d) Admin upload, full reports export, dataset delete & rollback verified.")

        # ------------------------------------------------------------------
        # (e) Case B: 3rd-Party ERP Push Ingestion API & Sandbox Key Lifecycle
        # ------------------------------------------------------------------
        assert client.get("/api/integrations/status").status_code == 401
        assert client.post(
            "/api/integrations/erp-sync",
            json={"table_name": "erp_api_sales", "records": [{"INVOICECODE": "I-1"}]},
        ).status_code == 401
        assert client.get(
            "/api/integrations/status",
            headers={"X-API-Key": "aci_sbx_invalid_key"},
        ).status_code == 401

        create_key_res = client.post(
            "/api/admin/integrations/clients",
            headers=admin_headers,
            json={"client_name": "ThirdParty ERP", "environment": "sandbox"},
        )
        assert create_key_res.status_code == 201, create_key_res.text
        api_client_info = create_key_res.json()["client"]
        sandbox_key = api_client_info["api_key"]
        assert sandbox_key.startswith("aci_sbx_")
        key_headers = {"X-API-Key": sandbox_key}

        status_res = client.get("/api/integrations/status", headers=key_headers)
        assert status_res.status_code == 200
        assert status_res.json()["client_name"] == "ThirdParty ERP"
        assert status_res.json()["environment"] == "sandbox"

        push_1 = client.post(
            "/api/integrations/erp-sync",
            headers=key_headers,
            json={
                "department": "Sales & Dispatch",
                "table_name": "api_sales_feed",
                "primary_key_col": "INVOICECODE",
                "sync_mode": "upsert",
                "records": [
                    {
                        "INVOICECODE": "API-001",
                        "INVOICEDATE": "2026-12-04",
                        "PARTYNAME": "Alpha Corp",
                        "GRANDTOTALRUPEE": 50000,
                    },
                    {
                        "INVOICECODE": "API-002",
                        "INVOICEDATE": "2026-12-05",
                        "PARTYNAME": "Beta Works",
                        "GRANDTOTALRUPEE": 75000,
                    },
                ],
            },
        )
        assert push_1.status_code == 200, push_1.text
        assert push_1.json()["rows_inserted"] == 2
        assert push_1.json()["rows_updated"] == 0

        # Incremental push updates API-002 and inserts API-003
        push_2 = client.post(
            "/api/integrations/erp-sync",
            headers=key_headers,
            json={
                "department": "Sales & Dispatch",
                "table_name": "api_sales_feed",
                "primary_key_col": "INVOICECODE",
                "sync_mode": "upsert",
                "records": [
                    {
                        "INVOICECODE": "API-002",
                        "INVOICEDATE": "2026-12-05",
                        "PARTYNAME": "Beta Works",
                        "GRANDTOTALRUPEE": 80000,
                    },
                    {
                        "INVOICECODE": "API-003",
                        "INVOICEDATE": "2026-12-05",
                        "PARTYNAME": "Gamma Steels",
                        "GRANDTOTALRUPEE": 25000,
                    },
                ],
            },
        )
        assert push_2.status_code == 200, push_2.text
        assert push_2.json()["rows_inserted"] == 1
        assert push_2.json()["rows_updated"] == 1

        clients_meta = client.get("/api/admin/integrations/clients", headers=admin_headers).json()
        assert clients_meta["clients"][0]["total_pushes"] == 2
        assert len(clients_meta["recent_syncs"]) == 2

        kpi_after_sync = client.get("/api/dashboard-kpis", headers=admin_headers).json()
        synced_tbl = next(t for t in kpi_after_sync["tables"] if t["table_name"] == "api_sales_feed")
        assert synced_tbl["row_count"] == 3
        assert synced_tbl["numeric_summaries"][0]["sum"] == 155000.0
        assert any(m["value"] == "2026-12" and m["label"] == "December 2026" for m in synced_tbl["available_filters"]["months"])

        kpi_dec = client.get("/api/dashboard-kpis?month=December", headers=admin_headers)
        assert kpi_dec.status_code == 200
        dec_tbl = next(t for t in kpi_dec.json()["tables"] if t["table_name"] == "api_sales_feed")
        assert dec_tbl["row_count"] == 3
        kpi_nov = client.get("/api/dashboard-kpis?month=November", headers=admin_headers)
        assert kpi_nov.status_code == 200
        nov_tbl = next(t for t in kpi_nov.json()["tables"] if t["table_name"] == "api_sales_feed")
        assert nov_tbl["row_count"] == 0
        assert client.get("/api/dashboard-kpis?month=notamonth", headers=admin_headers).status_code == 400

        # Revoking the API key immediately blocks pushes
        rev_res = client.patch(
            f"/api/admin/integrations/clients/{api_client_info['client_id']}",
            headers=admin_headers,
            json={"status": "revoked"},
        )
        assert rev_res.status_code == 200
        assert client.post(
            "/api/integrations/erp-sync",
            headers=key_headers,
            json={"table_name": "api_sales_feed", "records": [{"INVOICECODE": "API-004"}]},
        ).status_code == 403
        print("[PASS] (e) Case B 3rd-party ERP JSON push, upsert, dashboard sync & API key revocation verified.")
        print("\nALL FASTAPI END-TO-END TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
