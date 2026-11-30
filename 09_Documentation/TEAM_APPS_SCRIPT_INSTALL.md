# Teams 19, 22, 23 — Apps Script installation runbook

**Nothing in this file has been run.** Every step needs a signed-in Google
browser session as the workbook owner. It cannot be automated from this
machine, and the reason is in §0.

The source files are generated and tested:

| Evidence | Command | Result (2026-11-30) |
|---|---|---|
| The files match their generator | `python automation/generate_team_apps_script.py` | up to date |
| The text is right | `python -m pytest 06_QA/tests/test_team_apps_script.py -q` | **96 passed** |
| The code RUNS and reports this team's identity | `node 06_QA/tests/gs/test_team_queue_validation_gs.js` | **96 passed** |
| Nothing else broke | `python -m pytest 06_QA/tests -q` | **2831 passed, 5 skipped** |

Those are sandbox runs against the fake sheet in
`06_QA/tests/gs/fake_sheet.js`. **No Google spreadsheet was opened and
nothing was published.** A sandbox pass is not a deployment.

---

## 0 — Why this is a runbook and not a script

The Apps Script API cannot be used from this PC, so the project contents,
the installed triggers and the execution history cannot be read or written
programmatically:

| Checked | Finding |
|---|---|
| OAuth scope on the stored token | `auth/spreadsheets` **only** (`automation/google_credentials.py`, `SCOPES`) |
| `script.projects` scope | not granted |
| "Google Apps Script API" toggle | not verifiable from here; set per user at <https://script.google.com/home/usersettings> |
| `clasp` | not installed |
| Chrome DevTools endpoint on `127.0.0.1:9222` | not listening |
| Standalone script projects in Drive | **5**, none named for EOD or any PH team |

A **container-bound** project does not appear in a Drive search for
`mimeType = 'application/vnd.google-apps.script'`, so that last row is
not evidence that no project exists — only that no *standalone* one does.

### To lift the blocker

1. At <https://script.google.com/home/usersettings>, turn **Google Apps
   Script API** on, signed in as the workbook owner.
2. Add `https://www.googleapis.com/auth/script.projects.readonly` to
   `SCOPES` in `automation/google_credentials.py`.
3. Re-consent: `python automation/google_credentials.py --authorize`.
4. Read a project with `script.projects.getContent`; its `scriptId` for a
   bound project is on the spreadsheet's **Extensions → Apps Script** URL.

Until step 1 is done by the owner, every row of the audit that depends on
reading the live project stays **NOT VERIFIED**. Do not record it as PASS.

---

## 1 — What to install, and what must not be

Four files per team. Create the project **bound to that team's own
workbook** — never a standalone project, and never one shared between
teams.

| Apps Script file | Paste from | Functions |
|---|---|---|
| `CheckpointConfig.gs` | `09_Documentation/<team>_checkpoint_config.gs` | 1 |
| `QueueValidation.gs` | `09_Documentation/<team>_queue_validation.gs` | 32 |
| `QueueRequest.gs` | `09_Documentation/<team>_queue_request.gs` | 13 |
| `Menu.gs` | `09_Documentation/<team>_queue_validation_menu.gs` | 2 |

where `<team>` is `team19`, `team22` or `team23`.

**Do not install these**, for the reasons the generator prints:

| Not installed | Why |
|---|---|
| `team18_queue_publish.gs` | the HTTPS API it calls is not deployed and should not be: the only database credential available is write-capable on the table that stores publisher authorisation itself |
| `team18_0900_checkpoint.gs` | the live checkpoint is the Python engine; a second scheduled run would double-spend the run key. It is also the only candidate file containing `SpreadsheetApp.openById`, which is how a script reaches **another** workbook |
| `team18_1500_eod.gs` | same |
| `team18_sheet_setup.gs` | never run on the live Team 18 workbook (0 named ranges, 0 protected ranges), so there is no validated behaviour to port |

### Three things that would break another team

* **Never paste one team's file into another team's project.** All three
  teams' `queue_validation` declares the same 70 globals, because all
  three are derived from one source. Apps Script allows a duplicate
  declaration and silently runs the last one.
* **One `onOpen` and one `onEdit` per project.** Only the `Menu.gs` file
  declares them. If the project already has an `onOpen`, merge the call
  rather than adding a second declaration — see §3.
* **Never install a `dm_*` file next to a `team*` file.** The DM set
  collides with the Team 18 set on all 70 symbols.

---

## 2 — Install

1. Open the team's workbook → **Extensions → Apps Script**. This creates
   the bound project.
