---
name: yarl-ph-eod-validation
version: 1.5.0
description: Evidence-first development, operation, and QA handover for the Yarl PH EOD Validation System, its Central Task Queue, and the Digital Marketing EOD validation that extends it - starting with Utharsika Team (Team 18).
owner: Yarl PH EOD Validation project (named code owner still to be confirmed)
status: project-specific operating skill; claims are tagged VERIFIED or INHERITED, and INHERITED claims must be re-checked before they are relied on
repository: ledsone-tech/Apirame-EOD-Validation
updated: 2026-11-27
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

**What changed in 1.5.0.** Digital Marketing has an approved Task ID namespace,
`TMP-DM-NNNN`, typed by a human (`CONTRACT.md` §1.7, approved by Apirame 2026-11-27,
management sign-off PENDING). §9 carries the three lessons from it, and they generalise
past this one value: a constant that three files disagree about is configuration that was
never given a home; `x or default()` in a lookup is a fallback nobody asked for, here one
that would have stamped Team 18 ids on DM rows; and retyping a pattern instead of
importing it is how two opinions about one shape start. The retired `DM-TSK-` was never
issued by any code path. Suite: **2,610 passed, 5 skipped**.

**What changed in 1.4.0.** §7b now carries the DM database source mapping (field names
read from live `information_schema` on 2026-11-26), the end-to-end pipeline with the nine
rules it is bound by, the Google Sheet output mapping for all fourteen tabs with each one's
writer, write mode and dedupe key, and what historical-data protection actually
implements. It also **corrects three claims this file previously made**:

- *"No DM scheduler is installed"* — two jobs **are** installed (preview-only, publishing
  nothing). Open item 3.
- *"`run_dm_eod_validation.py` cannot reach `order_management_copy`"* — it **reaches it,
  as `ops_admin`**, a role `FORBIDDEN_USERS` names, with no authorisation recorded and no
  name refusal on the DM path. Still not a write path — the session is read-only and every
  statement is screened — but the grants are present and unsigned-for. **Open item 2, and
  the most important correction in this version.**
- *"`person_board_event` ingestion is stale"* — it has **resumed**. Open item 4.
- the D1 v3 annex's history-loss blocker was **already fixed** by `history_block` before
  the annex was written.

A defect was found while writing the output mapping and fixed in `1ad9d25`:
`Source Health` deduped on column A, the work date, so the 09:00 run claimed the date and
the 15:00 run appended nothing. **VERIFIED (2026-11-26).**

## 0.1 If you were asked to build the wider platform

A brief exists to turn this checker into a central work-management platform
across all eight groups, with task creation, escalation, scheduling and a UI
redesign. Before writing any of it, read
`09_Documentation/PLATFORM_PHASE0_AUDIT.md`.

It will save you from four specific mistakes, each of which looks reasonable:

1. Building multi-team reads. The reader already takes any group; what is
   missing is `config/sheets.json`, which no code can supply.
2. Implementing a 09:00 escalation. No approved rule exists. Writing one
   invents a management decision.
3. Trusting the reported publishing schedules. Two of the six have never run.
4. Treating `closed_at` as completion. Use `department_eod.completion`; on
   real data 85% of one team's closures were engine refusals the employee
   never saw.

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
| Employee updates | Authorized My Work Google Sheets | Tab is literally named `Untitled`; header row 4. **THREE layouts, not one (measured 2026-12-03, CONTRACT §1.22).** *v2* (teams 18/19/22/23 + DM): status **A**, `Ref` **C**, notes **J**, proof URL **K**. *v2-evidence* (Renuha, staff 114): same, but **J is `Your evidence / reply` and there is no K** — one column holds note and proof. *v3* (staff 36/144/324): status **A** headed `MY ANSWER`, `Ref` in **B**, feedback **J**, **no proof column and no `Updated` column at all**. `mywork_sheet.choose_layout` matches **by caption, never by position**, and refuses a sheet matching none. On a merged layout a URL in the note cell is the proof and the row says `proof_from_note=True`; a blank there is weaker than a blank v2 K. **VERIFIED (2026-11-25; layouts 2026-12-03).** A link's presence is not proof verification. |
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

**The sheet now refreshes itself (added 2026-12-02).** After a successful
submission the worker calls `deliver_now`, which does three things in order and
logs one `delivery <STATE>` line: rebuilds that **one** employee's feed
(`fn_job_person_sheet_feed_v2(p_only => staff)`, plus `_v3` if
`engine_config.mywork_v3_staff_ids` names them), rewrites the `r=` stamp in
cell **B4** of their sheet so `IMPORTDATA` fetches again, then re-reads their
sheet up to `EOD_SHEET_REFRESH_ATTEMPTS` times. States:
`TASK_SAVED` → `FEED_UPDATED` → `SHEET_REFRESH_PENDING` → `DELIVERED`, with
`DELIVERY_FAILED` for a concrete fault. **`DELIVERED` means the BP reference
was read back from that employee's own Google Sheet** — nothing else earns it,
and `SHEET_REFRESH_PENDING` is not a failure. Rules in `CONTRACT.md` §3.1a;
logic in `collector/sheet_refresh.py`; it writes B4 and nothing else, ever.

**Task ID issuing, teams 19/22/23 (added 2026-11-30).** The allocator was
*the highest id on the tab*, so deleting the highest row reissued its
number - measured: `TMP-19-0001` alone on the tab issued `TMP-19-0002`
again. `collector.task_id_sequence` is now the authority for those three:
a monotonic per-team high-water mark, allocation under an exclusive lock,
and `observe()` raising the mark to a manually typed id so manual and
automatic are ONE sequence. It refuses to allocate until seeded from the
max in **both** the sheet and `staging_ai.person_board_post`. It is a
local file, not a table: CLAUDE.md is read-only against every database.
**Team 18 is absent from `STORE_TEAMS` and keeps its tab behaviour.**
Dual mode `MANUAL_OR_AUTOMATIC` exists and **no team is in it**; all
three are `MANUAL_ONLY` with `management_signoff: PENDING`, so nothing
allocates. Publishing is wired and fail-closed - a `publish_profile`
grants nothing, and `resolve_publisher` refuses every identity because
`publishers.entries` is `[]`. See `CONTRACT.md` 1.9b and
`09_Documentation/QA_TASK_ID_AND_PUBLISHING_2026-11-30.md`.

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
| Assignment sources | `04_Build/collector/dm_sources.py` | The DM connection, and post classification by `created_by` — a source field, never task wording |
| Roster and identity | `04_Build/collector/dm_roster.py` | The 16 members, from the reviewed snapshot in `config/dm_pilot.json`; `UNRESOLVED` rather than a guess |
| Tab shapes | `04_Build/collector/dm_workbook.py` | The eleven `TabSpec`s, the write-mode lists, and `dedupe_key` |
| The Google writer | `04_Build/collector/dm_writer.py` | Write, hold, append, and read every written cell back |
| History preservation | `04_Build/collector/history_block.py` | Today's block on top, every other work date underneath, newest first |
| Source documentation | `09_Documentation/DM_DASHBOARD_EOD_SOURCE.md` | The verified schema, the traps, the open items |
| Approved values | `CONTRACT.md` §1.5 | The DM `blos_keys` list and each key's state |
| Tests | `06_QA/tests/test_dm_*.py` (13 files) | **2026-11-26: `pytest -k dm` → 434 passed, 5 failed**, up from 79 on 2026-11-25. The five are pre-existing and not DM — `test_dm_apps_script.py` needs a Team 18 `.gs` source that is not in this tree. All fixtures synthetic: no staff name, credential, spreadsheet id or employee content is committed |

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
13. **A second SQL trap, and it changed published numbers.**
    `person_sheet_position` holds one row per RENDER - up to **four** for a
    single task in the live data - so joining it raw multiplies the post.
    `POSTS_IN_SCOPE_SQL` returned **92 rows for 76 distinct posts** for one
    employee, and those 16 duplicates were counted as real tasks: the
    `15-00 EOD Validation` row published on 2026-11-25 read 25 tasks in
    scope when the true figure was **9**. Both queries now collapse it to
    one row per `(staff_id, item_id)` in a CTE before joining, taking
    `min(first_shown_at)` - the earliest render, which is what the column
    name means. `test_the_sheet_position_join_cannot_multiply_a_post`
    asserts on the SQL text, because no input makes a fanning join safe.
14. **The readable report is a VIEW, never a second opinion.**
    `DM Task vs EOD Validation Report` renders the same verified facts
    task-wise; it adds no claim the audit tab does not already support. On
    the audit tab a match COUNT reads `NOT_VERIFIABLE` when neither side
    carried an identifier, because a count there implies a measurement. On
    the readable report each row's verdict is `UNMATCHED_ASSIGNED` - which
    is literally true - and the reason column says whether nothing matched
    or nothing could be compared. Both are honest; they answer different
    questions.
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
| `15-00 EOD Validation` | 15:00 only | Pinned likewise. 23 columns: exactly Team 18's. |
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

