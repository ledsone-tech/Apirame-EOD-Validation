<#
.SYNOPSIS
    Register the two Team 18 Central Task Queue jobs, then read them back.

.DESCRIPTION
    Two tasks, Monday to Friday, machine local time (this PC runs
    Asia/Colombo):

        Team18_Central_Queue_Publisher_1745   17:45   --checkpoint 1745
        Team18_Central_Queue_Publisher_0830   08:30   --checkpoint 0830

    BOTH ARE INSTALLED DRY-RUN ONLY. Neither action carries --live, so
    neither can submit a task or write a cell. That is deliberate: live
    task publishing needs Suman's explicit approval, and until it is given
    the schedules exist, run, and report what they WOULD do.

    What each pass does:

      17:45  reads the queue, keeps the rows that are validated, eligible
             and submitted by an approved publisher, and reports what it
             would send. With --live (not installed) it submits each one
             through staging_ai.fn_task_submit, captures the real post_id
             and writes BP-<post_id> back to that queue row.

      08:30  never submits. First it reviews EVERY row on the tab,
             including a row typed in with no Task ID, which the publish
             reader drops - that skip is why an URGENT task once went a
             whole day unreported. It names: rows needing a Task ID,
             missing required fields, a blank or invalid Sync Status, rows
             marked ready while incomplete, pending approvals, failed
             submissions, BP Ref write-back failures and unreadable
             employee feeds. Then it reconciles the previous evening's
             submissions. A row owed an action makes the job exit 3, so
             Task Scheduler's Last Run Result shows it.

             With -MorningSheetWrites it also writes three bookkeeping
             columns: a Task ID for a row that has none, PENDING_SYNC for
             a row whose required fields are ALL present, and a recovered
             BP Ref. It still cannot submit a task.

    Both passes check the same idempotency key before submitting anything -
    source_ref = TEAM18-QUEUE-<TMP id>, looked up in person_board_post - so
    the same task is never inserted twice, and a pass that cannot run the
    lookup refuses to submit rather than guessing.

    To turn live publishing on, once it is approved: set approved_by and
    enabled in ~/.eod_secrets/team18_delivery.json, then re-run this script
    with -Live. Nothing else changes.

    Elevation: Interactive / LeastPrivilege, as the two existing checkpoint
    jobs use. This machine refuses S4U and 'Highest'.

    -WhatIf prints what it would do and registers nothing.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1 -WhatIf
    powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1
    powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1 -Remove
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$Remove,
    # Only pass this once Suman has approved live publishing AND
    # ~/.eod_secrets/team18_delivery.json names the approver.
    [switch]$Live,
    # Adds --live to the 08:30 job ONLY. That pass cannot submit a task in
    # any mode (its board's submit() raises and its PG session is READ
    # ONLY); --live lets it write three bookkeeping columns of the queue
    # tab: a Task ID for a row typed in with none, PENDING_SYNC for a row
    # whose required fields are all present, and a recovered BP Ref. It is
    # separate from -Live because it needs no production approval: nothing
    # it writes reaches an employee.
    [switch]$MorningSheetWrites
)

$ErrorActionPreference = 'Stop'

$here   = $PSScriptRoot
$runner = Join-Path $here 'run_queue_publisher.py'
if (-not (Test-Path $runner)) { throw "runner not found: $runner" }

$python = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $python) { throw 'python is not on PATH for this account' }
$pythonPath = $python.Source

$jobs = @(
    @{ Name = 'Team18_Central_Queue_Publisher_1745'; Time = '17:45'; Arg = '1745';
       Desc = 'Yarl PH Team 18 - 17:45 Central Task Queue publish. Installed DRY RUN: no --live, so nothing is submitted.' },
    @{ Name = 'Team18_Central_Queue_Publisher_0830'; Time = '08:30'; Arg = '0830';
       Desc = 'Yarl PH Team 18 - 08:30 queue reconciliation. Read-only: recovers BP Ref write-backs and reports delivery.' }
)

if ($Live) {
    Write-Host 'WARNING: -Live was passed. The 17:45 job will be registered WITH --live.'
    Write-Host '         It still refuses to write unless approved_by and enabled are'
    Write-Host '         set in ~/.eod_secrets/team18_delivery.json.'
    Write-Host ''
}

foreach ($job in $jobs) {
    if ($Remove) {
        if (Get-ScheduledTask -TaskName $job.Name -ErrorAction SilentlyContinue) {
            if ($PSCmdlet.ShouldProcess($job.Name, 'Unregister')) {
                Unregister-ScheduledTask -TaskName $job.Name -Confirm:$false
                Write-Host "removed $($job.Name)"
            }
        } else {
            Write-Host "$($job.Name) is not registered"
        }
        continue
    }

    $argLine = "`"$runner`" --checkpoint $($job.Arg)"
    # The 08:30 pass never submits, so -Live only ever reaches the evening
    # publish. -MorningSheetWrites is the one way the morning gets --live,
    # and it buys sheet columns only: a Task ID, a Sync Status, a
    # recovered BP Ref.
    if ($Live -and $job.Arg -eq '1745') { $argLine += ' --live' }
    if ($MorningSheetWrites -and $job.Arg -eq '0830') { $argLine += ' --live' }

    $action = New-ScheduledTaskAction -Execute $pythonPath `
        -Argument $argLine -WorkingDirectory (Split-Path $here -Parent)
    $trigger = New-ScheduledTaskTrigger -Weekly `
        -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
        -At $job.Time
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
        -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

    if ($PSCmdlet.ShouldProcess($job.Name, "Register at $($job.Time) Mon-Fri")) {
        Register-ScheduledTask -TaskName $job.Name -Action $action `
            -Trigger $trigger -Principal $principal -Settings $settings `
            -Description $job.Desc -Force | Out-Null
        Write-Host "registered $($job.Name) at $($job.Time) Mon-Fri"
    }
}

if ($Remove) { return }

Write-Host ''
Write-Host 'READ BACK FROM THE SCHEDULER (this is the evidence, not the files above)'
foreach ($job in $jobs) {
    $t = Get-ScheduledTask -TaskName $job.Name -ErrorAction SilentlyContinue
    if (-not $t) { Write-Host "  $($job.Name): NOT REGISTERED"; continue }
    $i = Get-ScheduledTaskInfo -TaskName $job.Name
    $cmd = ($t.Actions | ForEach-Object { $_.Arguments }) -join ' '
    Write-Host ("  {0,-36} state={1,-8} next={2} last={3} lastResult={4}" -f `
        $t.TaskName, $t.State, $i.NextRunTime, $i.LastRunTime, $i.LastTaskResult)
    Write-Host ("      args: {0}" -f $cmd)
    if ($cmd -match '--live') {
        Write-Host '      LIVE: this job may write to production.'
    } else {
        Write-Host '      dry run: this job cannot submit a task.'
    }
}
Write-Host ''
Write-Host "Execution evidence accumulates in $env:USERPROFILE\.eod_secrets\team18_delivery_audit.jsonl"
Write-Host 'A trigger that exists is not a run. Check that audit log before'
Write-Host 'calling either schedule proven.'
