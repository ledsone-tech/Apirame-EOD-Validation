# Register the Digital Marketing live-tab refresh.
#
#   powershell -ExecutionPolicy Bypass -File automation\install_dm_refresh_task.ps1
#   powershell -ExecutionPolicy Bypass -File automation\install_dm_refresh_task.ps1 -Install
#
# What it registers
# -----------------
# ONE job, every 30 minutes through the working day, that refreshes only the
# three tabs that are a picture of NOW:
#
#     Today's Assignments      Employee Task Updates      Source Health
#
# It uses the runner's existing --only mechanism, which the runner itself
# refuses to point at a pinned tab. So `09-00 Assignment QA`,
# `15-00 EOD Validation`, `dm_dashboard` and the task-wise report cannot be
# touched by this job even if someone edits the argument list here: the
# refusal is in `REFRESHABLE`, not in this file.
#
# Why :10 and :40, and not :00 and :30
# ------------------------------------
# Every other job on this machine fires on the hour, the half hour or at
# :45, and the Google Sheets READ quota is counted per minute per user
# (~60). Two passes reading the sixteen My Work sheets in the same minute is
# roughly that whole budget, and that contention is what broke a 09:00
# checkpoint on 2026-11-19. The occupied minutes on this machine are:
#
#     08:30  Team18_Central_Queue_Publisher_0830
#     09:00  Team18_Assignment_QA_0900   +  DM_Assignment_QA_0900
#     15:00  Team18_EOD_Validation_1500  +  DM_EOD_Validation_1500
#     17:45  Team18_Central_Queue_Publisher_1745
#     17:55  Team18_EOD_Reconciliation   +  DM_Dashboard_EOD_1755
#
# :10 and :40 collide with none of them. The lock is still the real
# guarantee - this only keeps the common case out of contention.
#
# The window ends at 17:40, before the 17:45 publisher and the 17:55 sweep.
#
# Team 18 is not touched. This script registers exactly one task whose name
# begins DM_ and reports the Team 18 jobs unchanged so the operator can see
# it for themselves.

param(
    [switch]$Install,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$Repo    = Split-Path -Parent $PSScriptRoot
$Python  = (Get-Command python).Source
$Runner  = Join-Path $Repo 'automation\run_dm_checkpoint.py'
$TaskName = 'DM_Live_Tabs_Refresh'

if (-not (Test-Path $Runner)) { throw "runner not found: $Runner" }

$cfg  = Get-Content (Join-Path $Repo 'config\dm_pilot.json') -Raw | ConvertFrom-Json
$zone = $cfg.timezone

# Windows triggers fire on LOCAL wall-clock time; there is no timezone
# field. Checked rather than assumed.
$localZone = (Get-TimeZone).Id
if ($localZone -ne 'Sri Lanka Standard Time') {
    Write-Warning "This PC's timezone is '$localZone', not Sri Lanka Standard Time."
    Write-Warning "The refresh window would run at the wrong hours for $zone."
    if (-not $Force) { throw "refusing to register a refresh that would run at the wrong hours. Pass -Force only if the clock is about to be corrected." }
}

# 09:10, then every 30 minutes, for 8h30m - so the last pass is 17:40.
$startTime = '09:10'
$interval  = (New-TimeSpan -Minutes 30)
$duration  = (New-TimeSpan -Hours 8 -Minutes 30)
$tabs      = @("Today's Assignments", 'Employee Task Updates', 'Source Health')
$quoted    = ($tabs | ForEach-Object { '"' + $_ + '"' }) -join ' '
$arguments = "`"$Runner`" --checkpoint 0900 --live --only $quoted"

Write-Host ""
Write-Host "Digital Marketing live-tab refresh" -ForegroundColor Cyan
Write-Host "  repo        $Repo"
Write-Host "  timezone    $zone (local clock: $localZone)"
Write-Host ""
Write-Host ("  {0,-24} {1} then every 30 min for {2}, Mon-Fri" -f $TaskName, $startTime, $duration) -ForegroundColor Green
Write-Host ("  {0,-24} last pass 17:40, before the 17:45 publisher and the 17:55 sweep" -f '')
Write-Host ("  {0,-24} {1} {2}" -f '', $Python, $arguments)
Write-Host ("  {0,-24} refreshes ONLY: {1}" -f '', ($tabs -join ', '))
Write-Host ("  {0,-24} cannot touch a pinned tab: --only is refused for those by the runner" -f '')
Write-Host ""

if ($Install) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing -and -not $Force) {
        Write-Warning "  $TaskName already exists; leaving it alone. Pass -Force to replace it."
    } else {
        $action = New-ScheduledTaskAction -Execute $Python -Argument $arguments `
                                          -WorkingDirectory $Repo
        $trigger = New-ScheduledTaskTrigger -Weekly `
                       -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
                       -At $startTime
        $trigger.Repetition = (New-ScheduledTaskTrigger -Once -At $startTime `
                                   -RepetitionInterval $interval `
                                   -RepetitionDuration $duration).Repetition
        # Interactive + LeastPrivilege: this machine refuses S4U and
        # Highest for these jobs, and the run needs no elevation.
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
                         -LogonType Interactive -RunLevel Limited
        # IgnoreNew stops this job overlapping ITSELF. The cross-job lock in
        # the runner stops it overlapping the three checkpoints, which
        # IgnoreNew cannot see.
        $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
                        -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
                        -StartWhenAvailable:$false `
                        -DontStopOnIdleEnd
        Register-ScheduledTask -TaskName $TaskName -Action $action `
            -Trigger $trigger -Principal $principal -Settings $settings `
            -Description "Digital Marketing live-tab refresh ($zone). Refreshes only Today's Assignments, Employee Task Updates and Source Health - the tabs that say in their own Collected At that they are a picture of now. Never writes a pinned snapshot: 09-00 Assignment QA, 15-00 EOD Validation and dm_dashboard are refused by the runner's REFRESHABLE list. Spends no run key. A pass that finds the DM lock held exits 0 and does nothing." `
            -Force | Out-Null
        Write-Host "  registered $TaskName" -ForegroundColor Green
    }
} else {
    Write-Host "This was a preview. Pass -Install to register it." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Before installing, confirm:" -ForegroundColor Yellow
    Write-Host "  - the three DM checkpoint jobs are registered and at 09:00 / 15:00 / 17:55"
    Write-Host "  - this PC's clock is Asia/Colombo"
    Write-Host "  - the Team 18 jobs are untouched: Get-ScheduledTask Team18_*"
}

Write-Host ""
Write-Host "Team 18 jobs (must be unchanged):" -ForegroundColor Cyan
Get-ScheduledTask -TaskName 'Team18_*' -ErrorAction SilentlyContinue | ForEach-Object {
    $info = Get-ScheduledTaskInfo -TaskName $_.TaskName
    Write-Host ("  {0,-36} {1,-9} last {2} rc={3}" -f `
        $_.TaskName, $_.State, $info.LastRunTime, $info.LastTaskResult)
}
Write-Host ""
