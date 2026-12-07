@echo off
setlocal

rem ===================================================================
rem  Amazon AH EOD 09:00 refresh - the FINAL phase of
rem  Team18_Daily_0900_Validation.
rem
rem  Two rules are enforced here, not by convention:
rem
rem  1. This script ALWAYS EXITS 0.
rem     The AH phase runs after the five PH teams. Task Scheduler reports
rem     the LAST action's exit code as the task result, so a non-zero exit
rem     here would make a successful PH run look failed and would invalidate
rem     the morning's monitoring. A real AH failure is recorded in the log
rem     and in the run's own ledger instead.
rem
rem  2. --allow-dev-pg is NEVER passed.
rem     That switch is for supervised integration testing only. An unattended
rem     run uses the production credential path, which is governed by
rem     config/ah_pg_exception.json and closes on its own when that expires.
rem ===================================================================

set PROJECT=C:\Users\LED 222\Amazon_Team_EOD_Validation
set RUNNER=%PROJECT%\automation\run_ah_sheetpg.py
set LOGDIR=%PROJECT%\09_Logs
set LOG=%LOGDIR%\ah_0900.log

if not exist "%LOGDIR%" mkdir "%LOGDIR%"

set PYTHONIOENCODING=utf-8

for /f "tokens=1-3 delims=/ " %%a in ("%DATE%") do set TODAY=%%c-%%b-%%a
echo. >> "%LOG%"
echo ================================================== >> "%LOG%"
echo [%DATE% %TIME%] AH 09:00 phase starting >> "%LOG%"

cd /d "%PROJECT%"
python "%RUNNER%" --refresh-now >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%

echo [%DATE% %TIME%] AH 09:00 phase finished, python exit code %RC% >> "%LOG%"

if not "%RC%"=="0" (
  echo [%DATE% %TIME%] AH FAILED rc=%RC% - the five PH teams already >> "%LOG%"
  echo                 completed and are NOT affected. Exiting 0 so the >> "%LOG%"
  echo                 shared task result still reflects the PH run. >> "%LOG%"
)

endlocal
exit /b 0
