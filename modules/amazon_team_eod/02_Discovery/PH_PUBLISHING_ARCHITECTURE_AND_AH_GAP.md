# The PH task-publishing rail, and exactly what AH is missing

Investigated 2026-12-07, read-only. No task was published, no Apps Script was
installed, no production row was written.

---

## 1. How the working PH rail actually works

Five stages. Each one exists in code I read, not in description.

```
 (1) the lead types a task into the team workbook's
     "Central Task Queue" tab                         <- the ASSIGNMENT SOURCE
         |
         |  menu click (bound Apps Script:
         |  team18_queue_request.gs)
         v
 (2) a row on the "Publish Requests" tab,
     state PUBLISH_REQUESTED                           <- an INTENT, not a task
         |
         |  scheduled worker
         |  (collector/publish_requests.py)
         v
 (3) validation + publisher authorisation
     (queue_validation, publisher_registry,
      publisher_identity)
         |
         v
 (4) SELECT staging_ai.fn_task_submit(
         p_staff_id, p_text, p_detail, p_priority,
         p_due_on, p_value_gbp_week, p_bot,
         p_author_llm, p_source_ref, p_objective,
         p_objective_how)                              <- the ONLY write
         |
         |  returns post_id -> row becomes SUBMITTED
         v
 (5) the employee's own "My Work - <name>" sheet
     renders the task from person_board_post
```

### Three details that matter

**A request is not a publication.** `publish_requests.py` says it outright:
the lead's click records an intent, and only `fn_task_submit` returning a
`post_id` makes it a task. The states are `PUBLISH_REQUESTED → PROCESSING →
SUBMITTED | RECOVERED | WRITEBACK_PENDING | FAILED | REJECTED`. They live on
their own tab precisely so a cell can never claim a success the system has
not earned.

**Duplicate prevention is `source_ref`, checked before every submit.**
`fn_task_submit` has no idempotency of its own — call it twice and the
employee sees the task twice. The queue sets
`source_ref = '<TEAM>-QUEUE-<TMP id>'` and `FIND_BY_SOURCE_REF_SQL` is run
first. That is what makes "never twice" true rather than hoped for.

**A submission must name its bot.** `Submission.__post_init__` raises if
`owner_bot` is empty, "because the only default available is another team's".

### The Apps Script is generated, never hand-written

`ebay_*.gs` and `dm_*.gs` are produced from `team18_queue_request.gs` by
`automation/generate_<team>_apps_script.py`, and a QA test regenerates and
compares. The eBay header says why: a hand-edit would give one team different
rules from PH with nothing failing. Four files are deliberately **not**
ported (`queue_publish`, `0900_checkpoint`, `1500_eod`, `sheet_setup`), each
with its reason recorded.

### The My Work column contract

`header_row: 4`, 16 columns. The three the request protects:

| Col | Meaning |
|---|---|
| **A** | `MY UPDATE` — the employee's own status. **The only column that counts as the employee speaking.** |
| **J** | `MY NOTE` — the employee's note. |
| **K** | `PROOF LINK` — the employee's evidence. |

Column I is `Status`, *system-computed, NOT the employee's claim*, and C is
`Ref — BP-<n>`, the stable task identity. So the design already separates what
the system says from what the employee says; A, J and K are the employee's and
nothing may overwrite them, and nothing may write `DONE` into A.

---

## 2. What AH is missing — the five exact gaps

