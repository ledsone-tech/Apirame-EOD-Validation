# Phase 2 — exact field mapping, Google Sheet to PostgreSQL

How every column of the Phase 1 sheet reaches the database, once Route A is
approved and `04_Build/migrations/001_team18_task_ext.up.sql` has been
applied to an approved development database.

**Nothing in this document has been executed.** PostgreSQL was not touched
in Phase 1.

---

## 1. The identity handover

This is the part to get right; everything else is column plumbing.

```
  PHASE 1                         PHASE 2
  ───────                         ───────
  Publisher types                 Sync job reads the row
  TMP-18-0010        ─────────►   INSERT INTO person_board_post ...
  Sync Status =                   RETURNING post_id            (e.g. 17002)
    PENDING_SYNC                        │
                                        ▼
                                  INSERT INTO ph_team18_task_ext
                                    (post_id, ...)
                                        │
                                        ▼
                     ◄─────────   write back to the sheet:
  BP Ref = BP-17002                 BP Ref      = 'BP-' || post_id
  Sync Status = SYNCED              Sync Status = SYNCED
  Task ID = TMP-18-0010             Task ID     UNCHANGED, FOREVER
```

Three rules:

1. **The temporary id is never rewritten, reused or recycled.** It stays in
   the Task ID column after the BP reference arrives. Every update row ever
   filed points at it, and rewriting it would orphan all of them.
2. **The BP reference is written by the database, never typed.** Only
   PostgreSQL can mint a `post_id`.
3. **`TMP-18-nnnn` and `BP-nnnnn` are both valid identities** from then on.
   `collector.task_identity.normalise_ref` accepts either, and
   `is_any_ref` is what validation should call.

A row whose `Sync Status` is `SYNC_FAILED` keeps its temporary id and is
retried. A row that is superseded is marked `SUPERSEDED` and never deleted.

---

## 2. Central Task Queue → `person_board_post` + `ph_team18_task_ext`

| Sheet column | Goes to | Type | Transform / note |
|---|---|---|---|
| Task ID | `ph_team18_task_ext.sheet_temp_ref` † | text | Kept forever as the sheet-side key. **Column to be added — see §6.** |
| BP Ref (Phase 2) | ← `'BP-' \|\| post_id` | text | Written back by the sync, never read from the sheet |
| Assigned To | `ph_team18_task_ext.assignee_staff_id` | integer | Name → staff_id via `config/team18_pilot.json.roster`. **Blocked by B-07.** |
| Publisher | `ph_team18_task_ext.created_by_staff_id` | integer | Label → staff_id via `publishers.entries`. Refuse if not `authorised`. |
| Task Title | `ph_team18_task_ext.task_title` | text | trim; NOT NULL |
| Instructions | `ph_team18_task_ext.task_description` | text | trim; NOT NULL |
| Deliverable | `ph_team18_task_ext.deliverable` | text | trim; NOT NULL |
| Acceptance Criteria | `ph_team18_task_ext.acceptance_criteria` | text | trim; NOT NULL |
| Priority | `ph_team18_task_ext.priority_code` | text | CHECK P0–P3 |
| — | `ph_team18_task_ext.priority_rank` | smallint | derived: P0→0 … P3→3 |
| (P0 reason, in Instructions) | `ph_team18_task_ext.priority_justification` | text | Required for P0. **Give it its own column in the sheet** — see §6. |
| Assignment Date | `ph_team18_task_ext.assigned_at` | timestamptz | sheet is Asia/Colombo → store UTC-aware |
| Deadline | `ph_team18_task_ext.due_at` | timestamptz | same. CHECK `due_at >= assigned_at` |
| Current Status | `ph_team18_task_ext.current_status` | text | CHECK against the eleven statuses |
| Created At | `ph_team18_task_ext.created_at` | timestamptz | |
| Sync Status | not stored | — | sheet-side only; the database is the truth once synced |
| Required Fields | not stored | — | formula; the server re-validates with `validate_task` |
| Missing | `ph_team18_task_ext.structure_errors` | text[] | split on `, ` |
| — | `ph_team18_task_ext.version` | integer | starts at 1 |
| — | `ph_team18_task_ext.team_id` | integer | constant 18 |
| — | `ph_team18_task_ext.active` | boolean | true |

Also written to `person_board_post`: `staff_id` (= assignee),
`created_by` (a sync marker such as `TEAM18_SHEET_SYNC`), `created_at`.
**Do not write `close_note` or `closed_at` from the sheet** — closure is
decided by the existing pipeline and the bots.

---

## 3. Employee Task Updates → `person_board_event`

One sheet row becomes one event. The event table is append-only; an edited
sheet row produces a **new** event, never an update to an old one.

| Sheet column | Goes to | Note |
|---|---|---|
| Update ID | `person_board_event.correlation_id` | makes the sync idempotent: skip if already present |
| Task ID | `person_board_event.item_id` | **after resolution**: `BP-<post_id>`, looked up from the temporary id. An unsynced task cannot have its update synced yet. |
| Employee | `person_board_event.staff_id` | via the roster. Refuse if it is not the task's assignee. |
| Status | `person_board_event.progress` | DONE_CLAIMED → `DONE`, others unchanged. See §4. |
| Work Notes | `person_board_event.note` | |
| Proof Link | `person_board_event.proof` | |
| Updated At | `person_board_event.at` | Asia/Colombo → UTC-aware |
| Validation Result / Why | not stored | recomputed server-side |

