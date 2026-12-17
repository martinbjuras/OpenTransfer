@echo off
setlocal
cd /d "%~dp0\.."

if not exist ".venv" (
    echo Creating Python virtual environment...
    python -m venv .venv
    .venv\Scripts\pip install -e .
)

if not exist "backend\opentransfer\static\index.html" (
    echo Building frontend...
    npm --prefix frontend install
    npm --prefix frontend run build
)

.venv\Scripts\opentransfer %*