### The database sources — what is read, and by what

Column names below were read from live `information_schema` / `pg_constraint`
on **2026-11-26**, read-only, against `order_management_copy`. The `dm_dashboard`
columns were **not** re-read today — that server has no MCP bridge and its only
credential is the one awaiting rotation (P4) — so they carry the field list the
code actually binds plus `09_Documentation/DM_DASHBOARD_EOD_SOURCE.md` §3, and
are marked accordingly.

**Read `Consumed by` before trusting a row.** Three of the nine objects the D1 v3
annex lists are **named in documentation and read by no DM module**. Listing an
object is not evidence that the runtime opens it.

#### `order_management_copy` — the assignment side

| Object | Purpose in DM EOD validation | Verified columns | Keys | Consumed by | Evidence |
|---|---|---|---|---|---|
| `staging_ai.person_board_post` | **The only assignment authority.** What the employee was given, when, by whom, and whether it was closed | `post_id` bigint · `staff_id` int · `priority` · `text` · `detail` · `due_on` date · `created_at` timestamptz · `created_by` · `closed_at` · `close_note` · `capture_field` · `author_llm` · `owner_bot` · `source_ref` · `value_gbp_week` · `result_gbp_week` · `value_kind` · `objective` · `objective_how` (19 columns) | PK `(post_id)`. **No FK to staff.** Identity is `staff_id` → `v_staff_directory.staff_id` by convention | `collector.live_team18` `POSTS_IN_SCOPE_SQL` / `POSTS_CREATED_SQL`, via `run_dm_checkpoint.py`; `run_dm_eod_validation.Q_TASKS` | **LIVE VERIFIED 2026-11-26**: 21,457 rows, newest `created_at` 08:53 SL today |
| `staging_ai.person_sheet_position` | Delivery corroboration: did the post ever render to the employee's own sheet | `staff_id` int · `week_start` date · `item_id` text · `pos` int · `first_shown_at` timestamptz (5 columns) | PK `(staff_id, week_start, item_id)`. **Joins on a constructed string**, `item_id = 'BP-' \|\| post_id::text`, not on a key | same two queries, as a `LEFT JOIN`; `run_dm_eod_validation.Q_TASKS` as an `EXISTS` sub-select (`on_sheet`) | **LIVE VERIFIED 2026-11-26**: 9,389 rows, newest `first_shown_at` 07:47 SL today |
| `staging_ai.task_gate_log` | The gate verdict that decides whether a post was ever delivered. **Not in the D1 v3 annex's nine objects, and load-bearing** | `post_id` bigint · `staff_id` · `bot` · `author_llm` · `created_by` · `source_ref` · `verdict` · `rule` · `reason` · `decided_at` (10 columns) | PK `(post_id)` — **one row per post**, so the `DISTINCT ON (post_id) … ORDER BY decided_at DESC` in both queries is defensive, not required | the `g` CTE of `POSTS_IN_SCOPE_SQL` / `POSTS_CREATED_SQL` | **LIVE VERIFIED 2026-11-26** |
| `staging_ai.completion_review` | The **only** source carrying a real proof verdict. Nothing else may say `VERIFIED_COMPLETED` | 29 columns. Bound by the runner: `item_id` · `item_text` · `claimed_at` · `claim_action` · `proof_present` · `proof_is_link` · `proof_matches_task` · `proof_reachable` · `on_time` · `score` int · `verdict`. Also present: `review_id` · `staff_id` · `proof` · `note` · `note_explains` · `proof_checked_at` · `reason` · `lead_id` · `lead_told_at` · `member_told_at` · `result_due` · `result_checked_at` · `result_verdict` · `result_note` · `reviewed_at` · `human_verdict` · `human_graded_by` · `human_graded_at` | PK `(review_id)`, UNIQUE `(staff_id, item_id, claimed_at)` | **`run_dm_eod_validation.Q_REVIEWS` only.** `run_dm_checkpoint.py` — the runner that publishes the tabs — **does not read it**, so no published tab carries a `completion_review` verdict | **LIVE VERIFIED 2026-11-26** (columns); per-employee rows not re-read |
| `staging_ai.v_staff_directory` | Staff identity, department and team | `staff_id` int · `name` · `designation` · `department` · `team` · `staff_type` · `staff_level` · `joined_date` **text** (8 columns) | A **VIEW** — no PK, no constraints, every column nullable | **`run_dm_eod_validation.Q_DIRECTORY` only** (one staff id at a time). `collector.dm_roster` does **not** query it at runtime: it reads the committed snapshot in `config/dm_pilot.json` taken read-only on 2026-11-23 | **LIVE VERIFIED 2026-11-26**: 16 rows for `department = 'Digital Marketing'` — still the 16 the snapshot holds |
| `staging_ai.person_board_event` | Would date an employee's own update. **Read by no DM module** | `event_id` bigint · `staff_id` int · `item_id` text · `progress` · `note` · `proof` · `lead_comment` · `stl_comment` · `action` · `at` timestamptz (10 columns) | PK `(event_id)`. `item_id` is the same `'BP-<post_id>'` string | **nothing in the DM path.** `collector.extract` reads it on the PH side; `collector.dm_escalation` only *names* it in a refusal message | **LIVE VERIFIED 2026-11-26** — and see open item 4: **ingestion has resumed** |
| `registry.dm_eod_reports` | A status-only copy of the DM Dashboard submissions, inside the assignment database. **Read by no module** | `report_id` bigint NOT NULL · `member_name` · `staff_key` · `report_date` date · `status` · `loaded_at` timestamptz NOT NULL (6 columns) | PK `(report_id)` | **nothing.** Named in `dm_dashboard_eod.py`'s docstring and in `DM_DASHBOARD_EOD_SOURCE.md` §1 to explain why it **cannot** substitute for the real source — it holds no report text | **LIVE VERIFIED 2026-11-26**: 2,146 rows, 21 distinct `member_name`, newest `report_date` 2026-11-25, `loaded_at` 08:20 SL today. The sync is alive; the text still is not copied |

#### `dm_dashboard` — the claim side

PostgreSQL **16.15** on its own host, role **`dev_reader`**, `sslmode=require`
passed explicitly because the stored URL carries none.

| Object | Purpose in DM EOD validation | Columns | Keys | Consumed by | Evidence |
|---|---|---|---|---|---|
| `eod.daily_reports` | The EOD the employee actually filed, with its **real** submission time | Bound by `Q_REPORT`: `id` · `member_name` · `staff_key` · `report_date` · `status` · `content` · `word_count` · `content_hash` · `source` · `submitted_by` · `created_at` · `updated_at`. Also documented: `github_path` · `github_sha` | `id` PK · UNIQUE `(member_name, report_date)` — one report per person per day, enforced at source, so **no de-duplication is needed downstream**. `status` CHECK IN `('submitted','leave')`; `source` CHECK IN `('dashboard','admin_on_behalf','github_import')` | `collector.dm_dashboard_eod` (`Q_REPORT`, `submission_times`); `run_dm_eod_validation.py`; `run_dm_checkpoint.py` | Columns **bound by code**; schema per `DM_DASHBOARD_EOD_SOURCE.md` §3, live-read 2026-11-25. **NOT re-read 2026-11-26** |
| `eod.members` | The Dashboard's own roster and its `staff_key` | Bound by `Q_MEMBER` / `Q_MEMBERS_ACTIVE`: `member_name` · `staff_key` · `display_name` · `team` · `active` · `first_report_date` · `last_report_date` | `member_name` PK · `staff_key` UNIQUE. `team` observed as `ads` (Google Ads) / `seo` | `collector.dm_dashboard_eod` | as above |
| `eod.report_versions` | Detects an EOD **edited after submission** | **Only `report_id` is read, and only as `count(*)`** (`Q_VERSIONS`). `status` · `content` · `changed_by` · `changed_at` · `reason` are documented and **not bound by any code** | `report_id` FK → `eod.daily_reports.id` | `collector.dm_dashboard_eod.read()` → `EodReport.from_row(row, versions)` | Integrated as a **count**, nothing more. The D1 v3 annex calls the integration NOT VERIFIED; it is verified as a count and unverified for every other column |
| `eod.import_runs` | Batch log for `source='github_import'`, with a `problems` jsonb | documented only | — | **nothing** | documented, not read |

**Read permissions — say the quiet part.** Three different access paths exist and
only one of them is a least-privilege read-only role:

