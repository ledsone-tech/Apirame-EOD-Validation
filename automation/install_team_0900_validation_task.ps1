<#
.SYNOPSIS
    Register the daily morning EOD validation for ONE non-default PH team.

.DESCRIPTION
    Dry run by default. -Live registers; -Remove unregisters.

    FOUR GATES, and none is advisory. Each refuses even with -Live.

      1. APPROVAL. The team's own config must carry a
         `daily_0900_validation` block with BOTH approved_by and
         approved_at. A Windows trigger is a second copy of a business
         rule; registering one for an unapproved time would let whoever
         typed the schedule decide it. As at 2026-11-30 NO new team has
         this block, so this gate refuses all three - which is the
         correct state, not a bug.

      2. CREDENTIAL. The team's delivery file must exist and name a
         spreadsheet_id. A job whose output has nowhere to go would exit
         non-zero every weekday and bury a real failure in daily noise.

      3. MINUTE COLLISION. No OTHER enabled task may trigger in the same
         minute. The Sheets quota is counted PER MINUTE PER USER (~60
         reads) and one checkpoint makes about 50; three teams back to
         back raised APIError 429 on 2026-11-30. Team 18 already owns
         09:00, so a new team needs its own minute - 09:05, 09:10, 09:15.

      4. TEAM SCOPE. team18 is refused: it has its own registered
         launcher. Every other configured team is accepted, team20
         (Renuha) included since 2026-12-02 - a team is "configured"
         when config\<team>_pilot.json exists, which is the check
         below, so this script needs no team list of its own.

         NOTE: the four PH teams are already driven by the ONE
         registered 09:00 job (Team18_Daily_0900_Validation ->
         run_all_teams_0900.cmd), and team20 was added to that run's
         approved team list in config\ph_morning_run.json. So Renuha
         needs NO separate trigger, and registering one here would be
         the duplicate EOD scheduler the 2026-12-02 instruction
         forbids. Use this installer only for a team that is NOT in
         that list.

    Team 18's own job is never read for modification and never touched.

.EXAMPLE
    .\install_team_0900_validation_task.ps1 -Team team19 -At 09:05
    .\install_team_0900_validation_task.ps1 -Team team19 -At 09:05 -Live
    .\install_team_0900_validation_task.ps1 -Team team19 -Remove -Live
