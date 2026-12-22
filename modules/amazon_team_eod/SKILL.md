# SKILL.md — Amazon Team (AH) EOD validation pilot

For a fresh session with no prior context. Read this and `CONTRACT.md` and you
can run, extend or audit the pilot without asking anybody.

---

## What this is

A **read-only** builder that turns the Amazon Team's own EOD register into three
reporting tabs for the AH Team Lead: Daily Task Details, Central Task Queue
(template only) and EOD Validation. It is the Amazon arm of the existing
*Yarl PH EOD Validation, team-configurable* system at
`C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable` — that engine is the
tool being extended; nothing in it was rewritten.

“AH” is the Amazon team's own label (`Amazon Team (AH)` in its sheet) and the
department label in the staff registry is `Amazon`. It is **not** a PH
allocation team and has no PH team id.

---

## Run it

```
cd "C:\Users\LED 222\Amazon_Team_EOD_Validation"
python automation/build_ah_workbook.py --work-date 2026-12-07
```

Optional: `--also-date 2026-12-04` (default) builds a second, fully-synced date
alongside the open one, so the tabs show a closed day as well. Pass
`--also-date ""` for one date only.

Outputs land in `03_Data/`: one `.xlsx` with the three tabs, three `.csv`
files. The run prints what it read and ends with the line *“nothing was written
to Google, to any database, or to any employee's sheet.”*

There is no `--live`. Publishing these tabs to Google is a separate step and
needs its own authorisation.

---

## The 09:00 automation (built 2026-12-07, NOT enabled)

```
python automation/firestore_reader.py                      # which credential, and the IAM action if none
python automation/run_ah_0900.py                           # dry run: gates + previous working day
python automation/run_ah_0900.py --workbook <id>           # + check the target workbook, read-only
python automation/run_ah_0900.py --from-capture <file>     # replay a snapshot (test path, refuses --live)
python automation/run_ah_0900.py --workbook <id> --live     # the real refresh; refuses unless every gate is open
python automation/publish_ah_workbook.py --refresh <id>     # values-only refresh of our own workbook
powershell -File automation/install_ah_0900_action.ps1      # PRINTS the deployment plan, registers nothing
python -m pytest 06_QA/test_ah_automation.py -q             # 28 regression tests
```

Three independent gates, each with its own exit code: **ACCESS** (3) a read-only
Firestore service account — `~/.eod_secrets/ah_firestore_reader.json`, absent
today; **OPERATIONAL** (4) `approved_by` + `approved_at` in
`config/ah_morning_run.json`, both null today; **TARGET** (5) the workbook's tab
titles must be exactly the three we produce, so the refresh cannot be aimed at
the register or a My Work sheet.

`automation/firestore_reader.py` accepts **no password** — there is no
email/password code path in it, by design, and a test asserts that. Role
required: `roles/datastore.viewer`; scope: `auth/datastore` only.

Revision detection (B-20): every day document's server `_updateTime` is kept in
`03_Data/ah_revision_ledger.json`, and any date whose stamp moved is reported
and appended to `03_Data/ah_revision_audit.jsonl`. Captures are never
overwritten, so any published figure traces back to the snapshot it came from.

---

## Refresh the two inputs

The builder reads snapshots, not live systems, so refreshing is two steps.

**1. The register snapshot (Google, read-only).** The read script lives in the
session scratchpad; re-create it as needed — it is 20 lines:

```python
import json, sys
from pathlib import Path
sys.path.insert(0, r"C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable\automation")
import google_credentials as gcred
client = gcred.authorize(gcred.credential_path())
book = client.open_by_key("13kLuSBpwT9z1SkhX0m99CwwT357vSzNkvQCki-6qNHk")
out = {"title": book.title, "tabs": [], "values": {}}
for ws in book.worksheets():
    out["tabs"].append(ws.title)
    out["values"][ws.title] = ws.get_all_values()
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
```

Save its stdout as `03_Data/ah_register_snapshot_<YYYY-MM-DDTHHMM>.json`. Run
it with plain `python` (not `python -I`) — `gspread` is in user site-packages.
`python "…/Peries…/automation/google_credentials.py" --check` tells you whether
the credential and token are in place; the OAuth consent is already done on
this PC, so no browser opens.

**2. The evidence pack (database, read-only).** `03_Data/evidence_pack_<date>.json`
holds the database facts, each with its source query. Refresh it by re-running
those `SELECT`s read-only and editing the file. The queries that matter:

