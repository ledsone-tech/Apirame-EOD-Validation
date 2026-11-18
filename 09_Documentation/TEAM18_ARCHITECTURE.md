# Team 18 Central Task Queue — Route A architecture

**Status:** development design, built and tested. Not applied to any database,
not deployed, not approved.
**Branch:** `dev/team18-central-task-queue`
**Written:** 2026-11-16
**Supersedes nothing.** The existing five-team EOD sheet pipeline is untouched.

---

## 1. The decision: Route A

The requirements document proposes two standalone tables, `ph_team18_task`
and `ph_team18_task_event`. The Phase 0 investigation recommended against
building them as drafted, and this implementation follows that
recommendation.

| | Route A — chosen | Route B — as drafted |
|---|---|---|
| New tables | one, keyed 1:1 on `post_id` | two, with their own ids |
| Source of truth | `person_board_post`, unchanged | two queues needing a sync contract |
| The 25 bot producers | unaffected | each must be assessed |
| Employee experience | one list, one My Work sheet | a second place to look |
| 913+ existing Team 18 tasks | stay in scope | migration or hard cut-over |
| Rollback | drop one additive table | unpick a parallel system |
| Requirements §4 ("NOT a second uncoordinated editable task database") | satisfied | not satisfied |

**Route A is not yet approved.** It is Phase 0 question Q1 and it is Suman's
to answer. If Route B is chosen instead, the domain layer
(`collector/task_queue.py`) is unaffected — only the migration and the
persistence layer change, because nothing in the rules depends on where the
rows live.

---

## 2. Data model

```
                    staging_ai.person_board_post          (EXISTING, untouched)
                    ─────────────────────────────
                     post_id  PK         16,407 rows, 25 producers
                     staff_id            the write authority for the queue
                     close_note, closed_at, created_by
                            │
                            │ 1:1, post_id
                            ▼
            staging_ai.ph_team18_task_ext                 (NEW, migration 001)
            ─────────────────────────────
             post_id  PK/FK → person_board_post
             assignee_staff_id, created_by_staff_id
             task_title, task_description
             deliverable, acceptance_criteria             ← had no home before
             priority_code, priority_rank                 ← had no home before
             priority_justification
             due_at timestamptz                           ← due_on is date-only (I-03)
             assigned_at, created_at, updated_at
             current_status, is_structured, structure_errors
             active, version                              ← optimistic concurrency

                    staging_ai.person_board_event         (EXISTING, untouched)
                    ──────────────────────────────
                     item_id = 'BP-' || post_id           ← the identity (F-12)
                     staff_id, progress, proof, note, at
                     reused for all history; no second event table

            staging_ai.ph_team18_checkpoint_run           (NEW, migration 001)
            ───────────────────────────────────
             run_key PK = (work_date, checkpoint, team)   ← idempotency (G6)
             status, attempt, snapshot_id, error

            staging_ai.ph_team18_escalation               (NEW, migration 001)
            ───────────────────────────────
             dedupe_key UNIQUE                            ← one per cause per day
             tier 1..5, recipient_label, recipient_staff_id
             state: RECORDED_NOT_SENT by default          ← transmits nothing
             acknowledged_at, resolved_at
```

Three new tables, no alteration to an existing one, no trigger on a
bot-owned object. That is what makes the rollback total.

---

## 3. Data flow

```
  staging_ai (read-only SELECT)
        │
        │  task_grain_queries.sql
        │    1 tasks, one row each, BP-<post_id> preserved
        │    2 mywork_sheet_state           → feed health
        │    3 all events in scope          → alignment check
        │    4 independent count            → completeness proof
        ▼
  collector/task_identity.py      TaskRecord, duplicate / orphan / foreign checks
        │
        ▼
  collector/feed_health.py        OK | SOURCE_UNAVAILABLE | SOURCE_UNKNOWN
        │                          blocks_green() gates every verdict
        ▼
  collector/task_queue.py         publishers, structured validation,
        │                          priority order, status machine, versions
        │
        ├──────────────► collector/checks_0900.py    nine assignment checks
        │                                             ↓
        └──────────────► collector/checks_1500.py    fourteen EOD checks
                                                      ↓
                         collector/escalation.py      five tiers, dedupe,
                                                      records, sends nothing
                                                      ↓
                         collector/sheets_team18.py   eight tabs, bounded ranges
                                                      ↓
                         automation/run_checkpoint.py run key, calendar, retry
                                                      ↓
                                     03_Data/team18_<cp>_<date>.html  (dry run)
```

Nothing in this chain writes to a source system. The only artefact produced
is a local HTML preview.

---

## 4. Authorisation

