# Team 18 — validating a task before it is published

Two files, a menu, and one list of rules shared with the backend.

| | |
|---|---|
| Apps Script | `09_Documentation/team18_queue_validation.gs` |
| Its two triggers | `09_Documentation/team18_queue_validation_menu.gs` |
| The rules, in Python | `04_Build/collector/queue_rules.py` |
| Tests | `06_QA/tests/test_queue_rules.py`, `test_queue_rules_gs_parity.py`, `test_queue_validation_gs_suite.py`, `06_QA/tests/gs/` |
| **Installed on the live sheet?** | **No. Nothing has been deployed.** See *Installing it*. |

---

## 1. Why

Utharsika types a task onto `Central Task Queue` and publishes it. Between those
two acts there was one check: the tab's own `Required Fields` formula, which
says `OK` or `INCOMPLETE` and judges nothing but emptiness.

Everything that can be *filled in and still wrong* got through. `Objective =
OBJ-9` reads `OK`. So does a deadline the day before the assignment date, and a
priority typed as `URGENT` instead of picked from the dropdown. Those rows reach
`fn_task_submit`, trip a gate, and are accepted into `person_board_post` and
closed in the same instant with `QUALITY_HOLD`. The employee never sees the
task. Nothing fails loudly.

That is not hypothetical. **BP-294275** was lost exactly that way on 2026-11-18,
and the hold cannot be released — it is set by a `BEFORE INSERT` trigger and no
release function exists for a held `person_board_post`. The task had to be
raised again as a new row, `TMP-18-0003` / **BP-294281**.

So the menu answers, before publishing, the question the backend will ask after:
**may this row go out, and if not, which cell.**

---

## 2. What it checks

### Blocking — these withhold `READY_TO_PUBLISH`

| Check | Rule, and where it comes from |
|---|---|
| All 12 mandatory fields present | `C D E F G H I J K` and `Q R S` on the live tab — `queue_validation.REQUIRED` |
| `Assigned To` is a Team 18 member | the column's **own dropdown**, read at run time |
| `Publisher` is an approved publisher | the column's **own dropdown**, read at run time |
| `Priority` is a label the publisher can map | the 4 coloured bands + legacy `P0`–`P3` — `GoogleQueueReader.PRIORITY_MAP` |
| `Objective` is `OBJ-1`, `OBJ-2` or `BOTH` | MD-094 Q19 — `task_delivery.VALID_OBJECTIVES` |
| `Objective How` is ≥ 20 characters | MD-094 Q19 — `task_delivery.MIN_OBJECTIVE_HOW` |
| `Value £/week` states a value | MD-067 Q2 — a number above zero, minutes/hours saved, or an honest `NOT_MEASURED`. **Zero is not a value.** |
| `Assignment Date` and `Deadline` are real dates | year-first only; `03/04/2026` is **refused, not guessed** |
| `Deadline` is not before `Assignment Date` | the same comparison the `Missing` formula makes |
| `Sync Status`, if set, is one of the four | `task_identity.SYNC_STATES` |

### Warnings — shown, but they never withhold `READY_TO_PUBLISH`

These judge the three instruction fields **together**, and the title, rather
than any single mandatory field. They are the quality gate's own rules, run on
the exact string the publisher will submit, so a warning here is a real
prediction that the task would be held and never delivered.

| Warning | Rule |
|---|---|
| `Instructions` + `Deliverable` + `Acceptance Criteria` under 80 characters | MD-067 Q1, `quality_min_why_chars` |
| the title asks for no action the gate recognises | `engine_config.quality_action_regex` |
| a field carries internal wording (`staff_id`, a table name, an `MD-…` code) | `engine_config.quality_system_language_regex` |

They are warnings and not blocks because **no per-field minimum length has been
approved**. A threshold invented here would reject a lead's genuine entry on this
project's authority rather than the business's. If Utharsika or Suman want any of
them to block, say so and it becomes a one-line change.