```sql
-- the registered source and its sync state
SELECT * FROM registry.team_eod_source WHERE team = 'Amazon';
SELECT run_at, rows_loaded, status FROM registry.sheet_sync_log
 WHERE sheet = 'TEAM_EOD_AMAZON' ORDER BY run_at DESC;

-- the mirror, and what it drops
SELECT work_date, person_name, staff_id, employee_id, tasks, done,
       processing, pending, blocked, no_status, leave_noted
  FROM registry.team_eod_daily WHERE team = 'Amazon' ORDER BY work_date DESC;
SELECT count(*), count(account), count(remarks), count(details),
       count(reference) FROM registry.team_eod WHERE team = 'Amazon';

-- roster and identity (two registries that must agree)
SELECT * FROM staging_ai.v_staff_directory WHERE department = 'Amazon';
SELECT id, name, staff_code, email, delete_status
  FROM management_aios.staff_dashboard_records WHERE id IN (27,30,37,164,176);

-- leave for the work date
SELECT staff_id, leave_type, leave_amount, status FROM registry.staff_leave
 WHERE staff_id IN (27,30,37,164,176)
   AND leave_start_date <= DATE '<work-date>'
   AND leave_end_date   >= DATE '<work-date>';

-- the deadline, and that Amazon is in scope for it
SELECT config_key, config_value, note FROM staging_ai.engine_config
 WHERE config_key IN ('eod_deadline_sl','eod_deadline_departments');

-- the delivery rail (inspection only)
SELECT * FROM staging_ai.mywork_sheet_state WHERE staff_id IN (27,30,37,164,176);
```

Everything is `SELECT`. **Never write to any of these.**

---

## The five things to know before you change anything

0. **The Google Sheet is not the source — read this first.** The team files
   its EOD into the *Amazon Team EOD Review System*
   (`amazonaitool6-sketch.github.io/Amazon-Team-EOD-Review-System/`), a static
   GitHub Pages app whose database is **Firestore**, project
   `<firestore-project, in the git-ignored config>`, collection `eod_tasks`. The sheet is a copy made by an
   Apps Script web app, and `settings_app.sheetSkipTypes` **drops the task
   types `Note` and `Team Related Tasks` from it entirely**, along with leave,
   priority, the stable per-task id and the server timestamp. Proof, the full
   field map and the integration plan:
   `02_Discovery/PHASE_A2_WEBSITE_FINDINGS.md`. A read needs a Firestore
   credential that **does not exist yet** (`BLOCKERS_B13_B19.md` B-13).
1. **The mirror lags the sheet.** `registry.team_eod` is loaded by a job that
   runs off this PC (observed 16:00, and 20:00 since 2026-12-04). Today's rows
   are in the sheet hours before they reach the database. Read the sheet for the
   open day; use the mirror to reconcile. The reconciliation column says
   `MIRROR BEHIND` when they disagree for that reason.
2. **`Task ID` is not unique and is not a task identity.** It is a per-person,
   per-day, per-category counter — `AH001` belongs to two people on the same
   day, and the same id means different work on different days. Key on
   `(work_date, person_id, task_id, line_no)`. Never treat id reuse as
   carry-over.
3. **The account/marketplace dimension lives only in the sheet.**
   `registry.team_eod.account` is NULL on every Amazon row. A DB-only reader
   loses it.
4. **`Last saved` is not a filing time** — later edits overwrite it, so rows
   from 2026-12-04 can read `2026-12-07`. No lateness verdict can come from it.
5. **Missing data is `NOT VERIFIED`, never zero.** And no PASS is issued
   anywhere: no approved AH scoring rule exists. If you are tempted to write
   one, read `11_Closure/BLOCKERS.md` B-09 first.

---

## What you must not do without a separate, written authorisation

* publish any task, issue any Task ID, or call `fn_task_submit`
* register AH in `collector.publish_profile` (B-08)
* install any scheduled task or trigger (B-12 — the loader is an unknown
  dependency; a silent loader failure would look like an empty EOD day)
* create or modify any Google sheet, including the AH register
* write anything to an employee's My Work sheet
* commit `03_Data/`, or any document naming staff or spreadsheet ids, to a
  company-readable repository (B-11)

---

## Where everything is

| What | Where |
|---|---|
| Architecture and data-source findings | `02_Discovery/PHASE_A_FINDINGS.md` |
| Every column's source, or why it has none | `02_Discovery/SOURCE_TO_FIELD_MAPPING.md` |
| The pilot's own test results | `05_Validation/PILOT_TEST_RESULTS_2026-12-07.md` |
| Blockers, each with what unblocks it | `11_Closure/BLOCKERS.md` |
| Promises and refusals | `CONTRACT.md` |
| D1–D7 / S1–S7 state | `01_Requirements/DEVELOPER_STANDARD_STATUS.md` |
| The builder | `automation/build_ah_workbook.py` |
| AH team profile for the PH engine | `Peries-EOD-Validation-Team-Configurable/config/ah_pilot.json` |
| The engine being extended | `Peries-EOD-Validation-Team-Configurable/CLAUDE.md`, `CONTRACT.md`, `SKILL.md` |
