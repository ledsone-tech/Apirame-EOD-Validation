# Amazon AH dual scheduler + queue publishing — 2026-12-07

**Schedulers: both ENABLED. Queue publishing: BLOCKED, not enabled.**

Neither scheduled run has executed yet. The 17:50 run is due today at
17:50:20; the 09:00 run on 2026-12-08. Nothing below claims either has
succeeded.

---

## 1. Both schedulers

| | 17:50 collection | 09:00 reconciliation |
|---|---|---|
| task | `Amazon_AH_Daily_1750_Collection` (**new, AH-only**) | `Team18_Daily_0900_Validation` (**shared**) |
| actions | 1 | 2 — PH first, AH last |
| trigger | weekly, `2026-12-07T17:50:00+05:30`, daysOfWeek=62 | weekly, `2026-11-30T09:00:00+05:30`, daysOfWeek=62 |
| state | Ready, enabled | Ready, enabled |
| next run | **2026-12-07 17:50:20** | **2026-12-08 09:00:30** |
| principal | `LED 222`, Limited, Interactive | unchanged |
| time zone | Sri Lanka Standard Time | Sri Lanka Standard Time |

`daysOfWeek = 62` is Monday–Friday. The 17:50 checkpoint got its **own**
task rather than a second trigger on the PH task: adding a 17:50 trigger
there would have fired the five PH teams at 17:50 as well.

The PH action is byte-identical to the pre-change backup, still first, and its
trigger was not touched. `test_16` asserts this against the backup file.

## 2. Task A — the 17:50 collection

`automation/collect_ah_1750.py` → `run_ah_1750.cmd` → `run_ah_1750_hidden.vbs`.

Collects the **current** work date from the three sources that exist:

```
register    : 3 person-day(s), 17 task row(s)        [2026-12-07]
postgres    : live on the PRODUCTION path, read_only=on
board tasks : 9 open/due for the roster  {27:2, 30:3, 37:2, 164:2}
producers   : {Grok Bot:1, Amazon:2, Grok:3, Nelliyadi Office:3}
quality     : NOT VERIFIED - no approved AH PASS rule (B-09)
```

### The snapshot is genuinely immutable

`03_Data/snapshots/ah_1750_<date>_<stamp>.json`, written once then
`chmod` to read-only. Verified: `os.access(path, os.W_OK) = False`. A second
run on the same date writes `…_r2.json` beside it — a snapshot is never
overwritten and never deleted, because the 09:00 comparison depends on it.

### No PASS is awarded

Every quality field reads `NOT VERIFIED` with the reason recorded in the
snapshot itself: a Dashboard status of `Done` is the employee's own report
that they finished, not a verification that the work was correct, and no
management-approved AH PASS rule exists. No submission time, score or PASS
decision is written anywhere.

## 3. Task B — 17:50 vs 09:00

`automation/compare_ah_snapshots.py`, also called inline by the 09:00 phase.
Every row lands in exactly one category. Observed on 2026-12-07:

```
UNCHANGED             17
NEW_AFTER_1750         0
STATUS_CHANGED         0
EVIDENCE_CHANGED       0
REMOVED_FROM_SOURCE    0
LATE_MIRROR           17
FILTERED_EXPORT        1
NOT_VERIFIED           0
```

The 17 `LATE_MIRROR` rows are correct and are **not** errors: the mirror last
loaded 2026-12-06 20:00 and today's blocks were saved after it. The category
is only awarded when the mirror's load time actually precedes the Register's
save time; otherwise the row says what it says plainly.

Backdated edits to **other** dates are detected separately, by block hash
against the revision ledger, because a 17:50 snapshot of one date says nothing
about another. None detected today.

With no snapshot for a date, the 09:00 run prints `NOT VERIFIED` and assumes
nothing.

## 4. Task C — Central Task Queue publishing: **BLOCKED**

Five independent findings, all from live evidence
(`03_Data/ah_queue_readiness_2026-12-07.json`). Publishing was **not**
enabled, and no task was published.

