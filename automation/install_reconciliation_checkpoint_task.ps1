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

$time  = [string]$recon.time
$runAt = [string]$recon.run_at
$by    = [string]$recon.approved_by
$at    = [string]$recon.approved_at
if ([string]::IsNullOrWhiteSpace($runAt)) { $runAt = $time }

Write-Host ''
Write-Host "snapshot cutoff  $time   (the approved business rule)"
Write-Host "scheduler fires  $runAt   (operational, keeps out of the 17:45 minute)"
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
# The TRIGGER is run_at; the cutoff is a business value the runner applies,
# not a scheduler setting.
$parsed = [datetime]::MinValue
if (-not [datetime]::TryParseExact($runAt, 'HH:mm', $null, 'None', [ref]$parsed)) {
    Write-Host ''
    Write-Host "BLOCKED: reconciliation_checkpoint.run_at '$runAt' is not HH:mm."
    exit 2
}
$cut = [datetime]::MinValue
if (-not [datetime]::TryParseExact($time, 'HH:mm', $null, 'None', [ref]$cut)) {
    Write-Host ''
    Write-Host "BLOCKED: reconciliation_checkpoint.time '$time' is not HH:mm."
    exit 2
}
if ($parsed -lt $cut) {
    Write-Host ''
    Write-Host "BLOCKED: run_at '$runAt' is before the cutoff '$time'. A run"
    Write-Host '         cannot pin a snapshot to a time it has not reached.'
    exit 2
}

if ($runAt -eq '17:45') {
    Write-Host ''
    Write-Host 'WARNING: 17:45 is also the trigger of Team18_Central_Queue_Publisher_1745.'
    Write-Host '         Both jobs read Google Sheets, and the quota counts requests per'
    Write-Host '         minute per user. Expect contention. Set run_at later than the'
    Write-Host '         cutoff instead - the cutoff stays 17:45 either way.'
}

# ---- Gate 2: the read-only credential must exist -------------------------
# Approval instruction of 2026-11-25: "Do not register the task until the
# credential and approval checks pass." So this refuses rather than warns.
# A trigger whose job cannot read its source would exit 4 every weekday and
# bury a real failure in daily noise.
$secret = Join-Path $env:USERPROFILE '.eod_secrets\team18_three_source.json'
$credOk = $false
$credWhy = "$secret is absent; the job has no source configuration"

if (Test-Path $secret) {
    $s = Get-Content -Raw -Path $secret | ConvertFrom-Json
    $dsn  = [string]$s.ph_dashboard_dsn
    $user = [string]$s.ph_dashboard_user
    $pwd  = [string]$s.ph_dashboard_password
    if ([string]::IsNullOrWhiteSpace($dsn) -and
        [string]::IsNullOrWhiteSpace($user)) {
        $credWhy = 'no ph_dashboard read-only credential is configured'
    } else {
        # Identify the role WITHOUT reading the password. A DSN of the form
        # postgresql://user:...@host/db yields the user before the colon.
        $role = $user
        if (-not [string]::IsNullOrWhiteSpace($dsn)) {
            if ($dsn -match '://([^:/@]+)') { $role = $Matches[1] }
        }
        $forbidden = @('ph_pgsql', 'ops_admin', 'postgres')
        $auth = $s.ph_dashboard_privileged_role_authorised
        $authRole = ''
        $authBy = ''
        $authAt = ''
        if ($null -ne $auth) {
            $authRole = ([string]$auth.role).ToLower()
            $authBy = [string]$auth.authorised_by
            $authAt = [string]$auth.authorised_at
        }
        $authorised = ($authRole -eq $role.ToLower() -and
                       -not [string]::IsNullOrWhiteSpace($authBy) -and
                       -not [string]::IsNullOrWhiteSpace($authAt))

        if (($forbidden -contains $role.ToLower()) -and (-not $authorised)) {
            $credWhy = ("the configured role '$role' is privileged and is " +
                        'refused by collector.ph_reader.FORBIDDEN_USERS, ' +
                        'with no authorisation recorded in ' +
                        'ph_dashboard_privileged_role_authorised')
        } elseif (($forbidden -contains $role.ToLower()) -and $authorised) {
            $credOk = $true
            Write-Host ''
            Write-Host "PRIVILEGED ROLE  $role"
            Write-Host "  authorised by  $authBy"
            Write-Host "  authorised at  $authAt"
            Write-Host '  WARNING: this role holds write grants on ph_dashboard.'
            Write-Host '           Sessions are opened read-only and every statement'
            Write-Host '           is screened, but a dedicated read-only role would'
            Write-Host '           not carry the grants at all. Replace it when the'
            Write-Host '           DBA delivers one, then delete this authorisation.'
        } elseif ([string]::IsNullOrWhiteSpace($dsn) -and
                  [string]::IsNullOrWhiteSpace($pwd)) {
            $credWhy = "role '$role' is named but its password is absent"
        } else {
            $credOk = $true
            Write-Host ''
            Write-Host "read-only role   $role (configured)"
        }
    }
}