| Path | Role | Privileges | What it is for |
|---|---|---|---|
| DM Dashboard, runtime | `dev_reader` on `dm_dashboard` | 192 SELECT grants; `rolsuper` / `rolcreatedb` / `rolcreaterole` / `rolbypassrls` all **false**; no `CREATE`. Checked, not inferred from the name | the only read-only role this project has. Its password is **exposed and awaiting rotation (P4)** |
| Assignment database, runtime | **`ops_admin`** — read by `SELECT current_user` through the runner's own session on 2026-11-26, superseding the earlier record that this credential was an unusable `postgres` one | **5,733** INSERT / UPDATE / DELETE / TRUNCATE grants, 2,797 SELECT; every `rol*` flag false. In `FORBIDDEN_USERS`, and **the DM path applies no name refusal** — that guard is in `ph_reader.build_dsn` and `dm_sources.connect` → `live_team18.LiveDb` does not use it | **it connects, and it should not.** No privileged-role authorisation is recorded in `config/dm_pilot.json`. Two protections are in force and were checked: the session is `readonly=True` and `sources.assert_read_only` refuses any statement not starting with a read verb — it refused a bare `SHOW`. So **not a write path**; the grants are present and unsigned-for. **Prerequisite P1**, `CONTRACT.md` DM-1 and DM-1b |
| Assignment database, investigation | `mcp_dbhub`, the hosted Database MCP bridge | SELECT on 2,302 objects in `staging_ai` + `registry` — **and INSERT / UPDATE / DELETE / TRUNCATE on 2,291 of them** | verifying schema, read-only **by discipline, not by grant**. It is **not** a substitute for P1 and must never be put in a scheduled job |

Every column list above was obtained through `SELECT` against catalog views
only. **No row in any production table was created, changed or deleted.**

### The DM EOD validation pipeline, end to end

```
staging_ai.person_board_post            assigned tasks — the ONLY assignment authority
  + staging_ai.task_gate_log            was it ever released to the employee?
  + staging_ai.person_sheet_position    did it ever render to their sheet? (corroboration)
        |
        v
  task delivery verification            gate-held / never-rendered posts leave the workload
        |                               and are reported separately, never as a failure
        v
  the employee's OWN My Work sheet      read directly — the sheet is the proof,
        |                               person_sheet_position is only corroboration
        v
  dm_dashboard eod.daily_reports        the EOD the employee filed — a CLAIM
        |  + eod.report_versions        was it edited after submission?
        v
  identifier-based reconciliation       collector.dm_eod_match — shared SKU token or URL
        |                               path ONLY. Never wording similarity
        v
  supporting evidence verification      proof URLs fetched with pacing and retries;
        |  + staging_ai.completion_review  the only source with a real proof verdict
        v
  validation classification             VERIFIED_COMPLETED / claimed-unverified / partial /
        |                               blocked / pending / system-held / review-required
        v
  the EXISTING DM Google workbook       collector.dm_writer → the fourteen tabs below
        |
        v
  read-back verification                every written cell is re-read and compared;
                                        a mismatch raises DmWriteError and stops the run
```

Nine statements about that pipeline are rules, not description. Each is enforced
by code and each has a test that fails if it is reversed:

1. **The DM Dashboard EOD is a CLAIM source, not an assignment source.**
   `dm_dashboard_eod.CONTRIBUTES_ASSIGNED_COUNT` is `False` and a test fails if it
   flips. It may never raise an assigned-task count. The only assignment
   authority is `staging_ai.person_board_post`.
2. **System-held and undelivered tasks are excluded from employee failure
   counts** — and are *shown*, not dropped. Excluding them silently would hide
   the delivery failure, which is the opposite error. `09-00 Assignment QA`
   carries `Held / Never Delivered` for exactly this reason.
3. **A My Work update and a DM Dashboard EOD submission are separate
   statuses.** Neither is inferred from the other, in either direction. They
   travel as separate columns — 23 My Work + 9 DM Dashboard on
   `15-00 EOD Validation`.
4. **`DONE` is not automatically `VERIFIED_COMPLETED`.** A closed post, or a
   `DONE` typed in column A, is a claim. Only `staging_ai.completion_review`
   carries a proof verdict, and only `SATISFACTORY` from it counts.
5. **A proof URL is not verified until its contents are checked** — and even
   then, a reachable page shows the attribute **exists now**, not who changed it
   or when. No task is marked `VERIFIED_COMPLETED` from a page fetch alone.
6. **HTTP 429 is `SOURCE_THROTTLED`, a source fault** — reported separately from
   a genuine 404, and never a finding about the employee.
7. **An employee's edit time must never be inferred from a feed-build
   timestamp.** Column B `Updated` on a My Work sheet is the feed's build stamp.
   Deriving timeliness from it invents evidence.
8. **A source that did not answer has no rows, and no rows is not zero rows.**
   `collector.dm_writer.preserve()` touches one cell and clears nothing;
   `DB_DERIVED_TABS` names the four tabs at risk.
9. **No employee PASS, FAIL or performance score is issued**, because no scoring
   policy is approved. `Decision` carries `REVIEW` or `NOT VERIFIED` with a
   reason, and `write_dm_eod_row.py` **refuses** a payload containing `PASS`.

### Google Sheet output mapping — the fourteen tabs, and who owns each

Eleven already existed in the DM workbook and **none of those was created
for this mapping**. The twelfth, `DM Task vs EOD Validation Report`, was
added on 2026-11-26 on an approved change request: the 32-column audit tab
answers *what are the totals*, and a lead also needs *which assigned task
does this EOD line correspond to*. It ADDS a readable view and replaces
nothing. The seven the D1 v3 requirement names are marked **[D1]**; the
others predate it and are listed because leaving them out would make the
mapping look complete when it is not.

Layout is the same on every reporting tab: title row 1, note row 2, blank
row 3, **headers row 4**, data from **row 5**. `Publish Requests` is the one
exception — headers on row 1 — because it is an interface between two
programs, not a report a human reads.

| Tab | Cols | Data sources | Writer / owner | Checkpoint | Write mode | History retention | Dedupe key |
|---|---|---|---|---|---|---|---|
| **[D1]** `Central Task Queue` | 21 | the lead's own typing | **nobody** — `INPUT_TABS`. A checkpoint reads it and never writes a word. The Apps Script menu sets cell colours and `[VALIDATION]` notes only | queue publication, not a clock point | **never written** | untouched by this system | — |
| **[D1]** `09-00 Assignment QA` | 17 | `person_board_post` + `task_gate_log` + `person_sheet_position` + the 16 My Work sheets + the roster | `automation/run_dm_checkpoint.py` | **09:00 only.** `SNAPSHOT_TABS`; `--only` may never rewrite it | **merge by work date** (`history_block.merge`) — today's block on top, every other date underneath, newest first | **every previous business date kept.** The block for a re-run date is replaced, not duplicated | `Work Date` (col A), via the merge |
| **[D1]** `Today's Assignments` | 21 | `POSTS_CREATED_SQL` — posts **created** on the date, with the class that decided whether they counted | `run_dm_checkpoint.py` | both | **replace** | none by design — the tab's own `Actual Collected At` says it is a picture of now | — |
| **[D1]** `Employee Task Updates` | 14 | columns A, J, K of the employees' own My Work sheets | `run_dm_checkpoint.py` | both | **replace** | none by design, as above | — |
| **[D1]** `15-00 EOD Validation` | 23 | `POSTS_IN_SCOPE_SQL` + the My Work sheets + `eod.daily_reports` + `eod.report_versions` + evidence + identity. exactly Team 18's 23 My Work columns; the DM Dashboard side moved to `DM EOD Summary` and `dm_dashboard` | **two writers** — `run_dm_checkpoint.py` writes the block; `automation/write_dm_eod_row.py` writes one employee's row | **15:00 only.** `SNAPSHOT_TABS` | checkpoint: **merge by work date**. Single-row writer: **upsert** — finds the existing row by key, else the first free row | **every previous business date kept** by both paths | checkpoint: `Work Date`. Single-row writer: **`(Work Date, Employee)`** — cols A and D |
| **[D1]** `Escalation History` | 18 | validated mismatches, gate holds, failed sources, approved deadline breaches (`collector.dm_escalation`) | `run_dm_checkpoint.py` | 15:00 only | **append + dedupe** | append-only; nothing is ever removed | `Escalation ID` (col A) |
| **[D1]** `Source Health` | 7 | which sheets and which database reads answered, and when each last did | `run_dm_checkpoint.py`; also `write_dm_eod_row.py` | both, per source per scope per run | **append + dedupe** | append-only | **`(Work Date, Checked At, Source, Scope)`** — cols A–D. See below: three narrower keys were each tried and each lost a row |
| `Late Arrival Reconciliation` | 18 | posts created after the morning cutoff | `run_dm_checkpoint.py` | both | **append + dedupe** | append-only | `Arrival ID` (col A) |
| `Daily Archive Index` | 9 | one row per run key — the proof a checkpoint happened | `run_dm_checkpoint.py` | both | **append + dedupe** | append-only | `Run Key` (col A) |
| `DM Sheet Links` | 6 | the 16 My Work sheets and whether each could be opened | `run_dm_checkpoint.py` | both | **replace** | reference tab, no checkpoint figure on it | — |
| `Publish Requests` | 10 | a lead's click in the Apps Script | **nobody in Python writes it as a report** — `INPUT_TABS`. The Apps Script appends; `publish_request_worker.py` drains it | on a click, not a clock point | append by the Apps Script | its own rows | `Request ID` |
| `DM Task vs EOD Validation Report` | 25 | the READABLE task-wise join: one row per assigned task, one per unmatched EOD activity, one summary per employee-day | `run_dm_task_report.py` (its own runner, so a PAST business date can be rebuilt) | on demand for any work date, not a clock point | **merge by work date** | accumulating (`HISTORY_TABS`) | the whole block for a work date is replaced; `Record Type` separates sections A/B/C |
| `DM EOD Summary` | 27 | **Team 18's own `EOD Summary` columns**, imported from `three_source_report.EOD_SUMMARY_HEADERS` rather than retyped, so the two teams cannot drift. Header on **row 1** with **no banner** and frozen 1r/4c, matching the live Utharsika tab read on 2026-11-26. One row per employee per work date | `run_dm_task_report.py --tab both` | **17:55** | **append, deduped on `Summary Key` = `<work date>:<staff id>`** | append-only | deduped on **`Summary Key`**, so deduped on **`Summary Key`**, so a re-run of a date corrects those rows instead of adding a twin; verified live - a second run of 2026-11-25 reported `0 of 16 rows were new` |
| `dm_dashboard` | 11 | One row per employee per work date: did they file an EOD, what did they report, and **what proof did they submit**. **All Evidence Submitted** is the single evidence column and carries every line the employee wrote - links included - verbatim and in her order, each tagged `[LINK]` / `[IDENTIFIER]` / `[METRIC]` / `[CAMPAIGN]` / `[HEADING]` / `[NOTE]`; **Evidence Summary** counts them. There is deliberately no separate `Evidence URLs` column: a link is one KIND of proof, not a separate one, and two cells meant reading a person's evidence in two places. Before 2026-11-27 only URLs were carried, and measured on the live source **87% of submitted evidence lines hold no URL** - eight of the sixteen members submit none at all, so those people read as `NO_EVIDENCE_SUBMITTED` when they had in fact submitted Shopify product ids, Merchant Center ids, campaign names and measured figures. **Evidence Check** says `EVIDENCE_SUBMITTED` (green), `NO_EVIDENCE_SUBMITTED` or `SOURCE_UNAVAILABLE` - the team's own words. The technical Shopify verdict (`REFERENCE_RESOLVED` / `REFERENCE_UNRESOLVED`, ambiguity, bundle) is NOT discarded: it stays on every activity, in `Reason`, and in full on the audit report | `run_dm_task_report.py --tab dm_dashboard` | **17:55** | **merge by work date** | accumulating (`HISTORY_TABS`) | `EVIDENCE_SUBMITTED` means proof was attached - of any kind, not only a link. It is never ACTION_VERIFIED, COMPLETION_VERIFIED or a PASS. `[IDENTIFIER]` means digits shaped like a store id were FOUND in the line, never that the id was resolved or the work done. Where the evidence carries no link there is nothing for the link check to match on, and the match cell says `NOT_COMPARABLE` rather than `NO_EVIDENCE` - a limit of the comparison, not a finding about the employee. A source we could not read reads `SOURCE_UNAVAILABLE`, never `NO_EVIDENCE_SUBMITTED`. The header row is NOT written by the writer: changing the column list needs `automation/migrate_dm_dashboard_headers.py` run against the live workbook in the same change |

