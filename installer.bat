@echo off
REM installer.bat - cree l'environnement virtuel .venv (Python 3.14)
REM et y installe les dependances de dictap. Peut etre relance sans risque.
REM Rien n'est installe dans le Python global.
setlocal
cd /d "%~dp0"

echo ============================================
echo   dictap - installation
echo ============================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] Le lanceur Python "py" est introuvable.
    echo Installe Python 3.14 depuis https://www.python.org/downloads/windows/
    goto :echec
)

py -3.14 --version >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] Python 3.14 est introuvable ^(py -3.14^).
    echo Installe Python 3.14 depuis https://www.python.org/downloads/windows/
    goto :echec
)

if exist ".venv\Scripts\python.exe" (
    echo [1/4] Environnement virtuel .venv deja present.
) else (
    echo [1/4] Creation de l'environnement virtuel .venv...
    py -3.14 -m venv .venv
    if errorlevel 1 goto :echec
)

echo.
echo [2/4] Mise a jour de pip dans .venv...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :echec

echo.
if exist "requirements-lock.txt" (
    echo [3/4] Installation des dependances ^(versions exactes : requirements-lock.txt^)...
    ".venv\Scripts\python.exe" -m pip install -r requirements-lock.txt
) else (
    echo [3/4] Installation des dependances ^(requirements.txt^)...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
if errorlevel 1 goto :echec

echo.
echo [4/4] Verification...
".venv\Scripts\python.exe" -c "import faster_whisper, keyboard, sounddevice, numpy, pyperclip, PySide6.QtWidgets; print('Dependances OK')"
if errorlevel 1 goto :echec

echo.
echo ============================================
echo   Installation terminee.
echo   Double-clique sur lancer.bat pour demarrer.
echo ============================================
pause
exit /b 0

:echec
echo.
echo [ERREUR] L'installation a echoue. Lis les messages ci-dessus.
echo Une connexion Internet est necessaire pour telecharger les dependances.
pause
exit /b 1