### Not checked, and deliberately so

- **No placeholder blacklist.** `TBD`, `-`, `see above` in `Instructions` pass.
  No rule about them has been confirmed, and inventing one would reject real
  entries.
- **No minimum length** on `Instructions`, `Deliverable` or `Acceptance
  Criteria` individually. Same reason.
- **No financial value is ever suggested.** `Value £/week` is a management
  input. The script says it is missing or unusable; it never fills it.

### Verdicts

| Verdict | Meaning |
|---|---|
| `READY_TO_PUBLISH` | complete and valid. **Not an approval to publish** — who may publish is still `task_queue.resolve_publisher`, and the 17:45 pass still decides. |
| `INCOMPLETE` | one or more of the 12 is empty |
| `INVALID` | all 12 filled; at least one holds a value nothing can act on |
| `ALREADY_PUBLISHED` | the row has a BP Ref, or `Sync Status` is `SYNCED`/`SUPERSEDED`. Never `READY_TO_PUBLISH`, whatever the fields say. |
| `CLOSED` | `Current Status` is `VERIFIED_COMPLETED`, `CANCELLED` or `SYSTEM_CLOSED` |
| `BLANK` | not a task row |

---

## 3. What it is allowed to change

**No cell value, anywhere.** Not a Task ID, a BP Ref, a `Sync Status`, a
`Current Status`, a task field, or any employee record. It does not publish and
does not submit.

The only things it writes in the whole spreadsheet are:

- cell **backgrounds** — light red for a failure, light amber for a warning;
- cell **notes** beginning `[VALIDATION]`, saying what is wrong.

and only in **the twelve mandatory columns**. `qvAssertWritable_` throws on any
other column, so `Task ID`, `BP Ref (Phase 2)`, `Current Status`, `Sync Status`
and the two formula columns `O`/`P` cannot be touched even by a later edit to the
file. `Clear Validation Highlights` removes the marks and leaves a note anybody
else wrote alone.

Three independent checks hold that claim:

1. `test_the_apps_script_never_writes_a_cell_value` greps the file for
   `setValue`, `setValues`, `setFormula`, `appendRow`, `insertRow`,
   `setDataValidation` and friends;
2. the fake sheet's `setValue` **throws**, so the Node suite fails if it is ever
   called;
3. the Node suite snapshots every cell before and after validating and asserts
   the two are identical.

The `O`/`P` formulas are read and never written. The script derives every column
from the header row it reads, so it works whatever order the tab's columns are
in — which matters, because the three gate columns were appended to the live
tab's right-hand end after it was built, and that is how the old formula came to
check nine of twelve fields while reporting a confident `OK`.

---

## 4. One list of rules, two validators

The value of the menu is that it predicts the backend. A lead told
`READY_TO_PUBLISH` who then watches the task held at the gate will stop reading
either one.

```
                     collector/task_delivery.py          (the live engine config)
                                  |
                     collector/queue_rules.py            (one definition)
                            /            \
        queue_intake.py  (08:30, 17:45)   team18_queue_validation.gs  (the menu)
                 |                                      |
      eligible_rows -> blockers()        test_queue_rules_gs_parity.py keeps
      -> never submits an INVALID row    the two copies identical
```

`test_queue_rules_gs_parity.py` parses the `.gs` file's `QV_RULES` block and
fails if **any** value differs from the Python one — and
`test_no_rule_is_only_in_the_apps_script` fails if a rule is added to the
spreadsheet side and nowhere else. To change a rule: change
`collector/queue_rules.py`, run the tests, and they will name the block in the
`.gs` to update.

The backend validates again regardless. `queue_intake` classifies every row
before either scheduled pass runs, an `INVALID` row is never promoted to
`PENDING_SYNC`, `eligible_rows` skips it with the reason, and
`task_delivery.preflight` runs the real gate check inside `sync_one` immediately
before submission. The menu is a convenience for the person typing; it is not
the enforcement.

