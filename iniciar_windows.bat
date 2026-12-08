@echo off
REM Baby Dog Audit - inicia o programa no Windows (duplo clique).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente Python pela primeira vez...
    python -m venv .venv || (echo Instale o Python 3.11 ou superior: https://www.python.org/downloads/ & pause & exit /b 1)
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause & exit /b 1)
)
".venv\Scripts\python.exe" -m streamlit run app\main.py
pause
