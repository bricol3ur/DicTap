@echo off
REM installer.bat - installe les dependances Python de dictap
REM Double-clique pour executer.

cd /d "%~dp0"

echo ============================================
echo   dictap - installation des dependances
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] Python n'est pas installe ou pas dans le PATH.
    echo.
    echo Telecharge Python 3.10+ sur https://www.python.org/downloads/windows/
    echo et during l'installation, COCHE "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

echo [1/2] Mise a jour de pip...
python -m pip install --upgrade pip

echo.
echo [2/2] Installation des dependances...
pip install -r requirements.txt

if errorlevel 1 (
    echo.
    echo [ERREUR] Echec de l'installation. Verifie ta connexion internet
    echo et relance ce script.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Installation terminee !
echo   Double-clique sur lancer.bat pour demarrer.
echo ============================================
pause