**Source unavailable, on every tab.** A source that did not answer has no
rows, and **no rows is not zero rows**. `collector.source_gate` holds the
states and `DB_DERIVED_TABS` names the four tabs at risk
(`09-00 Assignment QA`, `15-00 EOD Validation`, `Today's Assignments`,
`Late Arrival Reconciliation`). Such a tab is **held, not cleared**:
`dm_writer.preserve()` writes `HELD: <reason>` into the note row and clears
nothing, the last verified reading stays exactly where it is, and the run
status becomes `DB_UNAVAILABLE` / `COLLECTION_FAILED`. Only a successful run
spends its run key, so the recovery run needs no `--force`.

**Live execution status — what has run, and what has not.**

| | |
|---|---|
| Verified live write | **one.** The pilot employee's single row at `15-00 EOD Validation` row 5 plus 6 `Source Health` rows, written by `write_dm_eod_row.py` on 2026-11-25 for business date 2026-11-24, every cell confirmed by read-back. The 17 pre-existing `Source Health` rows were preserved |
| Full-roster live write | **never performed.** No run evidence exists, and none may be claimed |
| Scheduled jobs | **two ARE installed**, contrary to what §1.6 of `CONTRACT.md` and open item 3 below used to say. `DM_Assignment_QA_0900` and `DM_EOD_Validation_1500`, Mon–Fri 09:00 and 15:00 SL, principal `LED 222` / `Interactive` / `Limited`. Verified by `Get-ScheduledTask` on **2026-11-26** |
| What those jobs write to Google | **nothing.** Their registered arguments are `run_dm_checkpoint.py --checkpoint <n> --preview`, with no `--live` |
| The second gate, and its value | `install_dm_checkpoint_tasks.ps1` calls the missing `--live` belt-and-braces because `live_reporting_enabled` would still have to permit a write. **That flag is `true`** — `--status` on 2026-11-26 reports `live_reporting_enabled: true`, `live_reporting_blocker: ""`. So the braces are the belt: the *only* thing between a run and a live write is the absence of `--live` on the command line. Worth knowing before adding the flag to anything |
| Their run evidence | `DM_Assignment_QA_0900` last ran **2026-11-26 09:00:30, result 0**. `DM_EOD_Validation_1500` has **never run** (result `267011` = not yet run; next 2026-11-26 15:00:30) |
| The gap in that evidence | the DM runner writes **no log file** and the installer adds no redirect, so Task Scheduler's `LastTaskResult` is the *only* trace. Team 18 has `%LOCALAPPDATA%\team18_live_checkpoint.log`; DM has nothing equivalent. An exit 0 from a preview run tells you it did not crash and nothing else |

### Historical-data protection — what is implemented, and what it is worth

The D1 v3 annex §14 reports the blocker as open: *"`write_block` currently
clears the tab before writing and the DM runner does not yet preserve other
work dates. A live full-roster write could delete the previously
read-back-verified 24 November Dilaksi record."* **That was true and it is
fixed.** `collector.history_block` landed in `69829de` and the annex, dated
26 November, is describing the state before it. The fix is this:

| Requirement | How it is met | Where |
|---|---|---|
| Preserve historical work dates | the existing data region is **read first**, grouped by work date, and rewritten with today's block on top and every other date underneath, newest first | `history_block.merge` |
| Preserve existing employee/date records | a date's whole block is replaced only when that date is the one being written | same |
| A stable work-date + employee key | `(Work Date, Employee)` for the single-row writer — cols A and D; `(Work Date, Checked At, Source, Scope)` for `Source Health`; the row's own id on the three id-keyed append tabs | `write_dm_eod_row.duplicate_row`, `dm_workbook.dedupe_key` |
| Prevent duplicates on repeated runs | a re-run **replaces** the block for its own date rather than appending a second reading. Two readings of one day with no way to tell which was real is the failure this prevents | `history_block.merge`; `dm_writer.append_rows` |
| Preserve formulas and formatting | only the **data region** is touched, `A5:<last col>`, sized from the sheet's own dimensions. The banner rows, headers, frozen panes and formats are never in range | `dm_writer.write_block` |
| One checkpoint must not overwrite another's | `SNAPSHOT_TABS` pins `09-00 Assignment QA` to the 09:00 run and `15-00 EOD Validation` to the 15:00 run, and `--only` is refused on both. The `Source Health` key fix is the same rule for an append tab | `run_dm_checkpoint.SNAPSHOT_TABS`; `dm_workbook.DEDUPE_KEY_COLUMNS` |
| Verify every written row by read-back | what came back must equal what was sent, cell by cell, or `DmWriteError` stops the run. Google accepting a request has never meant the values landed | `dm_writer.write_block`; `write_dm_eod_row.write_and_verify` |
| A history that cannot be read is not overwritten | if the existing region fails to read, the run **raises**. Writing today's block alone would silently delete the record the tab exists to keep | `dm_writer.write_block` |

**Four limits on that, stated plainly.**

1. **Only the two pinned tabs accumulate.** `Today's Assignments`,
   `Employee Task Updates` and `DM Sheet Links` are replaced on every run, by
   design — each says in its own `Collected At` that it is a picture of now.
   If a work date's view of those is wanted later, it is not there.
2. **The two writers of `15-00 EOD Validation` have never been run against
   each other.** `run_dm_checkpoint.py` merges a whole block keyed on work
   date; `write_dm_eod_row.py` upserts one row keyed on
   `(Work Date, Employee)`. Both preserve other dates, and no test exercises
   one after the other on the same tab. Until one does, the order they run in
   on the same work date is an **untested** path.
