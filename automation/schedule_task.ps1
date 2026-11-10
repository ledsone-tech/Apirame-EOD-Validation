<#
  Prints the commands that register the twice-daily sheet update.
  It DOES NOT register anything. Read the output, then run the two
  `schtasks /Create` lines yourself in an elevated PowerShell if you agree.

  Usage (from anywhere):
      powershell -ExecutionPolicy Bypass -File automation\schedule_task.ps1

  What each scheduled run does:
      python automation\publish_to_sheets.py --all-teams --live --run-engine
  i.e. run the engine, then write every team's Google Sheet. If the engine fails
  or its data is stale, the sheets show a red "Update failed" banner and keep the
  last good data. Times are Sri Lanka time (09:30 morning, 15:30 after the
  15:00 deadline), so the machine's clock must be set to Sri Lanka time.
#>

$root   = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
$log    = Join-Path $env:LOCALAPPDATA "yarl_eod_publish.log"

Write-Host ""
Write-Host "=== Checks before you schedule ===" -ForegroundColor Cyan
if (-not $python) { Write-Host "[!] python was not found on PATH." -ForegroundColor Red }
else              { Write-Host "[ok] python: $python" }

$tz = (Get-TimeZone).Id
if ($tz -ne "Sri Lanka Standard Time") {
    Write-Host "[!] This machine is on '$tz', not Sri Lanka time. schtasks uses LOCAL time," -ForegroundColor Yellow
    Write-Host "    so convert 09:30 and 15:30 Sri Lanka time to this machine's clock." -ForegroundColor Yellow
} else { Write-Host "[ok] time zone is Sri Lanka Standard Time" }

if (-not [Environment]::GetEnvironmentVariable("EOD_GSHEETS_CRED_FILE", "User")) {
    Write-Host "[!] EOD_GSHEETS_CRED_FILE is not set for this user (service-account key path)." -ForegroundColor Yellow
}
if (-not (Test-Path (Join-Path $root "config\sheets.json"))) {
    Write-Host "[!] config\sheets.json is missing (copy config\sheets.example.json)." -ForegroundColor Yellow
}
Write-Host "[note] Live runs also need database credentials in ~\.eod_secrets and a fresh"
Write-Host "       PH Dashboard slice (blocker B-03). Until then the sheets will show the red banner."

$cmd = "cmd /c cd /d `"$root`" && `"$python`" automation\publish_to_sheets.py --all-teams --live --run-engine >> `"$log`" 2>&1"

Write-Host ""
Write-Host "=== Commands to run yourself (elevated PowerShell) ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "schtasks /Create /TN `"Yarl_PH_EOD_Sheets_0930`" /SC DAILY /ST 09:30 /RL LIMITED /F /TR '$cmd'"
Write-Host "schtasks /Create /TN `"Yarl_PH_EOD_Sheets_1530`" /SC DAILY /ST 15:30 /RL LIMITED /F /TR '$cmd'"
Write-Host ""
Write-Host "Check:   schtasks /Query /TN `"Yarl_PH_EOD_Sheets_0930`" /V /FO LIST"
Write-Host "Run now: schtasks /Run /TN `"Yarl_PH_EOD_Sheets_0930`""
Write-Host "Remove:  schtasks /Delete /TN `"Yarl_PH_EOD_Sheets_0930`" /F   (and _1530)"
Write-Host "Log:     $log"
Write-Host ""
Write-Host "Nothing has been registered by this script."