| # | Finding | Evidence |
|---|---|---|
| C-1 | **No AH assignment source with Task IDs and BP refs exists.** | `0` refs matching `TMP-%`, `TMP-AH%` or `AH-QUEUE%` in all **26,587** board posts. The 166 `LEADTASK:` posts are nags *to* the lead ("Give higher-value work today to: …"), not assignments. |
| C-2 | **No AH publisher is approved.** | `~/.eod_secrets/ah_publishers.json` absent; overlays exist for team18/19/20/22/23, dm and ebay. `task_queue.py`: the gate *"refuses every identity that Suman has not signed off"*. |
| C-3 | **No My Work delivery registry for AH.** | `ah_delivery.json` and `config/ah_mywork_sources.json` both absent. |
| C-4 | **`registry.team_directory` holds no Amazon row.** | 24 rows, across `Inventory` (4) and `PPC` (20) only. That table is the email→staff_id bridge delivery needs. |
| C-5 | **The queue extension table is not deployed.** | tables matching `%task_ext%`: **0**. `ph_team18_task_ext` does not exist. |

### What *was* completed for Task C

* **C.4 employee identities verified** against the authoritative directory —
  `staging_ai.v_staff_directory` where `department='Amazon'`:
  **27 staff 27, 30 staff 30, 37 staff 37, 164 staff 164, 176 staff 176**. These
  are no longer hard-coded guesses; `src.AH_STAFF` is pinned to them by test.
* **Duplicate prevention starts from a verified zero** (C-1 above), and
  `TMP-AH-0001` was confirmed deterministic through the existing
  `task_identity` namespace — the engine's own ref minting, not a new one.
* **An existing Amazon producer was found**: `owner_bot='Amazon'`, 95 posts,
  `EOD-MISS:<date>`, latest 2026-12-04 16:02. **Any future AH publisher must
  not duplicate it.** This is the single most important thing the
  investigation turned up, and it would have been invisible after the fact.

### Why it stopped there

Publishing a pilot task would have meant **inventing** one. The authorisation
itself forbids that: *"The Amazon EOD Review website is an EOD reporting
source, not a task-assignment publisher. Do not invent assignments from its
employee task records."* With no lead-assigned AH task carrying a Task ID and
BP ref, there is nothing legitimate to publish, so no engine registration was
written either — registering `ah` in `team_profile` and minting a namespace
would arm a path with no source behind it.

**To unblock, in order:** a lead-assignment source for AH → `ah_publishers.json`
→ Amazon rows in `registry.team_directory` → `ah_delivery.json` → deploy the
extension table → then a one-task pilot.

## 5. Task D — the export filter: **PREPARED, NOT APPLIED**

Recorded in `config/ah_sheetskiptypes_change.json`.

* **Previous configuration preserved**: `sheetSkipTypes = ["Note","Team
  Related Tasks"]`, `sheetSkipTeams = ["ppcteam","inventory"]`.
* **Proposed**: `sheetSkipTypes = []`. The Inventory and PPC **team**
  exclusions are retained — removing them would push two other teams' rows
  into the Amazon Register.
* **Our role is `admin`** in `eod_tasks/settings_access` (teams: amazon,
  inventory, ppcteam). **But a client-side role is not write authority**, the
  Firestore security rules cannot be read with this account, and **no write
  was attempted** — a failed probe against a production configuration
  document is not a safe way to answer the question.
* **Owner approval NOT obtained.** The single `super` account is a different
  login. This deployment authorisation covered the schedulers and queue
  preparation, not the source application's configuration.
* **Duplicate-export risk: LOW** — the export rewrites a whole person-day
  block, proven when all ten of one employee's 12-04 rows took the same
  `Last saved` value.
* **No backfill.** The push happens on save, so removing the filter would
  **not** retrospectively add Note/TRT rows to past dates. Coverage improves
  only forward. This matters: it would be easy to assume otherwise.
* **Coverage stays labelled partial** while the filter stands:
  16/215 rows = **7.4%** on closed dates to 2026-12-04, ids `AN00x` and
  `TRT00x`. Real work the pipeline cannot see — never counted as zero.

## 6. Task E — the workbook

### TAB 02 now carries the assignment records that exist

It held only a note before. It now shows the AH roster's real rows from
`staging_ai.person_board_post` - the same table the PH queue writes to - so
**assigned work and EOD-reported work are separately identifiable**:
assignments on TAB 02, what employees reported on TAB 01 and 03.

