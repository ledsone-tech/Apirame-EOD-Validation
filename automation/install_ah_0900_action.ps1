# Deployment plan for the AH 09:00 refresh phase. PRINTS ONLY.
#
# This script registers nothing, modifies nothing and schedules nothing. It
# exists so the deployment step is written down and reviewable before anybody
# performs it, because the target is Team18_Daily_0900_Validation - a job five
# PH teams plus Digital Marketing depend on every weekday morning.
#
# Task B.9: the scheduled refresh is enabled only after the ACCESS,
# OPERATIONAL and DEPLOYMENT approvals exist. None of them does today.

$ErrorActionPreference = 'Stop'

$Task      = 'Team18_Daily_0900_Validation'
$Project   = 'C:\Users\LED 222\Amazon_Team_EOD_Validation'
$Runner    = Join-Path $Project 'automation\run_ah_0900.py'
# The sheet+postgres phase runs through run_ah_sheetpg.py. That is the
# one to schedule for the approved partial scope. It must use the
# PRODUCTION PostgreSQL path - never --allow-dev-pg, which exists for
# integration testing only and must not reach an unattended run.
$SheetPgRunner = Join-Path $Project 'automation\run_ah_sheetpg.py'
#
# Gate note: in sheet+postgres mode the ACCESS gate below is OPEN (the
# Register read is already authorised and no Firebase credential is
# used). What is shut for that mode is the PostgreSQL production
# credential, pending rotation of the exposed ops_admin password.
$ConfigFile = Join-Path $Project 'config\ah_morning_run.json'

Write-Output '================================================================'
Write-Output ' AH 09:00 REFRESH - DEPLOYMENT PLAN (nothing is being changed)'
Write-Output '================================================================'
Write-Output ''

# ---- observed state of the existing task, read-only ----------------------
$t = Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue
if ($null -eq $t) {
    Write-Output "The existing task '$Task' was NOT found. Do not proceed:"
    Write-Output 'this plan assumes the approved PH trigger already exists.'
    exit 3
}
$info = $t | Get-ScheduledTaskInfo
Write-Output 'EXISTING TASK (unchanged by this script)'
Write-Output "  name          : $($t.TaskName)"
Write-Output "  state         : $($t.State)"
Write-Output "  last run      : $($info.LastRunTime)  result $($info.LastTaskResult)"
Write-Output "  next run      : $($info.NextRunTime)"
Write-Output "  actions now   : $($t.Actions.Count)"
foreach ($a in $t.Actions) {
    Write-Output "     - $($a.Execute) $($a.Arguments)"
}
Write-Output ''

# ---- gate state ----------------------------------------------------------
$cfg = Get-Content -Raw -Path $ConfigFile | ConvertFrom-Json
$accessOk = Test-Path (Join-Path $env:USERPROFILE '.eod_secrets\ah_firestore_reader.json')
$opOk     = -not ([string]::IsNullOrWhiteSpace($cfg.approved_by)) -and `
            -not ([string]::IsNullOrWhiteSpace($cfg.approved_at))

Write-Output 'APPROVAL GATES'
Write-Output ("  ACCESS       : " + $(if ($accessOk) { 'OPEN  - read-only Firestore key present' } else { 'SHUT  - no ~/.eod_secrets/ah_firestore_reader.json (B-13)' }))
Write-Output ("  OPERATIONAL  : " + $(if ($opOk) { "OPEN  - $($cfg.approved_by) at $($cfg.approved_at)" } else { 'SHUT  - approved_by/approved_at are null in ah_morning_run.json' }))
Write-Output '  DEPLOYMENT   : SHUT  - nobody has authorised adding an action to a shared job'
Write-Output ''

if (-not ($accessOk -and $opOk)) {
    Write-Output 'At least one gate is shut, so there is nothing to deploy yet.'
    Write-Output 'The command below is shown for review only. DO NOT RUN IT.'
    Write-Output ''
}

# ---- the command an administrator would run ------------------------------
Write-Output 'THE CHANGE, WHEN ALL THREE GATES ARE OPEN'
Write-Output '  Append one action to the existing task, keeping every current'
Write-Output '  action in place and in order. The AH phase runs LAST so it can'
Write-Output '  never delay a PH team, and it respects the 22s pacing gap.'
Write-Output ''
Write-Output '  $t   = Get-ScheduledTask -TaskName ''Team18_Daily_0900_Validation'''
Write-Output '  $new = New-ScheduledTaskAction -Execute ''C:\WINDOWS\System32\cscript.exe'' `'
Write-Output '           -Argument ''//nologo "<project>\automation\run_ah_0900_hidden.vbs"'' `'
Write-Output '           -WorkingDirectory ''<project>'''
Write-Output '  Set-ScheduledTask -TaskName $t.TaskName -Action ($t.Actions + $new)'
Write-Output ''
Write-Output 'BEFORE running that:'
Write-Output '  1. Export the current task to XML as a rollback point:'
Write-Output '       schtasks /query /tn Team18_Daily_0900_Validation /xml > `'
Write-Output '         "$env:USERPROFILE\.eod_secrets\Team18_Daily_0900_Validation.backup_<date>_pre_ah.xml"'
Write-Output '     (every previous change to this task was backed up this way;'
Write-Output '      ~/.eod_secrets already holds four such XML backups.)'
Write-Output '  2. Write run_ah_0900_hidden.vbs first. A console action on this'
Write-Output '     task dies with 0xC000013A when the session ends - that is'
Write-Output '     what killed the 2026-12-03 run mid-team. Use the same cscript'
Write-Output '     wrapper pattern as run_all_teams_0900_hidden.vbs.'
Write-Output '  3. Confirm the AH phase is LAST in the action list.'
Write-Output '  4. After the first real 09:00 run, verify BOTH:'
Write-Output '       - the scheduler result for the task, and'
Write-Output '       - the workbook read-back and 03_Data\ah_revision_audit.jsonl'
Write-Output '     A rc=0 from the task does not mean the AH phase did anything.'
Write-Output ''
Write-Output 'Nothing was registered, modified or scheduled by this script.'
