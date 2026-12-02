@echo off
REM lancer_debug.bat - demarre dictap avec la console visible (pour depanner).
REM Le journal complet est dans %LOCALAPPDATA%\dictap\dictap.log
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo dictap n'est pas encore installe : double-clique d'abord sur installer.bat
    pause
    exit /b 1
)
".venv\Scripts\python.exe" interface.py
echo.
echo Journal : %LOCALAPPDATA%\dictap\dictap.log
pause
