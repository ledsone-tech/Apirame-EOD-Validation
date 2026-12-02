<#
.SYNOPSIS
    Register the Team 18 publish-request worker to start with Windows.

.DESCRIPTION
    One scheduled task, `Team18_Publish_Request_Worker`, triggered AT LOGON
    of the authorised account, running `publish_request_worker.py` in a
    continuous poll.

    INSTALLED DRY RUN BY DEFAULT. Without -Live the action carries no
    --live, so the worker reads the request tab, validates every request
    through the full chain, and records what it WOULD do - submitting
    nothing. That is the right first state: the standing publisher
    authorisation (B-07) is not recorded yet, so a live worker would
    reject every request anyway, and it is better to see that in the
    Detail column than to wonder.

    THE EXISTING JOBS ARE NOT TOUCHED. Four Team 18 tasks already exist:

        Team18_Assignment_QA_0900
        Team18_EOD_Validation_1500
        Team18_Central_Queue_Publisher_1745
        Team18_Central_Queue_Publisher_0830

    This script never reads, edits or unregisters them. It prints them at
    the end so you can see they survived. The worker shares their
    idempotency key (source_ref = TEAM18-QUEUE-<Task ID>), so a task it
    submits is never submitted again by the 17:45 pass, and the 08:30 pass
    still recovers any write-back either of them missed.

    WHY AT LOGON AND NOT AT STARTUP
    The worker needs the user's Google OAuth token at
    ~/.eod_secrets/gsheets_token.json and the user environment variable
    EOD_GSHEETS_CRED_FILE. A SYSTEM-level boot task has neither, and this
    machine refuses S4U, so the two existing checkpoint jobs already use
    Interactive / LeastPrivilege. This matches them.

    -WhatIf prints what it would do and registers nothing.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\install_publish_request_worker.ps1 -WhatIf
    powershell -ExecutionPolicy Bypass -File automation\install_publish_request_worker.ps1
    powershell -ExecutionPolicy Bypass -File automation\install_publish_request_worker.ps1 -Live
    powershell -ExecutionPolicy Bypass -File automation\install_publish_request_worker.ps1 -Remove
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    # Which team's worker. One scheduled task per team, each running the
    # SAME publish_request_worker.py with its own --team: the profile
    # supplies that team's spreadsheet, DSN, overlay, log, heartbeat and
    # source_ref prefix, so the teams cannot read each other's requests.
    # team20 (Renuha) added 2026-12-02, when the account owner authorised
    # that team's publishing and its publish profile was declared. A key
    # absent from this set is refused by name rather than registering a
    # task that would die on `unknown team`.
    [ValidateSet('team18', 'team19', 'team20', 'team22', 'team23', 'dm')]
    [string]$Team = 'team18',
    [switch]$Remove,
    # Pass this ONLY once the standing publisher authorisation is recorded:
    # confirmed_at for staff 136 in ph_holder_staff_map, and approved_by +
    # enabled in ~/.eod_secrets/team18_delivery.json. The worker refuses
    # --live without the latter and will tell you so.
    [switch]$Live,
    # Run the worker with no console window, via
    # publish_request_worker_hidden.vbs. Default OFF so the three workers
    # already running are not disturbed; see the comment at the action.
    [switch]$Hidden,
    [int]$IntervalSeconds = 20
)

$ErrorActionPreference = 'Stop'

$TeamTitle = switch ($Team) {
    'dm'    { 'DM' }
    default { $Team.Substring(0, 1).ToUpper() + $Team.Substring(1) }
}
$TaskName = "${TeamTitle}_Publish_Request_Worker"
$Existing = @(
    'Team18_Assignment_QA_0900',
    'Team18_EOD_Validation_1500',
    'Team18_Central_Queue_Publisher_1745',
    'Team18_Central_Queue_Publisher_0830'
)

$here = $PSScriptRoot
$runner = Join-Path $here 'publish_request_worker.py'
if (-not (Test-Path $runner)) { throw "runner not found: $runner" }

$python = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $python) { throw 'python is not on PATH for this account' }

if ($IntervalSeconds -lt 15) {
    Write-Host "interval raised to the 15s floor (Sheets quota counts requests per minute)"
    $IntervalSeconds = 15
}

if ($Remove) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        if ($PSCmdlet.ShouldProcess($TaskName, 'Unregister')) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Host "removed $TaskName"
        }
    } else {
        Write-Host "$TaskName is not registered"
    }
    Write-Host ''
    Write-Host 'The four existing Team 18 jobs were not touched.'
    return
}

