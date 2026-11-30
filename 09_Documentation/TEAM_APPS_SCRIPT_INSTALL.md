# Teams 19, 22, 23 — Apps Script installation runbook

> ## INSTALLED 2026-11-30
>
> All three were installed through the API by
> `automation/install_team_apps_script.py`, not by hand. The manual
> procedure in §2 is kept as the fallback and as the record of what was
> done.
>
> | Team | Project | Files | `parentId` | Verify |
> |---|---|---|---|---|
> | 19 | `Team 19 Queue` | 5 | its own workbook | **5/5 byte-identical** |
> | 22 | `Team 22 Queue` | 5 | its own workbook | **5/5 byte-identical** |
> | 23 | `Team 23 Queue` | 5 | its own workbook | **5/5 byte-identical** |
>
> All three `parentId`s are distinct. **0 triggers installed, 0 HTTP
> entry points** on each. Team 18 was not touched — its `updateTime` is
> still `2026-11-19T08:53:09.846Z` and it still has 6 files.
>
> Queue round-trip tested live on each (`06_QA/verify_team_queue_roundtrip.py
> --team <t> --live`): a complete row judged `READY_TO_PUBLISH`, a broken
> one judged `INVALID` on both planted defects, every typed cell read
> back, test rows deleted, row count back to 0. **PASS on all three.**
>
> **One step still needs a human:** an API write does not fire `onEdit`,
> and nothing can fire `onOpen` or click a menu. Someone must open each
> workbook once, type in a queue row and click
> **Task Queue → Validate Selected Task**. Then
> `inspect_apps_script.py --processes` will show the `onOpen` and
> `onEdit` executions that prove it live, as it does for Team 18.

Every step below needs a signed-in Google browser session as the workbook
owner, or the installer and its one consent (§0).

The source files are generated and tested:

| Evidence | Command | Result (2026-11-30) |
|---|---|---|
| The files match their generator | `python automation/generate_team_apps_script.py` | up to date, 15 files |
| The text is right | `python -m pytest 06_QA/tests/test_team_apps_script.py -q` | **105 passed** |
| The code RUNS and reports this team's identity | `node 06_QA/tests/gs/test_team_queue_validation_gs.js` | **96 passed** |
| Nothing else broke | `python -m pytest 06_QA/tests -q` | **2840 passed, 5 skipped** |

Those are sandbox runs against the fake sheet in
`06_QA/tests/gs/fake_sheet.js`. **No Google spreadsheet was opened and
nothing was published.** A sandbox pass is not a deployment.

---

## 0 — What is now readable, and what still is not

**Updated 2026-11-30: the read blocker is LIFTED.** The owner turned on
the Google Apps Script API, and `automation/inspect_apps_script.py` reads
a project, its files, its deployments and its execution history:

```
python automation/inspect_apps_script.py --processes            # what has run
python automation/inspect_apps_script.py --script-id <ID>        # files
python automation/inspect_apps_script.py --script-id <ID> --deployments
```

The credential is read-only — three read scopes, no `script.projects`
write scope — so **it cannot install a file, a trigger or a deployment.**
Installation below is still a human act, by design and not by accident.

Find a bound project's id from **Extensions → Apps Script**: the editor
URL contains it. Or run `--processes` with no id, which lists every
project that has ever run, with its id.

**Two things remain unreadable through any API**, so do not report them
as verified:

- **Script properties** (`PH_PUBLISH_API_URL`, `PH_PUBLISH_API_TOKEN`).
  No endpoint exposes them. Look in the editor: Project Settings →
  Script Properties.
- **The installed-trigger list.** The API has no triggers endpoint.
  Existence can only be *inferred* from execution history: a
  `TRIGGER`/`TIME_DRIVEN` execution proves one exists; none appearing is
  consistent with none but is not proof.

### Historical — why the first pass could not do this

The Apps Script API could not be used at all, so project contents,
triggers and execution history were unreadable:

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

**Five** files per team. Create the project **bound to that team's own
workbook** — never a standalone project, and never one shared between
teams.

| Apps Script file | Paste from | Functions |
|---|---|---|
| `appsscript.json` (**replace**) | `09_Documentation/<team>_appsscript.json` | — |
| `CheckpointConfig.gs` | `09_Documentation/<team>_checkpoint_config.gs` | 1 |
| `QueueValidation.gs` | `09_Documentation/<team>_queue_validation.gs` | 32 |
| `QueueRequest.gs` | `09_Documentation/<team>_queue_request.gs` | 13 |
| `Menu.gs` | `09_Documentation/<team>_queue_validation_menu.gs` | 2 |

where `<team>` is `team19`, `team22` or `team23`.

The manifest is **not optional**. A new project takes its `timeZone` from
the creating user's locale, and the Team 18 workbook was measured at
`America/Los_Angeles` — so the default is known to be wrong here, and a
wrong project zone makes `new Date()` read a different day. The live Team
18 project pins `Asia/Colombo`; these match it.

To see `appsscript.json` at all: **Project Settings** (the gear) → tick
*"Show appsscript.json manifest file in editor"*.

**Do not install these**, for the reasons the generator prints:

| Not installed | Why |
|---|---|
| `team18_queue_publish.gs` | the HTTPS API it calls is not deployed and should not be: the only database credential available is write-capable on the table that stores publisher authorisation itself |
| `team18_0900_checkpoint.gs` | the live checkpoint is the Python engine; a second scheduled run would double-spend the run key. It is also the only candidate file containing `SpreadsheetApp.openById`, which is how a script reaches **another** workbook |
| `team18_1500_eod.gs` | same |
| `team18_sheet_setup.gs` | **is not in the live project at all** (verified 2026-11-30), so it has never run anywhere and there is no validated behaviour to port |
| `team18_manual_publish.gs` | exists ONLY in the live Team 18 project — no repo copy, no generator, no test. It writes Task ID, BP Ref and Sync Status (the three columns `qvAssertWritable_` protects), holds a Bearer token in script properties, hard-codes `TMP-18-`, and carries its own objective rule. **0 executions** and unreachable from the menu. See `APPS_SCRIPT_AUDIT_2026-11-30.md` §4 |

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
2. Rename the project to `Team 19 Queue` (or 22 / 23). *(The live Team 18
   project is still called `Untitled project` — don't repeat that.)*
3. Project Settings → show the manifest, then replace `appsscript.json`
   with the generated one.
4. Add each `.gs` with **+ → Script**, paste, and **Ctrl+S** after each.
   The default `Code.gs` can hold the menu file — that is exactly what
   the live Team 18 project does.
5. Reload the spreadsheet. The **Task Queue** menu appears.

Afterwards, confirm it from outside the editor:

```
python automation/inspect_apps_script.py --script-id <new ID>
python automation/inspect_apps_script.py --processes --script-id <new ID>
```

The second is the real check — an `onOpen` execution means the menu
actually ran, rather than the file merely being present.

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

**Verified 2026-11-30:** the live Team 18 project has **no installed
trigger**. Of its 69 recorded executions, every one was started by a
simple trigger (`onOpen`/`onEdit`) or a menu click — not one by
`TRIGGER` or `TIME_DRIVEN`. Match that.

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
