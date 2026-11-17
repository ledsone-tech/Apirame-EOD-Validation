# Team 18 Google Sheet — Phase 1

**Spreadsheet:** `Yarl PH — Utharsika Team Central Task Queue & EOD`
**URL:** https://docs.google.com/spreadsheets/d/<PHASE1_TEST_SHEET_ID>/edit
**Built:** 2026-11-16 · **Branch:** `dev/team18-central-task-queue`
**PostgreSQL:** not touched in this phase.

### Ownership — one manual step still outstanding

| | |
|---|---|
| Current owner | `technicaldigitweb@gmail.com` |
| `apiramedigit@gmail.com` | **Editor** (full edit access, granted 2026-11-16) |
| Wanted | the sheet to live in `apiramedigit@gmail.com` |

The Google connector available here is signed in as `technicaldigitweb`, and
Drive does not let one account create a file inside another account's Drive.
Granting Editor is as far as the API goes — the role list it accepts is
writer, commenter and reader only, with no owner. So the last step is a
browser action, and there are two ways to take it:

**Option A — transfer ownership (recommended; keeps this URL).**
Signed in as `technicaldigitweb`: open the sheet → **Share** → click the
role next to `apiramedigit@gmail.com` → **Transfer ownership** → send.
Then sign in as `apiramedigit` and accept. Same URL, same file, same
history; `technicaldigitweb` is left as an editor and can be removed.

**Option B — copy it across (new URL).**
Signed in as `apiramedigit`: open the sheet → **File → Make a copy**. The
copy is owned by `apiramedigit` from the start. Rename it to drop the
"Copy of", then delete the original from `technicaldigitweb`'s Drive. Note
that a copy does **not** carry the revision history, and any Apps Script
already attached has to be pasted in again.

Option A is cleaner. Do it before running the Apps Script in §1, so the
script is bound to the file in its final home.

A second, disposable spreadsheet was used for the acceptance tests and is
also shared with `apiramedigit@gmail.com`:
`TEST - Team 18 queue - reordered rows + new task (safe to delete)`
— https://docs.google.com/spreadsheets/d/<PHASE1_SCENARIO_TEST_SHEET_ID>/edit
Delete it whenever you like; its results are recorded in §6.

> Spreadsheet ids are redacted as placeholders: CLAUDE.md forbids committing them.
> The live ids are in the git-ignored `config/team18_mywork_sources.json` and in the Apps Script's Script Properties.

---

## 1. Before anyone else opens it — two required steps

### Step 1: run the Apps Script (two minutes)

The sheet works now, but one thing is wrong until you do this: **the time
zone**. `TODAY()` currently reads a day behind Colombo, so the Work Date
column shows the wrong date. The script fixes that and adds the protected
ranges that an .xlsx cannot carry.

1. Open the spreadsheet → **Extensions → Apps Script**
2. Replace the contents of `Code.gs` with
   `09_Documentation/team18_sheet_setup.gs`
3. Save, then **Run → `setupTeam18Sheet`**, and approve the prompt

Leave the `EDITORS` list empty for now. With it empty the script protects
the generated areas in warning-only mode, so you can still work, and it
adds nobody to anything.

### Step 2: decide who may open it

The sheet is currently shared with **nobody**. It stays that way until
Suman confirms each person's identity and e-mail address. Project rule: no
system attributes work to a named person on an unconfirmed identity, and
B-07 is still unresolved — all 24 rows of `ph_holder_staff_map` have
`confirmed_at` NULL.

When identities are confirmed, share from the sheet's own Share button:

| Who | Access |
|---|---|
| Sathees, Utharsika, MD | Editor |
| The five team members | Editor (they need to add their own updates) |
| Apirame | Viewer or Commenter |
| Anyone else | no access |

---

## 2. The eight tabs

| # | Tab | Who edits it | What it is |
|---|---|---|---|
| 1 | Central Task Queue | Sathees, Utharsika, MD | Where tasks are created. The only place a task is born. |
| 2 | Employee Task Updates | the five members | Where each person records their own progress. |
| 3 | 09-00 Assignment QA | nobody — generated | Is everyone set up to work today? |
| 4 | 15-00 EOD Validation | nobody — generated | What can be evidenced at the cutoff? |
| 5 | Priority Task Summary | nobody — generated | What each person should do first. |
| 6 | Escalation History | the subleader | What would be escalated. Nothing is sent. |
| 7 | Validation Errors | nobody — generated | Every problem found, with an owner. |
| 8 | Daily Archive Index | append only | One row per run. Never overwrite a row here. |

