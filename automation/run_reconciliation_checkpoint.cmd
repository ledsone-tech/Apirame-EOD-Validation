@echo off
REM ---------------------------------------------------------------------------
REM  Launcher for the Team 18 EOD reconciliation checkpoint:
REM  the business cutoff is read from config (`reconciliation_checkpoint.time`,
REM  17:45 until 2026-12-04 and 17:15 from it), and the trigger is its
REM  `run_at`. Neither is a literal here. The task this launcher belongs to,
REM  `Team18_EOD_Reconciliation`, is DISABLED and superseded by the all-teams
REM  evening run; see CONTRACT.md 5.0a and 1.30.
REM
REM  Task Scheduler runs this, not python directly, so that every run leaves
REM  an execution log with its exit code. A trigger that exists is not a run;
REM  this file is what makes the difference auditable.
REM
REM  --live is deliberate and was authorised on 2026-11-25. Without it the
REM  run reads every source, exits 0 and writes NOTHING, so the scheduled
REM  validation could never be read back and never verified - an exit code of
REM  0 from a dry run looks exactly like a successful publish in the log.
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
echo [%DATE% %TIME%] starting --checkpoint 1745 --live >> "%LOG%"

pushd "%REPO%"
python "%RUNNER%" --checkpoint 1745 --live >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
popd

echo [%DATE% %TIME%] finished rc=%RC% >> "%LOG%"

if not "%RC%"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=%RC% - see the lines above >> "%LOG%"
)

endlocal & exit /b %RC%