### Duplicate publishing

The menu's part is that it will not call a row with a BP Ref publishable. The
guard that actually prevents a duplicate is unchanged: the idempotency key
`source_ref = TEAM18-QUEUE-<Task ID>`, built only by
`queue_reconcile.source_ref_for` and looked up by
`task_delivery.existing_submission` **before every submission**. One post found →
recover the reference and submit nothing. Two → report for a human. Lookup
unavailable → refuse to submit.

---

## 5. Installing it

**Nothing has been deployed.** These are the steps for a person to take.

### Before you start — check for an existing `onOpen` / `onEdit`

This is the whole safeguard, and it takes a minute.

1. Open the spreadsheet → **Extensions → Apps Script**.
2. In the left-hand file list, open **every** file and search each one for
   `function onOpen` and `function onEdit`.

A second `onOpen` in the same script project does not conflict loudly — the last
one loaded silently replaces the first. So:

- **No `onOpen` and no `onEdit` found** → follow step B below as written.
- **Either one exists** → *skip* file 2 in step B, and instead add one line
  inside the function that is already there:

  ```javascript
  function onOpen() {
    /* ...whatever is already here, untouched... */
    qvAddMenu(SpreadsheetApp.getUi());     // <- add this line
  }

  function onEdit(e) {
    /* ...whatever is already here, untouched... */
    qvOnEdit(e);                            // <- add this line
  }
  ```

### A. Add the validator

1. In the Apps Script editor, click **+** next to *Files* → **Script**.
2. Name it `team18_queue_validation` (the editor adds `.gs`).
3. Paste the whole of `09_Documentation/team18_queue_validation.gs`.
4. **Do not delete or overwrite `Code.gs`** or any other existing file.
5. Save (Ctrl+S).

### B. Add the triggers

1. **+** → **Script**, name it `team18_queue_validation_menu`.
2. Paste the whole of `09_Documentation/team18_queue_validation_menu.gs`.
3. Save.

*(`onEdit` is optional. If it is not wanted, delete the `onEdit` function from
this second file and keep `onOpen`. Nothing else depends on it.)*

### C. Add the publishing client — only if publishing from the sheet is wanted

Validation works without this file. Add it to get the three publishing items in
the menu.

1. **+** → **Script**, name it `team18_queue_publish`.
2. Paste the whole of `09_Documentation/team18_queue_publish.gs`.
3. Save.
4. **Project Settings → Script Properties** → add both:
   - `PH_PUBLISH_API_URL` — `https://<host>`, HTTPS only, no trailing slash
   - `PH_PUBLISH_API_TOKEN` — the bearer token

`qvAddMenu` detects this file and shows `Test API Connection`,
`Check Selected Task (no publish)` and `Publish Selected Task` only when it is
present. Without it the menu shows the four validation items and nothing that
would fail on click.

> **This file makes the project reach the internet.** See the permissions note
> below: it needs a scope the validator alone does not.

### D. Authorise it once

1. Reload the spreadsheet. A **Task Queue** menu appears next to *Help*.
2. **Task Queue → Validate Selected Task.**
3. Google asks for permission. Review and **Allow**.

**Permissions requested** — these are the two the script's code actually needs,
and Apps Script derives them automatically:

| Scope | Why |
|---|---|
| `…/auth/spreadsheets.currentonly` | read this spreadsheet's values and dropdowns, and set cell backgrounds and notes. Only this spreadsheet; the script cannot open another. |
| `…/auth/script.container.ui` | show the menu, the dialog and the sidebar |

No Drive scope and no Gmail scope.

**The validator on its own** makes no external request and does not use
`UrlFetchApp`: it reaches nothing outside the spreadsheet it is bound to.

**With `team18_queue_publish.gs` added (step C), that changes.** That file calls
`UrlFetchApp`, so Apps Script adds a third scope and the consent screen asks for
it:

