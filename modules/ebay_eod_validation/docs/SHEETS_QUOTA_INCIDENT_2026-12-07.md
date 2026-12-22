# The 429 that lost the 2026-12-07 EOD report

Written 2026-12-08. Status: **root cause found, fixed, and the lost report
republished and read back.** No employee name, credential or key appears here;
this project removes names from its documents on purpose (commit `75fadf4`).

## 1. What happened

`eBay_EOD_Validation_1745` fired at **17:55:25** on 2026-12-07 and failed with
`Last Result: 1`. From the log:

```
17:55:39  collect | 29 late addition(s) NOT scored: ...
17:55:42  publish | ... line 453, in last_row
17:55:42  publish | gspread.exceptions.APIError: [429]: Quota exceeded for
                    quota metric 'Read requests' and limit 'Read requests per
                    minute per user' of service 'sheets.googleapis.com'
17:55:42  PUBLISH FAILED rc=1. Validation refuses before sending, so the sheet
          is left exactly as it was rather than half written.
```

The collect step had succeeded - 68 tasks, 0 detail failures - and the local
snapshot was saved. The publish died on its **first read**, `last_row("Assigned
Tasks")`, so nothing was written. The workbook therefore still showed the
2026-12-04 workday on `Activity & EOD` the next morning, and `rc=1` in the
scheduler said only "API failure", which reads like a bad row rather than a
quota refusal.

## 2. Root cause

Three causes, all needed for the failure, all now addressed.

**a) One Google identity, one 60-reads-a-minute bucket.** The limit that was
hit is *per user*. `automation/google_credentials.py` authorises an **OAuth
installed-app** credential - a single Google account, not a service account -
and every Sheets job on this PC uses it: the five PH `publish_request_worker`
processes, the DM worker, the PH 09:00 and 17:15 runs, and this project. They
do not share 60 reads a minute each; they share 60 between them.

**b) Two publishes in the same second.** The scheduler fires
`DM_Dashboard_EOD_1755` and `eBay_EOD_Validation_1745` at **17:55:25** - the
same instant, under the same identity, each spending twenty-odd reads, on top
of the workers' continuous ~3 reads a minute each.

**c) This project spent 21 reads where 2 would do.** Measured from the code
as it stood:

| What asked | How often | Reads |
|---|---|---|
| `client.open_by_key` | once | 0 (lazy in gspread 6) |
| `last_row(tab)` -> `worksheet(tab).get_all_values()` | per tab | 2 x 6 = 12 |
| `filter_criteria(tab)` -> `fetch_sheet_metadata` | per tab | 6 |
| `read_cell` for each approved header | 4 cells | 4 |
| `read_cell` for the Rules & Access evidence cell | once | 1 |
| | **total** | **23, of which 21 before the last write** |

`worksheet(tab)` is two requests, not one: gspread fetches the workbook
metadata to resolve the tab name, then reads the grid. Doing that per tab, to
learn a row count, is the whole bill.

**d) No retry existed.** One 429 ended the run. There was no backoff, no
`Retry-After`, no second attempt, and no code that distinguished "the quota
refused us" from "a row was invalid".

## 3. The fix

New module **`collector/sheets_quota.py`** (pure and injectable; no I/O in the
parts that decide anything):

* `is_quota_error` - 429 always; 403 only when its text names a rate or quota
  limit, because a permission 403 must surface at once and never be retried.
* `retry_after_seconds` - honours Google's header; falls back to our ladder
  when it sends the HTTP-date form.
* `backoff_delays` / `call` - exponential, capped at 45s, +/-25% jitter,
  **bounded** at 6 attempts (~90s, longer than the 20s worker poll that
  competes with us). Jitter matters because processes sharing one bucket would
  otherwise retry in step. On exhaustion it raises `QuotaExhausted`, whose
  message says the sheet was not written and why.
* `ReadBudget` - a ledger of recent reads, keyed by identity, outside the
  repository. A self-restraint of 15 of the 60, not an allocation: it stops
  this project being the burst. Processes that do not import it are invisible
  to it, which is stated in the docstring rather than assumed away. Every
  failure path fails **open** - bookkeeping must not stop a publish.
