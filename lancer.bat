@echo off
REM Lanceur dictap - GUI sans console
REM Double-clic pour demarrer l'interface graphique.
cd /d "%~dp0"
start "" pythonw.exe interface.py
