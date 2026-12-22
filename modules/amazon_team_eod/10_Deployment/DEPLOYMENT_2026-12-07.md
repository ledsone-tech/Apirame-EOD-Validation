# Amazon AH EOD 09:00 — deployment record, 2026-12-07

**Status: ENABLED.** The action is installed in the live scheduled task and a
supervised run of the exact scheduler command completed with exit code 0 and
refreshed the workbook. **The scheduled run itself has not happened yet** — the
next one is 2026-12-08 09:00 Asia/Colombo, and nothing here claims it has
succeeded.

---

## 1. Files created or modified

| File | What changed |
|---|---|
| `config/ah_pg_exception.json` | **new** — the documented credential exception (Task 1.6) |
| `config/ah_morning_run.json` | `approved_by`, `approved_at`, `source_mode`, scope |
| `automation/pg_credential_gate.py` | `exception_state()`; the gate now opens *only* for a complete, unexpired exception |
| `automation/sheet_pg_source.py` | read-only set at **session** level; all five tables |
| `automation/reconcile_ah.py` | **new** — employee-wise reconciliation with causes |
| `automation/run_ah_sheetpg.py` | `--refresh-now`; fixed publisher arguments; mode line |
| `automation/run_ah_sheetpg_0900.cmd` | **new** — the phase wrapper; always exits 0 |
| `automation/run_ah_sheetpg_hidden.vbs` | **new** — the `cscript` hidden launcher |
| `automation/publish_ah_workbook.py` | `--source`; clears stale rows before writing |
| `automation/build_ah_workbook_firestore.py` | `--source`; mode-aware cells and filenames |
| `automation/run_ah_0900.py` | `--source`; `revision_token()` |
| `automation/install_ah_0900_action.ps1` | points at the sheet+postgres runner |
| `06_QA/test_ah_sheetpg.py`, `06_QA/test_ah_automation.py` | 78 tests |
| `~/.eod_secrets/ah_omc.json` | **new, outside the project** — the isolated credential |

## 2. Scheduler name and configured command

Task **`Team18_Daily_0900_Validation`**, two actions, in order:

```
1. C:\WINDOWS\System32\cscript.exe //nologo
   "C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable\automation\run_all_teams_0900_hidden.vbs"

2. C:\WINDOWS\System32\cscript.exe //nologo
   "C:\Users\LED 222\Amazon_Team_EOD_Validation\automation\run_ah_sheetpg_hidden.vbs"
```

Action 1 is the five PH teams, unchanged and untouched. Action 2 is AH, added
last. The `.vbs` calls `run_ah_sheetpg_0900.cmd`, which runs:

```
python automation\run_ah_sheetpg.py --refresh-now --workbook 12s8T4Bu…
```

**`--allow-dev-pg` is absent** (Task 3.8) and the wrapper comments say why.

### Why AH cannot invalidate PH (Task 3.5)

Two independent reasons:

* AH runs **after** PH, so PH has already finished and written its results.
* `run_ah_sheetpg_0900.cmd` **always exits 0**. Task Scheduler reports the last
  action's exit code as the task result, so a non-zero AH exit would make a
  good PH morning look failed. AH failures go to `09_Logs\ah_0900.log` and the
  run's own ledger instead.

This was not theoretical: the first supervised test **failed** with rc=6, the
wrapper still exited 0, and the failure was in the log where it belongs.

## 3. Actual scheduled task state

```
task      : Team18_Daily_0900_Validation
state     : Ready          enabled : True
actions   : 2              (PH first, AH last)
principal : LED 222        runlevel=Limited   logon=Interactive
trigger   : weekly, start 2026-11-30T09:00:00+05:30, daysOfWeek=62
last run  : 12/07/2026 09:00:30   result=0
time zone : Sri Lanka Standard Time
```

`daysOfWeek = 62` is Monday–Friday, which already satisfies "working days at
09:00 Asia/Colombo" (Task 3.6). **The trigger was not modified** — it is shared
with the five PH teams, and changing it would have changed their schedule too.

Principal left at `Interactive` / `Limited`: this task cannot use S4U or
Highest under this account.

## 4. Next execution

**2026-12-08 09:00:30 +05:30.** It will read the previous working day,
2026-12-07.

## 5. PostgreSQL authentication and read-only verification

Production path, `ops_admin@order_management_copy`, PostgreSQL 18.6 over TLS:

| Check | Result |
|---|---|
| gate | open, under exception `AH-PG-EXC-001` |
| `transaction_read_only` | **on** |
| SELECT on `registry.team_eod` | **true** |
| INSERT / UPDATE / DELETE | **false / false / false** |
| write probe (`CREATE TEMP TABLE`) | **refused — `ReadOnlySqlTransaction`** |

Read-only is enforced twice over: by privilege *and* by the session setting.
Earlier today a first attempt reported `transaction_read_only = off`, because
`conn.read_only` has no effect when autocommit is on; it is now set with
`SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`, and the refusal above
is the proof.

The password was never printed, logged or committed. **0** project files and
**0** log files contain its value.

### The credential exception (Task 1.5–1.7)

`config/ah_pg_exception.json`, id `AH-PG-EXC-001`, granted 2026-12-07 by the
written deployment authorisation, **expires 2027-01-07**. The gate was **not
removed**: it reads this file and refuses unless the exception is present,
complete, unexpired and still requires a read-only session. Tests cover each
of those refusals. Delete the file and the production path shuts on the next
run.

Scope is narrow: one user, one database, purpose `scheduled_refresh`, five
tables, no writes. The development purpose string
(`integration_testing`) is separate and still cannot be used by an unattended
run.

**Risk status recorded as `ACCEPTED FOR NOW - NOT RESOLVED`**, not resolved.