* `RunLock` - one publish at a time. A lock whose process is gone, or older
  than 30 minutes, is taken over and said so.

**`collector/sheets_writer.py`** - `GspreadSheets` now prefetches:

* `prefetch()` makes exactly **two** requests - one `fetch_sheet_metadata`,
  one `values:batchGet` naming every tab - and `last_row`, `read_cell` and
  `filter_criteria` are answered from it.
* ranges start at **row 1**, so one cached block answers both "how far does
  the data go?" and "what does the header cell say?".
* a data write marks only the tab's **data extent** stale, so a header read
  after a write is still free; a single-cell write patches the cached cell
  instead of throwing the tab away (this was caught by a test, not in review).
* `verify(expected)` reads the written tabs back in one fresh batched read and
  reports any tab whose row count disagrees with what was sent.
* every request goes through `sheets_quota.call`.

**`collector/publish.py`** - prefetches once, counts its own bill, verifies
after writing, and runs under the lock. New exit codes, all handled by
`automation/run_checkpoint.ps1`:

| rc | meaning | scheduler |
|---|---|---|
| 5 | the quota refused every attempt; **nothing written** | failure (red) |
| 6 | written, but the read-back disagrees | failure (red) |
| 7 | another publish holds the lock; this run did nothing | success (by design) |

### API cost, before and after

| | reads | writes |
|---|---|---|
| before | 21-23 | 6-10 |
| after | **2**, plus **1** for the read-back | 8 (unchanged) |

Writes were never the problem - they spend a separate per-user quota and this
run makes eight - so they were left alone rather than refactored. The four
approved header renames stay as individual writes **because** each one is
independently guarded by its expected-old-text check.

### What was deliberately NOT done

Raising a quota, minting a credential, and stopping another team's worker all
need authorisation this work did not have. The durable fix is a **dedicated
service-account key** for this project at
`~/.ebay_dashboard_secrets/sheets_service_account.json`: `open_api` already
prefers one if it exists, so dropping one in moves this project onto its own
60-a-minute bucket with no code change.

## 4. Recovering the lost report

Verified first: the 2026-12-07 snapshot set is complete and internally
consistent - baseline, both morning snapshots, the evening board (68 tasks),
the reconciliation, and 68 of 68 task details with 0 failures. Every file
stamps `workday: 2026-12-07`.

Replayed with `python -m collector.publish --workday 2026-12-07`, which reads
those stored files and invents nothing:

```
prefetch              2 read(s) for 6 tab(s)
Assigned Tasks          68 rows -> 'Assigned Tasks'!A5:P72
Task Reconciliation     68 rows -> 'Task Reconciliation'!A5:Q72
Activity & EOD         100 rows -> 'Activity & EOD'!A5:R104
Task Evidence Details   68 rows -> 'Task Evidence Details'!A5:AS72
Daily Overview           7 rows -> 'Daily Overview'!A5:P11
verify                read back 5 tab(s); row counts match what was sent
api bill              3 read(s), 8 write(s)
rc=0
```

Read back independently through the Drive connector - a different principal
from the one that wrote - the `Daily Overview` rows now read `2026-12-07`, and
`Activity & EOD` no longer shows the 2026-12-04 workday.

## 5. Findings this work did not change

These are defects, not decisions. Each changes what a lead reads, so each
needed the owner's word rather than a quiet edit. **Items 1, 2, 3 and 5 were
approved on 2026-12-08 and are now fixed - see section 7.**

1. **The `Daily Overview` lumps 29 of the day's 68 tasks into one `UNKNOWN`
   row**, carrying 23 of the day's 26 done-claims, while six employees' own
   rows show counts from the morning board only. Cause: `publish.run` passes
   `overview_rows` the morning task dict (`by_id`), not the full workday scope
   (`scope_tasks`), so a late-added task has no record to read its assignee
   from. The source names an assignee for all 29. One late-added employee's
   five tasks appear in no personal row at all. One-line fix, available on
   request; not applied, because it changes every employee's published numbers.
