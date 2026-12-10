# Yarl PH EOD Validation, team-configurable

A read-only, evidence-based end-of-day (EOD) checker for PH Dashboard teams 18, 19, 20, 22 and 23
(24 people). It reads task records and each person's updates, judges what can be evidenced, and
publishes one private Google Sheet per team for the team lead.

## Start of every session

1. Read `memory/RESUME.md` (where we are, next step, blockers). Read `memory/DECISIONS.md` if you
   need the reasoning behind a choice.
2. After each finished task or milestone, update `memory/RESUME.md` and today's file in
   `memory/sessions/`. Keep them short. Rules for the folder: `memory/README.md`.

## Rules that must not be broken

- **Read-only against every database.** All queries go through `collector.sources.assert_read_only`.
  Never write to a source system.
- **Missing data is `NOT VERIFIED`, never zero.** No score, rank or PASS is issued: management has
  not approved a scoring policy.
- **A source that did not answer has no rows, and no rows is not zero rows.** If a required source
  fails, the tabs built from it are **not written at all** - not written empty, not written with a
  warning row in place of the data. The last verified reading stays on them and their note row says
  why. The rule is `collector.source_gate`; see the incident below.
- **Never commit** credentials, spreadsheet ids, staff names, snapshots or previews. These are
  git-ignored: `03_Data/mcp_snapshot_*.json`, `03_Data/mywork_links.json`,
  `03_Data/sheets_preview_*`, `config/sheets.json`. Credential files live outside the repo.
- **Do not publish to Google (`--live`) without the user's go-ahead.** Leads read those sheets.
  Dry runs are always safe.
- Report only what was verified. If something was not tested (for example against the real
  database), say so plainly.

## Commands (Windows, run from the repo root)

```
python -m pytest 06_QA/tests -q                              # all tests (1204 on 2026-11-18)
python 06_QA/verify_google_access.py --sheet-id <id>         # real Google read test, read-only
python 06_QA/verify_sheet_structure.py --sheet-id <id>       # has setupTeam18Sheet run?
python automation/google_credentials.py --check               # which Google credential is configured
python automation/google_credentials.py --authorize           # one-time browser consent (OAuth client only)
python automation/publish_to_sheets.py --all-teams --dry-run # preview sheets locally, no Google
python automation/publish_to_sheets.py --all-teams --live    # write the 5 sheets (needs go-ahead)
python automation/publish_to_sheets.py --all-teams --live --layout classic   # ROLLBACK to old format
python automation/capture_snapshot.py                        # capture data (needs DB connection script)
python automation/run_scheduled.py --dry-run                 # what the scheduled task runs, no Google write
python automation/run_live_checkpoint.py --status             # Team 18: what is configured, incl. the DB
python automation/run_live_checkpoint.py --checkpoint 0900    # Team 18 09:00 QA, DRY RUN (nothing written)
python automation/run_live_checkpoint.py --checkpoint 1500 --live   # the real 15:00 run (refuses before 15:00)
python automation/run_live_checkpoint.py --checkpoint 1500 --live --only "Today's Assignments" "Employee Task Updates" "Late Arrival Reconciliation"   # refresh today's tabs only: no run key spent, 09:00 snapshot untouched
python automation/run_live_checkpoint.py --recover-archive --checkpoint 0900 --date <d>        # replay ONLY the owed Daily Archive Index row, DRY RUN
python automation/run_live_checkpoint.py --recover-archive --checkpoint 0900 --date <d> --live # ... and write it (archive tab only; no source re-read, no tab rewritten)
python automation/run_live_checkpoint.py --recover-archive --reconstruct --checkpoint 0900 --date <d>   # same, for a run whose row was never stored: rebuilt from 09-00 Assignment QA
powershell -ExecutionPolicy Bypass -File automation\install_live_checkpoint_tasks.ps1   # register the 2 jobs
python automation/run_queue_publisher.py --status             # the 17:45 / 08:30 queue schedules
python automation/run_queue_publisher.py --checkpoint 0830    # reconcile: recover BP Refs, check delivery (read-only)
python automation/run_queue_publisher.py --checkpoint 1745 --force   # evening publish, DRY RUN
python automation/issue_task_ids.py --sheet-id <id>           # Team 18: issue a Task ID for any queue row with none (dry run)
python automation/issue_task_ids.py --team dm --sheet-id <id> # DM: validate + report only; MANUAL_ONLY, writes no cell, exit 3 if a row is owed an id
python -m collector.task_id_namespace                         # which Task ID namespace each team has, and its approval state (run from 04_Build)
python automation/repair_required_fields_formula.py --sheet-id <id>   # rewrite Required Fields/Missing so they check all 12 (dry run)
powershell -ExecutionPolicy Bypass -File automation\install_central_queue_publisher_tasks.ps1   # register the 2 queue jobs, dry-run only
powershell -ExecutionPolicy Bypass -File automation\schedule_task.ps1   # PRINTS the schedule commands only
node 06_QA/tests/gs/test_queue_validation_gs.js               # run the Apps Script validator against a fake sheet
```