$argLine = "`"$runner`" --team $Team --interval $IntervalSeconds"
if ($Live) {
    $argLine += ' --live'
    Write-Host 'WARNING: -Live was passed. The worker may submit tasks to'
    Write-Host '         PostgreSQL. It still refuses unless approved_by and'
    Write-Host "         enabled are set in ~/.eod_secrets/${Team}_delivery.json,"
    Write-Host '         and it still rejects any request whose publisher is'
    Write-Host '         unapproved (B-07).'
    Write-Host ''
}

# WINDOWLESS (2 Dec 2026): without -Hidden the worker runs behind a visible
# console, and a console process dies with 0xC000013A (STATUS_CONTROL_C_EXIT)
# when that window is closed or the starting session ends. That is exactly
# how the team19 and team20 workers died on 2 Dec: both left their heartbeats
# stuck at `starting`, while team18/22/23 - whose processes were started in
# the logon session and never restarted - stayed `idle` and fresh. The
# keep-alive below then restarted the dead ones every ten minutes, and each
# new instance died the same way.
#
# DEFAULT OFF on purpose. team18, team22 and team23 are running right now
# with the visible-console action; re-registering them to gain a flag they
# do not need would stop three working workers to fix two that are not.
# Pass -Hidden for the team being repaired.
if ($Hidden) {
    $vbs = Join-Path $here 'publish_request_worker_hidden.vbs'
    if (-not (Test-Path $vbs)) {
        throw "-Hidden needs $vbs, which is missing."
    }
    $exe = 'C:\Windows\System32\cscript.exe'
    $argLine = "//nologo `"$vbs`" --team $Team --interval $IntervalSeconds"
    if ($Live) { $argLine += ' --live' }
    Write-Host 'HIDDEN: the worker will run with no console window, so it'
    Write-Host '        cannot be killed by closing one (0xC000013A).'
    Write-Host ''
} else {
    $exe = $python.Source
}

$action = New-ScheduledTaskAction -Execute $exe `
    -Argument $argLine -WorkingDirectory (Split-Path $here -Parent)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# KEEP-ALIVE (2 Dec 2026): the at-logon trigger on its own left the worker
# down from 09:56 to 13:31 on 2 Dec 2026 - nobody was logged on - so request
# 2026-12-02:REQ:TMP-23-0001:1 sat on the Publish Requests tab for 3.5 hours
# and BP-710253 only reached PostgreSQL at 13:31:50. This second trigger
# starts the worker every 10 minutes while the session is up; MultipleInstances
# IgnoreNew makes a start while it is already running a no-op, so nothing is
# submitted twice. It cannot cover a logged-off PC: the principal is
# Interactive by design, and that is unchanged here.
$keepAlive = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10) -RepetitionDuration (New-TimeSpan -Days 3650)
$triggers = @($trigger, $keepAlive)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive -RunLevel Limited
# No ExecutionTimeLimit: this is a long-running poll, not a checkpoint.
# RestartCount covers a transient network drop without a human noticing.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartInterval (New-TimeSpan -Minutes 5) -RestartCount 3

$desc = if ($Live) {
    "Yarl PH $TeamTitle - polls the Publish Requests tab and submits approved tasks. LIVE."
} else {
    "Yarl PH $TeamTitle - polls the Publish Requests tab. DRY RUN: submits nothing."
}

if ($PSCmdlet.ShouldProcess($TaskName, 'Register at logon')) {
    Register-ScheduledTask -TaskName $TaskName -Action $action `
        -Trigger $triggers -Principal $principal -Settings $settings `
        -Description $desc -Force | Out-Null
    Write-Host "registered $TaskName (at logon + every 10 min keep-alive, interval ${IntervalSeconds}s)"
}

Write-Host ''
Write-Host 'READ BACK FROM THE SCHEDULER (this is the evidence, not the file above)'
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $t) {
    Write-Host "  $TaskName : NOT REGISTERED"
} else {
    $i = Get-ScheduledTaskInfo -TaskName $TaskName
    $cmd = ($t.Actions | ForEach-Object { $_.Arguments }) -join ' '
    Write-Host ("  {0,-34} state={1,-8} last={2} result={3}" -f `
        $t.TaskName, $t.State, $i.LastRunTime, $i.LastTaskResult)
    Write-Host ("      args: {0}" -f $cmd)
    if ($cmd -match '--live') {
        Write-Host '      LIVE: this worker may submit tasks.'
    } else {
        Write-Host '      dry run: this worker cannot submit a task.'
    }
}

Write-Host ''
Write-Host 'THE FOUR EXISTING TEAM 18 JOBS, UNTOUCHED'
foreach ($name in $Existing) {
    $e = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $e) { Write-Host "  $name : not registered"; continue }
    $ei = Get-ScheduledTaskInfo -TaskName $name
    Write-Host ("  {0,-36} state={1,-8} next={2}" -f `
        $e.TaskName, $e.State, $ei.NextRunTime)
}

Write-Host ''
Write-Host 'HEALTH CHECKS'
Write-Host "  log        $env:LOCALAPPDATA\${Team}_publish_worker.log"
Write-Host "  heartbeat  $env:USERPROFILE\.eod_secrets\${Team}_publish_worker_heartbeat.json"
Write-Host "  on the tab cell $(& { 'L1' }) of 'Publish Requests' - what the"
Write-Host "             sheet's 'Test API Connection' menu item reads"
Write-Host ''
Write-Host 'A registered trigger is not a running worker. Check the heartbeat.'
Write-Host 'To start it now without logging out:'
Write-Host "  Start-ScheduledTask -TaskName $TaskName"