### Dedicated read-only role (Task 1.8)

Preferred, and **not adopted today**. The server has suitable roles —
`sync_ro`, `local_read`, `engine_backup`, `common`, `grok_wake_ro` — all with
SELECT and no INSERT on `registry.team_eod`. No credential for any of them is
available here, and obtaining one needs the database administrator, which
would have delayed deployment. Adopting one would cut the blast radius from
~45 schemas to five objects. Recorded in the exception file as the real fix,
alongside rotation.

## 6. Regression tests

**77 passed, 1 skipped** (`python -m pytest 06_QA/ -q`). The skip is
deliberate: the test pinning the *blocked* mirror case skips while a live
reading is present.

Four tests failed after the approval landed, because they pinned the
pre-approval state. Each was rewritten to protect the invariant rather than
the old value — the gate must still refuse an **anonymous**, **undated** or
**expired** exception, and an unapproved config — and new tests cover all four
refusals. While editing them a slice removed thirteen tests and two helpers
(`WANT`, `_FakeSession`); the count dropping from 73 to 64 is how that was
caught, and all of them were restored.

## 7. Workbook refresh

[Amazon Team (AH) — EOD Validation 2026-12-07](https://docs.google.com/spreadsheets/d/12s8T4Buk5tlFwIhRD4LUjZCFceEn103fiHbIhY5YUrM/edit)

Read back after the refresh:

```
tabs : 3   ['01 DAILY TASK DETAILS', '02 CENTRAL TASK QUEUE', '03 EOD VALIDATION']
  01 DAILY TASK DETAILS   29 data rows x 25 cols  frozen=1
  02 CENTRAL TASK QUEUE    1 data rows x 18 cols  frozen=1
  03 EOD VALIDATION        5 data rows x 28 cols  frozen=1
```

All five roster members present: staff 27, staff 30, staff 37, staff 164,
staff 176 — including the two who filed nothing. No stale rows: the refresh
clears the ranges below the new data first, values only, so formatting, frozen
headers, filters and column sizing survive.

Reconciliation as published:

```
staff 27  SOURCE 8  = SHEET 8  | MIRROR 8 row(s)
staff 30   SOURCE 11 = SHEET 11 | MIRROR 11 row(s)
staff 37   SOURCE 0  = SHEET 0  | MIRROR loaded this date but holds no row for them
staff 164  SOURCE 0  = SHEET 0  | MIRROR loaded this date but holds no row for them
staff 176   SOURCE 10 = SHEET 10 | MIRROR 8 row(s)
```

Employee-wise causes: **`LATE_MIRROR` 1, `BLOCK_RESAVED` 3, `SYNC_ERROR` 0.**
The one late case is staff 176's `AH002` and `LI001`, in the Register at 12:37
today, after the mirror's 12-06 20:00 load. **No genuine synchronisation
errors.**

No submission timestamp, score or PASS decision appears anywhere; those cells
carry NOT VERIFIED with the reason.

### Negative confirmations

| Requirement | Verified |
|---|---|
| No Firestore writes | the sheet+postgres path never imports the Firestore reader; its only mention of the word is a docstring reference to a filename |
| EOD Register unchanged | 300 rows before and after; the account cannot edit it |
| No employee My Work changes | no My Work sheet is opened by any code on this path |
| No Central Task Queue publishing | engine still lists **7** profiles, `ah` absent; `declared_namespaces()` likewise; TAB 02 holds the note only |
| Existing PH scheduler unaffected | action 1 byte-identical, trigger untouched, 12-07 09:00 run result 0 |

## 8. Rollback

```
10_Deployment\Team18_Daily_0900_Validation_BACKUP_2026-12-07.xml   (1,881 bytes)
```

Exported **before** the change, with one action. To roll back:

```powershell
$xml = Get-Content '…\10_Deployment\Team18_Daily_0900_Validation_BACKUP_2026-12-07.xml' -Raw
Register-ScheduledTask -TaskName 'Team18_Daily_0900_Validation' -Xml $xml -Force
```

Or, to remove only the AH phase and keep everything else:

```powershell
$t = Get-ScheduledTask -TaskName 'Team18_Daily_0900_Validation'
Set-ScheduledTask -TaskName 'Team18_Daily_0900_Validation' -Action @($t.Actions)[0]
```

## 9. Remaining security risks

1. **OPEN — the `ops_admin` password is still the exposed one.** Accepted for
   now under `AH-PG-EXC-001`, **not resolved**. It grants SELECT across ~45
   schemas, so the exposure is much wider than this project. Rotation is the
   fix.
2. **OPEN — the plaintext credential is still in `Downloads`.** The deployment
   reads from `~/.eod_secrets/ah_omc.json` instead, with user-only permissions,
   but the original was left in place (nothing was deleted). It should be
   removed once rotation is done.
3. **Dated — the exception expires 2027-01-07.** After that the scheduled
   phase refuses until the password is rotated or the exception is renewed.
   That is intentional, and someone should expect it.
4. **Preferred identity not adopted** — see §5. A dedicated read-only login
   would narrow the blast radius from ~45 schemas to five objects.

## 10. Deployment status: **ENABLED**

* action installed in the live task, last of two — **verified**
* supervised run of the exact scheduler command — **exit code 0, workbook
  refreshed, verified**
* task Ready, enabled, Mon–Fri 09:00 — **verified**
* next execution 2026-12-08 09:00:30 +05:30 — **scheduled, not yet run**

**The scheduled execution is not verified and is not claimed.** What to check
after 2026-12-08 09:00: `09_Logs\ah_0900.log` for a `python exit code 0`, the
task's `LastTaskResult` (which reflects the PH run, by design), and the
workbook's `Last Synced At` column.

Central Task Queue publishing remains outside this approval and is disabled.
