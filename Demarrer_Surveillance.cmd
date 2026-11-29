@echo off
setlocal
cd /d "%~dp0"
set "ATTENDO_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%ATTENDO_PYTHON%" set "ATTENDO_PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not exist "%ATTENDO_PYTHON%" (
    echo Environnement Python introuvable : .venv doit se trouver dans le dossier du projet ou son dossier parent.
    exit /b 1
)
rem Flask charge .env comme le serveur web : ne pas forcer une autre base ici.
"%ATTENDO_PYTHON%" -m flask --app app surveiller-seances
endlocal
