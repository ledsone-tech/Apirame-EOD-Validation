# Central Task Queue → Employee My Work Sheet: live delivery

**Branch:** `feature/team18-live-task-delivery`
**Worktree:** `C:\Users\LED 222\team18-live-delivery` (the main checkout and the
other session's branch were not touched)
**Date:** 2026-11-16 · **Tests:** 788 passing, 11 skipped

---

## 1. VERIFIED WORKING

Each of these was run and its output read back.

| What | Evidence |
|---|---|
| The pathway is traced | `fn_task_submit` → `person_board_post` → 12 gate triggers → `task_gate_log` → `fn_job_person_sheet_feed_v2` (`PERSON_SHEET_FEED`, ~40 min) → Supabase feed → IMPORTDATA. Documented in `TEAM18_DELIVERY_PATHWAY.md`. |
| Gate rules confirmed against the live database | MD-067 Q1 ≥80 chars, Q2 value/time/NOT_MEASURED, Q3 <3 people/day; MD-094 Q19 objective + 20 chars, Q20 held senders. `two_objectives_gate = HOLD`. |
| The queue reader finds pending work | 32 tests. Reads PENDING_SYNC only, ignores SYNCED/SYNC_FAILED/SUPERSEDED/blank. |
| Columns are found by title | A banner row added above the header does not shift a field; reordered columns still read correctly; a missing `Task ID` header stops the read rather than guessing. |
| The writer targets stable TMP ids | The row is re-read at write time. Reversing the sheet between read and write still writes to the right row. A missing id and an ambiguous id each write **nothing**. |
| Exactly two cells are written | `BP Ref` and `Sync Status` on one row. Nothing else on the sheet is touched. |
| Sheet fields fold into gate fields | Instructions + Deliverable + Acceptance become `detail` (so Q1 has ≥80 chars and nothing is lost). P0→URGENT, P1–P3→TASK, since P0–P3 does not exist in production. |
| A held task is not a delivery | `QUALITY_HOLD` → `FAILED`, written back as `SYNC_FAILED` with the BP reference kept, not lost. |
| Only a sheet read counts as delivered | `SHEET_VISIBLE` is reachable only via `verify_sheet_visible`; a saved-but-unseen task stays `FEED_PUBLISHED`. |
| A broken employee feed is never a delivery failure | `FEED_PUBLISHED` with "source fault, not a failed delivery". |
| Single-instance locking | A second pass exits without reading, submitting or writing. A lock left by a crashed pass is reclaimed after 30 minutes and the reclaim is audited. |
| Retry with backoff | A transient read failure retries then succeeds; a persistent one gives up and reports; **a configuration error is never retried** (it will not fix itself). |
| Audit log | Append-only JSONL, one line per task and per pass. A log that cannot be written never stops a delivery. |
| Nothing was written | `person_board_post` has **0** rows with `source_ref LIKE 'TEAM18-QUEUE%'`. No scheduled task registered. No employee sheet touched. |

---

## 2. DEVELOPED BUT NOT ACTIVATED

| Component | State |
|---|---|
| `GoogleQueueReader` | Real gspread read/write implemented. Cannot run: no credential. |
| `PostgresBoardWriter` | Real `fn_task_submit` call and verification read implemented. Refuses to construct without `approved_by` **and** `enable_writes=True`. |
| `automation/delivery_worker.py` | Full worker: lock, backoff, audit, idempotency, recovery, dry-run, status. |
| `automation/schedule_delivery_worker.ps1` | Prints the registration commands. Registers nothing. |
| `config/team18_delivery.example.json` | Template. The real file belongs at `~/.eod_secrets/`, outside git. |

### The three switches

Nothing is written unless **all three** agree:

1. `~/.eod_secrets/team18_delivery.json` → `"enabled": true`
2. that file → `"approved_by"` names whoever authorised production writes
3. the command line carries `--live`

One stray flag, config edit or environment variable is deliberately not enough
to start posting tasks to real people.

### One deliberate exception to the read-only rule, stated plainly

`collector.sources.assert_read_only` only checks that a statement *starts*
with SELECT or WITH. `SELECT staging_ai.fn_task_submit(...)` passes it
untouched even though the function inserts a row — **the guard cannot help
here.** So `PostgresBoardWriter` carries its own gate: the submit statement is
a fixed whitelisted constant, it is the only write the class may run, and
every read still goes through `assert_read_only`.

---

## 3. A gap this work closed

The queue sheet had no **Objective**, **Objective How** or **Value £/week**
columns. Without them every task published from it would have been accepted
into `person_board_post`, immediately closed with `QUALITY_HOLD (MD-094) Q19`,
and would never have reached the employee — **which looks like success and is
not.** The three columns are now in the workbook, in the required-field
formula, and the Objective column has a dropdown. A test proves an empty
Objective stops the row *before* submission.

---

## 4. NEEDS SUMAN'S APPROVAL

| # | Blocker | Blocks |
|---|---|---|
| 1 | **A confirmed publisher.** All three are refused: Utharsika has no B-07 sign-off, Sathees is a name-near candidate (Satheesvaran 153), MD has no staff record at all. | every submission |
| 2 | **Approval to write production** `person_board_post` via `fn_task_submit`, with an agreed `p_bot` (`TEAM18_QUEUE` proposed) so rows are attributable. | every submission |
| 3 | **One named employee** to receive the first test task. Jathisha (325) suggested: healthy feed, fewest open tasks. **Not Abinayaa** — her feed reads `Loading...`, so delivery could not be confirmed. | the end-to-end proof |
| 4 | **Q5**, whether P0–P3 may be folded onto URGENT/TASK as this does. | the priority mapping |

Not Suman's, but still required: **a Google Sheets credential.**
`EOD_GSHEETS_CRED_FILE` is unset and no OAuth token exists, so the queue
cannot be read at all. `gspread` and `google_auth_oauthlib` are installed and
`automation/google_credentials.py` handles both credential kinds.

---

## 5. Exact production activation steps

```
# 1. Credential (one browser consent for an OAuth client)
setx EOD_GSHEETS_CRED_FILE "<path outside the repo>"
python automation/google_credentials.py --check
python automation/google_credentials.py --authorize

# 2. Config, outside git
copy config\team18_delivery.example.json %USERPROFILE%\.eod_secrets\team18_delivery.json
#   fill in spreadsheet_id and dsn; leave enabled false and approved_by null

# 3. Confirm the position
python automation/delivery_worker.py --status        # expect blockers listed

# 4. Dry pass against the real queue (reads only)
python automation/delivery_worker.py --once

# 5. Register it as a DRY RUN and watch a day
powershell -ExecutionPolicy Bypass -File automation\schedule_delivery_worker.ps1
Get-Content %USERPROFILE%\.eod_secrets\team18_delivery_audit.jsonl -Tail 20

# 6. ONLY after approvals 1 and 2:
#    set enabled true and approved_by in the config
#    record the publisher approval in config/team18_pilot.json
#    re-register the job with --live

# 7. Prove it once, deliberately
#    publish one task to Jathisha, wait for PERSON_SHEET_FEED (~40 min),
#    read her sheet, confirm SHEET_VISIBLE, then record it here.
```

To stop deliveries fast without losing the schedule: set `"enabled": false`.

---

## 6. Has a real test task reached an employee's My Work Sheet?

**No.** No task has been submitted. `person_board_post` holds **0** rows with
`source_ref LIKE 'TEAM18-QUEUE%'`.

Every state below `SHEET_VISIBLE` has been proven against a fake gate and a
fake feed, including a clean task delivered end to end. **That is a mock
result and is not evidence of live delivery.** Live delivery stays unverified
until step 7 above is run with approval and the employee's own sheet is read
back.

---

## 7. Remaining limitations

| Limitation | Detail |
|---|---|
| Duplicate risk on a crash | A crash between submitting and writing the BP reference back leaves the row `PENDING_SYNC`, so the next pass retries and `fn_task_submit` would create a second task. Safe direction, but it can duplicate. Every submission carries `source_ref = TEAM18-QUEUE-<TMP id>`, so a duplicate is findable with one query. A true fix needs an idempotency key the function does not currently accept. |
| `SYNC_FAILED` needs a human | The worker marks and moves on; it never retries a gate-held task, because the fix is editorial. |
| Priority mapping is unapproved | P0→URGENT, P1–P3→TASK is documented, not sanctioned (Q5). |
| `due_on` is a date | The sheet's Deadline carries a time; `person_board_post.due_on` cannot hold it (finding I-03). |
| £ amounts are scrubbed | `fn_staff_text_money_scrub` rewrites text containing `£`, so a task quoting money will not reach the employee verbatim. |
| Q20 can stop us silently | A sender whose tasks staff do not finish is auto-held. If Team 18 tasks go unfinished, `TEAM18_QUEUE` will be held and deliveries stop. Watch `task_objective_map`. |
| Band caps | `sheet_band_cap_*` = 10 per colour. A saved, open, correctly routed task can still not appear if its band is full. Absence means "not yet", never "failed". |
