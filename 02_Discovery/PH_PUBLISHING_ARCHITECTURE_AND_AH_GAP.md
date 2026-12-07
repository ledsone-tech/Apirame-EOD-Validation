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

| # | Gap | Evidence, read 2026-12-07 |
|---|---|---|
| **G1** | **No authoritative assignment source.** | The AH EOD Register has **one tab**, `Amazon Team`. No `Central Task Queue` tab and no `Publish Requests` tab exist for AH in any workbook. The validation workbook's `02 CENTRAL TASK QUEUE` is **my read-only report**, not a lead-entry surface. |
| **G2** | **No authorised publisher.** | `~/.eod_secrets/ah_publishers.json` absent. Overlays exist for team18, team19, team20, team22, team23, dm, ebay. **Creating that file IS the approval** — it is not ours to create. |
| **G3** | **No `team_directory` mapping.** | `registry.team_directory`: 24 rows, `Inventory` 4 and `PPC` 20. **0 Amazon rows.** That table is the email→staff_id bridge delivery needs. |
| **G4** | **AH not registered in the engine.** | `publish_profile._PROFILES`: 7 profiles, no `ah`. `task_id_namespace.declared_namespaces()`: no `ah`. |
| **G5** | **No delivery config and no known My Work sheet.** | No `ah_delivery.json`. No `ah_mywork_sources.json`. **No AH staff id appears in any of the seven existing teams' sources files.** |

### On "do Amazon employees already have My Work sheets?"

**Not verified either way, and I will not guess.** Three things are true:

* No AH staff id (27, 30, 37, 164, 176) appears in any of the seven
  `*_mywork_sources.json` files.
* A Drive search from this account returned exactly one `My Work - …`
  spreadsheet, and it belongs to a **PH** team member.
* **That is not proof of absence.** This account sees only what is shared
  with it, so an Amazon My Work sheet could exist unshared.

So the status is **MISSING as far as any authoritative record goes**, and
somebody with Amazon Drive visibility must answer it before a sheet id is
written anywhere. `config/ah_mywork_sources.example.json` is prepared with
all five staff ids, every `sheet_id` a placeholder and every
`mapping_confirmed: false`.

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
