@echo off
REM ---------------------------------------------------------------------------
REM  The single daily 09:00 Asia/Colombo validation for Utharsika Team 18.
REM
REM  ONE scheduled task, TWO business dates, run SEQUENTIALLY:
REM
REM    Operation B  today's 09:00 assignment QA        -> 09-00 Assignment QA
REM    Operation A  YESTERDAY's EOD validation         -> EOD Summary,
REM                                                       PH Daily Register
REM                                                       Validation, and the
REM                                                       three-source tabs
REM
REM  Why B first: B is a snapshot and must be read as close to 09:00 as it
REM  can be, because its whole meaning is "what was assigned at the
REM  cutoff". A is retrospective - yesterday is closed and cannot change -
REM  so it loses nothing by waiting a minute.
REM
REM  Why sequential and not two scheduled tasks at 09:00: both write to the
REM  same Google workbook, and the Sheets quota counts REQUESTS PER MINUTE
REM  PER USER (~60). Two jobs in the same minute is exactly the contention
REM  that killed the 09:00 checkpoint on 2026-11-19 and a publish-worker
REM  pass on 2026-11-24. Running them back to back in one task also means
REM  there is only ever one thing to enable, disable or read a log for.
REM
REM  Why two processes and not one: `run_live_checkpoint.py` produces the
REM  report a lead reads every morning and has been through three
REM  incidents to get where it is. CONTRACT.md 5.3 keeps the three-source
REM  work out of it deliberately - a new database connection and a new set
REM  of writes inside that job would put its first failure in production.
REM  Separate processes share nothing but the clock.
REM
REM  Exit code: Operation B's, unless B succeeded and A failed, in which
REM  case A's. Both are always logged, and A runs even if B fails, because
REM  yesterday's EOD does not depend on today's snapshot.
REM     0 ok   1 failed   2 setup/approval error   3 nothing to do
REM     4 a required source was unavailable        5 partial write
REM
REM  Log: %LOCALAPPDATA%\team18_daily_0900_validation.log
REM ---------------------------------------------------------------------------
setlocal

set "LOG=%LOCALAPPDATA%\team18_daily_0900_validation.log"
set "REPO=%~dp0.."
set "PYTHONIOENCODING=utf-8"

echo ============================================================ >> "%LOG%"
echo [%DATE% %TIME%] starting the single 09:00 daily validation >> "%LOG%"

pushd "%REPO%"

REM --- Operation B: today's 09:00 assignment QA ---------------------------
echo [%DATE% %TIME%] B: today's 09:00 assignment QA >> "%LOG%"
cscript.exe //nologo "%~dp0run_live_checkpoint_hidden.vbs" 0900 >> "%LOG%" 2>&1
set "RC_B=%ERRORLEVEL%"
echo [%DATE% %TIME%] B finished rc=%RC_B% >> "%LOG%"

REM --- Operation A: yesterday's EOD validation ----------------------------
REM  --eod-previous-day derives the previous APPROVED WORKING day, so a
REM  Monday run reads Friday. No --force: the cutoff is anchored to the
REM  work date, and yesterday's 17:45 has passed by definition.
echo [%DATE% %TIME%] A: previous working day's EOD validation >> "%LOG%"
python "%~dp0run_three_source_checkpoint.py" --eod-previous-day --live >> "%LOG%" 2>&1
set "RC_A=%ERRORLEVEL%"
echo [%DATE% %TIME%] A finished rc=%RC_A% >> "%LOG%"

popd

set "RC=%RC_B%"
if "%RC_B%"=="0" set "RC=%RC_A%"

echo [%DATE% %TIME%] finished rc=%RC% (B=%RC_B% A=%RC_A%) >> "%LOG%"
if not "%RC%"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=%RC% - see the lines above >> "%LOG%"
)

endlocal & exit /b %RC%
