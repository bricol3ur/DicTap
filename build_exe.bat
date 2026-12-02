@echo off
REM build_exe.bat - genere un executable Windows standalone dictap.exe
REM
REM Resultat : dist/dictap/ ou dist/dictap.exe (un seul fichier)
REM
REM Pre-requis : avoir lance installer.bat avant.

cd /d "%~dp0"

echo ============================================
echo   dictap - generation de l'executable .exe
echo ============================================
echo.

where pyinstaller >nul 2>nul
if errorlevel 1 (
    echo Installation de PyInstaller...
    pip install pyinstaller
)

echo.
echo Nettoyage des builds precedents...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo Generation de l'executable (peut prendre 1-3 minutes)...
echo.

pyinstaller --noconfirm --noconsole --onefile ^
    --name "dictap" ^
    --icon "dictap.ico" ^
    --add-data "dictap.ico;." ^
    --collect-all customtkinter ^
    --collect-all faster_whisper ^
    --collect-all sounddevice ^
    --collect-all keyboard ^
    --hidden-import "winsound" ^
    interface.py

if errorlevel 1 (
    echo.
    echo [ERREUR] La generation a echoue. Verifie les messages ci-dessus.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Succes !
echo   Executable : dist\dictap.exe
echo   Tu peux le copier ailleurs et le lancer
echo   en double-cliquant (pas besoin de Python).
echo ============================================
echo.
echo Note : le modele Whisper (~488 Mo pour "small")
echo        sera telecharge au premier lancement de
echo        dictap.exe, dans ton dossier utilisateur.
echo.
pause