Columns shaded grey are formulas. Do not type in them.

---

## 3. For Sathees, Utharsika and MD — publishing a task

Go to **Central Task Queue** and add a row at the bottom.

| Column | What to put |
|---|---|
| **Task ID** | The next number in sequence: `TMP-18-0010`, `TMP-18-0011`, … Never reuse one, even if you delete a row. |
| BP Ref | Leave empty. PostgreSQL fills this in Phase 2. |
| **Assigned To** | Pick from the dropdown. One person per task. |
| **Publisher** | Yourself. |
| **Task Title** | A short name. |
| **Instructions** | What the person should actually do. |
| **Deliverable** | The specific thing you expect back. |
| **Acceptance Criteria** | How anyone can tell it is finished. |
| **Priority** | P0 Critical, P1 High, P2 Normal, P3 Low. For P0, explain why in Instructions. |
| **Assignment Date** | `2026-11-16` |
| **Deadline** | `2026-11-16 17:00` |
| Current Status | `ASSIGNED` |
| Created At | now |
| Sync Status | `PENDING_SYNC` |

**Watch the two right-hand columns.** *Required Fields* turns amber and
says `INCOMPLETE`, and *Missing* names exactly what is absent — for
example `deliverable, acceptance criteria`. A task showing INCOMPLETE is
not a usable assignment. Fix it before telling anyone about it.

A duplicate Task ID turns red. An overdue, still-open deadline turns red.

**What you may not do:** mark a task `VERIFIED_COMPLETED` if it is your own
task. An assigner must not certify their own work as independently
verified.

---

## 4. For the five team members — updating your work

Go to **Employee Task Updates** and add a row.

| Column | What to put |
|---|---|
| Update ID | The next one: `U-0008`, `U-0009`, … |
| **Task ID** | **Pick from the dropdown.** This is the one that matters. |
| **Employee** | Yourself. |
| **Status** | IN_PROGRESS, PARTIAL, BLOCKED, DONE_CLAIMED or NOT_DONE. |
| **Work Notes** | Required for PARTIAL, BLOCKED and NOT_DONE. Say what remains, or what is stopping you. |
| **Proof Link** | For DONE_CLAIMED, a link to the finished work. |
| Updated At | now |

Watch the two right-hand columns. *Validation Result* says `OK` or `CHECK`,
and *Why* tells you what to fix:

- `task id not in the queue` — you picked an id that does not exist
- `this task belongs to Abinaya` — you have updated someone else's task
- `a reason is required` — PARTIAL, BLOCKED or NOT_DONE with no note
- `no proof link - stays REVIEW` — a DONE claim with nothing attached

**`DONE_CLAIMED` is a claim, not a pass.** It never becomes verified work
on its own, and nothing here scores you. A missing update is reported as a
missing update, not as "did no work".

**Always use the Task ID dropdown.** Never count rows. If someone sorts the
sheet, the rows move; the Task ID does not.

---

## 5. For Apirame — reading it as QA

- **Tab 7, Validation Errors**, is the fastest read: everything wrong on
  the other tabs appears here with a rule, a detail and an owner.
- **Tab 4, 15-00 EOD Validation**, keeps its categories apart on purpose.
  `Done Claimed (updates)` and `Proof Links (updates)` count update rows;
  `No Update (tasks)` counts tasks. They are different units and the
  headers say so.
- `No Update (tasks)` only counts a task as updated when **the assignee
  themselves** filed an update against that exact task id. A colleague's
  misfiled update cannot hide a gap. That was a real bug, found by reading
  the live sheet, and §7 records it.
- Nothing on any tab issues a PASS, a FAIL or a score. A test asserts that
  across every cell.
- `Decision` of `NO UPDATE FOUND` is not an accusation. The sheet has no
  way to see work done outside it.

---

## 6. Test evidence

All nine tests from the brief were run against **real Google
Spreadsheets**, not the local file. Two spreadsheets were used: the live
one above, and a disposable copy titled
`TEST - Team 18 queue - reordered rows + new task (safe to delete)`
(`<PHASE1_SCENARIO_TEST_SHEET_ID>`), which holds the same data
with the rows shuffled and one extra task added. Values were read back from
Google, so every figure below is Google's own calculation.

