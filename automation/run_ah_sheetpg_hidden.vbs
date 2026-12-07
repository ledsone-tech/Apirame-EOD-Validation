' ===================================================================
'  Hidden launcher for the Amazon AH 09:00 phase.
'
'  Why this exists at all: a Task Scheduler action that runs a console
'  program directly under this principal dies with 0xC000013A
'  (CTRL+C / console shutdown) when the session is not interactive. The
'  existing PH action uses exactly this cscript pattern for the same
'  reason, so the AH phase follows it rather than inventing a second way.
'
'  WshShell.Run with window style 0 and bWaitOnReturn True: no window
'  appears, and the scheduler waits for the phase to finish before the
'  task is reported complete.
'
'  The .cmd it calls always exits 0 on purpose - see the comment there.
' ===================================================================

Option Explicit

Dim shell, fso, project, cmd, rc

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

project = "C:\Users\LED 222\Amazon_Team_EOD_Validation"
cmd = project & "\automation\run_ah_sheetpg_0900.cmd"

If Not fso.FileExists(cmd) Then
    ' Nothing to run. Exit 0 so a missing AH phase cannot make the shared
    ' task - and the five PH teams that ran before it - look failed.
    WScript.Quit 0
End If

rc = shell.Run("""" & cmd & """", 0, True)

WScript.Quit 0
