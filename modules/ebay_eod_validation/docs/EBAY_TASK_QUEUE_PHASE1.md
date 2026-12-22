# eBay Team Task Queue → PostgreSQL → My Work → EOD

## Phase 1 — read-only investigation

Investigated 2026-12-04, 11:30–11:40 Asia/Colombo.
Database `order_management_copy`, connected as `mcp_dbhub`. **No writes of any kind
were made.** Every claim below is labelled:

| Label | Meaning |
|---|---|
| **VERIFIED** | Measured live this session; the query is shown or named. |
| **PROPOSED** | My design suggestion. Nothing is built. |
| **NOT VERIFIED** | Not measured. Do not act on it. |
| **BLOCKED** | Someone else must act first; named below. |

Phase 2 is not started. Nothing in §3–§6 of the brief has been implemented.

---

## 0. Headline: three corrections to what was reported earlier

### 0.1 BP-712902 and BP-712903 were NOT held by `send_permit` — VERIFIED

The previous report said both tasks died behind the `KIND:GENERAL` closure, as part
of a "company-wide delivery outage". That is **not** what the rows say:

```
post_id 712902  staff 96  created 12-04 10:01  closed 12-04 10:01
post_id 712903  staff 79  created 12-04 10:03  closed 12-04 10:03
source_ref      TEAM23-QUEUE-TMP-23-0004 / -0005
created_by      TEAM23_QUEUE via fn_task_submit

close_note (both, verbatim):
  HELD_BY_PRIME_GATE (trigger): listing content not from channel_listing_content
  with claude_review_status PASS (MDI-20261025-03). Not done work. Route the draft
  into listing_generator.channel_listing_content; CONTENT_DELIVERY posts it once PASS.
```

A **different gate** held them: the Prime listing-content gate, MDI-20261025-03.
`send_permit` never saw them, because the scope they resolved to was **OPEN**.

### 0.2 The cause was the task's own title — VERIFIED

Task kind is resolved from `NEW.text` alone, against
`staging_ai.task_kind_rule.text_regex`. `KIND:LISTING_CONTENT`'s regex begins:

```
(^\[Listing content\]|publish via listing tool|publish ready content|…
```

The submitted title was:

```
[Listing content] Review & Optimise 5 eBay IDs with No Sales in the Last 3 Months
```

So the `[Listing content]` prefix **opted the task into `KIND:LISTING_CONTENT`**.
Resolved live against Postgres' own regexes:

| Title | Resolves to | Scope state |
|---|---|---|
| `[Listing content] Review & Optimise 5 eBay IDs…` (as submitted) | `KIND:LISTING_CONTENT` | **OPEN** |
| `Review & Optimise 5 eBay IDs…` (no prefix) | `KIND:GENERAL` | **CLOSED** |
| `Optimise 5 eBay listings that have had no sales in 3 months` | `KIND:GENERAL` | **CLOSED** |

This is precisely the move §4 of the brief forbids — *"KIND:LISTING_CONTENT is not a
shortcut for employee listing-optimization instructions"*. The prefix routed the task
around a closed scope and into a gate it could not satisfy, because the content did
not come from `listing_generator.channel_listing_content`.

**Those two `source_ref` values are now spent permanently.** The idempotency gate
will recover the held post forever, so TMP-23-0004/0005 can never be delivered.
Re-publishing needs new queue rows and new Task IDs.

### 0.3 The "outage" was 18% of today's holds, not 90% — VERIFIED

Posts created 2026-12-04 (Colombo), hold cause taken from `close_note`:

| Hold cause | Posts | Share of held |
|---|---|---|
| **MD-067 quality (other)** | **67** | 41% |
| `SEND_PERMIT` `BOT:*` scope | 38 | 23% |
| `SEND_PERMIT` `KIND:GENERAL` | 29 | 18% |
| MD-094 objectives | 26 | 16% |
| **PRIME GATE (MDI-20261025-03)** | **2** | 1% ← our two tasks |
| | **162 held** | of **179** created |

17 posts are **OPEN** today, so delivery is not dead. Reopening `KIND:GENERAL` would
release **29** posts — not 132 — and **would not release our two**, which are held by
a different gate and whose refs are spent anyway.

---

## 1. Existing PH Team workflow — VERIFIED

### 1.1 The write path

