@echo off
REM Lancement planifié du reporting (Windows, Planificateur de tâches).
REM Création des tâches (invite de commandes, à adapter au chemin du projet) :
REM   schtasks /Create /TN "Reporting hebdo interventions" /SC WEEKLY /D MON /ST 07:00 ^
REM            /TR "C:\Telecom_Operations_Performance_BI\scripts\run_reporting.bat weekly"
REM   schtasks /Create /TN "Reporting mensuel interventions" /SC MONTHLY /D 1 /ST 07:30 ^
REM            /TR "C:\Telecom_Operations_Performance_BI\scripts\run_reporting.bat monthly"
REM Variables facultatives : TOB_PG_DSN (source PostgreSQL), TOB_SMTP_HOST (envoi réel).
setlocal
cd /d "%~dp0.."
set FREQ=%1
if "%FREQ%"=="" set FREQ=all
if not exist reports\automated\logs mkdir reports\automated\logs
set ARGS=--frequency %FREQ%
if defined TOB_PG_DSN set ARGS=%ARGS% --source postgres --to-db
if defined TOB_SMTP_HOST set ARGS=%ARGS% --send
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set TS=%%i
python -m src.reporting.run %ARGS% > reports\automated\logs\%TS%_%FREQ%.log 2>&1
if errorlevel 1 (echo Echec du reporting, voir reports\automated\logs\%TS%_%FREQ%.log & exit /b 1)
type reports\automated\logs\%TS%_%FREQ%.log