```
  publish attempt
        │
        ▼
  resolve_publisher(cfg, staff_id)
        │
        ├─ staff_id is None                        → DENIED
        ├─ not one of the three named publishers   → DENIED
        ├─ matches candidate_staff_id only         → DENIED ("a name match
        │                                             does not authorise")
        ├─ named, but approved_by/approved_at null → DENIED (the state today)
        └─ named AND approved                      → ALLOWED
        │
        ▼
  every outcome writes an audit event
  (PUBLISH_AUTHORISED | PUBLISH_DENIED | PUBLISH_REJECTED)
```

**All three publishers are currently DENIED.** Utharsika resolves to staff
136 but has no sign-off (B-07); Sathees is a name-near candidate only
(Satheesvaran 153, Phase 0 Q3); MD has no staff record at all (Q2).
`python automation/publish_task.py --check-auth` prints this and exits 3.

A separate rule, enforced in `apply_status_update`: an assignee may never set
`VERIFIED_COMPLETED` on their own task, whatever role they claim. This is
requirements §3 — "an assigner must not silently certify the same task as
independently verified".

---

## 5. Priority

```
  sort key = (unranked?, priority_rank, due_at, assigned_at, post_id)
                 │            │            │          │          │
                 │            │            │          │          └ makes the
                 │            │            │          │            order total
                 │            │            │          └ earliest assignment
                 │            │            └ earliest deadline
                 │            └ P0=0  P1=1  P2=2  P3=3
                 └ a task with no rank sorts after every ranked one
```

Because the final term is the task id, the order is total: two runs over the
same tasks in any input order produce the identical queue. A property test
shuffles the fixture eight ways and asserts the result does not move.

The P0–P3 taxonomy is **proposed, not approved**. The existing
`URGENT / TASK / NOTICE / INFO` kinds are a kind, not a ladder, and are left
completely alone — adding a rank alongside them changes no bot.

---

## 6. Status machine

```
  ASSIGNED ──┬─► ACKNOWLEDGED ──┬─► IN_PROGRESS ──┬─► PARTIAL ──┐
             │                  │                 │             │
             ├─► IN_PROGRESS    ├─► PARTIAL       ├─► BLOCKED ──┤
             ├─► BLOCKED        ├─► BLOCKED       ├─► NOT_DONE ─┤
             └─► NOT_DONE       ├─► DONE_CLAIMED  └─► DONE_CLAIMED
                                └─► NOT_DONE              │
                                                          ▼
                                            ┌── VERIFIED_COMPLETED  (verifier only,
                                            │                        never the assignee)
                           DONE_CLAIMED ────┤
                                            └── REVIEW_REQUIRED
                                                          │
                                                          └─► back to IN_PROGRESS /
                                                              PARTIAL / DONE_CLAIMED

  CANCELLED and SYSTEM_CLOSED are terminal and are never credited.
```

* `PARTIAL`, `BLOCKED` and `NOT_DONE` are refused without a written reason.
* There is **no path** from `ASSIGNED` straight to `VERIFIED_COMPLETED`.
* `is_credited()` returns true for exactly one status, `VERIFIED_COMPLETED`.

Legacy column-A claims are **read** through `status_from_legacy_claim()` and
never rewritten. A legacy "DONE" reads as `DONE_CLAIMED`, never as verified.

---

## 7. The two checkpoints

### 09:00 — assignment QA

Nine checks: assigned, structured, priority, deadline valid, correct owner,
actionable, overdue unresolved, duplicates, authorised no-task declaration.

Results: `ASSIGNED` / `MISSING_ASSIGNMENT` / `UNSTRUCTURED` /
`SOURCE_UNAVAILABLE` / `NO_TASK_DECLARED`.

Reported separately, because collapsing them is how a working person looks
idle: **new today**, **open actionable**, **open overdue**, **missing
assignments**, **structure errors**.

`AssignmentPolicy.require_assignment_by_check_time` defaults to **false**.
Phase 0 Q6 is unanswered, so a member with no task is *recorded* and nothing
is escalated. Approving the rule is one config change.

### 15:00 — EOD validation

Fourteen checks, reconciled by BP task id. Seven categories kept apart all
the way to the sheet:

```
  claimed done │ evidence provided │ evidence checked │ verified completed
  ─────────────┴───────────────────┴──────────────────┴───────────────────
  source unavailable │ system closed │ no status submitted
```

Decisions: `REVIEW_NEEDED` / `NO_UPDATE_FOUND` / `NOTHING_TO_REVIEW` /
`SOURCE_UNAVAILABLE`. Never PASS, never FAIL, never a score.

### Late arrivals — the third reading

Added 2026-11-18. A task created at 09:27 was **not missed** by the 09:00
report: it did not exist when that reading was taken. So the 09:00 tab is
never re-run to "correct" it — that would destroy the record of what was
true at 09:00, which is the only thing that tab is for.

