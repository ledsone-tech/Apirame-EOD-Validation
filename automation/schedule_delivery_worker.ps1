<#
.SYNOPSIS
    PRINTS the commands that would register the Team 18 delivery worker.
    It registers nothing.

.DESCRIPTION
    The worker polls the Central Task Queue, submits approved tasks through
    staging_ai.fn_task_submit, and verifies each one reached the intended
    employee's own My Work sheet.

    This script only prints. Read what it prints, decide, and run it
    yourself. Nothing is registered, enabled or started here, because a
    scheduled job that writes to production and posts tasks to real people
    is not something a script should switch on by itself.

    THE WORKER WILL NOT WRITE until all three of these agree:
      1. ~/.eod_secrets/team18_delivery.json has "enabled": true
      2. that file names someone in "approved_by"
      3. the job's command line carries --live

    The printed command deliberately omits --live. Register it as a dry run
    first, watch a few passes in the audit log, and only then add the flag.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\schedule_delivery_worker.ps1
#>

$ErrorActionPreference = 'Stop'

$repo   = Split-Path -Parent $PSScriptRoot
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = 'python' }

$taskName = 'Team18_Delivery_Worker'
$script   = Join-Path $repo 'automation\delivery_worker.py'
$secrets  = Join-Path $env:USERPROFILE '.eod_secrets'

Write-Host ''
Write-Host '=============================================================='
Write-Host ' Team 18 delivery worker - COMMANDS ONLY, NOTHING REGISTERED'
Write-Host '=============================================================='
Write-Host ''
Write-Host "Repository : $repo"
Write-Host "Python     : $python"
Write-Host "Config     : $secrets\team18_delivery.json"
Write-Host "Audit log  : $secrets\team18_delivery_audit.jsonl"
Write-Host "Lock file  : $secrets\team18_delivery.lock"
Write-Host ''

Write-Host '--------------------------------------------------------------'
Write-Host ' 1. Check the position first (writes nothing)'
Write-Host '--------------------------------------------------------------'
Write-Host ''
Write-Host "  `"$python`" `"$script`" --status"
Write-Host ''
Write-Host '  Fix every blocker it lists before going further.'
Write-Host ''

Write-Host '--------------------------------------------------------------'
Write-Host ' 2. Register the job as a DRY RUN, every 15 minutes'
Write-Host '--------------------------------------------------------------'
Write-Host ''
$action = "`"$python`" `"$script`" --once"
Write-Host "schtasks /Create /TN `"$taskName`" ``"
Write-Host "  /TR `"$action`" ``"
Write-Host "  /SC MINUTE /MO 15 ``"
Write-Host "  /RL LIMITED /F"
Write-Host ''
Write-Host '  A dry pass reads the queue, pre-flights every pending task'
Write-Host '  against the Prime gate, and writes an audit line per task.'
Write-Host '  It submits nothing and touches no sheet.'
Write-Host ''

Write-Host '--------------------------------------------------------------'
Write-Host ' 3. Watch it for a day'
Write-Host '--------------------------------------------------------------'
Write-Host ''
Write-Host "  Get-Content `"$secrets\team18_delivery_audit.jsonl`" -Tail 20"
Write-Host "  schtasks /Query /TN `"$taskName`" /V /FO LIST"
Write-Host ''

Write-Host '--------------------------------------------------------------'
Write-Host ' 4. ONLY after Suman approves: switch writes on'
Write-Host '--------------------------------------------------------------'
Write-Host ''
Write-Host '  a. Edit the config and set:'
Write-Host '       "enabled": true'
Write-Host '       "approved_by": "<who approved it>"'
Write-Host '       "approved_at": "<when>"'
Write-Host '  b. Confirm a publisher is approved in'
Write-Host '       config\team18_pilot.json'
Write-Host '  c. Re-register the job with --live added:'
Write-Host ''
$live = "`"$python`" `"$script`" --once --live"
Write-Host "     schtasks /Create /TN `"$taskName`" ``"
Write-Host "       /TR `"$live`" ``"
Write-Host "       /SC MINUTE /MO 15 ``"
Write-Host "       /RL LIMITED /F"
Write-Host ''

Write-Host '--------------------------------------------------------------'
Write-Host ' To stop or remove it'
Write-Host '--------------------------------------------------------------'
Write-Host ''
Write-Host "  schtasks /Change /TN `"$taskName`" /DISABLE"
Write-Host "  schtasks /Delete /TN `"$taskName`" /F"
Write-Host ''
Write-Host '  Or leave the job registered and set "enabled": false in the'
Write-Host '  config: the next pass then reads the queue and submits'
Write-Host '  nothing. That is the fastest way to stop deliveries without'
Write-Host '  losing the schedule.'
Write-Host ''

Write-Host 'Before registering anything, know these:'
Write-Host '  - The PC must be on and this user logged in, and on the VPN'
Write-Host '    if the task database needs it.'
Write-Host '  - Two passes cannot overlap: the worker takes a lock file and'
Write-Host '    a second pass exits quietly.'
Write-Host '  - A crash between submitting and writing the BP reference back'
Write-Host '    leaves the queue row PENDING_SYNC, so it is retried. That is'
Write-Host '    the safe direction but it can create a second task; every'
Write-Host '    submission carries source_ref TEAM18-QUEUE-<TMP id> so a'
Write-Host '    duplicate can be found with one query.'
Write-Host '  - Rows left at SYNC_FAILED need a human. --status counts them.'
Write-Host ''
Write-Host 'Nothing has been registered, changed or deleted by this script.'
Write-Host ''
