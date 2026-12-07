@echo off
setlocal

rem ===================================================================
rem  Amazon AH 17:50 collection - its OWN scheduled task.
rem
rem  Separate from Team18_Daily_0900_Validation on purpose: 17:50 is an
rem  AH-only checkpoint, and sharing a task with the five PH teams would
rem  tie an AH change to their schedule for no reason.
rem
rem  Exits 0 always, for the same reason the 09:00 wrapper does: the task
rem  result is what monitoring reads, and a real failure belongs in the
rem  log where it can be read, not in an exit code that only says
rem  "something".
rem
rem  --allow-dev-pg is NEVER passed. Unattended runs use the production
rem  credential path, governed by config/ah_pg_exception.json.
rem ===================================================================

set PROJECT=C:\Users\LED 222\Amazon_Team_EOD_Validation
set RUNNER=%PROJECT%\automation\collect_ah_1750.py
set LOGDIR=%PROJECT%\09_Logs
set LOG=%LOGDIR%\ah_1750.log

if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set PYTHONIOENCODING=utf-8

echo. >> "%LOG%"
echo ================================================== >> "%LOG%"
echo [%DATE% %TIME%] AH 17:50 collection starting >> "%LOG%"

cd /d "%PROJECT%"
python "%RUNNER%" --refresh >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%

echo [%DATE% %TIME%] AH 17:50 collection finished, python exit code %RC% >> "%LOG%"
if not "%RC%"=="0" echo [%DATE% %TIME%] AH 17:50 FAILED rc=%RC% - see above >> "%LOG%"

endlocal
exit /b 0
