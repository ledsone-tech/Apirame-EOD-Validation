# CONTRACT.md — Amazon Team (AH) EOD validation pilot

What this tool promises, what it reads, what it writes, and what it refuses.
Version 0.1, 2026-12-07. **Read-only pilot. Not approved for production.**

> ### Correction, same day — the input named below is not the origin
> The Amazon Team's EOD data is written by the **Amazon Team EOD Review
> System** (`amazonaitool6-sketch.github.io/Amazon-Team-EOD-Review-System/`)
> into **Firestore**, project `<firestore-project, in the git-ignored config>`, collection `eod_tasks`. The
> Google Sheet in §2 is a **downstream copy, filtered by configuration**: the
> task types `Note` and `Team Related Tasks` are dropped from it for everybody
> on every date, and so are leave records, task priority, the stable per-task
> id and the server write timestamp.
> **Everything this contract promises still holds** — the builder is read-only
> and issues no PASS — but TAB 01 is **not a complete record of AH work** while
> it reads the sheet. Read `02_Discovery/PHASE_A2_WEBSITE_FINDINGS.md` before
> extending it, and `11_Closure/BLOCKERS_B13_B19.md` before scheduling it.
> Version 0.2 should read Firestore first and use the sheet only to reconcile.

---

## 1. Scope

Three reporting structures for the Amazon Team (AH), built from sources that
already exist:

| Tab | Purpose | State |
|---|---|---|
| TAB 01 — Daily Task Details | the tasks the AH register actually holds, per employee per date | **populated, read-only** |
| TAB 02 — Central Task Queue | where an authorised AH Team Lead would create tasks | **template only, 0 rows, four gates shut** |
| TAB 03 — EOD Validation | whether each employee filed an EOD for the date and what can be evidenced about it | **populated, read-only, no PASS issued** |

Out of scope for this version: publishing tasks, installing triggers, writing
to Google, writing to any database, opening evidence links, and any scoring.

---

## 2. Inputs

| Input | Source | Owner | Read how |
|---|---|---|---|
| AH task rows | Google Sheet **“EOD Register”** `13kLuSB…`, tab `Amazon Team`, 15 columns | staff 27 (AH Team Lead) | gspread via `Peries…/automation/google_credentials.py`, OAuth token, `auth/spreadsheets` scope, workbook not editable by us. Snapshot → `03_Data/ah_register_snapshot_<stamp>.json` |
| DB mirror of the same rows | `registry.team_eod`, `registry.team_eod_daily` (`order_management_copy`) | loader job `TEAM_EOD_AMAZON`, `added_by = tharsika` | read-only `SELECT` through the Postgres MCP (user `mcp_dbhub`) |
| Loader health | `registry.sheet_sync_log WHERE sheet = 'TEAM_EOD_AMAZON'` | as above | read-only `SELECT` |
| Roster / identity | `staging_ai.v_staff_directory` (dept `Amazon`), `management_aios.staff_dashboard_records` | company registries | read-only `SELECT` |
| Leave | `registry.staff_leave` | HR | read-only `SELECT` |
| EOD deadline | `staging_ai.engine_config.eod_deadline_sl` + `eod_deadline_departments` | management (MD-064) | read-only `SELECT` |
| Delivery rail state | `staging_ai.ph_sheet_link`, `staging_ai.mywork_sheet_state`, `staging_ai.person_board_post` | AIOS | read-only `SELECT`, inspection only |

All database facts are captured once into `03_Data/evidence_pack_<date>.json`,
each with its source query and capture time. **The builder holds no database
connection and no credential.**

---

## 3. Outputs

Written to `03_Data/` only (git-ignored):

* `AH_EOD_Workbook_<work-date>.xlsx` — the three tabs
* `tab01_daily_task_details.csv`, `tab02_central_task_queue.csv`,
  `tab03_eod_validation.csv`
* the two input snapshots

Nothing is written to Google, to any database, or to any employee's sheet.

---

## 4. Guarantees

1. **Read-only.** `automation/build_ah_workbook.py` contains no `update`,
   `append_row`, `create`, `clear` or `--live`. The only Google call in the
   whole pilot is the snapshot read, and it runs against a workbook this
   account cannot edit.
