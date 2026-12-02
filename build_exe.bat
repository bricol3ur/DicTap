@echo off
REM build_exe.bat - genere dist\dictap.exe (sans Python a installer).
REM Pre-requis : avoir lance installer.bat. PyInstaller est installe dans .venv.
REM NON TESTE depuis la refonte : a valider une fois l'interface terminee.
setlocal
cd /d "%~dp0"

echo ============================================
echo   dictap - generation de l'executable .exe
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERREUR] Lance d'abord installer.bat
    goto :echec
)

".venv\Scripts\python.exe" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo Installation de PyInstaller dans .venv...
    ".venv\Scripts\python.exe" -m pip install pyinstaller
    if errorlevel 1 goto :echec
)

echo.
echo Nettoyage des builds precedents...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo Generation de l'executable (1 a 3 minutes)...
echo.

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --noconsole --onefile ^
    --name "dictap" ^
    --icon "dictap.ico" ^
    --add-data "dictap.ico;." ^
    --collect-all faster_whisper ^
    --collect-all sounddevice ^
    --collect-all keyboard ^
    --hidden-import "winsound" ^
    interface.py
if errorlevel 1 goto :echec

echo.
echo ============================================
echo   Succes : dist\dictap.exe
echo   Le modele Whisper sera telecharge au premier lancement
echo   dans %USERPROFILE%\.cache\huggingface\
echo ============================================
pause
exit /b 0

:echec
echo.
echo [ERREUR] La generation a echoue. Lis les messages ci-dessus.
pause
exit /b 1
