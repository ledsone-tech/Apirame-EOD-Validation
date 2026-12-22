# Amazon EOD PostgreSQL integration — completed 2026-12-07

The integration, reconciliation, workbook refresh and tests are done. The
production credential gate is **still shut** and was not removed; the work was
completed on a separate, labelled development read path, which is what Task 1
item 5 asks for.

---

## 1. PostgreSQL connection — **PASS (development path)** / **BLOCKED (production)**

| | Production | Development |
|---|---|---|
| Purpose | scheduled + unattended runs | integration testing only |
| Credential | `~/.eod_secrets/ah_omc.json`, rotated | the file the requester supplied |
| State | **BLOCKED** — not rotated, not stored | **PASS** — used for all work below |
| Opens the scheduler? | yes, when open | **never** |

The development path is deliberately awkward to reach: `dev_dsn()` raises
unless called with `purpose="integration_testing"`, so no production code path
can wander into it. `production_path_open` stays `False` in its own state
output, and every reading it produces is tagged `DEVELOPMENT`.

### Read-only, proven rather than asserted

`ops_admin` @ `order_management_copy`, PostgreSQL 18.6, TLS.

```
transaction_read_only = on
privileges            = {"select": true, "insert": false,
                         "update": false, "delete": false}
create temp table     REFUSED: cannot execute CREATE TABLE in a read-only transaction
insert into team_eod  REFUSED: cannot execute INSERT in a read-only transaction
```

**A bug was found and fixed here.** The first reading reported
`transaction_read_only = off`: `conn.read_only = True` applies to explicit
transactions, and with `autocommit = True` there are none, so it silently did
nothing. The claim "READ ONLY session" was false as implemented. It is now set
at session level with `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`,
which autocommit honours — and the two refusals above are the proof.

The password was never printed, logged or committed. Searching the whole
project for its value returns nothing.

---

## 2. Google Sheet integration — **PASS**

Register read live, 300 rows, 15 columns unchanged, `gid=1825061518` =
`Amazon Team`. The account can read and cannot edit. The Register was not
altered.

---

## 3. Employee-wise reconciliation

All five tables read: `registry.team_eod` (12 employee-days),
`registry.team_eod_daily` (12), `registry.team_eod_source` (1),
`registry.sheet_sync_log` (10 runs), `staging_ai.v_staff_directory` (5).

`automation/reconcile_ah.py` classifies every difference to a cause rather
than reporting a bare count:

| Date | Employee | Register | Mirror | Cause | Why |
|---|---|---|---|---|---|
| 12-04 | staff 176 | 10 | 8 | LATE_MIRROR + BLOCK_RESAVED | `AH002`, `LI001` reached the Register at 12:37 today; the mirror last loaded 12-06 20:00 |
| 12-04 | staff 27 | 8 | 8 | BLOCK_RESAVED | — |
| 12-04 | staff 30 | 11 | 11 | BLOCK_RESAVED | — |
| 12-03 | staff 176 · staff 27 · staff 30 | 17 · 9 · 12 | 17 · 9 · 12 | BLOCK_RESAVED | — |
| 12-02 | staff 176 · staff 27 · staff 30 | 17 · 7 · 16 | 17 · 7 · 16 | BLOCK_RESAVED | — |
| 12-01 | staff 176 · staff 27 · staff 30 | 23 · 6 · 12 | 23 · 6 · 12 | BLOCK_RESAVED | — |

**Cause tally: `LATE_MIRROR` 1, `BLOCK_RESAVED` 12, `SYNC_ERROR` 0.**

### Genuine synchronisation errors: **0**

The first run reported **2**, and both were my own bugs. Reporting them would
have sent somebody chasing a problem that does not exist:

1. **The mirror uses a third status vocabulary.** Firestore writes `progress`,
   the Register displays `In progress`, PostgreSQL stores **`processing`**
   (`status_raw = 'In progress'`). The missing map entry turned two correct
   rows into mismatches. Verified against the live distinct values: `done` 276,
   `pending` 4, `processing` 3.
