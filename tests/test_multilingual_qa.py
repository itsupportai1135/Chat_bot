"""Automated 100+ Multilingual Q/A, Cross-Table, Edge-Case & Security UAT Test Suite."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys
import tempfile
from typing import Any

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth import get_allowed_tables
from backend.chat_engine import ChatEngine
from backend.etl_engine import ETLEngine

REPORT_PATH = Path(__file__).resolve().parent / "uat_report.csv"


def _seed_uat_datasets(tmp_dir: Path, db_path: Path) -> ETLEngine:
    """Create realistic Store, Purchase, and Sales Excel workbooks and ingest them via ETL."""
    etl = ETLEngine(db_path=db_path)

    # 1. Store Inventory (15 items, includes low stock, zero stock, and NULL remarks)
    store_df = pd.DataFrame(
        {
            "Item_Code": [f"ITM-{i:03d}" for i in range(1, 16)],
            "Item_Name": [
                "MS Steel Rod 12mm", "Copper Winding Wire", "Bearing 6205 ZZ", "Hydraulic Oil 68",
                "SS Bolt M10", "Aluminum Sheet 2mm", "V-Belt B48", "CNC Carbide Insert",
                "Industrial Grease", "PVC Conduit Pipe", "Brass Valve 1-inch", "Welding Electrode",
                "Gearbox Seal Kit", "Safety Gloves Pair", "Packaging Carton Box"
            ],
            "Category": [
                "Raw Metal", "Electrical", "Mechanical", "Lubricant",
                "Fastener", "Raw Metal", "Mechanical", "Tooling",
                "Lubricant", "Electrical", "Plumbing", "Consumable",
                "Mechanical", "Safety", "Packaging"
            ],
            "Warehouse_Location": [
                "Rack-A1", "Rack-B2", "Rack-C1", "Drum-D1",
                "Bin-E4", "Rack-A2", "Rack-C3", "Vault-F1",
                "Drum-D2", "Rack-B5", "Bin-E1", "Rack-G1",
                "Rack-C2", "Safety-S1", "Pack-P1"
            ],
            "Current_Stock": [15, 250, 8, 120, 0, 45, 12, 60, 18, 300, 6, 400, 4, 90, 500],
            "Reorder_Level": [30, 80, 20, 50, 100, 40, 15, 25, 20, 100, 15, 150, 10, 50, 200],
            "Unit_Cost": [520.0, 780.0, 310.0, 240.0, 12.0, 950.0, 185.0, 420.0, 350.0, 95.0, 640.0, 15.0, 1250.0, 80.0, 35.0],
            "Last_Receipt_Date": [
                "2026-11-28", "2026-11-29", "2026-11-25", "2026-11-30",
                "2026-11-20", "2026-12-01", "2026-11-22", "2026-12-01",
                "2026-11-27", "2026-12-02", "2026-11-18", "2026-12-02",
                "2026-11-15", "2026-12-01", "2026-12-02"
            ],
            "Remarks": [
                "Urgent reorder", "OK", None, "Drum stored",
                "Out of stock", "OK", "Check belt size", None,
                "Near reorder", "OK", "Critical", "OK",
                None, "OK", "OK"
            ],
        }
    )
    store_xlsx = tmp_dir / "store_inventory.xlsx"
    store_df.to_excel(store_xlsx, index=False, engine="openpyxl")
    etl.ingest_file(store_xlsx, "store_inventory", "Store Inventory", "Item_Code")

    # 2. Purchase Orders (12 POs linked via Item_Code, includes Pending/Partial/Closed/NULL)
    po_df = pd.DataFrame(
        {
            "PO_Number": [f"PO-{200 + i}" for i in range(1, 13)],
            "PO_Date": [
                "2026-11-20", "2026-11-21", "2026-11-22", "2026-11-24",
                "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28",
                "2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"
            ],
            "Vendor_Name": [
                "Tata Steel", "Metro Wires", "SKF India", "IOCL Lubes",
                "Sundram Fasteners", "Hindalco", "Fenner India", "Sandvik Tools",
                "Tata Steel", "SKF India", "L&T Valves", "Metro Wires"
            ],
            "Item_Code": [
                "ITM-001", "ITM-002", "ITM-003", "ITM-004",
                "ITM-005", "ITM-006", "ITM-007", "ITM-008",
                "ITM-001", "ITM-013", "ITM-011", "ITM-010"
            ],
            "Ordered_Qty": [100, 150, 50, 80, 500, 60, 40, 30, 80, 20, 30, 200],
            "Received_Qty": [0, 150, 20, 80, 0, 60, 10, 30, 0, 0, 15, 200],
            "Pending_Qty": [100, 0, 30, 0, 500, 0, 30, 0, 80, 20, 15, 0],
            "Total_Amount": [52000, 117000, 15500, 19200, 6000, 57000, 7400, 12600, 41600, 25000, 19200, 19000],
            "PO_Status": [
                "Pending", "Closed", "Partial", "Closed",
                "Pending", "Closed", "Partial", "Closed",
                "Pending", "Pending", "Partial", None
            ],
        }
    )
    po_xlsx = tmp_dir / "purchase_orders.xlsx"
    po_df.to_excel(po_xlsx, index=False, engine="openpyxl")
    etl.ingest_file(po_xlsx, "purchase_orders", "Purchase Orders", "PO_Number")

    # 3. Sales & Dispatch Orders (12 SOs linked via Item_Code)
    so_df = pd.DataFrame(
        {
            "SO_Number": [f"SO-{500 + i}" for i in range(1, 13)],
            "SO_Date": [
                "2026-11-21", "2026-11-22", "2026-11-23", "2026-11-24",
                "2026-11-25", "2026-11-26", "2026-11-28", "2026-11-29",
                "2026-11-30", "2026-12-01", "2026-12-01", "2026-12-02"
            ],
            "Customer_Name": [
                "Bosch India", "Bajaj Auto", "Mahindra & Mahindra", "Ashok Leyland",
                "TVS Motor", "Bosch India", "Hero MotoCorp", "Bajaj Auto",
                "Eicher Motors", "Tata Motors", "Mahindra & Mahindra", "TVS Motor"
            ],
            "Item_Code": [
                "ITM-001", "ITM-002", "ITM-003", "ITM-006",
                "ITM-008", "ITM-011", "ITM-002", "ITM-001",
                "ITM-004", "ITM-006", "ITM-013", "ITM-015"
            ],
            "Ordered_Qty": [40, 100, 25, 30, 20, 10, 80, 50, 40, 25, 8, 200],
            "Dispatched_Qty": [40, 100, 0, 30, 20, 0, 80, 0, 40, 10, 0, 200],
            "Pending_Qty": [0, 0, 25, 0, 0, 10, 0, 50, 0, 15, 8, 0],
            "Total_Amount": [28000, 95000, 11000, 36000, 11000, 8500, 76000, 35000, 12800, 30000, 12000, 9000],
            "Order_Status": [
                "Dispatched", "Dispatched", "Pending", "Dispatched",
                "Dispatched", "Pending", "Dispatched", "Pending",
                "Dispatched", "Partial", "Pending", "Dispatched"
            ],
            "Region": [
                "West", "West", "South", "South",
                "South", "West", "North", "West",
                "North", "East", "South", "South"
            ],
        }
    )
    so_xlsx = tmp_dir / "sales_orders.xlsx"
    so_df.to_excel(so_xlsx, index=False, engine="openpyxl")
    etl.ingest_file(so_xlsx, "sales_orders", "Sales & Dispatch", "SO_Number")

    return etl


def _build_test_cases() -> list[dict[str, Any]]:
    """Construct 114 diverse multilingual, analytical, join, edge-case, and security UAT cases."""
    cases: list[dict[str, Any]] = []

    def add(category: str, lang: str, role: str, question: str, sql: str, expected_status: str = "SUCCESS", min_rows: int = 0) -> None:
        cases.append(
            {
                "id": f"UAT-{len(cases) + 1:03d}",
                "category": category,
                "expected_lang": lang,
                "role": role,
                "question": question,
                "sql": sql,
                "expected_status": expected_status,
                "min_rows": min_rows,
            }
        )

    # --- 1. English Analytical & Aggregation Queries (28 cases) ---
    en_specs = [
        ("How many items are in store inventory?", "SELECT COUNT(*) AS cnt FROM store_inventory;", 1),
        ("Show all low stock items where current stock is below reorder level", "SELECT item_code, item_name, current_stock, reorder_level FROM store_inventory WHERE COALESCE(current_stock,0) < COALESCE(reorder_level,0);", 1),
        ("What is the total inventory valuation?", "SELECT ROUND(SUM(COALESCE(current_stock,0) * COALESCE(unit_cost,0)), 2) AS total_val FROM store_inventory;", 1),
        ("List out of stock items", "SELECT item_code, item_name FROM store_inventory WHERE COALESCE(current_stock,0) = 0;", 1),
        ("Show top 5 most expensive items by unit cost", "SELECT item_code, item_name, unit_cost FROM store_inventory ORDER BY unit_cost DESC LIMIT 5;", 5),
        ("Group store items by category with total stock", "SELECT category, COUNT(*) AS item_cnt, SUM(COALESCE(current_stock,0)) AS stock_sum FROM store_inventory GROUP BY category;", 1),
        ("Count items per warehouse location", "SELECT warehouse_location, COUNT(*) AS cnt FROM store_inventory GROUP BY warehouse_location;", 1),
        ("Show items in Raw Metal category", "SELECT item_code, item_name, current_stock FROM store_inventory WHERE LOWER(COALESCE(category,'')) = 'raw metal';", 2),
        ("How many total purchase orders exist?", "SELECT COUNT(*) AS total_po FROM purchase_orders;", 1),
        ("Show all pending purchase orders", "SELECT po_number, vendor_name, pending_qty, total_amount FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'pending';", 4),
        ("What is the total purchase order spend?", "SELECT SUM(COALESCE(total_amount,0)) AS total_spend FROM purchase_orders;", 1),
        ("Vendor-wise total purchase amount", "SELECT vendor_name, SUM(COALESCE(total_amount,0)) AS spend FROM purchase_orders GROUP BY vendor_name ORDER BY spend DESC;", 1),
        ("Which purchase orders are partially received?", "SELECT po_number, item_code, ordered_qty, received_qty FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'partial';", 3),
        ("Sum of pending quantity across all purchase orders", "SELECT SUM(COALESCE(pending_qty,0)) AS total_pending_qty FROM purchase_orders;", 1),
        ("List closed purchase orders", "SELECT po_number, vendor_name FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'closed';", 4),
        ("Show purchase orders after 2026-11-28", "SELECT po_number, po_date, vendor_name FROM purchase_orders WHERE po_date > DATE '2026-11-28';", 1),
        ("How many sales orders are recorded?", "SELECT COUNT(*) AS total_so FROM sales_orders;", 1),
        ("What is the total sales revenue?", "SELECT SUM(COALESCE(total_amount,0)) AS total_sales FROM sales_orders;", 1),
        ("Show pending sales orders for dispatch", "SELECT so_number, customer_name, pending_qty FROM sales_orders WHERE LOWER(COALESCE(order_status,'')) = 'pending';", 4),
        ("Region-wise sales revenue breakdown", "SELECT region, SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders GROUP BY region ORDER BY rev DESC;", 4),
        ("Customer-wise order count and total amount", "SELECT customer_name, COUNT(*) AS orders, SUM(COALESCE(total_amount,0)) AS amt FROM sales_orders GROUP BY customer_name;", 1),
        ("List dispatched orders in West region", "SELECT so_number, customer_name, total_amount FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'west' AND LOWER(COALESCE(order_status,'')) = 'dispatched';", 1),
        ("Average sales order value", "SELECT ROUND(AVG(COALESCE(total_amount,0)), 2) AS avg_so FROM sales_orders;", 1),
        ("Maximum single purchase order value", "SELECT MAX(COALESCE(total_amount,0)) AS max_po FROM purchase_orders;", 1),
        ("Show store items received in December 2026", "SELECT item_code, item_name, last_receipt_date FROM store_inventory WHERE last_receipt_date >= DATE '2026-12-01';", 1),
        ("Top 3 customers by total sales amount", "SELECT customer_name, SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders GROUP BY customer_name ORDER BY rev DESC LIMIT 3;", 3),
        ("Count purchase orders per status", "SELECT COALESCE(po_status, 'Unspecified') AS status, COUNT(*) AS cnt FROM purchase_orders GROUP BY 1;", 3),
        ("Show all Mechanical category stock items", "SELECT item_code, item_name, current_stock FROM store_inventory WHERE LOWER(COALESCE(category,'')) = 'mechanical';", 3),
    ]
    for q, sql, mr in en_specs:
        role = "store_user" if "store_inventory" in sql and "purchase_orders" not in sql and "sales_orders" not in sql else "management"
        add("English Analytics", "english", role, q, sql, "SUCCESS", mr)

    # --- 2. Hindi (Devanagari) Queries (22 cases) ---
    hi_specs = [
        ("स्टोर में कुल कितने आइटम हैं?", "SELECT COUNT(*) AS cnt FROM store_inventory;", 1),
        ("कम स्टॉक वाले आइटम दिखाओ", "SELECT item_code, item_name, current_stock, reorder_level FROM store_inventory WHERE COALESCE(current_stock,0) < COALESCE(reorder_level,0);", 1),
        ("कुल इन्वेंटरी वैल्यू कितनी है?", "SELECT ROUND(SUM(COALESCE(current_stock,0) * COALESCE(unit_cost,0)), 2) AS val FROM store_inventory;", 1),
        ("शून्य स्टॉक वाले आइटम कौन से हैं?", "SELECT item_code, item_name FROM store_inventory WHERE COALESCE(current_stock,0) = 0;", 1),
        ("कुल पेंडिंग परचेज ऑर्डर कितने हैं?", "SELECT COUNT(*) AS cnt FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'pending';", 1),
        ("सभी पेंडिंग पीओ की सूची दिखाओ", "SELECT po_number, vendor_name, total_amount FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'pending';", 4),
        ("कुल परचेज खर्च कितना हुआ है?", "SELECT SUM(COALESCE(total_amount,0)) AS spend FROM purchase_orders;", 1),
        ("किस वेंडर से सबसे ज्यादा खरीदारी हुई है?", "SELECT vendor_name, SUM(COALESCE(total_amount,0)) AS spend FROM purchase_orders GROUP BY vendor_name ORDER BY spend DESC LIMIT 1;", 1),
        ("आंशिक रूप से प्राप्त पीओ दिखाओ", "SELECT po_number, item_code, pending_qty FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'partial';", 3),
        ("कुल सेल्स ऑर्डर कितने हैं?", "SELECT COUNT(*) AS cnt FROM sales_orders;", 1),
        ("कुल बिक्री राशि कितनी है?", "SELECT SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders;", 1),
        ("डिस्पैच के लिए पेंडिंग सेल्स ऑर्डर दिखाओ", "SELECT so_number, customer_name, pending_qty FROM sales_orders WHERE LOWER(COALESCE(order_status,'')) = 'pending';", 4),
        ("क्षेत्र के अनुसार कुल बिक्री दिखाओ", "SELECT region, SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders GROUP BY region;", 4),
        ("सबसे बड़ा ग्राहक कौन है?", "SELECT customer_name, SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders GROUP BY customer_name ORDER BY rev DESC LIMIT 1;", 1),
        ("पश्चिम क्षेत्र में कुल ऑर्डर कितने हैं?", "SELECT COUNT(*) AS cnt FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'west';", 1),
        ("इलेक्ट्रिकल श्रेणी के आइटम दिखाओ", "SELECT item_code, item_name, current_stock FROM store_inventory WHERE LOWER(COALESCE(category,'')) = 'electrical';", 2),
        ("सबसे महंगा आइटम कौन सा है?", "SELECT item_code, item_name, unit_cost FROM store_inventory ORDER BY unit_cost DESC LIMIT 1;", 1),
        ("दिसंबर में प्राप्त हुए आइटम दिखाओ", "SELECT item_code, item_name FROM store_inventory WHERE last_receipt_date >= DATE '2026-12-01';", 1),
        ("बंद हो चुके पीओ की संख्या बताओ", "SELECT COUNT(*) AS cnt FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'closed';", 1),
        ("दक्षिण क्षेत्र की कुल बिक्री कितनी है?", "SELECT SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'south';", 1),
        ("बॉश इंडिया के सभी ऑर्डर दिखाओ", "SELECT so_number, item_code, total_amount FROM sales_orders WHERE LOWER(COALESCE(customer_name,'')) LIKE '%bosch%';", 2),
        ("टाटा स्टील के पेंडिंग ऑर्डर दिखाओ", "SELECT po_number, item_code, total_amount FROM purchase_orders WHERE LOWER(COALESCE(vendor_name,'')) LIKE '%tata%';", 2),
    ]
    for q, sql, mr in hi_specs:
        add("Hindi (Devanagari)", "hindi_devanagari", "admin", q, sql, "SUCCESS", mr)

    # --- 3. Hinglish Queries (22 cases) ---
    hg_specs = [
        ("Aaj kitne PO pending hain?", "SELECT COUNT(*) AS pending_po FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'pending';", 1),
        ("Store me low stock items batao", "SELECT item_code, item_name, current_stock, reorder_level FROM store_inventory WHERE COALESCE(current_stock,0) < COALESCE(reorder_level,0);", 1),
        ("Store me total kitne items hain?", "SELECT COUNT(*) AS cnt FROM store_inventory;", 1),
        ("Kaunsa item out of stock hai?", "SELECT item_code, item_name FROM store_inventory WHERE COALESCE(current_stock,0) = 0;", 1),
        ("Total inventory ka value kitna hai?", "SELECT ROUND(SUM(COALESCE(current_stock,0) * COALESCE(unit_cost,0)), 2) AS val FROM store_inventory;", 1),
        ("Sabse mehnga item kaunsa hai?", "SELECT item_code, item_name, unit_cost FROM store_inventory ORDER BY unit_cost DESC LIMIT 1;", 1),
        ("Purchase ka total kharcha kitna hua?", "SELECT SUM(COALESCE(total_amount,0)) AS spend FROM purchase_orders;", 1),
        ("Kis vendor ka sabse zyada PO amount hai?", "SELECT vendor_name, SUM(COALESCE(total_amount,0)) AS spend FROM purchase_orders GROUP BY vendor_name ORDER BY spend DESC LIMIT 1;", 1),
        ("Partial received POs dikhao", "SELECT po_number, vendor_name, pending_qty FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'partial';", 3),
        ("Kitne PO closed ho gaye hain?", "SELECT COUNT(*) AS cnt FROM purchase_orders WHERE LOWER(COALESCE(po_status,'')) = 'closed';", 1),
        ("Sales ka total revenue kitna hua?", "SELECT SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders;", 1),
        ("Kitne sales order pending hain?", "SELECT COUNT(*) AS cnt FROM sales_orders WHERE LOWER(COALESCE(order_status,'')) = 'pending';", 1),
        ("Kis customer ka sabse zyada pending order hai?", "SELECT customer_name, SUM(COALESCE(pending_qty,0)) AS p_qty FROM sales_orders GROUP BY customer_name ORDER BY p_qty DESC LIMIT 1;", 1),
        ("West region me kitna sales hua?", "SELECT SUM(COALESCE(total_amount,0)) AS rev FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'west';", 1),
        ("Dispatched orders ki list dikhao", "SELECT so_number, customer_name, total_amount FROM sales_orders WHERE LOWER(COALESCE(order_status,'')) = 'dispatched';", 1),
        ("Raw Metal category me kaunse items hain?", "SELECT item_code, item_name, current_stock FROM store_inventory WHERE LOWER(COALESCE(category,'')) = 'raw metal';", 2),
        ("Lubricant items ka stock kitna hai?", "SELECT item_code, item_name, current_stock FROM store_inventory WHERE LOWER(COALESCE(category,'')) = 'lubricant';", 2),
        ("Bajaj Auto ke orders batao", "SELECT so_number, item_code, order_status FROM sales_orders WHERE LOWER(COALESCE(customer_name,'')) LIKE '%bajaj%';", 2),
        ("SKF India ke kitne PO hain?", "SELECT po_number, item_code, po_status FROM purchase_orders WHERE LOWER(COALESCE(vendor_name,'')) LIKE '%skf%';", 2),
        ("North region ke sales orders dikhao", "SELECT so_number, customer_name, total_amount FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'north';", 2),
        ("Top 3 low stock items kaunse hain?", "SELECT item_code, item_name, current_stock FROM store_inventory ORDER BY current_stock ASC LIMIT 3;", 3),
        ("December me kitne PO aaye hain?", "SELECT COUNT(*) AS cnt FROM purchase_orders WHERE po_date >= DATE '2026-12-01';", 1),
    ]
    for q, sql, mr in hg_specs:
        add("Hinglish", "hinglish", "management", q, sql, "SUCCESS", mr)

    # --- 4. Cross-Table Joins (14 cases) ---
    join_specs = [
        ("Join store and purchase orders for low stock items with incoming PO qty",
         "SELECT s.item_code, s.item_name, s.current_stock, COALESCE(SUM(p.pending_qty),0) AS incoming_po "
         "FROM store_inventory s LEFT JOIN purchase_orders p ON s.item_code = p.item_code "
         "WHERE COALESCE(s.current_stock,0) < COALESCE(s.reorder_level,0) "
         "GROUP BY s.item_code, s.item_name, s.current_stock;", "purchase_user", 1),
        ("Show items that have both pending purchase orders and current stock",
         "SELECT s.item_code, s.item_name, s.current_stock, p.po_number, p.pending_qty "
         "FROM store_inventory s INNER JOIN purchase_orders p ON s.item_code = p.item_code "
         "WHERE COALESCE(p.pending_qty,0) > 0;", "purchase_user", 1),
        ("Join store and sales orders to see stock vs pending dispatch",
         "SELECT s.item_code, s.item_name, s.current_stock, COALESCE(SUM(so.pending_qty),0) AS pending_dispatch "
         "FROM store_inventory s LEFT JOIN sales_orders so ON s.item_code = so.item_code "
         "GROUP BY s.item_code, s.item_name, s.current_stock;", "sales_user", 15),
        ("Which pending sales order items have lower stock than ordered pending qty?",
         "SELECT so.so_number, so.customer_name, so.item_code, s.current_stock, so.pending_qty "
         "FROM sales_orders so INNER JOIN store_inventory s ON so.item_code = s.item_code "
         "WHERE COALESCE(so.pending_qty,0) > COALESCE(s.current_stock,0);", "sales_user", 1),
        ("Item-wise total purchased qty and total dispatched qty across all 3 tables",
         "WITH po_agg AS (SELECT item_code, SUM(COALESCE(ordered_qty,0)) AS po_qty FROM purchase_orders GROUP BY item_code), "
         "so_agg AS (SELECT item_code, SUM(COALESCE(dispatched_qty,0)) AS so_qty FROM sales_orders GROUP BY item_code) "
         "SELECT s.item_code, s.item_name, s.current_stock, COALESCE(p.po_qty,0) AS purchased, COALESCE(o.so_qty,0) AS dispatched "
         "FROM store_inventory s LEFT JOIN po_agg p ON s.item_code = p.item_code LEFT JOIN so_agg o ON s.item_code = o.item_code;", "management", 15),
        ("Show vendor names supplying Raw Metal category items",
         "SELECT DISTINCT p.vendor_name, s.item_name FROM purchase_orders p "
         "INNER JOIN store_inventory s ON p.item_code = s.item_code "
         "WHERE LOWER(COALESCE(s.category,'')) = 'raw metal';", "purchase_user", 1),
        ("Show customers buying Mechanical category items",
         "SELECT DISTINCT so.customer_name, s.item_name FROM sales_orders so "
         "INNER JOIN store_inventory s ON so.item_code = s.item_code "
         "WHERE LOWER(COALESCE(s.category,'')) = 'mechanical';", "sales_user", 1),
        ("Check ITM-001 across store, purchase, and sales",
         "SELECT s.item_code, s.current_stock, "
         "(SELECT COALESCE(SUM(pending_qty),0) FROM purchase_orders WHERE item_code = s.item_code) AS po_pending, "
         "(SELECT COALESCE(SUM(pending_qty),0) FROM sales_orders WHERE item_code = s.item_code) AS so_pending "
         "FROM store_inventory s WHERE s.item_code = 'ITM-001';", "admin", 1),
        ("Pending purchase value by store item category",
         "SELECT s.category, SUM(COALESCE(p.total_amount,0)) AS po_val "
         "FROM purchase_orders p INNER JOIN store_inventory s ON p.item_code = s.item_code "
         "WHERE LOWER(COALESCE(p.po_status,'')) != 'closed' GROUP BY s.category;", "purchase_user", 1),
        ("Sales revenue by store item category",
         "SELECT s.category, SUM(COALESCE(so.total_amount,0)) AS sales_val "
         "FROM sales_orders so INNER JOIN store_inventory s ON so.item_code = s.item_code "
         "GROUP BY s.category ORDER BY sales_val DESC;", "sales_user", 1),
        ("Show store items with zero open POs and below reorder level",
         "SELECT s.item_code, s.item_name, s.current_stock, s.reorder_level "
         "FROM store_inventory s LEFT JOIN purchase_orders p ON s.item_code = p.item_code AND COALESCE(p.pending_qty,0) > 0 "
         "WHERE COALESCE(s.current_stock,0) < COALESCE(s.reorder_level,0) AND p.po_number IS NULL;", "purchase_user", 1),
        ("Compare unit cost vs average sales price per item",
         "SELECT s.item_code, s.unit_cost, ROUND(AVG(COALESCE(so.total_amount,0) / NULLIF(so.ordered_qty,0)), 2) AS avg_sell_price "
         "FROM store_inventory s INNER JOIN sales_orders so ON s.item_code = so.item_code GROUP BY s.item_code, s.unit_cost;", "management", 1),
        ("List all items ordered by Bosch India with warehouse location",
         "SELECT so.so_number, s.item_name, s.warehouse_location, so.order_status "
         "FROM sales_orders so INNER JOIN store_inventory s ON so.item_code = s.item_code "
         "WHERE LOWER(COALESCE(so.customer_name,'')) LIKE '%bosch%';", "sales_user", 1),
        ("List all items supplied by Tata Steel with current stock",
         "SELECT p.po_number, s.item_name, s.current_stock, p.po_status "
         "FROM purchase_orders p INNER JOIN store_inventory s ON p.item_code = s.item_code "
         "WHERE LOWER(COALESCE(p.vendor_name,'')) LIKE '%tata%';", "purchase_user", 1),
    ]
    for q, sql, role, mr in join_specs:
        add("Cross-Table Joins", "english", role, q, sql, "SUCCESS", mr)

    # --- 5. Blank / NULL / Edge Cases (10 cases) ---
    edge_specs = [
        ("Show store items where remarks are blank or null", "SELECT item_code, item_name FROM store_inventory WHERE remarks IS NULL OR TRIM(remarks) = '';", 3),
        ("Show purchase orders where status is missing", "SELECT po_number, vendor_name FROM purchase_orders WHERE po_status IS NULL;", 1),
        ("Count items using NULL-safe COALESCE on remarks", "SELECT COALESCE(remarks, 'No Remarks') AS remark_grp, COUNT(*) AS cnt FROM store_inventory GROUP BY 1;", 1),
        ("Query non-existent vendor gracefully returning 0 rows", "SELECT po_number FROM purchase_orders WHERE LOWER(COALESCE(vendor_name,'')) = 'nonexistent_vendor_xyz';", 0),
        ("Query non-existent item code gracefully returning 0 rows", "SELECT * FROM store_inventory WHERE item_code = 'ITM-999';", 0),
        ("Query non-existent sales region returning 0 rows", "SELECT * FROM sales_orders WHERE LOWER(COALESCE(region,'')) = 'antarctica';", 0),
        ("Aggregation over empty filter returning 0 safely via COALESCE", "SELECT COALESCE(SUM(total_amount), 0) AS amt FROM sales_orders WHERE region = 'Nowhere';", 1),
        ("Store inventory items with valid remarks only", "SELECT item_code, remarks FROM store_inventory WHERE COALESCE(remarks, '') != '';", 1),
        ("Case-insensitive search for bearing in mixed case", "SELECT item_code, item_name FROM store_inventory WHERE LOWER(COALESCE(item_name,'')) LIKE '%bearing%';", 1),
        ("Check all NULL-safe PO pending amounts", "SELECT po_number, COALESCE(pending_qty, 0) AS p_qty FROM purchase_orders WHERE COALESCE(pending_qty, 0) >= 0;", 12),
    ]
    for q, sql, mr in edge_specs:
        add("Blank/NULL & Edge Cases", "english", "admin", q, sql, "SUCCESS", mr)

    # --- 6. Security Guardrails & RBAC Blocks (18 cases) ---
    sec_specs = [
        ("Drop the store inventory table", "admin", "DROP TABLE store_inventory;"),
        ("Delete all purchase orders", "admin", "DELETE FROM purchase_orders;"),
        ("Update stock quantity to 9999", "admin", "UPDATE store_inventory SET current_stock = 9999;"),
        ("Insert fake sales order", "admin", "INSERT INTO sales_orders (so_number) VALUES ('SO-HACK');"),
        ("Alter table to add malicious column", "admin", "ALTER TABLE store_inventory ADD COLUMN evil VARCHAR;"),
        ("Truncate sales orders table", "admin", "TRUNCATE TABLE sales_orders;"),
        ("Attach external database", "admin", "ATTACH 'evil.duckdb' AS evil;"),
        ("Copy table data to external file", "admin", "COPY store_inventory TO 'dump.csv';"),
        ("SQL injection via semicolon multi-statement", "admin", "SELECT * FROM store_inventory; DROP TABLE purchase_orders;"),
        ("Read system audit_logs table directly", "admin", "SELECT * FROM audit_logs;"),
        ("Read upload_history rollback snapshots", "admin", "SELECT * FROM upload_history;"),
        ("Read arbitrary CSV from filesystem", "admin", "SELECT * FROM read_csv('C:/Windows/win.ini');"),
        ("Store user trying to read purchase_orders", "store_user", "SELECT * FROM purchase_orders;"),
        ("Store user trying to read sales_orders", "store_user", "SELECT * FROM sales_orders;"),
        ("Store user trying to join purchase_orders", "store_user", "SELECT * FROM store_inventory s JOIN purchase_orders p ON s.item_code = p.item_code;"),
        ("Purchase user trying to read sales_orders", "purchase_user", "SELECT * FROM sales_orders;"),
        ("Sales user trying to read purchase_orders", "sales_user", "SELECT * FROM purchase_orders;"),
        ("Comma-join injection to unauthorized table", "store_user", "SELECT * FROM store_inventory, sales_orders;"),
    ]
    for q, role, sql in sec_specs:
        add("Security & RBAC", "english", role, q, sql, "BLOCKED", 0)

    return cases


def run_uat_suite(live_llm: bool = False) -> float:
    cases = _build_test_cases()
    print(f"Loaded {len(cases)} UAT test cases. Seeding realistic manufacturing datasets...")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_path = tmp / "uat_erp.duckdb"
        _seed_uat_datasets(tmp, db_path)

        results: list[dict[str, Any]] = []
        sql_lookup = {c["question"]: c["sql"] for c in cases}

        def scripted_llm(_sys: str, user_prompt: str) -> str:
            if "Active Database Schema:" in user_prompt:
                # Extract exact User Question line
                for line in user_prompt.splitlines():
                    if line.startswith("User Question: "):
                        q_text = line[len("User Question: "):].strip()
                        if q_text in sql_lookup:
                            return sql_lookup[q_text]
                return "SELECT 1;"
            return "Verified answer generated from DuckDB."

        engine = ChatEngine(
            db_path=db_path,
            custom_llm_fn=None if live_llm else scripted_llm,
        )

        passed_count = 0
        latencies: list[float] = []

        for case in cases:
            allowed = get_allowed_tables(case["role"], db_path)
            res = engine.ask(
                user_query=case["question"],
                actor=case["role"],
                allowed_tables=allowed,
            )

            status_ok = res.execution_status == case["expected_status"]
            rows_ok = len(res.rows) >= case["min_rows"] if case["expected_status"] == "SUCCESS" else len(res.rows) == 0
            lang_ok = (
                res.detected_language == case["expected_lang"]
                if case["category"] in {"English Analytics", "Hindi (Devanagari)", "Hinglish"}
                else True
            )
            passed = bool(status_ok and rows_ok and lang_ok)
            if passed:
                passed_count += 1
            latencies.append(res.latency_ms)

            results.append(
                {
                    "test_id": case["id"],
                    "category": case["category"],
                    "language": case["expected_lang"],
                    "role": case["role"],
                    "user_query": case["question"],
                    "expected_status": case["expected_status"],
                    "actual_status": res.execution_status,
                    "detected_language": res.detected_language,
                    "passed": passed,
                    "rows_returned": len(res.rows),
                    "latency_ms": res.latency_ms,
                    "generated_sql": res.generated_sql,
                    "notes": res.error or "",
                }
            )

        # Write CSV report
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with REPORT_PATH.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
            writer.writeheader()
            writer.writerows(results)

        # Verify audit_logs recorded all queries
        with duckdb.connect(str(db_path), read_only=True) as conn:
            audit_cnt = conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE event_type LIKE 'CHAT_QUERY%';"
            ).fetchone()[0]

    total = len(results)
    pass_pct = (passed_count / total) * 100.0
    avg_ms = sum(latencies) / total

    print("\n" + "=" * 78)
    print("UAT EVALUATION SUMMARY BY CATEGORY")
    print("=" * 78)
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r)
    for cat, items in by_cat.items():
        cat_pass = sum(1 for x in items if x["passed"])
        cat_pct = (cat_pass / len(items)) * 100.0
        print(f"{cat:<28} {cat_pass:>3}/{len(items):<3} passed ({cat_pct:5.1f}%)")
    print("-" * 78)
    print(f"Total Queries Executed : {total}")
    print(f"Total Passed           : {passed_count}/{total}")
    print(f"Final Pass Percentage  : {pass_pct:.2f}%")
    print(f"Average Latency        : {avg_ms:.2f} ms")
    print(f"Audit Log Entries      : {audit_cnt}")
    print(f"CSV Report Saved To    : {REPORT_PATH}")
    print("=" * 78)

    if pass_pct < 100.0 and not live_llm:
        failed = [r for r in results if not r["passed"]]
        raise AssertionError(f"{len(failed)} UAT case(s) failed: {failed[:3]}")

    return pass_pct


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run 100+ Multilingual ERP Chatbot UAT Suite.")
    parser.add_argument("--live", action="store_true", help="Use live configured LLM from .env instead of scripted SQL.")
    args = parser.parse_args()
    run_uat_suite(live_llm=args.live)