2. **The provenance banner (row 2) still reads `workday 2026-12-03`** above
   rows for 2026-12-07. Rows 1-4 are never touched by design, and the only
   approved way to change a cell there is the guarded `HEADER_FIXES` list.
   A banner that names the wrong workday above correct rows misleads every
   reader of the tab.
3. **`StartWhenAvailable: True` on `eBay_EOD_Baseline_1130` can freeze a
   baseline at the wrong time of day.** On 2026-12-07 a missed trigger fired
   at **08:34** and froze the 11:30 baseline from an 08:34 reading of 39
   carried-over tasks. The 11:30 run then correctly refused to overwrite it.
   Consequence on the recovered report: the day shows **0 NEW TODAY and 29
   LATE ADDED**, and the `11:30 Snapshot At` column reads `08:34:14` - the
   real capture instant, under a header naming a time it was not taken at.
   Nine of those 29 were on the board by 11:30 and are not meaningfully late.
   The baseline was left untouched: deleting one is a human decision the code
   refuses to make.
4. **The task name says 1745, the trigger says 17:55.** Cosmetic, but the name
   is what an operator reads in Task Scheduler.
5. **The workbook was modified at 08:35:13 on 2026-12-08 by nothing in this
   project** - no run, no snapshot, no log line. The identity that writes it is
   the same shared Google account a person can also edit as, so the most
   likely author is a person or a bound Apps Script trigger. Unresolved.

## 6. Tests

`tests/test_sheets_quota.py` (32) - the 429 ladder, `Retry-After`, bounded
exhaustion, the non-retryable 403, the shared ledger, the overlap lock.
`tests/test_sheets_read_cost.py` (24) - the read bill pinned at 2 (+1 to
verify), cache honesty after writes, range parsing, a 429 on the prefetch that
the run survives. `tests/test_publish_exit_codes.py` (9) - the publisher and
the PowerShell runner agree on every code.

Suite: **312 before, 377 after** (65 added, 0 removed). Two existing stubs in
`test_sheets_writer.py` were widened to accept the client's new keyword; their
assertions are unchanged.

## 7. Corrections applied 2026-12-08, on the owner's instruction

### 7.1 Attribution: the `UNKNOWN` row is gone

`publish.run` now hands `overview_rows` the whole-day task dictionary
(`scope_tasks`) instead of the morning-only one (`by_id`). One line. Every
figure below comes from the stored snapshot; nothing was recollected.

| | tasks | claimed done | evidence verified | pending review |
|---|---|---|---|---|
| before, `UNKNOWN` row | 29 | 23 | 21 | 8 |
| after, `UNKNOWN` row | **0** | 0 | 0 | 0 |
| day total, both | 68 | 28 | 26 | 42 |

The day's totals are identical before and after - attribution moves tasks
between rows, it does not create or lose one, and a test asserts that. Seven
employees now hold rows where six did; the seventh held five late-added tasks
and had no row at all. A done-claim is still counted as a claim: "Evidence
Verified" only counts what `evaluate()` called VERIFIED, which is why the day
reads 28 claimed and 26 verified rather than one number twice.

### 7.2 The banner names the report's own workday

New `sheets_writer.banner_text` and `fix_banners`. Row 2 had never been
written by this tool; it now is, under the same guard the four approved header
renames use - **only where the cell still starts with the generated prefix**.
The capture instants stay in their own labelled fields, in full, because they
answer a different question from the workday.

Live result: `Assigned Tasks`, `Task Reconciliation` and `Daily Overview`
refreshed from `workday 2026-12-03` to `workday 2026-12-07`.
**`Activity & EOD` was SKIPPED, and that is the guard working**: its row 2 is
no longer a provenance banner but a formula somebody added,

```
="WORK DATE"&CHAR(10)&IFERROR(UPPER(TEXT(MAX(ARRAYFORMULA(IFERROR(DATEVALUE(A5:A),0))),"dd mmm yyyy")),"NO DATE")
```

which already derives the work date from the data rows and now reads
`WORK DATE / 07 DEC 2026`. Writing text over it would have deleted a working
formula to achieve what it already does. `Task Evidence Details` row 2
documents its own endpoint and was skipped for the same reason.