2. **`BLOCK_RESAVED` is not `HISTORICAL_EDIT`.** `Last saved` moves for a whole
   person-day block on every push, so a value later than the work date proves a
   re-push, not an edit. Only a changed **block hash** proves content changed.
   All 12 blocks show a later `Last saved`, which fits the mirror's own record
   of the Register — `"Amazon team EOD (new sheet from 4 Dec 2026)"`, added
   2026-12-04 — so earlier dates were back-filled into a new sheet. Calling
   that twelve historical edits would have been an invented finding.

### Evidence references and freshness

Evidence survives both hops: the Apps Script writes
`Image N: https://drive.google.com/…` into `Remarks / Links`, which lands in
`registry.team_eod.reference`. Per-employee counts are in the JSON
(`register_evidence_rows` vs `mirror_evidence_refs`).

`registry.sheet_sync_log` / `TEAM_EOD_AMAZON`: **twice daily, 16:00 and 20:00,
every run `ok`**; `rows_last = 283`; last sync 2026-12-06 20:00. Worst-case
mirror staleness is therefore ~17 hours, and the mirror cannot see today.

### Two mirror columns that promise more than they hold

`registry.team_eod_daily` has `leave_noted` and `blocked`. Both are **empty
for every Amazon row** — `leave_noted = False` on all 12, `blocked = 0` on all
12. The Register has no leave column to feed the first, and no `blocked` status
exists anywhere in the source. So PostgreSQL does **not** close the leave gap,
and the tabs still report leave as NOT VERIFIED.

`account` remains NULL on all 283 mirror rows, which is why the Register — not
the database — is authoritative for content in this mode.

---

## 4. Workbook refresh — **PASS, after a bug the read-back caught**

