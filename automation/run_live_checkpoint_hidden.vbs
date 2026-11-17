' Launch the Team 18 checkpoint with no console window.
'
' A scheduled task that opens a console window can be closed by whoever is
' at the machine, which kills the run and reports 0xC000013A as if the job
' had failed. Starting it hidden removes that failure mode.
'
'   cscript //nologo run_live_checkpoint_hidden.vbs 0900
'
' Everything else - the log, the environment, the read-only guarantees -
' belongs to run_live_checkpoint.cmd, which this only starts.

Option Explicit

Dim args, checkpoint, here, cmd, shell
Set args = WScript.Arguments
If args.Count > 0 Then
    checkpoint = args(0)
Else
    checkpoint = "0900"
End If

here = Left(WScript.ScriptFullName, _
            InStrRev(WScript.ScriptFullName, "\"))
cmd = """" & here & "run_live_checkpoint.cmd"" " & checkpoint

Set shell = CreateObject("WScript.Shell")
' 0 = hidden window, True = wait, so the task's exit code is the run's.
WScript.Quit shell.Run(cmd, 0, True)