```
Central Task Queue tab (Google Sheet)
  → issue_task_ids.py --apply            (TMP-<team>-nnnn, never hand-typed)
  → Publish Requests tab row             (<date>:REQ:<TMP id>:1, PUBLISH_REQUESTED)
  → publish_request_worker.py            (polls 20 s; validation, publisher check,
                                          eligibility, Prime preflight)
  → staging_ai.fn_task_submit(...)       (the ONLY approved write API)
  → staging_ai.person_board_post         (post_id = the "BP" reference)
  → PERSON_SHEET_FEED  (every 5 min)     (fn_job_person_sheet_feed_mw → v2 / v3)
  → local_ai.ph_sheet_feed via dblink    (foreign server supabase_discord)
  → the employee's My Work sheet         (B4 =IMPORTDATA(B3&"&r=…"), Google-cached)
```

`fn_task_submit` signature, measured — **SECURITY DEFINER, owner `dbhub_mcp`**:

```
fn_task_submit(p_staff_id integer, p_text text, p_detail text, p_priority text,
               p_due_on date, p_value_gbp_week numeric, p_bot text,
               p_author_llm text, p_source_ref text, p_objective text,
               p_objective_how text)
```

### 1.2 Four gates, all BEFORE INSERT, all fail-closed

| # | Gate | Fires on | Pass condition (measured) |
|---|---|---|---|
| 1 | `fn_board_post_two_objectives` (MD-094) | `priority IN ('TASK','URGENT')` | `objective ∈ (OBJ-1, OBJ-2, BOTH)` **and** `length(btrim(objective_how)) ≥ 20`. `engine_config.two_objectives_gate = HOLD`. |
| 2 | `fn_person_board_content_gate` (MD-067) | all | `length(btrim(detail)) ≥ 80` (`quality_min_why_chars`); value **or** `NOT_MEASURED` wording; same text to `< 3` people/day; per-person cap `100000` (off). |
| 3 | `staging_ai.send_permit` | resolved `KIND:` / `BOT:` scope | row `state = 'OPEN'`. Missing row is fail-closed **only** for `KIND:` scopes. |
| 4 | **Prime listing-content gate (MDI-20261025-03)** | `KIND:LISTING_CONTENT` | content must originate in `listing_generator.channel_listing_content` with `claude_review_status = PASS`. |

**There is no release path for a held post.** The hold sets `closed_at` at insert.
A held task needs a new row and a new Task ID.

### 1.3 `send_permit` live state — VERIFIED 2026-12-04 11:32

7 `TASK_KIND` scopes (5 OPEN / 2 CLOSED); 158 `SENDER_JOB` scopes (127 / 31).

| Scope | State | Since | Note |
|---|---|---|---|
| `KIND:DESIGN` | OPEN | 11-19 13:16 | |
| `KIND:LEAD_RECIPIENT` | OPEN | 11-24 23:16 | only when `review_level = IS_LEAD` |
| `KIND:LISTING_CONTENT` | OPEN | 12-02 07:07 | but gate 4 applies |
| `KIND:PPC` | OPEN | 11-19 13:16 | |
| `KIND:PURCHASE` | OPEN | 11-24 23:26 | |
| **`KIND:GENERAL`** | **CLOSED** | **12-04 05:43** | `dbhub_mcp`, LPT-022-L1 |
| `KIND:SALES_PRICING` | CLOSED | 11-01 18:19 | **permanent** — "no owning team" |
| `BOT:PRIME` | CLOSED | 11-25 05:22 | LPT-092-N1, 9 days |
| `BOT:TECH` | CLOSED | 12-04 03:39 | LPT-092-N1 |

### 1.4 The `KIND:GENERAL` blocker, isolated — VERIFIED

`KIND:GENERAL` **is** listed in `engine_config.send_permit_own_tests_reopen_scopes`,
so it reopens when **its own** named tests pass, not on a global pass. Its
`reason` text ("reopens only on a full self-test PASS") is generic FailureCatch
wording and is misleading here.

Intersecting its 70 named tests with the failures of the latest self-test run
(`run_id 5036`):

```
general_tests       70
failing_overall     21
failing_in_general   1
the_blockers        LPT-022-L1 -> "SENT mirrors=0 | "
```

**One test of seventy is holding the scope.** LPT-022-L1 expects a reviewer mirror
(`mirrors=1`) and observed none. The review chain itself is intact; the mirror step
is what fails.

