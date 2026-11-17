@echo off
REM ---------------------------------------------------------------------------
REM  What the Team 18 scheduled jobs actually run.
REM
REM    run_live_checkpoint.cmd 0900
REM    run_live_checkpoint.cmd 1500
REM
REM  It appends to %LOCALAPPDATA%\team18_live_checkpoint.log, which is the
REM  execution evidence: a job that did not run leaves no line there, so
REM  "the trigger exists" can never be mistaken for "the job ran".
REM
REM  No credential is written here. EOD_GSHEETS_CRED_FILE is read from the
REM  user environment, where it was set once; the Google token lives in
REM  %USERPROFILE%\.eod_secrets and the database DSN beside it.
REM ---------------------------------------------------------------------------
setlocal
set CHECKPOINT=%~1
if "%CHECKPOINT%"=="" set CHECKPOINT=0900

set REPO=%~dp0..
set LOG=%LOCALAPPDATA%\team18_live_checkpoint.log
set PYTHONIOENCODING=utf-8

for /f "tokens=*" %%t in ('powershell -NoProfile -Command "(Get-Date).ToString(\"yyyy-MM-ddTHH:mm:ssK\")"') do set STAMP=%%t

echo. >> "%LOG%"
echo ==== %STAMP% checkpoint %CHECKPOINT% starting ==== >> "%LOG%"

pushd "%REPO%"
python automation\run_live_checkpoint.py --checkpoint %CHECKPOINT% --live >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%
popd

echo ==== checkpoint %CHECKPOINT% finished rc=%RC% ==== >> "%LOG%"
endlocal & exit /b %RC%
