@echo off
REM ---------------------------------------------------------------------------
REM  The ONE 17:55 Asia/Colombo PH EVENING EOD validation, for every approved
REM  team. Requested 2026-12-03: every team's EOD validated the same evening,
REM  not the next morning.
REM
REM  This runs phases A and A2 for TODAY. It does NOT run phase B - B is the
REM  09:00 assignment snapshot, and a 17:55 reading of it would either be
REM  relabelled 09:00 or become a second snapshot nobody approved.
REM
REM  17:55 is not a new business time: the cutoff is each team's already
REM  approved `reconciliation_checkpoint` (17:45), and 17:55 is the minute
REM  collector/checkpoints.py already documents for the scheduler, ten
REM  minutes clear of Team18_Central_Queue_Publisher_1745 because the Sheets
REM  quota counts requests per minute per user.
REM
REM  All orchestration - the team list, the quota pacing, the bounded backoff,
REM  per-team isolation and the consolidated summary - lives in
REM  run_all_teams_1755.py, which reuses run_all_teams_0900.py's own helpers
REM  so there is ONE definition of the pacing and of the rc vocabulary. This
REM  file only starts it and passes the exit code through.
REM
REM  Teams, order and pacing come from config/ph_morning_run.json - the same
REM  approved list the 09:00 run uses.
REM
REM  The 09:00 run is UNCHANGED and still does B, A and A2 for the previous
REM  working day. That is the safety net for an evening this run fails or the
REM  PC is off, and it is idempotent.
REM
REM  Exit code is the WORST outcome across all teams.
REM     0 ok   1 a team failed   2 setup/approval error   3 not a working day
REM     4 a required source was unavailable                5 partial write
REM
REM  Log: %LOCALAPPDATA%\ph_all_teams_1755.log  (appended, one block per run)
REM ---------------------------------------------------------------------------
setlocal

set "LOG=%LOCALAPPDATA%\ph_all_teams_1755.log"
set "REPO=%~dp0.."
set "PYTHONIOENCODING=utf-8"

echo ============================================================ >> "%LOG%"
echo [%DATE% %TIME%] starting the 17:55 PH evening EOD run (all approved teams) >> "%LOG%"

pushd "%REPO%"
python "%~dp0run_all_teams_1755.py" --live >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
popd

echo [%DATE% %TIME%] finished rc=%RC% >> "%LOG%"
if not "%RC%"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=%RC% - see the consolidated summary above >> "%LOG%"
)

endlocal & exit /b %RC%