3. **`Source Health` cannot be made fully idempotent with the columns it
   has.** Three narrower keys were tried and each loses a row.
   `(Work Date)` — the original — let the 09:00 run claim the date and the
   15:00 run append nothing. `(Work Date, Source)` keeps one of the sixteen
   `My Work sheet` rows and drops fifteen, because `Source` is the same on all
   of them and only `Scope` differs. `(Work Date, Source, Scope)` identifies a
   reading but collapses the 09:00 and 15:00 readings into one, so **a source
   that answered at 09:00 and failed at 15:00 would lose its failure** — the
   one row a lead needs. So `Checked At` is in the key, and because it is a
   wall clock rather than the pinned cutoff, a re-run minutes later appends a
   second distinctly timestamped set. That is duplication, deliberately
   chosen over a dropped failure. Closing it properly needs a `Checkpoint` or
   `Run Key` column — a change to a published schema, and therefore an
   approval, not a code decision. `CONTRACT.md` §6.1 carries it as an open item.
4. **Every preservation test runs against a fake worksheet.** They are the
   right tests and they fail when the code is wrong — the `Source Health` key
   defect was caught by one — but a fake Google is not Google. The remaining
   proof is a read-only preview followed by one authorised `--live` write with
   a recoverable backup taken first, which §14 of the requirement sets out and
   which has **not** happened.

### Open items — DM

1. **`mapping_confirmed` is false for all 16 DM members.** The directory is a system of
   record for employment, not a human sign-off that a given My Work sheet is the one to
   read. 8 of 13 active members do not match on name, and one EOD id already resolves to
   two different people in the older EOD app, so **fuzzy matching must not be used**;
   report `IDENTITY_UNRESOLVED` instead. Flipping the flag is an approval, not a code change.
2. **Both runners reach `order_management_copy` — one as `ops_admin`, and the other
   only since a missing `connect()` was fixed today.** Corrected twice on 2026-11-26.
   This item read *"`run_dm_eod_validation.py` cannot reach `order_management_copy`
   unattended — the configured credential is the `postgres` one changed server-side on
   2026-11-18"*. **The symptom was real and the diagnosis was wrong, for both runners
   and in two different ways.** Keep them apart:
   * **`run_dm_eod_validation.py`** failed because `collect()` built `LiveDb(...)` and
     queried it without calling `connect()`. `LiveDb.query` does not open the session, so
     every run reported `order_management_copy UNAVAILABLE` with a bare `RuntimeError`,
     `identity UNRESOLVED`, and no conclusion — it **never read a single assigned task**.
     The credential was never the problem. Fixed in `a608c69`; the except branch now
     keeps the exception message, which is what hid it.
   * **`run_dm_checkpoint.py`** always connected, and that is the one with the role
     problem below.

   `run_dm_checkpoint.py --status` **connects**,
   and `SELECT current_user` through the runner's own session returns **`ops_admin`**,
   holding **5,733** `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` grants and 2,797 `SELECT`.
   Three things make this worth reading carefully rather than skimming:
   * **`ops_admin` is in `collector.ph_reader.FORBIDDEN_USERS`** — a role an unattended
     job must never hold — and **nothing refused it**, because that guard is
     `ph_reader.build_dsn`'s and the DM reader is `collector.live_team18`, which does not
     import it. `CONTRACT.md` §3.2 has the table of which paths the refusal covers.
   * **No authorisation is recorded.** §3.2a's mechanism exists —
     `role` + `authorised_by` + `authorised_at` — and `config/dm_pilot.json` carries no
     such block, so unlike Team 18's `ph_pgsql` there is no decision behind this one.
   * **It is still not a write path, and both reasons were checked.** The session is
     opened `readonly=True`, and `collector.sources.assert_read_only` refuses any
     statement that does not begin with a read verb — it refused a bare `SHOW` during
     this investigation. The grants are present; the route to using them is not.
   The refusal has deliberately **not** been switched on, because it would stop the two
   installed preview jobs reading the database from their next run, and which role DM
   should hold is the owner's decision. `--status` now reports the role and raises it as
   a named blocker instead of printing a green `CONNECTED`. `CONTRACT.md` DM-1 / DM-1b.
3. **Two DM jobs ARE installed, preview-only** — corrected 2026-11-26. This item
   read "No DM scheduler is installed, deliberately" and that was wrong.
   `Get-ScheduledTask` today returns `DM_Assignment_QA_0900` and
   `DM_EOD_Validation_1500`, Mon–Fri 09:00 and 15:00 SL, principal `LED 222` /
   `Interactive` / `Limited`, both `Ready`. The sentence that **is** still true is
   the one that matters: **no DM job publishes anything.** Their arguments are
   `run_dm_checkpoint.py --checkpoint <n> --preview` with no `--live`, which
   `install_dm_checkpoint_tasks.ps1` states in its own header, and
   `live_reporting_enabled` would still have to permit a write even if someone
   added the flag. `DM_Assignment_QA_0900` last ran 2026-11-26 09:00:30 result 0;
   `DM_EOD_Validation_1500` has never run. **No execution time or access policy
   for a LIVE run is approved**, so `Today's Assignments` and
   `Employee Task Updates` still go stale on the workbook. And a 15:00 trigger
   **cannot see a DM Dashboard EOD**: the pilot employee filed at 17:47 SL and
   17:49 SL on consecutive days, and MD-064's own breach job runs at 15:55.
   `CONTRACT.md` §1.6 holds the proposal, and why simply moving the trigger later
   is refused rather than convenient.
3a. **A preview job leaves almost no evidence.** The DM runner writes no log file
   and the installer adds no redirect, so `LastTaskResult` is the only trace a
   scheduled DM run leaves anywhere. Team 18 has
   `%LOCALAPPDATA%\team18_live_checkpoint.log`; DM has nothing equivalent, and an
   exit 0 from a preview run says it did not crash and nothing more.
3b. **`config/dm_mywork_sources.json` carries one employee**, the pilot. The
   other fifteen are deliberately absent so `dm_roster` reports them
   `UNRESOLVED` rather than letting a placeholder read as a mapping. The
   fifteen `NO_MY_WORK_SHEET` refusals each 15:00 run are that gap, not a fault.
4. **`person_board_event` ingestion has RESUMED** — corrected 2026-11-26. It was stale
   since 2026-11-23 13:43 SL when rule 5 was written; live read-only today shows
   `max(at) = 2026-11-26 07:52:01 SL` and events present on every day since, including
   **50 on 24 Nov and 114 on 25 Nov**. Two things follow, and only one of them is good
   news. The table is live again, so the gap is closed going forward. But **rule 5 stands
   unchanged**: column B `Updated` on a My Work sheet is still the feed's build stamp, and
   a now-populated event table does not retroactively date an edit that was read off a
   sheet on 25 Nov. Whether these rows can date the pilot's 24 Nov column-A updates is an
   **open question to be settled against the rows, not assumed** — and nothing in the DM
   path reads the table yet, so no published figure changes either way.
5. **The My Work summary endpoint is unavailable** (no access key on this machine),
   reported as `SOURCE_UNAVAILABLE`. The database and `person_sheet_position` are used
   instead and are stronger delivery evidence.
6. **A known drift:** one post read `CLOSED · quality 4/5` on an employee's sheet while
   `person_board_post.closed_at` was still NULL. The sheet render and the post row can
   disagree, so neither alone settles completion.

## 7c. Running any team — one engine, five configurations

There is **one** validation engine. A team is a *configuration*, never a copy
of the code. If you find yourself duplicating a runner for a team, stop: the
extension point is `collector.team_profile`.

```bash
# Team 18 (Utharsika) - the default. Every pre-expansion command line
# keeps working untouched, because --team defaults to team18.
python automation/run_three_source_checkpoint.py --eod-previous-day --live

# Any other team: --team selects config, roster, workbook, ledger and
# run-key prefix together. There is no way to mix two teams' state.
python automation/run_three_source_checkpoint.py --status --team team22
python automation/run_three_source_checkpoint.py --eod-previous-day --team team23
python -m collector.team_profile          # every team and its files (run from 04_Build)
python -m collector.task_id_namespace     # every team's namespace + approval state
```

Configured teams: `team18` (Utharsika), `dm` (Digital Marketing), `team19`
(Thuwaraga), `team22` (Jubista), `team23` (Jasmini). **`team20` (Renuha) is
deliberately absent** — the requester removed it from scope on 2026-11-30.

**What `--team` binds, and why all of it at once.** `set_team()` rebinds
`TEAM_KEY`, `CONFIG`, `TEAM_ID` and `STAFF_IDS` before any config, roster or
workbook id is read. Binding them separately is how a run ends up reading one
team's roster and writing another team's workbook. The roster comes from the
team's own `config/team<N>_mywork_sources.json`; there is **no default
roster** and no name fallback.

`EOD_THREE_SOURCE_CONFIG` still overrides Team 18's credential file, and is
**ignored for every other team** — one environment variable cannot be correct
for five workbooks.

Four things to know before running a non-Team-18 team:

1. **`three_source_enabled` is `false`** for teams 19/22/23, so every run is a
   dry run. Flipping it is an operational decision taken outside the
   repository, and `CONTRACT.md` §1.9 is the record that must be updated with
   it.
2. **No scheduled job exists** for these teams. The job names in their
   profiles are *declared* so an installer can name them; declaring is not
   installing.
3. **Four people are UNRESOLVED**, including Thuwaraga, the team-19 lead.
   `identity_bridge` matches on `ph_staff_user_id` alone, and they have no
   `ph_holder_staff_map` row. They are excluded from reports and listed in
   each registry's `unresolved_members`. Do not "fix" this by matching on a
   name — one EOD has already been attributed to the wrong person that way.
4. **Do not read `config/teams.json` for these teams.** It was captured
   2026-11-09 and holds stale `staff_user_id` values (Thuwaraga 122 vs the
   live 229; Paul Roshan 49 vs 123 — and 122 is a Team 18 *staff_id*). Read
   `ph_allocation_employee` in `ph_dashboard`, which is what the registries
   were rebuilt from.

Tests: `06_QA/tests/test_multi_team_expansion.py`. They are written against
the leak, not the feature — distinct workbooks per team, distinct run keys,
live writes off, unresolved members recorded rather than dropped, no team
pointing at the Team 18 workbook, no operational runner hard-coding a
workbook id.

### All four tab-writing runners take `--team` (since 2026-11-30)

```bash
python automation/run_live_checkpoint.py   --checkpoint 0900 --team team19   # 6 tabs + archives
python automation/write_eod_to_1500_tab.py --team team22                      # 15-00 EOD Validation
python automation/build_sheet_links_tab.py --team team23 --no-probe           # <Team> Sheet Links
python automation/refresh_central_queue.py --status --team team22             # Queue Archive
```

`run_live_checkpoint.set_team()` rebinds `CFG`, `SL` **and** `CHECKPOINTS`,
not just the file paths: those three are derived from the config at *import*
time, so rebinding paths alone would leave a new team running against Team
18's cutoffs — a wrong answer rather than a failure.

### Employee identity: `staff_id` is the key, a PH id is a reference

**Never key an employee on `ph_staff_user_id`, and never compare the two
numbers.** Verified 2026-11-30: **eight PH ids are also a different real
person's `staff_id`** — `ph 122` is Thuwaraga but `staff_id 122` is
**Abinayaa, in Team 18**. Conflating them misattributes eight people now.

```python
from collector import identity_bridge as ib
ids      = ib.build(alloc_rows, map_rows)   # {alloc_employee_id: Identity}
by_staff = ib.by_staff_id(ids)              # {staff_id: Identity} - RAISES on collision
missing  = ib.unresolved(ids)               # never silently dropped
ib.assert_no_naive_join(alloc_ids, staff_ids)   # shouts if someone equates them
```

Four rules, each with a test behind it:

1. **Resolve, never guess.** `ph_staff_user_id` → `staff_id` through
   `ph_holder_staff_map` **only**, joined on the PH id alone. No name
   fallback, no `ILIKE`, no similarity. A near-name match already put one
   EOD on the wrong person in this project.
2. **`staff_id` is the row key** — `Staff ID`, and
   `Summary Key = <date>:<staff_id>`. A PH id may appear as a *visible
   reference* column; it is never the key.
3. **Unresolved is a state, not an absence.** `staff_id is None` plus a
   state like `UNRESOLVED_NO_STAFF_MAP_FOR_STAFF_USER_ID`. It reaches the
   tab as `alloc <id>` / `NOT VERIFIED`, and each registry lists them in
   `unresolved_members`. Do not drop them to make a count look complete.
4. **Identity does not imply a team.** `Identity` carries no team field.
   Membership comes from the team's own roster and from
   `ph_allocation_employee`, never from the person's id.

**A PH id can change without the employee changing.** PH moved Thuwaraga
122 → 229 and Paul Roshan 49 → 123; their `staff_id` stayed 135 and 134.
When that happens the fix is to **update the existing bridge row's
`ph_staff_user_id`** — not to insert a new mapping, which would duplicate
the employee. That update is the database owner's to make.

Do **not** read `config/teams.json` for identity: it stores
`staff_user_id`, and its values are stale (Thuwaraga recorded as 122).

Tests: `06_QA/tests/test_staff_id_canonical.py` (19), mutation-verified.

### The morning run: ONE scheduler, four teams (since 2026-11-30)

`Team18_Daily_0900_Validation` — the **same** task, 09:00 Mon–Fri —
now invokes `automation/run_all_teams_0900.cmd`, which processes team18,
team19, team22 and team23.

```bash
python automation/run_all_teams_0900.py --status          # what it would do
python automation/run_all_teams_0900.py                   # full dry run, all teams
python automation/run_all_teams_0900.py --live            # what the scheduler runs
python automation/run_all_teams_0900.py --live --only-team team22   # controlled test
```

Teams, order, pacing and the snapshot-first switch come from
`config/ph_morning_run.json`. **Nothing about which teams run is written in
the code** — a team cannot be added by editing a script.

**Snapshot-first.** Phase 1 runs every team's **B**, then phase 2 runs
every team's **A** and **A2**. B is the 09:00 assignment *snapshot* and is
time-critical; A is a retrospective reading of a closed day and loses
nothing by waiting. Measured 2026-11-30: B is 33–35 s, A+A2 ~29 s, so
team-by-team would read the fourth team ~4.5 min late — snapshot-first gets
all four inside **68 seconds**.

**The 09:00 cutoff still cannot be met four times over, and the system
says so.** Each team's read time comes from its **own run ledger**, not the
orchestrator's clock, and a late reading labels itself `LATE VERIFICATION:
read N min AFTER the 09:00 cutoff`. Never relabel a later read as 09:00.

**Never put two teams in one minute, and never remove the pacing.** The
Sheets quota is per minute per user (~60 reads) and one B makes ~50; three
teams back to back raised `APIError 429`. Phases are paced 22 s apart with
bounded backoff (20 s, 40 s, cap 180 s) on **429/5xx only** — a rejected
password is never retried.

**One team's failure does not stop the others.** The exit code is the
**worst** outcome seen, so `Last Run Result` is never a false 0. `A2` is
skipped when `A` fails.

#### Restoring this on another machine

Everything needed is in git **except** the credential and registry files,
which are deliberately outside it. Per team you need:

| Outside the repo | Holds |
|---|---|
| `~/.eod_secrets/<team>_delivery.json` | the DSN and that team's workbook id |
| `~/.eod_secrets/<team>_three_source.json` | the `ph_dashboard` reader and `three_source_enabled` |
| `~/.eod_secrets/gsheets_token.json` | the Google OAuth token (scope `auth/spreadsheets`) |
| `config/<team>_mywork_sources.json` | the roster and My Work sheet ids (git-ignored) |

Then register the task:

```powershell
# the multi-team job (what is installed now)
#   action: automation\run_all_teams_0900.cmd   trigger: 09:00 Mon-Fri
#   principal: Interactive / LeastPrivilege     MultipleInstances: IgnoreNew