This also closes finding 5 of section 5: the unexplained 08:35:13 edit on
2026-12-08 was a person making that header dynamic.

### 7.3 A baseline is its checkpoint's, or says it is not

`collector/baseline.py` gains rule 4. A capture taken more than
`EARLY_GRACE_MINUTES` (15) before the approved morning checkpoint is
**refused** - `TooEarly` - because the baseline is written once and the
checkpoint's own run still fires later the same day. That is what the existing
`--no-freeze` flag did by hand; it is now automatic, which is the difference
between a guard and a note. A capture taken LATE is still frozen, because no
later run is coming, but it is marked `off_checkpoint`.

`collect` treats the refusal as a skip, not a failure: the snapshot is saved
and the message names the missed-trigger catch-up path. `publish` returns the
new **rc=8** when no baseline exists and the checkpoint has not passed, which
`run_checkpoint.ps1` reports to the scheduler as success - otherwise every
missed trigger would paint the job red for doing the right thing.

Downstream, `publish.labels` stops asserting "LATE ADDED" against a baseline
that is not its checkpoint's. For 2026-12-07 the 29 tasks now read
**`ADDED AFTER THE 08:34 BASELINE`** on both task tabs. The count is
unchanged; what it is measured against is stated instead of implied, and the
banner carries the same sentence in full.

**No historical evidence was edited.** `baseline_1130.json` for 2026-12-07 is
byte-for-byte as it was frozen; `drift_minutes` computes the fact on read, and
a test asserts the file is not rewritten.

### 7.4 Read back from the live sheet

| Tab | Rows | Read-back |
|---|---|---|
| Daily Overview | 7 | 7 employees, **0 UNKNOWN**, 20+13+11+7+7+5+5 = 68 |
| Assigned Tasks | 68 | 39 `CARRIED OVER`, 29 `ADDED AFTER THE 08:34 BASELINE` |
| Task Reconciliation | 68 | same split, column G |
| Activity & EOD | 100 | `WORK DATE / 07 DEC 2026` from its own formula |
| Task Evidence Details | 68 | row counts verified; row 2 untouched |

Every data row on the date-leading tabs reads `2026-12-07`. The publish's own
`verify()` agreed, and a separate batched read of the specific cells was taken
afterwards.

One caveat worth recording: the **Drive connector's exported text lagged**.
Minutes after the publish it still rendered the old banner on one tab while
already showing the new labels on another - a cache artefact, not the sheet.
The authoritative read is `spreadsheets.values`.

### 7.5 A defect this round introduced, and fixed

`GspreadSheets` defaults to the real read ledger under `LOCALAPPDATA`, so
`tests/test_sheets_read_cost.py` was spending reads in the OPERATIONAL ledger:
a full suite run left ~60 reads in the window and the next real publish
dutifully held itself back for fifty seconds. An autouse fixture now redirects
`EBAY_EOD_STATE_DIR` into `tmp_path`, and
`test_the_suite_never_writes_the_operational_ledger` asserts it. A suite that
writes operational state is the same class of mistake as a fixture BP Ref in a
live log.

The pacing itself worked exactly as designed under that contention - it logged
`66 read(s) already spent in the last 60s by this identity; holding 22.4s` and
then published cleanly - so the mechanism is proven end to end, against a
window this project had filled itself.

### 7.6 Still open

* **No company remote exists for this project.** The org is `ledsone-tech`
  (103 private repos). A code search for this project's own files
  (`run_checkpoint.ps1`, `lod/admin/tasks`) returns **0 results**, and
  `ebay_eod_validation` appears only as a path mentioned in the PH repo's
  documents. Nothing in CONTRACT.md names a remote for it. Creating one would
  be inventing a remote and would publish the workbook id and Dashboard URL,
  so both commits stay local until the owner names the repository.
* **`StartWhenAvailable: True` is unchanged** on both scheduled tasks. The
  code now makes a late trigger harmless, which is the better place for the
  guard: turning the setting off would mean a day whose trigger was missed
  gets no run at all.
* Finding 4 of section 5 - `eBay_EOD_Validation_1745` is named for a cutoff of
  17:45 and triggers at 17:55 - is cosmetic and still open.