| Scope | Why |
|---|---|
| `…/auth/script.external_request` | POST to the publishing API named in `PH_PUBLISH_API_URL` |

It is the publishing client, not the validator, that needs it. If the sheet
should never reach outside Google, do not add file C — validation is unaffected.
`pubConfig_` refuses a non-HTTPS URL rather than sending a bearer token in clear
text, and the token is never written to a cell, logged, or shown in a dialog.

`onOpen` and `onEdit` are *simple* triggers: they run as the editing user with no
authorisation prompt, which is why `qvOnEdit` shows no dialog — a simple trigger
is not allowed to, and one that throws would put a red error bar in front of
somebody who was only typing. `qvOnEdit` swallows its own errors for that reason;
the menu items report properly.

### E. Check it on the live tab

Pick a row that is already published — row 5 or row 7 — and run **Validate
Selected Task**. It should read `ALREADY_PUBLISHED` and name the BP Ref. Row 6
should read `INCOMPLETE` and name its six empty fields. Nothing on the tab
changes except the colours and the notes, and **Clear Validation Highlights**
takes those away.

### Rolling it back

Delete the files you added from the Apps Script editor — two for validation, or
three if the publishing client was added. Nothing else in the spreadsheet
depends on them, and no value they wrote has to be undone, because there is
none — only `Clear Validation Highlights` first, if the marks are still on the
tab.

To remove **only** publishing and keep validation: delete
`team18_queue_publish.gs` and reload. The menu drops the three publishing items
by itself; `qvAddMenu` needs no edit. Clearing the two Script Properties also
stops publishing, but leaves the items on the menu where they fail with
"Not configured" instead.

---

## 6. A short guide for Utharsika

**Before you publish a task, check it.**

1. Click any cell on the task's row.
2. **Task Queue → Validate Selected Task.**

You get one of these:

- **`READY_TO_PUBLISH` (green)** — the row is complete and correct. Publish it.
- **`INCOMPLETE` (red)** — a required box is empty. The empty boxes turn light
  red and each one gets a note saying what it needs. Fill them in and validate
  again.
- **`INVALID` (red)** — every box is filled, but one holds something the system
  cannot use. The dialog says exactly which box and why, in plain words. Correct
  it and validate again.
- **`ALREADY_PUBLISHED` (blue)** — this task has already gone out, and the
  dialog shows its BP Ref. **Do not publish it again**: a second one would
  appear twice on the employee's sheet. To change the task, start a new row.

**Amber notes are advice, not a stop.** They tell you what the quality system
will probably say — most often that the instructions are too short to explain
*why* the work matters. A task that is held for that reason never reaches the
employee at all, so they are worth reading, but they do not stop you publishing.

**To check the whole list at once:** **Task Queue → Validate All Pending Tasks.**
A panel opens on the right listing every row and its verdict. It stays open
while you fix things — press **Re-validate** to look again.

**To tidy up:** **Task Queue → Clear Validation Highlights** removes every colour
and note the check added.

**Three things it will never do:** change anything you typed, publish a task, or
fill in a value for you. If `Value £/week` is not known, write `NOT_MEASURED` —
that is accepted, and it is honest. Do not invent a number.

---

## 7. Test results

Run on 2026-11-18. Nothing in any of this touched a Google sheet or a database.

| Suite | Result |
|---|---|
| `06_QA/tests` (whole project) | **1160 passed, 4 skipped** (was 1079) |
| `test_queue_rules.py` | 49 passed — the rules, their verdicts and their provenance |
| `test_queue_rules_gs_parity.py` | 15 passed — the `.gs` and the Python hold identical rules |
| `test_queue_validation_gs_suite.py` | 8 passed — wrapper; skips with a message if Node is absent |
| `test_queue_intake.py` | 29 passed (9 added for the new `INVALID` state) |
| `06_QA/tests/gs/test_queue_validation_gs.js` | **87 checks passed, 0 failed** — the Apps Script executed |

