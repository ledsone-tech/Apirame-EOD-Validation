' ===================================================================
'  Hidden launcher for the Amazon AH 17:50 collection.
'
'  Same cscript pattern as the 09:00 phase: a Task Scheduler action that
'  runs a console program directly under this principal dies with
'  0xC000013A when the session is not interactive.
' ===================================================================

Option Explicit

Dim shell, fso, cmd

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

cmd = "C:\Users\LED 222\Amazon_Team_EOD_Validation\automation\run_ah_1750.cmd"

If Not fso.FileExists(cmd) Then
    WScript.Quit 0
End If

shell.Run """" & cmd & """", 0, True

WScript.Quit 0
