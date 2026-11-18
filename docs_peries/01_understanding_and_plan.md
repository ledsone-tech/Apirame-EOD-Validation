# Phase 1 — Understanding and plan (Peries, Developer Capability Test)

Read-only analysis of my clone of `Apirame-EOD-Validation`. No code changed, no database contacted, nothing installed, no server started. Date: 2026-11-09.
`[NOT VERIFIED]` = I could not confirm it from files or local commands.

## 0. Blocking finding — the dashboard source is not in the clone

`04_Build/webapp` is an **empty folder**. Git records it as a gitlink (mode `160000`, commit `2439502…`) with **no `.gitmodules`**, so a clone cannot fetch it. Evidence: `git ls-files -s 04_Build/webapp`; `git submodule status` says "no submodule mapping found". Everything about the Next.js pages, data loading, API routes and port 3977 is therefore taken from the docs only and is `[NOT VERIFIED]` against code. This decides whether the "team selector in the dashboard" step is a small edit or a rebuild (see G1).

## A. What the tool does

1. For one PH team, it reads task records and the employee's My Work updates from Postgres, read-only.
2. A rules engine classifies each task (verified, unverified proof, system-closed, ambiguous, and so on) and never turns missing data into a zero.
3. It writes one dataset JSON, runs 62 rule tests plus 21 live checks, and a Next.js dashboard renders the JSON.
4. Today it is wired to one team only: Utharsika Team (PH team 18, staff 136/85/122/325/356).
5. Its headline result is "0 verified completions", which Apirame documents as a source-access finding and not a performance finding.

## B. Data flow

