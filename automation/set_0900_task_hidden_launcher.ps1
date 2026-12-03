<#
    Point the EXISTING 09:00 PH morning task at the hidden launcher.

    Approved by the account owner on 2026-12-03, after the 09:00 run was
    killed at 09:04:36 with 0xC000013A (STATUS_CONTROL_C_EXIT) in the middle
    of team23/B, so phases A and A2 never ran and five teams' `EOD Summary`
    kept the previous block. See `run_all_teams_0900_hidden.vbs` for the
    evidence and the mechanism.

    WHAT THIS CHANGES, AND NOTHING ELSE
    -----------------------------------
    One field: the task's Action. Before, it executed
    `run_all_teams_0900.cmd` directly, which under InteractiveToken means a
    visible console window whose closure kills the run. After, it executes
    that same .cmd through `cscript //nologo run_all_teams_0900_hidden.vbs`,
    which runs it with window style 0 and WAITS, so the task's Last Run
    Result is still the run's own worst-outcome exit code.

    It does NOT register a new task, change the task name, touch the 09:00
    Mon-Fri trigger, alter the principal or settings, pass any new argument,
    or change what the run does. Hiding a window is not a business change.

    GATES
    -----
      1. The task must already exist. This script never creates one - that
         is `install_daily_0900_validation_task.ps1`'s job, and a second
         scheduler for the same workbook is the 2026-11-19 quota failure.
      2. The current action must be the all-teams .cmd or the hidden .vbs
         already. If it is anything else, somebody changed the action since
         this was written and REFUSING is correct - overwriting an action
         nobody has read is how the single-team path gets restored silently.
      3. The hidden launcher and the .cmd it starts must both exist on disk.
      4. The trigger is read before and after and compared. Any difference
         is reported as a FAILURE even though -Live already ran, because
         the owner's instruction was explicitly not to move 09:00.

    The pre-change definition is exported to ~/.eod_secrets first, which is
    the rollback: `Register-ScheduledTask -Xml (Get-Content <file> -Raw)`.

    Dry run by default.

        powershell -ExecutionPolicy Bypass -File automation\set_0900_task_hidden_launcher.ps1
        ... -Live        # apply
        ... -Revert      # put the direct .cmd action back (also needs -Live)
#>
param(
    [switch]$Live,
    [switch]$Revert
)

$ErrorActionPreference = 'Stop'

$TaskName = 'Team18_Daily_0900_Validation'
$Repo     = Split-Path -Parent $PSScriptRoot
$Cmd      = Join-Path $PSScriptRoot 'run_all_teams_0900.cmd'
$Vbs      = Join-Path $PSScriptRoot 'run_all_teams_0900_hidden.vbs'
$CScript  = Join-Path $env:SystemRoot 'System32\cscript.exe'

function Write-Head($text) { ''; "=== $text ===" }
function Trigger-Lines($task) {
    @($task.Triggers | ForEach-Object {
        $days = ''
        if ($_.DaysOfWeek) { $days = " days=$($_.DaysOfWeek)" }
        "$($_.CimClass.CimClassName) start=$($_.StartBoundary)$days enabled=$($_.Enabled)"
    })
}

Write-Head 'target'
"  task : $TaskName"
"  cmd  : $Cmd"
"  vbs  : $Vbs"

# ---- gate 1: the task must already exist --------------------------------
Write-Head 'gate 1: the task already exists'
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    "  REFUSED: $TaskName is not registered."
    "  This script only re-points an existing action. Registering the 09:00"
    "  job is install_daily_0900_validation_task.ps1, which carries the"
    "  approval, credential and no-duplicate-writer gates."
    exit 2
}
"  state : $($task.State)"
"  PASS"

# ---- gate 3 (checked early): the files exist ----------------------------
Write-Head 'gate 3: launcher files on disk'
if (-not (Test-Path $Cmd)) { "  REFUSED: not found: $Cmd"; exit 2 }
"  $(Split-Path -Leaf $Cmd) found"
if (-not $Revert) {
    if (-not (Test-Path $Vbs)) { "  REFUSED: not found: $Vbs"; exit 2 }
    "  $(Split-Path -Leaf $Vbs) found"
    if (-not (Test-Path $CScript)) { "  REFUSED: not found: $CScript"; exit 2 }
    "  cscript.exe found"
}
"  PASS"