Instead `collector/late_arrivals.py` produces rows for an **append-only**
tab, `Late Arrival Reconciliation`, each saying what was true at 09:00 and
what became true afterwards:

```
  At 09:00 Checkpoint   MISSING_AT_0900
  Reconciliation        DELIVERED | HELD_BY_GATE_NOT_DELIVERED
                        | CREATED_NOT_YET_VISIBLE | FEED_UNREADABLE
                        | SYSTEM_CLOSED
```

Rules that hold it together:

* **late is measured, never inferred**: `created_at > cutoff`, from the
  database. An undated post is `NOT_VERIFIABLE` and is never called late,
  because dating it from the run clock would invent the one fact the row
  exists to state;
* **a held late task is reported too.** It arrived and never reached the
  person — the failure a reconciliation exists to catch. Listing only the
  successful arrival would repeat it;
* **the tab is the duplicate guard**, as it is for escalations:
  `Arrival ID = <work date>:LATE:<BP ref>`, one per task per work date, so
  re-running appends nothing;
* **both checkpoints run it**, and `--only "Late Arrival Reconciliation"`
  runs it alone without spending either checkpoint's run key;
* the **09:00 run also sweeps the previous working day**
  (`late_arrivals.previous_workday`, Monday steps back to Friday). The
  15:00 run is the last of the day, so a task created at 16:00 falls
  outside every run of its own work date and would otherwise never be
  reported at all.

The 15:00 EOD set is built from `posts_open`, so a late arrival is
collected there automatically with its real status — `ASSIGNED` /
`NO_UPDATE` until the employee writes one. No progress or proof is ever
inferred from the fact of delivery.

---

## 8. Escalation

```
  trigger ──► dedupe_key = sha256(work_date | trigger | subject | tier)
                 │          nothing about the run enters the key
                 ▼
           already seen? ──yes──► SUPPRESSED_DUPLICATE
                 │ no
                 ▼
           tier recipient resolved AND chain approved AND send_enabled?
                 │                              │
                 no                            yes
                 ▼                              ▼
         SUPPRESSED_UNAPPROVED           RECORDED_NOT_SENT
         (blocker names what is missing)  (still not transmitted)
```

Tier 1 Utharsika · 2 Bietrick · 3 HR / Arun · 4 Suman · 5 Rajiv.
Source failures start at **tier 4**, not tier 1: a broken feed is not the
team's problem to fix.

Three of five tiers resolve to no staff record. `sla_minutes` is null
everywhere, and `advance()` refuses to move up a tier without one, so the
chain cannot start messaging management on an invented schedule.

---

## 9. Google Sheets output

Eight tabs: Central Task Queue · Employee Task Updates · 09:00 Assignment QA
· 15:00 EOD Validation · Priority Task Summary · Escalation History ·
Validation Errors · Daily Archive Index.

**Deviation from the requirements document, recorded deliberately.** The
document (§10) asks for an .xlsx workbook. The development brief of
2026-11-16 (§12) overrides it: "Final operational output must be Google
Sheets, not a separate web dashboard or Excel-only reporting system." This
build follows the brief and keeps the document's worksheet list and minimum
columns, so only the container differs. If the workbook is wanted as well,
the same `WritePlan` feeds a writer of either kind.

**Non-destructive by construction.** There is no `clear()` anywhere in this
module. Each tab emits a bounded A1 range plus, when the report has shrunk,
an explicit blank-out of only the rows the previous run occupied, only
within its own column width. A lead's note outside that block survives. The
archive tab is append-only.

Every row on every tab carries its BP task id, so sorting or filtering the
sheet cannot move a status onto another task.

---

## 10. Scheduling

Two jobs, Monday to Friday, Asia/Colombo: `Team18_Assignment_QA_0900` at
09:00 and `Team18_EOD_Validation_1500` at 15:00.

`automation/schedule_team18.ps1` **prints** the registration commands and
registers nothing. The runner itself is dry-run only and refuses `--live`.

Idempotency: the run key is `(work_date, checkpoint, team)`. A repeat run
reloads the first run's escalation keys and raises nothing new. Failures are
recorded with their attempt number and produce no preview.

---

## 11. What is deliberately absent

| Not built | Why |
|---|---|
| A write path to any database | No approved development database; migration 001 is unapplied |
| Any Google write | Team 18 spreadsheet id not configured; `--live` refuses |
| Any notification transport | Recipients, channels and SLAs unapproved (Q9) |
| A registered scheduled job | Brief §13: do not silently register production jobs |
| Grants in the migration | The application role has not been named or approved |
| A performance score | Management has never approved a scoring policy |
| Sheets write-back | Brief §12: needs an approved design first |
