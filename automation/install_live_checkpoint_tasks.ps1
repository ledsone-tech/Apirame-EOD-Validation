<#
.SYNOPSIS
    Register the two Team 18 checkpoint jobs on this machine, then prove they
    are registered by reading them back.

.DESCRIPTION
    Two tasks, Monday to Friday, machine local time (this PC runs
    Asia/Colombo):

        Team18_Assignment_QA_0900    09:00   run_live_checkpoint.py 0900 --live
        Team18_EOD_Validation_1500   15:00   run_live_checkpoint.py 1500 --live

    Both jobs are READ-ONLY against every source. They read the five My Work
    sheets and staging_ai, and they write only the reporting tabs of the
    operational workbook. Neither can submit a task: nothing in this path
    calls fn_task_submit, and the delivery worker stays disabled.

    Elevation: Interactive / LeastPrivilege on purpose. S4U and
    'Highest' are refused on this machine, and the job needs nothing more
    than the signed-in user's own access.

    -WhatIf prints what it would do and registers nothing.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File automation\install_live_checkpoint_tasks.ps1 -WhatIf
    powershell -ExecutionPolicy Bypass -File automation\install_live_checkpoint_tasks.ps1
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

$here = $PSScriptRoot
$vbs  = Join-Path $here 'run_live_checkpoint_hidden.vbs'
if (-not (Test-Path $vbs)) { throw "launcher not found: $vbs" }

$jobs = @(
    @{ Name = 'Team18_Assignment_QA_0900';  Time = '09:00'; Arg = '0900';
       Desc = 'Yarl PH Team 18 - 09:00 assignment QA. Read-only; writes the reporting tabs only.' },
    @{ Name = 'Team18_EOD_Validation_1500'; Time = '15:00'; Arg = '1500';
       Desc = 'Yarl PH Team 18 - 15:00 EOD validation. Read-only; writes the reporting tabs only.' }
)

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

    $action = New-ScheduledTaskAction -Execute 'cscript.exe' `
        -Argument ("//nologo `"$vbs`" " + $job.Arg) -WorkingDirectory $here
    $trigger = New-ScheduledTaskTrigger -Weekly `
        -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
        -At $job.Time
    # LeastPrivilege and Interactive: this machine refuses S4U and Highest,
    # and the job needs no more than the signed-in user's own access.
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
    Write-Host ("  {0,-28} state={1,-8} next={2} last={3} lastResult={4}" -f `
        $t.TaskName, $t.State, $i.NextRunTime, $i.LastRunTime, $i.LastTaskResult)
}
Write-Host ''
Write-Host "Execution evidence accumulates in $env:LOCALAPPDATA\team18_live_checkpoint.log"
Write-Host 'A trigger that exists is not a run. Check that log, and the'
Write-Host 'Daily Archive Index tab, before calling a checkpoint automatic.'
