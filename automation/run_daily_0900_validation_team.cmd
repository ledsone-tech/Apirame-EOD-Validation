@echo off
REM ---------------------------------------------------------------------------
REM  The daily morning validation for ONE non-default PH team.
REM
REM    run_daily_0900_validation_team.cmd team19
REM
REM  Same three operations, same order and same exit-code discipline as
REM  run_daily_0900_validation.cmd (Team 18), but parameterised by team:
REM
REM    B   today's assignment QA            -> 09-00 Assignment QA,
REM                                            Today's Assignments,
REM                                            Employee Task Updates,
REM                                            Late Arrival Reconciliation,
REM                                            Escalation History,
REM                                            Daily Archive Index
REM    A   the PREVIOUS WORKING day's EOD   -> EOD Summary + the four
REM                                            Three-Source tabs
REM    A2  that same EOD                    -> 15-00 EOD Validation
REM                                            (skipped when A fails)
REM
REM  WHY THIS IS A SEPARATE FILE FROM TEAM 18's
REM  ------------------------------------------
REM  Team 18's launcher is the one that has actually run in production and
REM  is registered. Adding a parameter to it would put every team's first
REM  failure inside the job the lead depends on every morning. This file
REM  carries the team argument; Team 18's stays untouched.
REM
REM  WHY TEAMS MUST NOT SHARE A MINUTE
REM  ---------------------------------
REM  The Google Sheets quota is counted PER MINUTE PER USER (~60 reads) and
REM  ONE checkpoint makes about 50 of them. Running three teams back to
REM  back raised APIError 429 on 2026-11-30 - the same contention that
REM  killed the 09:00 checkpoint on 2026-11-19. So each team gets its OWN
REM  trigger minute, and the installer refuses to register two teams in one
REM  minute. Do not "optimise" this into a single loop over four teams.
REM
REM  Exit code: B's, unless B succeeded and A failed, then A's, then A2's -
REM  the first failure wins so a later success never masks it.
REM     0 ok   1 failed   2 setup/approval error   3 nothing to do
REM     4 a required source was unavailable        5 partial write
REM
REM  Log: %LOCALAPPDATA%\<team>_daily_0900_validation.log
REM ---------------------------------------------------------------------------
setlocal EnableDelayedExpansion

if "%~1"=="" (
    echo refusing to run: no team key given.
    echo   usage: run_daily_0900_validation_team.cmd ^<team19^|team22^|team23^>
    echo A launcher that guesses its own team would write one team's report
    echo into another team's workbook.
    exit /b 2
)
set "TEAM=%~1"

if /i "%TEAM%"=="team18" (
    echo refusing: Team 18 has its own registered launcher,
    echo run_daily_0900_validation.cmd. Use that one.
    exit /b 2
)
if /i "%TEAM%"=="team20" (
    echo refusing: team20 ^(Renuha^) is OUT OF SCOPE by the requester's
    echo instruction of 2026-11-30. It has no profile or configuration.
    exit /b 2
)

set "LOG=%LOCALAPPDATA%\%TEAM%_daily_0900_validation.log"
set "REPO=%~dp0.."
set "PYTHONIOENCODING=utf-8"

echo ============================================================ >> "%LOG%"
echo [%DATE% %TIME%] starting the daily 09:00 validation for %TEAM% >> "%LOG%"

pushd "%REPO%"

REM --- Operation B: today's assignment QA --------------------------------
echo [%DATE% %TIME%] B: today's assignment QA (%TEAM%) >> "%LOG%"
python "%~dp0run_live_checkpoint.py" --checkpoint 0900 --live --team %TEAM% >> "%LOG%" 2>&1
set "RC_B=%ERRORLEVEL%"
echo [%DATE% %TIME%] B finished rc=%RC_B% >> "%LOG%"

REM --- Operation A: the previous working day's EOD -----------------------
echo [%DATE% %TIME%] A: previous working day's EOD (%TEAM%) >> "%LOG%"
python "%~dp0run_three_source_checkpoint.py" --eod-previous-day --live --team %TEAM% >> "%LOG%" 2>&1
set "RC_A=%ERRORLEVEL%"
echo [%DATE% %TIME%] A finished rc=%RC_A% >> "%LOG%"

REM --- A2: the same EOD onto the lead's 15-00 EOD Validation tab ---------
set "RC_A2=0"
if "%RC_A%"=="0" (
    echo [%DATE% %TIME%] A2: same EOD onto 15-00 EOD Validation >> "%LOG%"
    python "%~dp0write_eod_to_1500_tab.py" --live --team %TEAM% >> "%LOG%" 2>&1
    set "RC_A2=!ERRORLEVEL!"
    echo [%DATE% %TIME%] A2 finished rc=!RC_A2! >> "%LOG%"
) else (
    echo [%DATE% %TIME%] A2 SKIPPED - A failed rc=%RC_A% >> "%LOG%"
)

popd

set "RC=%RC_B%"
if "%RC_B%"=="0" set "RC=%RC_A%"
if "%RC_B%"=="0" if "%RC_A%"=="0" set "RC=!RC_A2!"

echo [%DATE% %TIME%] finished rc=!RC! (B=%RC_B% A=%RC_A% A2=!RC_A2!) >> "%LOG%"
if not "!RC!"=="0" (
    echo [%DATE% %TIME%] NON-ZERO EXIT rc=!RC! - see the lines above >> "%LOG%"
)

endlocal & exit /b %RC%
