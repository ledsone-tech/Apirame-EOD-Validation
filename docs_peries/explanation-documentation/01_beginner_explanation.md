# PH EOD Validation, Team-Configurable: a beginner's explanation

**For:** Peries (Developer Capability Test) · **Written:** 2026-11-09
**Status of this document:** a plain-language guide. It explains what the project is, what was changed, and what is and is not proven. It does not replace the technical documents in this folder.

**How to read the labels**
- **Checked:** confirmed by looking at the repo or files on 2026-11-09.
- **From your docs:** taken from `01_understanding_and_plan.md` or `02_hr_evidence_table.md`. Not re-run by the author of this guide.
- **Unknown:** nobody has confirmed it yet.

---

## 1. The project in one picture

Imagine a school where every student hands in a "what I finished today" note by 3 PM. A teacher cannot trust every note blindly. A student may write "done" and show no proof. Sometimes the school office closes a task by itself, so the student never finished it.

**Apirame's tool is an automatic checker for those notes.** For each person's tasks it asks one question: *is there real evidence that the work was done?* It only reads company records and never changes anything.

## 2. Words you need

| Word | Plain meaning |
|---|---|
| **EOD** | End of day: the status update each staff member writes by 15:00 (Colombo time) |
| **Validation** | Checking that the update is true, using evidence |
| **Team (18, 19, 20, 22, 23)** | A group of staff with one lead |
| **Database** | A large company filing cabinet of records. This tool only reads it |
| **Rules engine** | The part of the program that decides what each task's evidence means |
| **Clone** | Your own copy of someone else's project |
| **Commit** | Saving your changes in Git, with a message |
| **Push** | Uploading your commits to GitHub |
| **Config file** | A settings file. Changing it changes behaviour without changing code |
| **Test** | A small automatic check that a piece of code still behaves correctly |
| **NOT VERIFIED** | "We could not confirm this." It is never shown as zero |

## 3. Why you have this project

HR set a **Developer Capability Test**. Each developer copies another developer's tool, sets it up in their own environment, and adapts it for a **different user**. HR wants measurable results, and says copying alone is not the point. You (Peries) were paired with Apirame, so you received Apirame's EOD Validation tool. (Source: `External-src/Developer_capability_test_instructions.txt`, **checked**.)

## 4. What Apirame's tool does

1. **Reads** each person's tasks and their end-of-day updates from company databases. Read-only.
2. **Judges** every task with the rules engine. Each task gets one label:
   - *Verified*: real evidence of completion.
   - *Claimed but unproven*: the person said "done", but no proof.
   - *Closed by the system*: the system closed it, not the person. This is never counted as the person's work.
   - *Ambiguous*: the update cannot be read confidently, so a human must decide.
3. **Never turns missing evidence into zero.** It says NOT VERIFIED.
4. **Shows the result** in a dashboard (a website), and **checks itself** with automatic tests.

It was built for **one team only**: team 18, 5 people. Apirame's own result for 05-11 was 0 verified completions. Her handover says that was a source-access problem, not a judgement of the team.

## 5. What was wrong with the copy you received

| Problem | Why it mattered |
|---|---|
| The team, its people and its lead were typed into the code | A second team would overwrite the first |
| It used file paths from Apirame's own PC | It could not run on your PC |
| The website's source folder was empty | Only the docs described the dashboard |
| Two needed packages were not listed | None of the 62 original tests could run until they were installed |

(Source: `01_understanding_and_plan.md`, **from your docs**. The empty website folder and the Git remote were also seen during the review of this repo, **checked**.)

## 6. What was changed, in plain steps

1. **A list of teams in a settings file.** `config/teams.json` holds 5 teams and 23 people, with one lead per team. **Checked:** 5 teams, with 5, 6, 4, 3 and 5 people.
2. **A checker for that list.** `04_Build/collector/team_config.py` refuses a bad settings file: a team with no members, a team with zero or two leads, a duplicate team, or a person in two teams.
3. **Pick a team when you run it.** The collector, the runner and the QA checks accept `--team <id>` or `--all-teams`. Output files carry the team id, so teams cannot overwrite each other. Team 18 stays the default. **From your docs.**
4. **No more machine-specific paths.** Passwords and database files are read from locations outside the repo.
5. **A way to work without a direct database login.** `mcp_summary.py` takes grouped, read-only results from the company database bridge and runs each group through Apirame's real rules. The verdicts are hers, not a rewrite.
6. **A web page with a team dropdown.** `team_report.py` builds one self-contained HTML page. It makes no network calls and holds no credentials. It replaces the missing dashboard.
7. **Pasteable rows.** `sheet_rows.py` produces one row per person for the My Work sheet.
8. **More tests.** 77 new tests were added to Apirame's 62. **From your docs:** 139 pass.
9. **Documents and evidence.** The README, the plan, this table and a screenshot per team were added in this folder.
10. **Committed and pushed.** **Checked:** commit `c7ab837` is on `origin/main` (133 files).