## Where things are

| What | Where |
|---|---|
| Teams and people | `config/teams.json` |
| Spreadsheet ids, layout per team | `config/sheets.json` (git-ignored; template `config/sheets.example.json`) |
| Collector and rules engine | `04_Build/collector/` |
| Sheet publisher, capture, scheduled run | `automation/` |
| Tests | `06_QA/tests/` |
| Setup, scheduling, rollback | `09_Documentation/SETUP_AND_DEPLOYMENT.md` |
| Guide for team leads | `09_Documentation/LEAD_GUIDE.md` |
| Task validation menu: code, install steps, guide for Utharsika | `09_Documentation/TEAM18_QUEUE_VALIDATION.md` |
| The 15:00 zero-assignment incident: cause, fix, recovery steps | `09_Documentation/TEAM18_INCIDENT_2026-11-18_1500.md` |
| Capture SQL | `04_Build/collector/mcp_snapshot_queries.sql` |
| Original blockers (dated 2026-11-05, may be stale) | `11_Closure/BLOCKERS.md` |

## Environment facts

- Timezone Asia/Colombo. EOD deadline 15:00 on working days. The 15:30 update is the one to trust.
- Google key: path in the user environment variable `EOD_GSHEETS_CRED_FILE` (file kept outside the repo).
  It may be **either** a service-account key **or** an OAuth installed-app client
  (`client_secret_*.json`); `automation/google_credentials.py` detects which and authorises
  accordingly. An OAuth client needs one browser consent (`--authorize`); the token is stored at
  `~/.eod_secrets/gsheets_token.json`, outside the repo. Scope: `auth/spreadsheets` only.
  On this PC the OAuth consent **is done**: the token exists at `~/.eod_secrets/gsheets_token.json`
  and real Google reads work. `EOD_GSHEETS_CRED_FILE` is still **not set permanently** — set it as a
  user environment variable, or pass it per command.
- Task-database connection script: `~/.eod_secrets/omc_connection.py` (or `EOD_OMC_CRED_FILE`). It is
  **not present on the current PC**, so `capture_snapshot.py` cannot run. The Team 18 checkpoints do
  not need it: `collector.live_team18` reads the DSN from `~/.eod_secrets/team18_delivery.json`
  (override `EOD_TEAM18_DSN_FILE`) and opens the session READ ONLY.
- `EOD_GSHEETS_CRED_FILE` **is** now set as a user environment variable on this PC, so the two
  scheduled Team 18 jobs can authorise without a browser.
- Four Team 18 jobs are registered with Windows Task Scheduler, Mon-Fri. The two Central Queue
  jobs are **installed dry-run only** (their actions carry no `--live`), because live task
  publishing needs Suman's approval: `Team18_Central_Queue_Publisher_1745` (17:45, publish) and
  `Team18_Central_Queue_Publisher_0830` (08:30, reconcile + recover BP Ref write-backs). Install
  with `automation/install_central_queue_publisher_tasks.ps1`; evidence is
  `~/.eod_secrets/team18_delivery_audit.jsonl`. Details:
  `09_Documentation/TEAM18_CENTRAL_QUEUE_SCHEDULES.md`.
- **A late task never rewrites the 09:00 snapshot.** A task created at 09:27 was not missed by
  the 09:00 reading — it did not exist yet. `collector/late_arrivals.py` appends to the
  **`Late Arrival Reconciliation`** tab instead (`MISSING_AT_0900` → `DELIVERED` /
  `HELD_BY_GATE_NOT_DELIVERED` / …). Late is measured (`created_at > cutoff`), an undated post
  is never called late, a **held** late task is reported too, and the tab's own
  `Arrival ID = <work date>:LATE:<BP ref>` is the duplicate guard. The 09:00 run also sweeps
  the previous working day, because the 15:00 run is the last of the day and a 16:00 arrival
  would otherwise never be seen. Details: `09_Documentation/TEAM18_ARCHITECTURE.md` §7.
