<#
.SYNOPSIS
    PRINTS the commands that would register the two Team 18 checkpoint jobs.
    It registers nothing.

.DESCRIPTION
    The development brief of 2026-11-16 says: "Do not silently register or
    reactivate production jobs." So this script only prints. Read what it
    prints, decide, and run it yourself if you want the tasks to exist.

    Two jobs, Monday to Friday, Asia/Colombo (the machine's local time):

        Team18_Assignment_QA_0900   09:00
        Team18_EOD_Validation_1500  15:00

    Both call automation/run_checkpoint.py, which is dry-run only: it
    writes an HTML preview under 03_Data and refuses --live. Registering
    them therefore cannot publish anything, but it still puts a recurring
    job on this machine, which is your decision and not the script's.

    Note on the earlier task: Yarl_PH_EOD_Sheets, recorded in
    memory/sessions/2026-11-12.md as registered and verified, is NOT
    present on this machine as of 2026-11-16 and neither is its log at
    %LOCALAPPDATA%\yarl_eod_publish.log. This script does not re-create it.
    That is a separate decision - see 09_Documentation/TEAM18_HANDOVER.md.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\schedule_team18.ps1
#>

$ErrorActionPreference = 'Stop'

$repo   = Split-Path -Parent $PSScriptRoot
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = 'python' }

$jobs = @(
    @{ Name = 'Team18_Assignment_QA_0900';  Time = '09:00'; Arg = '0900' },
    @{ Name = 'Team18_EOD_Validation_1500'; Time = '15:00'; Arg = '1500' }
)

Write-Host ''
Write-Host '=============================================================='
Write-Host ' Team 18 checkpoint jobs - COMMANDS ONLY, NOTHING REGISTERED'
Write-Host '=============================================================='
Write-Host ''
Write-Host "Repository : $repo"
Write-Host "Python     : $python"
Write-Host ''
Write-Host 'Both jobs run run_checkpoint.py, which is dry-run only and'
Write-Host 'refuses --live. They need the PC on and this user logged in.'
Write-Host ''

foreach ($job in $jobs) {
    $action = "`"$python`" `"$repo\automation\run_checkpoint.py`" --checkpoint $($job.Arg) --fixture"
    Write-Host '--------------------------------------------------------------'
    Write-Host " $($job.Name)  at $($job.Time), Monday to Friday"
    Write-Host '--------------------------------------------------------------'
    Write-Host ''
    Write-Host "schtasks /Create /TN `"$($job.Name)`" ``"
    Write-Host "  /TR `"$action`" ``"
    Write-Host "  /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST $($job.Time) ``"
    Write-Host "  /RL LIMITED /F"
    Write-Host ''
}

Write-Host '--------------------------------------------------------------'
Write-Host ' To check them afterwards'
Write-Host '--------------------------------------------------------------'
Write-Host ''
foreach ($job in $jobs) {
    Write-Host "schtasks /Query /TN `"$($job.Name)`" /V /FO LIST"
}
Write-Host ''
Write-Host '--------------------------------------------------------------'
Write-Host ' To remove them again'
Write-Host '--------------------------------------------------------------'
Write-Host ''
foreach ($job in $jobs) {
    Write-Host "schtasks /Delete /TN `"$($job.Name)`" /F"
}
Write-Host ''
Write-Host 'Before registering anything, decide:'
Write-Host '  1. --fixture uses synthetic data. For real data the runner'
Write-Host '     needs the read-only database connection wired in first.'
Write-Host '  2. A scheduled job on a desktop PC only runs when that PC is'
Write-Host '     on, logged in and on the VPN.'
Write-Host '  3. The earlier Yarl_PH_EOD_Sheets task has disappeared from'
Write-Host '     this machine. Find out why before adding more jobs to it.'
Write-Host ''
Write-Host 'Nothing has been registered, changed or deleted by this script.'
Write-Host ''