# ROLLBACK to the single-team job, which is kept unchanged:
#   action: automation\run_daily_0900_validation.cmd
# or re-import the pre-change export:
#   ~/.eod_secrets/Team18_Daily_0900_Validation.backup_2026-11-30_premultiteam.xml
```

`automation/install_team_0900_validation_task.ps1` and
`run_daily_0900_validation_team.cmd` remain for the **single-team** case.
They are not used by the morning run and their approval gate still refuses
all three new teams, because no `daily_0900_validation` block exists in
their configs. That refusal is correct, not a bug.

Tests: `06_QA/tests/test_all_teams_0900.py` (31), written against ordering,
pacing, retry classification, isolation and exit-code honesty — and
mutation-verified.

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
| PH source health check (logic) | `04_Build/department_eod/source_health.py` | VERIFIED 2026-12-10, live against all five workbooks |
| Access roles and scopes (the ONE decision point) | `04_Build/department_eod/access.py` | VERIFIED 2026-12-10, three roles + team scope |
| Access assignment and revocation | `automation/manage_access.py` | VERIFIED 2026-12-10, read-only unless `--write` |
| The three roles, explained | `09_Documentation/RBAC_THREE_ROLES.md` | 2026-12-10 |
| The scheduled endpoint and its authorisation | `vercel_app/cron.py`, registered in `vercel.json` `crons` | VERIFIED 2026-12-10 |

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
4. **Apps Script.** It **cannot be inspected from here**: the stored OAuth token carries
   one scope, `auth/spreadsheets`, so there is no Apps Script API access, and there is no
   `clasp`, no CDP endpoint and no browser automation. Never report a trigger as installed
   or absent from API evidence.
   **Corrected 2026-11-30:** earlier wording here and in `QA_AUDIT_2026-11-30_MULTI_TEAM.md`
   §4 said the `team18_*.gs` path "has never been installed" and that Apps Script was
   "NOT REQUIRED". That was wrong. A **container-bound** project on the Team 18 workbook
   was opened by the owner and holds five files, one of them —
   **`team18_manual_publish.gs`** — with no counterpart in this repository. A bound project
   never appears in a Drive `mimeType = '...apps.script'` search, and 0 protected ranges
   proves only that `setupTeam18Sheet` never ran, not that no project exists. The two
   measurements were right; the conclusion drawn from them was not. See
   `09_Documentation/APPS_SCRIPT_AUDIT_2026-11-30.md`. **The repository is not the source
   of truth for the live Team 18 Apps Script project.**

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
- **A Task ID namespace is a `blos_keys` entry, and a team key is not a team number.**
  `dm.task_id_prefix` = `TMP-DM-`, APPROVED by Apirame 2026-11-27, `MANUAL_ONLY`;
  `CONTRACT.md` §1.7 is the record and `collector.task_id_namespace` is the only reader.
  Three lessons worth carrying to the next team added:
  - **A constant three files disagree about is configuration that was never given a
    home.** `DM-TSK-` was declared in `dm_queue.py`, in `publish_profile.DM` and in the
    generated `dm_checkpoint_config.gs`; `task_identity._TMP` matched none of them, and
    the generated DM validator carried **Team 18's** pattern verbatim because the
    substitution table rewrites `TMP-18-` and the pattern spells `TMP-` without the
    `18`. Nothing failed, because no code path ever issued a DM id.
  - **`x or default()` again.** `issue_task_ids.py` read its team from
    `config/team18_pilot.json` and typed `--team-id` as `int`, so the DM workbook could
    only have been given `TMP-18-` ids — DM is a DEPARTMENT and has no team number.
    There is now **no default prefix at all**: an unapproved namespace raises. Same
    lesson as the 2026-11-25 DSN incident, in a different module.
  - **Retyping a shape is how two opinions start.** `publish_requests._REQ_RE` spelled
    the id as `TMP-\d+-\d+`, which has digits where a DM id has letters, so a Request ID
    it had just written would not parse back and the duplicate guard would have guarded
    nothing. Every pattern is now built from `task_identity._TOKEN_BODY`.
  `MANUAL_ONLY` is the weaker of the two options and was chosen deliberately: the issuer
  writes no DM cell, so a skipped sequence is a human error it **reports** rather than
  prevents. Its exit 3 is this repository's "a queue row is owed an action".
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

### Verified 2026-12-10 (the three access roles, and what the old model let through)

1. **A query parameter was a way into another team's workbook.**
   `views.ph_workspace` resolved its team with
   `workspace.team_for(request.GET.get("team"))` and checked nothing, so
   every signed-in reader could page through all five PH teams one query
   string at a time. The write path read the team from `POST` first, so
   the form field was a second way in. There is now one resolver,
   `views._team_for`, reached by both; a test reads the module's source
   and fails if `workspace.team_for` is ever called from anywhere else.

2. **An error path can be the way round a check.**
   `workspace.team_for` answers an unrecognised value with the
   **registry's default team** and a note. Unchecked, that hands Team
   18's workbook to anyone who types rubbish. Re-check a fallback, not
   only the happy path.

3. **An unauthorised thing and a nonexistent thing must answer the
   same.** A 403 on `?team=23` confirms team 23 exists and has a
   workbook. `Http404` for both. A reader holding nothing at all gets a
   403 with the reason, because the page's existence is not the secret
   and a dead end gets reported as a bug.

4. **A default lands people where the registry says, not where they
   live.** Without a scope-aware default, `/ph/` opens Team 18 for
   everybody, so the leader of Team 23 is refused on their own home
   page.

5. **`scope` being passed to a template is not enforcement.** The group
   overview and the schedule monitor both received it and used it for
   the navigation only, while rendering all eight groups and all 26
   Windows jobs to everyone. Check what a page renders, not what it is
   handed.

6. **A narrowed table under a company-wide header still discloses.**
   `groups.summary()` counted every group, so a header read "8
   configured groups covering 24 people" above two visible rows. The
   summary now takes the subset being shown.

7. **A frozen dataclass whose summaries derive from one field narrows
   for free.** `schedules.Snapshot` computes `counts()`, `not_covered`
   and `needing_attention` from `jobs`, so `dataclasses.replace(snapshot,
   jobs=visible)` narrows the whole page rather than only the table.

8. **An unplaceable record is not nobody's — it is the admin's.**
   `group_of` returns `""` for a job name it matches to nothing. Such a
   job is shown to a `MAIN_ADMIN` only: it is infrastructure-wide or
   misnamed, and neither is a department head's to read.

9. **Two answers about one person's access is a question for a human.**
   An entry carrying a `role` and a `scope` that disagree grants
   nothing. Taking the narrower of the two would let a typo in the wider
   field pass unnoticed.

10. **An empty roster means *not established*, not *nobody*.**
    `expected_staff_ids` is known for Team 18 only, so a `SELF` holder
    is given only the teams whose approved roster names them, and a team
    with no roster is excluded rather than matched.

11. **`.get()` on a value you have not type-checked is a 500, not a
    deny.** `config["users"]` holding a string raised `AttributeError`,
    and the access file is read on every request. "Malformed input
    grants nothing" has to include "the page still loads and says so".

12. **A department you cannot assign is not supported, however much
    code exists for it.** Digital Marketing had scheduled jobs, a pilot
    file and a Task ID namespace, but no entry in `contracts.DEPARTMENTS`
    — so an access assignment naming it was accepted and then silently
    dropped as an unknown slug.

13. **Validate by resolving, not by re-implementing.**
    `manage_access.py` asks `access.resolve_scope` what the entry it is
    about to write would grant, and refuses to write one the application
    would deny. Two sets of rules about one file is how an admin is told
    an assignment is correct while the dashboard reads it as no access.


Each of these cost a day. **VERIFIED** unless marked.

- **A header row that is not row 1.** The PH team workbooks put a title banner on
  row 1, the NOT VERIFIED notice on row 2, a blank row 3 and the real columns on
  **row 4** — and the layout is not the same on every tab. Anything that reads
  `row_values(1)` and calls it the header compares the contract against one banner
  sentence and concludes every column is missing. That is what stopped the PH
  Workspace Add Task form from ever saving a row to the real `Central Task Queue`:
  it refused safely, so nothing ever failed loudly. **Find the header row; never
  assume it.** `department_eod.sheet_writer._find_header` does, in one
  `get_values` because the quota counts requests. **VERIFIED 2026-12-10.**
- **A row number counted from a column the publisher fills in.** `Task ID` is
  column A of the queue and a new row leaves it **blank by design**, so
  `len(col_values(1))` points at the last row that already had an id. A read-back
  against that number verifies somebody else's task and reports it as
  confirmation. Take the row number from Sheets' own `updatedRange`. And when the
  row number cannot be determined **after** an append, the state is `FAILED`, not
  `REFUSED`: `REFUSED` says nothing was written and invites the second attempt
  that makes the duplicate. **VERIFIED 2026-12-10.**
- **A sentinel in a numeric column.** The team sheets write real text into
  `Canonical Staff ID`: Thuwaraga's holds `NOT_VERIFIABLE`, Jasmini's holds
  `NO ID`. `int(cell)` on that raises `ValueError` out of the view and the page is
  a 500. A sentinel the sheet writes on purpose is not a crash. **VERIFIED
  2026-12-10.**
- **A default that is another team's data.** A reader with a default `sheet_id`,
  or a cache with one key, serves whichever team was read last under whatever name
  the page is showing — correct roster beside it, nothing failing, no way to see it
  from the page. While one team is configured the default is invisibly right; the
  second team makes it wrong. **Pass the id and namespace the cache per team**, and
  assert it in a test, because the leak cannot be found by looking. **VERIFIED
  2026-12-10.**
- **A roster filter that empties the page.** Filtering rows against a roster the
  team does not have drops every row, and an empty table reads as *"this team filed
  nothing"* — the one reading this project forbids. Only Team 18 has approved
  `expected_staff_ids`; `config/teams.json` says the rest are null until checked
  against `staging_ai`. An unestablished roster means **do not filter and say so**,
  never filter everything out, and never invent ids to filter against. **VERIFIED
  2026-12-10.**
- **An audit log on an ephemeral filesystem.** `sheet_writer.audit_path()`
  defaults to `~/.eod_secrets/department_eod_writes.jsonl`. On Vercel that is
  per-invocation, `_audit` swallows its own failure, and `seen_key` therefore finds
  nothing — so the idempotency guard does not hold across two production requests
  even though the code is correct. Set `DEPARTMENT_EOD_WRITE_AUDIT` to durable
  storage before leads use the form. **VERIFIED 2026-12-10.**
- **A 404 from Sheets under quota pressure.** A read-quota minute can answer
  `SpreadsheetNotFound` (404), which looks exactly like a wrong id or a missing
  share. Two team workbooks reported 404 and both read correctly once the 09:00 run
  had finished. **Re-probe after backing off before concluding anything about an
  id or a permission** — and do not stop a production publish worker to make room
  for a probe. **VERIFIED 2026-12-10.**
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

### Verified 2026-12-10 (automation audit and department integration)

- **Every scheduled job runs as `Interactive` / `Limited`, not `S4U`.**
  All 26 of them. So they stop at **logout**, not just at shutdown -
  the PC being on is not sufficient. Six are `Logon`-triggered, which
  makes it explicit. Read `principal_user` + `logon` before claiming a
  job survives anything.
- **A job's name is not its time.** `Team18_All_Teams_EOD_1755` fires
  at **17:15**; `eBay_EOD_Validation_1745` fires at **17:55**;
  `DM_Assignment_QA_0600` runs at 06:00 and passes
  `--checkpoint 0900`. Migrate from the trigger, never the name.
- **Two jobs carry a second Friday trigger at 17:25**
  (`Team18_Central_Queue_Publisher_1745`, `DM_Dashboard_EOD_1755`,
  both Mon-Thu on their first trigger). Copying one trigger loses
  Friday silently.
- **One Windows task can span two projects.**
  `Team18_Daily_0900_Validation` has **two** actions: the PH all-teams
  09:00 run *and* the Amazon AH sheet-to-Postgres pass, from a
  different checkout. Count actions before migrating a job.
- **Vercel Hobby crons run once per day, with ±59 minutes of
  accuracy.** A sub-daily expression fails at deployment. Measured, not
  assumed. **Corrected 2026-12-10:** the *number* of crons is **100 per
  project** on Hobby, not two - an older limit this file should not have
  carried. What Hobby restricts is the **cadence** (once a day) and the
  **precision** (per-hour, ±59 min), not the count. Expressions are
  always **UTC** and crons fire on **production deployments only**. The PH 09:00 run takes **≈912 s**, so it also exceeds the
  300 s plan ceiling, let alone `vercel.json`'s `maxDuration: 60`.
  Exactly one of 26 jobs fits Vercel Cron on this plan.
- **The workers are already losing read quota to the 09:00 run.**
  `team18_publish_worker.log`, 2026-12-10: 429 "Read requests per
  minute" at 09:04:32 and 09:06:35. Six workers at 20-60 s plus five
  workbooks being read is over the limit. Any new read path on a page
  must be bounded.
- **`ph_holder_staff_map` is unconfirmed and stale.** `confirmed_by` is
  NULL on every row; `match_basis` includes `NAME_NEAR` and
  `NAME_EXACT_FIRST`; and Thuwaraga/Paul Roshan/Saranya sit under
  `ph_staff_user_id` values the live PH Dashboard has since changed.
  Thuwaraga's bridge id (122) is Abinayaa's canonical `staff_id` - join
  on the wrong column and identities cross teams. Do not promote it to
  an approved roster.
- **`config/teams.json` is a dated capture, not live.** It was five
  people for team 23 where the authoritative table holds six. Check
  against `ph_allocation_employee` before trusting a roster size - and
  the automation checkouts keep their **own** copies, so editing the
  dashboard's does not change what the schedules do.
- **Not every department uses Sheets as its authoritative source.**
  Digital Marketing's is PostgreSQL (`eod.daily_reports`,
  `eod.report_versions`); Amazon AH is a Sheet+Postgres hybrid; eBay is
  Sheets-only. Pointing a workspace at a DM *sheet* would show a copy,
  not the record.
- **The serverless write audit does not outlive the request.** Any
  guard that consults it - an idempotency key included - protects only
  against a retry inside one invocation. Ask the durable record (the
  Sheet) instead.

### Verified 2026-12-10 (the daily PH source health cron on Vercel Hobby)

- **Vercel routes every request for this project to the Django WSGI app,
  including `/api/...`.** Probed on production before the route existed:
  `GET /api/cron/ph-source-health/` returned **Django's own** 404 body
  with `X-Content-Type-Options: nosniff`, not a platform 404. So adding a
  scheduled endpoint is a URL pattern, not a second entry point. The
  `api/index.py` FastAPI module is **not routed** on this project - `/api`
  and `/api/index` both 404 through Django.
- **`crons[].path` and the Django pattern are one fact in two files, and
  nothing compared them until now.** A one-character drift fires a daily
  404 that the application never notices. `cron.PH_SOURCE_HEALTH_PATH` is
  the single declaration; `test_cron_ph_source_health.py` reads
  `vercel.json` and resolves the declared path against the real patterns.
  **Register both spellings** - with and without the trailing slash:
  `APPEND_SLASH` answers `301` to the bare one and a redirect is not where
  to gamble an `Authorization` header.
- **`CRON_SECRET` is captured at build time**, so set it **before** the
  deploy that is to use it. Editing the variable afterwards changes
  nothing until the next deployment - which is how an endpoint can answer
  401 to every scheduled call while the dashboard shows the right value.
- **A missing secret must answer 503, not 200 and not 401.** An unset
  variable must never read as "authorised", and it is a server fault
  rather than a client one. `api/index.py` already does this for its
  publish token; the same shape is the house pattern.
- **Reject `405` before considering the token.** A mistaken `POST`
  answered `401` looks like a credential problem and sends whoever is
  debugging to the wrong place.
- **Probe one tab, not the workbook.** `ph_sheet.TABS` is eight tabs and
  `read_live` accepts a narrower tuple. Reading only `EOD Summary` and
  asking `ph_report.available_dates` answers "which dates does this
  source hold" for five teams in **10.1 s measured**, with no employee
  task row leaving Google at all.
- **A health probe must never go through `ph_sheet.cached`.** `cached()`
  *stores* what it reads, so a one-tab reading written under a team's
  cache key would leave the PH Workspace rendering an empty KPI row,
  empty assignments and an empty queue for up to a day. Use `read_live`
  and no store. This is the shape of bug that passes every test about the
  check and breaks the page beside it.
- **`ph_teams.all_teams` is `lru_cache(maxsize=1)`, and a test that calls
  it poisons the session.** Adding two test files made four of
  `test_ph_workspace_render.py`'s tests fail, because they set
  `DEPARTMENT_EOD_SHEETS_JSON` and then inherited a roster resolved before
  that variable existed - every team `NOT_CONFIGURED`, a "not configured"
  card rendered, and an assertion hunting a form that was never drawn.
  Nothing in the failure named the cache. **Any test that resolves the
  real roster must `cache_clear()` on the way in and on the way out.**
- **Django settings can be configured once per process, and
  `test_department_eod_views` owns that configuration.** A second, smaller
  `settings.configure()` in a new module takes the views tests down if
  pytest collects it first. Import the owner instead of having an opinion.
- **A date the Sheet spells unexpectedly is not zero days behind.** A
  `Work Date` of `09/12/2026` is reported verbatim with
  `days_behind = None`, never coerced and never defaulted - the same rule
  as `_int_or_unknown`: a value that cannot be measured is Unknown, not 0.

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

Everything added in **v1.4.0** was checked on **2026-11-26**, read-only:

* column names, data types, nullability, primary keys and unique constraints for the six
  `staging_ai` objects and `registry.dm_eod_reports`, from `information_schema.columns` and
  `pg_constraint` against `order_management_copy`;
* row counts and freshness for the same objects, and `count(*)` for
  `department = 'Digital Marketing'` in `v_staff_directory` (**16**);
* the grants held by the investigation role itself, which is how it is on record here that
  `mcp_dbhub` is **not** read-only and does not satisfy prerequisite P1;
* the fourteen tab shapes, write-mode lists and dedupe keys, by importing
  `collector.dm_workbook` and printing them rather than retyping them;
* the two DM scheduled tasks, their actions, principals, triggers, last run times and last
  results, by `Get-ScheduledTask` / `Get-ScheduledTaskInfo`;
* the role the DM runner's own task-database session holds, and its grant counts, by
  `SELECT current_user` and `SELECT count(*) FROM information_schema.table_privileges`
  through `collector.dm_sources.connect()` itself — not through the investigation bridge,
  because the question was what the *runner* holds;
* that `collector.sources.assert_read_only` is in force on that session, by having it
  refuse a bare `SHOW`;
* `live_reporting_enabled`, `cross_team_isolation` and the blocker list, by
  `run_dm_checkpoint.py --status`, which writes nothing;
* the test counts, by running the suite.

`dm_dashboard` was **not** re-read on 2026-11-26: that server has no MCP bridge and its
only credential is the one awaiting rotation under prerequisite P4. Its field lists are
what the code binds, plus `09_Documentation/DM_DASHBOARD_EOD_SOURCE.md` §3, which records
a live read on 2026-11-25. **No production database row and no Google cell was created,
changed or deleted in preparing v1.4.0.**

Everything tagged **INHERITED** is unverified and may be stale. Live repository files,
current team membership, permissions, implementation flags, BLOS keys and production runs
must be re-verified before they are relied on. No passwords, DSNs, spreadsheet ids, feed
keys or employee evidence are embedded in this file.
