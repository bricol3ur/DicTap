@echo off
REM lancer.bat - demarre dictap sans console (Python de l'environnement .venv).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo dictap n'est pas encore installe : double-clique d'abord sur installer.bat
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" interface.py
