<#
  Prints the commands that register the twice-daily, Monday-to-Friday run.
  It DOES NOT register anything. Read the output, then run the printed block
  yourself in PowerShell if you agree.

  Usage (from anywhere):
      powershell -ExecutionPolicy Bypass -File automation\schedule_task.ps1

  What each scheduled run does (no Claude involved):
      python automation\run_scheduled.py
  i.e. capture the day's data from the task database (read-only), then update
  every team's Google Sheet. Before 12:00 Sri Lanka time it shows the previous
  working day's closing picture; from 12:00 it shows today. If the capture
  fails, the sheets show a red "Update failed" banner and keep the last good
  data. Each run appends one line to the log named below (counts and plain
  reasons only: no names).

  The task is set to run "as soon as possible after a missed start", so if the
  PC was off at 09:30 the run happens when it is next on. It runs only while you
  are logged on (no stored password).
#>

$root   = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
$log    = Join-Path $env:LOCALAPPDATA "yarl_eod_publish.log"
$secrets = if ($env:EOD_SECRETS_DIR) { $env:EOD_SECRETS_DIR } else { Join-Path $HOME ".eod_secrets" }
$omc     = if ($env:EOD_OMC_CRED_FILE) { $env:EOD_OMC_CRED_FILE } else { Join-Path $secrets "omc_connection.py" }

Write-Host ""
Write-Host "=== Checks before you schedule ===" -ForegroundColor Cyan
if (-not $python) { Write-Host "[!] python was not found on PATH." -ForegroundColor Red }
else              { Write-Host "[ok] python: $python" }

$tz = (Get-TimeZone).Id
if ($tz -ne "Sri Lanka Standard Time") {
    Write-Host "[!] This machine is on '$tz', not Sri Lanka time. Triggers use LOCAL time," -ForegroundColor Yellow
    Write-Host "    so convert 09:30 and 15:30 Sri Lanka time to this machine's clock." -ForegroundColor Yellow
} else { Write-Host "[ok] time zone is Sri Lanka Standard Time" }

if (-not [Environment]::GetEnvironmentVariable("EOD_GSHEETS_CRED_FILE", "User")) {
    Write-Host "[!] EOD_GSHEETS_CRED_FILE is not set for this user (Google service-account key path)." -ForegroundColor Yellow
} else { Write-Host "[ok] EOD_GSHEETS_CRED_FILE is set" }
if (-not (Test-Path (Join-Path $root "config\sheets.json"))) {
    Write-Host "[!] config\sheets.json is missing (copy config\sheets.example.json)." -ForegroundColor Yellow
} else { Write-Host "[ok] config\sheets.json present" }
if (-not (Test-Path $omc)) {
    Write-Host "[!] Database connection script not found: $omc" -ForegroundColor Red
    Write-Host "    The capture cannot run without it (see SETUP_AND_DEPLOYMENT.md, SRC-B)." -ForegroundColor Red
} else { Write-Host "[ok] database connection script found (contents not read)" }
Write-Host "[note] Do a manual test first:  python automation\run_scheduled.py --dry-run --force"

Write-Host ""
Write-Host "=== Commands to run yourself ===" -ForegroundColor Cyan
Write-Host ""
$block = @"
`$action   = New-ScheduledTaskAction -Execute "$python" -Argument "automation\run_scheduled.py" -WorkingDirectory "$root"
`$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
`$days     = "Monday","Tuesday","Wednesday","Thursday","Friday"
`$triggers = @((New-ScheduledTaskTrigger -Weekly -DaysOfWeek `$days -At 09:30), (New-ScheduledTaskTrigger -Weekly -DaysOfWeek `$days -At 15:30))
Register-ScheduledTask -TaskName "Yarl_PH_EOD_Sheets" -Action `$action -Trigger `$triggers -Settings `$settings -Description "Capture EOD data and update team sheets (Mon-Fri 09:30, 15:30 Sri Lanka time)"
"@
Write-Host $block
Write-Host ""
Write-Host "Check:   Get-ScheduledTaskInfo -TaskName Yarl_PH_EOD_Sheets"
Write-Host "Run now: Start-ScheduledTask -TaskName Yarl_PH_EOD_Sheets"
Write-Host "Remove:  Unregister-ScheduledTask -TaskName Yarl_PH_EOD_Sheets -Confirm:`$false"
Write-Host "Log:     $log"
Write-Host ""
Write-Host "Nothing has been registered by this script."
