' Launch the PH evening EOD run (all approved teams) with no console window.
' The minute is configuration - reconciliation_checkpoint.run_at, 17:15 since
' 2026-12-04 - and `1755` here is a name, not a clock reading.
'
' WHY THIS EXISTS
' ---------------
' A scheduled task registered under InteractiveToken runs its action behind a
' VISIBLE console window. A console process receives a control event when that
' window is closed - or when the session that started it ends - and dies with
' 0xC000013A, STATUS_CONTROL_C_EXIT. The work is abandoned mid-run and the
' scheduler's Last Run Result is the kill code rather than a business failure,
' so nothing in the report says what was lost.
'
' This is not hypothetical on this machine:
'
'   2026-12-01 17:55:04  DM_Dashboard_EOD_1755   -> 0xC000013A
'   2026-12-02 17:55:02  DM_Dashboard_EOD_1755   -> 0xC000013A
'   2026-12-03 15:00:02  DM_EOD_Validation_1500  -> 0xC000013A
'   2026-12-03 17:55:25  DM_Dashboard_EOD_1755   -> 0xC000013A
'   2026-12-03 09:04:36  Team18_Daily_0900_Validation -> 0xC000013A
'
' Each died about two seconds after starting, so no work was done at all. The
' DM dashboard EOD has therefore been missing for three consecutive working
' days, and the 09:00 run of 2026-12-03 abandoned phase 2 for every team.
'
' An evening job is the MOST exposed of all: the end of the working day is
' when somebody is most likely to close a window or log off. So this run uses the hidden
' launcher from the first day rather than earning the incident first. The
' pattern is already here three times - run_all_teams_0900_hidden.vbs,
' run_live_checkpoint_hidden.vbs and publish_request_worker_hidden.vbs.
'
'   cscript //nologo run_all_teams_1755_hidden.vbs
'
' WHAT THIS DOES NOT DO
' ---------------------
' It starts run_all_teams_1755.cmd and nothing else. The team list, the
' pacing, the bounded retries, --live and every approval gate belong to that
' file and to run_all_teams_1755.py. This adds no flag, grants no permission
' and changes no schedule. Hiding a window is not a business change: a run
' that would have failed still fails, and with the same exit code, which is
' passed straight back to the scheduler.
'
' Arguments are forwarded, so a one-team test or a --date replay can be run
' through the same launcher without editing this file.

Option Explicit

Dim args, i, here, cmd, shell, quoted

here = Left(WScript.ScriptFullName, _
            InStrRev(WScript.ScriptFullName, "\"))
cmd = """" & here & "run_all_teams_1755.cmd"""

Set args = WScript.Arguments
For i = 0 To args.Count - 1
    quoted = args(i)
    ' Quote anything with a space; leave flags such as --live alone.
    If InStr(quoted, " ") > 0 Then
        quoted = """" & quoted & """"
    End If
    cmd = cmd & " " & quoted
Next

Set shell = CreateObject("WScript.Shell")
' 0 = hidden window, True = wait, so the exit code reaching the scheduler is
' the run's own worst-outcome code and not the launcher's.
WScript.Quit shell.Run(cmd, 0, True)