- **One definition of "required field"**: `collector.queue_validation.REQUIRED`, 12 fields. The
  sheet formula (`Required Fields` / `Missing`) is *built* from it, and the schedules check the
  same list in Python rather than trusting the cell. The three Prime-gate columns (`Objective`,
  `Objective How`, `Value £/week`) were appended to the live tab's right-hand end by
  `add_gate_columns.py` and the formula was never widened, so it checked 9 of 12: row 6 reported
  3 missing fields when 6 were empty, and row 5 read `OK` with `Value £/week` blank. Repaired on
  the live tab 2026-11-18 (rows 5-204) by `automation/repair_required_fields_formula.py`.
- **Every queue row is looked at, not just the ones with a Task ID.** `GoogleQueueReader.rows()`
  drops an id-less row, which is the shape of a row a lead just typed; that skip hid an URGENT
  task for a whole day. `QueueReader.intake_rows()` + `collector.queue_intake` now classify the
  whole tab and both passes run it first. The 08:30 pass exits 3 when any row is owed an action.
  A blank `Sync Status` is blank — only a row with all 12 fields present is promoted to
  `PENDING_SYNC`, never an `INCOMPLETE` one.
- **A filled-in field can still be wrong, and that is the expensive kind.**
  `collector.queue_validation` judges presence; `collector.queue_rules` judges
  the value. `Objective = OBJ-9` reads a confident `OK` on the tab, reaches
  `fn_task_submit`, trips MD-094 Q19, and is accepted into `person_board_post`
  and closed the same instant with `QUALITY_HOLD` - the employee never sees the
  task and nothing fails loudly. That is how BP-294275 was lost. Every rule in
  `queue_rules` is imported from `collector.task_delivery` (the live engine
  config) or asserted against its source by the tests; **nothing there is
  invented**, and no minimum length or placeholder rule is enforced for
  `Instructions`/`Deliverable`/`Acceptance Criteria` because none has been
  approved. `queue_intake` has an `INVALID` state, never promotes such a row to
  `PENDING_SYNC`, and `IntakeReport.blockers()` is the one function all three
  pre-flight call sites use. Details:
  `09_Documentation/TEAM18_QUEUE_VALIDATION.md`.
- **The Apps Script menu and the Python pre-flight must never drift.**
  `09_Documentation/team18_queue_validation.gs` gives Utharsika a
  `Task Queue` menu that validates a row before she publishes; its `QV_RULES`
  block is a mirror of `collector.queue_rules`, and
  `06_QA/tests/test_queue_rules_gs_parity.py` fails if any value differs or if a
  rule is added to one side only. Change the rule in **Python** first. The Apps
  Script **writes no cell value** - only cell backgrounds and `[VALIDATION]`
  notes, and only in the twelve mandatory columns (`qvAssertWritable_` throws
  otherwise), so `Task ID`, `BP Ref`, `Sync Status`, `Current Status` and the
  `O`/`P` formulas are out of its reach. It is **not installed on the live
  sheet**; installing it is a human act, written up in the doc above.
- **A failed login must never read as an empty team.** On 2026-11-18 at 15:00:02 the task
  database refused the `postgres` password (changed server-side some time after 09:00:02, when
  the same credential worked). The run caught it, recorded `db=UNAVAILABLE`, and carried on with
  `posts_today = []`: `write_block` clears the grid before writing, so the six assignments the
  09:00 run had verified were **deleted**, the 15:00 tab reported five employees as having no
  task in scope, and the run exited `OK` rc=0 because "OK" only ever meant "Google accepted what
  we sent". The tab's date still read 2026-11-18, so `archive_if_other_date` kept no copy.
  Now: `collector.source_gate` holds the states, `DB_DERIVED_TABS` names the three tabs at risk
  (`Today's Assignments`, `15-00 EOD Validation`, `Late Arrival Reconciliation`),
  `SheetWriter.preserve` touches one cell and clears nothing, the status is `DB_UNAVAILABLE` /
  `COLLECTION_FAILED` with **exit 4**, and `key_is_spent` means only a successful run spends its
  run key, so the recovery run needs no `--force`. A rejected password is not retried; a refused
  socket is. Recovery is still owed and needs a credential:
  `09_Documentation/TEAM18_INCIDENT_2026-11-18_1500.md`.
