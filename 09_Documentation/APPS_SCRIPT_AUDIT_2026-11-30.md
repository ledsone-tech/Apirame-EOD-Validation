# Apps Script audit — Teams 18, 19, 22, 23

**Date:** 2026-11-30
**Scope:** the Google Apps Script side of the Team 18 EOD system and its
replication to PH teams 19, 22 and 23.
**Supersedes:** §4 of `QA_AUDIT_2026-11-30_MULTI_TEAM.md`, which recorded
*"Apps Script NOT REQUIRED — the master has none either"*. **That line was
wrong**, and §1 explains why.

---

## 1 — The correction

The earlier audit concluded no Apps Script existed. It reached that from
two pieces of evidence, both of which are true and neither of which
supports the conclusion:

| Evidence used | What it actually proves |
|---|---|
| A Drive search for `mimeType = 'application/vnd.google-apps.script'` returned 5 projects, none named for EOD | Only that no **standalone** project is named for EOD. A **container-bound** project is a child of the spreadsheet and **never appears** in that search. |
| `verify_sheet_structure.py` found 0 protected ranges and 0 named ranges on all four workbooks | Only that **`setupTeam18Sheet` has never run**. It says nothing about whether a project exists, or whether other functions in it have run. |

A bound project whose files have been pasted in but whose setup function
was never run produces **exactly** this evidence. So the correct reading
of the same facts is:

> A container-bound Apps Script project on the Team 18 workbook is
> consistent with every measurement taken. Its existence was reported by
> the project owner, who opened it. It is **not absent**; it is
> **unread**.

The re-check (2026-11-30) confirms the Drive side exactly: **5**
standalone script projects, full enumeration, none for any PH team.

**What was genuinely not available** is the Apps Script API — and that is
an access blocker, not a finding of absence. It is unchanged:

| Access path | State |
|---|---|
| Stored OAuth token scope | `auth/spreadsheets` **only** |
| `script.projects` / `script.projects.readonly` | not granted |
| `clasp` | not installed |
| `gcloud` | not installed |
| Chrome DevTools endpoint `127.0.0.1:9222` | not listening |
| Browser automation tooling in this session | none available |

Steps to lift it: `TEAM_APPS_SCRIPT_INSTALL.md` §0.

---

## 2 — The live Team 18 project

Five files were reported visible in the bound project. Cross-referenced
against this repository:

| File in the live project | In the repo? | Reading |
|---|---|---|
| `Code.gs` | **no file of that name** | `TEAM18_APPS_SCRIPT_INSTALL.md` §2 instructs pasting `team18_sheet_setup.gs` into `Code.gs` (replace all). So `Code.gs` is *probably* the setup script — but its 0 protected ranges say it has **never been run**. Contents **NOT VERIFIED**. |
| `team18_queue_validation.gs` | yes, 48 KB, 32 functions | the validator. Repo copy is policed against `collector.queue_rules`. |
| `team18_manual_publish.gs` | **NOT IN THE REPOSITORY AT ALL** | **Finding A below.** |
| `team18_queue_publish.gs` | yes, 11.5 KB, 13 functions | calls an HTTPS API its own header says is **not deployed and should not be**. |
| `team18_queue_request.gs` | yes, 20.7 KB, 13 functions | the request/worker split that replaced the above. |

Absent from the live project, and worth noting: `team18_0900_checkpoint.gs`,
`team18_1500_eod.gs` and `team18_queue_validation_menu.gs`. The first two
are the **only** files containing trigger-installing code
(`ScriptApp.newTrigger`), which is consistent with no time-driven trigger
existing — but that is inference, not measurement.

### Finding A — `team18_manual_publish.gs` is unmanaged live code (IMPORTANT)

A file exists in the live, owner-facing project with **no counterpart in
this repository**, no generator, no test and no documentation. It is not
mentioned in `TEAM18_APPS_SCRIPT_INSTALL.md`, `TEAM18_QUEUE_VALIDATION.md`
or `CLAUDE.md`.

Its name says it publishes. Every publishing control in this system is
built around the rule that *a click is a request, not a publication*, and
around `publish_profile` + an approved publisher. A hand-written
"manual publish" file is exactly the shape of a thing that bypasses both.

**The repository is therefore not the source of truth for the live Team 18
Apps Script project.** Until that file is read, no statement about Team 18's
publishing controls can be called complete. This is the single highest-value
thing to retrieve once §0 is unblocked.

### Finding B — a staff name is committed, and it propagates (MODERATE)

