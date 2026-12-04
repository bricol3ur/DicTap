@echo off
REM build_exe.bat - genere le dossier dist\DicTap\ (dictap.exe + bibliotheques).
REM Mode --onedir (et non --onefile) : les DLL Qt restent des fichiers separes
REM et remplacables, comme le demande la licence LGPL v3 de Qt / PySide6.
REM Pre-requis : avoir lance installer.bat. PyInstaller est installe dans .venv.
REM Teste le 2026-12-04 (voir CONTEXTE_CLAUDE.md).
setlocal
cd /d "%~dp0"

echo ============================================
echo   dictap - generation de l'executable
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
echo Generation (1 a 3 minutes)...
echo.

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --noconsole --onedir ^
    --name "DicTap" ^
    --icon "assets\dictap.ico" ^
    --add-data "assets;assets" ^
    --collect-all faster_whisper ^
    --collect-all sounddevice ^
    --collect-all keyboard ^
    --collect-all ctranslate2 ^
    --collect-all onnxruntime ^
    --collect-binaries nvidia.cublas ^
    --collect-binaries nvidia.cuda_nvrtc ^
    --hidden-import "winsound" ^
    --exclude-module av ^
    interface.py
if errorlevel 1 goto :echec

echo.
echo Copie des textes de licence...
xcopy /e /i /y "licenses" "dist\DicTap\licenses" >nul
if errorlevel 1 goto :echec
copy /y "packaging\Creer un raccourci sur le Bureau.bat" "dist\DicTap\" >nul
if errorlevel 1 goto :echec
copy /y "LICENSE" "dist\DicTap\" >nul
if errorlevel 1 goto :echec
copy /y "packaging\DicTap.nfo" "dist\DicTap\" >nul
if errorlevel 1 goto :echec

echo.
echo ============================================
echo   Succes : dist\DicTap\DicTap.exe
echo   Distribue le dossier dist\DicTap\ en entier
echo   (il contient le sous-dossier licenses\).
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
