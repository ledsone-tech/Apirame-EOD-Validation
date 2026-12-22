# eBay Team — PH-Style Task Queue & EOD Integration

**Investigation and plan. Nothing was built, deployed or changed.**

Date 2026-12-04 · Timezone Asia/Colombo · Phase: inspection + plan only, per the brief's
final instruction ("Do not modify production workbooks, database routing or scheduled jobs
until the plan and necessary permissions are approved").

| | |
|---|---|
| PH reference workbook | `1LBmCkHByjMDVHFTOO1zPKcHB3hu1O8GrqEYDsnDrkUk` — "Yarl PH EOD Validation · Jasmini Team" (PH team 23), 27 tabs |
| eBay destination workbook | `1hpz1ZoQKy6JDmXh4pov9bz-PSadjkxkNMnh46Y9NHrw` — "Copy of eBay EOD Validation 2026-12-03 (v2 clean)", 6 tabs |
| Database | `order_management_copy`, schema `staging_ai` — **read-only, `SELECT` only** |
| Companion document | [`EBAY_TASK_QUEUE_PHASE1.md`](EBAY_TASK_QUEUE_PHASE1.md) (the earlier Phase 1 register). This document supersedes its §3 staffing count and its "129 posts received" figure — see §0.6. |

### What this session did and did not do

**Did:** read both workbooks' structure, tab list, grid sizes, frozen rows, filters,
protected ranges and header rows; read column A only to tell an operational tab from a
cleared template; ran 11 read-only `SELECT`s; read the live Apps Script sources and the
publisher/Apps-Script registries on this PC (counts and team keys only — no email address,
token or key was read into this session or is reproduced here).

**Did not:** create, rename, delete or write any tab in either workbook; write any row;
change any `send_permit` scope, task state, scheduled job or routing; probe any Dashboard
write endpoint; copy any PH employee record, name, publisher credential or historical task
assignment into the eBay workbook or into this document.

---

## 0. Read this first — six conflicts between the brief and the approved system

The brief is a template written against PH. Six of its instructions contradict either the
eBay system as built or an instruction approved in writing earlier today. None of them can
be silently resolved, because each changes who is judged late and what reaches an employee.

### 0.1 The brief says 17:50. The approved cutoff is 17:55. PH's own tab is 15-00.

The brief asks for a tab named `17-50 EOD Validation` and an evening run "at 17:50
Asia/Colombo" (§2, §8, §13). Three facts conflict:

* Earlier today you approved, in writing, **17:55 Asia/Colombo effective 2026-12-04**
  ("APPROVED — Update eBay EOD Reporting Cutoff to 17:55"), and required the hard-coded
  17:50 removed. That is done: the value lives in `config/ebay_pilot.json` with its
  `approved_by` / `approved_at`, and `collector/settings.py` refuses to start if it is
  missing or unapproved.
* The destination workbook's `Task Reconciliation` column 10 already reads
  **`Submitted by 17:55?`** — verified live today.
* **PH does not have a 17-50 tab at all.** Its tab is `15-00 EOD Validation`, because
  15:00 is the *company EOD filing deadline* (`engine_config.eod_deadline_sl`, MD-064),
  which is a different thing from a reporting cutoff.

**Taken as:** the eBay evening tab is **17:55**, never 17-50. I have not created a
`17-50 EOD Validation` tab and recommend never creating one — a tab whose name states a
superseded time is the exact defect requirement 2 of your approval removed from the code.

### 0.2 The brief says 09:00 morning. eBay operates 11:30, and the baseline is frozen there.

The brief asks for a `09-00 Assignment QA` tab and a 09:00 collection (§2, §7, §13). The
eBay system as built freezes its **immutable baseline at 11:30**, and the workbook's own
column names say so — `Assigned Tasks` columns 11 and 12 read **`Task State at 11:30`** and
**`11:30 Snapshot At`**, and `Task Reconciliation` column 7 reads **`11:30 Assigned?`**.
`config/ebay_pilot.json` records `checkpoints.morning_baseline = "11:30"` as approved.

Moving the morning checkpoint to 09:00 is not a label change. The baseline is **written
once and never rewritten**, and it is the only record of which tasks existed at the
checkpoint. Freezing at 09:00 would reclassify every task assigned between 09:00 and 11:30
as **LATE ADDED**. On today's board that is a real number, not a hypothetical: the 10:16
capture held 54 tasks and the 11:30 baseline froze 60, so **6 of today's 60 tasks would
have been mislabelled** by an early freeze.

**Needs your decision (B1).** I have changed nothing. One stale artefact exists either
way: `Daily Overview` column 4 still reads `09:00 Assignment Check` while the system runs
at 11:30. That label has never been approved for rename, so it stands.

### 0.3 "Tasks must appear in the employee My Work Sheet" collides with the Dashboard

This is the largest finding and §4 is devoted to it. eBay employees already receive their
tasks in the eBay Dashboard, which is a live application with 60 tasks assigned today.
Publishing the same task into a My Work Google Sheet creates a **second delivery channel**
for the same work — which the brief's own acceptance criterion forbids: "Duplicate active
assignments are zero" (§13).

### 0.4 There is no authorised eBay publisher. Publishing cannot be tested, let alone run.

Brief §5 steps 4–5 require "Authorized publisher clicks Publish" and "Publisher identity
and staff ID are verified". Verified on this PC today:

```
~/.eod_secrets/team_publisher_identities.json   4 entries, all confirmed=true
                                                team_keys: team19, team20, team22, team23
                                                eBay entries: NONE
~/.eod_secrets/team_apps_script_ids.json        team19, team22, team23 — no eBay
~/.eod_secrets/*_publishers.json                team18, team19, team20, team22, team23, dm
                                                no ebay_publishers.json
```

`publisher_registry.py` states why this cannot be derived: no database table maps a work
email to a canonical `staff_id`, so each entry is a **declared** link recording who
confirmed it and when. For eBay that written confirmation does not exist. **Blocker B2 —
yours to resolve, not mine to infer.**

### 0.5 `KIND:GENERAL` is CLOSED and nothing is re-testing it

Live, 2026-12-04:

```
scope                 type       state   changed_by  changed_at
KIND:GENERAL          TASK_KIND  CLOSED  dbhub_mcp   2026-12-04 05:43:18+05:30
  reason: SELFTEST FAIL 04 Dec 05:40 SL (DAILY_0530): LPT-022-L1
KIND:LISTING_CONTENT  TASK_KIND  OPEN    FailureCatch 2026-12-02 07:07:22+05:30
BOT:PRIME             SENDER_JOB CLOSED  FailureCatch 2026-11-25 05:22:04+05:30
```

`task_door_selftest_log`: **9 runs today, the last at 05:40:01**, verdict still
`FAIL 4/5`. The scope reopens only on a full self-test PASS, and the self-test has not run
in the ~11 hours since. So on today's board an ordinary eBay task instruction — which
resolves to `KIND:GENERAL` — cannot be published at all. PH's own `Publish Requests` tab
records exactly this, twice today, for `TMP-23-0002` and `TMP-23-0003`: *"NOT submitted, and
the Task ID is NOT spent."*

Brief §9 says do not bypass `KIND:GENERAL` and do not route ordinary instructions through
`KIND:LISTING_CONTENT` because that gate is open. I have done neither. **Blocker B3**, and
it is an external dependency (dbhub_mcp / Prime), not something this project can close.

### 0.6 Two corrections to my own earlier Phase 1 report

| Phase 1 said | Verified today | |
|---|---|---|
| "all 6 employees → staff_ids in dept EBay" | **8** staff carry `department = 'EBay'` with a PERSON sheet (`111, 205, 242, 258, 334, 335, 339, 349`); the eBay Dashboard assigns to **6** employees, under its own local assignee ids (`3, 4, 5, 6, 7, 12`) | the two sets are different populations and the mapping between them is still unverified (§8) |
| "129 posts received" | **178 posts ever sent** to those 8 staff, of which **12 were actually delivered** (`closed_at IS NULL`) — 8 on 2026-10-24 and 4 on 2026-12-03 to 2 staff. **Zero today.** | "sent" is not "received"; the real delivery rate on this rail is 12/178 = **6.7%** |
| `link_sent_at` NULL for staff 349, 111 | NULL for **three**: `111, 205, 349` | |

The second row matters for §4: I previously described the My Work rail as working for eBay.
It is provisioned for all 8 and has delivered 12 posts in 41 days.

---

## 1. Method and evidence base

Every structural fact below came from one of these, all read-only:

| Evidence | How |
|---|---|
| Workbook structure, both books | `spreadsheets.get` via the shared Sheets credential — tab titles, index, grid size, frozen rows, `basicFilter`, `protectedRanges` |
| Header contracts | `values.get` on rows 1–6 per tab; for the three eBay task tabs the real header is row **4** (row 3 is a column-group bar) |
| Operational vs template | `values.get` on **column A only** — a populated count, with no task text, work note or proof link fetched |
| Gates, holds, staffing | 11 `SELECT`s against `staging_ai` |
| Apps Script | the live sources mirrored at `~/.eod_secrets/apps_script_live/` (2,123 lines), read with secrets redacted at read time |
| Publisher authority | the two registries, read for **counts and team keys only** |

Two limits worth stating. I did not read the PH workbook's bound Apps Script through the
Apps Script API, so the mapping in §7 is against the local mirror, which may lag the live
project; and I did not probe the eBay Dashboard for a task-creation endpoint, because a
probe is a write attempt and none is approved (§5.2).

---

## 2. PH Team vs eBay Team — functionality comparison

PH has 27 tabs; eBay has 6. Populated column-A rows in brackets.

| Capability | PH (team 23) | eBay | Verdict |
|---|---|---|---|
| Task creation queue | `Central Task Queue` (25) — 20-column contract, frozen 4, filter | **none** | **missing**; §5 |
| Publish request ledger | `Publish Requests` (8) — live worker heartbeat `2026-12-04T12:49:13+05:30` | **none** | **missing**; §6 |
| Queue history | `Queue Archive` — **header only, never used** | **none** | PH template, not operational |
| Morning assignment view | `Today's Assignments` (25), 16 cols | `Assigned Tasks` (64), 16 cols | **equivalent exists** — do not duplicate |
| Morning QA | `09-00 Assignment QA` (28), 17 cols | `Daily Overview` (9) col 4 | partial; checkpoint differs (§0.2) |
| Employee status read-back | `Employee Task Updates` (129), 14 cols | `Activity & EOD` (52), 18 cols | **equivalent, different source** — eBay reads the Dashboard, PH reads a Sheet |
| Evening EOD validation | `15-00 EOD Validation` (33), 23 cols | `Task Reconciliation` (45), 17 cols | **equivalent exists**; cutoff differs (§0.1) |
| Per-task evidence | `Three-Source Task Detail` (471), 21 cols | `Task Evidence Details` (44), **45 cols** | eBay is **richer** — it carries listing before/after, which PH has no source for |
| Employee-wise summary | `EOD Summary` (25), 25 cols | **none** | **missing** |
| Late arrivals | `Late Arrival Reconciliation` (72), 17 cols | folded into `Assigned Tasks` as `LATE ADDED` | partial — no separate tab, no "minutes after" column |
| Escalations | `Escalation History` (115) + `Three-Source Escalations` (716) | **none** | **missing** |
| Sheet links | `Jasmini Team Sheet Links` (3), 6 cols | **none** | missing, and only meaningful if §4 resolves toward My Work |
| Three-source QA | `Three-Source 09-00 QA` (31); `Three-Source 15-00 QA` **header only** | **none** | one operational, one never ran |
| KPIs | `EOD Dashboard KPIs` (5) — note col 17 **`Cutoff Authority`** | **none** | missing; that column is the same approved-value-with-authority pattern D7 requires |
| Daily archive | `Daily Archive Index` (8) + 9 dated archive tabs | `snapshots/<workday>/*.json` on disk | **different and better** — immutable files, not tabs |
| Rules / access register | **none** | `Rules & Access` (30) | **eBay has what PH lacks** |

**Headline:** eBay is not behind PH. It is ahead on evidence depth (45 columns of listing
before/after), on immutability (frozen JSON snapshots rather than copied tabs) and on having
a rules register. It is behind on exactly four things: **a queue, a publish ledger, an
employee-wise summary, and an escalation record.**

### 2.1 Is the PH reference operational, or a template?

Both, in different parts — this matters because the brief asks me to identify which.

`Central Task Queue` row 1 carries its own banner: *"TEMPLATE - NOT OPERATIONAL. No
validation has run for this team. Every data row was cleared from the [source team's] copy on
2026-11-30."* Yet the tab now holds ~21 data rows and `Publish Requests` shows live
publish attempts today. So: the **workbook** was cloned from another team's master and
cleared, the **queue and publisher are now genuinely live**, and `Queue Archive` and
`Three-Source 15-00 QA` have never run (header only). Any claim that a PH feature is
"proven" must name the tab, because two of them are unproven inside PH itself.

---

## 3. Verified source-to-destination tab mapping

Rule applied throughout: brief §2 says *"Do not create duplicate tabs if equivalent
functions already exist"*, and brief §3 forbids deleting, renaming, rebuilding or
overwriting the six existing tabs without an approved mapping. So every row below is
either ADD, EXTEND (append columns to the right of existing ones, headers and data
untouched) or NONE.

| PH tab | eBay destination | Action | Notes |
|---|---|---|---|
| `Central Task Queue` | `Central Task Queue` *(new)* | **ADD** | 20-column PH contract verbatim + 4 eBay columns (§5.1). Needs B2 + B3 before it can publish. |
| `Publish Requests` | `Publish Requests` *(new)* | **ADD** | 10-column contract verbatim. Append-only ledger; records failures without spending a Task ID. |
| `EOD Summary` | `EOD Summary` *(new)* | **ADD** | PH's 25-column contract; columns 21–22 (`Evidence Verification`, `Validation Result`) stay **blank** — no approved eBay QA rule exists (B7). |
| `Escalation History` | `Escalation History` *(new)* | **ADD** | PH's 22-column contract. Needed to record B3-class blockers as events rather than prose. |
| `Late Arrival Reconciliation` | *(decide)* | **ADD or NONE** | eBay already labels `LATE ADDED` inside `Assigned Tasks`. A separate tab adds only `Minutes After <checkpoint>` and a reconciliation verdict. Low value until §0.2 is settled. |
| `Today's Assignments` | `Assigned Tasks` | **NONE** | Equivalent, 16 cols both. Duplicating it would split today's board across two tabs. |
| `09-00 Assignment QA` | `Daily Overview` | **EXTEND**, after §0.2 | Add the three-source columns 11–14 (`My Work …` / `Central Queue …`) only if §4 resolves toward a queue. |
| `15-00 EOD Validation` | `Task Reconciliation` | **NONE** | Equivalent. Its cutoff column already reads `Submitted by 17:55?`. |
| `Employee Task Updates` | `Activity & EOD` | **NONE** | Equivalent; eBay's source is the Dashboard's update logs, which is stronger than reading an employee's own Sheet. |
| `Three-Source Task Detail` | `Task Evidence Details` | **NONE** | eBay's 45 columns already exceed PH's 21. |
| `Jasmini Team Sheet Links` | *(defer)* | **NONE for now** | Only meaningful if My Work becomes an eBay delivery rail (§4). |
| `Queue Archive`, `Three-Source 15-00 QA` | — | **NONE** | Not operational in PH. Do not port an unproven tab. |
| `Daily Archive Index` + dated archives | — | **NONE** | eBay's immutable `snapshots/<workday>/` files are the stronger equivalent; copying tabs daily would grow the workbook without adding evidence. |
| — | `Rules & Access` | **keep** | eBay-only. Read-only by standing instruction. |

**Net: 4 tabs added, 1 optional, 1 extended, 0 renamed, 0 deleted, 0 overwritten.**

### 3.1 What must be preserved, and how

The destination workbook, verified live today: 6 tabs, `basicFilter` on all 6, frozen rows
4 on all 6, **no protected ranges on any tab**, 26 columns each except `Task Evidence
Details` at 45. Rows 1–4 are title, provenance banner, column-group bar, header.

The existing writer already protects this and nothing in this plan changes the method:
only `spreadsheets.values` is used, which writes cell values and never touches colours,
fonts, widths, merges, frozen panes, filters or data-validation rules. Dropdowns are
enforced in code before any write (`Task Type` ∈ OPTIMIZATION/NEW_LISTING/MANUAL,
`Final QA Decision` ∈ PASS/FAIL/REVIEW/SOURCE ERROR) and a value outside the list refuses
the whole write rather than leaving a half-written tab. Adding a tab does not touch the
six. Backups go to `snapshots/<workday>/sheet_backup/` before any live write, as today's
`*.pre1755.*` files show.

---

## 4. The architecture decision that must be made before anything is built

The brief assumes PH's topology, where it is the only one available:

```
PH:   Queue tab -> validation -> publish -> PostgreSQL person_board_post -> feed -> My Work Sheet -> employee
```

PH employees have no task application, so a Google Sheet is their only inbox. **eBay
employees already have one**, and it is live:

```
eBay: eBay Dashboard (ebay-dashboard.severdigitweb.uk) -> employee works in the Dashboard
          |
          +-> this project READS it at 11:30 and 17:55 -> the 6 reporting tabs
```

Measured today:

| Rail | State |
|---|---|
| eBay Dashboard | **60 tasks** live for today across 6 employees; 50 OPTIMIZATION, 10 NEW_LISTING; states NOT_STARTED 41 / IN_PROGRESS 8 / COMPLETED 5 / ON_HOLD 5 / SKIPPED 1. Carries `due_at`, `deadline_outcome`, `account`, `marketplace`, `source_sku`, `source_item_id`, `published_listing_id`, `listing_url`, `verification_*`. |
| My Work (PostgreSQL rail) | provisioned for all 8 eBay-dept staff (sheet + feed key); **12 posts delivered in 41 days**, 8 of them on the provisioning day; **0 today**; `link_sent_at` still NULL for 3 of 8 |

So the brief's §6 and §13 — "tasks actually appear in the correct employee My Work Sheets" —
would stand up a second inbox beside a working one. Three consequences, all of them the
brief's own concerns:

1. **Duplicate active assignments.** §13 requires zero. Two rails carrying the same task
   is the definition of two.
2. **Two deadline authorities.** The Dashboard computes `deadline_outcome` once, at
   completion, against a frozen `due_at`. A My Work row would carry a second deadline with
   no such verdict. Requirement 4 of your 17:55 approval keeps deadline compliance separate
   from cutoff compliance; this would add a third, unreconciled, line.
3. **Today it would deliver nothing anyway.** `KIND:GENERAL` is CLOSED (§0.5).

### 4.1 The three options

| | What it means | Cost | Risk |
|---|---|---|---|
| **A — Queue publishes into the eBay Dashboard** *(recommended)* | The queue tab becomes a front door for the Dashboard's own task table, via an endpoint its owner exposes. One inbox, one deadline authority, the existing 45-column evidence trail keeps working. | Needs the Dashboard owner (Dilaikshan) to expose and authorise a task-create endpoint. **Not verified to exist** (§5.2). | Lowest. No new rail, no duplicate assignment, no dependency on `send_permit`. |
| **B — Queue publishes into PostgreSQL / My Work, PH-style** | Literal compliance with the brief. Reuses the Apps Script, publish worker and four gates unchanged. | B2 (no publisher) + B3 (`KIND:GENERAL` closed) + B4 (identity mapping) must all close first. | Highest. Two inboxes; 6.7% historical delivery on this rail for eBay staff; employees would have to watch two places. |
| **C — Queue is planning-only** | Queue tab for drafting, validating and approving; no publish step; approved tasks are entered in the Dashboard by the lead as today. | Buildable now. No blocker depends on anyone else. | Lowest technically, but it does not satisfy brief §13. Useful as a staging post toward A. |

**Recommendation: C now, A as the target, B only if you want the PH rail for its own sake.**
C delivers the four genuinely missing tabs (§2 headline) without touching routing, and every
one of them is reusable under A. This is a decision about where eBay tasks live, which is
yours and the Dashboard owner's, not mine — **B5**.

---

## 5. Central Task Queue — field contract

### 5.1 The PH contract, verbatim, plus four eBay columns

PH `Central Task Queue` header row 4, read today, is exactly the 20 fields the brief lists:

```
 1 Task ID            6 Instructions          11 Deadline         16 Missing
 2 BP Ref (Phase 2)   7 Deliverable           12 Current Status   17 Objective
 3 Assigned To        8 Acceptance Criteria   13 Created At       18 Objective How
 4 Publisher          9 Priority              14 Sync Status      19 Value £/week
 5 Task Title        10 Assignment Date       15 Required Fields  20 Task Source
```

`Queue Archive` carries the same 20 behind `Retired On` and `Why`. Note column 2 is
labelled **"BP Ref (Phase 2)"** in PH itself — PH does not treat the BP reference as a
Phase 1 field either.

Proposed eBay additions, columns 21–24. The brief asks for Account, Marketplace, Listing ID
and SKU; all four already exist on the Dashboard task, so these columns **carry** Dashboard
values and do not invent a parallel truth:

| # | Column | Source | Note |
|---|---|---|---|
| 21 | `Account` | `task.account` / `seller_account` | |
| 22 | `Marketplace` | `task.marketplace` (+ `marketplace_name`) | |
| 23 | `Listing ID` | `task.source_item_id`, and `published_listing_id` once published | **never** mixed with Task ID or BP Ref (§5.3) |
| 24 | `SKU` | `task.source_sku` | |

Appending at 21–24 leaves the publishing contract's columns 1–20 at their PH positions, so
the Apps Script's header-name lookup keeps working unchanged (§7).

### 5.2 Where a published eBay task would land — NOT VERIFIED

Under option A the queue needs a Dashboard task-create endpoint. The collector's allowlist
shows the Dashboard has write endpoints in that family — `/lod/tasks/<id>/transition`,
`/skip`, `/reassign`, `/exception` are named in the code precisely so the read-only
allowlist can never match them — but **task creation is not among the six calls this
project is permitted to make**, and I did not probe for one. A probe is a write attempt.

To close this, the Dashboard owner must confirm: the endpoint and method, its auth, its
required fields, its idempotency key, and whether a task created that way is
indistinguishable from one created in the Dashboard UI. Until then option A is PROPOSED,
not available. **B6.**

### 5.3 Three identifier spaces that must never be conflated

Brief §9 requires this and it is already a recorded defect class:

| Identifier | Space | Example |
|---|---|---|
| Queue Task ID | the queue tab, temporary | `TMP-23-0001` |
| Dashboard LOD task id | eBay Dashboard | `1368` |
| BP reference | PostgreSQL `person_board_post` | `BP-712902` |
| eBay Listing ID / SKU | eBay | `source_item_id`, `source_sku` |

**No mapping exists between a Dashboard LOD id and a BP reference** (Phase 1 §4, still
true). A queue row must carry each in its own column and the reconciliation must join on a
declared mapping, never on coincidence of shape.

---

## 6. PostgreSQL publishing contract (for option B)

### 6.1 The four gates, as built

All four fire **BEFORE INSERT**, all fail closed, and there is **no release path** — a held
post has `closed_at` set at insert and its `source_ref` is spent permanently.

| Order | Gate | Authority |
|---|---|---|
| 1 | `fn_board_post_two_objectives` | MD-094 |
| 2 | `fn_person_board_content_gate` | MD-067 |
| 3 | `send_permit` scope check | per-scope state |
| 4 | Prime listing-content gate | MDI-20261025-03 |

### 6.2 What the gates did today

```sql
SELECT count(*) AS posts_today,
       count(*) FILTER (WHERE closed_at IS NULL)     AS delivered,
       count(*) FILTER (WHERE closed_at IS NOT NULL) AS held
FROM staging_ai.person_board_post WHERE created_at::date = current_date;
--  192 posts, 21 delivered, 171 held
```

Held, by reason: **MD-067 content gate 109** (64%), `KIND:GENERAL` closed **31** (18%),
MD-094 two-objectives **26**, other **3**, Prime gate **2**.

Two notes. First, the rail is not dead — 21 posts did reach people today, so the 11% that
gets through is a gate problem, not a plumbing problem. Second, MD-067 is the dominant
cause and it is being actively worked on: a backup named
`fn_person_board_content_gate.before_partf_2026-12-04_123739.sql` was taken at 12:37 today.
Any eBay delivery estimate made before that work settles will be wrong.

### 6.3 Task kind, and the trap in brief §9

Kind is resolved from `NEW.text` alone against `task_kind_rule.text_regex`; no match gives
`KIND:GENERAL`. An ordinary eBay listing-optimisation instruction therefore resolves to
`KIND:GENERAL`, which is CLOSED. The two eBay tasks that did reach PostgreSQL
(`BP-712902`, `BP-712903`) carried a `[Listing content]` prefix, which diverted them into
`KIND:LISTING_CONTENT` — open — where the **Prime gate** then held them
(`HELD_BY_PRIME_GATE … MDI-20261025-03`).

So the open scope is not an escape route; it is a different hold. Brief §9's instruction —
do not route ordinary instructions through `KIND:LISTING_CONTENT` merely because it is open
— is correct and is being followed.

### 6.4 Never report success from a BP reference

Brief §5 step 10 and the standing instruction both require this. A BP reference proves an
INSERT, not a delivery. Delivery is three hops:

1. `person_board_post` row with `closed_at IS NULL` **and** an empty `close_note`;
2. a `person_sheet_position` / feed row for that staff and item;
3. the cells visible in the employee's sheet — and Google caches `IMPORTDATA` for ~1 hour,
   so an immediate read-back can be a stale miss rather than a failure.

`PERSON_SHEET_FEED` logging `OK` is **not** evidence of a push: the wrapper swallows inner
`dblink` errors. PH's `Publish Requests` row for `TMP-23-0001` is the honest form of this —
a BP reference was issued, and the detail column still says *"delivery cannot be confirmed:
the employee's feed was unreadable … This is a source fault, not a failed delivery."*

---

## 7. Apps Script integration plan

The live sources mirrored at `~/.eod_secrets/apps_script_live/` are **2,123 lines** and are
the single most reusable asset here:

| File | Lines | Role |
|---|---|---|
| `team18_queue_validation.gs` | 1,059 | menu, `onEdit`, per-row validation, required/allowed-value checks, gate preview, row decoration, dialog + sidebar |
| `team18_queue_request.gs` | 446 | `Publish Requests` ledger — request id, sequence, worker heartbeat check, status read-back |
| `team18_queue_publish.gs` | 313 | HTTPS call to the publish API, validate-then-publish, verdict text |
| `team18_manual_publish.gs.gs` | 238 | single-row manual publish |
| `Code.gs` | 61 | `onOpen`, `onEdit` wiring |

**It is already deployment-configurable, not hard-coded to team 18.** `pubConfig_()` reads
the API URL and bearer token from **Script Properties**, refuses a non-HTTPS URL, and names
exactly which property is missing rather than failing silently. Column access is by header
**name**, not index — which is why appending eBay columns at 21–24 is safe.

Reuse plan, in order:

1. Copy the five files into a new bound script on the eBay workbook. No source change
   expected beyond the menu label; any change that *is* needed gets recorded, because an
   unrecorded fork of a 1,059-line validator is how two behaviours drift apart.
2. Set two Script Properties on the eBay project (URL, token). **Never in the repository** —
   `publish_api_token` lives in `~/.eod_secrets/`.
3. Register the eBay script id in `~/.eod_secrets/team_apps_script_ids.json`, which today
   holds team19/22/23.
4. Point `qvAllowedValues_` at the eBay dropdown sets.
5. Leave the publish menu items **disabled** until B2, B3 and B5 close. Validation and the
   request ledger work without them and are worth having on their own.

Not verified: whether the PH *workbook's* bound script matches this local mirror. Reading
the live project needs the Apps Script API and the audit token in `~/.eod_secrets/`; I did
not use it. Worth one check before copying.

---

## 8. Employee My Work integration plan (option B only)

### 8.1 The identity mapping is the first dependency

Three distinct id spaces, and only the first two are linked:

| Space | Values today |
|---|---|
| eBay Dashboard assignee | `3, 4, 5, 6, 7, 12` — 6 employees, Dashboard-local |
| canonical `staff_id`, dept `EBay` | `111, 205, 242, 258, 334, 335, 339, 349` — 8 staff |
| PH allocation team | **no eBay team exists** — `config/teams.json` holds 18, 19, 20, 22, 23 only |

Phase 1 mapped Dashboard assignee → `staff_id` by **single-candidate name match**, which is
sufficient to investigate and **not** sufficient to route work: a wrong match sends one
person's task to another. It needs written confirmation per employee. **B4.**

And there is no PH allocation team for eBay, so eBay cannot simply be appended to
`config/teams.json` — that file is derived from `ph_dashboard.ph_allocation_team` and its
`_provenance` block says `expected_staff_ids` is known only for team 18. An eBay entry
would be a new kind of row in a PH-shaped registry, which is a schema decision, not a
config edit.

### 8.2 What must be verified after any publish, before the queue says SYNCED

Per brief §5 step 10 and §6: correct employee, correct canonical staff id, correct BP
reference, correct title and instructions, correct deadline, PostgreSQL state still OPEN,
actual visibility in My Work, then status / notes / proof read back. The three-hop proof in
§6.4 is the check. `Sync Status` stays at its real value — `FAILED`, `HELD`, `UNCONFIRMED` —
whenever any hop is unproven, and `0` artificial rows are ever written into an employee
Sheet to simulate delivery.

---

## 9. Morning and evening automation design

### 9.1 As operated today, unchanged

| | Morning | Evening |
|---|---|---|
| Fires | 11:30 | **17:55:25** (verified today: `enabled=True`, `Interactive/Limited`, next `12/04 17:55:25`) |
| Writes | `snapshots/<workday>/1130.json`, then **freezes** `baseline_1130.json` | `snapshots/<workday>/1755.json`, then compares against that baseline |
| Refuses | — | **exits 3 without a baseline.** Building one from the evening board would report tasks assigned after 11:30 as morning assignments — the exact falsification the design prevents |
| Rerun | writes `<name>.rerun-<n>.json` beside the original; baseline is written once and never rewritten | same |

The scheduled task is still **named** `eBay_EOD_Validation_1745` although it fires at
17:55. Renaming needs unregister + re-register, which is a change to a scheduled job and
therefore out of scope here. **B8** — cosmetic, but a name that states the wrong time will
mislead the next person.

### 9.2 Why the cutoff is anchored to the workday, not to `now()`

`settings.reporting_cutoff_at(workday)` builds the cutoff on the workday **being reported**.
A job that fires late, or a rerun days later, therefore judges against the same line and
gives the same answer. Before this, `checkpoint_at` was the instant the job started — a
manual 18:00 run moved the cutoff to 18:00:38.

### 9.3 What the brief adds to the evening run

Brief §8 asks for listing before/after validation across title, description, category,
price, stock, images, item specifics and variations. `Task Evidence Details` already carries
45 columns of this from `GET /lod/tasks/{id}`, including `Requested Fields`,
`Changed Fields`, `Material Changes`, `Diff Available`, `Diff Comparable`, both provenances
and `Fields Not Verifiable`. The brief's own example — Dashboard says change confirmed,
View says no edit detected → flag **REVIEW**, not PASS — is the `Evidence State` /
`QA (PROVISIONAL)` pair. **`QA (PROVISIONAL)` stays provisional and PASS/FAIL stays blank
until an approved eBay QA rule exists. B7.**

---

## 10. Access and security matrix

| Asset | Access used | Constraint honoured |
|---|---|---|
| eBay Dashboard | 6 GET endpoints, allowlisted; id paths anchored so `/transition`, `/skip`, `/reassign`, `/exception` can never match | read-only; login is one attempt, never retried in a loop |
| `staging_ai` | `SELECT` only, 11 queries | no production write; no `send_permit` change; no status forced to OPEN |
| eBay workbook | `spreadsheets.values` only | formatting, dropdowns, filters, frozen rows, history preserved; one pinned spreadsheet id; no new spreadsheet; no deleted tab restored |
| PH workbook | `spreadsheets.get` + `values.get` on headers and column A | structure only; no employee record, name or assignment copied |
| Credentials | `~/.ebay_dashboard_secrets/`, `~/.eod_secrets/` — paths only | nothing printed, logged, committed or read into this session |
| Employee Sheets | **not accessed** | no restricted Sheet opened without authorisation |

---

## 11. Blocker register

| | Blocker | Owner | Blocks |
|---|---|---|---|
| **B1** | Morning checkpoint: brief says 09:00, system freezes 11:30 and the workbook's columns say 11:30 | **you** | any morning-QA work; §0.2 |
| **B2** | No authorised eBay publisher — 0 of 4 confirmed identities are eBay | **you** | brief §5, §11 tests 5–6 |
| **B3** | `KIND:GENERAL` CLOSED on `LPT-022-L1`; self-test last ran 05:40, still `FAIL 4/5`, nothing re-testing | dbhub_mcp / Prime | all option-B publishing |
| **B4** | Dashboard assignee → canonical `staff_id` is single-candidate name match, unconfirmed | **you** | any routing of real work |
| **B5** | Delivery rail undecided: Dashboard (A), My Work (B) or planning-only (C) | **you** + Dashboard owner | the whole build; §4 |
| **B6** | Dashboard task-create endpoint not verified to exist | Dashboard owner (Dilaikshan) | option A |
| **B7** | No approved eBay QA PASS/FAIL rule or threshold | **you** | `EOD Summary` cols 21–22; `Final QA Decision` |
| **B8** | Scheduled task named `..._1745` but fires 17:55 | **you** (approval to re-register) | nothing; cosmetic but misleading |
| **B9** | `link_sent_at` NULL for staff `111, 205, 349` | PH/ops | option B for those three |
| **B10** | `BOT:PRIME` CLOSED since 2026-11-25 (9 days) | Prime | any BOT:PRIME-sent task |
| **B11** | MD-067 gate under active change today (12:37 backup); 109 of 171 holds | gate owner | option-B delivery estimates |
| **B12** | PH live bound script not compared against the local mirror | me, on request | confidence in §7 step 1 |

---

## 12. Test plan against brief §11

The existing suite is **248 tests, all passing**, offline, no credentials, no network.
Mapping the brief's 20 required tests onto it:

| # | Brief's test | State |
|---|---|---|
| 13 | Morning collection | **covered** — baseline freeze, idempotent rerun, refusal without baseline |
| 14 | NEW TODAY / CARRIED OVER / LATE ADDED | **covered** — `tests/test_workday_scope.py`, incl. today-first ordering |
| 15 | Evening collection | **covered**, at 17:55 |
| 16 | Task deadline compliance | **covered** — judged against each task's own `due_at` |
| 17 | Reporting cutoff compliance | **covered** — `tests/test_settings.py`, incl. refusal on an unapproved value and workday anchoring |
| 18 | Listing before/after evidence | **covered** — `Task Evidence Details`, 45 columns |
| 20 | Historical preservation | **covered** — immutable snapshots, rerun files, pre-write backups |
| 1–4 | Creation, required-field validation, editing, approval | **not built**; the Apps Script validator (§7) supplies the engine. Testable without any blocker — option C. |
| 7 | Duplicate task prevention | **not built**; needs the queue |
| 10–12 | BP verification, reviewer records, actual My Work delivery | **not built**; blocked on B3 + B4, and the three-hop proof in §6.4 is the only acceptable form |
| 5, 6, 8, 9, 19 | Authorised publish, unauthorised rejection, PostgreSQL submission, CLOSED rejection, failed delivery + safe retry | **blocked on B2**, and these are write tests: they need the approved non-production environment the brief requires in §11. **No write test will be run against production.** |

Two standing rules apply to every one of these: a test must not pass merely because the
script exited zero, and no missing evidence or timestamp is ever manufactured to make one
pass.

---

## 13. Implementation checklist

**Phase 1 — done, this document.** Both workbooks inspected; PH contracts captured;
operational-vs-template established per tab; gates and holds measured; publisher and Apps
Script authority established; conflicts and blockers registered.

**Phase 2 — needs B1 and B5 answered, plus D1 and D2 (§14).** Confirm the tab mapping in
§3; confirm the 24-column queue contract; confirm the rail; agree the QA rule or confirm it
stays blank.

**Phase 3 — buildable with no external blocker (option C).** Add the 4 tabs with headers
only; copy the Apps Script with publish disabled; wire validation and the request ledger;
regression tests for creation, required fields, editing, approval, duplicate prevention;
`EOD Summary` populated from existing snapshots with QA columns blank.

**Phase 4 — needs B2, B3, B4, B6.** Enable publishing on whichever rail §4 settles; the
three-hop delivery proof; failed-delivery and safe-retry tests in the approved
non-production environment; `Sync Status` wired to real verified state.

Nothing in Phase 3 or 4 begins before the Phase 2 approvals. That is the brief's own final
instruction and the standing rule against production development ahead of documented,
approved findings.

---

## 14. Developer Working Standard — D1–D7

| | State |
|---|---|
| **D1** — one dated, measurable, binary rule | **unmet.** Needed before Phase 2. |
| **D2** — developer's own objective, no LLM | **unmet, and mine to leave alone.** You write this one; I will not draft it. |
| **D3** — daily plan before 08:30 | **unmet** for 2026-12-04. |
| **D4** — push to company-readable `ledsone-tech` by 15:00 SL | **at risk.** The eBay repo has **no git remote** and uncommitted work, this document included. I have not committed or pushed, per the standing rule to do so only when asked. |
| **D5** | n/a to an investigation phase. |
| **D7** — zero new hard-coded business values; approved config | **breached earlier today, closed the same day.** A `DEADLINE_LOCAL = time(17, 50)` went into `reconcile.py` on a verbal instruction; it was a hard-coded business value in the path of a PASS/LATE verdict and was never approved in writing. Your approval removed it. The cutoff now lives in `config/ebay_pilot.json` behind a loader that refuses unapproved values, and PH's own `EOD Dashboard KPIs` column 17 `Cutoff Authority` shows this is the house pattern. **No new hard-coded business value is proposed anywhere in this plan.** |

---

## 15. What I need from you

1. **B5 — the rail.** Dashboard (A, recommended), My Work (B, literal brief), or
   planning-only (C, buildable today). Everything else waits on this.
2. **B1 — 09:00 or 11:30** for the morning baseline, knowing an early freeze would have
   mislabelled 6 of today's 60 tasks.
3. **B2 and B4** — the authorised eBay publisher, and written confirmation of each
   Dashboard assignee → `staff_id` pair.
4. **B7** — the QA PASS/FAIL rule, or confirmation those columns stay blank.
5. **D1 and D2** — the dated binary rule, and your own objective.
6. Whether to **add a git remote and push** (D4).

I have built nothing and changed nothing. Say which option in §4 you want and I will start
with the part of it that no blocker touches.

---

## 16. DECISION AND WHAT WAS BUILT — 2026-12-04

**You chose option B** (the PostgreSQL / My Work rail) after reading §4. The duplicate-inbox
concern in §0.3 and §4 stands as recorded; your decision governs, and the work below
implements B.

### 16.1 Reuse, not a second system

Brief §9 and §10 say reuse the PH components and do not build a separate task system. The PH
implementation is **24,559 lines** in
`Peries-EOD-Validation-Team-Configurable/04_Build/collector/`, and its rules are not
constants to copy: `queue_rules.py` imports them from `task_delivery.py`, which reads the
live engine config. Copying any of them into the eBay repo would re-create the three-way
drift that `task_id_namespace.py` was written to fix. So eBay is registered **as a team
inside that system**, and the eBay reporting repo stays what it is — the reader and reporter.

### 16.2 What exists now

| | |
|---|---|
| `config/ebay_pilot.json` *(PH repo, new)* | The eBay team profile, modelled on `dm_pilot.json` — Digital Marketing is the existing precedent for a team that is a **department** in `v_staff_directory` rather than a `ph_allocation_team` row |
| `04_Build/collector/team_profile.py` *(PH repo)* | One new `TeamProfile`, `EBAY`, spelled out in full because `_ph_team` cannot derive paths for a team with no team number |

**Nothing is enabled, and that is deliberate:**

```
python -m collector.task_id_namespace
  ebay   REFUSED: ebay_pilot.json: task_id_prefix is PROPOSED, not approved.
         Nothing issues, validates against or publishes under an
         unapproved Task ID namespace
```

* `task_id_prefix.state` = **PROPOSED** → the namespace refuses, so no eBay Task ID can be
  issued or published by accident. `TMP-EBAY-` was checked against `task_identity` and is a
  valid reference, so it cannot repeat the `TMP-DM-` defect where a declared prefix was
  invalid to its own validator.
* `publishers.entries` = **empty** → nobody may publish (B2).
* all 8 roster mappings `mapping_confirmed: false` (B4).
* no privileged-role authorisation, no Windows task, and eBay is **absent from
  `config/ph_morning_run.json`**, which is what the live all-teams 09:00/17:55 runners read —
  so adding the profile changes no scheduled run. The five live PH teams are untouched.
* the declared job names say **1130 / 1755** (eBay's approved times, not PH's 0900/1500) and
  both carry `Queue`, so they cannot be confused with the reporting project's existing
  `eBay_EOD_Validation_1745` task.

### 16.3 A latent defect this exposed, and fixed

`assert_isolated()` — the check that stops two teams issuing colliding Task IDs — read
`all_namespaces()`, which **raises for an unapproved team**. So a single PROPOSED namespace
made the collision check raise for every approved team as well: the check was blind exactly
when a team was being added, which is the only moment a collision can be introduced.

It now compares **declared** prefixes (`declared_namespaces()`), while approval still gates
*use* (`namespace()` unchanged). Two existing tests were repointed at the function
`assert_isolated` now calls, and three were added — including one proving a colliding prefix
is caught **while still unapproved**, the case the old code could not see.

### 16.4 Test results

| Suite | Result |
|---|---|
| PH system, `06_QA/tests` | **3365 passed, 5 skipped** (3 tests added, 2 repointed) |
| eBay reporting, `tests/` | **248 passed** (unchanged by this work) |

No database write, no Google write, no scheduler change, nothing published.

### 16.5 The blocker option B now rests on, stated precisely

`staging_ai.ph_holder_staff_map` holds **24 rows in total and none for any of the 8 eBay
staff ids**, so the `staffUserId` bridge that `identity_bridge.py` uses — and that
`config/teams.json` is shaped around — **does not reach eBay at all**. eBay Dashboard
assignee ids (`3, 4, 5, 6, 7, 12`) join to canonical staff ids through no table anywhere.

That is why an eBay member cannot be declared the way a PH member is, and why B cannot route
a single real task until each pair is confirmed in writing. It is recorded in the profile as
`dashboard_assignee_mapping.state = "UNRESOLVED"` with `entries: []`.

### 16.6 Four inputs now owed, and nothing else is waiting on me

1. Written approval of `TMP-EBAY-` / `MANUAL_ONLY` → unblocks the namespace.
2. The authorised eBay publisher(s) → unblocks B2.
3. Per-employee written confirmation of (Dashboard assignee id → canonical staff_id) → B4.
4. 09:00 or 11:30 for the eBay morning baseline → B1.

B3 (`KIND:GENERAL` CLOSED, self-test last run 05:40, still `FAIL 4/5`) remains external.

### 16.8 The four tabs now exist in the live workbook — 2026-12-04

Backed up first (`automation/backup_workbook.py`): all 6 tabs, 244 populated rows, grid
properties, filters and protected ranges →
`snapshots/2026-12-04/sheet_backup/workbook_04135605/`.

| Tab | Columns | Header row | Frozen |
|---|---|---|---|
| `Central Task Queue` | **24** — PH's 20 verbatim + Account, Marketplace, Listing ID, SKU | 4 | 4 |
| `Publish Requests` | **10** — PH verbatim | 4 | 4 |
| `EOD Summary` | **25** — PH verbatim; cols 21–22 stay blank (no approved QA rule) | 4 | 4 |
| `Escalation History` | **22** — PH verbatim | 4 | 4 |

Verified after the write:

* every new tab's header row **read back equal** to what was sent, checked per tab before
  the next was created, so a failure could not leave the workbook part-built;
* the workbook went 6 → 10 tabs;
* the **six pre-existing tabs are unchanged** — values, column count, frozen rows and
  filter each compared against the backup taken minutes earlier: `UNCHANGED` on all six.

`automation/create_queue_tabs.py` calls `addSheet` and then one `values.update` on the tab
it just made. It has no `deleteSheet`, no `updateSheetProperties` and no write path to a tab
it did not create; a name already in the workbook is reported `SKIP`. It is dry-run unless
`--live` is passed.

Row 2 of each new tab states what is true: *NOT YET OPERATIONAL … no row has ever been
published from this queue … TMP-EBAY- is PROPOSED … authorised publishers: NONE … employee
identity mapping: UNRESOLVED*.

`tests/test_queue_tabs.py` (18 tests) pins every header name, asserts no `17-50` or `09-00`
tab is ever created, and asserts the queue tabs are **disjoint from `sheets_writer.TABS`** —
so the 11:30 and 17:55 reporting runs can never clear or rewrite a tab people type into.
Suite: **266 passed**.

### 16.9 The two things I did not do, and why

**Database writes — refused, not deferred.** Publishing a row needs four things at once: an
approved Task ID namespace (PROPOSED), an authorised publisher (none), a confirmed employee
identity (`ph_holder_staff_map` has no eBay row at all) and an open scope. `KIND:GENERAL` is
**CLOSED** and its self-test last ran at **05:40** today, still `FAIL 4/5`. Writing anyway
would mean bypassing a closed gate or declaring an identity nobody confirmed — the two things
the standing instructions forbid outright. One written approval and one confirmation list
from you remove three of the four; the fourth is dbhub_mcp's.

**Scheduler — not activated, and it should not be yet.** A job installed today would refuse
on every run, because `collector.task_id_namespace` refuses `ebay` while the namespace is
PROPOSED. That is a job guaranteed to fail daily and fill a log with the same message. The
PH precedent is the right one: Team 18's two queue jobs are installed **dry-run only** and
live publishing waits on approval. eBay's job names are **declared** in `team_profile.py`
(`EBay_Queue_Assignment_QA_1130`, `EBay_Queue_EOD_Validation_1755`) and **nothing is
registered**.

**Also not done, because it is explicitly a human act.** The PH repo's CLAUDE.md says of the
queue-validation Apps Script: *"It is not installed on the live sheet; installing it is a
human act."* So the menu is not installed on the eBay workbook. The queue tab accepts typing
today; it gains per-row validation when you install the script and set its two Script
Properties.

### 16.7 One unrelated finding, reported not fixed

The PH repo's `memory/RESUME.md` carries a **real Google spreadsheet id** in already-committed
content, which that repo's own CLAUDE.md forbids ("Never commit … spreadsheet ids"), and the
repo pushes to `ledsone-tech/Apirame-EOD-Validation`. It is pre-existing, not from this work,
and it is in someone else's project record, so I have not edited it. The sheet-id-shaped
tokens in `06_QA/tests/*` are test fixtures and are a different matter.
