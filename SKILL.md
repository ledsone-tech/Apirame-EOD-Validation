---
name: yarl-ph-eod-validation
version: 1.4.0
description: Evidence-first development, operation, and QA handover for the Yarl PH EOD Validation System, its Central Task Queue, and the Digital Marketing EOD validation that extends it - starting with Utharsika Team (Team 18).
owner: Yarl PH EOD Validation project (named code owner still to be confirmed)
status: project-specific operating skill; claims are tagged VERIFIED or INHERITED, and INHERITED claims must be re-checked before they are relied on
repository: ledsone-tech/Apirame-EOD-Validation
updated: 2026-11-26
---

# SKILL.md — Yarl PH EOD Validation System

## 0. How to read this file

Every factual claim carries one of two tags:

- **VERIFIED (2026-11-25)** — re-checked read-only against the live database, the live
  workbook, or the actual file in this repository on that date. Evidence is named.
- **INHERITED** — carried from v1.0.0 (2026-11-24), which was itself prepared from the
  04 Nov 2026 handover plan. **Not re-checked.** Treat as a lead to verify, never as proof.

This file is a working capability/QA guide. It is **not** evidence that a feature is
deployed, that a threshold is approved, or that an approval has been given.

**What changed in 1.1.0.** A full end-to-end delivery was traced on 2026-11-25
(TMP-18-0008 held → TMP-18-0009 → BP-479516 on the employee's sheet). It exposed a third
task gate that v1.0.0 did not mention at all (§5), corrected the delivery-proof chain
(§6), corrected four stale repository facts (§8), and replaced two "review target"
constants with their real locations (§9).

**What changed in 1.3.0.** The Digital Marketing extension is documented for the first
time: a fourth source (the DM Dashboard's own EOD database, on a separate server), the
tool that reads it, and why a DM Dashboard submission and a My Work EOD status are two
different facts that must never be folded into one (§7b). One D7 breach in that tool was
found and fixed — the EOD deadline was a literal in Python — and the DM `blos_keys` list
is now in `CONTRACT.md` §1.5.

## 1. When to use this skill

Use when investigating, changing, testing, scheduling, or reviewing the **Yarl PH EOD
Validation System** in the company-readable `ledsone-tech` GitHub organization. The system
is a read-only, evidence-based EOD checker covering PH Dashboard teams **18, 19, 20, 22 and
23 (23 people)**, publishing one private Google Sheet per team for the team lead; the
Central Task Queue work described in §5–§7 is the **Team 18 / Utharsika Team** pilot.
Intended for Grok and Claude Code developers, Apirame (QA), and Suman (supervisor).

Also use it for the **Digital Marketing (DM) EOD validation** in §7b. DM is a
*department*, not a PH allocation team, it has no team id, and its people file their EOD
in a different system altogether — so §7b is the section to read before touching anything
DM, and `CONTRACT.md` §1.5 holds its approved values.

**Primary rule:** collect authoritative assignments, verify employee claims with actual
evidence, reconcile independent systems, and distinguish `PASS`, `FAIL`, `REVIEW`, and
`NOT VERIFIED`. Never turn missing data into zero, a score, or PASS.

**Second rule, added in 1.1.0:** never report a task as delivered to a person because a
function returned a task id. A `post_id`, a `SYNCED` cell, and a `SUBMITTED` request row
are all compatible with the employee never seeing the task. §6 is the only acceptable proof.

## 2. Read before starting

1. Confirm the **user-authored requirement text** on the Developer Dashboard task (D1):
   requester, approver, objective, benefit, validation point, dated binary success rule. A
   Word attachment alone is insufficient.
2. Read `CLAUDE.md`, **`CONTRACT.md`**, this `SKILL.md`, `memory/RESUME.md`,
   `memory/DECISIONS.md`, and the relevant implementation/test files.
   **`CONTRACT.md` now exists** (created 2026-11-25 on the account owner's instruction):
   it holds the approved values, the approval records and the gates that enforce them.
   `SKILL.md` says how to work here; `CONTRACT.md` says what has been signed off. Where
   they disagree about a value, `CONTRACT.md` wins.
3. Inspect existing capabilities before creating another collector, report, or scheduler
   (S2). Check current Git remote, branch, diffs, access, and previous evidence.
4. Developer writes their **own, no-LLM D2 objective** before building, naming the existing
   capability, the code tool, and `CONTRACT.md`/`SKILL.md`. AI must not impersonate the
   developer's personal authorship.
5. Record the daily D3 plan by **08:30 Asia/Colombo**; push reviewable real work to a
   company-readable `ledsone-tech` repository by **15:00 Asia/Colombo**. Never backdate a
   missed checkpoint.
6. Do not begin source integration or writes without the required access and management
   approval. Apirame validates; developers code/fix; Suman authorizes or escalates.

## 3. Scope and systems of record

| Concern | Source / role | Critical interpretation |
| --- | --- | --- |
| Authoritative assignments | PostgreSQL `order_management_copy`, schema `staging_ai`: `person_board_post`, `person_board_event`, and the **published** Central Task Queue | Only source-verified board tasks and published queue entries count. Unpublished drafts do not. |
| Employee updates | Authorized My Work Google Sheets | Tab is literally named `Untitled`; header row 4. Status **column A** (`OK`, `DONE`, `50%`, `BLOCKED`), notes **J**, proof URL **K**, `Ref` in **C**. **VERIFIED (2026-11-25).** A link's presence is not proof verification. |
| PH Dashboard Daily Task Register | Separate `ph_dashboard` PostgreSQL / `public.daily_task` | **Retrospective self-reported EOD evidence; NEVER a new assignment source.** |
| Digital Marketing EOD submissions | **DM Dashboard** application, its own PostgreSQL server, `eod.daily_reports`, role `dev_reader`. **VERIFIED (2026-11-25).** | **Source D: what a DM employee says they did.** `CONTRIBUTES_ASSIGNED_COUNT` is `False`. Never inferred from, and never folded into, My Work EOD status — §7b. |
| Identity reconciliation | `staging_ai.v_person_canonical` is the usable view (staff_id, name, department, team_lead, sub_team, review_staff_id, review_level, sheet_url). **VERIFIED (2026-11-25).** | Do not equate unrelated integer ID spaces. Flag unconfirmed mappings. |
| Listing optimization | Narthanan Listing Tool | INHERITED. Verify listing ids, before/after action, actor, time, evidence; access must be confirmed. |
| Correction analysis | Ramakrishnan CA Tool | INHERITED. Verify matching correction, version, evaluator output; no invented quality score. |
| EOD/reporting | The original authorized Utharsika Team Google workbook | Preserve existing tabs, formulas, history and data. Do not create an unapproved substitute workbook. |
| Questions/escalation | Apirame's My Work Sheet and `#eod-handover-apirame` | Task progress/evidence on the sheet; Discord for blockers only. |

**Pilot roster — VERIFIED (2026-11-25)** against `v_person_canonical`: Utharsika 136
(sub-team lead, `review_level` STL), Arudchelvi 85, Abinayaa 122, Jathisha 325,
Yathushan 356 (department `Portfolio Holders`, sub_team `Utharsika Team`, review_staff_id
136). The older PH employee-ID bridge figures (153→136, 151→85, 150→122, 152→325, 166→356)
remain **INHERITED** and unconfirmed — check effective dates before joining on them.

**Two teams, one repository — VERIFIED (2026-11-25).** This repository holds the PH side
(Utharsika, Team 18), which this file governs, and the **DM side** (Digital Marketing,
Dilaksi pilot): `collector.dm_dashboard_eod`, `automation/run_dm_eod_validation.py`,
`automation/write_dm_eod_row.py`, documented in
`09_Documentation/DM_DASHBOARD_EOD_SOURCE.md`. They were consolidated into one working
directory and one repository by instruction, and they are isolated **by configuration, not
by forked code**: `dm_pilot.json` / `dm_mywork_sources.json` / `~/.eod_secrets/dm_delivery.json`
against the `team18_*` equivalents, a separate credential (`DM_DASHBOARD_CRED_FILE`) and a
separate workbook. Neither side opens the other's database. **No Windows scheduled job is
registered for the DM side** — the six registered jobs are all `Team18_*`; DM runs
attended, and scheduling it would need its own approval.
The generic infrastructure (`live_team18.LiveDb`, `automation/google_credentials.py`) is
**shared, never duplicated** — so a fix to the read-only guard or the Google authoriser
protects both, and a regression breaks both. Before changing anything in a shared module,
run the whole suite, not one team's tests.

**Secrets rule.** No DSN, password, spreadsheet id, Supabase feed key or employee evidence
appears in this file. Spreadsheet ids live in `config/sheets.json` (git-ignored) and
`~/.eod_secrets/`; refer to them by config key, never by value — in code, in commits, in
chat, and in this file.

## 4. Required collection and validation workflow

### A. 09:00 assignment QA

1. Resolve the working day in `Asia/Colombo` and the active Team 18 roster.
2. Refresh/reconcile **published** Central Task Queue entries through the existing approved
   workflow, preserving lead-entered rows and archive history.
3. Read assigned board tasks; classify new-before-cutoff, brought-forward, open-actionable,
   overdue, priority. Retain source references and timestamps.
4. Freeze the 09:00 snapshot once per day. A later rerun must not silently overwrite it.
5. Validate counts against source rows. Mark inaccessible/stale sources
   `SOURCE_UNAVAILABLE` or `NOT VERIFIED` — **never zero**.

**Never complete a late 09:00 run with a full re-run.** `assignment_facts_live` counts the
whole work date while `snapshot_at` is only the cutoff, so a re-run at 10:17 inflates the QA
tab's `New Assignments Today` and restamps it, absorbing a late arrival into the 09:00
snapshot. Use
`--checkpoint 0900 --live --only "Today's Assignments" "Employee Task Updates" "Late Arrival Reconciliation"`.
The late task then lands on `Late Arrival Reconciliation`, the QA tab is untouched, and no
run key is spent — which also means **no archive row**, so the day stays unrecorded until a
full run happens.

### B. 15:00 EOD validation

1. Read the day-scoped assigned tasks and the authorized A/J/K employee updates.
2. Read the PH Dashboard register as an **independent retrospective evidence feed**, not an
   assignment creator. PH records can arrive after 15:00; report observed timestamps and do
   not invent a PH registration deadline.
3. Join by **approved** staff-ID mapping, task reference, date, and listing ID/SKU where
   applicable. Unmatched records stay in an exception queue.
4. Distinguish `VERIFIED_COMPLETED`, `CLAIMED_DONE_EVIDENCE_NOT_CHECKED`,
   `CLAIMED_DONE_NO_PROOF`, `IN_PROGRESS`, `BLOCKED`, `SYSTEM_CLOSED`,
   `WITHDRAWN_OR_SUPERSEDED`, `AMBIGUOUS`. Adapt to the repository's actual enums; do not
   silently rename interfaces.
5. Inspect evidence contents and employee attribution. A URL is a submitted link until it is
   opened and checked, with permission.
6. Reconcile Narthanan and Ramakrishnan outcomes only when authorized integrations and join
   keys actually exist; otherwise `NOT VERIFIED`.
7. Calculate employee scores only after management approves denominator, exclusions, quality
   criteria, thresholds and effective dates. Otherwise leave them NULL / NOT VERIFIED.
8. Write results only through the approved workbook and the existing idempotent workflow;
   verify read-back and preserve history.

**Never count `closed_at` alone as employee achievement.** System-held, rejected, withdrawn,
superseded, administrative and bot-only closures stay visible but are excluded from
employee-completion numerators. This is not a style preference: §5 shows that the most
common `closed_at` on this system is a gate hold, set in the same microsecond as
`created_at`, for a task no human ever saw.

## 5. The three task gates — a published task is not a delivered task

**VERIFIED (2026-11-25)** by reading `pg_get_functiondef` for the trigger functions and by
tracing TMP-18-0008 → BP-444742 (held) and TMP-18-0009 → BP-479516 (delivered).

Any task sent to a PH employee through `staging_ai.fn_task_submit` passes **three** gates
before it can reach a sheet. A gate hold sets `NEW.closed_at` at insert, so the post gets a
real `post_id` and is permanently invisible to the feed. v1.0.0 documented none of them.

**Gate 1 — `fn_person_board_content_gate` (MD-067).** Content quality. Q1 `detail` ≥
`quality_min_why_chars` (80). Q2 passes on `value_gbp_week > 0` **or** the literal token
`NOT_MEASURED` in the detail — so never invent a £ figure to pass it. Q3 same text to ≥ 3
other people in one Colombo day. Q5 wrong team. Q7 system language. Q9 duplicate, which
matches only posts with `closed_at IS NULL` or `close_note LIKE 'LEAD_REVIEW:%'` — a
gate-held post therefore never blocks a resubmit. Q11 previously rejected. Q18 deadline
passed / stale date / count-without-list / no-marketplace.

**Gate 2 — `fn_board_post_two_objectives` (MD-094),** for `priority IN ('TASK','URGENT')`.
Q19 needs `objective IN ('OBJ-1','OBJ-2','BOTH')` **and** `length(btrim(objective_how)) ≥ 20`.
Q20 matches `source_ref || ' | ' || created_by` against `task_objective_map.match_regex`
where `held_until > now()`. Holds are per-sender; run the regex read-only with
`SELECT '<ref> | <creator>' ~ match_regex` before submitting.

> **Worked example — a filled-in field that was wrong.** `TMP-18-0002` carried
> `Objective = OBJ-9`. The tab's `Required Fields` formula read a confident `OK` because
> presence is all it judges. `fn_task_submit` accepted the row, MD-094 Q19 tripped on the
> invalid enum, and BP-294275 was inserted and closed in the same instant with
> `QUALITY_HOLD`. The employee never saw it and **nothing failed loudly**. That row still
> reads `SYNC_FAILED` today. This is why `collector.queue_validation` (presence, 12 fields)
> and `collector.queue_rules` (whether the value is usable) are two different layers, and
> why `queue_intake` has an `INVALID` state that is never promoted to `PENDING_SYNC`.

**Gate 3 — `staging_ai.send_permit` (R-087).** The one that actually bites, because it is
**time-dependent**. `TASK_DOOR_SELFTEST` runs every ~15 minutes and `changed_by =
FailureCatch` closes a scope the moment a named LPT test fails. Anything submitted in that
window is held with
`QUALITY_HOLD (MD-067): SEND_PERMIT CLOSED (<scope>): SELFTEST FAIL ...`.

> **Worked example.** TMP-18-0008 was submitted 2026-11-24 at 17:43:12. A self-test had
> failed at 17:28 — fifteen minutes earlier — closing `KIND:GENERAL`. BP-444742 was created
> with `closed_at = created_at`, was never routed to anyone, and never appeared on the
> employee's sheet. The queue row read `SYNC_FAILED`; the request row read `SUBMITTED`.
> `KIND:GENERAL` was reopened at 23:25 the same night. Resubmitted as TMP-18-0009 the next
> morning, the identical content passed every gate and reached the sheet in four minutes.

Which scopes the gate checks, from the function body:

- **Task kind is derived from `NEW.text` alone, never `detail`.** No `task_kind_rule`
  regex match ⇒ `KIND:GENERAL`. So a PPC-heavy detail under a neutral title is judged as
  GENERAL.
- `KIND:SALES_PRICING` is **permanently CLOSED** ("no owning team"). A title matching its
  regex — `reduce/lower/cut/raise price`, `repric*`, `discounts`, `coupons` — can never be
  delivered. Reword the title or the task is undeliverable.
- A **missing** permit row is fail-closed **only for `KIND:` scopes**. `BOT:<owner_bot>` is
  consulted only when a CLOSED row exists, so an absent `BOT:*` row is harmless.
- `KIND:LEAD_RECIPIENT` applies only when `v_person.review_level = 'IS_LEAD'`.
- `fn_is_local_llm` is **false** for the MCP role, so MCP submissions are not held as
  LOCAL_LLM. A local/qwen author would be.

**Read `send_permit` live immediately before every submission.** A clear reading from an
hour ago means nothing.

**Lead review.** `engine_config lead_review_mode = PARALLEL` **VERIFIED (2026-11-25)**: the
member's post stays open and lands on their sheet at once, while an `APPROVE` line goes to
the lead. Under `HOLD` it would instead be closed with `LEAD_REVIEW: waiting for ...`. A
task from an **approved publisher** is `v_direct`, so no `LEADREV:` mirror is created and no
lead has to type DONE — confirmed for BP-479516.

**A held post has no release path.** The hold sets `closed_at` at insert;
`fn_board_hold_release`, `fn_job_lead_review_release` and `fn_claude_audit_release` serve
other queues. The `source_ref` is **spent**: the idempotency gate will recover the held post
forever. A held task needs a **new row and a new Task ID** — §7.

## 6. Proof of delivery is four hops, and the last one is a cache

**VERIFIED (2026-11-25)** on BP-479516. Check in this order and stop at the first failure:

1. **The post row.** `closed_at IS NULL` **and** an empty `close_note` in
   `staging_ai.person_board_post`. A `post_id` on its own proves nothing; neither does a
   `SYNCED` queue cell or a `SUBMITTED` request row — all three were present for the held
   BP-444742.
2. **`staging_ai.person_sheet_position`** (`staff_id, week_start, item_id, pos,
   first_shown_at`), joined on `item_id = 'BP-' || post_id`. Treat `first_shown_at` as
   presence proof only, never timing — it records a sync-run instant and can precede the
   post's own `created_at`.
3. **The live feed CSV.** GET the URL held in the sheet's own `B3` with any extra `&r=`
   value; the edge function ignores unknown params. The first data row carries the build
   stamp (`"09:01 · 25 Nov"`), which tells you which build the feed is serving.
4. **The sheet's own cells.** Tab `Untitled`, header row 4, `Ref` in column C.

Hops 1–3 can all be correct while the sheet still shows an hour-old build: the Google Sheet
holds **one formula**, `B4 = =IMPORTDATA(B3&"&r=<token>")`, and Google caches IMPORTDATA per
URL for about an hour. **Changing the integer token in B4 is the only thing that moves it.**
Re-running the feed job will not. Observed on BP-479516: the feed served the new build at
09:01 while the sheet still showed the previous one; bumping the token rendered it
immediately.

`PERSON_SHEET_FEED` → `fn_job_person_sheet_feed_v2()` is the only job that renders a
`person_board_post` onto a My Work sheet (it loops `ph_sheet_link kind='PERSON'` and takes
every post with `closed_at IS NULL`). **Do not quote its cadence** — the worker's own
message says "about every 40 minutes", older docs say 30, and the live
`job_registry.next_run_at` showed a **5-minute** interval on 2026-11-25 (08:52 → 08:57 →
09:01 → 09:06). Read `next_run_at`; never promise an ETA from a document.

`TASKS_TO_SHEET` serves a different queue (`BDT:<task_id>` refs), so never quote its cadence
as the delivery ETA for a Central Queue post.

## 7. Publishing a Central Queue task, and recovering a held one

**VERIFIED (2026-11-25)** — this is the path that delivered BP-479516.

Three doors exist and they are not interchangeable:

| Door | When it runs | Use for |
| --- | --- | --- |
| `run_queue_publisher.py --checkpoint 1745 --live` | refuses before 17:45 | the scheduled evening publish |
| `run_queue_publisher.py --checkpoint 0830` | read-only in every mode | morning reconciliation and BP-Ref recovery |
| `publish_request_worker.py` | background task, polls every 20s | **on-demand publishing at any hour** |

The worker is the Apps Script `Publish Selected Task` button's own back end. Apps Script
cannot reach PostgreSQL, so the click only appends a `PUBLISH_REQUESTED` row to the
`Publish Requests` tab; the worker polls that tab from the PC where the credential already
lives. It reuses `queue_validation.REQUIRED`, `queue_rules`, `queue_intake.review`,
`task_queue.resolve_publisher`, `eligible_rows`, `task_delivery.preflight`,
`existing_submission` and `fn_task_submit` unmodified — **it adds no rule and relaxes none**,
so using it is not a bypass.

**To recover a gate-held task** (its Task ID and `source_ref` are spent):

1. Append a new `Central Task Queue` row with the same content and **blank** Task ID,
   BP Ref, Sync Status, Current Status and Created At. Leave Sync Status blank — the worker
   promotes it to `PENDING_SYNC` itself.
2. `python automation/issue_task_ids.py --sheet-id <id> --apply`. Never hand-type a Task ID:
   the issuer takes the highest sequence on the tab plus one, never a row count, and never
   rewrites an existing id, which is why re-running it is safe.
3. Append a `Publish Requests` row: Request ID `<YYYY-MM-DD>:REQ:<TMP id>:1`, State
   `PUBLISH_REQUESTED`. The live worker claims it within ~20s and writes BP Ref + `SYNCED`
   back to the queue row **only after** `fn_task_submit` returns a real `post_id`.
4. Verify by §6. Do **not** stop at the worker's `SUBMITTED` line.

**Two validation layers, and the Apps Script must not drift from them.**
`collector.queue_validation.REQUIRED` is the single definition of "required field" (12
fields); the sheet's `Required Fields` / `Missing` formula is *built* from it, and both
schedules re-check the list in Python rather than trusting the cell — because the three
Prime-gate columns were appended to the live tab and the formula was not widened, so it
checked 9 of 12 until it was repaired on 2026-11-18. `collector.queue_rules` then judges
whether each present value is *usable*, and every rule in it is imported from
`collector.task_delivery` (the live engine config) or asserted against its source by a test:
**nothing there is invented**, and no minimum-length or placeholder rule is enforced for
`Instructions` / `Deliverable` / `Acceptance Criteria` because none has been approved.
`09_Documentation/team18_queue_validation.gs` mirrors `queue_rules` for Utharsika's
`Task Queue` menu and `06_QA/tests/test_queue_rules_gs_parity.py` fails on any divergence —
**change the rule in Python first.** That script writes no cell value (only backgrounds and
`[VALIDATION]` notes, only in the twelve mandatory columns) and is **not installed on the
live sheet**; installing it is a human act.

**Ordering is the safety property**: claim → submit → write back → record terminal state. If
the write-back fails the request becomes `WRITEBACK_PENDING`, not `FAILED`, because the task
exists and a retry would create a second one; the 08:30 pass recovers the reference from
`source_ref`. A gate refusal is `REJECTED`, not `FAILED`, and is never retried — retrying a
held task just holds it again.

**Trust `--status`, not the committed config.** `config/team18_pilot.json` still carries a
"DEVELOPMENT CONFIGURATION — NOT APPROVED FOR PRODUCTION" banner and `approved_by: null`
for every publisher, but the STANDING approval in `~/.eod_secrets/team18_delivery.json`
overrides it at load. **VERIFIED (2026-11-25):** `publish_request_worker.py --status` prints
`writes permitted True`, `approved publishers ['Utharsika']`, `BLOCKERS none`. Reading only
the committed file would wrongly conclude that publishing is blocked. Equally, the file's
`enabled` flag is the live kill switch: set it false to withdraw authority.

## 7b. Digital Marketing EOD validation — the fourth source

**The problem this solves.** Digital Marketing people do not file their EOD on a My Work
sheet. They file it in the **DM Dashboard**, a separate application with its own
PostgreSQL server. Every EOD check this repository had was therefore blind to them, and
the one status it *could* see said the opposite of the truth. Measured on 2026-11-24:
the DM Dashboard held **10 submitted** reports and one `leave`, while
`staging_ai.eod_deadline_result` rated four of those same people **MISSING** and did not
evaluate six of them at all — its `eod_text` read *"No EOD: nothing written on the My Work
sheet"*, which is true about the sheet and false about the EOD. Folding the two statuses
into one would have reported ten compliant people as delinquent. **VERIFIED (2026-11-25).**

**The rule that follows.** A DM Dashboard submission is never inferred from My Work, in
either direction. The two travel as separate columns. `registry.data_location` row 84 says
the same in its own words.

### What the tool is

| Piece | Path | What it does |
| --- | --- | --- |
| Source reader and parser | `04_Build/collector/dm_dashboard_eod.py` | Opens the DM Dashboard read-only, reads `eod.daily_reports`, parses the report body |
| The two checkpoints | `automation/run_dm_checkpoint.py` | `--status`, `--preview`, `--live` for `0900` and `1500`. **This is the runner that publishes the tabs.** |
| Identifier matching | `04_Build/collector/dm_eod_match.py` | The one copy, shared by the checkpoint and the standalone runner |
| Escalation rows | `04_Build/collector/dm_escalation.py` | `Escalation History` rows, and the refusals |
| Per-employee validation | `automation/run_dm_eod_validation.py` | Assigned tasks vs the submitted EOD vs evidence; dry run by default |
| Report writer | `automation/write_dm_eod_row.py` | Writes one row to the DM workbook, then reads every written cell back |
| Source documentation | `09_Documentation/DM_DASHBOARD_EOD_SOURCE.md` | The verified schema, the traps, the open items |
| Approved values | `CONTRACT.md` §1.5 | The DM `blos_keys` list and each key's state |
| Tests | `06_QA/tests/test_dm_dashboard_eod.py`, `test_dm_eod_validation.py` | 79 on 2026-11-25; all fixtures synthetic |

```
python automation/run_dm_eod_validation.py --member <name> --staff-id <id> --date YYYY-MM-DD
python automation/write_dm_eod_row.py --payload <json> --expect-id <workbook id>          # dry run
python automation/write_dm_eod_row.py --payload <json> --expect-id <workbook id> --live   # needs go-ahead
```

### Where the data is, and what is not there

* Database `dm_dashboard`, PostgreSQL **16.15**, on its own host, role **`dev_reader`**.
  Read-only was **checked, not inferred from the name**: 192 SELECT grants, every
  `rolsuper` / `rolcreatedb` / `rolcreaterole` / `rolbypassrls` false, no `CREATE`.
  `sslmode=require` is passed explicitly because the stored URL carries none.
* `eod.daily_reports` — `member_name`, `staff_key`, `report_date`, `status`
  (`submitted` | `leave`), **`content` TEXT NOT NULL**, `source`, `created_at` (the real
  submission time), and **UNIQUE (member_name, report_date)**, so one report per person
  per day is enforced at source and needs no de-duplication downstream.
* **There is no task table.** Task descriptions, per-task durations, tiers, the employee's
  own reported total and the evidence links are all inside `content` and are therefore
  **parsed, never read from a column**. `EodReport` keeps stored columns and parsed values
  as separate attributes so no caller can confuse the two.
* The PostgreSQL copy cannot substitute. `registry.dm_eod_reports` holds **name, date and
  status only** — row 84 of `registry.data_location` says the report text is not copied, by
  design — and `registry.eod_task_log`'s last Digital Marketing row is **30 October 2026**.

### Reuse rules, each one load-bearing

1. **Source D is a claim, never an assignment.** It sits in the same class as source C
   (`PH_DAILY_REGISTER`): work an employee *says* they did.
   `dm_dashboard_eod.CONTRIBUTES_ASSIGNED_COUNT` is `False` and a test fails if it flips.
   The only assignment authority remains `staging_ai.person_board_post`.
2. **Match on identifiers only** — a shared SKU token or URL path. Wording similarity is
   not evidence that two descriptions are the same task; unmatched items are reported as
   `UNMATCHED_ASSIGNED` / `UNMATCHED_EOD_ACTIVITY` for a lead to investigate.
3. **Delivery is checked, not assumed.** On 2026-11-24/25 one DM employee's board took
   **131 posts**: 130 held at insert by MD-094 and one by the MD-067 send permit,
   `closed_at = created_at` on every one, and **none in `person_sheet_position`**. Counting
   them would have reported someone as failing 131 tasks they were never shown. They are
   reported separately under `System closed`. §5 is the same three gates.
4. **`person_sheet_position` is corroboration; the sheet is proof.** Google caches
   `IMPORTDATA` per URL, so a sheet can render an older build than the feed. Verified for
   one employee on 2026-11-25 by reading her own sheet: all 9 tasks reported in scope were
   present, 0 missing, 0 unexplained. The sheet is **weekly**, so it carries more rows than
   one day's scope (14 BP refs against 9) — expected, not a discrepancy.
5. **Column B `Updated` on a My Work sheet is the feed's BUILD stamp, not the employee's
   edit time.** Every row read `13:43 · 25 Nov` while the newest ingested
   `person_board_event` was **23 Nov 13:43 SL**, so the column-A updates on a sheet
   **cannot be dated**. They are neither credited to nor withheld from the work date, and
   the claimed/partial/blocked/not-done/no-update columns read `NOT VERIFIED` rather than a
   number. Crediting them would invent timeliness; counting them as absent would punish a
   stale ingestion.
6. **Two parsing traps.** Report rows carry **five cells against a four-column header**
   (the tier is written `C | Operational Necessity`), so a parser that trusts the header
   count loses either the duration or the tier; the parser handles both shapes and *warns*
   rather than resolving it quietly. And **evidence is a flat list, not a per-task column**,
   so proof cannot be attributed to one task without a heuristic and none is invented —
   `missing_evidence` is a count, never an attribution.
7. **An unreadable duration is `None`, never `0`.** A zero would shrink the calculated
   total and make an inconsistent report look consistent. `totals_agree` returns `None`
   when no total was stated, because "cannot be checked" is not "disagrees".
8. **Do not count narrative fragments as separate completed tasks**, and do not read a
   historical `verified=true` flag as independent validation until its semantics are
   established. The only source with a real proof verdict is
   `staging_ai.completion_review`.
9. **Evidence: an HTTP 429 is `SOURCE_THROTTLED`, a source fault** — reported separately
   from a genuine 404, and never a finding about the employee. A reachable page showing a
   meta description proves the attribute **exists now**, not who changed it or when, so no
   task is marked `VERIFIED_COMPLETED` from a page fetch alone.
10. **No score, no PASS, no FAIL** (CLAUDE.md). `Decision` carries `REVIEW` or
    `NOT VERIFIED` with a reason, and `write_dm_eod_row.py` **refuses** a payload containing
    `PASS`. `FAIL` would be wrong anyway on a day when the gates delivered nothing.
11. **D7: the EOD deadline is not a literal.** `run_dm_eod_validation.eod_cutoff_label()`
    reads the minute through `collector.checkpoints` and the state and authority from
    `config/dm_pilot.json`; the row-2 banner is handed the payload's own cell so one tab
    cannot carry two deadlines. `CONTRACT.md` §1.5 records the breach this replaced.
12. **The SQL trap worth naming:** `coalesce(close_note,'')` is required. An open post has a
    NULL `close_note`, and `NOT (NULL LIKE 'QUALITY_HOLD%')` is NULL, so a filter on the
    bare column **silently drops every genuinely open task**. A first run reported 367
    actionable tasks and 0 overdue for an employee who had 9 and 8.

### The two checkpoints, and what each tab is for

```
python automation/run_dm_checkpoint.py --status                      # what is configured and approved
python automation/run_dm_checkpoint.py --preview --checkpoint 0900   # render locally, no Google
python automation/run_dm_checkpoint.py --preview --checkpoint 1500
python automation/run_dm_checkpoint.py --live --checkpoint 1500      # needs live_reporting_enabled too
```

`--live` **asks**; `live_reporting_enabled` in the credential file outside
the repo **permits**. A `--live` left in a scheduled job's arguments before
anyone meant it still runs dry.

| Tab | Written by | Note |
| --- | --- | --- |
| `Central Task Queue` | **nobody** | An INPUT tab. The lead types here; a checkpoint never writes it. Reporting into it would overwrite a publisher-owned queue. |
| `Publish Requests` | **nobody** | The same. |
| `09-00 Assignment QA` | 09:00 only | Pinned to the 09:00 cutoff. `SNAPSHOT_TABS`; `--only` may never rewrite it. |
| `15-00 EOD Validation` | 15:00 only | Pinned likewise. 32 columns: 23 My Work + 9 DM Dashboard. |
| `Escalation History` | 15:00 only | Append-only. Tier 0, recipient `NOT_APPROVED` — DM has no approved recipient. |
| `Today's Assignments` | both | Posts **created** on the work date, with the class that decided whether they counted. |
| `Employee Task Updates` | both | Columns A, J, K from the employees' own sheets. |
| `Late Arrival Reconciliation`, `DM Sheet Links`, `Source Health` | both | A picture of now; each says so in its own `Collected At`. |
| `Daily Archive Index` | both | One append-only row per run key: the proof a checkpoint happened. |

**Two different questions about one day, and the bug that came of mixing
them.** `Today's Assignments` wants what ARRIVED on the date
(`POSTS_CREATED_SQL`); `15-00 EOD Validation` wants what the employee was
CARRYING (`POSTS_IN_SCOPE_SQL`). The EOD tab was built from the created-today
set until 2026-11-25, which counted 65 gate-held posts as one employee's
workload — reporting 65 "not done" — and omitted her 9 carried-over open
tasks entirely. **VERIFIED (2026-11-25).**

### Open items — DM

1. **`mapping_confirmed` is false for all 16 DM members.** The directory is a system of
   record for employment, not a human sign-off that a given My Work sheet is the one to
   read. 8 of 13 active members do not match on name, and one EOD id already resolves to
   two different people in the older EOD app, so **fuzzy matching must not be used**;
   report `IDENTITY_UNRESOLVED` instead. Flipping the flag is an approval, not a code change.
2. **`run_dm_eod_validation.py` cannot reach `order_management_copy` unattended** — the
   configured credential is the `postgres` one changed server-side on 2026-11-18, and
   `ops_admin` / `postgres` / `ph_pgsql` are refused by name
   (`collector.ph_reader.FORBIDDEN_USERS`). It needs a least-privilege read-only role.
3. **No DM scheduler is installed, deliberately**: no execution time or access policy is
   approved. `Today's Assignments` and `Employee Task Updates` are
   `run_dm_checkpoint.py`'s tabs and go stale while that stands. And a 15:00
   trigger **cannot see a DM Dashboard EOD**: the pilot employee filed at 17:47
   SL and 17:49 SL on consecutive days, and MD-064's own breach job runs at
   15:55. `CONTRACT.md` §1.6 holds the proposal, and why simply moving the
   trigger later is refused rather than convenient.
3b. **`config/dm_mywork_sources.json` carries one employee**, the pilot. The
   other fifteen are deliberately absent so `dm_roster` reports them
   `UNRESOLVED` rather than letting a placeholder read as a mapping. The
   fifteen `NO_MY_WORK_SHEET` refusals each 15:00 run are that gap, not a fault.
4. **`person_board_event` ingestion is stale** since 2026-11-23 13:43 SL — see rule 5.
5. **The My Work summary endpoint is unavailable** (no access key on this machine),
   reported as `SOURCE_UNAVAILABLE`. The database and `person_sheet_position` are used
   instead and are stronger delivery evidence.
6. **A known drift:** one post read `CLOSED · quality 4/5` on an employee's sheet while
   `person_board_post.closed_at` was still NULL. The sheet render and the post row can
   disagree, so neither alone settles completion.

## 8. Repository navigation — corrected 2026-11-25

| Purpose | Path | Status |
| --- | --- | --- |
| Approved values and approval records | `CONTRACT.md` | VERIFIED, created 2026-11-25 |
| Collector and business logic | `04_Build/collector/` | VERIFIED |
| Automation and scheduler | `automation/` | VERIFIED |
| Automated tests | `06_QA/tests/` | VERIFIED |
| Team configuration | `config/teams.json` | VERIFIED |
| Digital Marketing values (`blos_keys` in `CONTRACT.md` §1.5) | `config/dm_pilot.json`, via `collector.team_profile` key `dm` | VERIFIED 2026-11-25 |
| Digital Marketing EOD source, parser, runner, writer | `04_Build/collector/dm_dashboard_eod.py`, `automation/run_dm_eod_validation.py`, `automation/write_dm_eod_row.py` → §7b | VERIFIED 2026-11-25 |
| Digital Marketing source documentation | `09_Documentation/DM_DASHBOARD_EOD_SOURCE.md` | VERIFIED 2026-11-25 |
| Protected Sheet ids | `config/sheets.json` (git-ignored); example `config/sheets.example.json` | VERIFIED |
| Delivery credential + standing approval | `~/.eod_secrets/team18_delivery.json` (outside the repo) | VERIFIED |
| Google OAuth token | `~/.eod_secrets/gsheets_token.json`, via `automation/google_credentials.py` | VERIFIED |
| Developer working context | `CLAUDE.md`, `memory/RESUME.md`, `memory/DECISIONS.md` | VERIFIED |
| Approved scheduler installer | `automation/install_reconciliation_checkpoint_task.ps1` | VERIFIED |

Four facts v1.0.0 got wrong or left stale, all **VERIFIED (2026-11-25)**:

1. **Remote.** Both `origin` and `apirame` now point at
   `https://github.com/ledsone-tech/Apirame-EOD-Validation.git`. Earlier notes describing
   `origin` as a separate read-only Peries remote are superseded.
2. **Branch.** Current working branch is `feature/team18-three-source-eod`, not
   `dev/team18-central-task-queue`.
3. **Operational workbook.** `memory/RESUME.md` names an "OPERATIONAL v4" spreadsheet id —
   **superseded**. The live workbook is the v2 id held as `spreadsheet_id` in
   `~/.eod_secrets/team18_delivery.json`, which is what the briefs, the real queue rows and
   every delivered task use.
4. **Apps Script.** The `09_Documentation/team18_*.gs` path has never been installed and
   **cannot be inspected from here**: the stored OAuth token carries one scope,
   `auth/spreadsheets`, so there is no Apps Script or Drive API access. Never report a
   trigger as installed or absent from API evidence.

Safe commands from the repository root (check flag support first):

```powershell
python -m pytest 06_QA/tests -q
python automation/run_live_checkpoint.py --status
python automation/publish_request_worker.py --status
python automation/run_queue_publisher.py --checkpoint 0830     # read-only in every mode
python automation/issue_task_ids.py --sheet-id <id>            # dry run
git remote -v; git status --short; git diff --check
```

**Do not run `--live`, deploy, alter scheduled tasks, grant database permissions, or publish
to Sheets by default.** Get explicit authorization, inspect the current command's behaviour,
and preserve rollback details. Scheduled tasks previously reported:
`Team18_Assignment_QA_0900`, `Team18_EOD_Validation_1500`,
`Team18_Central_Queue_Publisher_1745`, `Team18_Central_Queue_Publisher_0830`; existence and
configuration must be checked on the actual machine. **The two Central Queue jobs are
installed dry-run only — their registered actions carry no `--live`**, because live task
publishing was pending Suman's approval when they were registered; the standing approval in
§7 was recorded later and in the delivery config, not in the scheduled actions. Audit
evidence is `~/.eod_secrets/team18_delivery_audit.jsonl`. Scheduled tasks here run
Interactive / LeastPrivilege — S4U and Highest are not available.

## 9. Business rules and BLOS (D7)

- Never introduce a new hard-coded **management-controlled** threshold or time into Python,
  SQL, or a scheduler script. Document real key name, type, allowed values, owner, effective
  date, failure fallback and source in `CONTRACT.md`.
- v1.0.0 listed two constants as unlocated "review targets". Both are now located,
  **VERIFIED (2026-11-25)**:
  - **17:45 publish cutoff** — `automation/run_queue_publisher.py:80,86`
    (`TASK_TIMES`, `EARLIEST`), *not* `publish_one_approved_task.py`, which only references
    it. Still an unapproved literal; it belongs in BLOS.
  - **10-minute stale threshold** — `04_Build/collector/publish_requests.py:117`
    (`STALE_PROCESSING_MINUTES`), alongside `MAX_ATTEMPTS = 3` at line 122. Both are
    technically justified retry timeouts rather than business policy; record that
    distinction rather than converting them to BLOS keys reflexively.
- **The 17:45 reconciliation checkpoint is the worked example of doing D7 right.**
  Approved 2026-11-25 by **Apirame** at **17:45 Asia/Colombo**, and this is the lesson:
  **a cutoff and a trigger are two different settings.** `time` (17:45) is the business
  snapshot cutoff the requester approved; `run_at` (17:55) is when Windows fires the job,
  clear of `Team18_Central_Queue_Publisher_1745`'s minute and its Sheets quota contention.
  An earlier attempt moved the *cutoff* to 17:50 to dodge the collision, which quietly
  changed the business rule to solve a scheduling problem — the wrong layer. The run pins
  its snapshot to 17:45 and labels the basis `RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT`;
  it never claims to have observed 17:45, and `load()` refuses a `run_at` before its
  cutoff. Both live in `config/team18_pilot.json` -> `reconciliation_checkpoint` with
  `approved_by`/`approved_at`, and **three layers refuse while either field is blank**:
  `checkpoints.cutoff_for('1745')` raises, `run_three_source_checkpoint.py --checkpoint
  1745` exits 2 with one line, and `install_reconciliation_checkpoint_task.ps1` will not
  register the Windows trigger even with `-Live`. Clearing either field withdraws the
  approval with no code change. `management_signoff` is held **PENDING** — an operational
  approval is not a management sign-off, and neither is written as the other. Full record
  in `CONTRACT.md` §1.
- **A merge key must carry every dimension that distinguishes a row.** `qa_0900_row`
  hardcoded `0900` into `Snapshot Key`, which is the `Three-Source 09-00 QA` tab's merge
  key — so the 17:45 reading of an employee silently *replaced* their 09:00 snapshot for
  the same date. One literal broke two stated rules at once. Found only by reading back a
  live write, not by any test that existed. `test_snapshot_key_carries_checkpoint.py`.
- Gate thresholds live in `staging_ai.engine_config`, not in this repository:
  `quality_min_why_chars` (80), `lead_review_mode` (PARALLEL), `lead_review_batch_max` (20),
  `two_objectives_gate` (HOLD). Read them live; do not hard-code them anywhere.
- **Digital Marketing has its own `blos_keys` list: `CONTRACT.md` §1.5.** Every DM key
  carries its state, and PROPOSED is not a management rule. One breach was found and fixed
  on 2026-11-25: the DM EOD deadline was published as the literal `15:00 (VERIFIED, MD-064)`
  from `run_dm_eod_validation.py` and repeated in the writer's banner. Both now derive it
  from `config/dm_pilot.json`, and a source scan test fails on any `"HH:MM"` literal on an
  executable line of the runner.
- Distinguish clock scheduling, retry timeouts and management business policy. Do not invent
  BLOS keys or alter semantics to pass a compliance checklist. `CONTRACT.md` §1.5 names what
  is **deliberately not** a BLOS key — timeouts, sheet layout, published column headings —
  so the list is not padded with things that only look like settings.
- The 15:00 My Work deadline is historically documented; verify the current approval and the
  working-day calendar. It does not establish a PH register deadline.

## 10. Access, security, and the database boundary

- **Source databases are read-only for collectors and for all investigation.** No INSERT,
  UPDATE, DELETE, DDL, or temporary/staging tables — not even in a sandbox schema. To
  compare a spreadsheet against the database, parse it in memory and inject the rows as an
  inline `VALUES` CTE. The only sanctioned write path is `fn_task_submit` through the
  publishing doors in §7, and that is a product action, not an investigation.
- Two separate database contexts exist: `order_management_copy` (assignment/board) and
  `ph_dashboard` (retrospective PH evidence). Credentials are **not** interchangeable; never
  copy a DSN or password between them.
- The Windows PH read-only role `ph_ops_readonly` previously failed with
  `no pg_hba.conf entry` — a **network access rule** issue, which does not establish that
  SELECT grants are missing. An owner account connected, but a privileged account is **not
  approved for unattended EOD jobs**. INHERITED; re-check.
- Role `apirame_ro` has SELECT on 36 objects and no write anywhere, but **no SELECT** on
  `person_sheet_position`, `person_board_event`, `v_mywork_day_record`,
  `ph_holder_staff_map`, `ph_sheet_link` or `routine_task_catalog` — so it cannot run the §6
  proof chain. Its password is undelivered (blocker B-12).
- Keep secrets only in approved local secret storage or environment variables — never in
  Git, chat, screenshots, logs, sheets, or this file. Rotate anything leaked.
- No restricted employee Sheet or Discord access without permission. Do not alter production
  data without explicit authorization.

## 11. Operational failure modes already seen

Each of these cost a day. **VERIFIED** unless marked.

- **Gate-held task reported as delivered.** The whole of §5. Symptom: queue row
  `SYNC_FAILED`, request row `SUBMITTED`, nothing on the sheet. Diagnosis: read
  `close_note`.
- **Stale sheet with a correct feed.** §6 hop 4. Symptom: the database and the feed are
  current, the employee sees yesterday. Fix: bump the `&r=` token in B4.
- **Sheets 429 read-quota.** The quota counts **requests per minute per user** (~60), not
  bytes, so narrow reads are the fix, not smaller payloads: `col_values(1)` for duplicate
  guards, size clears from `col_count`/`row_count`, and pass values already written into
  `style_workbook(values_by_tab=...)` instead of reading them back. A full checkpoint makes
  ~50 reads in one minute.
- **Checkpoint failing *after* writing its tabs.** On 2026-11-19 a 429 inside
  `append_archive` left four tabs holding the 09:00 reading while `Daily Archive Index` got
  no row and the run key was unspent, because `save_ledger` ran *after* `append_archive`.
  Now ledger-first, with `PARTIAL_WRITE` / exit 5 and
  `--recover-archive [--reconstruct] --checkpoint <cp> --date <d> --live` to append only the
  owed index row. **`--status` showing no run for a day does not mean the tabs are stale** —
  check `%LOCALAPPDATA%\team18_live_checkpoint.log` and the tabs' own banner stamps.
- **A failed login reading as an empty team.** On 2026-11-18 at 15:00:02 the task database
  refused the password that had worked at 09:00:02. The run recorded `db=UNAVAILABLE` and
  carried on with `posts_today = []`; because `write_block` clears the grid before writing,
  the six assignments the 09:00 run had verified were **deleted**, five employees were
  reported as having no task in scope, and the run exited `OK` rc=0 — because "OK" only ever
  meant "Google accepted what we sent". Now `collector.source_gate` holds the state,
  `DB_DERIVED_TABS` names the three tabs at risk, `SheetWriter.preserve` clears nothing, and
  the status is `DB_UNAVAILABLE` / `COLLECTION_FAILED` with **exit 4**. A rejected password
  is not retried; a refused socket is.
- **Exit codes carry the meaning, not the word "OK".** Exit 3 = a queue row is owed an
  action (08:30 pass). Exit 4 = source unavailable, DB-derived tabs preserved. Exit 5 =
  `PARTIAL_WRITE`, tabs written but the archive row owed. Never read rc=0 as "the data is
  right".
- **A missing DSN that silently opened a different database.** Found 2026-11-25 while
  validating the reconciliation checkpoint. `live_team18.LiveDb.__init__` does `dsn or read_dsn()`,
  and `read_dsn()` returns the **order_management_copy** credential, so passing an absent
  `ph_dashboard_dsn` straight through connected source C to the wrong database as
  `ops_admin` - a role `ph_reader.FORBIDDEN_USERS` exists to keep out of this job - and ran
  the allocation query there. It surfaced only because `ph_allocation_employee` does not
  exist in that database; **a colliding table name would have attributed one database's
  rows to the other's people and reported OK.** Fixed by `_require_ph_dsn`, which refuses an
  absent DSN and a privileged role in it, importing the one forbidden list rather than
  holding a second opinion. Tests: `06_QA/tests/test_ph_dsn_no_fallback.py`. **Lesson that
  generalises: `x or default()` in a connection constructor is a fallback you did not ask
  for. Check what the default is before passing a maybe-empty value.**
- **Open queue rows needing a human.** `TMP-18-0002` reads `SYNC_FAILED` + `INCOMPLETE`
  since 2026-11-18 — root cause in §5: `Objective = OBJ-9` tripped MD-094 Q19 and BP-294275
  was held. The `BOT-BP-*` mirror rows raise `MISSING_BP_REF` on every issuer run by design
  (`task_identity.is_temp_ref` rejects a `BOT-` id, which is one of the three guards that
  stop a read-only mirror becoming a second task). Neither is a regression; do not "fix"
  them silently.

## 12. Minimum regression and acceptance tests

1. Five roster staff matched against source ids, exceptions visible.
2. Assignment count equals source rows; unpublished queue drafts excluded.
3. New-before-09:00 and carried-forward calculated separately; reruns idempotent.
4. `DONE` plus missing or uninspected proof never becomes verified completion.
5. System close / withdrawal / rejection never counts as staff-completed.
6. Wrong SKU, actor, date or CA correction version produces mismatch/review.
7. An unavailable PH Dashboard / My Work / listing tool propagates `NOT VERIFIED`, never a
   fabricated zero.
8. Deadline/timezone checked separately from quality outcomes; a late PH submission is not
   automatically a policy failure.
9. No score issued until a signed-off policy exists.
10. Existing workbook structure and history protected; dry-run before any authorized live
    write, then read-back verification.
11. **A task held by any of the three gates is reported as held, never as delivered, and its
    `close_note` is surfaced verbatim.**
12. **A delivery claim fails unless all four §6 hops pass.** A test that asserts only a
    `post_id` is insufficient and must be treated as a coverage gap.
13. **A resubmission after a hold uses a new Task ID**; reusing a spent `source_ref` must be
    refused, not retried.
14. Failures record exact error, source/task reference, expected vs actual, proof reference,
    severity, escalation owner and retest state.
15. Cases include happy path, missing evidence, duplicate rows, mapping conflict,
    late-arriving records, source outages and repeat runs.

**Pilot sign-off:** a dated, user-authored measurable PASS/FAIL criterion must exist on the
Developer Dashboard before claiming D1/S1 compliance. Do not invent or backdate it. Show run
identifiers, measured reconciliations, test output, workbook read-back and approver
sign-off. **Unit test PASS alone is not proof of live EOD success.**

## 13. Roles, outputs, and escalation

| Role | Allowed / required | Must not |
| --- | --- | --- |
| Requesting user | Supply objective, benefit, validation point, named requester/approver, dated measurable binary success test on the Dashboard | Replace authored text with attachment-only evidence |
| Grok / Claude Code | Investigate, implement approved scope only, write tests, push small reviewable commits, produce reproducible proof | Claim an untested integration works; use owner DB credentials for a scheduler; report a gate-held task as delivered |
| Apirame | Independent evidence-based QA; maintain PASS/FAIL/REVIEW/NOT VERIFIED with source links | Write or fix production code; change production data |
| Suman | Approve access and escalations, supervise QA, obtain policy sign-off | Assume unapproved thresholds or audit dates |

A useful QA issue entry:
`Test ID | Work date/timezone | Employee ID | Task/source reference | Expected | Actual | Exact error | Evidence location | Status | Owner | Retest result`.

## 14. Developer Standard compliance evidence checklist

- **D1 / S1** — original user-authored requirement on the Dashboard, named requester and
  sign-off, timestamped, one dated measurable success rule, **before build**.
- **D2** — developer's personally written objective before build, naming the existing tool,
  the code tool, `CONTRACT.md` and `SKILL.md`.
- **D3** — daily plan by 08:30 SL, timestamps verified, never backdated.
- **D4** — real code pushed by 15:00 SL to a company-readable `ledsone-tech` repository;
  check commit id and remote permissions.
- **D5** — any approved database change represented by versioned, reviewable SQL in Git.
  Never assume a database change occurred.
- **D7** — business constants resolved via approved BLOS keys and documented contracts; see
  §9 for the two now located.
- **S2–S6** — existing-asset search before building; scoped reviewable changes; tests for
  substantial logic; no generated or private data in Git; an independent LLM-readable
  `SKILL.md` and `CONTRACT.md` plus evidence.
- **S7** — operational benefit measured with baseline, outcome, observation window and
  reproducible run evidence. Do not fabricate results.

A previous compliance review found D1/D2/D3/D7/S1/S7 **FAIL**, D4 **PASS**, and D5/S2–S6
**NOT VERIFIED**. This file helps remediate documentation; it **does not** retroactively turn
those failures into PASS.

## 15. Stop conditions and handover format

Stop, or mark **BLOCKED**, if: access is denied; a mapping is unresolved; evidence cannot be
inspected; a source timestamp is missing; queue publishing is ambiguous; an unapproved
business threshold would be required; a collector would make writes; an intended live sheet
update is unapproved; **or a send permit for the task's resolved `KIND:` scope is CLOSED**
— in that last case do not submit, because the submission would spend the `source_ref` and
produce a task no one can ever receive.

End every development or QA session with:

```text
Objective and Dashboard task ID:
Date/timezone:
Existing capability reviewed:
Files changed / commit / company GitHub link:
Tests run / exact results:
Dry-run vs real production check:
Source coverage and missing evidence:
Gate verdicts seen (MD-067 / MD-094 / send_permit):
Delivery proof — all four hops, or which hop failed:
PASS / FAIL / REVIEW / NOT VERIFIED findings:
D1-D7 and S1-S7 compliance status:
Known blockers, owner, next action:
```

## 16. Provenance and confidence

v1.3.0 revises v1.2.0 (2026-11-25), which revised v1.0.0 (2026-11-24), prepared from the
project handover **Yarl PH EOD Validation System — Utharsika Team Pilot: Technical Workflow
& Implementation Plan** (04 Nov 2026) and the supplied `CLAUDE.md`.

v1.3.0 records the 17:45 cutoff / 17:55 trigger split and its approval (Apirame,
management sign-off PENDING), the snapshot-key defect, and the consolidation of the DM
Dilaksi module into this repository. Suite at that point: **2,255 passed, 5 skipped**.

Everything tagged **VERIFIED (2026-11-25)** was re-checked that day: trigger function bodies
via `pg_get_functiondef`; `send_permit`, `engine_config`, `task_kind_rule`,
`task_objective_map`, `job_registry`, `v_person_canonical` and `person_sheet_position` by
read-only SELECT; the live feed CSV by HTTP GET; the workbook and the employee My Work sheet
by authorized read; and the repository files and Git remote on this machine. The end-to-end
trace was TMP-18-0008 → BP-444742 (held by `send_permit`, never delivered) and
TMP-18-0009 → BP-479516 (delivered and read back on the employee's sheet at 09:01 SL).

Everything tagged **INHERITED** is unverified and may be stale. Live repository files,
current team membership, permissions, implementation flags, BLOS keys and production runs
must be re-verified before they are relied on. No passwords, DSNs, spreadsheet ids, feed
keys or employee evidence are embedded in this file.
