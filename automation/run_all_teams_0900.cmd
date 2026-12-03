@echo off
REM ---------------------------------------------------------------------------
REM  The ONE 09:00 Asia/Colombo PH morning validation, for every approved team.
REM
REM  This is what Team18_Daily_0900_Validation invokes as of 2026-11-30, on
REM  the requester's instruction to reuse the existing scheduler rather than
REM  register three more. It replaces run_daily_0900_validation.cmd as the
REM  task's action; that file is KEPT, unchanged, as the single-team path and
REM  as the rollback target. The pre-change task definition is exported to
REM  ~/.eod_secrets/Team18_Daily_0900_Validation.backup_2026-11-30_premultiteam.xml
REM
REM  All orchestration - the team list, snapshot-first ordering, quota pacing,
REM  bounded backoff, per-team isolation and the consolidated summary - lives
REM  in run_all_teams_0900.py, because retry and summary logic in batch is how
REM  a scheduled job fails silently. This file only starts it and passes the
REM  exit code through.
REM
REM  Teams, order and pacing come from config/ph_morning_run.json. Team 20
REM  (Renuha) is out of scope and has no profile.
REM
REM  Exit code is the WORST outcome across all teams, so the scheduler's Last
REM  Run Result is never a false 0 - and never a reason a later team was
REM  skipped, because one team's failure does not stop the rest.
REM     0 ok   1 a team failed   2 setup/approval error   3 not a working day
REM     4 a required source was unavailable                5 partial write
REM
REM  Log: %LOCALAPPDATA%\ph_all_teams_0900.log  (appended, one block per run)
REM ---------------------------------------------------------------------------
setlocal

set "LOG=%LOCALAPPDATA%\ph_all_teams_0900.log"
set "REPO=%~dp0.."
set "PYTHONIOENCODING=utf-8"

echo ============================================================ >> "%LOG%"
echo [%DATE% %TIME%] starting the 09:00 PH morning run (all approved teams) >> "%LOG%"

pushd "%REPO%"
python "%~dp0run_all_teams_0900.py" --live >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
popd

echo [%DATE% %TIME%] finished rc=%RC% >> "%LOG%"
if not "%RC%"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=%RC% - see the consolidated summary above >> "%LOG%"
)

endlocal & exit /b %RC%