# ---- gate 2: the current action is one we recognise ---------------------
Write-Head 'gate 2: the current action is known'
$current = @($task.Actions | ForEach-Object {
    "$($_.Execute) $($_.Arguments)".Trim()
})
foreach ($a in $current) { "  now : $a" }
if ($current.Count -ne 1) {
    "  REFUSED: expected exactly one action, found $($current.Count)."
    exit 2
}
$isDirectCmd = $current[0] -like "*run_all_teams_0900.cmd*" -and
               $current[0] -notlike "*run_all_teams_0900_hidden.vbs*"
$isHidden    = $current[0] -like "*run_all_teams_0900_hidden.vbs*"
if (-not ($isDirectCmd -or $isHidden)) {
    "  REFUSED: this is neither the all-teams .cmd nor the hidden .vbs."
    "  Somebody changed the action since this script was written. Read it,"
    "  decide deliberately, and do not let this script overwrite it."
    exit 2
}
if ($isHidden -and -not $Revert) {
    "  already the hidden launcher - nothing to change."
    exit 0
}
if ($isDirectCmd -and $Revert) {
    "  already the direct .cmd - nothing to revert."
    exit 0
}
"  PASS"

# ---- the new action ------------------------------------------------------
Write-Head 'the change'
$triggersBefore = Trigger-Lines $task
foreach ($t in $triggersBefore) { "  trigger before : $t" }

if ($Revert) {
    $newAction = New-ScheduledTaskAction -Execute $Cmd -WorkingDirectory $Repo
    "  action after   : $Cmd"
    "  (this restores the visible console, and with it the 0xC000013A risk)"
} else {
    $newAction = New-ScheduledTaskAction -Execute $CScript `
        -Argument ("//nologo `"$Vbs`"") -WorkingDirectory $Repo
    "  action after   : $CScript //nologo `"$Vbs`""
}
"  trigger, principal and settings: UNCHANGED (not passed to Set-ScheduledTask)"

if (-not $Live) {
    ''
    "DRY RUN: nothing was changed. Re-run with -Live to apply."
    exit 0
}

# ---- back up, then apply -------------------------------------------------
Write-Head 'backup'
$backupDir = Join-Path $env:USERPROFILE '.eod_secrets'
if (-not (Test-Path $backupDir)) { New-Item -ItemType Directory $backupDir | Out-Null }
$stamp = Get-Date -Format 'yyyy-MM-dd_HHmmss'
$backup = Join-Path $backupDir "$TaskName.backup_${stamp}_prehidden.xml"
Export-ScheduledTask -TaskName $TaskName | Out-File -FilePath $backup -Encoding utf8
"  exported to $backup"
"  rollback: Register-ScheduledTask -TaskName $TaskName -Xml (Get-Content '$backup' -Raw) -Force"

Write-Head 'apply'
Set-ScheduledTask -TaskName $TaskName -Action $newAction | Out-Null
"  Set-ScheduledTask returned"

# ---- read back -----------------------------------------------------------
Write-Head 'read back from the scheduler'
$after = Get-ScheduledTask -TaskName $TaskName
$info  = Get-ScheduledTaskInfo -TaskName $TaskName
$actionAfter = @($after.Actions | ForEach-Object {
    "$($_.Execute) $($_.Arguments)".Trim()
})
foreach ($a in $actionAfter) { "  action   : $a" }
"  state    : $($after.State)"
"  next run : $($info.NextRunTime)"
"  principal: $($after.Principal.LogonType) / $($after.Principal.RunLevel) / $($after.Principal.UserId)"

$triggersAfter = Trigger-Lines $after
foreach ($t in $triggersAfter) { "  trigger after  : $t" }

$drift = Compare-Object $triggersBefore $triggersAfter
if ($drift) {
    ''
    "  *** FAILURE: THE TRIGGER CHANGED. The owner's instruction was not to"
    "  move 09:00. Roll back now with the exported XML above."
    $drift | Format-Table -AutoSize | Out-String | Write-Output
    exit 1
}
"  trigger unchanged - verified by comparison, not by assumption"

$expected = if ($Revert) { 'run_all_teams_0900.cmd' } else { 'run_all_teams_0900_hidden.vbs' }
if ($actionAfter[0] -notlike "*$expected*") {
    ''
    "  *** FAILURE: the action does not name $expected."
    exit 1
}
''
"DONE. The 09:00 action now runs through $expected."
"Registration is not execution. The next scheduled run is $($info.NextRunTime);"
"the evidence to read afterwards is %LOCALAPPDATA%\ph_all_teams_0900.log and"
"the teams' own EOD Summary tabs - not this task's state."