`team18_queue_validation.gs` line 7 names Team 18's lead — *"&lt;lead&gt;
types a task onto the `Central Task Queue` tab"*. CLAUDE.md line 24:
**never commit staff names**.

`generate_dm_apps_script.py`'s substitution table stops at `Team 18` and
never reaches it, so `dm_queue_validation.gs` line 23 carries Team 18's
lead's name into the Digital Marketing file.
`test_dm_apps_script.py::test_the_ported_body_keeps_no_team18_reference`
checks for `TEAM18`/`team18`/`Team 18`/`TMP-18` and so passes.

* **Fixed** for teams 19/22/23 — the new generator substitutes it for a
  role word, and `test_team_apps_script.py::test_no_staff_name_survives_into_a_generated_file`
  fails if any staff name appears.
* **Not fixed** for DM. One substitution-table entry in
  `generate_dm_apps_script.py` mapping that name to a role word, plus a
  regenerate. Left alone here because the brief said not to overwrite
  existing scripts — **your call**.

---

## 3 — Function-level audit

`A` = source available · `C` = source **created** by this work ·
`D` = deployed to the live workbook · `T` = trigger installed

### Team 18 (the master)

| File / function group | A | C | D | T | Test result | Evidence |
|---|---|---|---|---|---|---|
| `team18_queue_validation.gs` — 32 fns | ✅ | — | **NOT VERIFIED** | n/a (simple trigger) | **PASS** | `node test_queue_validation_gs.js` → **112 checks, 0 failed** |
| ├ `qvAddMenu` / custom menu | ✅ | — | NOT VERIFIED | n/a | **PASS** | menu builds, all 7 targets resolve |
| ├ `qvOnEdit` / edit validation | ✅ | — | NOT VERIFIED | n/a | **PASS** | validates + decorates, writes no cell value |
| ├ `qvValidateRow_` / status validation | ✅ | — | NOT VERIFIED | n/a | **PASS** | 5 brief cases + rule coverage |
| ├ `qvDecorate_` / formatting | ✅ | — | NOT VERIFIED | n/a | **PASS** | `qvAssertWritable_` confines it to 12 columns |
| └ `qvCheckMenuWiring` | ✅ | — | NOT VERIFIED | n/a | **PASS** | reports all 7 present, names what is missing |
| `team18_queue_request.gs` — publish requests | ✅ | — | NOT VERIFIED | n/a | **PASS** | appends `PUBLISH_REQUESTED`; holds no credential |
| `team18_queue_publish.gs` — publish API | ✅ | — | NOT VERIFIED | n/a | **NOT VERIFIED** | API not deployed by design; not exercised |
| `team18_queue_validation_menu.gs` — `onOpen`/`onEdit` | ✅ | — | **NOT VERIFIED** (not in the file list seen) | n/a | **PASS** | 1 `onOpen`, 1 `onEdit` |
| `team18_checkpoint_config.gs` | ✅ | — | NOT VERIFIED | n/a | **PASS** | `node test_checkpoint_config_gs.js` → **30 checks, 0 failed** |
| `team18_0900_checkpoint.gs` — incl. `installTrigger_` | ✅ | — | **NOT VERIFIED** | **NOT VERIFIED** | **NOT VERIFIED** | not run; Python owns this checkpoint |
| `team18_1500_eod.gs` — incl. `installEodTrigger_` | ✅ | — | NOT VERIFIED | **NOT VERIFIED** | **NOT VERIFIED** | as above |
| `team18_sheet_setup.gs` / `setupTeam18Sheet` | ✅ | — | likely as `Code.gs` | n/a | **FAIL — never ran** | 0 protected ranges, 0 named ranges, measured |
| **`team18_manual_publish.gs`** | ❌ | — | **YES (live)** | NOT VERIFIED | **NOT VERIFIED** | **Finding A — not in the repo** |

### Teams 19, 22, 23 (identical status for each)