`task_door_selftest_log` last ran **12-04 05:40** (FAIL, 295/316). Earlier runs:
01:38, 03:39, 05:40 — roughly two-hourly, **not** the ~15 min I had recorded. **Nothing
has re-tested the gate in the six hours since.** So even a fix is not observable until
the next run.

- **BLOCKED — owner `dbhub_mcp` / Prime.** Per §4 of the brief, the
  `KIND:GENERAL` / LPT-022-L1 failure is an **external delivery blocker** until the
  database owner verifies recovery. I did not attempt a repair, and creating a mirror
  row to make a self-test pass would be manufacturing the evidence the test exists to
  find.

### 1.5 Queue schema as built — VERIFIED

`04_Build/collector/dm_queue.py`, 20 columns in three bands
(`INPUT` = human, `SYSTEM` = written back, `AUTO` = formula):

```
Task ID · BP Ref (Phase 2) · Assigned To · Publisher · Task Title · Instructions ·
Deliverable · Acceptance Criteria · Priority · Assignment Date · Deadline ·
Current Status · Created At · Sync Status · Required Fields · Missing ·
Objective · Objective How · Value £/week · Task Source · Authority Ref
```

- **NOT VERIFIED:** `staging_ai.ph_team18_task_ext` — the Route A 1:1 extension table
  that was to hold the extra requirement fields — **does not exist**
  (`to_regclass` → NULL). Route A was designed and never migrated. Any eBay field
  with nowhere to live today still has nowhere to live.

### 1.6 Publisher authority — VERIFIED

A publisher is authorised only when `staff_id` **and** both `approved_by` /
`approved_at` are set. Every committed `config/team*_pilot.json` sets
`approved_by: null`, so **the committed files authorise nobody**. Standing approval
lives only in the git-ignored overlay `~/.eod_secrets/<team>_publishers.json`, on the
one machine it was granted on; deleting that file withdraws it immediately.

---

## 2. Existing eBay Dashboard / EOD workflow — VERIFIED

Collector at `C:\Users\LED 222\ebay_eod_validation`, publishing into the one approved
workbook. Two scheduled jobs, both `Interactive` / `Limited`:

| Job | Trigger | Writes |
|---|---|---|
| `eBay_EOD_Baseline_1130` | daily **11:30** | snapshot + **immutable** `baseline_1130.json`, then morning tabs |
| `eBay_EOD_Validation_1745` | daily **17:55** | evening snapshot, reconciliation, all five writable tabs |

Today's 11:30 run: **60 tasks — 30 new today, 30 carried over**, `rc=0`.

Scope rule, corrected 2026-12-03: the Dashboard's *Today* view **is** the whole
result of `GET /lod/admin/tasks?workday=<date>`, carried-over work included. The old
filter (`carry_count == 0 AND original_workday == today`) reported 9 of 38 tasks.

Row order on all five task tabs is now **NEW TODAY → LATE ADDED → UNKNOWN → CARRIED
OVER**, id-ascending inside each group. Sorting by id alone had put October's backlog
on the first screen and today's 24 assignments on rows 35–58.

Six tabs: Daily Overview · Assigned Tasks · Activity & EOD · Task Reconciliation ·
Rules & Access (read-only) · Task Evidence Details.

- **VERIFIED:** `Final QA Decision` is blank on every row. No approved PASS/FAIL rule
  exists, and `COMPLETED` alone is not one.

---

## 3. Identity mapping, eBay Dashboard → canonical staff — VERIFIED (single-candidate)

All six eBay Dashboard assignees resolve in `staging_ai.v_staff_directory`, each to
**exactly one** row, all in department **`EBay`**.

Staff names are deliberately **not** recorded here: commit `75fadf4` of this repo
removed an employee name from a document, and the PH projects keep names only in
git-ignored config. The mapping is reproducible read-only with

```sql
SELECT staff_id, department, team FROM staging_ai.v_staff_directory
 WHERE name ILIKE '%<dashboard assignee name>%';
```

| canonical `staff_id` | dept / team | PERSON My Work sheet | `link_sent_at` |
|---|---|---|---|
| **349** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | **never sent** |
| **335** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | 2026-10-27 |
| **334** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | 2026-10-28 |
| **258** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | 2026-10-27 |
| **242** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | 2026-10-27 |
| **111** | EBay / Ebay | yes, `feed_key` + `sheet_id` set | **never sent** |

