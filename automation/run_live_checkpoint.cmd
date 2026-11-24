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
REM
REM  THE 09:00 RUN REFRESHES THE CENTRAL TASK QUEUE FIRST.
REM  The queue's system half was five days stale on 2026-11-24 - sixteen
REM  rows dated the 19th - so the lead was reading last week's robot
REM  against today's work. The refresh retires system rows that are not
REM  today's, archives them, and writes today's. It runs BEFORE the
REM  checkpoint because the 09:00 QA reads the queue, and reading it
REM  first would report yesterday's rows as today's assignments.
REM
REM  Its exit code is logged but NOT propagated: the Assignment QA is the
REM  report a lead opens at 09:00, and a queue refresh that failed must
REM  not take the QA down with it. The refresh refuses to retire anything
REM  when it cannot read My Work, so a failure leaves the queue as it was
REM  rather than emptied.
REM
REM  No second scheduled task exists for this. It is the same job.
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

REM  A goto, not an if(...) block. Inside a parenthesised block cmd
REM  expands %ERRORLEVEL% once at PARSE time, so it would log the value
REM  from before the refresh ran - and !ERRORLEVEL! needs delayed
REM  expansion that is not enabled here. Outside a block it expands per
REM  line and reports what actually happened.
if not "%CHECKPOINT%"=="0900" goto :after_queue
echo ---- central task queue refresh ---- >> "%LOG%"
python automation\refresh_central_queue.py --live >> "%LOG%" 2>&1
echo ---- queue refresh rc=%ERRORLEVEL% ---- >> "%LOG%"
:after_queue

python automation\run_live_checkpoint.py --checkpoint %CHECKPOINT% --live >> "%LOG%" 2>&1
set RC=%ERRORLEVEL%

REM  THE 15:00 RUN THEN FILLS THE EOD-EVIDENCE COLUMNS.
REM  After the checkpoint, not before: the checkpoint writes the 15:00
REM  report's own columns and this fills the appended evidence ones on
REM  the rows it just wrote.
REM
REM  Its exit code is logged but NOT propagated, for the same reason as
REM  the 09:00 queue refresh: the EOD validation report is what a lead
REM  opens at 15:00, and a missing evidence source must not take it
REM  down. Exit 4 means the PH Dashboard could not be read, in which
REM  case it writes NOTHING and the last verified reading stays on the
REM  tab - a source that did not answer has no rows, and no rows is not
REM  zero rows.
REM
REM  As at 2026-11-24 it exits 4 every time: ph_dashboard is on
REM  169.58.91.229:5432 and no read-only credential for it has been
REM  supplied. The step is wired so that it starts working the moment
REM  one is, with no further change here.
REM
REM  Again a goto rather than an if(...) block, so %ERRORLEVEL% is
REM  expanded per line instead of once at parse time.
if not "%CHECKPOINT%"=="1500" goto :after_evidence
echo ---- PH Dashboard EOD evidence ---- >> "%LOG%"
python automation\run_ph_evidence.py --live >> "%LOG%" 2>&1
echo ---- ph evidence rc=%ERRORLEVEL% ---- >> "%LOG%"
:after_evidence
popd

echo ==== checkpoint %CHECKPOINT% finished rc=%RC% ==== >> "%LOG%"
endlocal & exit /b %RC%
