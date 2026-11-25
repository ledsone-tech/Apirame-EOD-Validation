<#
    Register the assigned-task vs PH-Dashboard-EOD reconciliation checkpoint.

        powershell -ExecutionPolicy Bypass -File automation\install_reconciliation_checkpoint_task.ps1
        powershell -ExecutionPolicy Bypass -File automation\install_reconciliation_checkpoint_task.ps1 -Live
        powershell -ExecutionPolicy Bypass -File automation\install_reconciliation_checkpoint_task.ps1 -Remove

    DRY RUN by default. Nothing is registered without -Live.

    TWO GATES, and this script enforces the first one itself
    --------------------------------------------------------
    1. THE TIME MUST BE APPROVED. The trigger minute is read from
       config/team18_pilot.json -> reconciliation_checkpoint. While
       approved_by or approved_at is null this script REFUSES to register,
       even with -Live. A Windows trigger is a second copy of a business
       rule, and registering one for an unapproved time is how the rule
       gets decided by whoever typed the schedule. See D7.

    2. THE READ-ONLY CREDENTIAL MUST EXIST. The job reads ph_dashboard. As
       at 2026-11-25 no read-only credential for it exists on this machine,
       so even a registered job would exit 4 (source unavailable) every
       day. This script warns but does not refuse on that count: a job
       that fails safely and visibly is a legitimate thing to schedule
       ahead of the credential, as long as somebody is told.

    WHY NOT 17:45 EXACTLY
    ---------------------
    Team18_Central_Queue_Publisher_1745 already triggers at 17:45. The
    Google Sheets quota counts requests per minute per user, so two jobs
    in the same minute contend for it; that is what broke a 09:00
    checkpoint on 2026-11-19 and a publish-worker pass on 2026-11-24.
    This script does not pick a different minute on its own. It reads the
    approved value and, if that value is 17:45, prints the collision so
    the approver sees it.

    The run itself is read-only against every source. -Live here governs
    the SCHEDULER only; whether the job writes its Google tabs is governed
    separately by three_source_enabled in ~/.eod_secrets/team18_three_source.json.
#>
[CmdletBinding()]
param(
    [switch]$Live,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

$TaskName = 'Team18_EOD_Reconciliation'
$repoRoot = Split-Path -Parent $PSScriptRoot
$runner   = Join-Path $repoRoot 'automation\run_three_source_checkpoint.py'
$cfgPath  = Join-Path $repoRoot 'config\team18_pilot.json'

Write-Host ''
Write-Host 'TEAM 18 EOD RECONCILIATION CHECKPOINT - SCHEDULER INSTALL'
Write-Host ''
Write-Host "repo        $repoRoot"
Write-Host "runner      $runner"
Write-Host "config      $cfgPath"
Write-Host "task name   $TaskName"

if (-not (Test-Path $runner)) { throw "runner not found: $runner" }
if (-not (Test-Path $cfgPath)) { throw "config not found: $cfgPath" }

# ---- Remove -------------------------------------------------------------
if ($Remove) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $existing) {
        Write-Host ''
        Write-Host "$TaskName is not registered. Nothing to remove."
        exit 0
    }
    if (-not $Live) {
        Write-Host ''
        Write-Host "DRY RUN: would unregister $TaskName. Re-run with -Live -Remove."
        exit 0
    }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host ''
    Write-Host "removed $TaskName"
    exit 0
}

# ---- Gate 1: is the time approved? --------------------------------------
$cfg = Get-Content -Raw -Path $cfgPath | ConvertFrom-Json
$recon = $cfg.reconciliation_checkpoint

if ($null -eq $recon) {
    Write-Host ''
    Write-Host 'BLOCKED: config/team18_pilot.json has no reconciliation_checkpoint block,'
    Write-Host '         so there is no approved time to register a trigger for.'
    exit 2
}

$time = [string]$recon.time
$by   = [string]$recon.approved_by
$at   = [string]$recon.approved_at

Write-Host ''
Write-Host "requested time   $time"
if ([string]::IsNullOrWhiteSpace($by)) { Write-Host 'approved_by      (not recorded)' }
else { Write-Host "approved_by      $by" }
if ([string]::IsNullOrWhiteSpace($at)) { Write-Host 'approved_at      (not recorded)' }
else { Write-Host "approved_at      $at" }

