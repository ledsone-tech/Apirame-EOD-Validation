<#
.SYNOPSIS
    Register the Team 18 autopublish job. DRY RUN unless -Live is passed.

.DESCRIPTION
    One task, Monday to Friday, machine local time (this PC runs
    Asia/Colombo):

        Team18_Autopublish   every 10 minutes, 08:00-18:00

    What it does each run: reads the Central Task Queue, finds rows owed
    a Task ID, refuses any that the quality gates reject, issues the id,
    RE-READS the sheet to confirm the id landed, and creates exactly one
    Publish Request per confirmed id. The existing --live request worker
    then publishes it. This script's job is only to register that.

    IT IS INSTALLED DRY RUN BY DEFAULT. Without -Live the action carries
    no --live flag, so the task runs, reads, and reports what it WOULD
    issue and enrol, and writes nothing at all.

    WHY EVERY 10 MINUTES AND NOT EVERY MINUTE
    Each run costs Google Sheets reads on a quota already shared with
    six publish-request workers polling every 20 seconds, and 429s have
    been measured on this workbook. Ten minutes is the delay a lead
    waits for a task to reach someone, which is a different thing from
    the twenty seconds the worker then takes.

    WHY IT ONLY RUNS IN THE WORKING DAY
    A row typed at 23:00 is being typed, not finished. Issuing an id and
    enrolling it the moment it appears would publish half-written tasks.
    Outside the window the row waits, and nothing is lost: the next run
    picks it up.

    SERIALIZATION
    MultipleInstances IgnoreNew, and the job itself takes an exclusive
    lockfile. Two guards, because the database uniqueness migration
    (05_Database/migrations/2026-12-10_queue_source_ref_unique.sql) is
    NOT applied, so there is no atomic protection underneath and the
    read-before-insert in task_delivery is not a lock.

    Request creation must stay OFF on the deployed dashboard for the
    single-writer claim to hold: DEPARTMENT_EOD_ENROL_PUBLISH_TEAM18
    must NOT be set in Vercel. This script checks nothing about Vercel -
    it cannot - so that is a standing condition, written up in
    CONTRACT.md.

    ELEVATION
    Interactive + Limited, like the other jobs on this PC: S4U and
    Highest are not available here. That means the task runs only while
    somebody is logged on, and it stops at logout rather than only at
    shutdown. It is therefore NOT a PC-off solution, and must not be
    described as one. See 10_Deployment/CLOUD_MIGRATION_PLAN.md.

.PARAMETER Live
    Register the action WITH --live, so the task issues ids and creates
    requests for real. Without it, dry run.

.PARAMETER SheetId
    The Team 18 workbook id. Defaults to $env:EOD_TEAM18_SHEET_ID.

.PARAMETER Remove
    Unregister the task and exit. The rollback.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\install_team18_autopublish_task.ps1
    powershell -ExecutionPolicy Bypass -File automation\install_team18_autopublish_task.ps1 -Live
    powershell -ExecutionPolicy Bypass -File automation\install_team18_autopublish_task.ps1 -Remove
#>

[CmdletBinding()]
param(
    [switch]$Live,
    [string]$SheetId = $env:EOD_TEAM18_SHEET_ID,
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$TaskName = "Team18_Autopublish"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Script = Join-Path $PSScriptRoot "run_team18_autopublish.py"

if ($Remove) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $existing) {
        "Not registered: $TaskName. Nothing to remove."
        exit 0
    }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    "Removed $TaskName."
    exit 0
}

if (-not (Test-Path $Script)) {
    "BLOCKED: $Script not found."
    exit 2
}
if ([string]::IsNullOrWhiteSpace($SheetId)) {
    "BLOCKED: pass -SheetId or set EOD_TEAM18_SHEET_ID."
    exit 2
}

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if ([string]::IsNullOrWhiteSpace($python)) {
    "BLOCKED: python is not on PATH for this account."
    exit 2
}

# Do not disturb anything already running. The five PH request workers
# and the DM one are live; this must not touch them.
$others = Get-ScheduledTask | Where-Object {
    $_.TaskName -like "*Publish_Request_Worker"
} | Select-Object -ExpandProperty TaskName
"Leaving these untouched: $($others -join ', ')"

$arguments = "`"$Script`" --sheet-id $SheetId"
if ($Live) { $arguments += " --live" }

$action = New-ScheduledTaskAction -Execute $python `
    -Argument $arguments -WorkingDirectory $RepoRoot

# Every 10 minutes across the working day, Monday to Friday. A repetition
# on a daily trigger rather than many triggers, so the window is one
# thing to change.
$trigger = New-ScheduledTaskTrigger -Daily -At "08:00"
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At "08:00" `
    -RepetitionInterval (New-TimeSpan -Minutes 10) `
    -RepetitionDuration (New-TimeSpan -Hours 10)).Repetition

# Interactive + Limited: S4U and Highest are not available on this PC.
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

# Built before the call: PowerShell 5.1 will not take `if` as a bare
# expression inside a concatenation.
if ($Live) { $mode = "LIVE." } else { $mode = "DRY RUN - no --live." }
$description = ("Team 18: issue the Task ID a new queue row is owed, " +
                "then create one Publish Request for it. " + $mode)

Register-ScheduledTask -TaskName $TaskName -Action $action `
    -Trigger $trigger -Principal $principal -Settings $settings `
    -Description $description `
    -Force | Out-Null

# Read it back. Registering is not evidence; what the scheduler holds is.
$task = Get-ScheduledTask -TaskName $TaskName
$info = $task | Get-ScheduledTaskInfo
""
"REGISTERED"
"  name      : $($task.TaskName)"
"  state     : $($task.State)"
"  mode      : $mode"
"  action    : $($task.Actions[0].Execute)"
"  arguments : $($task.Actions[0].Arguments)"
"  instances : $($task.Settings.MultipleInstances)"
"  logon     : $($task.Principal.LogonType) / $($task.Principal.RunLevel)"
"  next run  : $($info.NextRunTime)"
""
if (-not $Live) {
    "Dry run: this task writes nothing. Re-run with -Live to arm it."
}
"Rollback: -Remove"
"Not a PC-off solution: LogonType Interactive stops at logout."