2. Rename the project to `Team 19 Queue` (or 22 / 23).
3. Add each file with **+ → Script**, paste, and **Ctrl+S** after each.
4. Reload the spreadsheet. The **Task Queue** menu appears.

Check the install from the menu: **Task Queue → Check menu wiring**. It
names every target it cannot resolve. Expect it to report the three
`pub*` publishing targets as **missing** — they are deliberately not
installed.

---

## 3 — If the project already has an `onOpen`

Do not add a second one. Delete the `onOpen` from the pasted `Menu.gs`
and add one line to the existing one:

```javascript
function onOpen() {
  // ... whatever is already here ...
  qvAddMenu(SpreadsheetApp.getUi());   // adds the Task Queue menu
}
```

Same for `onEdit` — call `qvOnEdit(e)` from the existing handler.
`qvOnEdit` is the simple-trigger entry point and needs no installable
trigger.

---

## 4 — Triggers

**Install none.**

The two time-driven triggers that exist in the Team 18 Apps Script source
belong to `team18_0900_checkpoint.gs` and `team18_1500_eod.gs`, which are
not installed here. The 09:00 and 15:00 checkpoints for every team are
run by the **Python engine on Windows Task Scheduler**, and a second
scheduled run would spend the same run key twice.

`onOpen` and `onEdit` are *simple* triggers: they work from the source
alone and need nothing installed.

---

## 5 — Authorisation still outstanding

Record these as outstanding, not as done:

| # | Needed before | Who |
|---|---|---|
| 1 | reading the live project, its triggers or its execution history | workbook owner — turn on the Apps Script API (§0) |
| 2 | pasting any file into a live workbook | project owner's go-ahead; CLAUDE.md forbids publishing to Google without it |
| 3 | a request row becoming a real submission | a `collector.publish_profile` entry **and** an approved publisher in `config/<team>_pilot.json → publishers.entries`, which is `[]` for all three |
| 4 | management sign-off on the Task ID namespace | `task_id_prefix.management_signoff` is `PENDING` in all three pilot configs |

### What item 3 means in practice

`collector.publish_profile` holds `team18` and `dm` only, and it
**refuses an unknown team** rather than falling back to Team 18:

```
>>> publish_profile.get_profile("team19")
PublishProfileError: unknown team 'team19'; configured: ['dm', 'team18']
```

That is fail-closed and deliberate. So the **Publish Selected Task**
menu item on a team-19 workbook appends a row to `Publish Requests` and
nothing processes it. The lead sees `PUBLISH_REQUESTED` and no BP Ref.
The generated file header says so.

Tell the lead this before installing, or the button looks broken.

---

## 6 — Division of labour: Apps Script vs Python

The thing that prevents duplicate publishing and conflicting writes.

| Job | Owner | Evidence |
|---|---|---|
| Validate a queue row as the lead types | **Apps Script** (`onEdit` → `qvOnEdit`) | writes cell backgrounds and `[VALIDATION]` notes only |
| Validate before publishing | **both** — same rules | `QV_RULES` mirrors `collector.queue_rules`; `test_queue_rules_gs_parity.py` fails on drift |
| Record a publish *request* | **Apps Script** | appends one row to `Publish Requests`; a click is a request, not a publication |
| Turn a request into a submission | **Python** (`publish_request_worker.py`) | needs a publish profile and an approved publisher |
| 09:00 assignment checkpoint | **Python** (`run_live_checkpoint.py --team <t> --checkpoint 0900`) | Windows Task Scheduler |
| 15:00 EOD checkpoint | **Python** | Windows Task Scheduler |
| Build or protect the workbook structure | **Python** | `team18_sheet_setup.gs` has never been run anywhere |

**No function is owned by both.** The Apps Script never writes a cell
value, so it cannot conflict with a checkpoint write:
`qvAssertWritable_` throws on any column outside the twelve mandatory
ones, keeping `Task ID`, `BP Ref`, `Sync Status`, `Current Status` and
the two formula columns out of its reach.

### Why there is no race with the 09:00 run

The run key carries the team: `2026-11-30:ASSIGNMENT_0900:T19`. Each
team's run is a separate key against a separate workbook, and only a
successful run spends its key. As at 2026-11-30 only **Team 18** has a
registered Windows trigger; teams 19, 22 and 23 have been run manually
(one `OK` run each, 2026-11-30 12:12–12:18 +05:30).

Installing the Apps Script adds **no** scheduled work, so it cannot
collide with the 09:00 job.

---

## 7 — Backing out

Delete the pasted files from the project, or delete the project. Nothing
to undo elsewhere: these files write no cell value, create no named or
protected range, and register no trigger. Any `[VALIDATION]` notes and
background colours already written are cleared by
**Task Queue → Clear highlights**.