| # | Test | Result | Evidence |
|---|---|---|---|
| 1 | Enter a new task | **PASS** | `TMP-18-0010` for Yathushan appears in the queue |
| 2 | It appears in the queue | **PASS** | Yathushan's Assigned went 1 → 2, Structured 1 → 2 |
| 3 | Update the employee status | **PASS** | `U-0007` PARTIAL recorded against `TMP-18-0010` |
| 4 | The update matches the right stable id | **PASS** | Yathushan's Partial went 0 → 1; nobody else moved |
| 5 | Reorder tasks, nothing re-attaches | **PASS** | With rows shuffled (seed 7), Arudchelvi, Abinaya, Utharsika and Jathisha are **identical in every column**. Only Yathushan differs, because he genuinely gained a task. |
| 6 | Priority ordering | **PASS** | Yathushan `P0 open - start here`; Arudchelvi next task `TMP-18-0003` (P2, earliest deadline 12:00) |
| 7 | Missing required fields flagged | **PASS** | `TMP-18-0007` → `INCOMPLETE`, `missing: deliverable, acceptance criteria` |
| 8 | 09:00 and 15:00 reporting | **PASS** | Both tabs computed for all five people; Jathisha `UNSTRUCTURED`, Abinaya `NO UPDATE FOUND` |
| 9 | Historical records intact | **PARTIAL** | The archive tab is append-only, its header is protected, and `appendArchiveRow` refuses a duplicate run key. **Not yet proven across a refresh**, because Phase 1 has no in-place writer — see §8. |

Plus 34 structural tests in `06_QA/tests/test_team18_workbook.py`.
Whole suite: **516 passed, 4 skipped**.

### The ownership test, in full

The sample data contains `U-0006`: Jathisha filing an IN_PROGRESS update
against `TMP-18-0006`, which belongs to Abinaya. Google computed:

- on the updates tab — `CHECK` / `this task belongs to Abinaya`
- on the errors tab — `E-U006 … UPDATE_VALIDATION … this task belongs to Abinaya`
- on the EOD tab — Abinaya still shows `No Update (tasks) = 1`

That last line is the point. The misfiled update did **not** satisfy
Abinaya's task.

---

## 7. Bugs found by reading the live sheet, and fixed

Three, none of which were visible in the local file:

1. **`Highest Priority` always showed `0`.** `MINIFS` returns 0 over a text
   column. Replaced with ordered `COUNTIFS` tests.
2. **`Structured` could exceed `Assigned`.** Structured counted all of a
   person's tasks, Assigned only the open ones, so a completed task made
   the row contradict itself. Both now count the same population.
3. **A misfiled update masked a real gap.** `No Update` matched on task id
   alone, so Jathisha's update against Abinaya's task made Abinaya look
   updated. It now requires the update to be the assignee's own. This is
   the F-12 failure reappearing inside a spreadsheet formula.

---

## 8. Known limitations

| Limitation | Detail |
|---|---|
| **Time zone** | Until the Apps Script runs, `TODAY()` is a day behind. The Work Date column currently reads 2026-11-15. |
| **No in-place writer** | Phase 1 "refresh" means uploading a new file, which creates a new spreadsheet. Nothing updates the live sheet in place yet, so test 9 is only partly proven. Phase 2's Sheets API writer will update bounded ranges and append to the archive. |
| **Protected ranges** | Carried by the Apps Script, not the .xlsx. Until it runs, the grey columns are shaded but not locked. |
| **Filter views** | The .xlsx carries a basic filter. Saved *filter views* are a Sheets-only feature; create them by hand if wanted. |
| **Task ID is typed by hand** | A publisher types the next `TMP-18-nnnn`. A duplicate turns red immediately, but nothing auto-increments. Phase 2 or an `onEdit` trigger could. |
| **Statuses counted as update rows** | The four claim columns count update rows, not tasks, and say so in their headers. A "latest status per task" roll-up needs a script. |
| **Not shared** | Deliberate. Nobody has access but the owner. |

---

## 9. Rebuilding the workbook

```
python automation/build_team18_workbook.py                     # live layout
python automation/build_team18_workbook.py --no-sample         # empty
python automation/build_team18_workbook.py --shuffle 7 --extra-task
                                                               # test copy
```

Then upload the `.xlsx` to Drive and let it convert. The generator is the
source of truth; never hand-edit the workbook and re-upload it, or the next
rebuild will silently drop the change.
