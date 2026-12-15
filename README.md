# Alfa Cotec — Manufacturing ERP Chatbot & Analytics PWA

An internal, branch-isolated **ERP Chatbot & Analytics Dashboard** built with **FastAPI, DuckDB, Pandas/OpenPyXL, React, Tailwind CSS, Recharts, PWA support, and Capacitor Android**. Designed for multi-branch manufacturing operations (**Alfa Cotec ERP** & **HRBL ALFA COTEC**) with multilingual Text-to-SQL (English, Hinglish, Hindi), daily self-learning Q&A memory, optional read-only Oracle 11g sync, and Excel/CSV ETL ingestion.

---

## Folder Structure

```text
Chat_bot/
├── backend/
│   ├── auth.py              # JWT auth, Employee ID registration & per-branch/dataset/column RBAC
│   ├── chat_engine.py       # Multilingual Text-to-SQL engine, self-learning memory & SQL guardrails
│   ├── etl_engine.py        # Dynamic DuckDB ingestion, schema evolution & batch rollback
│   ├── oracle_sync.py       # Strict read-only Oracle 11g -> DuckDB sync & auto-refresh scheduler
│   ├── oracle_bridge/
│   │   └── OracleReadExporter.java  # Read-only JDBC CSV exporter for Oracle 11g
│   └── main.py              # FastAPI REST server, KPIs, Admin APIs, TTS (edge-tts) & Excel export
├── frontend/                # Responsive React + Vite + Tailwind CSS PWA & Capacitor Android app
│   ├── .certs/              # Optional dev SSL certs (dev-cert.pem, dev-key.pem) for HTTPS mode
│   ├── android/             # Capacitor Android project
│   ├── public/
│   │   ├── manifest.json    # PWA manifest
│   │   ├── sw.js            # Offline app-shell Service Worker (production build)
│   │   └── icons/           # 192x192 & 512x512 PWA icons
│   ├── capacitor.config.json
│   ├── package.json
│   ├── vite.config.js       # Vite server (:5173 / :5174 HTTPS) + /api & /auth proxy to :8000
│   └── src/
├── database/
│   ├── schema.py            # Initializes system tables & isolated branch schemas
│   └── erp_data.duckdb      # Local analytical DuckDB store (auto-created on setup/startup)
├── uploads/                 # Archived Excel/CSV uploads grouped by branch & department
├── logs/                    # Runtime logs
├── tests/                   # ETL, ChatEngine, API, Branch Isolation, Learning & Oracle Sync tests
├── .env.example             # Sample environment configuration
├── requirements.txt         # Python dependencies
└── start_erp_app.bat        # One-click Windows launcher (Backend :8000 + Frontend :5173)
```

---

## Prerequisites (Local Device)

Install the following on your local machine before starting:

1. **Python 3.10+** (verified on Python 3.13) with `pip`
2. **Node.js 18+** (verified on Node 22) with `npm`
3. **Optional — Local LLM:** [Ollama](https://ollama.com/) (only needed if `LLM_PROVIDER=ollama`)
4. **Optional — Live Oracle 11g Sync:** Java JDK (`javac`/`java` via `JAVA_HOME` or `ORACLE_JAVA_HOME`) and an Oracle JDBC driver (`ojdbc14.jar` / `ojdbc6.jar` / `ojdbc8.jar` via `ORACLE_JDBC_JAR` or `C:\oracle\...`) — only required if connecting to an Oracle ERP server
5. **Optional — Android APK Build:** Android Studio / Android SDK (only needed if building `frontend/android`)

---

## Step-by-Step: How to Run on Your Local Device

> **Important:** Run all backend Python commands from the **project root directory (`Chat_bot/`)** so imports like `backend.main` and `database.schema` resolve properly.

### Step 1: Open the Project & Create a Python Virtual Environment (Recommended)

**Windows (PowerShell):**
```powershell
cd path\to\Chat_bot
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt / CMD):**
```bat
cd path\to\Chat_bot
python -m venv .venv
.venv\Scripts\activate.bat
```

**macOS / Linux:**
```bash
cd path/to/Chat_bot
python3 -m venv .venv
source .venv/bin/activate
```

*(Note: `start_erp_app.bat` automatically detects and activates `.venv` or `venv` if present; otherwise it uses your system Python.)*

---

### Step 2: Install Backend Python Dependencies

```bash
pip install -r requirements.txt
pip install edge-tts
```

> **Note:** `backend/main.py` imports `edge_tts` for the `/api/tts` neural voice endpoint, which is not currently listed in `requirements.txt`, so install `edge-tts` alongside `requirements.txt` on a fresh machine.

---

### Step 3: Create and Configure `.env`

Copy `.env.example` to `.env` in the project root (skip if `.env` already exists and is configured):

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**Windows (CMD):**
```bat
copy .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

Edit `.env` according to your local setup:

```env
# 1. LLM Provider: mock | ollama | openai | gemini
# Use "mock" to run completely offline without Ollama or cloud API keys.
LLM_PROVIDER=mock

# Local Ollama (Recommended for on-premise AI without cloud APIs)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:1.5b

# Cloud APIs (Optional)
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash

# Fallback to offline heuristic mode when Ollama/cloud API is unreachable (true | false)
ALLOW_OFFLINE_FALLBACK=true

# 2. JWT Authentication & Bootstrap Admin Password
JWT_SECRET_KEY=change-this-in-production-erp-secret
JWT_EXPIRE_MINUTES=480
ADMIN_PASSWORD=admin123

# 3. Oracle ERP Read-Only Sync (Optional — leave blank to run locally with DuckDB only)
ORACLE_ERP_HOST=
ORACLE_ERP_PORT=1524
ORACLE_ERP_SERVICE_NAME=ORCL
ORACLE_ERP_USER=
ORACLE_ERP_PASSWORD=
```

- **Running with `LLM_PROVIDER=mock`:** Works immediately with zero external LLM setup (uses built-in heuristic/offline SQL generation).
- **Running with `LLM_PROVIDER=ollama`:** Install/start Ollama (`ollama serve`) and pull the model once before starting the backend:
  ```bash
  ollama pull qwen2.5:1.5b
  ```
- **Running with `LLM_PROVIDER=openai` or `gemini`:** Set `OPENAI_API_KEY` or `GEMINI_API_KEY` accordingly.
- **Optional Oracle Sync env vars (supported by `backend/oracle_sync.py`):** `ORACLE_ERP_SCHEMA` (default `TESTHRBL`), `ORACLE_ERP_UNITCODE` (default `UC2`), `ORACLE_ERP_AUTO_SYNC` (`true`/`false`, default `true`), `ORACLE_ERP_SYNC_INTERVAL_MINUTES` (default `15`), `ORACLE_JAVA_HOME` / `JAVA_HOME`, and `ORACLE_JDBC_JAR`.

---

### Step 4: Initialize the Local DuckDB Database

Run once from the project root to create `database/erp_data.duckdb`, system tables, and branch schemas (`alfa_cotec_erp` and `hrbl_alfa_cotec`):

```bash
python database/schema.py
```

*(Both `start_erp_app.bat` and FastAPI startup also auto-initialize the database if it does not exist yet.)*

---

### Step 5: Install Frontend Dependencies

```bash
cd frontend
npm install
cd ..
```

---

### Step 6: Start the Backend & Frontend Locally

#### Option A — One-Click Windows Launcher (Recommended on Windows)

Double-click **`start_erp_app.bat`** or run it from PowerShell / Command Prompt in the project root:

```bat
.\start_erp_app.bat
```

This script automatically:
1. Activates `.venv` or `venv` (if present).
2. Initializes `database/erp_data.duckdb` (if missing).
3. Detects your PC's local Wi-Fi/LAN IPv4 address.
4. Starts the **FastAPI Backend** on port **`8000`** (`http://0.0.0.0:8000`).
5. Starts the **Vite React Frontend** on port **`5173`** (`http://0.0.0.0:5173`).

#### Option B — Manual Two-Terminal Startup (Windows, macOS, or Linux)

**Terminal 1 — Start FastAPI Backend (from `Chat_bot/`):**
```bash
# Make sure your Python venv is activated if you created one
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

**Terminal 2 — Start React + Vite Frontend (from `Chat_bot/frontend/`):**
```bash
cd frontend
npm run dev
```

*(By default, `npm run dev` runs `vite --host` on port `5173` and automatically proxies `/api/*` and `/auth/*` requests to `http://127.0.0.1:8000`.)*

#### Optional Frontend Modes
- **HTTPS Local Dev Mode (port `5174`):** Useful on mobile/LAN browsers for microphone voice input and PWA install prompts when `frontend/.certs/dev-cert.pem` and `frontend/.certs/dev-key.pem` are present:
  ```bash
  cd frontend
  npm run dev:https
  ```
- **Production Build & Preview (port `4173`):**
  ```bash
  cd frontend
  npm run build
  npm run preview
  ```

---

### Step 7: Open the App & Sign In

Once both servers are running:

- **Web App (this PC):** `http://localhost:5173` (or `https://localhost:5174` for HTTPS dev mode)
- **Backend Health Check:** `http://localhost:8000/health` (should return `{"status":"ok"}`)
- **Backend API Swagger Docs:** `http://localhost:8000/docs`

#### First Login (Bootstrap Admin Account)
- **Employee ID / Username:** `admin` (or `ADMIN`)
- **Password:** value of `ADMIN_PASSWORD` in `.env` (default: `admin123`)

#### Creating Staff / User Accounts
1. On the login page, click **Register Account** (`/register`).
2. Enter **Full Name**, **Employee ID** (e.g. `ACI-101`), **Email**, **Department**, **Branch** (`Alfa Cotec ERP`, `HRBL ALFA COTEC`, or `Both Branches`), and **Password** (minimum 8 characters).
3. Log in as `admin`, open **Admin Control**, and **Approve** the pending registration while assigning allowed branches, datasets, hidden columns, and module permissions (**Dashboard** / **ERP Chatbot**).

---

## Accessing from Mobile / Other Local Devices on Wi-Fi (PWA & Android)

### 1. Mobile Browser & PWA Install (Same Wi-Fi)
1. Ensure your PC and phone are connected to the **same Wi-Fi / LAN network**.
2. On Windows, allow inbound TCP traffic on ports **`5173`** (or **`5174`**) and **`8000`** in **Windows Defender Firewall** if prompted.
3. Open the **Office Wi-Fi Phone URL** printed by `start_erp_app.bat` (for example `http://192.168.1.50:5173`).
   - Because Vite proxies `/api` and `/auth` to `http://127.0.0.1:8000`, opening `:5173` from your phone reaches both the UI and backend automatically.
   - If you connect directly or want to point the UI to a specific backend IP, click **Backend Server -> Configure** on the Login page, enter `http://<YOUR_PC_LAN_IP>:8000`, and click **Test & Save**.
4. **Install as PWA:**
   - **Android (Chrome):** Chrome menu (`⋮`) -> **Add to Home screen / Install app**.
   - **iPhone / iPad (Safari):** **Share** -> **Add to Home Screen** -> **Add**.
   - **Desktop (Chrome / Edge):** Click the install icon in the browser address bar (available on production builds where `/sw.js` registers).

*(Note: Android/iOS browsers may restrict PWA install prompts or microphone access over plain LAN HTTP. Either use `npm run dev:https` on port `5174` with trusted certs, serve behind HTTPS in production, or enable `chrome://flags/#unsafely-treat-insecure-origin-as-secure` on Android during testing.)*

### 2. Optional: Running the Capacitor Android App (`frontend/android`)
```bash
cd frontend
npm run cap:sync      # Runs `vite build` and syncs assets to frontend/android
npm run android:open  # Opens the project in Android Studio to run on a phone/emulator
```
When launching the Android app on a phone/emulator, open **Backend Server -> Configure** on the Login screen and set `http://<YOUR_PC_LAN_IP>:8000` (or `http://10.0.2.2:8000` when using the Android Emulator on the same PC), then tap **Test & Save**.

---

## Data Management, Oracle Sync & Security Guardrails

### Branch Isolation & Data Ingestion
- **Isolated Branch Schemas:** Data is separated into `alfa_cotec_erp` (**Alfa Cotec ERP**) and `hrbl_alfa_cotec` (**HRBL ALFA COTEC**) inside `database/erp_data.duckdb`.
- **Oracle 11g Live Sync (`HRBL ALFA COTEC`):** When `ORACLE_ERP_HOST`, `ORACLE_ERP_USER`, and `ORACLE_ERP_PASSWORD` are set in `.env`, Admins can trigger manual syncs, monitor run history, and toggle the auto-refresh interval in **Admin Control**.
- **Excel / CSV Ingestion & Batch Rollback:** Supports `.xlsx`, `.xls`, and `.csv` upsert ingestion (`/api/upload-excel`), API client push ingestion (`/api/integrations/erp-sync`), dataset preview/export/delete, and batch rollback (`/api/rollback/{batch_id}` and **Admin Control -> Data Sync History**).

### Built-In Security Guardrails
- **Strict Read-Only SQL:** Only single `SELECT` or `WITH` (CTE) queries are permitted in Text-to-SQL. DDL/DML keywords (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `ATTACH`, `COPY`, etc.), multi-statement (`;`) injections, system tables (`users`, `audit_logs`, `upload_history`, `dataset_registry`, etc.), and file-reading functions (`read_csv`, etc.) are blocked.
- **Per-Branch, Per-Dataset & Column RBAC:** Every `/api/chat`, `/api/datasets`, and `/api/dashboard-kpis` request enforces the user's Admin-approved branches, `allowed_tables`, and `hidden_columns`.
- **Full Audit Trail:** Chatbot queries, generated SQL, execution statuses, and admin actions are recorded in `audit_logs`.

---

## Running Verification Tests

Run any test script directly from the project root (`Chat_bot/`):

```bash
python tests/test_etl.py
python tests/test_chat_engine.py
python tests/test_api.py
python tests/test_branch_isolation.py
python tests/test_daily_learning.py
python tests/test_oracle_sync.py
python tests/test_multilingual_qa.py          # Offline scripted SQL UAT suite
python tests/test_multilingual_qa.py --live   # Uses live LLM configured in .env
```

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'backend'` or `'database'`:** Make sure you run `uvicorn` and `python` commands from the project root (`Chat_bot/`), not inside `backend/`.
- **`ModuleNotFoundError: No module named 'edge_tts'`:** Run `pip install edge-tts`.
- **DuckDB lock / `IOException`:** DuckDB allows one writer process at a time. Make sure you don't have another `uvicorn` instance or script holding `database/erp_data.duckdb` open.
- **Phone cannot reach `http://<LAN_IP>:5173` or `:8000`:** Confirm both devices are on the same Wi-Fi, Windows Firewall allows ports `5173`/`8000` on Private networks, and both backend (`--host 0.0.0.0`) and frontend (`vite --host`) are bound to all interfaces.
- **Ollama not responding:** Start Ollama (`ollama serve`), verify `ollama pull qwen2.5:1.5b`, or set `LLM_PROVIDER=mock` in `.env` for instant offline testing.
#   C h a t _ b o t  
 