> **Updated 2026-12-07, later the same day.** Four of these five are now
> closed, by authorised work recorded in
> `10_Deployment/AH_QUEUE_PUBLISHING_2026-12-07.md`:
>
> | Gap | Then | Now |
> |---|---|---|
> | **G1** no assignment source | no queue tab existed | **CLOSED** — the AH queue workbook was created from the PH contract (`collector.dm_queue`, 21 columns) with a `Publish Requests` tab beside it. The EOD Register was not touched. |
> | **G2** no authorised publisher | `ah_publishers.json` absent | **CLOSED (operational)** — installed; the committed config still authorises nobody and the overlay authorises only staff 27. Management sign-off PENDING. |
> | **G3** no `team_directory` mapping | 0 Amazon rows | **NOT NEEDED, and that is the finding.** The email→staff_id bridge already existed in six other sources. `registry.team_directory` still holds 0 Amazon rows and was **not** written to. The gap was in where we looked, not in the data. |
> | **G4** AH not in the engine | 7 profiles, no `ah` | **CLOSED** — registered additively in `team_profile`, `publish_profile`, `task_id_namespace` (`TMP-AH-`, APPROVED) and the Apps Script generator. The seven survived: that suite went 3534 → 3567 passed, 5 skipped, every new test AH's own. |
> | **G5** no delivery config | absent | **PREPARED, OFF** — `ah_delivery.json` exists with `enabled` false, no `approved_by`/`approved_at` and a null `dsn`. |
>
> What is still missing is not on this list: **a task**. The queue tab is
> empty, and a `Publish Requests` row can only be created by the lead's own
> click, because Apps Script writes `Session.getActiveUser().getEmail()` into
> `Requested By`. Writing that row ourselves would forge the one signal the
> design exists to protect.

### The gaps as first found

| # | Gap | Evidence, read 2026-12-07 |
|---|---|---|
| **G1** | **No authoritative assignment source.** | The AH EOD Register has **one tab**, `Amazon Team`. No `Central Task Queue` tab and no `Publish Requests` tab exist for AH in any workbook. The validation workbook's `02 CENTRAL TASK QUEUE` is **my read-only report**, not a lead-entry surface. |
| **G2** | **No authorised publisher.** | `~/.eod_secrets/ah_publishers.json` absent. Overlays exist for team18, team19, team20, team22, team23, dm, ebay. **Creating that file IS the approval** — it is not ours to create. |
| **G3** | **No `team_directory` mapping.** | `registry.team_directory`: 24 rows, `Inventory` 4 and `PPC` 20. **0 Amazon rows.** That table is the email→staff_id bridge delivery needs. |
| **G4** | **AH not registered in the engine.** | `publish_profile._PROFILES`: 7 profiles, no `ah`. `task_id_namespace.declared_namespaces()`: no `ah`. |
| **G5** | **No delivery config.** *(Revised 2026-12-07: the My Work sheets DO exist - see below. What is missing is `ah_delivery.json` and the publisher approval, not the sheets.)* | No `ah_delivery.json`. `config/ah_mywork_sources.json` is now written and confirmed from `v_person_links`. |

### On "do Amazon employees already have My Work sheets?" — ANSWERED

**All five exist, and were verified on 2026-12-07.** My earlier answer here
said MISSING. That was wrong, and the reason it was wrong is worth keeping:
I searched Drive, found nothing, and reported the absence. But this account
sees only what is shared with it, and the sheets are reachable by id without
appearing in its search results. **The authoritative registry is
`staging_ai.v_person_links`** (114 rows; `staff_id, name, sheet_url,
live_page_url, link_sent_at`), and all five AH staff are in it, links sent
2026-10-26/27. There is no table called `mywork_sheet_state`.

Every sheet was opened read-only: one tab each, frozen at row 4, header on
row 4. **Delivery is already working**: every `BP-<n>` ref on a sheet
resolves to a `person_board_post` row whose `staff_id` matches that
employee - 8 of 8, no mismatches. Staff 27 and 176 show only `BP-MSG`
because they have **0 open posts**, not because delivery is broken.

The sheets pull from a Supabase edge function plus a bound Apps Script web
app. This project does not push to them, and must not.

#### Two layouts, not one — the hazard this turned up

| | staff 27 | staff 30, 37, 164, 176 |
|---|---|---|
| layout | `MY_UPDATE_16COL` (the PH contract) | `MY_ANSWER_11COL` |
| **Ref** | **C** | **B** |
| A | MY UPDATE (the employee's) | MY ANSWER (the employee's) |
| J | MY NOTE | MY FEEDBACK — *proof goes in here* |
| **K** | **PROOF LINK** | **TEAM LEADER** |

