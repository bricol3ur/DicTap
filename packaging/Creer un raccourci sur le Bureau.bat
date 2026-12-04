@echo off
REM Cree un raccourci DicTap sur le Bureau (a lancer depuis le dossier de DicTap.exe).
setlocal
if not exist "%~dp0DicTap.exe" (
    echo [ERREUR] DicTap.exe est introuvable a cote de ce fichier.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\DicTap.lnk'); $s.TargetPath = '%~dp0DicTap.exe'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = '%~dp0DicTap.exe,0'; $s.Description = 'DicTap - dictee vocale locale'; $s.Save()"
if errorlevel 1 (
    echo [ERREUR] Le raccourci n'a pas pu etre cree.
    pause
    exit /b 1
)
echo Raccourci DicTap cree sur le Bureau.
pause