| File / function group | A | C | D | T | Test result | Evidence |
|---|---|---|---|---|---|---|
| `<team>_checkpoint_config.gs` — 1 fn | ✅ | **✅ new** | **NO** | n/a | **PASS** | config accessor resolves; agrees with `<team>_pilot.json` |
| `<team>_queue_validation.gs` — 32 fns | ✅ | **✅ new** | **NO** | n/a | **PASS** | loads, runs, reports this team's prefix |
| ├ custom menu | ✅ | ✅ | NO | n/a | **PASS** | menu builds, all 7 targets resolve |
| ├ edit validation + formatting | ✅ | ✅ | NO | n/a | **PASS** | every cell value unchanged after decorating |
| ├ task status validation | ✅ | ✅ | NO | n/a | **PASS** | valid row → `READY_TO_PUBLISH` |
| └ cross-team Task ID guard | ✅ | ✅ | NO | n/a | **PASS** | `TMP-18-` id → *"belongs to another queue"* |
| `<team>_queue_request.gs` — 13 fns | ✅ | **✅ new** | **NO** | n/a | **PASS (text + load)** / **BLOCKED (end-to-end)** | appends a request; **no publish profile exists**, so nothing can process it |
| `<team>_queue_validation_menu.gs` — 2 fns | ✅ | **✅ new** | **NO** | n/a | **PASS** | exactly 1 `onOpen`, 1 `onEdit` |
| Manual publishing | — | **NO** | NO | n/a | **BLOCKED** | nothing to port — see Finding A |
| Approved publishing controls | — | NO | NO | n/a | **BLOCKED — by design** | `publish_profile` has no entry; `publishers.entries` is `[]` |
| 09:00 / 15:00 Apps Script checkpoints | ✅ (T18) | **deliberately NOT** | NO | **NO** | n/a | Python owns these; a copy would double-spend the run key |
| Sheet setup / protections | ✅ (T18) | **deliberately NOT** | NO | n/a | n/a | never validated anywhere; Python does the equivalent |

**No trigger was installed and no OAuth scope was authorised during this
work.** Nothing was deployed to any workbook.

---

## 4 — What was built

| Artefact | Lines | Purpose |
|---|---|---|
| `automation/generate_team_apps_script.py` | 395 | derives each team's files from the Team 18 source by a declared substitution table; `--check` / `--write` |
| `06_QA/tests/test_team_apps_script.py` | 330 | 96 text/contract tests |
| `06_QA/tests/gs/test_team_queue_validation_gs.js` | 270 | 96 **execution** checks — loads each team's 3 files into one sandbox and runs them |
| 12 generated `.gs` files | — | 4 per team × 3 teams, in `09_Documentation/` |
| `09_Documentation/TEAM_APPS_SCRIPT_INSTALL.md` | — | the install runbook, the access blocker, outstanding authorisations |

### Why generated and not copied

The validator is 45 KB of rules already policed against
`collector.queue_rules` by `test_queue_rules_gs_parity.py`. Three
hand-written copies would be three more places for those rules to live
and the parity test would police one. `--check` fails if what is on disk
is not what the generator produces, so a hand-edit breaks the build
instead of quietly giving one team different rules.

### Test results

| Command | Result |
|---|---|
| `python automation/generate_team_apps_script.py` | up to date |
| `python -m pytest 06_QA/tests/test_team_apps_script.py -q` | **96 passed** |
| `node 06_QA/tests/gs/test_team_queue_validation_gs.js` | **96 passed, 0 failed** |
| `node 06_QA/tests/gs/test_queue_validation_gs.js` (T18 baseline) | **112 passed, 0 failed** |
| `node 06_QA/tests/gs/test_checkpoint_config_gs.js` (T18 baseline) | **30 passed, 0 failed** |
| `python -m pytest 06_QA/tests -q` | **2831 passed, 5 skipped** |

All sandbox runs against `fake_sheet.js`. No Google spreadsheet was
opened; no production task record or formatting was touched, because
nothing was written to Google at all.

### Three tests failed first, and the code was right each time

Recorded because a green suite that was green on the first run is worth
less:

1. Expected a foreign Task ID to be a *blocking problem*. It is reported
   as the Task ID **note** and the verdict stays `READY_TO_PUBLISH` —
   the Team 18 design, since blocking is about the twelve mandatory
   fields and nothing ever rewrites an id.
2. Expected `qvPublishClientPresent_` to be false. It tests for the three
   `prq*` **request** functions, not the publish API, so true is correct.
3. Called `qvDecorate_(grid, row, result)`; its signature is
   `(grid, result)`.

---

## 5 — Cross-team safety

What stops team 19's script touching team 22's data:

