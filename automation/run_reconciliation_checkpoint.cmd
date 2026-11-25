@echo off
REM ---------------------------------------------------------------------------
REM  Launcher for the Team 18 EOD reconciliation checkpoint (17:50 Asia/Colombo).
REM
REM  Task Scheduler runs this, not python directly, so that every run leaves
REM  an execution log with its exit code. A trigger that exists is not a run;
REM  this file is what makes the difference auditable.
REM
REM  Exit codes are passed through unchanged, so the scheduler's
REM  LastTaskResult stays meaningful:
REM     0 ok   1 failed   2 setup/approval error   3 nothing to do
REM     4 a required source was unavailable        5 partial write
REM
REM  Log: %LOCALAPPDATA%\team18_eod_reconciliation.log
REM ---------------------------------------------------------------------------
setlocal

set "LOG=%LOCALAPPDATA%\team18_eod_reconciliation.log"
set "REPO=%~dp0.."
set "RUNNER=%~dp0run_three_source_checkpoint.py"

REM PYTHONIOENCODING keeps the pound sign and the dashes in the report from
REM dying on the console codepage, which would fail a run for no good reason.
set "PYTHONIOENCODING=utf-8"

echo ============================================================ >> "%LOG%"
echo [%DATE% %TIME%] starting --checkpoint 1745 >> "%LOG%"

pushd "%REPO%"
python "%RUNNER%" --checkpoint 1745 >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
popd

echo [%DATE% %TIME%] finished rc=%RC% >> "%LOG%"

if not "%RC%"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=%RC% - see the lines above >> "%LOG%"
)

endlocal & exit /b %RC%