A writer that assumed one layout for the team would put a proof link into
the **team leader's** column on four of the five sheets. The layout must be
looked up per employee, never per team. Recorded in
`config/ah_mywork_sources.json` (git-ignored) with the committed template
beside it.

---

## 3. What is NOT the blocker

Worth stating plainly, because it would be easy to assume otherwise:

* **Not database permission.** `ops_admin` **has** `EXECUTE` on
  `staging_ai.fn_task_submit` and `INSERT` on `staging_ai.person_board_post`.
  A publish is technically possible with this credential today. The only
  thing refusing it is our own `SET SESSION CHARACTERISTICS AS TRANSACTION
  READ ONLY`, which this project sets deliberately. **The blockers are
  authorisation and source, not capability** — which is exactly why the
  publisher-approval gate matters rather than relying on the credential being
  weak.
* **Not Task ID or BP Ref generation.** Verified through the engine's own
  code: `team_token("AH") = 'AH'`, `format_temp_ref` gives `TMP-AH-0001`,
  deterministic on repeat, distinct for the next sequence number, and
  `is_temp_ref('TMP-AH-1')` is `False` so a malformed ref is refused.
* **Not duplicate prevention.** The engine's own
  `FIND_BY_SOURCE_REF_SQL`, run read-only against production for
  `AH-QUEUE-TMP-AH-0001`, returns **0** posts → `NOT_SUBMITTED`. And
  `AH-QUEUE-%` has **never** appeared: 0 posts ever. Duplicate prevention
  starts from a verified zero.

---

## 4. Why no test publication was made

Requirement 8 asks for one controlled task assignment to the correct employee
My Work sheet, **with authorized publishing permission**. Three of those
preconditions do not hold:

1. **No task to publish.** There is no AH queue row. Inventing one would mean
   manufacturing an assignment, which the request forbids ("Do not convert
   EOD records or LEADTASK reminders into assigned BP tasks").
2. **No authorised permission.** `ah_publishers.json` does not exist, and
   that file *is* the authorisation.
3. **No known destination.** No AH My Work sheet id is recorded anywhere, so
   "the correct employee My Work Sheet" cannot be identified, let alone
   written to.

Publishing anyway would have produced a real row in production
`person_board_post` that no sheet renders, under no approval, from an invented
assignment. So the honest result is a blocked gate with the evidence above,
not a test that appears to pass.

---

## 5. The order that unblocks it

1. **Management decides the AH assignment source** — realistically, add a
   `Central Task Queue` + `Publish Requests` tab pair to an Amazon team
   workbook (not the EOD Register, which must not be altered).
2. **Somebody with Amazon Drive visibility confirms the five My Work sheets**
   (or says they must be created), and their ids go into the git-ignored
   `config/ah_mywork_sources.json` with `mapping_confirmed: true`.
3. **Add the Amazon rows to `registry.team_directory`** so the email→staff_id
   bridge exists.
4. **The approver creates `~/.eod_secrets/ah_publishers.json`.**
5. **Register `ah`** in `publish_profile` and `task_id_namespace`
   (`TMP-AH-`, `AH-QUEUE-`), and generate the Apps Script with a new
   `automation/generate_ah_apps_script.py` built on the eBay one:
   substitutions `TEAM18-QUEUE- → AH-QUEUE-`, `TMP-18- → TMP-AH-`,
   `TEAM18_CHECKPOINT_CONFIG_ → AH_CHECKPOINT_CONFIG_`,
   `Team 18 → Amazon Team`, and the lead's name → the role. Port
   `queue_validation`, `queue_request`, `queue_validation_menu`; leave the
   other four behind for the reasons eBay recorded.
6. **Then** one controlled pilot task, verified in three places: a `post_id`
   from `fn_task_submit`, the row on the employee's My Work sheet, and the
   row on the validation workbook's queue tab.

Step 5 is mechanical. Steps 1–4 are decisions and access that no amount of
code can substitute for.