| Step | File:function | Input | Output |
|---|---|---|---|
| 1 Credentials | `04_Build/collector/sources.py:_omc_config`, `:_ledsone_config` | Two files under `C:\Users\LED 222\Downloads\` (`sources.py:30-31`) | In-memory connection dicts (never printed) |
| 2 Open sources | `sources.py:order_management_copy()`, `ledsone()`, `Source.connect` | The dicts above | Read-only sessions (`set_session(readonly=True)`); every SQL passes `assert_read_only` |
| 3 Load slice | `extract.py:collect` (l.312-313, 317) | `03_Data/ph_dashboard_slice.json`; optional `03_Data/rowlevel_mywork_<date>.json` | Roster, listing-change aggregates (manual capture, see B-03) |
| 4 Build roster | `extract.py:build_roster` | Slice roster, `Q_IDENTITY`, `Q_SUBTEAM(TEAM_NAME)` | Roster with `staff_id`, mapping status, identity exceptions |
| 5 Pull work | `extract.py:collect` (`Q_TASKS`, `Q_EVENTS`) | `staff_ids`, `work_date` | Tasks and sheet events from `staging_ai.person_board_post/_event` |
| 6 Classify | `rules.py:normalise_claim`, `classify_closure`, `classify_task`; `verify_listing.py:parse_listing_task`, `verify_quantity_task` (ledsone) | Task + own events + live listing rows | Per-task verdict, reason, `counts_as_verified_completion` |
| 7 Roll up | `extract.py:collect` (per-employee loop, `rules.classify_timeliness`, `rules.employee_score`, `team_summary`, `coverage`, `eod_pipeline`) | Validated tasks, job health, bot audit | `team_summary`, `roster[]`, `coverage`, `config_provenance` |
| 8 Write dataset | `extract.py:main` (l.780-786) | The dict from `collect` | `03_Data/dataset_<date>.json` and `dataset_latest.json` (both gitignored) |
| 9 QA | `06_QA/run_qa.py:run_pytest`, `:live_checks`, `:main` | `06_QA/tests/test_qa_matrix.py`; `dataset_latest.json` | `06_QA/qa_log.json` |
| 10 Orchestrate | `automation/run_pilot.py:main` (`check_slice_age`, `step`) | `--date` | Runs steps 8, 9, then writes `05_Validation/<date>_reconciliation.md` |
| 11 Dashboard | `04_Build/webapp` (7 pages, `/api/export/*`) per `SETUP_AND_DEPLOYMENT.md` l.74 | `../../03_Data`, `../../06_QA` (override: `EOD_DATA_DIR`, `EOD_QA_DIR`) | HTML, CSV and PDF on localhost:3977. **[NOT VERIFIED — source absent]** |

## C. Hard-coded coupling list

Runtime path first (this is what the change plan touches). Searched for `136, 85, 122, 325, 356, 18, Utharsika, LED 222, 3977`, member names, dates and absolute paths across all `.py`, `.md`, `.txt`.

| File:line | Value | Why it's tied to Utharsika/Apirame | Proposed fix |
|---|---|---|---|
| `extract.py:31` | `TEAM_NAME = "Utharsika Team"` | Used as the `sub_team` filter in `build_roster` (l.236) | Read `sub_team` name from team config |
| `extract.py:32` | `PH_TEAM_ID = 18` | Written to `team_summary.ph_team_id` (l.665); never used to filter the slice | `--team <id>` selects a config entry; filter the slice by `team_id` |
| `extract.py:36-37` | `HANDOVER_ROSTER = {136,85,122,325,356}` | Hypothesis roster; feeds `handover_id_agrees` (l.305) | Move to config as `expected_staff_ids` (optional per team) |
| `extract.py:619-620` | `LIST:{pilot_lead or 136}`, `SUBTEAM:{… or 136}` | Bot-audit scope falls back to staff 136 | Scope from the selected team's `lead_staff_id` |
| `extract.py:653-657`, `run_qa.py:216-219` (L17) | `engine_config.eod_pilot_lead_staff_id` must equal roster lead | That engine key holds a single pilot lead (136 per HANDOVER §7b) | Compare against the team's own lead; show "not configured in engine" as info for non-pilot teams `[NOT VERIFIED whether engine_config has other leads]` |
| `extract.py:737` | `"pilot_scope": "Utharsika Team only"` | Printed in dataset meta | `meta.team` from config |
| `extract.py:313`, `:317` | `03_Data/ph_dashboard_slice.json` and `rowlevel_mywork_<date>.json` | One slice file whose roster has 5 rows (first row `team_id` 18); row-level file keyed by Utharsika staff ids | Slice holds all 5 teams, filtered by team; row-level file optional, name includes team id |
| `extract.py:780-786`, `run_qa.py:275`, `run_pilot.py:98` | `dataset_<date>.json`, `dataset_latest.json` | Filenames carry no team, so a second team would overwrite the first | `dataset_t<id>_<date>.json`, `dataset_t<id>_latest.json` |
| `run_pilot.py:49`, `:84-91`, `:160` | Slice path, collector call, reconciliation file name | No team argument; reconciliation name has no team | Add `--team` and `--all-teams`; team id in file names |
| `run_qa.py:174-176` (L12) | "All five approved Utharsika Team members", expects `== 5` | Team-size literal | Expected count = number of members in team config |
| `sources.py:30-31` | `C:\Users\LED 222\Downloads\temp_user new-Server.py`, `…\credintials.txt` | Apirame's PC; files do not exist here (`Test-Path` False for `C:\Users\LED 222`) | Paths from env vars or a user-profile folder outside the repo; clear error naming the variable |
| `sources.py:187-244` | Prose about "five sheets", "04-05 Nov", SRC-C blocker text | Describes the pilot team's state, shown on the dashboard as source status | Keep as-is in Phase 2 (honest text for team 18); mark as team-18 note `[decision G8]` |
| `README.md:3,8`, `HANDOVER.md:3,12,45`, `SETUP_AND_DEPLOYMENT.md:28-29,45,130` | "Utharsika Team Pilot", `C:\Users\LED 222\Yarl_PH_EOD_Validation`, `schtasks` path | Docs describe her team and her machine | Update docs once code changes land |
| Docs only (webapp code absent): `README.md:49`, `HANDOVER.md:20`, `SETUP_AND_DEPLOYMENT.md:67` | Port `3977` | Port is documented only; I cannot see where the app sets it | `[NOT VERIFIED]` until webapp source exists; make it `PORT`/CLI arg |
| `06_QA/tests/test_qa_matrix.py:19`, `:87`, `:179-190` | `WORK_DATE 2026-11-05`; note "staff 136"; Yathushan/114 fixture | Synthetic fixtures, no live data | **Leave unchanged**; tests are team-independent. Add new tests (E8) |

Out of the runtime path, tied to Apirame's own BP-task validation. **Not touching these in Phase 2** (they are her one-off evidence scripts): `06_QA/verify_today_assigned.py:44-47`, `validate_bp63290_pack.py:45,50,106-125`, `collect_proof_pack.py:37-40,58,247+` (also `ASIN_REPO` under `C:\Users\LED 222\`), `verify_rowlevel_mywork.py:44`, `verify_daymark_notices.py:45-50,232,275`, `verify_daymark_path.py:36-37,56`, `validate_overdue_tasks.py:33,158-163,200`, `verify_task_outcomes.py`, `07_Evidence/collect_evidence.py:26,35,91,226`, plus the dated reports in `05_Validation/` and `07_Evidence/`.
No credentials or connection strings were printed or copied. Credential-bearing locations (path only): `sources.py:30-31` (external files), `.secrets/` and `07_Evidence/.task_feed_key` (gitignored, not present in clone).

## D. Environment check

| Requirement | Found | OK/Missing |
|---|---|---|
| Python | 3.12.10 (docs used 3.13) | OK `[3.12 vs 3.13 compat NOT VERIFIED beyond import]` |
| `psycopg2` | `ModuleNotFoundError` | **Missing** (`sources.py:25` imports it at top) |
| `pytest` | 8.4.2 (docs used 9.2.0) | OK |
| Time-zone data for `Asia/Colombo` | `ZoneInfoNotFoundError`; `tzdata` not installed | **Missing — undocumented dependency.** `rules.py:23` and `run_pilot.py:35` fail at import. I ran `pytest 06_QA/tests`: collection error, 0 of 62 tests run |
| Node.js | v26.5.0 (docs used 22.21.1) | Present; compatibility `[NOT VERIFIED]` |
| npm | 12.0.2 (docs used 10.9.4) | Present; compatibility `[NOT VERIFIED]` |
| Webapp source (`04_Build/webapp`) | Empty folder (see section 0) | **Missing** |
| Credential files from `sources.py:30-31` | Not on this PC | **Missing** (expected; plan E1) |
| DB credentials of my own | Not checked (no DB contact allowed) | `[NOT VERIFIED]` (G3) |
| `origin` remote | `https://github.com/ledsone-tech/Apirame-EOD-Validation.git` (fetch and push) | Points at Apirame's repo; I will not push (G9) |
| Working tree | Clean; pytest run used no bytecode or cache writes | OK |

## E. Change plan (waits for approval; nothing below is done yet)

0. **Prerequisites, no code.** Obtain the webapp source (G1); install `psycopg2-binary` and `tzdata` after you approve the dependencies (G4) -> verify: `python -c "import psycopg2; import zoneinfo; zoneinfo.ZoneInfo('Asia/Colombo')"` exits 0, and `python -m pytest 06_QA/tests -q` reports **62 passed** (the baseline before any change).
1. **My own credential setup outside the repo.** `sources.py`: replace the two `C:\Users\LED 222\…` constants with env vars (`EOD_OMC_CRED_FILE`, `EOD_LEDSONE_CRED_FILE`), defaulting to a folder under my user profile, and raise an error that names the variable (never a value). Keep the existing parsers -> verify: `git grep -n "LED 222" -- 04_Build automation` returns nothing; `python -c "import collector.sources"` with the vars unset gives a clear error message; `git status` shows no new tracked secret file. (Live connection test only after G3 approval.)
2. **Team config for all 5 PH teams.** New `config/teams.json` (ids 18/19/20/22/23: name, `sub_team` name, `lead_staff_id`, member `staffUserId` list) and a loader `04_Build/collector/team_config.py` that validates it (unique ids, exactly one lead, members belong to one team). Content comes from a read-only `ph_dashboard` query I run only after you approve (G5) -> verify: new unit test loads the file and asserts 5 teams / 23 members; a malformed entry raises; `python -m collector.team_config --list` prints the 5 teams.
3. **Collector reads the selected team.** `extract.py`: add `--team <id>` (default 18, keeps today's behaviour); remove `TEAM_NAME`, `PH_TEAM_ID`, `HANDOVER_ROSTER` and the `136` fallback; filter the slice roster and aggregates by `team_id`; team-stamped output names; `meta.team` from config -> verify: `git grep -nE "\b(136|18)\b|Utharsika" 04_Build/collector/extract.py` returns nothing; offline unit test with a fake `Source` builds a roster for each of the 5 teams without any DB.
4. **Slice covers all 5 teams.** Re-capture `03_Data/ph_dashboard_slice.json` (roster and listing aggregates) for teams 19/20/22/23 through the read-only route, approval required (G5). Keep team 18 data -> verify: roster length 23; `team_id` set is {18,19,20,22,23}; `check_slice_age` still passes.
5. **Pipeline takes a team.** `run_pilot.py`: `--team`, `--all-teams`; reconciliation file `<date>_t<id>_reconciliation.md` -> verify: `python automation/run_pilot.py --help` lists both flags; dry run of file-name logic in a unit test. First live run only after G3 approval.
6. **QA no longer team-18-specific.** `run_qa.py`: `--team`; L12 expects the config member count; L17 uses the team's own lead; dataset name from team -> verify: `python 06_QA/run_qa.py --team 19` against a fixture dataset gives L12 PASS with 6 members and L17 PASS; running it on team 18 data still gives the same 21 checks.
7. **Team selector in the dashboard.** Webapp reads a team list from `config/teams.json` (or a generated `teams_index.json`) and a selector on `/` sets `?team=<id>` for all pages and exports. Scope depends on G1 -> verify: all 8 routes return 200 for `team=18` and `team=19`; the `/employees` row count equals the config member count for each team; one screenshot per team saved to `docs_peries/evidence/`.
8. **Tests parametrised, not team-18-specific.** New `06_QA/tests/test_team_config.py` and `test_build_roster_teams.py`, parametrised over all 5 teams with a fake `Source`; existing 62 tests untouched -> verify: `pytest` shows 62 + N passed (N printed in the report); `git grep -nE "\b(136|85|122|325|356)\b" 06_QA/tests` shows only the existing synthetic fixtures.
9. **Onboarding proof and docs.** Update README and SETUP for the new commands, then onboard a 6th dummy team by editing only `config/teams.json` -> verify: `git diff --stat` for that onboarding shows 1 file / 0 code lines changed.

## F. Measurement for HR

User -> Benefit -> Measurement -> Evidence (company rule):

| User | Benefit | Measurement | Evidence |
|---|---|---|---|
| Team leads of Thuwaraga (19), Renuha (20), Jubista (22), Jasmini (23) | See their own team's EOD validation instead of having none | Teams selectable 1 -> 5; people covered 5 -> 23 | Screenshots per team; `pytest` output; config count |
| Whoever onboards the next team (developer or lead) | Add a team without touching Python | Code lines changed to add a team: today edits in 3 files, target 0 | `git diff --stat` of the dummy-team onboarding |
| Peries / any new developer | Install and first test run work on their own PC, no one else's paths | Machine-specific paths in the runtime: today 2 in `sources.py`, target 0 | `git grep "LED 222"` before and after |

| Metric | Before (Apirame) | After (target) | How I'll prove it |
|---|---|---|---|
| Teams covered | 1 / 5 | 5 / 5 | `config/teams.json` has 5 entries; dashboard selector shows 5; `--all-teams` run writes 5 datasets (needs DB approval) |
| Employees covered | 5 / 23 | 23 / 23 | Sum of roster lengths across the 5 datasets = 23 `[the 23 itself is from your note, NOT VERIFIED by me]` |
| Effort to onboard a new team | Edit `TEAM_NAME`, `PH_TEAM_ID`, `HANDOVER_ROSTER`, the `136` fallback, run_qa L12/L17, re-capture the slice; team 19 would overwrite team 18 output | Add one JSON entry, zero code edits, separate output files | `git diff --stat` of the dummy team = 1 file, 0 code lines; timed stopwatch run |
| Hard-coded team/machine literals in runtime code | The lines in section C "runtime" rows | 0 | `git grep -nE "LED 222|Utharsika|\b136\b|PH_TEAM_ID" -- 04_Build/collector automation 06_QA/run_qa.py` returns nothing |
| Tests | 62 rule tests (cannot run here until `tzdata` is installed) | 62 + N, all passing, team-independent | `pytest` output saved |
| Unverifiable-evidence honesty | `NOT VERIFIED` instead of zero | Unchanged for every team | QA check L03/L08 still pass for each team |

## G. Open questions and blockers that only I can answer

1. **G1:** `04_Build/webapp` is empty. Can you get Apirame's webapp source copied into my environment, or shall I build a small new dashboard (bigger scope)?
2. **G2:** Confirm the new users are the leads of teams 19, 20, 22 and 23, and that team 18 stays selectable.
3. **G3:** Do you have your own read-only DSNs for `order_management_copy` and `ledsone`, and where outside the repo may I read them? May I run the collector against them in Phase 2?
4. **G4:** May I add the dependencies `psycopg2-binary` and `tzdata` (neither is in a requirements file)?
5. **G5:** May I query `ph_dashboard` read-only (MCP) to get the `staffUserId`s of the 23 people and re-capture the slice? I have not verified your 5-team / 23-person numbers.
6. **G6:** Do the 4 other teams have rows in `ph_holder_staff_map`, `sub_team_member` and `person_board_event`, and bot-audit scopes `LIST:<their lead>`? If not, their dashboards will mostly show `NOT VERIFIED`; is that acceptable for HR?
7. **G7:** What are the exact `sub_team` names for the other teams (for example "Thuwaraga Team")? `[NOT VERIFIED]`
8. **G8:** Should the SRC-C and SRC-E blocker texts stay as written for team 18, or be neutralised for other teams?
9. **G9:** `origin` is Apirame's repo. Where should my commits go (your own repo URL)? I will not push or change remotes until you say.
10. **G10:** Is Node 26.5.0 / npm 12.0.2 acceptable, or should I use Node 22 as documented?