[Amazon Team (AH) — EOD Validation 2026-12-07](https://docs.google.com/spreadsheets/d/12s8T4Buk5tlFwIhRD4LUjZCFceEn103fiHbIhY5YUrM/edit)

Read back after refresh:

```
01 DAILY TASK DETAILS      29 data rows x 25 cols  frozen=1
02 CENTRAL TASK QUEUE       1 data rows x 18 cols  frozen=1
03 EOD VALIDATION           5 data rows x 28 cols  frozen=1
```

**The first refresh was wrong and the read-back is what found it.** TAB 01 held
**39** rows and TAB 03 duplicated all five employees, because
`values:batchUpdate` only overwrites the cells it is given — a shorter refresh
left the previous run's tail in place. The refresh now clears the stale ranges
first with `values:batchClear`, which removes **values only**: formatting,
frozen headers, filters and column sizing are untouched, confirmed by the
read-back above.

TAB 03 reconciliation, as published:

```
staff 27  SOURCE 8  = SHEET 8  | MIRROR 8 row(s)
staff 30   SOURCE 11 = SHEET 11 | MIRROR 11 row(s)
staff 37   SOURCE 0  = SHEET 0  | MIRROR loaded this date but holds no row for them
staff 164  SOURCE 0  = SHEET 0  | MIRROR loaded this date but holds no row for them
staff 176   SOURCE 10 = SHEET 10 | MIRROR 8 row(s)
```

All five roster members appear, including the two who filed nothing. No
submission timestamp, score or PASS decision is present anywhere — those cells
carry NOT VERIFIED with the reason.

---

## 5. Tests — **72 passed, 1 skipped**

`python -m pytest 06_QA/ -q`

The skip is deliberate: the test that pins the *blocked* mirror case skips
while the capture carries a live reading.

**Three tests failed first, and all three were the tests' fault, not the
code's** — corrected rather than worked around:

* `test_publisher_refresh_is_values_only` forbade the word `clear` outright.
  That premise was wrong: `values:batchClear` is what *prevents* stale rows and
  touches no formatting. It now forbids the calls that would really destroy the
  design — `deleteSheet`, `deleteDimension`, `repeatCell`,
  `updateSheetProperties`, `clearFormat` — and requires `values:batchClear`.
* `test_the_mirror_is_not_verified_while_the_pg_gate_is_shut` keyed its skip on
  the production gate; it now keys on whether the capture actually has a
  reading.
* `test_missing_rows_with_an_older_mirror_are_late_not_an_error` asserted an
  exact cause list where two causes legitimately apply.

New tests pin every bug found today: the `processing` mapping, re-push versus
real edit, the stale-row clear, the session-level read-only setting, and that
the development path never opens production.

---

## 6. Scheduler readiness — prepared, **not activated**

```
task        : Team18_Daily_0900_Validation   state=Ready
actions     : 1      (the PH one, unchanged)
last run    : 12/07/2026 09:00:30  result 0
next run    : 12/08/2026 09:00:30
```

**Still one action after all of today's work.** `install_ah_0900_action.ps1`
prints the plan and refuses to act; it now names `run_ah_sheetpg.py` as the
phase to schedule, with the rule that a scheduled run must use the
**production** PostgreSQL path — never `--allow-dev-pg`.

---

## 7. Remaining security risks

1. **OPEN — `ops_admin` password exposed and not rotated.** Printed to a
   console on 2026-12-07 by a mask pattern that expected `key: value` where
   the file uses `key - value`. Anyone who saw that output can read this
   database. The credential grants SELECT across ~45 schemas, so the exposure
   is far wider than the EOD tables. **Rotate it.**
2. **OPEN — the credential still sits in plaintext in `Downloads`.** Readable
   by anything the user runs. Move it to `~/.eod_secrets/ah_omc.json` and
   delete the original.
3. The development path keeps working after rotation only if the new secret is
   put in the proper location — by design, since the gate recognises the
   exposed string by fingerprint.

The risk text travels with every reading and is printed on every run, so it
cannot be quietly forgotten.

---

## 8. Production deployment blockers

| # | Blocker | State | Owner |
|---|---|---|---|
| 1 | Rotate `ops_admin`; store at `~/.eod_secrets/ah_omc.json`; delete the Downloads copy | **OPEN** | DB administrator |
| 2 | Re-confirm SELECT-only after rotation | pending #1 | DB administrator |
| 3 | B-15: widen `sheetSkipTypes`, or accept the measured 7.4% blind spot in writing | **OPEN** | management |
| 4 | OPERATIONAL: `approved_by` / `approved_at` are both null in `config/ah_morning_run.json` | **SHUT** | operations owner |
| 5 | DEPLOYMENT: authorise adding an action to a task five teams depend on | **NOT REQUESTED** | scheduler owner |
| 6 | Export the task XML as a rollback before any change | not done | whoever makes #5 |
| 7 | Add the AH phase **last**, behind a `cscript` hidden wrapper (a console action dies `0xC000013A`) | pending #5 | pending #5 |
| 8 | Confirm installation in Task Scheduler **and** a real refresh with its exit code | pending #7 | pending #7 |

Items 1 and 4 are the only ones blocking a *scheduled* run. Everything that
could be completed safely without them is complete.

### Commands

```bash
# full integration dry run, development PostgreSQL path
python automation/run_ah_sheetpg.py --work-date 2026-12-04 --allow-dev-pg \
    --workbook 12s8T4Buk5tlFwIhRD4LUjZCFceEn103fiHbIhY5YUrM

# employee-wise reconciliation
python automation/reconcile_ah.py

# manual one-off workbook refresh
python automation/publish_ah_workbook.py --source "sheet+postgres" \
    --refresh 12s8T4Buk5tlFwIhRD4LUjZCFceEn103fiHbIhY5YUrM

# both credential paths (prints no secret)
python automation/pg_credential_gate.py

# tests
python -m pytest 06_QA/ -q
```