| Guard | Evidence |
|---|---|
| No spreadsheet id in any generated file | `openById` and `docs.google.com/spreadsheets` absent — asserted by test |
| Binds to its own workbook only | `SpreadsheetApp.getActive()`, 4 uses per file |
| `openById` confined to a not-ported file | only `team18_0900_checkpoint.gs` has it |
| Distinct config accessor per team | `TEAM19_/TEAM22_/TEAM23_CHECKPOINT_CONFIG_`; a cross-pasted file leaves it undefined and the prefix blank, rather than resolving another team's settings |
| Distinct Task ID namespace | `TMP-19-` / `TMP-22-` / `TMP-23-`, from each team's own pilot config |
| Foreign id reported | `TMP-18-` on team 19 → *"belongs to another queue"* |
| Distinct run key | `2026-11-30:ASSIGNMENT_0900:T19` etc. |
| Publishing fails closed | `get_profile("team19")` → `PublishProfileError: unknown team` — **no Team 18 fallback** |
| No credential reachable from a sheet | no `UrlFetchApp`, `PropertiesService`, token or DSN — asserted by test |

### The collision that must not happen

All three teams' `queue_validation` declares the **same 70 globals** —
they are derived from one source. Correct for separate bound projects,
one per workbook; **fatal** if two are pasted into one project, because
Apps Script permits a duplicate declaration and silently runs the last.
The `dm_*` set collides with the `team18_*` set on all 70 symbols for the
same reason. Stated in the runbook and held by a test.

---

## 6 — Python / Apps Script integration

The 09:00 Windows job is **unaffected**: no Python runner was changed.

| Task | State | Last run | RC | Next |
|---|---|---|---|---|
| `Team18_Daily_0900_Validation` | Ready | 2026-11-30 13:39:09 | **0** | 2026-12-01 09:00 |
| `Team18_Central_Queue_Publisher_0830` | Ready | 2026-11-30 08:35:05 | 3 | 2026-12-01 08:30 |

RC=3 is the designed intake exit code for "a row is owed an action", not
a crash.

**A correction to the earlier audit:** it recorded that
`run_live_checkpoint.py` "has no `--team`, so a new team cannot create or
preserve its own archives". It **does** — `automation/run_live_checkpoint.py:1112`
— and all four teams resolve, with the task database connected:

| Team | Sheets configured | Runs recorded | Latest |
|---|---|---|---|
| team18 | 5 | 15 | `2026-11-30:ASSIGNMENT_0900:T18` 09:00:08 OK |
| team19 | 3 | 1 | `2026-11-30:ASSIGNMENT_0900:T19` 12:16:24 OK |
| team22 | 3 | 1 | `2026-11-30:ASSIGNMENT_0900:T22` 12:12:45 OK |
| team23 | 5 | 1 | `2026-11-30:ASSIGNMENT_0900:T23` 12:18:49 OK |

Only Team 18 has a registered Windows trigger; 19/22/23 were run
manually. Ownership of each job, and why no race exists, is in
`TEAM_APPS_SCRIPT_INSTALL.md` §6. Installing the Apps Script adds **no**
scheduled work, so it cannot collide with the 09:00 run.

---

## 7 — Outstanding, and what is still not known

### Access blockers

| # | Blocker | Who clears it |
|---|---|---|
| 1 | Apps Script API off / `script.projects` scope not granted — **the reason every "live project" row above is NOT VERIFIED** | workbook owner (runbook §0) |
| 2 | No browser automation and no CDP endpoint in this session, so the Apps Script editor, its trigger list and its **execution history** cannot be opened | — |

### Authorisations

| # | Needed before | Who |
|---|---|---|
| 3 | pasting any file into a live workbook | project owner |
| 4 | a request row becoming a submission | a `publish_profile` entry **and** an approved publisher |
| 5 | treating `TMP-19-/22-/23-` as issuable | management sign-off; `PENDING` in all three configs |
| 6 | treating the 09:00 cutoff as these teams' rule | an arrival-time study; `INHERITED_FROM_TEAM18_NOT_INDEPENDENTLY_VERIFIED` |

### Not verified, and not claimed

* Whether any function in the live Team 18 project has **ever executed** —
  the Executions page was not reachable. The only execution fact measured
  is negative: `setupTeam18Sheet` has not run (0 protected ranges).
* What `Code.gs` and `team18_manual_publish.gs` contain.
* Whether any trigger is installed on any of the four workbooks.
* Whether teams 19/22/23 have bound projects at all. No standalone
  project exists for them; a bound one cannot be seen from here.

### Recommended order once the API is on

1. Read `team18_manual_publish.gs` and `Code.gs` — Finding A.
2. List the triggers and the execution history on all four workbooks.
3. Decide Finding B for DM (one line).
4. Then, and only then, consider installing the generated files.
