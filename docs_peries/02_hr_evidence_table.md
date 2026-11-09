# Developer Capability Test — HR evidence table

**Developer:** Peries · **Assigned tool:** Apirame's PH EOD Validation System · **Date:** 2026-11-09
Cloned into my own folder; Apirame's original repo and files were not edited and nothing was pushed to it.
Teams are shown by id and people are not named. The screenshots use the names-hidden version of the report.

## 1. What the tool is, and the user I adapted it for

The tool checks, at end of day, which tasks a team's staff really finished: it reads task records and each person's update, then marks every task *proven, claimed but unproven, closed by the system, or unclear*. It never turns missing evidence into zero.

- **Built for:** one team (id 18, 5 people), its details typed into the code.
- **Adapted for:** the leads of the four PH teams it did not cover (ids 19, 20, 22, 23: 18 more people), and any future team.
- **What I changed:** the team, its people and its lead now come from a settings file (`config/teams.json`), not from code. One report page has a team selector.

## 2. User → Benefit → Measurement → Evidence

| User | Benefit | Measurement (before → after) | Evidence |
|---|---|---|---|
| Leads of teams 19, 20, 22, 23 | They can see their own team's end-of-day validation. Before, the tool could only show team 18. | Teams covered **1 → 5** of 5. People covered **5 → 23** of 23. | `config/teams.json` lists 5 teams; `python -m collector.team_config --list` prints "5 teams, 23 people"; screenshots `docs_peries/evidence/team_view_t18/t19/t20/t22/t23.png`. |
| Those same leads | They can tell whose updates are readable, so a gap is not mistaken for "did nothing". | People with a readable update channel today: team 18 **1 of 5**; the four new teams **14 of 18**; overall **15 of 23**. Two people have no staff-ID link and are flagged UNMAPPED, not shown as zero. | Screenshots (the "Updates readable" and "Identity mapping" columns); `06_QA/tests/test_mcp_summary.py::test_unmapped_member_is_listed_and_flagged_not_dropped_or_zeroed`. |
| Every lead | They are not credited for work the system closed. | **1,388 of 2,148** employee tasks (65%) today were closed by the system and are counted separately, never as completions. Verified completions stay at 0 because no independent outcome check ran. | Screenshots ("Closed by system, not credited"); `test_quality_hold_is_system_closed`, `test_a_system_hold_overrides_a_done_claim`. |
| Whoever onboards the next team (developer or lead) | A new team needs no code change and cannot overwrite another team's results. | Code lines to change for a new team: **15 lines in 3 files → 0**. Config added: 20 lines of JSON. | `git grep -nE "LED 222\|<pilot team name>\|\b136\b\|PH_TEAM_ID\|HANDOVER_ROSTER\|TEAM_NAME\|\) == 5" -- 04_Build/collector automation 06_QA/run_qa.py` (the pilot lead's name and staff id are hidden here) returns 15 lines at Apirame's last commit and 0 now. A dummy 6th team was added to a copy of the config and the real collector ran for it (roster of 2, `ph_team_id` 99) with the repo status unchanged. |
| Any developer who clones the tool | It runs on their own PC; no one else's credentials or paths. | Machine-specific paths in the runtime: **2 → 0** (Apirame's `C:\Users\LED 222\…`). Credentials are read from files outside the repo. | `git grep "LED 222" -- 04_Build automation` returns nothing; `sources.py` raises a clear error naming the setting if the files are missing. |
| Team leads | Each person's My Work entries are checked and returned as one pasteable row with a status and the reason. | **23 rows** for 23 people: 12 REVIEW, 8 NOT VERIFIED, 3 NOTHING TO REVIEW; never a PASS without an outcome check. | `python -m collector.sheet_rows --all-teams --anonymise`; `06_QA/tests/test_sheet_rows.py`. |
| Reviewers / HR | The change is proven by tests, not claimed. | Automated tests passing: **0 runnable on this PC → 139**. (Apirame's 62 could not run until `tzdata` was installed; 77 new tests added.) | `python -m pytest 06_QA/tests -q` → "139 passed". |

## 3. Numbers behind the table (work date 2026-11-09, snapshot 11:55 SL)

| Team | People | Mapped to data | Updates readable | Tasks in scope | Closed by system | Verified |
|---|---|---|---|---|---|---|
| 18 | 5 | 5 | 1 | 302 | 157 | 0 |
| 19 | 6 | 5 | 3 | 728 | 363 | 0 |
| 20 | 4 | 4 | 4 | 462 | 430 | 0 |
| 22 | 3 | 3 | 3 | 296 | 233 | 0 |
| 23 | 5 | 4 | 4 | 360 | 205 | 0 |
| **All** | **23** | **21** | **15** | **2,148** | **1,388** | **0** |

2,197 tasks were read; 49 are lead-review mirror copies, excluded from employee work, which leaves 2,148. The per-team verdict breakdown sums to each team's task count.

## 4. How the work was done

| Step | What | Evidence |
|---|---|---|
| Understand | Read the docs and code, traced one run end to end, listed every team- or machine-specific value. | `docs_peries/01_understanding_and_plan.md` |
| Remove machine paths | Credentials now come from files outside the repo. | `04_Build/collector/sources.py` |
| Team configuration | Config file plus a validating loader (one lead per team, no duplicate teams or people). | `config/teams.json`, `04_Build/collector/team_config.py`, `06_QA/tests/test_team_config.py` |
| Team-aware collector | `--team <id>`; people, lead and sub-team come from the config; output files carry the team id. | `04_Build/collector/extract.py`, `06_QA/tests/test_collect_teams.py` |
| Team-aware runners | `run_pilot.py --team / --all-teams`; QA checks use the team's own headcount and lead. | `automation/run_pilot.py`, `06_QA/run_qa.py`, `06_QA/tests/test_pipeline_teams.py` |
| Live data, read-only | Read-only SELECT queries through the connected Postgres MCP servers (no logins needed), grouped, then judged by Apirame's own rules engine. | `04_Build/collector/mcp_summary.py`, `06_QA/tests/test_mcp_summary.py` |
| Team selector | One self-contained report page with a team dropdown; names-hidden mode. | `04_Build/collector/team_report.py`, screenshots |

## 5. What this does not prove

- The original collector (`extract.py` against a direct database login) has **not** been run live, so team 18's output is not yet compared with Apirame's real run. Its behaviour for every team is covered by tests with a fake database.
- The live figures are an **aggregate view** from the MCP bridge, not a task-by-task audit trail. Listing outcome checks and end-of-day timeliness were **not** computed (they need row-level data; today's 15:00 deadline had not passed at capture).
- Listing-change numbers for teams 19, 20, 22 and 23 are **NOT VERIFIED**: the manual capture only covers team 18.
- The dashboard source in Apirame's repo is missing (an empty folder, never uploaded). The team selector is a new Python-generated page, not an edit of her Next.js app.
- Identity mappings are all "derived, not signed off". No scoring policy is approved, so no scores are shown.
- Nothing was written to any database, and nothing is committed or pushed.

## 6. Reproduce it

```
python -m pytest 06_QA/tests -q                              # 139 passed
cd 04_Build
python -m collector.team_config --list                       # 5 teams, 23 people
python -m collector.team_report --anonymise                  # builds 03_Data/team_report_<date>_anon.html
python -m collector.extract --team 19                        # needs database logins (not used here)
```
