' Launch a publish-request worker with no console window.
'
' WHY THIS EXISTS
' ---------------
' The worker is registered under InteractiveToken, so without this it runs
' behind a visible console window. A console process receives a control
' event when that window is closed - or when the session that started it
' ends - and dies with 0xC000013A, STATUS_CONTROL_C_EXIT.
'
' On 2026-12-02 that is exactly what the Team 19 and Team 20 workers did:
' both exited 0xC000013A and left their heartbeats stuck at `starting`,
' while Team 18, 22 and 23 - whose processes were started in the logon
' session and never restarted - were `idle` and fresh. The 10-minute
' keep-alive trigger faithfully restarted the dead ones every ten minutes,
' and each new instance died the same way.
'
' This is the same failure, and the same remedy, as
' `run_live_checkpoint_hidden.vbs` in this folder, whose own comment names
' 0xC000013A. The pattern was already here; the worker installer simply
' never used it.
'
'   cscript //nologo publish_request_worker_hidden.vbs --team team20 --interval 20 --live
'
' Every argument is passed through to publish_request_worker.py untouched.
' This adds no flag of its own and grants nothing: --live still has to be
' passed by the caller, and the worker still refuses it unless approved_by
' and enabled are set in that team's delivery file.

Option Explicit

Dim args, i, here, pyExe, runner, cmd, shell, quoted

here = Left(WScript.ScriptFullName, _
            InStrRev(WScript.ScriptFullName, "\"))
runner = here & "publish_request_worker.py"

' The interpreter the scheduled task would have used. Resolved the same
' way for every team so one worker cannot run on a different Python.
pyExe = "C:\Program Files\Python313\python.exe"

cmd = """" & pyExe & """ """ & runner & """"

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
' 0 = hidden window. True = wait for it, so the task's exit code is the
' worker's own and a real failure still reads as a failure rather than as
' an instant success.
WScript.Quit shell.Run(cmd, 0, True)
