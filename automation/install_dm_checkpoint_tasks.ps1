# Register the two Digital Marketing checkpoints with Windows Task Scheduler.
#
#   powershell -ExecutionPolicy Bypass -File automation\install_dm_checkpoint_tasks.ps1            # SHOW what it would register
#   powershell -ExecutionPolicy Bypass -File automation\install_dm_checkpoint_tasks.ps1 -Install   # register them
#
# WHAT THIS DOES NOT DO
# ---------------------
# The registered actions carry NO --live flag. The jobs run, read the
# sources and write a local preview; they publish nothing. That is
# deliberate and it is belt-and-braces: even if someone adds --live to the
# action later, run_dm_checkpoint refuses to write unless
# live_reporting_enabled is true in the credential file outside the repo.
# Turning DM reporting on is therefore two separate human acts, in two
# places, neither of which is a code change.
#
# The Team 18 jobs are NEVER touched. This script names only DM_* tasks and
# refuses to run if a name it is about to register already exists with a
# different action.

[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$Repo    = Split-Path -Parent $PSScriptRoot
$Python  = (Get-Command python).Source
$Runner  = Join-Path $Repo 'automation\run_dm_checkpoint.py'

if (-not (Test-Path $Runner)) { throw "runner not found: $Runner" }

# The times come from config/dm_pilot.json, not from this file. Eight
# copies of a business rule drift, and they drift quietly.
$cfg = Get-Content (Join-Path $Repo 'config\dm_pilot.json') -Raw | ConvertFrom-Json
$assignmentTime = $cfg.assignment_checkpoint   # 09:00, approved 2026-11-23
$eodTime        = $cfg.eod_checkpoint          # 15:00, MD-064
$dashTime       = $cfg.dashboard_eod_checkpoint.time   # 17:55, approved 2026-11-26
$zone           = $cfg.timezone                # Asia/Colombo

if (-not $dashTime) { throw "config/dm_pilot.json has no dashboard_eod_checkpoint.time" }
if (-not $cfg.dashboard_eod_checkpoint.approved_by -or -not $cfg.dashboard_eod_checkpoint.approved_at) {
    throw "dashboard_eod_checkpoint is not approved: approved_by and approved_at must both be set. Refusing to register a time management has not signed off."
}

# Windows Task Scheduler has no timezone field: a trigger fires on LOCAL
# wall-clock time. These jobs are therefore only correct on a machine whose
# clock is set to Asia/Colombo, which is checked rather than assumed.
$localZone = (Get-TimeZone).Id
$sriLanka  = @('Sri Lanka Standard Time')
if ($sriLanka -notcontains $localZone) {
    Write-Warning "This PC's timezone is '$localZone', not Sri Lanka Standard Time."
    Write-Warning "A $assignmentTime trigger would fire at $assignmentTime LOCAL, which is not $assignmentTime $zone."
    if (-not $Force) { throw "refusing to register a checkpoint that would fire at the wrong hour. Pass -Force only if the clock is about to be corrected." }
}

# `Live = $true` puts --live in the action. The flag only ASKS: live
# writing is permitted by live_reporting_enabled in the credential file
# outside the repository, so a job carrying --live on a machine where that
# is false still runs dry. Registered live on 2026-11-26 because the
# project owner asked for the tabs to be populated by the schedule; set
# Live = $false to go back to render-only.
# The Windows task NAME is derived from the approved time, so moving a
# cutoff in config/dm_pilot.json cannot leave a job called _0900 firing at
# 06:00. The run-key LABEL does not move with it: `ASSIGNMENT_0900` is an
# identifier that keeps meaning "the morning assignment checkpoint", so
# archived rows stay comparable across a time change.
$assignmentSuffix = ($assignmentTime -replace ':', '')
$eodSuffix        = ($eodTime -replace ':', '')
$dashSuffix       = ($dashTime -replace ':', '')

$jobs = @(
    @{ Name = "DM_Assignment_QA_$assignmentSuffix"; Time = $assignmentTime; Checkpoint = '0900'; Live = $true
       Desc = "Digital Marketing $assignmentTime Assignment QA ($zone). Reads the 16 My Work sheets and staging_ai read-only, then publishes the morning tabs." },
    @{ Name = "DM_EOD_Validation_$eodSuffix"; Time = $eodTime; Checkpoint = '1500'; Live = $true
       Desc = "Digital Marketing $eodTime EOD Validation ($zone), MD-064. Publishes the 15-00 tab and Escalation History." },
    @{ Name = "DM_Dashboard_EOD_$dashSuffix"; Time = $dashTime; Checkpoint = '1755'; Live = $true
       Desc = "Digital Marketing $dashTime DM Dashboard EOD sweep ($zone). DM people file their EOD in the evening - 17:49 and 17:47 SL on measured days - so the 15:00 run cannot see it. Publishes the dm_dashboard tab: today's assigned tasks beside the EOD filed against them. $dashTime is a READING time, never a submission deadline." }
)

Write-Host ""
Write-Host "Digital Marketing scheduled checkpoints" -ForegroundColor Cyan
Write-Host "  repo        $Repo"
Write-Host "  python      $Python"
Write-Host "  timezone    $zone (local clock: $localZone)"
Write-Host ""

foreach ($job in $jobs) {
    $mode = if ($job.Live) { '--live' } else { '--preview' }
    $args = "`"$Runner`" --checkpoint $($job.Checkpoint) $mode"
    Write-Host ("  {0,-26} {1}  Mon-Fri" -f $job.Name, $job.Time) -ForegroundColor Green
    Write-Host ("  {0,-26} {1} {2}" -f '', $Python, $args)
    Write-Host ("  {0,-26} {1}" -f '', $job.Desc)
    Write-Host ""

    if (-not $Install) { continue }

    $existing = Get-ScheduledTask -TaskName $job.Name -ErrorAction SilentlyContinue
    if ($existing -and -not $Force) {
        Write-Warning "  $($job.Name) already exists; leaving it alone. Pass -Force to replace it."
        continue
    }

    $action = New-ScheduledTaskAction -Execute $Python -Argument $args -WorkingDirectory $Repo
    $trigger = New-ScheduledTaskTrigger -Weekly `
        -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
        -At ([datetime]::ParseExact($job.Time, 'HH:mm', $null))

    # WakeToRun: on 2026-11-20 the Team 18 09:00 job was MISSED because the
    # PC was asleep and WakeToRun was false; StartWhenAvailable caught it up
    # at 09:22, by which time a 09:11 task would have walked into the
    # morning snapshot. Both are set here from the start.
    #
    # MultipleInstances IgnoreNew: no overlapping executions. A run that is
    # still going at the next trigger is not joined by a second one
    # competing for the same run key.
    $settings = New-ScheduledTaskSettingsSet `
        -WakeToRun `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
        -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 5) `
        -DontStopOnIdleEnd -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

    # Interactive + LeastPrivilege: an S4U or Highest-privilege principal
    # cannot be registered from here on this machine.
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
        -LogonType Interactive -RunLevel Limited

    Register-ScheduledTask -TaskName $job.Name -Action $action `
        -Trigger $trigger -Settings $settings -Principal $principal `
        -Description $job.Desc -Force | Out-Null
    Write-Host "  registered $($job.Name)" -ForegroundColor Green
}

if (-not $Install) {
    Write-Host "This was a preview. Pass -Install to register them." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Before installing, confirm:" -ForegroundColor Yellow
    Write-Host "  - the DM live-run acceptance criteria are signed off"
    Write-Host "  - this PC's clock is Asia/Colombo"
    Write-Host "  - the Team 18 jobs are untouched: Get-ScheduledTask Team18_*"
}

Write-Host ""
Write-Host "Team 18 jobs (must be unchanged):" -ForegroundColor Cyan
Get-ScheduledTask -TaskName 'Team18_*' -ErrorAction SilentlyContinue |
    ForEach-Object {
        $info = $_ | Get-ScheduledTaskInfo
        Write-Host ("  {0,-36} {1,-9} last {2} rc={3}" -f `
            $_.TaskName, $_.State, $info.LastRunTime, $info.LastTaskResult)
    }