if ([string]::IsNullOrWhiteSpace($by) -or [string]::IsNullOrWhiteSpace($at)) {
    Write-Host ''
    Write-Host 'BLOCKED: the reconciliation time is NOT APPROVED.'
    Write-Host ''
    Write-Host '  Set approved_by and approved_at in config/team18_pilot.json ->'
    Write-Host '  reconciliation_checkpoint once management has signed the time off.'
    Write-Host '  This refuses rather than register a trigger for an unapproved rule,'
    Write-Host "  and the runner refuses too: run_three_source_checkpoint.py"
    Write-Host '  --checkpoint 1745 exits 2 with the same reason.'
    Write-Host ''
    Write-Host '  Nothing was registered. This is the expected result today.'
    exit 2
}

# Parse HH:mm only after approval, so a malformed approved value is loud.
$parsed = [datetime]::MinValue
if (-not [datetime]::TryParseExact($time, 'HH:mm', $null, 'None', [ref]$parsed)) {
    Write-Host ''
    Write-Host "BLOCKED: reconciliation_checkpoint.time '$time' is not HH:mm."
    exit 2
}

if ($time -eq '17:45') {
    Write-Host ''
    Write-Host 'WARNING: 17:45 is also the trigger of Team18_Central_Queue_Publisher_1745.'
    Write-Host '         Both jobs read Google Sheets, and the quota counts requests per'
    Write-Host '         minute per user. Expect contention. 17:50 or later avoids it.'
}

# ---- Gate 2: warn about the missing read-only credential -----------------
$secret = Join-Path $env:USERPROFILE '.eod_secrets\team18_three_source.json'
if (Test-Path $secret) {
    $s = Get-Content -Raw -Path $secret | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace([string]$s.ph_dashboard_dsn) -and
        [string]::IsNullOrWhiteSpace([string]$s.ph_dashboard_user)) {
        Write-Host ''
        Write-Host 'WARNING: no ph_dashboard read-only credential is configured, so every'
        Write-Host '         run will exit 4 (source unavailable) until one is delivered.'
        Write-Host '         It must NOT be ph_pgsql (the database owner) or ops_admin;'
        Write-Host '         collector.ph_reader refuses both by name.'
    }
} else {
    Write-Host ''
    Write-Host "WARNING: $secret is absent; the job has no source configuration."
}

# ---- Register -----------------------------------------------------------
$pythonPath = (Get-Command python).Source
$hh = $parsed.ToString('HH'); $mm = $parsed.ToString('mm')

Write-Host ''
Write-Host "would register   $TaskName"
Write-Host "  execute        $pythonPath"
Write-Host "  arguments      `"$runner`" --checkpoint 1745"
Write-Host "  trigger        ${hh}:${mm} Mon-Fri"
Write-Host '  principal      Interactive / LeastPrivilege'
Write-Host '  working dir    ' $repoRoot

if (-not $Live) {
    Write-Host ''
    Write-Host 'DRY RUN. Nothing was registered. Re-run with -Live to register.'
    exit 0
}

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "replaced the existing $TaskName"
}

$action = New-ScheduledTaskAction -Execute $pythonPath `
    -Argument "`"$runner`" --checkpoint 1745" -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Weekly `
    -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
    -At $parsed
# Interactive + LeastPrivilege: S4U and Highest are not available for these
# jobs on this machine, and the run needs no elevation.
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

Register-ScheduledTask -TaskName $TaskName -Action $action `
    -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Write-Host "registered $TaskName at ${hh}:${mm} Mon-Fri"

# ---- Read back: the scheduler is the evidence, not this script ----------
Write-Host ''
Write-Host 'READ BACK FROM THE SCHEDULER (this is the evidence)'
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $t) {
    Write-Host "  $TaskName is NOT registered. The registration did not take."
    exit 1
}
$info = $t | Get-ScheduledTaskInfo
Write-Host "  name        $($t.TaskName)"
Write-Host "  state       $($t.State)"
Write-Host "  next run    $($info.NextRunTime)"
Write-Host "  action      $($t.Actions[0].Execute) $($t.Actions[0].Arguments)"
exit 0