Read-only: showing an existing record is reporting, not publishing. Nothing
was written to the board, and a field the source has no column for says
`not recorded in the source` rather than being left blank. Live read-back:
**9 assignment rows, 18 cells each**, for staff 27, 30, 37 and 164.

Two defects were found and fixed doing this, both of which had been silently
wrong:

* **The 17:50 collector never wrote its own capture.** The tab builder and
  the publisher both read the *newest capture file*, so the 17:50 run
  collected fresh data and then built the tabs from whichever capture
  happened to be on disk. The queue tab staying empty is what exposed it.
* **Row 2 of TAB 02 is a merged `A2:R2` cell** in the template. An 18-cell
  row written there keeps column A and loses the other seventeen - the first
  assignment row read back as a single cell. The note owns that merged row
  now and the assignments start at row 3. **Nothing was unmerged**: the
  formatting is the workbook's, not ours to change.

Both are pinned by tests.



All five roster members present, including those who filed nothing. Read back
after refresh: `01 DAILY TASK DETAILS` 17 rows × 25, `02 CENTRAL TASK QUEUE`
1 row × 18 (the note, no task row), `03 EOD VALIDATION` 5 rows × 28, frozen
headers intact. Stale ranges below the new data are cleared before writing,
values only — **no stale trailing rows, no duplicated employees**.

Assigned work and EOD-reported work are distinguishable: the board's assigned
tasks are recorded per staff id in the snapshot, separately from the
Register's EOD rows. Diagnostics name the source and the sync time per row.
The 17:50-vs-09:00 comparison is written to
`03_Data/ah_1750_vs_0900_<stamp>.json` rather than a tab, since no fourth tab
is approved.

## 7. Task F — regression tests

**112 passed, 1 skipped** (`python -m pytest 06_QA/ -q`), of which 35 are the
new `06_QA/test_ah_dual_scheduler.py`: the sixteen named scenarios plus the
TAB 02 regressions above.

Scenarios 12, 13, 14 and part of 10 assert that **publishing cannot happen**
— the engine still lists 7 profiles with `ah` absent, `namespace("ah")`
raises, and the three AH config files do not exist. While publishing is
blocked that is the only honest thing to verify.

Two of my own tests failed first and both were the tests' fault: one banned
the string `--allow-dev-pg` outright, catching the **comment** that explains
it is never passed (now it checks the executable lines); the other guessed
UTF-16 for a UTF-8 backup.

## 8. Risks still open

1. **The `ops_admin` password is still the exposed one.** Accepted under
   `AH-PG-EXC-001`, **not resolved**; expires 2027-01-07.
2. **The plaintext credential is still in `Downloads`** (nothing deleted).
3. **Queue publishing is blocked** — §4.
4. **7.4% of AH task rows are invisible** — §5.
5. **An existing `Amazon` producer posts to this roster.** Not a defect, but a
   duplicate-publishing hazard for whoever enables the queue.

The password value appears in **0** project files and **0** log files.

## 9. Rollback

```
10_Deployment\Amazon_AH_Daily_1750_Collection_2026-12-07.xml   (1,799 bytes)
10_Deployment\Team18_Daily_0900_Validation_BACKUP_2026-12-07.xml (1,881 bytes)
```

Remove the 17:50 scheduler entirely:

```powershell
Unregister-ScheduledTask -TaskName 'Amazon_AH_Daily_1750_Collection' -Confirm:$false
```

Drop the AH phase from the 09:00 task and keep PH:

```powershell
$t = Get-ScheduledTask -TaskName 'Team18_Daily_0900_Validation'
Set-ScheduledTask -TaskName 'Team18_Daily_0900_Validation' -Action @($t.Actions)[0]
```

Both wrappers always `exit /b 0`, so a failing AH run cannot make a good PH
morning look failed, and neither passes `--allow-dev-pg`.

**What to check after the runs:** `09_Logs\ah_1750.log` and
`09_Logs\ah_0900.log` for `python exit code 0`, a new file under
`03_Data\snapshots\`, and the workbook's `Last Synced At` column.