**The delivery rail already exists for the eBay team.** All six have a `PERSON`
`ph_sheet_link` row with a `feed_key` and a `sheet_id`, and they have received **129**
`person_board_post` rows between them (10 still open). No new infrastructure is needed
to reach them.

Two caveats that must not be glossed:

- This is a **name match with one candidate each**, not a three-source confirmation.
  The PH registries record this class as `NAME_EXACT` with
  `mapping_confirmed: false`. Treat it as **strong but unconfirmed** until checked
  against the eBay Dashboard's own assignee id.
- **Staff 349 and staff 111 have `link_sent_at = NULL`** — the sheet exists
  but its link was apparently never sent to them. Delivery to a sheet nobody has
  opened is not delivery.

`EBay` is a first-class department here: it appears in
`engine_config.eod_deadline_departments` and in `allowed_departments` for
`KIND:DESIGN`, `KIND:LISTING_CONTENT` and `KIND:PPC`.

---

## 4. LOD task id ↔ BP reference — NOT VERIFIED (no mapping exists)

The brief requires this mapping be defined and not conflated. Measured:

- **No `person_board_post` row carries an eBay Dashboard LOD task id.** 11 rows match
  `source_ref ~* '(lod|ebay)'`; every one is free text that merely mentions eBay
  (`ASK:PPC-20261123-EBAY-OWNERS`, `REG-20261120-EBAY-LEAD-153`, …). None is an LOD
  task reference.

So the two systems are today **completely unlinked**:

| | eBay Dashboard | PostgreSQL board |
|---|---|---|
| identifier | `lod_task.id` (1354, 1387, …) | `post_id` → "BP-nnnnnn" |
| assignee | `assignee_name` (text) | `staff_id` (canonical int) |
| deadline | `due_at` (`11:30Z` = 17:00 SL) | `due_on` (date only — **no time**) |
| state | `NOT_STARTED / IN_PROGRESS / COMPLETED / ON_HOLD / SKIPPED` | `closed_at` + `close_note` |

- **PROPOSED:** carry the LOD id in `fn_task_submit`'s `p_source_ref` as
  `EBAY-LOD-<workday>-<lod_task_id>`. It is the only field that is both
  caller-supplied and the idempotency key, so it makes the mapping queryable and
  makes a double-publish of the same LOD task impossible. **Not implemented.**
- Note `p_due_on` is a **date**, so a 17:50 clock deadline cannot be expressed in the
  board at all. Deadline-time compliance must stay on the eBay side.

---

## 5. Business times — one VERIFIED, one BLOCKED, one of mine is non-compliant

§6 of the brief says *"Do not hard-code business times. Retrieve approved values from
BLOS."* Measured against that:

**Updated 2026-12-04 — B4 is now CLOSED.** The requester approved a 17:55 *reporting
cutoff* in writing, and it is held in `config/ebay_pilot.json` with its own
`approved_by` / `approved_at` / `effective_from`, read through `collector.settings`.
The task deadline stays with the task. See §5.2.

| Value | Where it actually lives | State |
|---|---|---|
| EOD filing deadline **15:00 SL** | `engine_config.eod_deadline_sl` = `15:00`; `eod_time_task_cutoff` = `15:00`; department list includes `EBay` | **VERIFIED** — company rule (MD-064), external to this project |
| eBay **reporting cutoff 17:55** | `config/ebay_pilot.json` → `eod_reporting_cutoff` | **APPROVED** 2026-12-04, effective 2026-12-04 |
| eBay **task deadline** | each task's own `due_at` (= **17:00** SL for every task observed) | **VERIFIED** — preserved, not configured |
| eBay morning baseline **11:30** | `config/ebay_pilot.json` → `checkpoints` + scheduled task | VERIFIED as operated |

