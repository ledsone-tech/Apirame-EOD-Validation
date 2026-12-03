<#
    Register the SINGLE daily 09:00 validation task for Utharsika Team 18.

    One task, two business dates, run sequentially by
    run_daily_0900_validation.cmd:
        B  today's 09:00 assignment QA
        A  the previous approved working day's EOD validation

    THREE GATES, all effective even with -Live. None is advisory.

      1. Approval. Refuses while config/team18_pilot.json ->
         daily_0900_validation.approved_by or .approved_at is blank. A
         Windows trigger is a second copy of a business rule, and
         registering one for an unapproved schedule would let whoever
         typed the schedule decide it.

      2. Credential. Refuses unless a ph_dashboard credential is
         configured. A trigger whose job cannot read its source would
         exit 4 every weekday and bury a real failure in daily noise.
         A privileged role passes only with a recorded authorisation,
         and this script prints the role and the authority when it does.

      3. No duplicate 09:00 writer. Refuses while
         Team18_Assignment_QA_0900 is still Enabled, because that task
         IS operation B. Two tasks writing the same workbook in the same
         minute is the Sheets per-minute quota contention that killed the
         09:00 checkpoint on 2026-11-19. -DisableOldQa0900 does that step
         explicitly, so it is never a silent side effect.

    Dry run by default.

        powershell -ExecutionPolicy Bypass -File automation\install_daily_0900_validation_task.ps1
        ... -Live -DisableOldQa0900     # register, and retire the old 09:00 job
        ... -Remove                     # unregister
#>
param(
    [switch]$Live,
    [switch]$Remove,
    [switch]$DisableOldQa0900
)

$ErrorActionPreference = 'Stop'

$TaskName = 'Team18_Daily_0900_Validation'
$OldQaTask = 'Team18_Assignment_QA_0900'
$OldEodTask = 'Team18_EOD_Reconciliation'

$Repo = Split-Path -Parent $PSScriptRoot

# The action, as it has actually been registered since 2026-11-30: the
# ALL-TEAMS run (team18, team19, team22, team23, team20), started through the
# hidden launcher since 2026-12-03.
#
# Both of those were applied to the live task without this file being updated,
# so until 2026-12-03 it still pointed at `run_daily_0900_validation.cmd` -
# the SINGLE-team path. Anyone running this installer with -Live would have
# silently dropped four teams off the 09:00 run and restored the visible
# console window that gets the run killed with 0xC000013A. Both corrected
# here; `run_daily_0900_validation.cmd` is unchanged on disk and remains the
# deliberate single-team rollback target.
$Launcher = Join-Path $PSScriptRoot 'run_all_teams_0900_hidden.vbs'
$CScript = Join-Path $env:SystemRoot 'System32\cscript.exe'
$PilotCfg = Join-Path $Repo 'config\team18_pilot.json'
$Secrets = Join-Path $env:USERPROFILE '.eod_secrets\team18_three_source.json'

function Write-Head($text) { ''; "=== $text ===" }

Write-Head 'target'
"  task      : $TaskName"
"  launcher  : $Launcher"
if (-not (Test-Path $Launcher)) { throw "launcher not found: $Launcher" }

if ($Remove) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        if ($Live) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            "removed $TaskName"
        } else { "DRY RUN: would remove $TaskName" }
    } else { "$TaskName is not registered" }
    exit 0
}

# ---- gate 1: approval ----------------------------------------------------
Write-Head 'gate 1: approval'
if (-not (Test-Path $PilotCfg)) { throw "config not found: $PilotCfg" }
$cfg = Get-Content $PilotCfg -Raw | ConvertFrom-Json
$block = $cfg.daily_0900_validation
if ($null -eq $block) {
    "  REFUSED: config/team18_pilot.json has no daily_0900_validation block."
    exit 2
}
$by = "$($block.approved_by)".Trim()
$at = "$($block.approved_at)".Trim()
"  run_at      : $($block.run_at)"
"  approved_by : $(if ($by) { $by } else { '<blank>' })"
"  approved_at : $(if ($at) { $at } else { '<blank>' })"
if (-not $by -or -not $at) {
    ''
    "  REFUSED - ACTIVATION BLOCKED."
    "  approved_by and approved_at must both be filled before a 09:00"
    "  trigger may be registered. The workflow itself is built and tested;"
    "  this gate is the activation step and nothing else is needed to pass"
    "  it but a recorded approval."
    if ($block._approval_status) { ''; "  $($block._approval_status)" }
    exit 2
}
"  PASS"