2. **Missing data is `NOT VERIFIED`, never zero and never inferred.** Every
   `NOT VERIFIED` cell carries its reason in the same cell.
3. **No PASS, FAIL, score or rank.** No management-approved AH verification or
   scoring rule exists, so `Verified Completed`, `Evidence Verified`,
   `On-Time / Late`, `Verification Status` and `Validation Result` stay
   NOT VERIFIED. **A green toggle is a claim, reported as `Claimed Completed`.**
4. **A shifted source column stops the build.** The builder refuses to run if
   the register's 15 column headers are not the verified set, rather than
   mis-reporting every row.
5. **The two task namespaces cannot collide.** A register row is keyed
   `(work_date, person_id, task_id, line_no)`; a Central Queue task would be
   keyed `TMP-AH-####` with `source_ref = AH-QUEUE-<Task ID>`. So a
   Dashboard-originated task can never be read as a queue-originated one.
6. **Nothing is published.** TAB 02 carries zero task rows and says in its own
   note row which four gates are shut.
7. **No staff name, employee id, email or spreadsheet id is committed.**
   `03_Data/` is git-ignored; no repository was initialised.

---

## 5. Refusals

The tool stops, with a reason, rather than guess, when:

| Condition | Behaviour |
|---|---|
| the register's columns are not the verified 15 | `BLOCKED`, exit non-zero, nothing written |
| a snapshot or evidence pack is missing | `BLOCKED: no file matching 03_Data/<pattern>` |
| a field has no authorised source | the cell reads `NOT VERIFIED - <reason>` |
| the day is not yet closed and a person has no rows | `NOT VERIFIED - no register row yet; the 15:00 deadline has not passed` — never `NO` |
| a person has no rows but holds approved full-day leave | `NOT VERIFIED - no register row; approved full-day leave` — never a failure |
| the mirror has not read the date | the reconciliation cell reads `MIRROR BEHIND` |

---

## 6. Business values (D7)

No business value is hard-coded in the builder. The deadline is read from the
database at capture time; the status vocabulary and timezone offset are declared
in `03_Data/evidence_pack_*.json` → `status_vocabulary`, marked *observed, not
approved*.

**Nine keys must exist in BLOS before any scheduled run**, listed at the end of
`02_Discovery/SOURCE_TO_FIELD_MAPPING.md`. Three of them have **no value at
all** today: the AH register filing deadline, the AH PASS/FAIL rule and the AH
priority ladder. This pilot invents none of them.

---

## 7. Capabilities reused, and their owners

| Capability | Where | Owner | Changed? |
|---|---|---|---|
| Team profile / registration pattern | `Peries…/config/*_pilot.json` | Yarl PH EOD project | no — one new file added |
| Task ID namespace guard | `collector.task_id_namespace` | same | no |
| Publisher authorisation | `collector.task_queue`, `collector.publisher_registry` | same | no |
| Publish identity isolation | `collector.publish_profile` | same | no — AH is **not** registered |
| Queue required-field definition | `collector.queue_validation.REQUIRED` (12 fields) | same | no |
| Google credential helper | `Peries…/automation/google_credentials.py` | same | no |
| Read-only access discipline | `Peries…/06_QA/verify_google_access.py` | same | pattern copied, file untouched |
| Sheet→DB loader | `TEAM_EOD_AMAZON`, off this PC | `tharsika` (unconfirmed) | no — consumed read-only |
| My Work delivery rail | `person_board_post` → `person_sheet_position` | AIOS | no — inspected only |

---

## 8. Known limits of this version

* Carry-over cannot be computed — no assignment source, and the register's
  `Task ID` is a daily counter (BLOCKERS B-03).
* Lateness cannot be computed — `Last saved` is overwritten by later edits
  (B-05).
* The account/marketplace dimension exists only in the sheet; the DB mirror
  never populates it.
* `Blocked` is always 0 because AH has never used that status value.
* No automated regression test exists yet (S4 gap).
* The loader's owner, schedule and failure behaviour are unknown (B-12).
