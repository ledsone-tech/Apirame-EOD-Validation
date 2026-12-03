' Launch the 09:00 PH morning run (all approved teams) with no console window.
'
' WHY THIS EXISTS
' ---------------
' Team18_Daily_0900_Validation is registered under InteractiveToken, so its
' action ran run_all_teams_0900.cmd behind a VISIBLE console window. A console
' process receives a control event when that window is closed - or when the
' session that started it ends - and dies with 0xC000013A,
' STATUS_CONTROL_C_EXIT.
'
' On 2026-12-03 that is exactly what happened. The 09:00 run started cleanly,
' wrote the 09:00 assignment snapshot (phase B) for team18, team19 and team22,
' and was then killed at 09:04:36 in the middle of team23/B:
'
'     09:04:07   team22 B -> PASS
'     09:04:29   team23 B starting
'     09:04:36     team23/B attempt 1 rc=3221225786 (7.4s)   <- log stops dead
'
' The run never reached PHASE 2, which is where A (the previous working day's
' EOD -> `EOD Summary` and the four Three-Source tabs) and A2 (`15-00 EOD
' Validation`) are written. So all five teams' EOD Summary silently kept the
' previous block all morning, and the scheduler's own Last Run Result was the
' kill code rather than a business failure - the same shape of incident as
' 2026-12-01, where four A phases were abandoned and nobody noticed until a
' lead asked.
'
' This is the same failure, and the same remedy, as
' `run_live_checkpoint_hidden.vbs` and `publish_request_worker_hidden.vbs` in
' this folder, both of whose comments name 0xC000013A. The pattern was already
' here twice; the 09:00 task simply never used it.
'
'   cscript //nologo run_all_teams_0900_hidden.vbs
'
' WHAT THIS DOES NOT DO
' ---------------------
' It starts run_all_teams_0900.cmd and nothing else. The team list, the
' snapshot-first ordering, the quota pacing, the bounded retries, --live and
' every approval gate belong to that file and to run_all_teams_0900.py. This
' adds no flag, grants no permission and changes no schedule. Hiding a window
' is not a business change: a run that would have failed still fails, and with
' the same exit code.
'
' Any argument given here is passed through to the .cmd untouched, so the
' single-team rollback path stays available without editing this file.

Option Explicit

Dim args, i, here, cmd, shell, quoted

here = Left(WScript.ScriptFullName, _
            InStrRev(WScript.ScriptFullName, "\"))
cmd = """" & here & "run_all_teams_0900.cmd"""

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
' 0 = hidden window. True = wait for it, so the task's Last Run Result is the
' run's own worst-outcome exit code and a real failure still reads as a
' failure rather than as an instant success.
WScript.Quit shell.Run(cmd, 0, True)