# ---- gate 2: credential --------------------------------------------------
Write-Head 'gate 2: ph_dashboard credential'
if (-not (Test-Path $Secrets)) {
    "  REFUSED: $Secrets not found, so the job cannot read ph_dashboard."
    exit 2
}
$sec = Get-Content $Secrets -Raw | ConvertFrom-Json
$user = "$($sec.ph_dashboard_user)".Trim()
if (-not $user -and -not $sec.ph_dashboard_dsn) {
    "  REFUSED: no ph_dashboard credential is configured."
    exit 2
}
"  role        : $user"
$forbidden = @('ops_admin', 'postgres', 'ph_pgsql')
if ($forbidden -contains $user.ToLower()) {
    $auth = $sec.ph_dashboard_privileged_role_authorised
    if ($null -eq $auth -or "$($auth.role)".ToLower() -ne $user.ToLower() `
        -or -not "$($auth.authorised_by)".Trim() `
        -or -not "$($auth.authorised_at)".Trim()) {
        "  REFUSED: '$user' is a privileged role with no recorded"
        "  authorisation. Use an approved read-only role, or record the"
        "  authorisation explicitly. The safety guard is not weakened here."
        exit 2
    }
    ''
    "  *** WARNING: PRIVILEGED ROLE ***"
    "  This task will read ph_dashboard as '$user', which holds write"
    "  grants. Authorised by $($auth.authorised_by) on $($auth.authorised_at)."
    "  The session is still opened read-only. Replace it with a dedicated"
    "  read-only role as soon as one exists."
}
"  PASS"

# ---- gate 3: no duplicate 09:00 writer -----------------------------------
Write-Head 'gate 3: no duplicate 09:00 writer'
$oldQa = Get-ScheduledTask -TaskName $OldQaTask -ErrorAction SilentlyContinue
if ($oldQa) {
    "  $OldQaTask : $($oldQa.State)"
    if ($oldQa.State -ne 'Disabled') {
        if ($DisableOldQa0900 -and $Live) {
            $xml = Join-Path $env:USERPROFILE ".eod_secrets\$OldQaTask.disabled_$(Get-Date -Format yyyy-MM-dd).xml"
            Export-ScheduledTask -TaskName $OldQaTask | Out-File -FilePath $xml -Encoding utf8
            "  exported its definition to $xml"
            Disable-ScheduledTask -TaskName $OldQaTask | Out-Null
            "  disabled $OldQaTask (operation B now runs inside $TaskName)"
        } elseif ($DisableOldQa0900) {
            # Dry run with the flag: say what -Live would do and carry on,
            # so the remaining checks are actually reachable without
            # changing anything. Refusing here made the dry run useless
            # whenever the old job was enabled, which is always.
            "  DRY RUN: would export its definition and disable it."
            "  Nothing changed. The checks below still ran."
        } else {
            "  REFUSED: $OldQaTask is still enabled and IS operation B."
            "  Registering this task too would put two writers in the same"
            "  minute. Re-run with -DisableOldQa0900 to retire it, which"
            "  exports its definition first."
            exit 2
        }
    }
} else {
    "  $OldQaTask is not registered"
}
$oldEod = Get-ScheduledTask -TaskName $OldEodTask -ErrorAction SilentlyContinue
if ($oldEod) {
    "  $OldEodTask : $($oldEod.State)"
    if ($oldEod.State -ne 'Disabled') {
        # Coexistence is INTENDED as of 2026-11-26 (approved_by Apirame),
        # reversing the original change request's instruction to retire it.
        # 17:55 reads the EOD AT the cutoff - who had filed by 17:45. This
        # job re-reads the same work date the next morning, so an EOD filed
        # after the cutoff counts as LATE rather than missing. What is still
        # forbidden is the two of them writing the workbook in the SAME
        # MINUTE, because the Sheets quota is counted per minute per user.
        $eodAt = @($oldEod.Triggers | Where-Object { $_.StartBoundary } |
            ForEach-Object { ([datetime]$_.StartBoundary).ToString('HH:mm') })
        "  its trigger(s) $($eodAt -join ', ') vs this task $($block.run_at)"
        if ($eodAt -contains $block.run_at) {
            "  REFUSED: $OldEodTask fires in the same minute as this task."
            "  Both write the same Google workbook and the Sheets quota is"
            "  counted per minute per user, which is the contention that"
            "  killed the 09:00 checkpoint on 2026-11-19. Move one first."
            exit 2
        }
        "  coexistence OK: different minutes, so no quota contention."
        "  Note: both assess the same work date, and EOD Summary keys on"
        "  <work date>:<staff id>, so this job's retrospective row REPLACES"
        "  the 17:55 row. That is intended - the final row still carries"
        "  Submitted At and Timeliness, so a late filing stays visible."
    }
}
"  PASS"

# ---- register ------------------------------------------------------------
Write-Head 'register'
if (-not $Live) {
    "DRY RUN: would register $TaskName at $($block.run_at) Mon-Fri."
    "Nothing was changed. Re-run with -Live to register."
    exit 0
}

$action = New-ScheduledTaskAction -Execute $CScript `
    -Argument ("//nologo `"$Launcher`"") -WorkingDirectory $Repo
$t = [datetime]::ParseExact("$($block.run_at)", 'HH:mm', $null)
$trigger = New-ScheduledTaskTrigger -Weekly `
    -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
    -At $t
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10) `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action `
    -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
"registered $TaskName at $($block.run_at) Mon-Fri"

$check = Get-ScheduledTask -TaskName $TaskName
$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Head 'read back from the scheduler'
"  state    : $($check.State)"
"  next run : $($info.NextRunTime)"
"  action   : $(($check.Actions | ForEach-Object { $_.Execute }) -join ', ')"
''
"NOTE: LogonType Interactive means this runs only while $env:USERNAME is"
"logged on. Registration is not execution - check the log for an exit code:"
"  %LOCALAPPDATA%\team18_daily_0900_validation.log"