**There is no BLOS API.** The PH project records this plainly
(`team23_pilot.json._blos_note`: *"No BLOS API exists in this repository
(CONTRACT.md 1.1); the approved repository file is the store.
staging_ai.engine_config holds no key for 17:45."*). I searched `engine_config` for
any key matching `deadline|cutoff|checkpoint|ebay`: **no key holds an eBay task
deadline.** So §6's instruction cannot be satisfied as written — there is nothing to
retrieve from.

### 5.2 Resolved 2026-12-04 — the approved 17:55 reporting cutoff

The requester's written approval (*"APPROVED — Update eBay EOD Reporting Cutoff to
17:55"*) settled this, and it corrected my framing as well as my number: **17:55 is a
reporting cutoff, not a task deadline.** Implemented as:

| Req | What was done |
|---|---|
| 1 | `config/ebay_pilot.json` → `eod_reporting_cutoff.value = "17:55"` |
| 2 | `DEADLINE_LOCAL = time(17, 50)` **deleted** from `collector/reconcile.py` |
| 3 | `reconcile.deadline_for()` returns the task's own `due_at` — unmodified |
| 4 | two columns, two questions: `completed_by_deadline` (vs `due_at`) and `completed_by_checkpoint` (vs 17:55) |
| 5 | 15:00 recorded as `VERIFIED_EXTERNAL` with authority MD-064; this project does not judge against it |
| 6 | `approved_by` / `approved_at` / `effective_from` / `supersedes` all recorded |
| 7 | header `Submitted by 17:45?` → `Submitted by 17:55?`; 23 tests added/updated |
| 8 | scheduler **verified, not changed** — already daily 17:55, enabled, `Interactive`/`Limited` |
| 9 | snapshots untouched; sheet backed up to `snapshots/2026-12-04/sheet_backup/*.pre1755.*` |
| 10 | **248 tests pass** |

`collector/settings.py` is the only reader and it **refuses rather than defaults**: a
missing file, missing key, unparseable time, or a value whose `approved_by` is null
raises `ConfigError` and the job stops. That is the specific failure that let 17:50
reach production, so it is now a test.

The cutoff is anchored to **the workday being reported**, not to `now()`, so a rerun
of an old workday gives the original answer instead of moving the line to wherever the
clock happens to be.

Effect on the 2026-12-03 figures, recomputed read-only from the preserved snapshot:

```
task 1368  finished 17:39   deadline 17:00  -> LATE      cutoff 17:55 -> YES
workday scope: completed 10 | on time 9 | LATE 1
```

So task 1368 is **LATE against its deadline and inside the reporting cutoff** — both
true, and now reported as two separate facts. Under my unapproved 17:50 it had read
`ON_TIME`, which was wrong.

### 5.1 The superseded 17:50 — what went wrong (kept as the record)

Earlier today, on a verbal instruction ("task dead line is 17.50"), I put

```python
DEADLINE_LOCAL = time(17, 50)   # collector/reconcile.py
```

into the eBay collector and moved the evening trigger to 17:55. That is **a new
hard-coded business value in code**, which is exactly what **D7** forbids. I should
have put it in a config file carrying its own `approved_by` / `approved_at`, as every
PH team config does.

It also **conflicts with two written sources**:

- §6 of this brief says *"5:00 PM — task completion deadline where applicable."*
- Every eBay task's own `due_at` is `11:30Z` = **17:00 SL**.

The effect is not cosmetic. Under 17:00, task 1368 (finished 17:39) was **LATE**;
under 17:50 it is **ON TIME**. One task's verdict already flipped on an unapproved
number.

- **DONE 2026-12-04** — see §5.2. The value moved to `config/ebay_pilot.json` behind a
  validating loader, the 17:50 was deleted, and the deadline reverted to `due_at`.
- The PH system models this correctly and is worth copying: `reconciliation_checkpoint`
  separates **`time` (17:45, the business snapshot cutoff)** from **`run_at` (17:55,
  the scheduler trigger)**. The eBay side currently conflates the two.

---

## 6. Proposed eBay queue — field mapping (PROPOSED)

§2 lists 24 fields. Measured against the 20 built columns, **13 reuse an existing
column**, 5 need a new column, 6 are already covered elsewhere:

| Brief field | Existing column | Verdict |
|---|---|---|
| Task ID / temporary ID | `Task ID` | reuse |
| Work date | `Assignment Date` | reuse |
| Assigned employee | `Assigned To` | reuse |
| Task title | `Task Title` | reuse |
| Task description / work instructions | `Instructions` | reuse (one column, not two) |
| Priority | `Priority` | reuse (`P0`–`P3`) |
| Deadline | `Deadline` | reuse |
| Expected deliverable | `Deliverable` | reuse |
| Acceptance criteria | `Acceptance Criteria` | reuse |
| Publisher identity | `Publisher` | reuse |
| Sync status | `Sync Status` | reuse |
| PostgreSQL BP reference | `BP Ref (Phase 2)` | reuse |
| Task validation status | `Required Fields` + `Missing` | reuse |
| Publish request timestamp | `Publish Requests` tab (`Requested At`) | reuse — different tab |
| Error / rejection reason | `Publish Requests`.`Detail` | reuse — different tab |
| **Team** | — | **new** (or derive from publisher) |
| **Canonical staff ID** | — | **new** — do not store a name only |
| **eBay account** | — | **new** |
| **Marketplace** | — | **new** |
| **Listing IDs / SKUs** | — | **new** |
| **Supervisor approval** | — | **new** — distinct from `Publisher` |
| Task creator / task assigner | — | **PROPOSED: drop.** `Publisher` + `Authority Ref` already carry accountability; two more name columns invite the stale-dropdown fault. |
| Supporting evidence requirements | `Acceptance Criteria` | fold in |
| Final task delivery verification | — | **PROPOSED: not a queue column.** It is a measured outcome; it belongs in reconciliation (§7), or it becomes a hand-typed claim. |

Six new columns, and **five of them have nowhere to persist**, because
`ph_team18_task_ext` was never created (§1.5).

- **Blocker for Phase 3:** either apply the Route A migration (database-owner change)
  or accept queue-sheet-only storage, which would make those fields invisible to
  PostgreSQL and to the reconciliation in §7.

---

## 7. Reconciliation design (PROPOSED)

§7 asks for 11 reconciled figures. Only the first and the last three are derivable
today:

| Figure | Source | Derivable now? |
|---|---|---|
| Dashboard assignment count | `GET /lod/admin/tasks?workday=` | **yes** — 60 today |
| Employee completion count | task `state = COMPLETED` | **yes** |
| On-time vs late completions | `completed_at` vs deadline | **yes** — but see §5.1 |
| Missing evidence | `details_evening.json` | **yes** |
| Task Queue count | an eBay queue tab | **no — does not exist** |
| PostgreSQL submission count | `person_board_post` by `source_ref` | **no — no eBay rows** |
| My Work delivered count | `person_sheet_position` + feed CSV | rail exists, nothing to deliver |
| Pending / held deliveries | `closed_at`+`close_note` at insert | **yes, once publishing starts** |
| Duplicate tasks | `source_ref` uniqueness | **yes, if §4 is adopted** |
| Unmatched task IDs | the §4 mapping | **no — mapping undefined** |

Proof of delivery is **three hops**, and only the last is employee-visible:

1. `person_board_post` — `closed_at IS NULL` **and** `close_note` empty
2. `person_sheet_position` / the feed CSV (`GET` the sheet's own `B3` URL)
3. the sheet's own cells — Google caches `IMPORTDATA` ~1 h, so the column-B stamp is
   the proof of which build is on screen

- A `SYNCED` queue status and a real `post_id` prove **only** that `fn_task_submit`
  returned. Never report publishing as successful on a BP reference alone.
- `PERSON_SHEET_FEED` logging `status = OK` is **not** evidence a feed was pushed:
  its wrapper `fn_job_person_sheet_feed_mw` has an `EXCEPTION` handler, and an inner
  `dblink` failure has logged green before (open item 23).

---

## 8. Access and security matrix — VERIFIED

| Principal | Holds | Notably lacks |
|---|---|---|
| `mcp_dbhub` (this session) | SELECT across `staging_ai`; owns the feed functions | **no** `USAGE` on foreign server `supabase_discord`; **no** `pg_user_mappings` row |
| `dbhub_mcp` (**superuser**) | owns `send_permit`, `fn_task_submit`, the servers | — |
| `ops_admin` | the publishing role | no privilege on 4 `mcp_dbhub` tables; no dblink mapping |

- Only `dbhub_mcp` can reopen a `send_permit` scope or grant the foreign-server
  access. **Do not re-apply `SECURITY DEFINER` to `fn_job_person_sheet_feed_v3`
  alone** — the definer has no dblink mapping, so it builds a feed and silently fails
  to publish it. Applied and rolled back 2026-12-02 inside 14 minutes.
- Two of the four tables hold **employees' own answers**; granting them would be
  ambient standing access, which was rejected.

---

## 9. Blocker and dependency register

| # | Blocker | Owner | Effect |
|---|---|---|---|
| B1 | `KIND:GENERAL` CLOSED — LPT-022-L1 `SENT mirrors=0` | `dbhub_mcp` / Prime | 29 posts held today. **Correctly-classified eBay optimisation tasks cannot be delivered at all.** |
| B2 | `task_door_selftest_log` has not run since **05:40** (~2-hourly) | Prime | B1 cannot even be re-tested, let alone cleared |
| B3 | `ph_team18_task_ext` does not exist | database owner | 5 of 6 new eBay queue fields have nowhere to persist |
| ~~B4~~ | ~~No eBay deadline value in any approved store~~ | **CLOSED 2026-12-04** | 17:55 reporting cutoff approved in writing and held in `config/ebay_pilot.json`; task deadline preserved as `due_at`. There is still **no BLOS API** — the approved repository file is the store, as in the PH projects. |
| B5 | No LOD ↔ BP mapping defined | this project (design) + approval | reconciliation of queue vs board impossible |
| B6 | Identity mapping is single-candidate name match | requester to confirm | wrong-employee delivery risk |
| B7 | `link_sent_at` NULL for staff 349 and 111 | team lead | sheet exists, employee may never have seen it |
| B8 | No approved publisher for any team in committed config | management (Suman) | no eBay queue row could publish even if built |
| B9 | `BOT:PRIME` CLOSED 9 days (since 11-25) | Prime | separate from B1; 38 `BOT:*` holds today |
| B10 | No approved QA PASS/FAIL rule | management | QA columns stay blank, by design |

---

## 10. Developer Working Standard

| Req | State | Note |
|---|---|---|
| **D1** | **NOT MET** | No written user requirement with requester, sign-off, benefit, validation points and **one dated measurable binary rule**. The brief's §8 criterion is explicitly *proposed* and needs approval. |
| **D2** | **NOT MINE TO WRITE** | D2 requires the developer's **own words without LLM assistance**. I will not draft it. It must be written by the developer and is a precondition for Phase 2. |
| **D3** | **NOT MET** | No daily plan recorded before 08:30 SL today. |
| **D4** | **AT RISK** | Push to `ledsone-tech` by 15:00 SL. `C:\Users\LED 222\ebay_eod_validation` **is not a git repository**, so this document is not yet company-readable. |
| **D5** | partially met | All DB work this session was read-only and every query is reproducible from this document. No credential appears here. |
| **D7** | **breached, then CLOSED same day** | `DEADLINE_LOCAL = time(17, 50)` was a new hard-coded business value (§5.1). Removed on written approval; the cutoff now lives in `config/ebay_pilot.json` behind a loader that refuses unapproved values (§5.2). |
| S1–S7 | — | Requirement-first is not satisfiable while D1/D2 are open. Capability reuse is the basis of §6 (13 of 24 fields reuse existing columns). 230 regression tests pass on the eBay collector. |

---

## 11. What I recommend, in order

1. **Fix D4 first** — `git init` the eBay project and push, or move this document into
   `ledsone-tech/Apirame-EOD-Validation`. It is not company-readable where it sits.
2. ~~Settle B4/§5.1~~ — **done 2026-12-04**, see §5.2.
3. **Developer writes D2** in their own words. Phase 2 should not start before that.
4. **Escalate B1 + B2 together** to `dbhub_mcp` / Prime. One sentence:
   *`staging_ai.send_permit` `KIND:GENERAL` has been CLOSED since 04 Dec 05:43 on a
   single own-scope test, LPT-022-L1 (`expect ^(SENT|LEAD_REVIEW) mirrors=1`, got
   `SENT mirrors=0`); it is in `send_permit_own_tests_reopen_scopes`, so fixing that
   one mirror reopens the scope — but `task_door_selftest_log` has not run since 05:40,
   so nothing is re-testing it.* Also raise `BOT:PRIME`, closed since 25 Nov (B9).
5. **Confirm B6** — check the six staff ids against the eBay Dashboard's own assignee
   id before any publish. A name match is not an identity.
6. **Do not** re-publish TMP-23-0004/0005. Their refs are spent; they need new rows
   and new ids, and a classification that is not `[Listing content]`.

Phase 2 (architecture and approval) should not begin until D1, D2 and B4 are closed.
