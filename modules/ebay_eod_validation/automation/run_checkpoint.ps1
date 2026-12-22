<#
    One eBay EOD checkpoint, for Windows Task Scheduler.

      run_checkpoint.ps1 -Checkpoint morning   (11:30 Asia/Colombo)
      run_checkpoint.ps1 -Checkpoint evening   (17:45 Asia/Colombo)

    This machine's clock is Sri Lanka Standard Time (UTC+05:30), which IS
    Asia/Colombo, so the trigger times need no conversion. If the machine is
    ever moved to another timezone the triggers must be re-registered.

    WHAT EACH STEP CAN DO:

      collect   read-only against the Dashboard. Writes a local snapshot and,
                in the morning, freezes the baseline. Cannot modify any task.
      publish   writes rows into the selected Google Sheet. Needs a Google
                credential: a dedicated service-account key if one exists,
                otherwise this PC's existing shared credential.
                WITHOUT ONE IT EXITS 4 AND CHANGES NOTHING,
                which is why this script treats 4 as "not configured yet"
                rather than as a failure: the collect step still succeeded and
                its snapshot is the part that cannot be recovered later.

    Exit codes from collector.collect:
      0 ok   1 API failure   2 login/permission   3 missing baseline (evening)

    Exit codes from collector.publish (see RC_* in collector/publish.py):
      0 ok          wrote AND read back; the sheet holds what was sent
      1 refused     a row broke a tab's contract; nothing was sent
      3 no snapshot nothing to publish for this workday
      4 not configured   no Google credential; a skip, not a failure
      5 quota       the per-user Sheets read quota refused every attempt.
                    NOTHING was written. This is what happened on 2026-12-07
                    at 17:55:42, when the job shared its minute with
                    DM_Dashboard_EOD_1755 and six PH publish workers.
      6 unverified  rows WERE written but the read-back disagrees. Do not
                    treat the report as published; look at the sheet.
      7 busy        another publish holds the lock. This run did nothing, on
                    purpose: two runs writing the same ranges leave the sheet
                    holding half of each.
      8 too early   the 11:30 checkpoint has not passed and no baseline exists
                    yet, so there is nothing to publish. This is the
                    StartWhenAvailable catch-up path: a trigger missed while
                    the PC was off fires on start-up, and on 2026-12-07 that
                    froze the "11:30" baseline from an 08:34 board. The
                    collector now declines to freeze early and this code says
                    the publish declined with it. NOT a failure.

    ASCII only, deliberately. Windows PowerShell 5.1 misparses a non-ASCII
    character in a file saved without a BOM.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('morning', 'evening')]
    [string]$Checkpoint,

    # Build and validate every row, send nothing to the spreadsheet.
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

# Native stderr is NORMAL output here: collector.collect and collector.publish
# both report refusals and blockers on stderr by design. In Windows PowerShell,
# `2>&1` on a native command wraps each stderr line in a NativeCommandError
# ErrorRecord, which under 'Stop' terminates the script - so a tidy, expected
# message like "no service-account key yet" would kill the run before it could
# be logged, and the scheduler would report a failure for a non-failure.
# Exit codes, not the stream, decide what went wrong.
function Invoke-Python([string[]]$PythonArgs) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & python @PythonArgs 2>&1
        return [pscustomobject]@{ Output = $output; Code = $LASTEXITCODE }
    } finally {
        $ErrorActionPreference = $previous
    }
}

$Project = Split-Path -Parent $PSScriptRoot
$Log = Join-Path $env:LOCALAPPDATA ("ebay_eod_{0}.log" -f $Checkpoint)
$Workday = Get-Date -Format 'yyyy-MM-dd'

function Write-Line([string]$Text) {
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = "{0}  {1}" -f $stamp, $Text
    Add-Content -Path $Log -Value $line -Encoding utf8
    Write-Host $line
}

Write-Line ("=== {0} checkpoint, workday {1} ===" -f $Checkpoint, $Workday)
Set-Location $Project

# --- 1. collect (read-only against the Dashboard) ---------------------------------------------

$collect = Invoke-Python @('-m', 'collector.collect', $Checkpoint)
$collectCode = $collect.Code
foreach ($line in $collect.Output) { Write-Line ("  collect | " + $line) }

if ($collectCode -ne 0) {
    Write-Line ("COLLECT FAILED rc={0}. The spreadsheet was not touched." -f $collectCode)
    if ($collectCode -eq 3) {
        Write-Line "  rc=3 means the 11:30 baseline is missing. That is a SCHEDULER gap"
        Write-Line "  (job did not fire, or the PC was off). It says nothing about anybody's work,"
        Write-Line "  and the baseline cannot be rebuilt after the fact."
    }
    exit $collectCode
}

# --- 2. publish (writes the sheet, only if a key exists) --------------------------------------

$publishArgs = @('-m', 'collector.publish', '--workday', $Workday)
if ($DryRun) { $publishArgs += '--dry-run' }

$publish = Invoke-Python $publishArgs
$publishCode = $publish.Code
foreach ($line in $publish.Output) { Write-Line ("  publish | " + $line) }

if ($publishCode -eq 4) {
    Write-Line "PUBLISH SKIPPED: no usable Google credential (see docs/SHEETS_AUTH.md)."
    Write-Line "  The snapshot and baseline above ARE saved. Nothing was written to the sheet."
    exit 0
}
if ($publishCode -eq 5) {
    Write-Line "PUBLISH FAILED rc=5: the Google Sheets per-user READ quota refused"
    Write-Line "  every attempt, so NOTHING was written and the sheet is unchanged."
    Write-Line "  This PC runs every Sheets job as ONE Google user and that user gets"
    Write-Line "  60 reads a minute. Recover with:"
    Write-Line ("    python -m collector.publish --workday {0}" -f $Workday)
    Write-Line "  The collect snapshot above IS saved, so the report is recoverable."
    exit 5
}
if ($publishCode -eq 6) {
    Write-Line "PUBLISH UNVERIFIED rc=6: rows WERE written but the read-back does not"
    Write-Line "  agree with what was sent. Do NOT treat this report as published;"
    Write-Line "  open the sheet and compare before rerunning."
    exit 6
}
if ($publishCode -eq 8) {
    Write-Line "PUBLISH SKIPPED rc=8: the morning checkpoint has not passed, so no"
    Write-Line "  baseline exists yet and there is nothing to publish. The capture above"
    Write-Line "  IS saved. The checkpoint's own run will freeze the baseline and publish."
    exit 0
}
if ($publishCode -eq 7) {
    Write-Line "PUBLISH SKIPPED rc=7: another publish is already running, so this run"
    Write-Line "  did nothing. Two runs writing the same ranges is the thing being avoided."
    exit 0
}
if ($publishCode -ne 0) {
    Write-Line ("PUBLISH FAILED rc={0}. Validation refuses before sending, so the sheet" -f $publishCode)
    Write-Line "  is left exactly as it was rather than half written."
    exit $publishCode
}

Write-Line "OK"
exit 0
