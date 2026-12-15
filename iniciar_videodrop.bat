@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Preparando ambiente Python pela primeira vez...
    python -m venv .venv
    if errorlevel 1 (
        echo Python nao encontrado. Instale o Python 3 em https://www.python.org/downloads/
        pause
        exit /b 1
    )
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo Iniciando VideoDrop...
start "" http://localhost:8000
.venv\Scripts\python.exe run.py
pause
