@echo off
setlocal enabledelayedexpansion
title Manufacturing ERP AI - Launcher

cd /d "%~dp0"

echo ============================================================================
echo   Manufacturing ERP Chatbot ^& Analytics Dashboard - Startup Launcher
echo ============================================================================
echo.

REM 1. Activate Python virtual environment if present
if exist ".venv\Scripts\activate.bat" (
    echo [INFO] Activating virtual environment: .venv
    call ".venv\Scripts\activate.bat"
) else if exist "venv\Scripts\activate.bat" (
    echo [INFO] Activating virtual environment: venv
    call "venv\Scripts\activate.bat"
) else (
    echo [INFO] No local venv found; using system Python environment.
)

REM 2. Initialize DuckDB system tables if database file does not exist
if not exist "database\erp_data.duckdb" (
    echo [INFO] Initializing DuckDB database schema...
    python database\schema.py
)

REM 3. Detect Local Network IPv4 address for mobile Wi-Fi PWA access
set "LAN_IP=127.0.0.1"
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notmatch '^169\.254\.' -and $_.IPAddress -ne '127.0.0.1' } | Select-Object -First 1 -ExpandProperty IPAddress)"`) do (
    set "LAN_IP=%%i"
)

REM 4. Start FastAPI Backend (port 8000) and Vite React PWA Frontend (port 5173)
echo [INFO] Starting FastAPI Backend on port 8000...
start "ERP Backend (FastAPI :8000)" cmd /k "cd /d "%~dp0" && (if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat) && (if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat) && python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload"

timeout /t 2 /nobreak >nul

echo [INFO] Starting React + Vite PWA Frontend on port 5173...
start "ERP Frontend (Vite PWA :5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev -- --host"

echo.
echo ============================================================================
echo   ERP Chatbot ^& Analytics PWA is starting!
echo ----------------------------------------------------------------------------
echo   Desktop Browser URL    : http://localhost:5173
echo   Office Wi-Fi Phone URL : http://%LAN_IP%:5173
echo   Backend API Docs       : http://localhost:8000/docs
echo ============================================================================
echo   Tip: Open the Phone URL on Android/iOS Chrome or Safari to install the PWA.
echo.
pause