if (-not $credOk) {
    Write-Host ''
    Write-Host 'BLOCKED: the read-only database credential check did not pass.'
    Write-Host ''
    Write-Host "  $credWhy."
    Write-Host ''
    Write-Host '  The approved time IS recorded, so this is the only remaining gate.'
    Write-Host '  Required: the password for a read-only role that already holds'
    Write-Host '  CONNECT on ph_dashboard (dbhub_readonly or ph_ops_readonly), plus a'
    Write-Host '  pg_hba.conf host rule admitting that role from this machine. No GRANT'
    Write-Host '  is needed: dbhub_readonly already holds CONNECT, schema USAGE and'
    Write-Host '  SELECT on the three tables, and no write anywhere.'
    Write-Host ''
    Write-Host '  ph_pgsql (the owner) must NOT be used. The safety gate stands.'
    Write-Host ''
    Write-Host '  Nothing was registered.'
    exit 3
}

# ---- Register -----------------------------------------------------------
# The launcher, not python directly, so every run leaves a log with its
# exit code. A trigger that exists is not a run.
$launcher = Join-Path $PSScriptRoot 'run_reconciliation_checkpoint.cmd'
if (-not (Test-Path $launcher)) { throw "launcher not found: $launcher" }
$logPath = Join-Path $env:LOCALAPPDATA 'team18_eod_reconciliation.log'
$hh = $parsed.ToString('HH'); $mm = $parsed.ToString('mm')

Write-Host ''
Write-Host "would register   $TaskName"
Write-Host "  execute        $launcher"
Write-Host "  trigger        ${hh}:${mm} Mon-Fri   (snapshot cutoff $time)"
Write-Host '  principal      Interactive / LeastPrivilege'
Write-Host "  working dir    $repoRoot"
Write-Host '  overlap        MultipleInstances IgnoreNew (no concurrent runs)'
Write-Host '  restart-safe   StartWhenAvailable, 2 retries 10 min apart'
Write-Host '  time limit     1 hour'
Write-Host "  log            $logPath"

if (-not $Live) {
    Write-Host ''
    Write-Host 'DRY RUN. Nothing was registered. Re-run with -Live to register.'
    exit 0
}

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "replaced the existing $TaskName"
}

$action = New-ScheduledTaskAction -Execute $launcher `
    -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Weekly `
    -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
    -At $parsed
# Interactive + LeastPrivilege: S4U and Highest are not available for these
# jobs on this machine, and the run needs no elevation.
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive -RunLevel Limited
# IgnoreNew is the overlap guard: a run that is somehow still going at the
# next trigger is left alone rather than joined by a second copy reading the
# same sources. StartWhenAvailable plus the two retries make it restart-safe
# across a sleeping or rebooting machine.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 10) `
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
