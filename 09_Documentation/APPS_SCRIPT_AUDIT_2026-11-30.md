# Apps Script audit — Teams 18, 19, 22, 23

**Date:** 2026-11-30
**Status:** **access blocker LIFTED.** The live Team 18 project has been
read through the Apps Script API. Everything below marked VERIFIED is
measured, not inferred.
**Supersedes:** §4 of `QA_AUDIT_2026-11-30_MULTI_TEAM.md` ("Apps Script
NOT REQUIRED"), and the first pass of this file, which guessed at
`Code.gs` and got it wrong (§2).

| Read with | Value |
|---|---|
| Tool | `automation/inspect_apps_script.py` (read-only, no write scope) |
| Script id | **not recorded here** — CLAUDE.md line 24 forbids committing ids. Get it from Extensions → Apps Script, or `--processes` with no id |
| Scopes | `script.projects.readonly`, `script.processes`, `script.deployments.readonly` |

**Nothing was changed.** No file was written to the live project, no
trigger installed, no deployment created, no publishing enabled. The
production Sheets token and the Python scheduler are untouched.

---

## 1 — The correction, now settled by measurement

The earlier conclusion was that no Apps Script existed. It is **wrong**,
and the project is **container-bound**:

| Field | Value |
|---|---|
| `parentId` | **present**, and equal to the operational Team 18 workbook id held in `config/team18_pilot.json` (git-ignored). Not reproduced here |
| Bound? | **CONTAINER-BOUND** (a `parentId` is what makes it so) |
| Created | 2026-11-18T06:46:20Z |
| Last updated | **2026-11-19T08:53:09Z** — untouched for 11 days |
| Title | `Untitled project` |

Why the two earlier measurements could not have shown this, both of which
were correct in themselves:

- A Drive search for `mimeType = 'application/vnd.google-apps.script'`
  lists only **standalone** projects. A bound project is a child of the
  spreadsheet and never appears. (Re-confirmed: 5 standalone, none for
  any PH team.)
- `0 protected ranges` proves only that **`setupTeam18Sheet` never ran**.
  Now settled completely: `team18_sheet_setup.gs` **is not in the project
  at all**, so it could not have run.

---

## 2 — What is actually in the live project (VERIFIED)

Six files. The repo comparison ignores CRLF, which git introduces on
checkout:

| Live file | Bytes | Fns | vs repository |
|---|---|---|---|
| `Code` | 2386 | 2 | **byte-identical to `team18_queue_validation_menu.gs`** |
| `appsscript` (JSON) | 120 | — | not in the repo — **gap now closed**, see §5 |
| `team18_manual_publish.gs` | 6037 | 2 | **NOT IN THE REPOSITORY** — Finding A |
| `team18_queue_publish` | 11548 | 8 | **byte-identical** |
| `team18_queue_request` | 17207 | 11 | **older** — repo has 2 more functions |
| `team18_queue_validation` | 41782 | 30 | **older** — repo has 2 more functions |

### Correction to the first pass

`TEAM18_APPS_SCRIPT_INSTALL.md` §2 says to paste `team18_sheet_setup.gs`
into `Code.gs`, and the first pass of this audit reasoned from that that
`Code.gs` was *probably* the setup script. **It is not.** `Code.gs` is
the menu/trigger file — `onOpen → qvAddMenu`, `onEdit → qvOnEdit` — and
is byte-identical to the repo's `team18_queue_validation_menu.gs`. The
runbook's instruction was never followed, which is consistent with the
setup script being absent and 0 protected ranges.

### The live project is BEHIND the repository

Four functions exist in the repo and **not** in the live project:

| Missing from live | What it does |
|---|---|
| `qvNamespace_` | reads `taskIdPrefix` / `taskIdIssuing` from the checkpoint config |
| `qvTaskIdNote_` | the Task ID note — **the cross-team guard** ("belongs to another queue") |
| `prqSelectedTaskId_` | resolves the selected row's Task ID |
| `prqTz_` | the configured timezone (live hard-codes `'Asia/Colombo'` inline) |

There is also **no `team18_checkpoint_config.gs`** in the live project.

So the live Team 18 queue **has no Task ID namespace awareness and no
cross-team Task ID check**. That is the `CONTRACT.md` §1.7 work, which
postdates the project's last update of 2026-11-19. Consistent, and a real
Team 18 gap — recorded here, **not fixed**, because changing the live
project needs approval.

---

## 3 — Execution evidence (VERIFIED)

The question the brief insisted on: *do not assume functions work because
files exist.* **69 executions**, all `COMPLETED`, within Apps Script's
~30-day retention:

| Function | Started by | Runs | Verdict |
|---|---|---|---|
| `onEdit` | `SIMPLE_TRIGGER` | **36** | **WORKING IN PRODUCTION** |
| `onOpen` | `SIMPLE_TRIGGER` | **29** | **WORKING IN PRODUCTION** |
| `qvValidateSelected` | `MENU` | **2** | **WORKING IN PRODUCTION** |
| `prqRequestSelected` | `MENU` | **2** | **WORKING IN PRODUCTION** |
| `publishSelectedTask` | — | **0** | **NEVER RUN** |
| anything | `TRIGGER` / `TIME_DRIVEN` | **0** | **no installed trigger** |

So the validator, the menu and the request path are **not** untested
theory — they have been exercised by real users, most recently
2026-11-24. The earlier "never installed" claim was wrong in the strongest
possible way: it has been running for weeks.

Two further facts:

- **No installed trigger fired, ever.** Only simple triggers
  (`onOpen`/`onEdit`, which need nothing installed) and menu clicks. The
  Apps Script API cannot list triggers, but a time-driven trigger that
  existed and fired would appear here, and none does. The Python
  scheduler remains the only scheduled path.
- **1 deployment, 0 entry points.** The one deployment is the implicit
  `HEAD` every project has, with no `webApp` and no `executionApi`.
  **Nothing is reachable over HTTP.**

---

## 4 — Finding A, resolved: `team18_manual_publish.gs`

Read in full. It is a **complete, parallel publishing path** that the
repository knows nothing about. What it does:

1. Reads `PH_PUBLISH_API_URL` and `PH_PUBLISH_API_TOKEN` from
   `PropertiesService` script properties.
2. `UrlFetchApp.fetch(endpoint, ...)` with `Authorization: Bearer <token>`.
3. On success **writes three cells**: Task ID (col A), BP Ref (col B) and
   `Sync Status = SYNCED` (col N).

### Why that matters

| Concern | Detail |
|---|---|
| **It writes the protected columns** | Task ID, BP Ref and Sync Status are exactly the three `qvAssertWritable_` exists to keep the validator out of. `CLAUDE.md` and `SKILL.md` both state "the Apps Script **writes no cell value**". **That statement is false for the live project.** |
| **It holds a credential path in a spreadsheet** | A Bearer token in script properties is readable by anyone who can open the editor — i.e. anyone with edit access to the workbook. This is the precise thing `test_the_request_script_holds_no_credential` exists to prevent. |
| **It is a second place for rules to live** | Its own objective rule allows only `OBJ-1`, `OBJ-2`, `BOTH`, and its mandatory columns are hard-coded indices `[3,4,5,6,7,8,9,10,11,17,18,19]`. Neither comes from `collector.queue_rules`, so `test_queue_rules_gs_parity.py` does not police it. |
| **It hard-codes Team 18** | `/^TMP-18-\d+$/`. Copied to another team it would reject that team's own ids. |
| **It bypasses the request/worker split** | The whole point of that split is that a click is a request, not a publication. This publishes synchronously from the sheet. |

### Why it is nevertheless not an active risk today

| Mitigation | Evidence |
|---|---|
| **Never executed** | 0 runs in the retention window |
| **Unreachable from the UI** | the live menu's "Publish Selected Task" targets **`prqRequestSelected`**, not `publishSelectedTask`. No menu item, and `Code.gs`'s `onOpen` only calls `qvAddMenu` |
| **Inert unless configured** | it throws "Secure publishing API is not configured" unless both script properties are set. **Whether they are set is NOT VERIFIABLE** — the API exposes no way to read script properties |
| **Nothing to call** | `team18_queue_publish.gs`'s own header says the HTTPS API is not deployed; no entry point exists anywhere |

It is also, in fairness, **carefully written**: `LockService` against
double-clicks, an optimistic-concurrency check that the row did not change
during publishing, refusal to overwrite an existing BP Ref, and a
post-write read-back before reporting success.

### Recommendation

**Delete it, or document and test it. Do not leave it as it is.** It is
dormant, unreachable and unmanaged — which is the state in which someone
sets two script properties a year from now and publishes outside every
gate the rest of the system is built on. **Not ported to any new team**,
and a test enforces that. Deciding Team 18's copy needs approval and is
**outstanding**.

---

## 5 — Missing functionality in the generated 19 / 22 / 23 scripts

Measured against what the live project actually contains.

| Live Team 18 has | In the generated team sets? |
|---|---|
| menu / `onOpen` / `onEdit` (`Code.gs`) | **yes** — `<team>_queue_validation_menu.gs`, same content |
| `team18_queue_validation` | **yes, and NEWER** — 32 fns vs the live 30 |
| `team18_queue_request` | **yes, and NEWER** — 13 fns vs the live 11 |
| checkpoint config | **yes** — the live project has none at all |
| `appsscript.json` manifest | **was missing — NOW ADDED** |
| `team18_queue_publish` | **no, deliberately** — never run, API not deployed |
| `team18_manual_publish.gs` | **no, deliberately** — §4 |

### The one real gap found, and closed

`appsscript.json`. The live project pins `timeZone: "Asia/Colombo"` and
`runtimeVersion: "V8"`. A **new** bound project takes its zone from the
creating user's locale, and the Team 18 workbook itself was measured at
`America/Los_Angeles` on 2026-11-16 — so the default is *known* to be
wrong here, and a wrong project zone makes `new Date()` read a different
day.

`generate_team_apps_script.py` now emits `<team>_appsscript.json` from
each team's configured zone. `oauthScopes` is deliberately absent,
matching the live manifest: Apps Script then infers the narrowest set
from the code present (Spreadsheet, Ui), and since nothing ported calls
`UrlFetchApp`, no `external_request` scope arises.

The queue files themselves were never at risk — `prqTz_` passes an
explicit zone to `Utilities.formatDate` — so this closes the gap for
everything that is not them.

### Net position

The generated sets are a **superset** of the live Team 18 queue
functionality, minus the two publishing files that are deliberately
excluded. Teams 19/22/23 would start with the cross-team Task ID guard
that **Team 18 does not currently have**.

---

## 6 — Test results

| Command | Result |
|---|---|
| `python -m pytest 06_QA/tests -q` | **2840 passed, 5 skipped** |
| `python -m pytest 06_QA/tests/test_team_apps_script.py -q` | **105 passed** |
| `node 06_QA/tests/gs/test_team_queue_validation_gs.js` | **96 passed, 0 failed** |
| `node 06_QA/tests/gs/test_queue_validation_gs.js` | **112 passed, 0 failed** |
| `node 06_QA/tests/gs/test_checkpoint_config_gs.js` | **30 passed, 0 failed** |
| `python automation/generate_team_apps_script.py` | up to date, 15 files |

Sandbox runs against `fake_sheet.js`. No Google spreadsheet was written.

One of my own tests failed first and the code was right: it banned the
string `publishSelectedTask` anywhere in a generated file, but
`qvPublishClientPresent_`'s comment names it to explain the bug the guard
exists for. Narrowed to banning a **declaration** or a **menu target**.

---

## 7 — Python scheduler: unchanged and verified

No Python runner was modified.

| Task | State | Last run | RC | Next |
|---|---|---|---|---|
| `Team18_Daily_0900_Validation` | Ready | 2026-11-30 13:39 | **0** | 2026-12-01 09:00 |
| `Team18_Central_Queue_Publisher_0830` | Ready | 2026-11-30 08:35 | 3 | 2026-12-01 08:30 |

RC=3 is the designed intake code for "a row is owed an action".

The Apps Script scopes were added **additively**: `SCOPES` is still
`["auth/spreadsheets"]` and the production token file is untouched, with
the wider set in `AUDIT_SCOPES` and its own token. That is deliberate —
`_oauth_credentials` refuses to open a browser on an automated run, so a
token that no longer covered the production scopes would have made the
09:00 job fail until a human re-consented.

**No installed Apps Script trigger exists**, so there is no second
scheduled run of any checkpoint and no race. Installing the generated
files adds no scheduled work.

---

## 8 — Remaining deployment steps

| # | Step | Needs | State |
|---|---|---|---|
| 1 | Paste 5 files into each team's bound project | project owner's go-ahead | **not done** |
| 2 | Replace each new project's `appsscript.json` with the generated one | same | **not done** |
| 3 | Install triggers | — | **none to install**, by design |
| 4 | Enable publishing for 19/22/23 | a `publish_profile` entry **and** an approved publisher | **blocked, by design** |
| 5 | Management sign-off on `TMP-19-/22-/23-` | management | **PENDING** |
| 6 | Measure these teams' own 09:00 cutoff | an arrival-time study | `INHERITED…NOT_INDEPENDENTLY_VERIFIED` |

Procedure: `TEAM_APPS_SCRIPT_INSTALL.md`.

### Decisions owed on Team 18 (not actioned — approval required)

| # | Decision | Why it matters |
|---|---|---|
| A | What to do about `team18_manual_publish.gs` | §4. Dormant, unreachable, unmanaged, writes protected columns, holds a token path |
| B | Whether to bring the live project up to the repo | it lacks the cross-team Task ID guard (`qvTaskIdNote_`, `qvNamespace_`) and has no checkpoint config |
| C | Correct `CLAUDE.md` / `SKILL.md` | both say the Apps Script "writes no cell value"; `publishSelectedTask` does |
| D | Are `PH_PUBLISH_API_URL` / `PH_PUBLISH_API_TOKEN` set? | **not verifiable through the API.** Someone must look in the editor under Project Settings → Script Properties |
| E | Name the project | it is called `Untitled project` |
| F | The DM staff-name leak | one substitution-table entry in `generate_dm_apps_script.py` |
| G | **The operational spreadsheet id is committed in 8 `automation/*.py` files** as a `TEAM18_ID` / `SOURCE_ID` literal (`backup_team18_workbook.py`, `migrate_team18_workbook.py`, `run_ph_evidence.py`, and five others). CLAUDE.md line 24 forbids exactly this. Pre-existing, found while checking this audit's own text; not changed here because those are live migration scripts | move them to `config/team18_pilot.json` like everything else |

### Still not verified

* **Script properties** — no API exposes them. Decision D.
* **Installed triggers** — the API cannot list them. Inferred absent from
  69 executions containing no trigger-started run; strong, not conclusive.
* **Whether 19/22/23 have bound projects.** No standalone project exists
  for them, and a bound one is invisible until someone supplies its id
  the way the Team 18 id was supplied here.
* **Executions older than ~30 days** — outside retention.