- **One Task ID namespace per team, and it is configuration, not a constant.**
  `collector.task_id_namespace` reads `task_id_prefix` from the team's own pilot JSON:
  Team 18 is `TMP-18-` / `AUTOMATIC` (INHERITED - the value already in
  `person_board_post`), Digital Marketing is `TMP-DM-` / `MANUAL_ONLY` (APPROVED by
  Apirame 2026-11-27, `CONTRACT.md` §1.7). **There is no default prefix**: the only one
  available to fall back on is the other team's, which is the failure the change fixed -
  `issue_task_ids.py` took its team from `team18_pilot.json` and typed `--team-id` as
  `int`, so pointed at the DM workbook it would have stamped `TMP-18-` ids on DM rows,
  and DM has no team number at all. `MANUAL_ONLY` means the issuer **writes no cell**:
  it reads, reports a malformed id (`MISSING_BP_REF`), a duplicate
  (`DUPLICATE_BP_REF`), another team's id (`FOREIGN_TEAM_REF`) and a row owed an id
  (`ID_MANUAL_REQUIRED`), and exits 3. **An id is never rewritten**, hand-typed or
  issued, and `BOT-BP-*` mirrors still fail the shape by design. The retired `DM-TSK-`
  was never issued by anything. Tests: `06_QA/tests/test_task_id_namespace.py`.
- **One idempotency key, shared by both queue schedules**: `source_ref = TEAM18-QUEUE-<TMP id>`,
  built only by `queue_reconcile.source_ref_for` and looked up in `person_board_post` by
  `task_delivery.existing_submission` **before every submission**. One post found -> recover the
  reference, submit nothing. Two -> report for a human. Lookup unavailable -> refuse to submit;
  an unknown answer is never read as "nothing exists".
- Team 18 checkpoints are registered with Windows Task Scheduler, Mon-Fri 09:00 and 15:00:
  `Team18_Assignment_QA_0900`, `Team18_EOD_Validation_1500`. Execution evidence (the thing to check,
  not the trigger's existence) is `%LOCALAPPDATA%\team18_live_checkpoint.log` plus the workbook's
  `Daily Archive Index` tab.
- **A checkpoint can fail AFTER publishing its report, and that is `PARTIAL_WRITE`, exit 5.**
  On 2026-11-19 the 09:00 run wrote and read back all four tabs, then died on a Sheets **429
  read-quota** answer inside `append_archive` - and because the ledger was saved *after* that
  call, the run left no record anywhere: `--status` showed nothing, the archive showed nothing,
  and four tabs held a complete 09:00:01 reading that nothing claimed. A 429 is a Google
  failure, not a source failure, so `source_gate` never engages. Now: the ledger entry is
  written **before** the append (`archive_pending` + the row), a transient failure there gives
  `PARTIAL_WRITE` and **exit 5** instead of a traceback, `key_is_spent` treats `PARTIAL_WRITE`
  as spent so nothing re-reads the sources, and the owed row is replayed by
  `--recover-archive`, which touches the archive tab and nothing else. The recovered row keeps
  the checkpoint's own `Generated At` and says `INDEX_RECOVERED` in its Status and Notes.
  **Never complete a late checkpoint with a full re-run:** `assignment_facts_live` counts the
  whole work date while `snapshot_at` is the cutoff, so a 10:17 re-run of the 09:00 key raises
  `New Assignments Today` for anything created after 09:00 - which is how BP-314501 (09:11)
  would have entered the 09:00 snapshot. Read budget: the quota counts **requests** per minute,
  so every column-A duplicate guard now reads one column (`col_values(1)`), `write_block` sizes
  its clear from `col_count`/`row_count` instead of a full read, and the styling pass is handed
  the blocks just written (`values_by_tab`) instead of reading them back. Tests:
  `06_QA/tests/test_archive_reliability.py`.
- Rollback to the original sheet layout: `--layout classic`, or `git checkout sheets-classic-v1`.
- Large quoted shell heredocs can fail in this environment; create big files with the file tools.
