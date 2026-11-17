# Yarl PH EOD Validation System — team-configurable

Evidence-based end-of-day validation for a Yarl PH team. The system reads
task records, employee claims, listing changes and live listing state
**read-only**, classifies what can actually be evidenced, and publishes a web
dashboard with full provenance.

**Scope:** any team listed in `config/teams.json` (PH Dashboard team ids 18,
19, 20, 22, 23 — 23 people). It began as a pilot for one team (id 18), which is
still the default when no team is chosen. Timezone Asia/Colombo. EOD deadline
15:00 on working days.

> This clone was adapted so that the team, its people and its lead come from
> configuration instead of code. See "Teams" below. Apirame's original
> repository is unchanged.

---

## Mini-AIOS folder structure

| Folder | Contents |
|---|---|
| `01_Requirements/` | Approved technical workflow plan, handover, workflow v1.1 |
| `02_Discovery/` | Phase-1 discovery findings and the source register |
| `config/` | `teams.json`: every team, its lead and members |
| `03_Data/` | Collected datasets and the PH Dashboard slice |
| `04_Build/` | `collector/` (Python engine) and `webapp/` (Next.js dashboard; **empty in this clone**, see below) |
| `05_Validation/` | Reconciliation records per run |
| `06_QA/` | Test suite, QA runner, QA/error register |
| `07_Evidence/` | Evidence packs supporting each finding |
| `08_Prompts/` | Prompts used for important execution |
| `09_Documentation/` | Data contract, integrations, setup and deployment |
| `10_Capability/` | Reusable capability notes for the parent AIOS |
| `11_Closure/` | Blockers and handover |
| `automation/` | Scheduled daily run (written, not registered) |

---

## Quick start

```bash
# 0. Once: pip install psycopg2-binary pytest tzdata
#    and put your read-only database credential files outside the repo
#    (see 09_Documentation/SETUP_AND_DEPLOYMENT.md, "Credentials").

# 1. Collect and validate one team (read-only; writes
#    03_Data/dataset_t<team>_<date>.json)
cd 04_Build
python -m collector.extract                 # default team, today, Asia/Colombo
python -m collector.extract --team 19       # any team in config/teams.json
python -m collector.extract --team 19 --date 2026-11-04

# 2. Run QA for that team (rules tests + live invariants -> 06_QA/qa_log_t<team>.json)
cd ..
python 06_QA/run_qa.py --team 19

# 3. Serve the dashboard (needs the webapp source - see below)
cd 04_Build/webapp
npm install          # first time only
npm run build
npm run start -- -p 3977
# open http://localhost:3977
```

Or run everything in one step:

```bash
python automation/run_pilot.py                 # default team
python automation/run_pilot.py --team 19       # one team
python automation/run_pilot.py --all-teams     # every team in config/teams.json
```

**The webapp folder is empty in this clone.** `04_Build/webapp` was committed
upstream as a link to a nested repository that was never published, so a clone
cannot fetch it. Step 3 needs that source from its author. Until then, use the
team report described below.

---

## Teams

Which team a run is for comes from `config/teams.json`, not from code.

```bash
cd 04_Build
python -m collector.team_config --list      # 5 teams, 23 people
```

To add a team, add one entry to `teams` (no code change):

```json
{"team_id": 24, "name": "New Team", "sub_team": null, "expected_staff_ids": null,
 "members": [
   {"alloc_emp_id": 1, "name": "Lead", "staff_user_id": 101, "is_lead": true},
   {"alloc_emp_id": 2, "name": "Member", "staff_user_id": 102, "is_lead": false}]}
```

Take `team_id`, `alloc_emp_id` and `staff_user_id` from `ph_dashboard`
(`ph_allocation_team`, `ph_allocation_employee`). The loader refuses a team
with no lead or two leads, a duplicate team id, or a person in two teams.
`staff_id` is never stored: it is resolved at run time through
`staffUserId -> ph_holder_staff_map` (never join on a bare number). A team's
`sub_team` is the name used in `staging_ai.sub_team_member`; leave it `null`
if unknown and the run reports it as not configured instead of guessing.

---

## Team report (works without database logins)

When only the read-only Postgres MCP bridge is available, the collector cannot
connect directly. A snapshot of grouped query results can be judged by the same
rules engine instead:

1. Run the two read-only queries in `04_Build/collector/mcp_snapshot_queries.sql`
   through the `staging_ai` MCP server and save the result as
   `03_Data/mcp_snapshot_<date>.json` (the file explains the format).
2. Build the page:

```bash
cd 04_Build
python -m collector.team_report                 # 03_Data/team_report_<date>.html
python -m collector.team_report --anonymise     # names, team names and staff ids hidden
```

Open the HTML file in a browser and pick a team from the dropdown. It shows
every team side by side, then each person of the chosen team, and how the
tasks were judged. People with no `staff_id` link are shown as `UNMAPPED`,
never as zero.

What the report does **not** do: it is an aggregate view, not a task-by-task
audit trail; listing outcome checks and EOD timeliness need row-level data and
are not computed. Snapshots and reports hold colleague names and counts and are
git-ignored.

### Sheet validation rows (one row per person)

The main output for a team lead is a table that checks each person's My Work
entries (column A status, J note, K proof) against the task records and can be
pasted into a sheet:

```bash
cd 04_Build
python -m collector.sheet_rows --team 19                 # one team
python -m collector.sheet_rows --all-teams --anonymise   # every team, names hidden
```

It writes `03_Data/sheet_rows_<team>_<date>.csv` and `.md` (git-ignored) with the
columns Team, Person, Validation (col A), Why (col J), Evidence (col K) and the
task counts behind them. Statuses are `NOT VERIFIED` (nothing readable for the
person; not zero), `REVIEW` (a DONE claim with no proof, a proof link not yet
checked, an unreadable column A, or a blocked task) and `NOTHING TO REVIEW`.
It never issues `PASS`: a pass needs an independent outcome check, which the
snapshot cannot run.

---

## Dashboard pages

| Page | Shows |
|---|---|
| `/` Overview | Date and team selector, totals, coverage, source status |
| `/employees` | One row per member; click a name for their tasks |
| `/tasks` | Every task with filters, the exact failure reason, raw close note |
| `/listings` | Content-change evidence, before/after samples, outcome checks |
| `/quality` | Correction quality — `NOT VERIFIED` with the exact blocker |
| `/reports` | Date-specific EOD report; CSV and PDF export |
| `/qa` | Test IDs, expected vs actual, exact errors, severity, retest status |

Exports: `/api/export/{employees,tasks,listing-outcomes,blockers,dataset}`.

(These pages belong to the Next.js webapp, whose source is not in this clone.
The Python team report above is the team-selectable view that works today.)

---

## The accounting rules this system enforces

These are not stylistic choices; they are the rules that make the output
defensible.

1. **`closed_at` never proves employee completion.** Every closure is
   classified by cause. System-held, withdrawn, superseded, lead-rejected and
   administrative closures are excluded from achievement and shown separately.
2. **A proof link is not proof.** A DONE claim with a link is
   `COMPLETED_PROOF_UNVERIFIED` until the content is actually checked.
3. **A claim belongs only to its task owner.** An update written by a lead or
   bot on someone else's task is never read as that person's claim.
4. **Pre-existing state is not work.** If a listing already met its target
   before the task was created, that is `OUTCOME_PRE_EXISTING`, not a pass.
5. **Ownership is not action.** Listing changes are attributed to the
   portfolio owner, which does not prove who performed them.
6. **Carried-forward work is never counted as assigned today.**
7. **Missing data is `NOT VERIFIED`, never zero.** No score is emitted until
   management approves a policy.
8. **Timeliness is measured on the work date only**, in Asia/Colombo, and an
   update observed within one poll interval of 15:00 is reported ambiguous
   rather than late.

---

## Safety

- All database sessions are opened `READ ONLY` and every statement is screened
  for mutating keywords before execution (`04_Build/collector/sources.py`).
- Credentials are read from files at runtime and never logged, echoed or
  serialised into any dataset.
- The browser never contacts a database. The dashboard renders a JSON snapshot
  produced on the server.
- Nothing is deployed publicly. The app binds to localhost only.
- QA annotations live in `06_QA/`, separate from source records.

---

## Current state

Phase 1–5 complete; Phase 6 handover in `11_Closure/HANDOVER.md`.

**The headline finding for 2026-11-05 is that zero employee completions can be
verified**, because every pilot-team closure is a system closure and the
employee claim channel is unreadable for four of five members. That is a
source-access finding, not a performance conclusion. See
`11_Closure/BLOCKERS.md`.