## 7. How a run flows, start to finish

```
config/teams.json  -> pick a team (--team 19)
        |
        v
  read tasks + updates from the databases (read-only)
        |
        v
  rules engine labels every task
  (verified / unproven / system-closed / ambiguous / NOT VERIFIED)
        |
        v
  write one result file for that team
        |
        v
  QA checks + test suite  ->  report page with a team dropdown
```

## 8. What the numbers say (work date 2026-11-09)

Source: `02_hr_evidence_table.md`, **from your docs**. A live capture at 11:55 Colombo time.

| Team | People | Tasks | Closed by system | Verified |
|---|---|---|---|---|
| 18 | 5 | 302 | 157 | 0 |
| 19 | 6 | 728 | 363 | 0 |
| 20 | 4 | 462 | 430 | 0 |
| 22 | 3 | 296 | 233 | 0 |
| 23 | 5 | 360 | 205 | 0 |
| **All** | **23** | **2,148** | **1,388 (65%)** | **0** |

**Reading these correctly:** "0 verified" does not mean the teams did nothing. It means no independent check of the outcome was run, and the proof the system needs was not reachable. Also, the 15:00 deadline had not passed when the data was captured.

## 9. Before and after

| Measure | Before | After | Source |
|---|---|---|---|
| Teams covered | 1 of 5 | 5 of 5 | from your docs |
| People covered | 5 of 23 | 23 of 23 | from your docs |
| Code lines edited to add a team | 15 lines in 3 files | 0 | from your docs |
| Machine-specific paths | 2 | 0 | from your docs |
| Tests that could run on this PC | 0 | 139 | from your docs |

## 10. What is NOT proven

Be ready to say these plainly.

- The original collector (`extract.py`) has **not** been run live against a real database login. Its behaviour for every team is covered only by tests using a fake database.
- The live figures are a **summary** from the database bridge, not a task-by-task audit. Listing checks and end-of-day timeliness were **not** computed.
- Listing-change numbers for teams 19, 20, 22 and 23 are **NOT VERIFIED**.
- **The dashboard source never reached the clone.** The team selector is a new Python page, not an edit of Apirame's website.
- Who is in which team is **not signed off**, and no scoring policy is approved, so no scores are shown.
- **The 23 people:** the plan says this figure came from a note, not from the author's own check. The config file now lists 23, but nobody has confirmed it against the company records.

## 11. Open questions you must answer before you explain this to anyone

1. **Who chose the target users?** Nobody has said where it was decided that the users are the leads of teams 19, 20, 22 and 23. The HR instructions do not name your user. **Unknown.** Ask HR or whoever assigned you the task.
2. **May real staff names and ids be in the repo?** `config/teams.json` and `03_Data/` hold them, and the commit is pushed. Your screenshots hide names, but the repo does not. **Unknown.**
3. **Is the Python team page acceptable as the "team selector in the dashboard"?** Apirame's website source is missing. **Unknown.** Ask whoever marks the test.
4. **Do you have your own database access?** If not, the original collector cannot be run live.

## 12. Questions HR or Apirame might ask, and the honest answers

| Question | Honest answer |
|---|---|
| What does the tool do? | It checks whether end-of-day task updates are backed by evidence. It reads records and never writes. |
| What did you change? | Teams and people now come from a settings file, so any of the 5 teams can be checked. Machine paths are gone, there is a team dropdown page, and there are more tests. |
| Did you build the rules? | No. They are Apirame's. My changes made them work for more than one team. |
| Why is "verified" 0? | No independent outcome check ran, and the proof the system needs was not reachable. It is not a verdict on the teams. |
| What did you not prove? | Section 10 above. |
| Who is the new user? | *(Answer this before you are asked. See section 11.)* |

## 13. Where things are

| What | Where |
|---|---|
| Team list | `config/teams.json` |
| Team list checker | `04_Build/collector/team_config.py` |
| Collector | `04_Build/collector/extract.py` |
| Judging rules (Apirame's) | `04_Build/collector/rules.py` |
| Summary from the database bridge | `04_Build/collector/mcp_summary.py` |
| Team dropdown page | `04_Build/collector/team_report.py` |
| One-command runner | `automation/run_pilot.py` |
| QA runner and tests | `06_QA/run_qa.py`, `06_QA/tests/` |
| Plan and evidence | `docs_peries/` |
| Apirame's blockers and handover | `11_Closure/` |