The five cases the brief names, as the Apps Script decided them:

| Case | Verdict | Also asserted |
|---|---|---|
| a valid task | `READY_TO_PUBLISH` | 0 problems, 0 warnings |
| an incomplete task | `INCOMPLETE` | all 6 empty fields named; row number reported; only mandatory columns marked |
| an invalid objective (`OBJ-9`) | `INVALID` | reported against the `Objective` cell; message names `OBJ-1, OBJ-2, BOTH`; `obj-2` lower case is accepted |
| an invalid deadline | `INVALID` | before the assignment date, unreadable, and day-first `03/04/2026` all refused; same-day allowed; real `Date` cells compared too |
| a previously published task | `ALREADY_PUBLISHED` | names the BP Ref, warns against a duplicate, and is never `READY_TO_PUBLISH` even with fields missing |

And the safety assertions:

- every cell value identical before and after validating; exactly one cell
  coloured for a one-problem row, and it is the right one;
- marking `Sync Status`, `Required Fields` or `Task ID` is refused — three
  separate assertions;
- a note a human wrote survives `Clear Validation Highlights`;
- `onEdit` on a column the script does not judge does nothing at all, and a
  malformed event is swallowed rather than thrown;
- a tab missing a required column gets **no verdict**, by design: a validator
  that cannot see a field must not report the row as valid;
- text from a cell cannot inject markup into the dialog.

### Verified against the live tab, read-only

`run_queue_publisher.py --checkpoint 0830` at 12:01 +0530, 2026-11-18. Nothing
was submitted and no sheet cell was written:

```
  CONDITIONS (P7 - none of these is ever skipped silently)
    new tasks with no Task ID   : none
    missing required fields     : TMP-18-0001 (1), TMP-18-0002 (6)
    invalid field values        : none          <- the new condition
    ...
    TMP-18-0001 (Jathisha, NEEDS TO BE DONE) [SYNCED]
      empty  : value £/week
    TMP-18-0002 (Jathisha, URGENT) [SYNC_FAILED]
      empty  : title, deliverable, acceptance criteria, objective, objective how, value £/week
```

The live tab's three rows carry no invalid *value*, so `invalid field values`
is correctly `none`. The empty-field report is unchanged.

### Two defects this work found

1. **An existing fixture was wrong.** `Priority: "URGENT"` — the bare word, not
   the dropdown's band — appeared in two test fixtures. `PRIORITY_MAP` does not
   know that label, so `PRIORITY_MAP.get(..., "TASK")` would have published
   those tasks as ordinary ones however urgent they read on the tab. The new
   rule caught it; the fixtures now carry the band the dropdown writes.
2. **The first draft of the parity test silently compared only eight of the
   twelve rules.** Its brace counter did not skip string literals, and the
   character class `[^}]` inside one of the gate's regular expressions closed
   the `QV_RULES` block three keys early. Every assertion still passed. The
   counter now skips strings, and `test_no_rule_is_only_in_the_apps_script`
   fails if the key list and the comparisons ever diverge again.

---

## 8. Open questions for the task owners

Neither blocks anything; both are inputs this project must not invent.

1. **Should any gate warning block instead?** Today an under-80-character
   detail is a warning. A task held for it never reaches the employee, so there
   is a case for blocking — but no threshold per field has been approved, and
   the decision is Utharsika's and Suman's, not this project's.
2. **Is a placeholder rule wanted?** `TBD` in `Instructions` passes every check.
   If `TBD`, `-` and `see above` should be refused, that list needs to be
   confirmed rather than guessed at here.

Still outstanding from the earlier work, unchanged: Utharsika should confirm or
change `Objective = OBJ-2` and `Value £/week = NOT_MEASURED` on row 7, and row 6
(`TMP-18-0002` / held BP-294275, spent) may want `Current Status = CANCELLED` so
the 08:30 pass stops flagging it.