**The two refusals the sync must make**, both already implemented in
`collector.task_identity.check_update_alignment`:

- the task id resolves to no task in scope → `ORPHAN_UPDATE`, do not write
- the employee is not the task's assignee → `FOREIGN_UPDATE`, do not write

---

## 4. Status vocabulary

The sheet uses the new vocabulary; `person_board_event.progress` holds the
legacy one that employees already type. Map on the way in, and read back
with `task_queue.status_from_legacy_claim`. **No historical row is ever
rewritten.**

| Sheet status | `progress` written | Reading back gives |
|---|---|---|
| IN_PROGRESS | `IN_PROGRESS` | IN_PROGRESS |
| PARTIAL | `PARTIAL` ‡ | PARTIAL |
| BLOCKED | `BLOCKED` | BLOCKED |
| DONE_CLAIMED | `DONE` | DONE_CLAIMED |
| NOT_DONE | `NOT_DONE` ‡ | NOT_DONE |
| VERIFIED_COMPLETED | — | set only by a verifier, never by a sheet row |
| SYSTEM_CLOSED / CANCELLED | — | derived from `close_note`, never from the sheet |

‡ `PARTIAL` and `NOT_DONE` have no legacy equivalent — Phase 0 gap G4.
Writing them means `rules.normalise_claim` must learn them, which changes
how the **existing five-team pipeline** reads those words. That is a
production change and needs its own approval before Phase 2 writes either.

---

## 5. The other six tabs

| Tab | Phase 2 direction | Source |
|---|---|---|
| 09-00 Assignment QA | **DB → sheet**, replacing the formulas | `collector/checks_0900.py` |
| 15-00 EOD Validation | **DB → sheet** | `collector/checks_1500.py` |
| Priority Task Summary | **DB → sheet** | `task_queue.order_queue` |
| Escalation History | **DB → sheet** | `ph_team18_escalation` |
| Validation Errors | **DB → sheet** | `task_identity.integrity_report` + `feed_health.incidents` |
| Daily Archive Index | **DB → sheet, append only** | `ph_team18_checkpoint_run` |

Writes use `collector/sheets_team18.py`'s `WritePlan`, which emits bounded
A1 ranges and blanks only the rows a previous run occupied. No tab is ever
cleared. The archive is appended to and never rewritten.

Once the database is the source, the formulas on tabs 3–7 are replaced by
values. Keep them until the DB-side numbers have been reconciled against
them for a few days — the formulas are a free cross-check.

---

## 6. Three schema changes Phase 2 needs

Migration 001 as written does **not** cover these. They belong in a
migration 002, after the same approval gate.

1. **`ph_team18_task_ext.sheet_temp_ref text UNIQUE`** — nothing currently
   stores the temporary id, so a re-sync could not tell an already-synced
   row from a new one. Needed for idempotency.
2. **`ph_team18_task_ext.priority_justification`** already exists in 001,
   but the **sheet** has no column for it; it is written into Instructions
   today. Add a column to the queue tab so the P0 constraint can be
   enforced on both sides.
3. **An index on `person_board_event.correlation_id`** — the update sync
   checks it on every row.

---

## 7. Sync order, and what blocks it

```
  1. Suman approves Route A                                  ← Q1
  2. Apply 001 + 002 to a DEV database                       ← needs a dev DB
  3. Confirm the five identity mappings                      ← B-07
  4. Record publisher approvals in team18_pilot.json         ← Q2, Q3
  5. Sync queue rows  PENDING_SYNC → SYNCED, write BP Ref back
  6. Sync update rows, refusing orphans and foreign updates
  7. Switch tabs 3-7 from formulas to DB-written values
  8. Reconcile against the formulas for one week
```

Steps 1–4 are all approvals. No code is waiting to be written for them.

| Blocker | Stops |
|---|---|
| Q1 Route A or B | everything |
| B-07, 0 of 24 mappings confirmed | step 3, and therefore any attribution |
| Q2 "MD" has no staff record | that publisher |
| Q3 Satheesvaran 153 unconfirmed | that publisher |
| No approved development database | step 2 |
| PARTIAL / NOT_DONE in the legacy vocabulary | §4, and the live five-team pipeline |
| Sheets API write credentials | steps 5–7 |

---

## 8. Reference

| Sheet concept | Code |
|---|---|
| Temporary id format, next id | `task_identity.format_temp_ref`, `next_temp_ref` |
| Either id kind | `task_identity.is_any_ref`, `normalise_ref` |
| Orphan / foreign updates | `task_identity.check_update_alignment` |
| Structured validation | `task_queue.validate_task` |
| Publisher authorisation | `task_queue.resolve_publisher` |
| Priority order | `task_queue.queue_sort_key` |
| Status transitions | `task_queue.apply_status_update` |
| Sheet write plan | `sheets_team18.build_write_plan` |