#>
param(
    [Parameter(Mandatory = $true)][string]$Team,
    [string]$At,
    [switch]$Live,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'
$repo     = Split-Path $PSScriptRoot -Parent
$launcher = Join-Path $PSScriptRoot 'run_daily_0900_validation_team.cmd'
$taskName = "$(($Team.Substring(0,1).ToUpper()) + $Team.Substring(1))_Daily_0900_Validation"

"=== target ==="
"  team      : $Team"
"  task      : $taskName"
"  launcher  : $launcher"

# ---- gate 4: team scope --------------------------------------------------
"`n=== gate 4: team scope ==="
if ($Team -ieq 'team18') {
    "  REFUSED: Team 18 has its own registered launcher"
    "  (Team18_Daily_0900_Validation). This installer is for the"
    "  additional teams only."
    exit 2
}
$cfgPath = Join-Path $repo "config\$($Team)_pilot.json"
if (-not (Test-Path $cfgPath)) {
    "  REFUSED: no configuration at config\$($Team)_pilot.json, so this"
    "  is not a configured team."
    exit 2
}
"  PASS"

if ($Remove) {
    if (-not $Live) { "`nDRY RUN: would unregister $taskName."; exit 0 }
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (-not $t) { "`n$taskName is not registered; nothing to do."; exit 0 }
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    "`nunregistered $taskName"
    exit 0
}

# ---- gate 1: approval ----------------------------------------------------
"`n=== gate 1: approval ==="
$cfg   = Get-Content $cfgPath -Raw | ConvertFrom-Json
$block = $cfg.daily_0900_validation
if ($null -eq $block) {
    "  REFUSED - ACTIVATION BLOCKED."
    "  config\$($Team)_pilot.json has no ``daily_0900_validation`` block,"
    "  so no morning schedule has been approved for this team."
    "  Required: run_at, approved_by, approved_at - set by the requester"
    "  and, where policy requires it, signed off by Suman."
    "  Everything else about this team is ready; this is the one"
    "  remaining approval."
    exit 2
}
$runAt = if ($At) { $At } else { [string]$block.run_at }
$by    = "$($block.approved_by)".Trim()
$at    = "$($block.approved_at)".Trim()
"  run_at      : $runAt"
"  approved_by : $(if ($by) { $by } else { '<blank>' })"
"  approved_at : $(if ($at) { $at } else { '<blank>' })"
if (-not $by -or -not $at) {
    "  REFUSED - ACTIVATION BLOCKED. Both approval fields must be filled."
    exit 2
}
if ($runAt -notmatch '^\d{2}:\d{2}$') {
    "  REFUSED: run_at must be HH:MM, got '$runAt'."
    exit 2
}
"  PASS"

# ---- gate 2: credential --------------------------------------------------
"`n=== gate 2: destination workbook ==="
$deliv = Join-Path $env:USERPROFILE ".eod_secrets\$($Team)_delivery.json"
if (-not (Test-Path $deliv)) {
    "  REFUSED: no credential file at $deliv, so the job has no"
    "  destination workbook."
    exit 2
}
$sid = (Get-Content $deliv -Raw | ConvertFrom-Json).spreadsheet_id
if (-not $sid) { "  REFUSED: $($Team)_delivery.json carries no spreadsheet_id."; exit 2 }
"  workbook id : configured (not printed)"
"  PASS"

# ---- gate 3: minute collision -------------------------------------------
"`n=== gate 3: no other enabled task in this minute ==="
$clash = @()
foreach ($t in (Get-ScheduledTask | Where-Object { $_.State -ne 'Disabled' })) {
    if ($t.TaskName -eq $taskName) { continue }
    foreach ($tr in $t.Triggers) {
        if ($tr.StartBoundary -and ($tr.StartBoundary -split 'T')[1] -like "$runAt*") {
            $clash += $t.TaskName
        }
    }
}
if ($clash.Count -gt 0) {
    "  REFUSED: these enabled task(s) already trigger at ${runAt}:"
    $clash | Sort-Object -Unique | ForEach-Object { "    $_" }
    "  The Sheets quota is per MINUTE per USER and one checkpoint makes"
    "  ~50 reads. Two writers in one minute is the contention that broke"
    "  the 09:00 checkpoint on 2026-11-19. Give this team its own minute."
    exit 2
}
"  no enabled task triggers at $runAt"
"  PASS"

# ---- register ------------------------------------------------------------
"`n=== register ==="
if (-not $Live) {
    "DRY RUN: would register $taskName at $runAt Mon-Fri."
    "Nothing was changed. Re-run with -Live to register."
    exit 0
}

$action  = New-ScheduledTaskAction -Execute $launcher -Argument $Team `
                                   -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -At $runAt `
             -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday
# Interactive / LeastPrivilege: S4U and Highest are unavailable on this
# host and the run needs no elevation.
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
               -LogonType Interactive -RunLevel Limited
$settings  = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
               -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
               -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null
"registered $taskName at $runAt Mon-Fri"

"`n=== read back from the scheduler ==="
$t = Get-ScheduledTask -TaskName $taskName
$i = $t | Get-ScheduledTaskInfo
"  state    : $($t.State)"
"  next run : $(if ($i.NextRunTime) { $i.NextRunTime.ToString('yyyy-MM-dd HH:mm') } else { '-' })"
"  action   : $($t.Actions[0].Execute) $($t.Actions[0].Arguments)"
"`nNOTE: LogonType Interactive means this runs only while the user is"
"logged on. Registration is NOT execution - check the log for an exit code:"
"  %LOCALAPPDATA%\$($Team)_daily_0900_validation.log"
