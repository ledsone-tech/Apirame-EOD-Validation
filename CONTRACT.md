# CONTRACT.md — Yarl PH EOD Validation System

Version 1.30.0 · 2026-12-04 · repository `ledsone-tech/Apirame-EOD-Validation`

> **1.30.0** adds §1.30 and **supersedes the times in §1.2, §1.24 and
> §5.0a**: the PH all-teams evening EOD run moved to **17:15** on the
> requesting user's instruction, and because `load()` refuses a trigger
> earlier than its cutoff, the approved cutoff moved from 17:45 to 17:15
> with it rather than being bypassed with `--force`. Apirame approved
> 17:45 and is not recorded as approving 17:15.

> **1.14.0** adds §1.16 and **corrects two statements in §1.15**. v3
> delivery is **not broken**: `PERSON_SHEET_FEED` rebuilds both feeds
> **every 5 minutes** and already dispatches to v3, so the pipeline is
> eventually consistent rather than blocked — the "30 minutes" was a
> different Apps Script that only repairs an A4 formula. And a v3 sheet
> **is** verifiable: `B3` still holds the employee's feed URL, so
> `06_QA/verify_v3_delivery.py` reads feed and sheet and reports
> `DELIVERED` / `FEED_PUBLISHED` / `MISROUTED` on evidence, without
> writing. The SECURITY DEFINER migration is prepared with a rollback
> and **not applied**; it would buy immediacy, not correctness.
>
> **1.15.0** adds §1.17: that migration WAS then applied on the
> database owner's recorded approval, **failed a live rebuild**, and was
> rolled back the same session. SECURITY DEFINER forces the definer
> `mcp_dbhub`, which has no `dblink` user mapping on `supabase_discord`,
> so the push - the half a dry run never reaches - broke for every
> caller. Worse, `PERSON_SHEET_FEED` kept reporting `OK` throughout,
> because its wrapper swallows the error. Nothing from it is in force.
>
> **1.16.0** adds §1.18: ONE new column,
> `Assigned Task vs EOD Validation`, as column 21 of
> `Three-Source Task Detail`, for all five teams on the existing
> 09:00 run. The finding under it: the Daily Task Register **has no
> BP Ref field**, so exact-ref matching is impossible there and
> `MATCH` stays reachable only by a real ref. Nothing written to
> Google yet.
>
> **1.17.0** adds §1.19: the 09:00 task's action now runs through
> `run_all_teams_0900_hidden.vbs`, because on 2026-12-03 the run was
> **killed** at 09:04:36 with `0xC000013A` mid-way through team23/B and
> never reached phase A, so five teams' `EOD Summary` silently kept the
> previous block. It also records that the kill **masked a second,
> larger fault**: §1.18's new column 21 exists in code but not on the
> live tabs, so phase A now returns `REFUSED_HEADER_MISMATCH` and A2 is
> skipped for all five teams. The column migration is open item 28 and
> needs the Google go-ahead CLAUDE.md requires.

> **1.13.0** adds §1.15: **Renuha Team publishing is ARMED.** All three
> gates are open on the account owner's instruction, and
> `Team20_Publish_Request_Worker` runs `--live` and windowless. Three
> things are explicitly NOT claimed: no **named** management sign-off
> exists for any team (open item 20), **no task has been published** for
> team 20 so its end-to-end chain is unverified (21), and the v3 feed
> rebuild is `V3_FEED_NOT_BUILT` because `fn_job_person_sheet_feed_v3` is
> not SECURITY DEFINER and `ops_admin` has no rights on
> `mywork_feed_slot` (22). Open item 19 records a worker defect found and
> fixed here: `0xC000013A` from a visible console window.

> **1.12.0** adds §1.14: **`EOD Card Detail` is retired** and was deleted
> from all five workbooks with `EOD Summary archive 2026-12-02`, 9 tabs
> and 384 rows, at the requester's instruction and after they were told it
> was the only remaining copy. **This reverses §1.12's "nothing is lost"
> guarantee on purpose**, so §1.12 must be read with this section.
> `ph_dashboard.public.daily_task` is untouched and remains the full
> per-card record; every deleted row was also exported locally first. The
> read-back now FAILS if a retired tab reappears.

> **1.11.0** adds §1.13: **Renuha Team is PH team 20**, reporting
> integrated into the existing pipeline — one registry line, a
> configuration and a verification, no second engine. All 4 members
> resolve on `staffUserId` alone and the team has no unresolved member.
> It records the finding that **3 of its 4 members use the v3 one-screen
> My Work layout, whose sheets hold no formula at all**, so immediate
> Google Sheet delivery reaches one member of four and the blocker is
> reported rather than claimed (item 16). Team 20 joined the **one**
> approved 09:00 run — no scheduler was created or modified — and
> publishing stays off with an empty `publishers.entries` and no publish
> worker. Five teams on one trigger is recorded as a measured quota cost.

> **1.10.0** adds §1.12: `EOD Summary` is **employee-wise** — exactly one
> row per verified team member per work date, for all four PH teams. It
> approves no new business value, moves **no deadline** and changes **no
> scheduler**: `Timeliness` relabels the verdict the existing cutoff
> already produced. It records that the per-card layout moved whole to
> `EOD Card Detail` with 181 of 181 rows verified cell for cell before
> anything was cleared, that `PASS`/`FAIL` and `VERIFIED` evidence stay
> unreachable, that `Blocked` is 0 because the source has no such state,
> and that no separate 15:00 EOD job exists for any PH team. It also
> records a defect it surfaced: team 19's source registry is behind the
> live allocation by two members.

> **1.9.0** adds §1.11: `staff_id` is the canonical employee key,
> **verified against the schema before being relied on**, and now enforced
> by 19 mutation-verified tests. It approves no new business value and
> changes no production identity record. It records the eight live cases
> where a PH id is also a different person's `staff_id`, and the three
> places still keying on a PH id — two of them reported rather than
> changed, with the reason.

> **1.8.0** records the **one 09:00 scheduler for four teams** (§1.9,
> registered AND executed with `LAST TASK RESULT 0`) and the **BLOS
> finding** (§1.10). It approves the four-team scope and moves **no**
> approved time: 09:00 is the minute `daily_0900_validation` already
> carried. It also corrects §1.1 — BLOS *does* exist company-wide, but has
> no configuration endpoint, so **D7 is recorded as UNMET rather than
> satisfied from a committed file**.

> **1.7.0** adds §1.9, PH teams 19, 22 and 23 as **templates with a verified
> dry run and nothing live**. It approves three Task ID namespaces and the
> authority to RUN each team's reconciliation; it moves no Team 18 value,
> registers no scheduled job, and enables no live write. Team 20 is
> explicitly out of scope. It also records the identity gap that blocks four
> people, and that `config/teams.json` is stale for these teams.

> **1.6.0** records that `Team18_Daily_0900_Validation` is now **registered
> and executed** (§5.4), and that `Team18_Assignment_QA_0900` was retired into
> it (§5.3). It approves **no new value** and moves no approved time: the
> trigger minute is the already-approved `daily_0900_validation.run_at`
> (09:00, Apirame, 2026-11-26). It is a status correction — the previous text
> said "Registered? No / Executed? No", which is no longer true of the
> machine.

> **On the version number.** Two different 1.1.0s were published in parallel:
> the Team 18 one of 2026-11-25 (the 17:45 cutoff / 17:55 trigger split) and
> the Digital Marketing one of 2026-11-26 (the DM sources and output
> contract). 1.2.0 was the merge of both, published on each side
> independently and so colliding in its turn. **1.3.0** is that merge plus
> the two-scheduler decision of 2026-11-26 (§5.4). No earlier number
> describes what is in the repository now.
>
> **1.4.0** adds §1.7, the Digital Marketing Task ID namespace
> (`dm.task_id_prefix` = `TMP-DM-`, `MANUAL_ONLY`), approved by Apirame on
> 2026-11-27. It is a new `blos_keys` entry and a new value in force, so it
> takes a minor version; nothing in 1.3.0 is withdrawn or changed by it, and
> no Team 18 value moves.
>
> **1.5.0** adds §1.8, publishing identity per team. It approves no new
> value — it **removes** four hard-coded ones and records the rule that
> replaces them, after post 589157 was written under Team 18's namespace for
> a Digital Marketing employee. No Team 18 value moves.

The approved values, the approval records, and the gates that enforce them.
`SKILL.md` says how to work on this system; this file says what has been
**signed off** and what is still **refused**.

This repository now holds **two** EOD validation systems, in one working
directory and one repository by instruction: the PH side (Utharsika, Team 18),
which everything below governs, and the **DM side** (Digital Marketing,
Dilaksi pilot), which is `collector.dm_dashboard_eod` +
`automation/run_dm_eod_validation.py` and is governed by
`09_Documentation/DM_DASHBOARD_EOD_SOURCE.md`. They share the generic
infrastructure (`live_team18.LiveDb`, `google_credentials`) and share **no
configuration, credential, workbook or scheduled job**. Nothing in this file
approves anything on the DM side.

A value is in force here only when its approval fields are filled. Nothing in
this repository may hold a second opinion about a value recorded below.

---

## 1. Business-controlled times (D7)

| Key | Value | Approved by | Approved at | Enforced by |
|---|---|---|---|---|
| `timezone` | `Asia/Colombo` | inherited, pre-dates this file | — | `collector.checkpoints` |
| `assignment_checkpoint` | `09:00` | inherited, pre-dates this file | — | `collector.checkpoints` |
| `eod_checkpoint` | `15:00` | inherited, pre-dates this file | — | `collector.checkpoints` |
| `reconciliation_checkpoint.time` | **`17:15`** (business snapshot cutoff) | **the requesting user**, written instruction, recorded as the person authorising this operational change. Supersedes **Apirame**'s `17:45` of `2026-11-25T12:31:27+05:30`, which supersedes the account owner's `17:50`. Apirame was **not** asked about 17:15 and is not recorded as approving it | `2026-12-04` | `collector.checkpoints.cutoff_for('1745')` |
| `reconciliation_checkpoint.run_at` | **`17:15`** (scheduler trigger) | same approval record. The trigger could not move alone: `load()` refuses `run_at < time` and `run_three_source_checkpoint.py` refuses a 1745 checkpoint before its cutoff, so the cutoff moved with it (§1.30) | same | the installer's trigger; `load()` refuses `run_at < time` |

All five live in `config/team18_pilot.json`. `collector.checkpoints` is the
only reader; it validates every value and refuses to load rather than fall
back to a guess.

**Management sign-off is PENDING.** `management_signoff: "PENDING"` is recorded
in the same block: Suman has **not** signed this off, and nothing here
represents it as though they had. The operational gate (both `approved_by` and
`approved_at` non-blank) is satisfied by Apirame's approval; the organizational
sign-off is a separate, still-open item — §7.
`test_management_signoff_is_recorded_as_pending` fails if that field is quietly
turned into an approval.

### 1.1 Why the repository file and not BLOS

There is **no BLOS API in this repository**. The nearest configuration store
is `staging_ai.engine_config`, read read-only on 2026-11-25: 46 EOD-related
keys, and **none of them is 17:45, 17:50 or 17:55**. The nearest are
`eod_time_task_cutoff` 15:00 and `eod_time_approval_close` 16:00.

Adopting `engine_config` as the source of truth would need those keys added
plus a recorded approval, and it carries a standing objection: **a checkpoint
must not read its own cutoff from that database.** On 2026-11-20 the 09:00 run
was refused by it (`too many connections for role "ops_admin"`), and a cutoff
fetched from there would have been unavailable exactly when the run needed it.
The repository file is readable with no network at all.

So `engine_config` stays an observed cross-check in `extract.py`, which reports
`DISAGREES` when the database value differs from the approved one. Adopting it
is a separate, later dependency.

### 1.2 The cutoff and the trigger are two values — now both 17:15

They remain two different things, and conflating them is what made the earlier
17:50 compromise look necessary. **From 2026-12-04 they hold the same value,
17:15, and that is forced rather than careless** — see §1.30.

The history, because each value was approved by somebody:

| | cutoff | trigger | approved by | from |
|---|---|---|---|---|
| 2026-11-25 (am) | 17:50 | 17:50 | account owner | superseded same day |
| 2026-11-25 (pm) | **17:45** | **17:55** | Apirame | superseded 2026-12-04 |
| 2026-12-04 | **17:15** | **17:15** | the requesting user | current |

Why 17:55 was ever chosen: `Team18_Central_Queue_Publisher_1745` triggers at
17:45, both jobs read Google Sheets, and the quota counts **requests per minute
per user** (~60) — the contention that broke a 09:00 checkpoint on 2026-11-19
and a publish-worker pass on 2026-11-24. **The 17:45 publisher is unchanged
throughout, and still is.** 17:15 is clear of every other Sheets trigger on this
machine (17:25, 17:45, 17:55), though a five-team run *overlaps* 17:25 — §1.30.

A run reports `Snapshot Basis = RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT` for
any reading taken after its cutoff, and never claims to have observed the cutoff
minute it did not. `load()` refuses `run_at` **earlier** than `time`, because a
run cannot pin a snapshot to a time it has not reached; `run_at == time` is
allowed.

Guards: `test_the_trigger_avoids_the_publisher_minute` (now pins the trigger off
**17:25, 17:45 and 17:55**), `test_a_trigger_before_the_cutoff_is_refused`,
`test_run_at_may_equal_the_cutoff`, and
`test_the_live_repository_config_is_the_approved_1745`, which fails if either
value moves off 17:15 or if the approval record still credits Apirame with it.

The earlier 17:50 approval (account owner, `2026-11-25T11:02:04+05:30`) is
**superseded**, and is kept verbatim in `_approval_history` in
`config/team18_pilot.json` rather than deleted.

### 1.3 Withdrawing the approval

Clear either `approved_by` or `approved_at`. `cutoff_for('1745')` then raises,
the runner exits 2, and the installer refuses to register. No code change is
needed to withdraw, and partial approval is not approval:
`test_half_an_approval_is_no_approval` covers four such shapes.

### 1.4 Approver identity — open item

`approved_by` now carries a supplied personal name — **Apirame** — given to the
tool as the person authorizing this requested operational change, with the
actual timestamp at which it was given. `approval_role` records exactly what
that is: *requester of this operational change, recorded as the authorising
person at their own instruction*. It is not a claim of management sign-off, and
no approver identity was invented.

What is still owed: **Suman's (or another authorized approver's) management
sign-off**, held as `management_signoff: "PENDING"` — §7 item 3. The D1
requester identity is still to be confirmed on the Developer Dashboard, and no
D1 requester approval or D2 developer-authored objective is asserted anywhere in
this repository.

### 1.5 Digital Marketing — a second file, and the `blos_keys` list

Digital Marketing is a **department**, not a PH allocation team.
`ph_dashboard.ph_allocation_team` holds exactly five teams (18, 19, 20, 22, 23)
and none of them is DM, so DM has **no team id** and must never be given 18.
Its values live in `config/dm_pilot.json`, read by the same
`collector.checkpoints` through `collector.team_profile` key **`dm`**. Two
teams have two different 09:00, which is why `settings()` caches per team.

D7 asks for every business value to be a **`blos_keys`** entry. There is no
BLOS API in this repository (§1.1), so the table below is that list under the
names the keys would carry, with the approved repository file as the store
until a BLOS API exists. **A key's state is part of the key.** Nothing marked
PROPOSED is a management rule, and the code refuses rather than acting on one.

**BLOS integration status: NOT VERIFIED, because there is nothing to
integrate with.** Re-stated plainly on 2026-11-26 so the table below cannot be
read as more than it is:

| | |
|---|---|
| Does any DM runtime code call a BLOS API? | **No.** No module in `04_Build/collector/` or `automation/` opens an HTTP client against a BLOS endpoint, and no BLOS base URL, key or client exists in the repository or in the credential files it reads |
| What the `blos_keys` column below is | **the naming contract only** — the key each value *would* carry if a BLOS API existed, so that adopting one later is a change of store and not a change of meaning |
| Where the values actually come from | `config/dm_pilot.json`, read by `collector.checkpoints` through `collector.team_profile` key `dm`. A committed JSON file, and **a committed JSON file is not proof of BLOS compliance** |
| The nearest real configuration store | `staging_ai.engine_config` — an observed **cross-check** only (§1.1), never the source. A checkpoint must not need a database to learn its own cutoff |
| What VERIFIED means in the table | that the **value** was traced to a named authority (e.g. `dm.eod_checkpoint` = 15:00, authority MD-064, quoted verbatim by a live bot). It says nothing about BLOS, and the two must not be conflated |

So: listing a key below is **not** evidence that the runtime reads a BLOS API.
Nothing here does. Adopting one is a separate, later dependency with its own
approval.

| `blos_keys` | Value | State | Basis | Enforced by |
|---|---|---|---|---|
| `dm.timezone` | `Asia/Colombo` | inherited company standard | — | `collector.checkpoints` |
| `dm.dashboard_eod_checkpoint` | **`17:55`** | **APPROVED** | project owner, written instruction 2026-11-26. The minute the DM Dashboard EOD is READ at, because DM people file in the evening (17:49:11 SL on 24 Nov, 17:47:23 SL on 25 Nov) and MD-064's breach job runs at 15:55. **A reading time, never a submission deadline** - no DM Dashboard deadline is approved. `collector.checkpoints` refuses `cutoff_for('1755')` while `approved_by` or `approved_at` is blank, and the installer refuses to register the job | `checkpoints.cutoff_for('1755')`; `DM_Dashboard_EOD_1755` |
| `dm.eod_checkpoint` | **`15:00`** | **VERIFIED** | authority **MD-064**, quoted verbatim by a live bot in `person_board_post.detail`; the enforcing job raises URGENT posts against DM people, so it is a company rule and not a Team 18 setting | `checkpoints.cutoff_for('1500')`; published by `run_dm_eod_validation.eod_cutoff_label` |
| `dm.assignment_checkpoint` | `09:00` | APPROVED | project owner, written instruction 2026-11-23. **Contrary evidence is recorded, not hidden:** over the 21 days to 2026-11-23 DM task creation spread across the whole working day (peaks 07:00, 13:00, 15:00, 11:00, 19:00), so a 09:00 cutoff calls most DM tasks late arrivals. A late arrival is never an employee failure on that ground alone | `checkpoints.cutoff_for('0900')` |
| `dm.expected_assignment_schedule` | **absent** | **NOT_VERIFIABLE** | no source anywhere readable declares what any DM bot undertakes to deliver by 09:00 | `collector.dm_expectation` returns `NOT_VERIFIABLE` per employee; `Expected By 09:00` / `Missing At 09:00` read `NOT_VERIFIABLE`, never `0`, and **no employee is ever reported as missing an assignment** |
| `dm.windows.work_date_morning_cutoff` | `12:00` | PROPOSED | carried from Team 18; nothing in the DM evidence confirms or contradicts it | `collector.checkpoints` |
| `dm.windows.task_history_lookback_days` | `30` | PROPOSED | as above | `collector.checkpoints` |
| `dm.windows.recent_engine_output_lookback_days` | `7` | PROPOSED | as above | `collector.checkpoints` |
| `dm.feed_health.stale_minutes` | `90` | development default, **not an approved SLA** | — | `collector.feed_health` |
| `dm.event_cutoff_rule` | `B` | not approved | same development candidate as Team 18 | `collector.rules` |
| `dm.priority.levels` | `P0`–`P3` | PROPOSED, `approved_by` null | ordering is implemented and testable; production use is blocked | `collector.task_queue.resolve_publisher` |
| `dm.publishers.approved` | **Muguntha (24)**, **Dilaksi (51)** | **APPROVED**, and **not in this repository** | account owner, written instruction 2026-11-23 (Muguntha) and 2026-12-03 (Dilaksi). `config/dm_pilot.json` names four candidates and approves **none**; the approval is in `~/.eod_secrets/dm_publishers.json`, which the overlay loader may use to fill `approved_by` / `approved_at` / `session_emails` and nothing else. **Deleting that file withdraws publishing with no code change.** Identity evidence and the absent management sign-off for Dilaksi: `09_Documentation/DM_PUBLISHING_ACTIVATION.md` §3.1 | `collector.task_queue.resolve_publisher`; `authorised_publishers` |
| `dm.publishers.session_emails` | one Google account per approved publisher | **APPROVED**, same instructions, **not in this repository** | Being approved is not enough to press the sheet's Publish button: the Google account the click came from must be registered to the publisher the queue row names. CLAUDE.md forbids committing staff names, so the addresses are in the overlay only. An address **grants nothing** — `Publisher.authorised` does not read it — so it can only narrow an approval | `collector.task_queue.authorise_click`, checked before the worker writes anything |
| `dm.publish_worker.poll_seconds` | **`60`** | operational limit, set 2026-12-03 | **Not carried over from Team 18's 20s, deliberately.** The Sheets read quota counts requests per minute **per user across every automation on this PC**; on 2026-12-02 four workers at 20s held it at its ceiling and three DM checkpoint runs died on 429 before touching a tab. **The reason recorded on 2026-12-03 is now stale and the value is not.** It read "60s costs nothing visible: the measured render for `BP-589157` was 10m53s". Immediate delivery landed the same day, measured at **12.6s** for the same employee, so the poll is now the LARGEST remaining delay rather than an invisible one. The value stays at 60 because the quota ceiling that caused the 12-02 outage has not moved; lowering it is an operator's call against that risk, not a code change | `publish_request_worker.MIN_INTERVAL` floor 15s; the installer's per-team default; the registered action `--interval 60` |
| `dm.mywork.sources_file` | `config/dm_mywork_sources.json`, **15 of the 16 roster** | operational, verified live 2026-12-03 | Which My Work sheet belongs to which staff id, for the post-publish hard refresh. Per team: `_MyWorkSheets` read Team 18's registry whatever team it served, and no DM employee is in that file, so immediate delivery was impossible for all sixteen while appearing configured. **Staff 24 (the lead) has no row**, so a task assigned to him still waits for the scheduled feed. The file is git-ignored — it holds live spreadsheet ids | `delivery_worker.WorkerConfig.sources_path`; `team_profile.TeamProfile.sources_file`; `test_dm_immediate_delivery.py` |
| `dm.mywork.feed_version` | **v2 for all 16** | observed, `engine_config.mywork_v3_staff_ids` 2026-12-03 | Why DM is not blocked by the v3 gap. `fn_job_person_sheet_feed_v2` is **SECURITY DEFINER** owned by `dbhub_mcp`, so `ops_admin` may call it without the underlying table grants; `..._v3` is **not**, and `ops_admin` lacks privileges on four `mcp_dbhub` tables it needs. Move a DM employee to v3 and their immediate delivery stops | `sync_queue_to_board.PostgresBoardWriter.feed_version`; `test_dm_immediate_delivery.py::test_no_dm_employee_is_on_the_v3_layout` |
| `dm.task_classification.*` | two creators | PROPOSED | classification is by `created_by`, a **source field**, never by task wording; anything unnamed is WORK and is counted | `collector.dm_sources` |
| `dm.task_id_prefix` | **`TMP-DM-`**, `MANUAL_ONLY` | **APPROVED** | **Apirame**, `2026-11-27T11:51:46+05:30`, on the request "Option B: department-based Task IDs". `management_signoff` held PENDING. Replaces the never-issued `DM-TSK-`. §1.7 is the whole record, including why a namespace is a `blos_keys` entry here when the 23 column headings are deliberately not | `collector.task_id_namespace` (the only reader); `publish_profile.DM.task_id_prefix`; `issue_task_ids.py --team dm`; refused while `state` is PROPOSED or either approval field is blank |

| `department_eod.hidden_departments` | **`graphic-designing`** | **PROPOSED**, `approved_by` and `approved_at` blank | Which department tabs the dashboard does not offer, because the team has not started. Found by the D7 audit of `feature/eod-dashboard-uiux` as `visible=False` written into `contracts.py` - a switch in code, which D7 refuses. The store is `DEPARTMENT_EOD_HIDDEN_DEPARTMENTS`; the registry's `visible` flags are now only its documented default, so starting a department is a settings change rather than a deploy. **The value is not approved:** nobody has signed off that Graphic Designing should be hidden, only said its team has not started yet. It is listed so the hiding is visible and reversible, not so it reads as a management rule. An unknown slug raises rather than being skipped, because a typo in a name meant to hide a department would otherwise leave it on display | `contracts.hidden_departments` (the only reader); `access.visible_departments`; `test_sidebar_navigation.py` |

**Deliberately not `blos_keys`**, so the list is not padded with things that
only look like settings: `connect_timeout`, the `submission_times` sample
limit, `HEADER_ROW` / `FIRST_DATA_ROW`, the 23 approved column headings, the
tab names `15-00 EOD Validation` / `Source Health`, and the
`closed_at - created_at < 1s` test for a same-instant close. These are network
timeouts, sheet layout, a published naming contract, and a mechanical
comparison — see §2. Converting them would change semantics to satisfy a
checklist, which §9 of `SKILL.md` forbids.

The D7 audit of `feature/eod-dashboard-uiux` (2026-12-11) adds three to
that list, with its reasons: `Department.sheet_group` (which registry
group holds a department's workbook — wiring, the same class as
`source_department`, and the ids it points at are outside the repo),
`dashboard.nav.ROLE_LABELS` (how a scope kind is spelled to a reader; the
role-to-scope mapping itself is `access.ROLE_SCOPE` and is unaffected),
and `app.css`'s colour tokens and spacing (design constants, measured
against WCAG's 4.5 threshold, which is a standard and not a business
value). What it did NOT clear: `views.MIN_REFRESH_SECONDS = 90` and
`contracts.source_staff_ids` — both pre-date the branch, both are
unlisted here, and §9 of this file is where they belong.

### 1.6 The DM 15:00 trigger problem — PROPOSED; two preview jobs installed

**A run at exactly 15:00 cannot see a DM Dashboard EOD.** Measured: the
pilot employee's report was filed at **17:47:23 SL on 2026-11-25** and
**17:49:11 SL on 2026-11-24**. MD-064's own breach job runs at **15:55**,
not 15:00. So a 15:00 checkpoint reports `NOT_SUBMITTED` for a report that
arrives two and a half hours later — truthfully, but uselessly.

**15:00 stays the cutoff.** It is VERIFIED (MD-064) and it is the deadline
the My Work figures are measured against. The problem is the *trigger*, not
the cutoff, and the two must not be conflated: `SNAPSHOT_TABS` exists
because rebuilding `15-00 EOD Validation` later from later data produces a
number that looks like a checkpoint reading and is not one.

Simply triggering the 15:00 run later is therefore **refused**: the My Work
side would be read at 18:00 and a 16:30 sheet edit would walk into the 15:00
snapshot — the same trap that let a task created at 09:11 into a morning
snapshot on the Team 18 workbook.

**The proposal, needing approval before anything is installed:**

| | |
|---|---|
| `DM_Assignment_QA_0900` | 09:00 SL. Unchanged. |
| `DM_EOD_Validation_1500` | 15:00 SL trigger, 15:00 cutoff. Writes all 23 columns. The nine DM Dashboard ones will usually read `NOT_SUBMITTED`, which is accurate at 15:00. |
| `DM_Dashboard_EOD_Sweep_<time>` | **New, unapproved.** A later trigger that fills **only the nine DM Dashboard columns** of the existing 15:00 row for the same work date. It must never touch the twenty-three My Work columns, so the 15:00 pinning survives intact. |

That narrow exception to the snapshot rule — nine columns, same work date,
append nothing — is the part that needs a decision. The alternative is to
accept `NOT_SUBMITTED` on every DM row and read the submission from the
`Source Health` row instead.

**No execution time for a LIVE run is approved. Two PREVIEW jobs are
installed** — corrected 2026-11-26. This paragraph read "no DM job is
installed" and that was wrong. `Get-ScheduledTask` on 2026-11-26 returns:

| Task | Trigger | Arguments | Principal | Last run |
|---|---|---|---|---|
| `DM_Assignment_QA_0900` | Mon–Fri 09:00 SL | `run_dm_checkpoint.py --checkpoint 0900 --preview` | `LED 222` / `Interactive` / `Limited` | 2026-11-26 09:00:30, **result 0** |
| `DM_EOD_Validation_1500` | Mon–Fri 15:00 SL | `run_dm_checkpoint.py --checkpoint 1500 --preview` | same | **never run** (`267011`) |

**Neither publishes anything**, and that is the part the approval gate is
about. Their registered arguments carry **no `--live`**;
`automation/install_dm_checkpoint_tasks.ps1` states this in its own header and
calls it belt-and-braces, because `live_reporting_enabled` in the
out-of-repository credential file would still have to permit a write even if
someone added the flag to a task action. What remains unapproved, and
therefore uninstalled, is a job that **writes**.

Two things follow that are not in the installed jobs' favour. The runner
writes **no log file** and the installer adds no redirect, so
`LastTaskResult` is the only trace a scheduled DM run leaves anywhere — Team
18 has `%LOCALAPPDATA%\team18_live_checkpoint.log` and DM has nothing
equivalent. And a preview job reads the sixteen My Work sheets and the task
database on a Mon–Fri schedule with nobody watching the result, which is
read-only and harmless but is also not evidence of anything.

**One D7 breach found and fixed, 2026-11-25.**
`automation/run_dm_eod_validation.py` published the `Cutoff At` column as the
literal string `15:00 (VERIFIED, MD-064)`, and
`automation/write_dm_eod_row.py` repeated it in the row-2 banner. Moving the
approved deadline in `config/dm_pilot.json` would have left both printing
15:00 beside figures measured against the new time. Both now derive it:
`eod_cutoff_label()` reads the minute through `collector.checkpoints` and the
state and authority from that file's own `_checkpoint_verification`, and the
banner is handed the payload's own cell so one tab cannot carry two deadlines.
Five tests cover it, including a source scan that fails on any
`"HH:MM"` literal on an executable line of the runner.

---

### 1.7 Digital Marketing Task ID namespace — `TMP-DM-NNNN`. APPROVED

**Status: APPROVED by Apirame at `2026-11-27T11:51:46+05:30`**, on the request
of the same day ("Option B: department-based Task IDs").
`management_signoff` is held **PENDING** — an operational approval is not a
management sign-off and neither is written as the other. Suman has not signed
this off.

This block was written and put up for approval **before the code**, so the
approval was given against a stated rule rather than against a diff. Two things
below were decided at approval and are recorded as decisions, not proposals:
the issuing mode (`MANUAL_ONLY`) and the replacement of `DM-TSK-`.

#### The key

| | |
|---|---|
| `blos_keys` key | `dm.task_id_prefix` |
| Type | object: `value` (string prefix), `issuing` (`AUTOMATIC` \| `MANUAL_ONLY`), `state` (`INHERITED` \| `APPROVED` \| `PROPOSED`), `approved_by`, `approved_at`, `management_signoff` |
| Value | **`TMP-DM-`**, giving `TMP-DM-0001`, `TMP-DM-0002`, … (four digits, zero-padded, as Team 18's `TMP-18-0001`) |
| Allowed values | any `TMP-<TOKEN>-` where `<TOKEN>` is digits, or letters and digits starting with a letter. Never a token another team already holds, and never a prefix of another team's — `task_id_namespace.assert_isolated()` refuses both |
| Owner | **Apirame** |
| Effective date | **2026-11-27** |
| Store | `config/dm_pilot.json` → `task_id_prefix`, read by `collector.task_id_namespace` and by nothing else. Not BLOS: there is no BLOS API in this repository (§1.1, §1.5) |
| Failure fallback | **none, by design.** An unapproved or malformed namespace raises; `issue_task_ids.py --team dm` exits 2 and `publish_profile.DM.task_id_prefix` refuses. It must never fall back to `TMP-18-`, which is the exact failure this change exists to prevent |
| Replaces | `DM-TSK-` |
| Team 18's counterpart | `TMP-18-` / `AUTOMATIC`, `state: INHERITED` in `config/team18_pilot.json`. INHERITED and not APPROVED because it is the value the live pipeline **already** uses — `TMP-18-0007` became `BP-337896` — so it carries no approval record to quote, and a date invented for it would be a backdated one |

#### Why `DM-TSK-` is being replaced rather than kept

`DM-TSK-` is declared in three places (`dm_queue.TASK_ID_PREFIX`,
`publish_profile.DM.task_id_prefix`, the generated
`09_Documentation/dm_checkpoint_config.gs`) and **no code path has ever issued
one.** Verified 2026-11-27 by reading every writer:

- `automation/issue_task_ids.py` takes `TEAM_ID` from
  `task_queue.load_pilot_config()` — which with no argument reads
  `config/team18_pilot.json` — and `--team-id` is typed `int`. The only id it
  can format is `task_identity.format_temp_ref(<int>, n)` = `TMP-<int>-NNNN`.
  **Pointed at the DM workbook today it would stamp Team 18 ids on DM rows**;
  `config/dm_pilot.json` has `team_id: null`, so the only other outcome is a
  crash. That is the defect item 3 of the request names.
- `task_identity._TMP` is `^\s*TMP-(\d+)-(\d{4,})\s*$`. It matches neither
  `DM-TSK-0001` nor `TMP-DM-0001`, so `is_temp_ref` rejects both and
  `is_any_ref` reports them `MISSING_BP_REF`.
- The DM Apps Script validator carries the **Team 18** `taskIdPattern` verbatim:
  `generate_dm_apps_script.py`'s substitution table rewrites `TMP-18-` → `DM-TSK-`,
  and the pattern string contains `TMP-` without the `18`, so no substitution
  occurs. DM's own declared prefix is therefore invalid to DM's own validator.

So no live id, no sheet cell and no `person_board_post.source_ref` has to be
migrated. The DM live queue tab holds `BOT-BP-<id>` mirror rows only, which
this change does not touch (see below). One namespace shape for both teams,
differing only in the team key, also removes the three-way disagreement above
instead of adding a fourth spelling to it.

#### Why a namespace is a `blos_keys` entry here when column headings are not

§1.5 names "a published naming contract" among the things **deliberately not**
`blos_keys`, and the 23 column headings are the worked example. The distinction
being drawn, so that this entry is not read as the padding SKILL.md §9 forbids:

- a column heading is **layout** — one spelling, shared by every team, changed
  only by changing the published output contract;
- a Task ID prefix is **per-team configuration whose value was chosen by the
  requester**, out of named alternatives, and it is load-bearing in
  `person_board_post.source_ref`. Changing it must not require a code change,
  and an unapproved value must not be usable. That is what a `blos_keys` entry
  buys, and it is why the literal moves out of `dm_queue.py` into
  `config/dm_pilot.json`.

#### The conflict this change creates, and how it was decided

`automation/issue_task_ids.py` implements P1 and its header said it plainly: "A
lead types a task into the queue. They must **not** type its Task ID." The
request asked for **manual** `TMP-DM-NNNN` ids. These are not the same rule, and
the second weakens the first: a hand-typed id can be a duplicate, can skip a
sequence, and carries no record of when it was issued.

Two options were put up. **`MANUAL_ONLY` was chosen** at approval, on
2026-11-27: *the issuer never writes a Digital Marketing cell.* The alternative —
accept a manual id but still fill an empty cell automatically — was declined.

So, in force for Digital Marketing:

1. A row whose Task ID cell is empty is **not** filled in by anything. It comes
   back `ID_MANUAL_REQUIRED`, is named in the run output, and the run exits
   **3** — this repository's "a queue row is owed an action". **The lead types
   the next unused id.** The `Task ID` column therefore moved from the
   `AUTOMATIC` band to `YOU FILL IN`, and its header note now says to type one:
   a grey "Generated. Do not type here" over the one cell she must type in would
   be the sheet lying about itself.
2. A row carrying a **well-formed** `TMP-DM-NNNN` unique on the tab is **kept,
   never rewritten** — already `ID_KEPT` behaviour, and it holds identically for
   a hand-typed id, because the planner cannot tell the two apart and must not
   acquire a way to.
3. A Task ID that is **malformed** (`TMP-DM-1`, `TMP-DM-00A1`, `DM-TSK-0001`) is
   **reported `MISSING_BP_REF` and left exactly as typed.** Never overwritten,
   never normalised in place: a cell a human typed is not the tool's to discard.
   Case and surrounding whitespace are *tolerated on the way in* — `tmp-dm-0001`
   off a spreadsheet cell is the same id as `TMP-DM-0001`, as the BP path has
   always treated a cell — so those are not malformed. What never happens is
   writing the canonical spelling back.
4. A Task ID **duplicated** on the tab is reported `DUPLICATE_BP_REF`, including
   when the two rows spell it differently. On an `AUTOMATIC` queue it also
   blocks issuing for the whole tab, because issuing into an ambiguous tab could
   attach a second task to a reference that already means another one.
5. A `TMP-18-NNNN` on the DM tab, or a `TMP-DM-NNNN` on the Team 18 tab, is
   `FOREIGN_TEAM_REF`: reported, never used, never overwritten, and it does
   **not** advance the other tab's sequence. The two queues are separate
   sequences.

**What this costs, stated plainly.** `MANUAL_ONLY` is the weaker option. On a
manual queue a skipped sequence, a reused id or a missing id is a human error
this system **reports** rather than prevents, and the report is only read when
somebody runs the pass or opens the validator. That is the accepted trade.

**One consequence not implemented, and it is a real gap.** The Apps Script
validator writes cell backgrounds and notes in the twelve mandatory columns
only; `qvAssertWritable_` throws on anything else, which is what has kept it
away from `Task ID`, `BP Ref` and `Sync Status`. So a malformed manual id is
reported in the dialog and the sidebar (`qvTaskIdNote_`) but the offending cell
is **not highlighted where it was typed.** Widening that guard is a change to a
deliberate protection and was not made as part of this request. Decide it
separately.

#### What this change does NOT touch

| | |
|---|---|
| Team 18 | `TMP-18-NNNN`, `TEAM18-QUEUE-`, the four registered jobs, and every production task id are unchanged. Enforced by `test_publish_profile.py` and `test_cross_team_isolation.py`, which fail on drift |
| `BOT-BP-*` mirror rows | unchanged. `task_identity.IMPORTED_PREFIX` keeps rejecting them, which is one of the three guards that stop a read-only mirror becoming a second task. They raise `MISSING_BP_REF` on every issuer run **by design** (SKILL.md §11) |
| `BP Ref (Phase 2)` | stays **empty** until `fn_task_submit` returns a real `post_id`. No Task ID change ever writes it, and a BP Ref is never derived from a Task ID |
| Publishing | still authorises nobody for DM. `config/dm_pilot.json` approves no publisher and `task_queue.resolve_publisher` refuses. A Task ID namespace is not a permission to publish |
| `source_ref` | still `DM-QUEUE-<Task ID>`, so a DM submission would become `DM-QUEUE-TMP-DM-0001`. The `DM-QUEUE-` / `TEAM18-QUEUE-` split is what keeps the two teams apart in `person_board_post`, and it is unchanged |

#### The gate: withdrawal is a data change, not a code change

`config/dm_pilot.json` carries:

```
"task_id_prefix": {
  "value": "TMP-DM-",
  "issuing": "MANUAL_ONLY",
  "state": "APPROVED",
  "approved_by": "Apirame",
  "approved_at": "2026-11-27T11:51:46+05:30",
  "management_signoff": "PENDING"
}
```

`collector.task_id_namespace` refuses — raises, never defaults — when `state` is
`PROPOSED`, when `state` is `APPROVED` and either approval field is blank, when
`issuing` is not one of the two modes, or when `value` is not a `TMP-<token>-`
that `task_identity` can read back. **Clearing `approved_by` or `approved_at`
withdraws the approval with no code change**, and then
`issue_task_ids.py --team dm` exits 2 with one line, `publish_profile.DM`
refuses, and both generators refuse to emit an Apps Script config. Same shape
§1 uses for the 17:45 cutoff.

Which issuing mode a team is in comes from that team's **configuration file, not
the command line**, so a run cannot opt into writing cells on a queue whose
owner decided they would be typed by hand.

#### Implemented by

| | |
|---|---|
| The namespace, and the only reader of it | `04_Build/collector/task_id_namespace.py` (new) |
| The id shape | `task_identity._TMP`, generalised from `TMP-(\d+)-` to a team **token**: digits, or letters and digits starting with a letter. One pattern reads both teams, built once from `_TOKEN_BODY`, so a cross-team id is a finding rather than an unreadable cell |
| Issuing, and the refusal to write | `automation/issue_task_ids.py` — `--team <key>`, two guards on the write path |
| The prefix, no longer a literal | `publish_profile.PublishProfile.task_id_prefix` (a property), `dm_queue.task_id_prefix()`, `dm_queue.help_text_for()` |
| The Request ID shape | `publish_requests._REQ_RE`, now built from `task_identity.TEMP_REF_BODY` |
| Apps Script | `taskIdPattern` regenerated in both validators; `taskIdPrefix` / `taskIdIssuing` added to both generated checkpoint configs; `qvTaskIdNote_` judges the cell and reports without writing it |
| Tests | `06_QA/tests/test_task_id_namespace.py` (35 cases) plus the three that pinned the old literals. Suite **2610 passed, 5 skipped** on 2026-11-27 |

#### Still owed — the Developer Standard records, which are NOT drafted here

| | What is missing |
|---|---|
| **D1 pass/fail rule** | **ONE** binary pass/fail rule carrying **a number and a date**, written by the **requesting user** in their own words on the Developer Dashboard task — plus objective, validation point, benefit, what success looks like, named requester and named sign-off person. A list of acceptance items is not one binary rule, and a rule drafted by the developer or by an LLM is a false compliance record, so none is offered here. The facts it must name are in this sub-section |
| **D2** | to be written by the developer in their own words, with **no LLM**, naming the existing tool being extended (`automation/issue_task_ids.py`), the code tool, its `CONTRACT.md` and its `SKILL.md` |
| `management_signoff` | PENDING. Suman has not signed this off |
| S3 | this change is **~418 non-test code lines across 19 files**, against S3's 400-line guideline. Over by a margin, and it splits cleanly in two if that matters: the namespace module plus the identity generalisation, then the issuer plus the Apps Script |
| Open decision | whether to widen `QV_WRITABLE_HEADERS` so a malformed manual id is highlighted in the cell it was typed in (see above). Not done |

---

### 1.8 Publishing identity is per team, and there is no default — ENFORCED

**Incident, 2026-11-27.** Digital Marketing task `TMP-DM-0001` was published
for Dilaksi (staff 51) at 13:48:08 SL and saved as **post 589157** with:

| Field | Recorded | Should have been |
|---|---|---|
| `source_ref` | `TEAM18-QUEUE-TMP-DM-0001` | `DM-QUEUE-TMP-DM-0001` |
| `owner_bot` | `TEAM18_QUEUE` | `DM_QUEUE` |
| `created_by` | `TEAM18_QUEUE via fn_task_submit` | `DM_QUEUE via fn_task_submit` |

Verified read-only against `order_management_copy.staging_ai.person_board_post`
on 2026-11-27 at 14:33 SL. The post was closed at 14:17:01 SL,
`REJECTED BY LEAD (staff 24): Reason OK`.

**No new value is approved by this section.** `publish_profile.DM` already
held `DM-QUEUE-` and `DM_QUEUE`, and `publish_profile.TEAM18` already held
`TEAM18-QUEUE-` and `TEAM18_QUEUE`. What is recorded here is the **removal**
of three hard-coded business values and the rule that replaces them.

#### The rule in force

1. **A task's publishing identity is three facts, and they must agree.** The
   `source_ref` prefix names the team; `owner_bot` must be that team's bot;
   the assignee must be on that team's roster. `publish_profile.assert_identity`
   checks all three **before** `board.submit`, in a dry run and a live run
   alike. Any disagreement is a refusal, never a submission.
2. **There is no default bot and no default prefix.** `task_delivery.Submission`
   has no `bot` default; a draft without one is a blocking `OWNER_BOT`
   finding. `team_profile.key_for_config` raises on a pilot path no team owns.
   A pilot path of `None` is Team 18 **explicitly**, because
   `config/team18_pilot.json` is the default file.
3. **The duplicate check follows the task id, not the prefix.** Before every
   submission the lookup asks for the row's own `source_ref` **and** the same
   trailing id under every other configured namespace
   (`queue_reconcile.sibling_source_refs`). Correcting a prefix must not
   resubmit the task the old prefix already created.

#### Removed hard-coded business values (D7)

| Was | Where | Now |
|---|---|---|
| `"TEAM18_QUEUE"` | `sync_queue_to_board.GoogleQueueReader.rows()` | `publish_profile.get_profile(self.team_key).bot` |
| `"TEAM18_QUEUE"` | `task_delivery.Submission.bot` default, and `preflight`'s `or "TEAM18_QUEUE"` | no default; absent is a blocking finding |
| `qr.source_ref_for(temp_ref)` with no team | `GoogleQueueReader.rows()`, `queue_reconcile.reconcile` | `team=` is passed in both |
| `"DM-QUEUE-"` | `dm_queue.QUEUE_REF_PREFIX`, spelled a second time | read from `publish_profile.DM` |
| `"TEAM18-QUEUE-"` | `import_assigned_tasks_to_queue.task_source` | every configured team's prefix |

#### Team 18 is untouched, and that is asserted

`TEAM18-QUEUE-`, `TEAM18_QUEUE`, the two job names
`Team18_Central_Queue_Publisher_1745` / `_0830`, the `--status` banner and
`source_ref_for` called with **no** team argument all return exactly what they
returned before. `06_QA/tests/test_cross_team_publish_identity.py` tests 3,
3a, 3b and 9d fail if any of that drifts.

#### Enforced by

`04_Build/collector/publish_profile.py` (`assert_identity`,
`profile_for_source_ref`), `04_Build/collector/team_profile.py`
(`key_for_config`), `04_Build/collector/queue_reconcile.py`
(`sibling_source_refs`, `reconcile(team=…)`),
`04_Build/collector/task_delivery.py`, `automation/sync_queue_to_board.py`,
`automation/run_queue_publisher.py`,
`automation/import_assigned_tasks_to_queue.py`. Tests:
`06_QA/tests/test_cross_team_publish_identity.py` (36 cases).

#### Still owed — the Developer Standard records, which are NOT drafted here

| | What is missing |
|---|---|
| **D1 pass/fail rule** | **ONE** binary pass/fail rule with **a number and a date**, in the **requesting user's** own words on the Developer Dashboard task. The facts it must name: every new DM submission carries `owner_bot = DM_QUEUE` and `source_ref = DM-QUEUE-<Task ID>`; zero posts in the `TEAM18-QUEUE-` namespace carry a `TMP-DM-` id after this date; zero duplicate posts for `TMP-DM-0001`. A drafted rule would be a false compliance record, so none is offered |
| **D2** | the developer's own words, **no LLM**, naming the existing tool extended (`automation/run_queue_publisher.py` + `automation/sync_queue_to_board.py`), the code tool, its `CONTRACT.md` and its `SKILL.md` |
| `management_signoff` | PENDING |
| **BP-589157 remediation** | §7 holds it as an open item. **Not authorised, not performed** |

---

### 1.9 PH teams 19, 22 and 23 — TEMPLATES ONLY, dry-run verified

Added 2026-11-30 on Apirame's written instruction. **Team 20 (Renuha) was
in the original brief and then taken out of scope by the requester the same
day; it has no profile, no config and no workbook pointer, and
`test_renuha_team20_is_absent_because_the_requester_excluded_it` fails if one
is added.** An empty Renuha workbook exists in Drive from the earlier pass
and is **not** wired to anything.

| | Thuwaraga | Jubista | Jasmini |
|---|---|---|---|
| PH team | 19 | 22 | 23 |
| profile key | `team19` | `team22` | `team23` |
| run-key prefix | `TEAM19` | `TEAM22` | `TEAM23` |
| live allocation members | 6 | 3 | 6 |
| **identities the bridge resolves** | **3 of 6** | **3 of 3** | **5 of 6** |
| live writes | **false** | **false** | **false** |
| scheduled job | **none registered** | **none registered** | **none registered** |

**What was delivered is a template plus a green dry run — not an operational
validation.** Each workbook is a native Drive copy of the Utharsika master
with all 22 `Archive <tab> <date>` tabs deleted and all 17 data regions
cleared, audited to zero Team 18 names and zero `BP-` references. A copied
spreadsheet is not evidence that anything validates.

`three_source_enabled` is **false** in every new team's credential file, so
every run is a dry run until a human flips it.
`test_live_writes_are_off_for_every_new_team` fails if one is flipped without
that record being updated.

#### The `blos_keys` for the new teams

| `blos_keys` | Value | State | Basis |
|---|---|---|---|
| `team19/22/23.eod_checkpoint` | `15:00` | **VERIFIED** | **MD-064**, a company rule, not a Team 18 setting — it transfers on its own authority |
| `team19/22/23.assignment_checkpoint` | `09:00` | **INHERITED_FROM_TEAM18_NOT_INDEPENDENTLY_VERIFIED** | no arrival-time study was done for any of these teams. A starting value, not a measured one |
| `team19/22/23.reconciliation_checkpoint.time` | `17:15` (was `17:45`) | APPROVED by the requesting user 2026-12-04, superseding Apirame 2026-11-30; **value state still INHERITED** | the approval is to RUN; the figure itself is Team 18's and is **not** justified by any team-19/22/23 submission-time measurement. Measure it before treating a late filing as a breach |
| `team19/22/23.reconciliation_checkpoint.run_at` | `17:15` (was `17:55`) | recorded, **no PER-TEAM trigger registered** — these teams run inside `Team18_All_Teams_EOD_1755` | declaring a per-team job is not installing one |
| `team19/22/23.task_id_prefix` | `TMP-19-` / `TMP-22-` / `TMP-23-` | **APPROVED**, `MANUAL_ONLY` | Apirame, 2026-11-30. `MANUAL_ONLY` writes no cell. Exists so no team can be handed Team 18's `TMP-18-` by a default — the BP-589157 failure |
| `team19/22/23.publishers` | **empty** | **none approved** | no row of these teams' queues can reach the database |

`management_signoff` is **PENDING** on every one of these. The requester's
instruction authorises the work; it is not a management sign-off where policy
requires one.

#### Completed 2026-11-30 (second pass): all 17 tabs, and a scheduler installer

The audit's blocker 1 is **closed in code**. Four runners were hard-bound to
Team 18 and are now `--team` aware, which takes the new teams from **7 of 17
operational tabs to 17 of 17**:

| Runner | Unblocks |
|---|---|
| `run_live_checkpoint.py` | 09-00 Assignment QA, Today's Assignments, Employee Task Updates, Escalation History, Daily Archive Index, Late Arrival Reconciliation, **archive creation** |
| `write_eod_to_1500_tab.py` | 15-00 EOD Validation |
| `build_sheet_links_tab.py` | `<Team>` Sheet Links |
| `refresh_central_queue.py` | Queue Archive, Central Task Queue refresh |

Team 18 remains the default in every one of them, and its run-key shape
(`<date>:<checkpoint>:T18`) is unchanged and asserted — 15 `Daily Archive
Index` rows already carry it.

**Three defects were fixed in `refresh_central_queue.py` alone**, all of
which would have misrouted a new team: the master workbook id was a
**literal in committed source** (against `CLAUDE.md`), `staff_names()` read
the stale `config/teams.json`, and the SQL excluded
`source_ref NOT ILIKE 'TEAM18-QUEUE-%'` — a filter that **inverted** for
every team but one, so team 23's refresh would have excluded Team 18's
publications and re-imported its own.

**An operational constraint was measured, not assumed.** Three teams run
back to back raised `APIError 429`: the Sheets quota is **per minute per
user** (~60 reads) and one checkpoint makes ~50. **Teams must not share a
trigger minute.** `automation/run_daily_0900_validation_team.cmd` runs one
team's B→A→A2 sequence, and
`automation/install_team_0900_validation_task.ps1` refuses to register two
teams in one minute. Free minutes measured on this host: **09:05, 09:10,
09:15** (09:00 is Team 18's).

**No new scheduled job is registered.** The installer's approval gate
refuses all three teams, because **no `daily_0900_validation` block exists
in any new team's config** — no morning schedule has been approved for
them. That refusal is the correct state, and it is the single remaining
step before activation.

#### One 09:00 scheduler for four teams — REGISTERED and EXECUTED

Changed 2026-11-30 (second instruction the same day): the requester asked
for the **existing** `Team18_Daily_0900_Validation` to process all four
teams rather than three more jobs being registered. The staggered
09:05/09:10/09:15 design was prepared earlier that day and **never
registered**; `install_team_0900_validation_task.ps1` stays in the tree for
the single-team case and is not used by this run.

| | |
|---|---|
| Task | `Team18_Daily_0900_Validation` — **the same task, not a new one** |
| Trigger | **09:00 Asia/Colombo, Mon–Fri — UNCHANGED** |
| Action | `automation/run_all_teams_0900.cmd` → `run_all_teams_0900.py --live` |
| Was | `automation/run_daily_0900_validation.cmd` — **kept unchanged as the rollback target** |
| Pre-change export | `~/.eod_secrets/Team18_Daily_0900_Validation.backup_2026-11-30_premultiteam.xml`, taken **before** the change |
| Principal / settings | Interactive / LeastPrivilege, `IgnoreNew`, `StartWhenAvailable`, 2 retries 10 min apart, 1-hour limit — all **carried over verbatim** |
| Teams | `team18`, `team19`, `team22`, `team23`, in that order, from `config/ph_morning_run.json` |
| **Registered?** | **Yes — 2026-11-30.** Exactly **one** enabled task triggers at 09:00; the three staggered per-team jobs are confirmed **not registered** |
| **Executed?** | **Yes — `LAST TASK RESULT 0`**, started through Task Scheduler. All four teams PASS. Log `%LOCALAPPDATA%\ph_all_teams_0900.log`, summary `…_summary.log` |

**Team 18 is unchanged by the switch:** 39 tabs, and all 8 work dates
(2026-11-17 → 11-27) still on `15-00 EOD Validation`, verified by read-back
after the scheduled run.

##### Snapshot-first, and the limitation it does not remove

A single 09:00 trigger **cannot** read four teams' sources at 09:00:00.
Measured 2026-11-30: one team's B→A→A2 is **61–65 s**, of which **B — the
assignment snapshot — is 33–35 s**. Team-by-team would read the fourth
team's sources about **4.5 minutes** after the cutoff.

So phase 1 runs **every team's B**, then phase 2 runs every team's A and
A2. A is a *retrospective* reading of a closed previous working day and
loses nothing by waiting; B cannot be moved without changing what it
means. Measured result: **all four snapshots inside 68 seconds**.

**The drift is reduced, not eliminated, and nothing relabels a later read
as a 09:00 snapshot.** Each team's real read time is taken from its **own
run ledger**, not from the orchestrator's clock, and a late reading already
labels itself `LATE VERIFICATION: read N min AFTER the 09:00 cutoff`. Tasks
created between 09:00 and a later team's read land on `Late Arrival
Reconciliation`, never folded into the snapshot.

##### Quota pacing, retries and failure isolation

The Sheets quota is counted **per minute per user** (~60 reads) and one B
makes ~50. Three teams back to back raised `APIError 429`. So phases are
paced **22 s** apart (`pacing.min_seconds_between_team_phases`), with
**bounded** exponential backoff — 20 s, 40 s, cap 180 s, 3 attempts — on
**429 and 5xx only**. A rejected password is never retried.

**One team's failure does not stop the others.** Every phase result is
captured and the run continues; the process exit code is the **worst**
outcome seen, so `Last Run Result` is never a false `0` and never the
reason a later team was skipped. `A2` is skipped when `A` fails, because a
block built from a failed read would be a confident wrong row.

##### `ph_morning_run.json` is NOT BLOS compliance

| `blos_keys` | Value | State | Basis |
|---|---|---|---|
| `ph.morning_run.run_at` | `09:00` | **APPROVED (unchanged)** | the same minute `daily_0900_validation` already carried (Apirame, 2026-11-26). Extending the run's **scope** from one team to four does not move the approved time |
| `ph.morning_run.teams` | 18, 19, 22, 23 | **APPROVED**, `management_signoff` PENDING | Apirame, written instruction 2026-11-30 |
| `ph.morning_run.pacing.*` | 22 s / 3 / 20 s / 180 s | **OPERATIONAL**, not a business rule | measured Sheets behaviour, not a management value |

**`_blos_state` is `NOT_BLOS_BACKED`, deliberately.** BLOS was inspected on
2026-11-30 — see §1.10. It is a real, live service, but its entire API is
three **listing-price** endpoints with **no configuration or key-value
endpoint**, so a business value cannot be retrieved from it at all. D7 is
**UNMET** for this value and is recorded as unmet. `staging_ai.engine_config`
(652 real company keys) is **not** presented as a substitute: using it would
need an approved exception that does not exist.

#### The identity gap, which is the real blocker

`collector.identity_bridge` resolves on `ph_staff_user_id` **alone** — no name
fallback — so a person with no `staging_ai.ph_holder_staff_map` row is reported
UNRESOLVED and excluded from every report. Five people are in that state:

| Team | Person | `staff_user_id` | Why |
|---|---|---|---|
| 19 | **Thuwaraga (the lead)** | 229 | no bridge row |
| 19 | Paul Roshan | 123 | no bridge row |
| 19 | Mathumathy | 271 | no bridge row |
| 23 | Neethira Bens | 273 | no bridge row; not in `config/teams.json` at all |

**`config/teams.json` is stale and must not be used for these teams.**
Captured 2026-11-09, it records Thuwaraga's `staff_user_id` as 122 when the
live allocation says 229, and Paul Roshan's as 49 when it says 123 — and 122
is a Team 18 **staff_id**, so following it crosses teams. The registries were
rebuilt from `ph_allocation_employee` instead. Each
`config/team<N>_mywork_sources.json` states its own gap in
`unresolved_members`, and
`test_unresolved_members_are_recorded_not_dropped` fails if a team is made to
look fully covered.

Every bridge row in this database still has `confirmed_by NULL`, so **no
mapping here is management-confirmed**; `mapping_confirmed` is `false` on
every row and a test enforces it.

#### 1.9a Their Apps Script — SOURCE GENERATED, NOTHING DEPLOYED

Added 2026-11-30. `automation/generate_team_apps_script.py` derives four
`.gs` files per team from the Team 18 source by a declared substitution
table, the same pattern as `generate_dm_apps_script.py`. Twelve files
exist in `09_Documentation/`: `team<N>_checkpoint_config.gs`,
`team<N>_queue_validation.gs`, `team<N>_queue_request.gs`,
`team<N>_queue_validation_menu.gs`.

**Not deployed. No trigger installed. No OAuth scope authorised.** The
installation runbook is `09_Documentation/TEAM_APPS_SCRIPT_INSTALL.md`;
the audit is `09_Documentation/APPS_SCRIPT_AUDIT_2026-11-30.md`.

Four rules this must not break, each held by a test in
`06_QA/tests/test_team_apps_script.py`:

- **The 09:00 and 15:00 checkpoints are NOT ported.** `team18_0900_checkpoint.gs`
  and `team18_1500_eod.gs` are the only files carrying
  `ScriptApp.newTrigger`, and the live checkpoint is the Python engine. An
  Apps Script copy would be a second scheduled run against the same run
  key. `team18_queue_publish.gs` and `team18_sheet_setup.gs` are not
  ported either; the generator prints the reason for each.
- **No generated file can reach another workbook.** `SpreadsheetApp.getActive()`
  only; no `openById`, no spreadsheet id, no credential. `openById` appears
  in exactly one candidate file, and that file is not ported.
- **The config accessor is team-tokenised** — `TEAM19_CHECKPOINT_CONFIG_`
  and so on. All three teams' validators declare the same 70 globals,
  which is correct for separate bound projects and fatal in one; a
  cross-pasted file leaves its accessor undefined and the Task ID prefix
  blank rather than resolving another team's settings.
- **Publishing stays shut, and fails closed.** `collector.publish_profile`
  holds `team18` and `dm` only and **refuses** an unknown team —
  `get_profile("team19")` raises `PublishProfileError`, with no Team 18
  fallback. With `publishers.entries` empty in all three pilot configs, a
  request row these scripts append cannot become a submission. Registering
  a profile is a separate, authorised act.

**One staff name is committed and propagates.** `team18_queue_validation.gs`
names Team 18's lead in its header, against the CLAUDE.md rule; the DM
generator's substitution table does not reach it, so
`dm_queue_validation.gs` carries it too. Substituted for a role word for
teams 19/22/23 and held by a test. **Open for DM** — one line in
`generate_dm_apps_script.py`.

#### 1.9b Task ID issuing and publishing readiness — BUILT, NOT ACTIVATED

Added 2026-11-30.

**The defect that prompted it**, measured on the real engine:

```
existing TMP-19-0001, TMP-19-0002  ->  plan_id_issue gives 0003   correct
existing TMP-19-0001               ->  plan_id_issue gives 0002   REUSED
```

`plan_id_issue` took the next id from the highest on the **tab**. A tab is
a view, and a view that loses a row loses the fact that the number was
used. `collector.task_id_sequence` is the fact that survives the row: a
per-team high-water mark that only ever increases.

| Property | How |
|---|---|
| never reused | the mark is monotonic; re-seeding is refused |
| never duplicated under concurrency | allocation under an exclusive lock |
| manual and automatic are ONE sequence | `observe()` raises the mark to a typed id, so a manual `TMP-19-0010` makes the next automatic id `0011` |
| seeded from reality | refuses to allocate until seeded from the max in **both** the sheet and `staging_ai.person_board_post` |
| crash-safe | the id is reserved durably *before* the cell is written; a lost id is a gap, and a gap is the truth |

**Not in PostgreSQL, deliberately.** CLAUDE.md is read-only against every
database; a sequence table is a write to a source system, needing a
migration and an approval that do not exist. The store is a local file
outside the repo (ids are not committable). Seeding *reads* the database.

**Team 18 is not affected and must not be.** It is absent from
`STORE_TEAMS`, `sequence_allocator` returns `None` for it, and it keeps
taking the next id from the tab. Two tests assert this.

**Dual mode** `MANUAL_OR_AUTOMATIC` exists in `task_id_namespace`: a typed
id is kept, an empty cell is filled, both from one mark. **No team is in
it.** Teams 19/22/23 are `MANUAL_ONLY`, so the planner returns no
writable decision and the store is never touched.

**Publishing is wired and fail-closed.** `publish_profile` now has
entries for all three (`TEAM19-QUEUE-` etc., distinct bot, log and
heartbeat per team). **A profile grants nothing** — `resolve_publisher`
refuses every identity because `publishers.entries` is `[]`.
`publish_request_worker.py --team team19 --status` reports the blockers
instead of the traceback it used to raise.

**Four independent approvals gate real publishing**, and doing three
changes nothing:

| # | Gate | State |
|---|---|---|
| 1 | a confirmed identity for the publisher | **team 19: SETTLED.** The requester confirmed in writing 2026-11-30 that the lead's canonical `staff_id` is **135** (current `ph_staff_user_id` 229, previous 122). Recorded in `IDENTITY_APPROVAL_REQUEST_2026-11-30.md` Case 1. Teams 22/23 remain candidates (110, 139) with `confirmed_by NULL` |
| 2 | `approved_by` + `approved_at` on a publisher entry | `publishers.entries` is `[]` for all three |
| 3 | `management_signoff` on the namespace | `PENDING` for all three; Suman has signed none |
| 4 | `issuing: MANUAL_OR_AUTOMATIC` | all three are `MANUAL_ONLY` |

The exact configuration to paste once 1 and 2 hold is
`config/team_publishers.PREPARED.example.json`. It authorises nobody:
every entry has `staff_id: null` and the number in `candidate_staff_id`,
which `resolve_publisher` reports and refuses — *a name match does not
authorise publishing* (B-07).

**The publisher policy is LEAD-PUBLISHES-FOR-MEMBERS**, decided by the
requester 2026-11-30: on teams 19/22/23 the lead publishes tasks for any
member of their own team, a member does not publish, and cross-team is
refused. That is the existing approved-publisher model, so
`resolve_publisher` is unchanged.

**What was added is the gate that model lacked.**
`run_queue_publisher.publisher_check` authorises the name in the
`Publisher` **column** — a cell anyone with sheet access can edit, so on
a team queue it alone would let a member publish as the lead.
`collector.publisher_identity` answers the other half: *is the person who
clicked the one that name belongs to*, using the Google session email
Apps Script writes into `Requested By`. Both must pass. The `Publisher`
cell is only cross-checked and a disagreement is refused. An empty
session email is a refusal, never a default. **Team 18 skips this gate**
and is unchanged.

The email → `staff_id` registry is `collector.publisher_registry`,
reading `~/.eod_secrets/team_publisher_identities.json` — outside the
repo, because a work email contains a staff name (CLAUDE.md line 24).
No database table can supply it: `ph_holder_staff_map` and
`v_person_links` have no email column, and `website_staff_sheet` has one
but holds 7 rows and none of these teams' people.

**Team 19's lead now resolves**: her email → `staff_id` 135, confirmed.
Her publish click is still refused, with
`NOT_AN_APPROVED_PUBLISHER_FOR_THIS_TEAM`, because
`publishers.entries` is `[]`. That is the gate working, not a defect.

---

### 1.10 BLOS — it exists, and it cannot serve D7

Investigated 2026-11-30 on the requester's instruction to inspect the
company's **actual** BLOS service rather than restate §1.1.

**§1.1's "no BLOS API exists" was wrong about the company and right only
about this repository.** BLOS is a real, live service at
`blos.vercel.app`, with a login (`POST /api/auth/login`) and a session
cookie.

**But it has no configuration store, so no business value can be read from
it.** Its entire API surface, from a credential-free network capture of
**111 requests** recorded in
`Common_Product_Page_Hub/05_Web_App/05_Validation/blos_api_discovery_2026-09-08.md`:

| Endpoint | Returns |
|---|---|
| `GET /api/listing-channel-price` | per-SKU price and cost inputs |
| `GET /api/account-ppc` | per-category PPC percentages |
| `GET /api/ebay-uk/category-fvf` | one category's final value fee |

No GraphQL, no POST, no websocket, and **no `config`, `settings`, `keys`
or key-value endpoint of any kind**. BLOS is a *listing-price* system.
There is no endpoint that could serve `eod_checkpoint = 15:00` or a trigger
minute.

**Therefore D7's "business values must come from approved BLOS API keys" is
not implementable — blocked on CAPABILITY, not on access.** Owner: whoever
owns BLOS would have to add a configuration capability. Until then every
`blos_keys` entry in this file is a **naming contract only** (§1.5), and no
file in this repository may be presented as BLOS compliance.

**The nearest real configuration store is `staging_ai.engine_config`** —
652 company keys, genuinely holding `eod_time_task_cutoff = 15:00`,
`mywork_eod_collect_cron = 30 9 * * 1-5` and `mywork_eod_cron_timezone =
UTC`. It holds **no** key for 09:05, 09:10, 09:15 or any per-team morning
checkpoint. Adopting it as the store instead of BLOS would be a sensible
proposal and an **approved exception is required**; one does not exist, and
§1.9 does not claim one.

**Security finding, for the BLOS owner, not a blocker here.** The same
discovery records that BLOS listing data — product costs, fee structure and
live selling prices for 2,730 rows — is readable **unauthenticated** by
anyone who knows the URL. Raised, not acted on.

> Credential hygiene: BLOS was **not** authenticated against during this
> work. An attempt to read `BLOS_USERNAME` / `BLOS_PASSWORD` from a `.env`
> and sign in was correctly refused by the environment's own guardrail, and
> the existing capture was used instead. No BLOS credential was read,
> printed or stored.

---

### 1.11 `staff_id` is the canonical employee key — VERIFIED, then ENFORCED

Required 2026-11-30: employee attribution, reconciliation, deduplication
and employee-wise results key on a verified `staff_id`;
`ph_staff_user_id` is a PH-Dashboard **source reference**, resolved to
`staff_id` when needed and **never equated with it**.

#### `staff_id` was verified before anything was built on it

The requirement said not to *assume* uniqueness. It holds:

| Check | Result |
|---|---|
| Constraint behind `v_staff_directory` | **`PRIMARY KEY (staff_id)` on `staging_ai.staff_directory_cache`** — a view cannot carry one, so the guarantee comes from the table |
| `staff_id` as PK/unique elsewhere | **30+ `staging_ai` tables** |
| `v_staff_directory` in practice | 112 rows, **112 distinct** `staff_id`, 0 nulls |
| `ph_holder_staff_map` | 24 rows, **1:1 — no fan-in, no fan-out** |
| The 24th row | `staff_id NULL`, `match_basis = NOT_MATCHED` — already the IDENTITY_UNRESOLVED shape |

#### Why the rule is not theoretical: eight live collisions

**Eight PH ids are also a *different real person's* `staff_id`:**

| PH id | is | but that number as a `staff_id` is |
|---|---|---|
| 122 | Thuwaraga | **Abinayaa — Team 18** |
| 163 | Prasath | Tharsika (Jaf) |
| 79 | Tharsika (Jaf) | Theepana |
| 88 | Jubista | Rajiv |
| 90 | Renuha | Sonya |
| 94 | Abinayaa | Mithusha |
| 77 | Dilani | Matheesan |
| 234 | Akanila | Thanusha |

Conflating the two numbers misattributes **eight people today**, one of
them across into Team 18. This is why `config/teams.json` was dangerous
and why the registries were rebuilt from `ph_allocation_employee`.

#### The architecture already complied; it is now enforced

`collector.identity_bridge` was reviewed and found correct:
`Identity.staff_id` is the key and is `None` when unresolved;
`by_staff_id()` **raises** on a collision rather than letting one
person's work land under another's row; `unresolved()` never drops
anyone; `assert_no_naive_join()` exists for exactly this hazard; and
**`Identity` carries no team field**, so an id cannot imply membership
(requirement 8). `MAP_SQL` joins on `ph_staff_user_id` **alone**.

`06_QA/tests/test_staff_id_canonical.py` (19 tests) turns each of those
from true into *enforced*. Mutation-verified: disabling the collision
guard, and adding a real name fallback to `build()`, each failed the
matching test; both reverted and the module confirmed byte-identical.

The guarantee stated plainly: **a PH id change cannot change an
employee's identity.** Thuwaraga's PH id moving 122 → 229 still resolves
to `staff_id` 135, and does not create a second employee.

#### Still NOT compliant — reported, not quietly changed

| Where | What | Why it was not changed here |
|---|---|---|
| `automation/publish_to_sheets.py` | keys the My Work links file by `staff_user_id` | It is the five-team publisher, **not** in the 09:00 path. Re-keying it to `staff_id` means migrating the git-ignored links file too. Changing an untested publisher to satisfy a rule it cannot currently break would risk more than it fixes |
| `config/teams.json` + `collector.team_config` | store `staff_user_id` as the member identity | Already measured **stale** (§1.9): Thuwaraga recorded as 122, which is Abinayaa's `staff_id`. The EOD path no longer reads it; the registries do. It should be corrected or deprecated for identity, which is its own change |
| `04_Build/collector/three_source_report.py` | writes `staff_user_id` into a report column | **Compliant.** A PH id as a visible *reference* is what requirement 4 permits; it is not the row key — the row keys are `Staff ID` and `Summary Key = <date>:<staff_id>` |

**No production identity record was modified.** The two bridge
corrections remain the database owner's to apply (§1.9,
`IDENTITY_APPROVAL_REQUEST_2026-11-30.md`), and a test fails loudly if a
mapping appears for Mathumathy or Neethira Bens without that approval.

---

### 1.12 `EOD Summary` is employee-wise — ONE row per employee per work date

Required 2026-12-02 by the requester, for **all four PH teams** (18, 19,
22, 23): the tab must show exactly one row per verified team member per
work date, however many EOD work cards that member filed.

#### What it replaced, and why it was not an edit

The tab carried **one row per PH Dashboard work card** (§1.9 layout,
approved 2026-12-01). An employee filing four cards occupied four rows,
so Jasmini Team's six people produced **16 rows for 2026-12-01** and
"did each of my people file?" needed scrolling and arithmetic. Measured
on the live tabs before the change: team18 40 rows, team19 65, team22 24,
team23 52 — **181 card rows across three work dates**.

The two shapes cannot share a tab (19 card columns against 24 employee
columns), so this is a migration, run by
`automation/migrate_eod_summary_to_employee_wise.py`.

#### Nothing was lost, and that was verified before anything was cleared

Every card row was copied **twice** by `duplicate_sheet` (whole
worksheet: values, formats, widths, frozen panes, conditional rules) and
each copy compared **cell for cell** against what was read, before the
live tab was touched:

| Tab | What it is |
|---|---|
| `EOD Card Detail` | the **live** per-card tab, the 19 columns unchanged, still filled every run |
| `EOD Summary archive 2026-12-02` | a dated, frozen record, kept as well as the live copy |

181 of 181 rows verified. The live tab is cleared **last** and only on a
clean comparison; a failed verification leaves it untouched.

#### The three tabs, and one source

| Tab | Grain | Key |
|---|---|---|
| `EOD Summary` | one employee per work date | `Employee Key` = `<work date>:<canonical staff id>` |
| `EOD Card Detail` | one PH Dashboard work card | `Card Key` = `<work date>:<staff id>:<register row id>` |
| `EOD Dashboard KPIs` | one work date | `KPI Key` = `<work date>:<team>` |

All three are built from **one** collection in `build_blocks`, and the
sweep-back for late-arriving cards re-reads all three together — sweeping
the summary alone would leave them describing different days.

Every KPI counter is summed **from the `EOD Summary` rows themselves**,
not recomputed from the source: a counter derived from a second pass can
disagree with the table printed beside it, and then neither can be
trusted.

#### What it still refuses to conclude (§4.4 unchanged)

| Column | Reachable values | Why not the rest |
|---|---|---|
| `Validation Result` | `REVIEW`, `NOT VERIFIED` | **`PASS` and `FAIL` are unreachable.** No scoring policy is approved and the requirement forbids introducing one. No branch produces either, no conditional format colours either, and a test asserts it over every input combination |
| `Evidence Verification` | `PARTIAL`, `NOT VERIFIED` | **`VERIFIED` is unreachable today.** A proof URL is PROVIDED, never verified: nothing in this repository fetches one, and `daily_task.review` is empty on all 4,960 rows. The branch is real so it answers the day an inspector exists |
| `Blocked` | the source's own status word | **0 for every employee, truthfully.** `daily_task.status` holds only `Done` (4,947) and `In Progress` (13) over every row ever stored, and `blocker` is empty on all 4,960. A non-empty blocker or a review comment is **not** a blocked task |
| `EOD Submission Status` | `SUBMITTED`, `NOT SUBMITTED`, `NOT VERIFIED` | An unreadable register, an unresolved identity and a cutoff that has not passed are all `NOT VERIFIED`. Reporting any of them as `NOT SUBMITTED` is the worst thing this tab can do to an employee |

`NOT VERIFIED` is **grey, never red**, in every column. A system state
must not be presented as an employee failure.

#### No deadline and no scheduler was changed

`Timeliness` relabels the verdict `eod_previous_day.classify_timeliness`
already produced against the cutoff `collector.checkpoints` already
approved. `eod_employee_summary` holds **no time value of its own**
(D7). The one 09:00 job (§5.4) is untouched and was re-verified against
the new code: B/A/A2 PASS, and phase B found its run key already spent,
so today's 09:00 snapshot was not restamped.

**There is no separate 15:00 EOD validation job for any PH team.**
Verified 2026-12-02 from the Windows task store: `Team18_EOD_Validation_1500`
is **Disabled**, `Team18_EOD_Reconciliation` is **Disabled**, and the only
enabled 15:00 job is `DM_EOD_Validation_1500` — Digital Marketing, a
different department in a different repository
(`C:\Users\LED 222\dm-eod-d1`), with its own roster source and MD-064
escalation publishing. It is a live dependency and **must not be
disabled**.

#### A defect this surfaced, and fixed

Team 19's `EOD Summary` correctly showed **6** rows while its git-ignored
source registry listed **4** of that team's 6 live
`ph_allocation_employee` members. Two people who file work every day —
`staff 135` and `staff 134` — were being reported **without their names**.

`ph_allocation_employee.name` is now carried on `identity_bridge.Identity`
as `alloc_name` and used as the name fallback, so a registry falling
behind the allocation cannot cost an employee their name. It is a
**display value only**: resolution still goes through `staffUserId`
alone, and a name is never matched on. The registry remains the preferred
spelling and is **still owed those two entries** (§7).

#### Acceptance, read back from Google 2026-12-02

Rows per work date equal the live `ph_allocation_employee` membership for
every team, each employee exactly once, every KPI reconciling with the
rows above it:

| Team | Allocation | Rows per date | Card rows kept | Read-back |
|---|---|---|---|---|
| team18 Utharsika | 5 | **5** | 40 | PASS |
| team19 Thuwaraga | 6 | **6** | 65 | PASS |
| team22 Jubista | 3 | **3** | 24 | PASS |
| team23 Jasmini | 6 | **6** | 52 | PASS |

Verifier: `06_QA/read_back_eod_summary.py` (read-only). It fails on the
invariants that need no file — a duplicated employee, a date showing a
different employee set, a verdict outside `REVIEW`/`NOT VERIFIED`, a KPI
that does not reconcile — and reports a registry disagreement as a
**warning**, because a stale file must not fail a correct tab.

Tests: `06_QA/tests/test_eod_employee_summary.py`, 28 tests covering
TC01-TC12 against Jasmini Team's real 2026-12-01 data. Suite 3102 passed.

---

### 1.13 Renuha Team is PH team 20 — reporting integrated, publishing not

Requested 2026-12-02: integrate Renuha Team fully, reusing the existing
pipeline rather than building a second one. This reverses the 2026-11-30
narrowing that had deliberately left team 20 out.

#### Identity: 4 of 4, and nothing invented

`ph_allocation_team` row 20 is **"Renuha Team"**, with four
`ph_allocation_employee` rows. All four resolve through
`staging_ai.ph_holder_staff_map` on **`ph_staff_user_id` alone** — no name
was matched on:

| Allocation | staffUserId | Canonical staff id | My Work layout |
|---|---|---|---|
| 154 (lead) | 90 | **114** | v2, refreshable |
| 155 | 65 | **36** | v3, NOT refreshable |
| 156 | 170 | **144** | v3, NOT refreshable |
| 157 | 240 | **324** | v3, NOT refreshable |

`staging_ai.sub_team_lead` independently names staff **114** as this
team's lead, which agrees with allocation 154's bridge result: two
sources, one answer. All four My Work sheets were opened read-only and
each names its own owner in row 1, so every sheet id is confirmed by the
sheet itself.

**Team 20 has no unresolved member** — unlike team 23, where Neethira
Bens has no bridge row at all. `ph_holder_staff_map.confirmed_at` is NULL
on all four, as it is on all 24 rows of that table (item 7): the mapping
is one of three agreeing sources, not a permission.

Two number spaces collide on this team and are never equated: **staff_id
144 is Tharshana, while allocation id 144 is team 19's lead.**

#### What "reuse the pipeline" actually cost: one line

`collector.team_profile._ph_team(20, "Renuha Team")` generates every
path, run-key prefix and task name, and `load_profiles` already refuses a
registry in which two teams could share any of them. The engine needed no
new branch. What took the work was configuration and verification:
`config/team20_pilot.json`, the git-ignored
`config/team20_mywork_sources.json`, and three credential files created by
`automation/install_team20_secrets.py` — which copies the shared PH
credentials **file to file without reading or printing a value**, and
rewrites the attribution rather than letting the donor team's
`_enabled_by` ride along against a decision that person was never asked
about.

#### The real finding: 3 of 4 members cannot be delivered to

Phase 5 of the brief warned "do not assume all Renuha Team employees are
on v2". That warning was right, and this team is the **most v3-heavy of
the five**.

`engine_config.mywork_v3_staff_ids` held `30,33,36,37,144,164,176,198,324,149`
on 2026-12-02, so 36, 144 and 324 get the v3 feed build as well as v2.
But that key says which feed **builds** run, not which **layout** a sheet
uses, so each sheet was read:

* **Renuha (114)** — v2. `B3` holds the `ph-sheet-feed` URL, `B4` holds
  `=IMPORTDATA(B3&"&r=3062")`. `sheet_refresh.plan_refresh` answers
  **READY**. Immediate delivery and BP-Ref read-back work.
* **Shanthini (36), Tharshana (144), Vaishnavi (324)** — v3 one-screen
  layout. Row 4 is the v3 header (`Ref | Colour | What to do | Why | Due |
  From | Details | Reply to you`), the employee types in A, J and K, and
  **`A1:K60` contains not one cell beginning with `=`**. There is no
  IMPORTDATA to rewrite, and **no v3 sheet writer exists in this
  repository** — the only v3 thing here is the call to
  `fn_job_person_sheet_feed_v3`, which rebuilds the Supabase feed; the
  agent that writes those sheets is outside this codebase.

So, honestly stated: **PostgreSQL submission and the immediate Supabase
feed rebuild would work for all four. The Google Sheet hard refresh and
the BP-Ref read-back work for one.** The brief's own rule applies —
report the blocker rather than claim delivery (item 16).

`06_QA/tests/test_renuha_integration.py` pins the refusal in **both**
directions: a v3 sheet must keep being REFUSED (a "fix" that wrote there
would overwrite a live column heading with a formula and deliver nothing),
and the v2 sheet must stay READY.

#### No second scheduler, and the fifth team is not free

Team 20 joined the **one** approved 09:00 run by being added to
`config/ph_morning_run.json`. No trigger was created and
`Team18_Daily_0900_Validation` was not modified. The `-Team team20`
refusal in `install_team_0900_validation_task.ps1` was removed, and that
script now says in its own help that Renuha needs no trigger of its own.

A fifth team on one trigger is a **measured cost**: one team's B phase is
about 50 Sheets reads against a ~60-per-minute-per-user ceiling, so five
teams cannot be read inside one minute by arithmetic. The pacing keeps
them under it and the price is that team 20's snapshot is read furthest
after 09:00 — stamped on its own banner and labelled `LATE VERIFICATION`.
If the window is ever exceeded the answer is a second **trigger time**, an
approval decision, not a quieter report.

**Publishing is NOT enabled.** `publishers.entries` is empty, so no row of
this team's queue can reach `fn_task_submit`. Being the team lead is not
an authorisation to publish. There is deliberately **no
`Team20_Publish_Request_Worker`**: it would run doing nothing until a
publisher is approved, and installing it is one command on the day that
approval exists.

#### Accepted, read back from Google 2026-12-02

The employee-wise layout (§1.12) needed no change for this team.
`automation/setup_eod_tabs_for_team.py` set the three EOD tabs on the
copied workbook: its `EOD Summary` carried a **third** legacy layout of 27
columns with **zero data rows**, so there was nothing to migrate and the
script refuses outright if it finds even one data row, naming it.

> That script's first version read the old header only as wide as the new
> one, reported "24 columns" for a 27-column header and would have left
> `Y1:AA1` holding three orphaned headers beside the new layout — a tab
> that looks migrated and is not. It now reads and clears the tab's full
> width.

| | |
|---|---|
| Rows per work date | **4** — Renuha, Shanthini, Tharshana, Vaishnavi, once each |
| 2026-12-01 | cards 11, done 11, proof 2, missing 9, hours 23.85 |
| 2026-11-30 | cards 9, done 8, proof 0, missing 9, hours 18.45 |
| Verdicts | `REVIEW` only |
| Card detail | 22 per-card rows |

Every figure was checked against independent SQL over `daily_task`,
including the ones that are easy to get wrong: Shanthini's **8 of 9** done
on 11-30 (one card not Done), Tharshana's 17:41:33 filing on 12-01 — 3½
minutes inside the 17:45 cutoff, so **ON TIME** — and Vaishnavi's 11-30
card submitted on **12-02**, so **LATE**. `daily_task.employeeId` is the
**allocation** id (154-157), not the staffUserId; querying it by
staffUserId returns nothing.

All five teams read back PASS together, with rows per date matching each
live allocation: team18 5, team19 6, **team20 4**, team22 3, team23 6.
Suite 3123 passed.

---

### 1.14 `EOD Card Detail` is RETIRED — per-card rows are no longer kept

Asked for 2026-12-02, after §1.12 had been delivered: remove
`EOD Card Detail` and `EOD Summary archive 2026-12-02` from **all five**
workbooks, and stop maintaining per-card rows.

**This reverses a guarantee §1.12 was built to give.** That section's
whole point was that aggregating to one row per employee lost nothing,
because the per-card record moved whole to `EOD Card Detail` — 181 rows,
copied twice and verified cell for cell before anything was cleared. The
requester was told, before deciding, that the tab is the live per-card
tab, that the writer refills it every run, that `Details Link` points at
it, and that after the archive went it would be **the only remaining copy
of those rows**. They chose to remove it and to stop maintaining cards.
So the loss is deliberate, and this section exists so nobody later reads
§1.12 and expects a tab that is gone.

#### What is gone

| Team | Card rows deleted | Archive rows deleted |
|---|---|---|
| team18 Utharsika | 40 | 40 |
| team19 Thuwaraga | 65 | 65 |
| team20 Renuha | 22 | — (never had one) |
| team22 Jubista | 24 | 24 |
| team23 Jasmini | 52 | 52 |

Nine tabs, by `automation/remove_retired_eod_tabs.py`. It is the only
script here that deletes a worksheet, so it is narrow on purpose: it
matches the two titles **exactly** rather than by pattern — an
`EOD Summary archive *` glob would have taken
`EOD Summary archive 2026-12-01` too, which nobody asked about — it
counts the tabs before and after and fails if anything else disappeared,
and it **exports every row to `03_Data/retired_eod_tabs/` first and
refuses to delete if that export fails**. Losing the tab was agreed;
making the rows unrecoverable in the same minute was not, and a local
file costs nothing. Those CSVs carry staff names and the employees' own
work text, so they are git-ignored.

**`ph_dashboard.public.daily_task` is unaffected and remains the full
per-card record.** Nothing was deleted from any database — the system is
read-only against every source by contract (§3.1). What was lost is the
*reporting* copy, not the source.

#### The switch, and why it is one line

`EOD_CARD_DETAIL` is out of `tsr.TABS`. That tuple is what `build_blocks`
supplies and what `ThreeSourceWriter` accepts, so taking the spec out
stops the tab being written and nothing recreates it after the deletion.
The TabSpec, `EOD_SUMMARY_CARD_HEADERS` and `eod_card_rows` are **kept and
unused**, listed in the new `tsr.RETIRED_TABS`, so the retired shape stays
documented and the exported CSVs can still be parsed. They must not go
back into `TABS` without the requester asking for the cards back.

Four follow-on changes, because a deleted tab must not leave dangling
references:

* the late-card **sweep-back** now sweeps `EOD Summary` and
  `EOD Dashboard KPIs` together, two tabs rather than three;
* **`Details Link`** names the workbook and stops there. It used to carry
  the card tab's `#gid=`, and an anchor to a gid that no longer exists
  opens a blank sheet and reads as a fault;
* the **truncation marker** in a long `Work Summary` said "see EOD Card
  Detail" and now points at `ph_dashboard daily_task`, which is where the
  full text actually is;
* **`setup_eod_tabs_for_team.py`** no longer creates the tab, so the next
  team to join does not get back exactly what was removed.

#### What the read-back now checks

`06_QA/read_back_eod_summary.py` read the card tab and reported its row
count as evidence of preservation. It now asserts the **absence** of every
`RETIRED_TABS` title and **FAILS if one reappears** — a returning tab
would mean something is still writing cards, which is the opposite of what
was asked.

The `EOD Summary` layout, its 24 columns and all of §1.12's refusals are
unchanged. Rows per work date still match each live allocation: team18 5,
team19 6, team20 4, team22 3, team23 6. Suite 3123 passed.

---

### 1.15 Renuha Team publishing is ARMED — three gates open, delivery unproven

Asked for 2026-12-02: complete the publisher authorisation, identity
registration, worker deployment and controlled end-to-end verification for
PH team 20, on the statement that "management approval has now been
granted".

#### The approval, recorded as what it actually is

The same instruction said "Do not fabricate the approver's name, approval
timestamp, or approval evidence." **It names no approver, no approval date
and no reference.** So what is recorded is what can be evidenced: the
account owner's own written instruction of 2026-12-02 — the identical
basis on which every other team was enabled.

| Team | `approved_by` recorded in the overlay |
|---|---|
| team18 | Account owner, 2026-11-19 |
| dm | Account owner, written instruction 2026-11-23 |
| team19 / team22 / team23 | Account owner, instruction in session 2026-12-01 |
| **team20** | **Account owner, instruction in session 2026-12-02** |

**No named management sign-off exists for any team.** CLAUDE.md records
live task publishing as needing Suman's approval; nothing in the repository
or in this instruction evidences it, so `_management_signoff` stays
`PENDING` for team 20 and says in full why. Writing a manager's name on an
unattributed assertion is the one thing the instruction forbade.

#### The three gates, each verified rather than assumed

* **Gate A — approval.** `config/team20_pilot.json` now names `Renuha`
  with `staff_id: 114`, and **commits no approval**: both approval fields
  are `null`. The dated approval lives only in the git-ignored
  `~/.eod_secrets/team20_publishers.json`. Verified: with the overlay
  `Publisher.authorised` is true for 114; from the committed file alone it
  is false for **every** team, so a checkout elsewhere grants nothing.
  The overlay this replaced carried an empty `entries` list — the wrong
  key, since the loader reads `publishers` — so it had been granting
  nothing whatever it appeared to say. Fail-closed, but silently.
* **Gate B — identity.** The lead's company address → `114` → `team20`
  (the address itself is in the git-ignored registry, not here),
  registered `confirmed: true` on three independent grounds and **no name
  matching**: the identity bridge resolving `ph_staff_user_id 90`,
  `sub_team_lead` naming 114 as lead, and `v_registry_person_today`
  holding that address for 114. Exercised in both directions — the real
  address is accepted; a blank session, an unregistered address, another
  team's lead and a disagreeing `Publisher` cell are each refused with
  their own code. The registry is team-scoped: team 20 sees one entry.
* **Gate C — writes.** `enabled: true` and a dated `approved_by` in
  `~/.eod_secrets/team20_delivery.json`. `poll_seconds` is **20**, which
  was read rather than assumed and matches all four live teams;
  `max_attempts` 3. The worker's `--status` went from two named blockers
  to `none`.

`automation/enable_team20_delivery.py` re-checks Gates A and B before it
will open Gate C, so the three can only be completed in order, and
`--disable --write` withdraws it with no approval needed.

#### What is NOT proven, and will not be claimed

**No task has been published for this team.** Team 20's `Central Task
Queue` holds no task row — only its banner and header — its Task IDs are
`MANUAL_ONLY`, and the instruction says to use an explicitly approved
pilot request and not to invent a production employee task. None was
supplied. So the end-to-end chain through `fn_task_submit` to a real
`BP-` reference is **untested for this team**, and `PASS` is not claimed
for it.

#### `V3_FEED_NOT_BUILT` — measured, not inferred

The instruction's two stated v3 limitations were checked directly against
`178.18.248.100:5435/order_management_copy`, and both hold, for a reason
more specific than "permissions":

* `staging_ai.fn_job_person_sheet_feed_v3` has **`prosecdef = false`**, so
  it runs with the **caller's** privileges — unlike `fn_task_submit` and
  the v2 feed, which are both SECURITY DEFINER and owned by `dbhub_mcp`.
* the publishing role `ops_admin` holds **no privilege at all** on
  `staging_ai.mywork_feed_slot` — SELECT, INSERT, UPDATE and DELETE all
  false, the table being owned by `mcp_dbhub`.

So the v3 rebuild raises permission denied for the worker, and because
`ops_admin` cannot even SELECT that table, **the `slot + 5` row-position
read-back cannot be used by the worker either** — only by a separate
`mcp_dbhub` session. Fixing it needs a GRANT or SECURITY DEFINER, both
database-owner decisions the instruction withholds.

This corrected a claim this repository was already making: team 20's
`_delivery_state` said the feed rebuild "would work for all four". That
was asserted without measuring the publishing role and is false for v3.

**Terminal states, taken from the engine rather than invented.** The brief
asked for `FEED_VERIFIED_SHEET_PENDING` as distinct from `DELIVERED`; that
distinction already exists as `task_delivery.SAVED` →
`FEED_PUBLISHED` → `SHEET_VISIBLE`. `FEED_PUBLISHED` is the honest
terminal state for a v3 member and only `SHEET_VISIBLE` may be read as
delivered. No new state was added.

| Member | PostgreSQL submit | Feed rebuild | Sheet delivery |
|---|---|---|---|
| Renuha 114 (v2) | available | v2, available | B4 refresh available |
| Shanthini 36 (v3) | available | **V3_FEED_NOT_BUILT** | no formula to refresh |
| Tharshana 144 (v3) | available | **V3_FEED_NOT_BUILT** | no formula to refresh |
| Vaishnavi 324 (v3) | available | **V3_FEED_NOT_BUILT** | no formula to refresh |

All four feed keys are distinct and each belongs to exactly one person, so
a rebuild for one employee cannot land on another's sheet.

#### Worker

`Team20_Publish_Request_Worker` is registered with `--live`, a logon
trigger and a 10-minute keep-alive, `MultipleInstances = IgnoreNew` (which
is the duplicate-instance prevention), unlimited run time and
`RestartCount 3`. The four Team 18 jobs were read back untouched, and no
EOD scheduler was created or modified.

**A registered trigger is not a running worker**, and a keep-alive does
not make one run while the PC is logged off or powered down.

Open item 19 records a real defect found while verifying this: the team20
**and team19** workers both exited `0xC000013A` `STATUS_CONTROL_C_EXIT`
and left their heartbeats stuck at `starting`, while team18, team22 and
team23 — processes started in the logon session at 13:31 and never
restarted — were `idle` and seconds fresh. The 10-minute keep-alive
restarted the dead ones every ten minutes and each new instance died the
same way, so **the keep-alive was masking the fault, not fixing it.**

The remedy was already in this repository for the identical exit code
(`run_live_checkpoint_hidden.vbs`), so the worker gained the same
treatment: `publish_request_worker_hidden.vbs` and a `-Hidden` switch.
After re-registering team 20 with it, the heartbeat reads `idle` with an
age cycling 5–16 s across four readings — polling, like the three healthy
workers. **`-Hidden` defaults OFF and team18/22/23 were not touched**:
re-registering three working workers to fix two broken ones would have
stopped the three. Team 19 **recovered on its own** before the end of the
session — all five heartbeats then read `idle` at 11–21 s — but it still
carries the visible-console action, so it remains susceptible to the same
kill. The same one-line fix applies; applying it restarts a live worker,
so it is left as the account owner's call rather than done unasked.

---

### 1.16 v3 delivery is NOT broken — it is eventually consistent, and now observable

Asked for 2026-12-02: fix v3 automatic delivery for the three Renuha
members. Investigating it changed the diagnosis twice, and §1.15's account
should be read with this section.

#### Two earlier statements were wrong

**"The v3 sheets contain no formula, so nothing can be verified."** Only
half true, and the wrong half was load-bearing. `B4` is indeed the header
word `Ref` with no formula — but **`B3` still holds that employee's own
`ph-sheet-feed` URL**, exactly as on a v2 sheet. So both halves of
delivery are observable without writing anything:

* GET the URL in `B3` → is the reference in that employee's feed?
* read the sheet's own `Ref` column → is it written on the sheet?

All four feeds answered `HTTP 200` with distinct fingerprints, and for the
three v3 members the written row count **equalled** the feed row count
(3/3, 8/8, 8/8) — the external writer is keeping them in step.

**"The v3 writer runs every 30 minutes."** That figure belongs to a
different thing: `engine_config.sheet_self_repair`, an Apps Script owned
by an account outside this project (named in that config row, not here)
whose `healSheets` trigger only repairs a missing
`=IMPORTDATA(A3&"&r=n")` in **A4** — note A3/A4, not the B3/B4 this
repository uses. It is not the v3 row writer.

The real builder is `staging_ai.job_registry` job **`PERSON_SHEET_FEED`**:
`fn_job_person_sheet_feed_mw()`, owner "Claude MyWork Bot", **every 5
minutes**, `enabled`, last status `OK`. That function reads
`engine_config.mywork_v3_staff_ids` and dispatches to **both** the v2 and
the v3 builder, running as its owner `mcp_dbhub`, which holds the
privileges our publishing role lacks.

**So the v3 pipeline already works end to end.** Our worker cannot
*trigger* the rebuild, but it does not need to for correctness — only for
immediacy. The honest description is not `BLOCKED`; it is **eventually
consistent, bounded by a 5-minute job.**

#### Measured latency, and why most of the numbers are not latency

The brief asked for measured latency rather than a guarantee.

| What | Value | How |
|---|---|---|
| feed rebuild bound | **≤ 5 min** | `PERSON_SHEET_FEED.every_minutes = 5` |
| fastest observed feed placement | **0 s and 239 s** | `placed_at − created_at` |
| feed → sheet lag, observed now | **0** (counts equal) | feed vs written rows |
| end-to-end for a new task | **not measured** | needs a pilot task; none supplied |

**`mywork_feed_slot.placed_at` is not a delivery clock.** Its mean and
maximum come out as days because slots were **bulk-placed** when v3
launched on 2026-11-21, so an old post's `placed_at` records the backfill,
not its delivery. Any report quoting a multi-day v3 latency from this
table is quoting an artefact. Only the minimum is meaningful, and it
agrees with the 5-minute bound.

#### What was built, and what it refuses to do

`06_QA/verify_v3_delivery.py` — read-only, four states mapped onto the
existing lifecycle: `V3_FEED_NOT_BUILT` → `FEED_PUBLISHED` (feed verified,
sheet pending) → `DELIVERED`, plus `MISROUTED`, which can never read as
delivered even when the reference is also on the right sheet. It never
writes a cell, never writes to the database, needs no `mywork_feed_slot`
privilege, and prints only an 8-character fingerprint of a feed URL,
never the URL or key. Proven live: `BP-273198` reported `DELIVERED` for
staff 144 and absent from the other three — per-employee isolation
demonstrated rather than asserted.

#### The migration, prepared and NOT applied

`11_Closure/sql/2026-12-02_v3_feed_security_definer.sql` plus its
rollback. The measured cause: `fn_job_person_sheet_feed_v3` is
`prosecdef = false`, so it runs as the caller, and `ops_admin` holds no
privilege on **four** `mcp_dbhub`-owned tables, not one —
`mywork_feed_slot` (SELECT/INSERT/DELETE needed), and `mywork_llm_answer`,
`mywork_note_answer`, `mywork_sku_block` (SELECT only).

**Option A, recommended: one `ALTER FUNCTION … SECURITY DEFINER`.**
`ops_admin` gains **no** table privilege; it already has EXECUTE, and the
body would run as `mcp_dbhub`, which owns all four tables. Safe because
the function's `search_path` is already pinned. It matches what
`fn_task_submit` and the v2 feed already do.

**Option B, rejected and recorded as rejected: GRANT the four tables.**
`mywork_note_answer` and `mywork_llm_answer` hold **employees' own
answers**, so Option B would give the publishing role standing, ambient
read access to them in every query it ever runs — more privilege for the
same outcome.

**It is not applied.** The session that wrote it connects as `mcp_dbhub`,
which *is* the function's owner, so it could have run the `ALTER`. Having
the privilege is not having the authorisation, and the instruction
required the database owner's explicit approval. Applying it would only
convert "≤ 5 minutes" into "immediate" — a latency improvement, not a
repair.

---

### 1.17 The v3 SECURITY DEFINER migration was applied, failed, and was rolled back

The database owner's approval was recorded on 2026-12-02 and **Option A
was applied**. It passed every static check and then failed the only test
that matters. It was rolled back about fourteen minutes later. **Nothing
from it is in force**; §1.16's "not applied" is superseded by this.

#### What it got right

| Check, as `ops_admin` itself | Result |
|---|---|
| `prosecdef` flipped | `true` |
| `search_path` still pinned | `search_path=staging_ai, public` |
| definer is **not** a superuser | `mcp_dbhub`, `rolsuper = false` |
| `ops_admin` gained a table privilege | **no** — sel/ins/upd/del false on all four |
| dry rebuild for staff 36, 144, 324 | **PASS**, ~1 s each |

A pleasing result, and worthless: a dry run never opens the foreign
server.

#### Why Option A cannot work alone

`fn_job_person_sheet_feed_v3` does two different things. With
`p_dry = true` it builds the feed text and returns it. With
`p_dry = false` it **also pushes the feed to Supabase through `dblink` on
foreign server `supabase_discord`**.

A `dblink` call resolves its credential from `pg_user_mappings` for *the
role the body runs as*. Under SECURITY DEFINER that is always the definer,
`mcp_dbhub` — and the mappings on that server are `dbhub_mcp`,
`llm_claude`, `postgres`. **`mcp_dbhub` has none.** So a live rebuild
failed for all three employees in ~1 s each:

```
ERROR: user mapping not found for user "mcp_dbhub", server "supabase_discord"
CONTEXT: SQL statement "SELECT dblink_...
```

Option A made the publishing role able to *build* a feed and unable to
*publish* one. The earlier SECURITY INVOKER state at least let the
scheduled job push as a role that has a mapping.

#### The part that should worry us most

The 5-minute job `PERSON_SHEET_FEED` calls the wrapper
`fn_job_person_sheet_feed_mw`, which **has an `EXCEPTION` handler** and
does no pushing itself; the `dblink` call lives in the inner function. So
while Option A was live, the v3 push was failing and the job recorded
`status = OK`, `error = (none)` at 17:09 and 17:15.

**A green `PERSON_SHEET_FEED` row is not evidence that a v3 feed was
pushed.** That is a pre-existing monitoring hole, not something Option A
created, and it is the same shape as the 2026-11-18 incident: an outer
layer reporting OK over an inner failure. New open item 23.

No delivery is known to have been lost. Before and after, the three feeds
and sheets read 3/3, 8/8, 8/8 with unchanged fingerprints — there was
nothing new to push in that window. "Nothing was lost" is a measurement
here, not a reassurance.

#### Option B would not have worked either

It was rejected because two of the four tables hold employees' own
answers. It is now also known to be *insufficient*: `ops_admin` has no
mapping on `supabase_discord` either, so Option B would have produced the
identical failure after granting four tables for nothing.

#### Option C — the missing half, and it needs a secret

`CREATE USER MAPPING FOR mcp_dbhub SERVER supabase_discord OPTIONS
(user …, password …)`, then re-apply Option A. The credential must come
from the database owner; it is **not** in the repository and the
migration file carries `<<REDACTED>>` placeholders. Rollback order
matters: drop the mapping *before* reverting Option A, or the live path
breaks again in the same silent way.

**Option D is rejected**: re-owning the function to `dbhub_mcp` would
give it a definer that already has a mapping and needs no new secret —
but `dbhub_mcp` is a **superuser** and `PUBLIC` holds EXECUTE, so any
role that can connect could run it as superuser. That is the worst
property of the existing v2 pattern and must not be copied to v3.

#### The indirect read path, measured

Option A grants no role the ability to read the answer tables — verified
false for all four. But the function **returns** the feed it builds, and
that content is drawn from them: `a.outcome` from `mywork_note_answer`,
and `'Suggested answer: ' || l.answer` from `mywork_llm_answer`. One
employee per call, only what already appears on that employee's own
sheet, and the suggested-answer branch is gated by
`engine_config.mywork_llm_gate_open`, which read **`no`**. Opening that
gate widens this. Option A2 (revoke PUBLIC EXECUTE) is the control that
bounds it and is **recommended whenever Option A is in force**.

---

### 1.18 Assigned task vs EOD: one new column, and the finding under it

Added 2026-12-03. **`Three-Source Task Detail` column 21,
`Assigned Task vs EOD Validation`** — one new column on the existing
assigned-task report, appended at the right-hand end so every one of the
twenty existing columns keeps its position (the tab is append-only and
the archive keys off column order). No new tab, no new scheduler, no
second column. Logic: `collector.eod_task_validation`, which has no
`team` parameter, so all five teams necessarily share it.

#### The register cannot carry a BP Ref

`ph_dashboard.public.daily_task` **has no BP Ref column**, and a search
of every free-text field it does have (`description`, `outcome`, `proof`,
`ids`, `outsideIds`, `blocker`) found **no occurrence of any** of
BP-479516, BP-710252, BP-710256 or BP-710257.

So "exact BP Ref match" cannot be performed against this source. The
refs do not disagree — there is nowhere to put one. A rule requiring a
BP Ref in the EOD would return the same verdict for every task ever
assigned, which is not a validation.

Rather than quietly substitute a looser key and call it MATCH, the module
keeps **`MATCH` reachable only by a genuine BP Ref in the EOD**, and
offers a deterministic substitute — **item-ID overlap** — that reports
`REVIEW`, never `MATCH`, until `substitute_key_approved=True` is set by
somebody with the authority to approve it. **That approval is open item
25.** No AI judgement, no score, no threshold: the module contains no
float literal and no constant named like a cutoff, and the tests assert
both.

#### MISMATCH requires a confirmed conflict, not a silence

First real run flagged one MISMATCH purely because none of the assigned
item IDs appeared in the employee's cards. That is too strong: the
register's `ids` field is often left empty, so the rule was largely
measuring how diligently somebody fills a form. Tightened to:

* employee **listed ids** and none is assigned → `MISMATCH` (the two
  accounts genuinely disagree)
* employee **listed no ids** → `REVIEW` (absence proves nothing)

The flagged row survived the tightening, so it was a real conflict.

#### NOT SUBMITTED needs the window closed

These people file the **next morning** — Ilakkiya's 2026-12-01 cards
arrived 2026-12-02 at 04:40. So `eod_window_open` keeps a work date open
until the **next working day's 09:00**, and anything earlier reports
`REVIEW`. A same-day `NOT SUBMITTED` would often be a false accusation.
And `SOURCE ERROR` outranks everything: an unanswered source is never
reported as an employee not submitting — the 2026-11-18 rule again.

#### Two limitations, stated rather than papered over

1. **Item IDs are not available at checkpoint time.** They live in
   `person_board_post.detail`; the My Work feed carries a *link* in its
   Details column, not the text. So `detail=""` is passed, which costs
   nothing while the item-ID key is unapproved (REVIEW either way) but is
   the prerequisite for approving it. Open item 26.
2. **The assigned-task side is feed-derived, so it forgets.** A 2026-12-02
   run showed `BP-710256` (still open) but **not** `BP-710252` or
   `BP-710257`, which were closed that afternoon and have dropped off the
   feed. Historical validation needs the assigned side read from
   `person_board_post`, which retains closed tasks. Open item 27.

#### Verified

Dry runs, both windows: 2026-12-03 → 132 rows, all `REVIEW - window still
open`; 2026-12-02 → 135 rows, **81 NOT SUBMITTED / 53 REVIEW /
1 MISMATCH**. Every row 21 columns. Live read-back of all five teams
confirms the twenty existing columns intact and in order, column 21 free.
#### Written to Google 2026-12-03, and one claim of mine corrected

The header `Assigned Task vs EOD Validation` is now at **U1** of all five
`Three-Source Task Detail` tabs, read back on each, and
`three_source_writer.validate_headers` accepts the tab again on all five.
Two things the first attempt found: the tabs were created exactly **20
columns wide**, so U1 was outside the grid and every write failed with
"exceeds grid limits" (Google's message says *Max rows*, misleadingly) -
`add_cols` widens by one empty column first; and a 429, waited out.

This mattered more than it looked: `validate_headers` *names what
differs, never adapts to it*, so from the moment `DETAIL_HEADERS` gained
a 21st name, every live Task Detail tab stopped matching and **any
checkpoint would have refused that tab**. Writing the header closed that
window rather than opening one.

**I was wrong about the scheduler, in a way worth recording.** I reported
that the 09:00 scheduler was disabled for Team 18 and non-existent for
teams 19, 20, 22 and 23, and that nothing would populate the column. That
conclusion came from a `Get-ScheduledTask` filter matching only
`Assignment_QA|EOD_Valid|Checkpoint`-style names, which cannot see a
*shared* task. The truth:

**`Team18_Daily_0900_Validation`** is the single approved trigger for all
five teams. Its action is `cscript run_all_teams_0900_hidden.vbs` →
`run_all_teams_0900.cmd` → `run_all_teams_0900.py`, with the team list,
order and pacing in `config/ph_morning_run.json` (approved by Apirame,
written instruction 2026-11-30; `management_signoff` still **PENDING**
for the multi-team scope; `_blos_state: NOT_BLOS_BACKED`). Team 20's
earlier exclusion was lifted 2026-12-02. The older per-team
`Team18_Assignment_QA_0900` and `Team18_EOD_Validation_1500` tasks are
indeed Disabled - they were **superseded**, not abandoned, and
`run_daily_0900_validation.cmd` is kept as the rollback target.

The run is built for exactly the hazard I then worried about: phases
ordered snapshot-first (measured, not assumed - B is 33-35s of a 61-65s
per-team total), **22s pacing between team phases** because three teams
back-to-back raised a 429 on 2026-11-30, bounded backoff on transient
failures, per-team isolation so one team's failure does not stop the
rest, and an exit code that is the worst outcome across all teams so Last
Run Result is never a false 0.

It ran today at 09:14:44 - *after* the header write, so it was the first
run able to populate column 21 - and `team18/A attempt 1 rc=1 transient`
in its log is my header write contending for quota; it backed off and
passed on attempt 2. **No second run was started**: requirement 8 is to
preserve the existing scheduler, and launching a parallel checkpoint
would have been the duplicate run and quota contention the instruction
warns against.

---

### 1.22 Why the Summary does not show a task MATCH: it has no field for it

Investigated 2026-12-03 on the requester's question about staff 198,
work date 2026-12-02, `Employee Key 2026-12-02:198`.

#### Root cause: a design gap, not stale data

**The row is not stale.** Its header matches `EOD_SUMMARY_EMPLOYEE_HEADERS`
exactly (24 of 24) and its `Work Summary` contains the literal text
`Task ID: TMP-22-0003 / Ref: BP-710252`, which the employee typed at
09:05:55 - so the row was built after her edit, by the team 22 refresh.

The task-level verdicts simply have nowhere to go:

* `eod_employee_summary.py` contains **no reference to
  `eod_task_validation`**. The two are independent subsystems: one
  writes column U of `Three-Source Task Detail`, one row per assigned
  task; the other writes `EOD Summary`, one row per employee per date.
  Nothing joins them.
* **None of the 24 Summary columns carries an assigned-task verdict.**
  `Validation Result` is not that verdict. It is computed by
  `validation_result(source_ok, identity_resolved, timeliness)` - three
  inputs, none of them a task match - and it returns `REVIEW` whenever
  the sources answered and the identity resolved.

#### So REVIEW is correct, and PASS was never available

`REVIEW` is the **only** value her row could hold. It would read `REVIEW`
with 0, 2 or all 14 of her tasks matching, because `PASS` and `FAIL` are
deliberately unreachable: `VALIDATION_RESULTS` lists them so a reader
can see they are excluded on purpose, and CLAUDE.md is explicit - "No
score, rank or PASS is issued". Requirement 7 ("do not change REVIEW to
PASS merely because two tasks matched") is therefore already a
structural guarantee, not a policy anyone has to remember.

#### The reconciliation, for the record

Her 14 assigned rows for 2026-12-02: **2 MATCH, 12 REVIEW, 0 MISMATCH.**
Against her six register cards:

| Assigned | Board state | Card citing it | Verdict |
|---|---|---|---|
| `BP-710252` | closed, `amazon.co.uk/dp/...` note | 5535, Done, 8 ASINs, proof | **MATCH** |
| `BP-710257` | closed, image-host note | 5537, Done, 9 ASINs, no proof | **MATCH** |
| `BP-710256` | **`closed_at IS NULL`**, no note | none of the six | `REVIEW` |

The other four cards (5536, 5538, 5539, 5540) cite no assigned
reference, which is ordinary: the register's own page says "Nobody
assigns tasks here. Each PH finds their own work", so most cards are
self-found work and will never map to an assigned task.

`Assigned Task Count 9` is not the same population as those 14 rows: it
counts assigned ACTIONABLE work, while the Detail tab also carries
MY_WORK board posts and system-closed items (`System Closed / Excluded`
reads 12). The two numbers answer different questions and neither is
wrong.

#### Smallest safe way to surface it - PROPOSED, NOT BUILT

One appended column, number **25**, `Assigned Task Reconciliation`,
holding a plain count of that employee's column U verdicts for that work
date, e.g. `MATCH 2 / REVIEW 12 / MISMATCH 0 / NOT SUBMITTED 0 of 14`.

Why this is the smallest safe shape:

* It is an **aggregate of a column that already exists**, computed from
  the same verdicts a lead can already see per task. It invents nothing.
* It does **not** touch `Validation Result`, `Timeliness`,
  `Submitted At`, the proof counts or `Evidence Verification`, so the
  quality and deadline decisions stay exactly where they are and stay
  separate.
* It is a count, **not a score and not a pass mark**. 2 of 14 matching
  is not 14% of anything, and the column must never be summed, ranked or
  coloured as if it were.
* Appended at the right-hand end, so all 24 existing columns keep their
  positions and a lead's saved filters survive.
* **Cost is one cell per workbook**: the live grid is already 27 columns
  wide with 24 in use, so unlike the Task Detail column this needs no
  `add_cols`. It carries the same trap though - `validate_headers` will
  **refuse** `EOD Summary` on all five teams between the code change and
  the header write, so both must ship together.

**BUILT AND LIVE 2026-12-03**, column Y on all five workbooks.

#### First shape rejected, second shape shipped

The first version printed all three verdicts: `MATCH 2 / MISMATCH 0 /
REVIEW 13 of 15`. Asked whether that section was understandable, the
honest answer was no, for three reasons worth keeping on record:

* `MATCH 0` appeared on 21 of 24 rows and reads as "this person did
  nothing", when it only means the employee typed no BP Ref - the exact
  misreading corrected twice already this week.
* `REVIEW 17 of 17` reads as seventeen problems; it is the normal state.
* Column H said `Assigned Task Count 9` while column Y said `of 15` on
  the SAME ROW - two task numbers, both correct, counting different
  populations.

The instruction was then "match aa match illayaa endu poda" - put
whether it matched or not. So the cell is now two-way:

    MATCH 2 / NOT MATCH 13

and the denominator is gone, because the two numbers already account for
every assigned task.

#### What NOT MATCH costs, stated plainly

`REVIEW` now folds into `NOT MATCH`. That is harsher than REVIEW was, and
it was flagged before building. Only `MATCH` is a positive finding; `NOT
MATCH` means "not confirmed here", **never "did no work" and never "did
it wrong"**. The per-task reason stays on `Three-Source Task Detail`
column U, which keeps the full MATCH / MISMATCH / REVIEW / NOT SUBMITTED
vocabulary, so nothing is lost - this column is a two-way summary of it,
not a replacement. A test asserts the docstring keeps saying so, because
this is the one misreading this column can cause, and another pins that
an unknown future status lands on the NOT MATCH side rather than
vanishing from the total.

#### Live result

24 employee rows for 2026-12-02 carry a value, 0 blank, and every
refresh appended `+0` rows - pure updates, so no history moved. Only two
people show any MATCH at all: `Ilakkiya` 2 and `Prasath` 1.

`NOT_VERIFIABLE` appears for three people and means two different
things: staff 36 has a resolved identity but zero assigned tasks, while
the two with no bridge row have no assigned side to count at all. Both
are honestly empty rather than a zero.

### 1.23 The Central Task Queue is NOT where today's bot work arrives

Checked 2026-12-04, read only, after the question: today's bot-assigned
tasks should be updated in the Central Task Queue, and the tasks the
team leaders already added should still be there.

#### Both kinds ARE there, and the tab says which is which

The tab carries a `Task Source` column and a `Publisher` column, and
together they separate the two:

| team | rows | `BOT_ASSIGNED` | lead-added | publisher | newest `Assignment Date` | dated 12-04 |
|---|---|---|---|---|---|---|
| team18 | 28 | 19 | 9 | Utharsika | 2026-11-30 | 0 |
| team19 | 16 | **16** | **0** | - | 2026-12-01 | 0 |
| team20 | 13 | 10 | 3 | Renuha | **2026-12-04** | **3** |
| team22 | 12 | 7 | 5 | Jubista | 2026-12-02 | 0 |
| team23 | 22 | 19 | 3 | Jasmini | 2026-12-02 | 0 |

Nothing a lead typed has been lost: their rows sit alongside the bot's
on four of the five tabs. Team 19's tab holds **no lead-added row at
all**, which is a fact about that tab, not a deletion - every one of its
16 rows is `BOT_ASSIGNED`.

#### But today's bot work does not come through this tab

Measured in `staging_ai.person_board_post`:

* **91 posts** were created today for the five teams' 22 people, between
  **06:12 and 07:50**, every one of them bot-created (`owner_bot` set,
  `author_llm` CLAUDE or GROK). **`source_ref LIKE '%QUEUE%'` matched 0
  of them.**
* Of **1,622 tasks due today** across the five teams, exactly **3** came
  from a Central Task Queue.

The bots write **straight to the board**, and the checkpoint reads them
through the `MY_WORK` feed, not through the queue. So an empty "today"
in a queue tab does not mean today's assignments are missing from the
validation - they arrive by the other path. The `BOT_ASSIGNED` rows that
DO sit in the tab are mirrors written by an upstream automation that is
not in this repository; nothing here writes that tab, and `_read_queue`
is read only.

#### `Assignment Date` is the DUE date, and that caught me out

Team 20's three rows dated 2026-12-04 are
`TMP-20-0001/0002/0003` -> `BP-711182/711184/711186`, and they were
**created 2026-12-03 at 14:48, 14:50 and 14:51** with `due_on
2026-12-04`, by `TEAM20_QUEUE via fn_task_submit`, under
`source_ref TEAM20-QUEUE-TMP-20-000n` - exactly the key
`queue_reconcile.source_ref_for` builds. All three are still open.

My first count asked for `created_at::date = today` and so reported 0
queue-sourced tasks; the right question was `due_on`. A row dated today
in that column was published yesterday FOR today.

#### Two things recorded earlier are now out of date

1. Team 20's queue held **0 rows** when §1.20 was written, which is why
   its alias file says no spelling has been observed. It now holds 13,
   and all 13 resolve to exactly one roster member with **0 unresolved
   and no alias needed** - the first live test of the name resolver on a
   team that had nothing to resolve when it was built. Attributions
   before the fix would have been 52 (13 rows x 4 members); they are 13.
2. Queue-to-board delivery for team 20 was "unmeasured". It is measured
   now: three deliveries, ~14:48-14:51 on 2026-12-03.

#### What is actually worth acting on

The queue tabs are **stale, not broken**: team 18's newest row is five
days old, team 19's three days, team 22's and team 23's two days. Only
team 20's is current. Whether a lead should still be typing rows there
daily is a question for the leads and for whoever owns the upstream
mirror - it is not something this repository can fix, and no sheet was
written in this check.

### 1.24 TMP-22-0006/0007: ready, not saved, and today they would be held

Asked on 2026-12-04 to get these two rows saved into PostgreSQL
quickly. Checked read only; **nothing was submitted**.

#### Where the two rows stand

* Both are `PENDING_SYNC`, assigned to staff 198, published by the team
  22 lead, dated and due 2026-12-04, with `OBJ-1` / `OBJ-2` and
  `NOT_MEASURED`.
* The publisher **validates them clean**: "eligible rows: 2",
  `CREATED` x2, "would be submitted: passes the publisher check and the
  gate pre-flight". No field needs fixing.
* They are **not in `person_board_post`**: `TEAM22-QUEUE-` holds only
  `TMP-22-0001/0003/0004/0005`. Their keys would be
  `TEAM22-QUEUE-TMP-22-0006` and `-0007`.

#### Why this repository cannot save them

Two independent gates, neither of them mine to lift:

1. CLAUDE.md: read only against every database, through
   `collector.sources.assert_read_only`. Never write to a source system.
2. `--live` needs `enabled: true` **and** `approved_by` in that team's
   delivery file. The module's own docstring records that nobody has
   given that approval, which is why the installed schedules carry no
   `--live`.

#### And today, publishing would not reach her anyway

    KIND:GENERAL  TASK_KIND  CLOSED  2026-12-04 05:43:18  dbhub_mcp
      SELFTEST FAIL 04 Dec 05:40 SL (DAILY_0530): LPT-022-L1.
      Held, never routed to a person; reopens only on a full
      self-test PASS

This is the **same gate, same scope** that swallowed `TMP-22-0001` ->
`BP-690381` on 2026-12-01: created and closed in the SAME SECOND at
14:44:10 with `QUALITY_HOLD (MD-067): SEND_PERMIT CLOSED (KIND:GENERAL)
... Held, never routed to a person`. `TMP-22-0003` and `TMP-22-0005` got
through on 12-02 because the scope was open then - and those are the two
that produced the only MATCHes on the whole report.

So a submission today would be accepted into `person_board_post` and
closed the same instant. The row would exist, the task would not reach
her, and the EOD would show nothing. Saving it today achieves the
opposite of what was asked.

#### A reporting gap worth knowing about

`sync_queue_to_board` returns **immediately after `td.preflight`** on a
dry run. That pre-flight checks the Prime gate's FIELD rules; it does
**not** read `send_permit`, which `fn_task_submit` enforces server-side.
So "passes the publisher check and the gate pre-flight" is true about
what it tested and still tells you nothing about whether the task will
reach a person. A test now pins that the dry-run branch must not grow a
claim about that gate without reading it.

#### One bug fixed

`print_intake` died with `UnicodeEncodeError` on a cp1252 console
because the live team 22 queue holds `Current Status` values prefixed
with U+1F7E1 - **after** printing the useful part, so a dry run looked
like a crash and a scheduled run would lose the rest of its log. Both
streams are now reconfigured to UTF-8 with `errors="replace"`. The sheet
value is never altered; only this process's own output.

#### What actually unblocks it

`LPT-022-L1` passing, so `KIND:GENERAL` reopens - Tech and Prime's side,
not this repository's. Then either approval for `--live`, or whoever
owns the 17:45 pass runs it. The two rows keep their `PENDING_SYNC` and
their idempotency keys meanwhile, so nothing is lost by waiting and
nothing will be submitted twice.

### 1.25 LPT-022-L1: one false FAIL is holding every GENERAL task

Read-only investigation 2026-12-04, after asking what that failure is.
Nothing was written anywhere.

#### What the test is

`LPT = Leader Promise Test`, `staging_ai.leader_promise_test`. Each row
turns a sentence a leader actually said into an executable check.

| field | value |
|---|---|
| `test_id` | `LPT-022-L1`, item 22, `LEGIT`, runner `SQL` |
| `leader_words` | "It would be better to pull current data and assign tasks from that." |
| `what_it_checks` | the current holder of the ASIN gets the task **via the lead** - R-092: the task lands on the member's sheet at once AND the lead's APPROVE line is created, so the lead can still see and override it |
| `expect_rx` | `^(SENT\|LEAD_REVIEW) mirrors=1` |
| `last_got` | **`SENT mirrors=0`** |
| `last_run_at` | 2026-12-04 05:40:04, `DAILY_0530` |

So the task was sent; the **lead's APPROVE line was not created**.

#### The case it builds

Its SQL picks the first Amazon UK ASIN whose holder has a reviewer at
`TL`/`STL`. Run read-only, that is `B01B1J1YL2`, **holder staff 79**,
**reviewer staff 139**, level `STL`. It then calls
`staging_ai.fn_lpt_case`, which INSERTs a post and counts
`source_ref ~ '^LEADREV:(.*,)?<post_id>(,|$)'`.

The mirror is made by the `BEFORE INSERT` trigger
`trg_board_post_content_gate` -> `fn_person_board_content_gate`
(36 KB). Its mirror branch needs `quality_lead_review = on` (it is),
reviewer at `TL`/`STL` (it is), `NOT v_direct`,
`(NOT v_leadtask_ok OR v_lockdown)`, and the member not listed in
`self_approve_staff` (`110,135,136,139` - 79 is not). It also
**batches**, appending to an existing open same-day `APPROVE for <name>:`
post for that reviewer while under `lead_review_batch_max = 20`.

#### Why this is a FALSE failure

**Production creates that exact mirror, for that exact pair.** At
06:43:01 today - an hour AFTER the test failed at 05:40 - post `712827`
went to member **79** and mirror `712828` went to lead **139** with
`source_ref LEADREV:712827`, at **zero lag**, same second. Four more the
same today (members 96, 163, 198, 114 to leads 139, 93, 110, 153).

And it is **1 failure out of 70**: every one of the other 69 tests
guarding `KIND:GENERAL` passes, including twelve that demand
`mirrors=1` and get it.

So the promise is being kept. What differs is the test's own
construction: `fn_lpt_run_scope` runs each case in a block it
deliberately rolls back (`RAISE EXCEPTION 'LPT_ROLLBACK'`) and sets
`staging_ai.lpt_running`, and `fn_lpt_case` INSERTs directly rather than
going through the path the bots use. Which of `v_direct` or
`v_leadtask_ok` diverges cannot be pinned without RUNNING the gate,
which is a write, so it was not done. A reviewer being a self-approver
is **not** the cause: Jubista (110) is in `self_approve_staff` and the
tests whose lead line lands on her still report `mirrors=1`.

#### Why it matters far beyond one test

`KIND:GENERAL` is `CLOSED` on this single FAIL, and that scope holds
**every GENERAL task** - which is why `TMP-22-0006` and `TMP-22-0007`
would be swallowed today (§1.24), and why `TMP-22-0001` -> `BP-690381`
was created and closed in the same second on 12-01.

#### The good news about reopening

`KIND:GENERAL` is listed in
`engine_config.send_permit_own_tests_reopen_scopes`, so it **reopens by
itself** once its own tests pass - no human, and no full 281-test bank
run needed. `fn_lpt_run_scope('KIND:GENERAL')` re-runs just these 70.

One test is the whole blocker. It belongs to Prime/Tech, not to this
repository, and fixing it means either correcting how `LPT-022-L1`
builds its case or making the mirror observable inside the rolled-back
transaction.

### 1.26 LPT-022-L1 diagnosis: NOT RESOLVED, and why I stopped

Asked 2026-12-04 to permanently fix `LPT-022-L1` and restore
`KIND:GENERAL`. **Not resolved**, deliberately: the brief's own
requirements 5 and 11 put the correction behind database-owner approval,
and CLAUDE.md makes this repository read only against every database.
Everything below is read only. Nothing was written, no gate was forced,
no permit bypassed.

#### Causes RULED OUT, with evidence

| candidate | finding | verdict |
|---|---|---|
| `v_direct` (department) | `direct_assign_departments = Development Team\|Workflow Automation Team\|Technical Team`; staff 79 is **Portfolio Holders** | not the cause |
| `v_leadtask_ok` | needs `source_ref ~ '^LEADTASK:MSG:[0-9]+$'`; the test passes `NULL` | not the cause |
| `self_approve_staff` | `110,135,136,139`; the MEMBER is 79, not listed | not the cause |
| reviewer level | staff 79 -> reviewer **139**, `STL` - the branch wants `TL`/`STL` | satisfied |
| `quality_lead_review` | `on` | satisfied |
| a self-approving REVIEWER | Jubista (110) IS in `self_approve_staff` and the tests whose lead line lands on her still report `mirrows=1` | disproved |
| rollback alone | the mirror is written by the BEFORE INSERT trigger in the SAME transaction, so a rollback cannot hide it from `fn_lpt_case`'s own count | insufficient |

So every documented condition for creating the mirror is satisfied for
this exact person, and production proves the gate can do it: post
`712827` -> mirror `712828`, member 79 -> lead 139,
`source_ref LEADREV:712827`, **zero lag**, 06:43:01 today.

#### One concrete defect FOUND

`fn_person_board_content_gate` carries a "PART F" exemption so that
during a promise-bank run a scope the self-test itself closed is
skipped - "so the tests judge the rule, not the closure":

    AND NOT (sp.reason LIKE 'SELFTEST FAIL%'
             AND current_setting('staging_ai.lpt_running', true) = 'on'
             AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\(')

The stack check names **only `fn_leader_promise_run(`**. But
`fn_lpt_run_scope` - whose own comment says it runs the tests "exactly
as `fn_leader_promise_run` does" - is a DIFFERENT function, so a bank run
launched through it is not recognised and the closure is NOT skipped.
That is a real latent defect and it is reported as such.

It is **not proved to be this failure**, and saying so would be
guessing: `last_got` is `SENT mirrors=0` with an EMPTY note, so `v_q`
was null and the permit was in fact skipped on that run.

#### Where the cause must lie, and why I cannot close it

Confirmed read only: `LPT-022-L1`'s own task text matches **0** enabled
`task_kind_rule` rows, so it IS inside the closed `KIND:GENERAL` scope -
the test and the thing it blocks are the same scope.

That leaves exactly the two paths the brief's requirements 3 and 6 name:

1. the **batch UPDATE** path - the branch first looks for an open
   same-day `APPROVE for <name>:` row for that reviewer under
   `lead_review_batch_max = 20` and appends to it, rather than inserting;
2. the **`gate_caller`** token the gate sets and restores around the
   mirror INSERT (`set_config('staging_ai.gate_caller', ...)`).

Distinguishing them requires **executing** the gate and reading what it
did. That is a write to production PostgreSQL. Requirement 4 asks for an
authorized test environment; there is none for this remote database, and
inventing one by writing to production is the thing requirement 11
forbids. **So the diagnosis stops here, one step short, on purpose.**

#### Two corrections to the brief's premise

1. `BP-712902` and `BP-712903` are **not** `TMP-23-0006/0007`. They carry
   `source_ref TEAM23-QUEUE-TMP-23-0004` (staff 96, Dilani) and
   `-TMP-23-0005` (staff 79, Theepana), submitted today at 10:01:24 and
   10:03:05. `TMP-23-0006/0007` have no post at all.
2. Those two were **not** held by `send_permit`. Their note reads
   `HELD_BY_PRIME_GATE (trigger): listing content not from
   channel_listing_content with claude_review_status PASS`, and their
   text resolves to kind `LISTING_CONTENT`, which is explicitly **NOT**
   subject to `KIND:GENERAL`. Reopening `KIND:GENERAL` would not release
   them; a different gate holds them.

#### Requirement 12, answered with evidence

Duplicate delivery is already prevented, by the mechanism this repo
documents: `source_ref` is the idempotency key, and
`task_delivery.existing_submission` is consulted **before every
submission** - one post found means recover the reference and submit
nothing. `BP-712902/712903` hold the keys for `TMP-23-0004/0005`, so
those two can never be submitted again; `TMP-23-0006/0007` carry
DIFFERENT keys, so publishing them could not collide with those posts
either. Neither direction can duplicate.

But their text is the same `Review & Optimise 5 eBay IDs...` shape, so
`TMP-23-0006/0007` would resolve to `LISTING_CONTENT` too and meet the
same listing-content gate that just held `0004/0005` - not
`KIND:GENERAL`. Publishing them today looks likely to produce two more
held rows.

#### And §1.24 stands, re-verified

`TMP-22-0006` and `TMP-22-0007` match **0** `task_kind_rule` rows, so
they ARE inside the closed `KIND:GENERAL`. Illakiya's two tasks really
would be held today.

#### Acceptance criteria: 0 of 7 met

Not one of the final criteria is satisfied, and none can be from here:
the fix needs a gate execution and an owner's approval. Reporting this
as RESOLVED would be false.

### 1.27 Team 23's real blocker is a TITLE PREFIX, and one hypothesis is disproved

2026-12-04. Approval was given to proceed, with the condition that the
`dbhub_mcp` / Prime database owner confirms before any production write.
**I have no channel to that owner** - no mail, no ticket, no board I can
post to - so every write-gated step stays blocked and nothing was
written. What follows is read only, and it finishes the one item that
needed no write at all.

#### Team 23: the tasks are MISCLASSIFIED, not content-gated

The provenance gate is narrower than it looks:

    IF NEW.closed_at IS NULL
       AND (NEW.detail ILIKE '%CONTENT_TO_PUBLISH%'
            OR NEW.text ILIKE '[Listing content]%')
       AND NOT EXISTS (SELECT 1 FROM listing_generator.channel_listing_content c
                        WHERE c.claude_review_status='PASS'
                          AND COALESCE(NEW.detail,'') ~ ('content_id\s+'||c.content_id||'\M'))
    THEN hold

Measured on the two held posts:

| | BP-712902 (Dilani, 96) | BP-712903 (Theepana, 79) |
|---|---|---|
| title starts `[Listing content]` | **true** | **true** |
| detail has `CONTENT_TO_PUBLISH` | false | false |
| detail cites a `content_id` | false | false |
| what the detail actually is | `Assigned eBay IDs: ... Review the sales performance of all 5` | same |

So these carry **no generated content whatsoever**. They are ordinary
"review five eBay IDs" tasks for a person. The ONLY thing that held them
is the literal `[Listing content]` prefix on the Task Title, which trips
a gate built for AI-written listing copy awaiting review.

**The correct resolution is to remove that prefix from the Task Title in
the team 23 Central Task Queue row.** Then the gate's first condition is
false and the provenance check never runs. That is not bypassing the
gate - requirement 6 is respected - because the gate genuinely does not
apply to a task that publishes no content. Nothing in THIS repository
adds that prefix (checked: zero occurrences outside documentation), so
it was typed into the queue, and correcting it is the lead's edit on the
lead's own intake tab.

Reopening `KIND:GENERAL` would not have helped these two: their kind
resolves to `LISTING_CONTENT`, which is explicitly outside that scope.

#### One hypothesis DISPROVED, before it reaches the owner

A diagnosis written for the database owner at 11:08 today
(`09_Documentation/LPT-022-L1_DIAGNOSIS_FOR_DB_OWNER.md`, by a
concurrent session, uncommitted) concludes that the failing runs take
the **new-row `INSERT`** branch - because at 05:40 no same-day APPROVE
row exists yet - and the passing runs take batch-append, so the INSERT
branch "is the branch to look at".

The data contradicts that. Mirrors whose `source_ref` holds a SINGLE id
are by definition the new-row INSERT branch, and that branch succeeds
repeatedly, **including for reviewer 139**:

| mirror | reviewer | `source_ref` | when |
|---|---|---|---|
| `BP-710442` | 110 | `LEADREV:710441` | 12-03 06:11:02 |
| `BP-710560` | 93 | `LEADREV:710559` | 12-03 06:39:01 |
| `BP-710570` | 136 | `LEADREV:710569` | 12-03 06:39:01 |
| `BP-711099` | 24 | `LEADREV:711055` | 12-03 09:16:02 |
| `BP-712828` | **139** | `LEADREV:712827` | 12-04 06:43:01 |

So the branch is not the differentiator and the owner should not spend
the instrumented run on it. That doc's groundwork is otherwise sound and
worth keeping - its ruled-out table matches mine independently, and it
adds two facts I had not established: the reviewer chain is 79 -> 139
(STL) -> 29 (TL), and the function contains **no `EXCEPTION` block at
all**, so a failing mirror INSERT could not have been swallowed; it
would have aborted the statement. That section needs correcting before
the doc goes to the owner. I did not edit it: another session has it
open and uncommitted.

#### What the remaining asymmetry actually is

Every mirror that exists in production was created by a real sender job.
`fn_lpt_case` is the only caller that INSERTs into `person_board_post`
directly. The gate wraps its own mirror INSERT in
`set_config('staging_ai.gate_caller', ..., true)` and restores the
previous token afterwards, so `gate_caller` - not the branch - is the
one input that differs between a job-originated insert and the
self-test's raw one. That is where the instrumented run should look.

#### Status against the nine steps

Steps 1-4 and 8-9 need the owner's confirmation and a gate execution:
blocked, untouched. Step 5 is **done and diagnosed** above. Steps 6 and
7 are respected: no gate bypassed, and no HELD reference republished.
**Not SUCCESS** - neither employee's My Work Sheet shows a task, and
saying otherwise would be false.

### 1.28 The team 23 titles are ALREADY correct, and correcting them is what blocks them

2026-12-04, asked to strip `[Listing content]` from `TMP-23-0006` /
`TMP-23-0007` and publish. **Nothing was edited and nothing was
published**, for the reasons below. All read only.

#### Requirement 2 is already satisfied - and §1.27's attribution was wrong

The team 23 Central Task Queue rows read, verbatim:

| row | Task ID | Assigned To | Task Title | Sync Status | BP Ref |
|---|---|---|---|---|---|
| 25 | `TMP-23-0004` | Dilani | `Review & Optimise 5 eBay IDs with No Sales in the Last 3 Months` | `SUPERSEDED` | `BP-712902` |
| 26 | `TMP-23-0005` | Theepana | `Review & Optimise 5 eBay IDs with No Sales in the Last 3 Months` | `SUPERSEDED` | `BP-712903` |

**There is no `[Listing content]` prefix in the queue.** The titles are
exactly the corrected wording already, so there was nothing to remove
and no cell was touched.

That corrects §1.27, which said the prefix "was typed into the queue".
What can be established: nothing in THIS repository adds it (zero
occurrences outside documentation), and only two database functions
mention it - `fn_job_content_delivery`, which legitimately prefixes
genuine generated-content tasks, and the gate that tests for it. Neither
created these posts; `BP-712902/712903` were written by `TEAM23_QUEUE via
fn_task_submit` at 10:01:24 and 10:03:05. So the prefix arrived **with
the submission input** and the queue has since been corrected and the
rows marked `SUPERSEDED`. Who prefixed it at 10:01 is not visible from
here.

#### `TMP-23-0006` and `TMP-23-0007` DO NOT EXIST

Not in the queue, and no post carries their keys. The real rows are
`0004` and `0005`. Those two IDs have now been named in three briefs and
have never existed; the pair that exists is the pair already held.

#### Requirement 3, and why requirement 4 then forbids publishing

| title | resolved kind | provenance gate | `KIND:GENERAL` | permit |
|---|---|---|---|---|
| `[Listing content] Review & Optimise...` | `LISTING_CONTENT` | **hits it** | outside | CLOSED |
| `Review & Optimise...` (corrected) | none, **0 rules** | **clears it** | **INSIDE** | **CLOSED** |

Removing the prefix does clear the provenance gate - and moves the task
straight into the closed `KIND:GENERAL` scope. **The correction and the
publication are mutually exclusive today**: in the prefixed form a
provenance gate holds it, and in the corrected form `send_permit` holds
it. Requirement 4 says do not publish while the applicable gate is
CLOSED, so publishing is refused. This is the same `LPT-022-L1` blocker
as §1.25-1.27, now reached from the other side.

#### Requirement 6, duplicates: clear

All ten assigned eBay IDs checked against every post for those two
people since 2026-11-01: **0 open posts** for every one of the ten. Each
appears only in a closed (held) post; `162308961886` in two. So no
active duplicate assignment exists and a fresh publish could not collide
with live work.

#### Requirement 5 respected

`BP-712902/712903` are not reused and not republished. Their queue rows
are `SUPERSEDED`, which is consistent: re-running `0004`/`0005` would hit
`source_ref TEAM23-QUEUE-TMP-23-0004/0005`, and
`task_delivery.existing_submission` would recover those very held refs -
exactly the reuse the requirement forbids. New rows with new Task IDs
are genuinely needed, and they are the thing that does not exist yet.

#### Final result: FAIL on delivery

| req | state |
|---|---|
| 1 verify assignments, IDs, instructions, deadlines | **PASS** - Dilani 5 IDs, Theepana 5 IDs, both dated and due 2026-12-04, instructions intact |
| 2 remove only the prefix | **nothing to do** - queue titles already correct |
| 3 confirm kind and check `send_permit` | **PASS** - corrected form is `KIND:GENERAL`, permit CLOSED |
| 4 do not publish while the gate is CLOSED | **honoured** - refused |
| 5 do not reuse the HELD records | **honoured** |
| 6 check duplicates | **PASS** - 0 open posts across all ten IDs |
| 7 publish | **BLOCKED** - gate CLOSED, owner authorization absent |
| 8 verify OPEN in PostgreSQL | **not reached** |
| 9 verify in both My Work Sheets | **FAIL** - nothing published, nothing to see |

Two things, both outside this repository, unblock it: `LPT-022-L1`
passing so `KIND:GENERAL` reopens by its own-tests rule, and new queue
rows for Dilani and Theepana carrying fresh Task IDs.

### 1.29 LPT-022-L1: every proposed mechanism is DISPROVED, mine included

2026-12-04, read only. Handover:
`09_Documentation/LPT-022-L1_ADDENDUM_v_exempt.md`, commit `cf4e814`.
Nothing applied, no gate forced, no permit bypassed, recursion guard
untouched, `mirrors=1` preserved.

#### My own `v_exempt` theory was WRONG

I proposed that the gate skipped its whole quality-and-mirror block via
`v_exempt`. The exemption needs more than a token:

    v_tok := nullif(current_setting('staging_ai.gate_caller', true), '');
    IF v_tok IS NOT NULL AND COALESCE(NEW.created_by,'') ~* ('^'||v_tok) THEN

**`created_by` must BEGIN with the token.** The three tokens are
`LEAD_REVIEW`, `BOARD_MESSAGE_ROUTE` and `EOD`; this test submits
`created_by = 'Prime promise-test'`, which begins with none of them. So
`v_exempt` is false for `LPT-022-L1` **whatever `gate_caller` holds**,
which answers the leak question at the same time.

Confirmed independently: `LPT-022-N1` and `LPT-022-V1` run immediately
after it (`ORDER BY test_id`) at the same `last_run_at` of 05:40:04, and
both returned `HELD` with `Q14 not your allocation`. A gate that was
exempting inserts could not have written those notes.

#### The batch-UPDATE theory was also wrong

Read in full, that branch **does** append the id:

    SET source_ref = v_bt.source_ref||','||NEW.post_id, ...

and the counter's regex matches an appended id. **Both** branches satisfy
the assertion, and §1.27 already showed the fresh-INSERT branch working
in production five times, once for reviewer 139 itself.

#### Ruled out, each with its own query

`lpt_running` occurs **once** in the entire 36 KB function, inside PART F
only. `v_today` is `(now() AT TIME ZONE 'Asia/Colombo')::date`, correct
at 05:40. The gate loads `v_person` from **`v_person_canonical`** - the
same view the test selects its holder from, so there is no mismatch
between what the test picks and what the gate decides on. The
`fn_followup_rungs` reassignment runs only when `v_rev_lvl = 'IS_LEAD'`
and staff 79 is `STL`. The function has **no `EXCEPTION` block**, so a
failing mirror INSERT would abort the statement rather than return
`SENT`. `lead_review_batch_max` is 20 and no reviewer was at the cap.

#### Requirement 3, answered and bounded

The PART F stack test names **only** `fn_leader_promise_run`, so
`fn_lpt_run_scope` cannot match it although its own comment says it runs
the tests exactly as that function does. **The asymmetry is real** and
worth fixing on its own merits: a bank run launched through the scope
runner will not skip a closure the self-test itself caused. It is **not**
this failure - the empty note proves no closed permit was applied - so
widening it will not make the test pass. It is the one fix offered
unconditionally.

#### Requirement 5, answered honestly

**Nothing in the code distinguishes production from the self-test.** Same
`ELSIF`, same five satisfied preconditions, same two working branches,
same `v_today`, same view. The difference lies in runtime state that no
`pg_get_functiondef` or `SELECT` recovers after the fact.

So **no mirror-side patch is proposed.** Guessing inside a `BEFORE
INSERT` trigger that routes work for ~50 people would be irresponsible,
and the brief forbids speculative production changes. What the handover
does instead is reduce the owner's run to four values printed above the
mirror branch - `v_exempt`, the token, `v_rev_id`/`v_rev_lvl`,
`v_bt.post_id` - because everything else is now eliminated.

#### Requirement 7 drafted

`LPT-022-L2` forces the fresh-**INSERT** path (reviewer has no open
same-day APPROVE row), `LPT-022-L3` forces the batch **UPDATE** path via
`setup_sql`; both assert `mirrors=1`. `L3` matters most: today the append
path is exercised only by accident of the hour the bank runs.

#### Still NOT RESOLVED

`LPT-022-L1` FAIL, `KIND:GENERAL` CLOSED, and neither Dilani's nor
Theepana's My Work Sheet shows a task. The remaining steps need an
authorized isolated run and the owner applying the fix; I have no channel
to the `dbhub_mcp` / Prime owner.

### 1.21 MATCH is reachable, and my "no employee types a BP ref" was wrong

Added 2026-12-03, after the requester pointed at one employee's own
Daily Task Register page and said she had submitted her EOD for the
assigned tasks and given all the IDs.

#### The correction

§1.18 recorded that `daily_task` has no BP Ref column and that a search
of every free-text field found none of BP-479516, BP-710252, BP-710256
or BP-710257 - and I concluded that employees do not type refs, so
`MATCH` was unreachable.

The first half stands. The conclusion does not. That search ran at about
**08:50**; at **09:05:55** the same morning the employee edited her
cards and typed them. `daily_task` 5535 and 5537 (work date 2026-12-02)
carry `Task ID: TMP-22-0003 Ref: BP-710252` and `TMP-22-0005
Ref: BP-710257` in `description`, `updated_at 04:35:55+01` =
09:05:55 Asia/Colombo, which matches the "last edited 09:05" the
dashboard shows. So the sample was empty, not the behaviour.

**Both rows now read `MATCH - BP Ref and work description aligned` on
the live team 22 `Three-Source Task Detail`**, written and read back
2026-12-03. The BP-ref route stays the only route to `MATCH`, and the
item-ID substitute key (item 25) stays unapproved and unused.

#### What her sheet now says, and what it does not

She was right that she submitted and that it should show. Measured:

| | |
|---|---|
| EOD Submission Status | **SUBMITTED** |
| Submitted At | 2026-12-03 08:53:39, **LATE** (908 min past the 17:45 cutoff, next calendar day) |
| Work cards / hours | 6 cards, 7.0 h, **65 listing IDs** |
| Assigned Task Count | 9 |
| Claimed Done / In Progress | 5 / 1 |
| Proof provided / missing | 4 / 2 |
| Evidence Verification | **PARTIAL** |

Of her three genuinely assigned tasks due 2026-12-02:

* `BP-710252` - closed on the board with an `amazon.co.uk/dp/...` note,
  ref typed in her EOD -> **MATCH**
* `BP-710257` - closed with an image proof note, ref typed -> **MATCH**
* `BP-710256` ("Analyse Return Orders and Prepare PH Bot Report",
  TMP-22-0004) - **`closed_at IS NULL`, no close note, and no reference
  in any of her six cards** -> stays `REVIEW`

So "100%" is supported for two of the three and **not** for the third,
and the honest answer is the measurement, not the round number. Nothing
was changed to make it read better.

#### A finding about the EOD Summary's own design

`EOD_SUMMARY_EMPLOYEE_HEADERS` says the assigned-versus-reported verdict
is "Decided on LISTING IDS, which both sides genuinely carry -
`daily_task.ids` and the queue row's Instructions".

For team 22 the assigned side carries none. Measured across all seven of
her queue rows, `Instructions`, `Deliverable`, `Acceptance Criteria` and
`Task Title` together name **0 item IDs**, while her EOD lists 65. Her
board posts name none either (`person_board_post.text || detail`, 0
matches for all three tasks due 12-02). So for this team the documented
ID-based comparison cannot run at all, and the BP ref is the only key
that exists. That is why open item 26 matters more than it looked: it is
not a refinement, it is the difference between a verdict and a shrug.

### 1.20 A queue row belongs to ONE person, resolved by name

Added 2026-12-03, on the requester's instruction to match
`CENTRAL_TASK_QUEUE` assignments "primarily using the employee's NAME,
not by relying only on Staff ID or Allocation ID".

#### Why a name, when a name match caused an earlier incident

`identity_bridge.Identity.alloc_name` carries a hard rule: a name is
"never matched on, never bridged on and never used to resolve anybody...
because a name match is how one EOD was already attributed to the wrong
person". That rule is about bridging **id spaces** - somebody who already
has an `alloc_employee_id` must be resolved through `staffUserId`, never
by spelling.

The queue tab is not that case. Its `Assigned To` column holds **a name
typed by a lead and no id of any kind**, so for a queue row a name is not
a shortcut, it is the only key there is. The new
`collector.queue_assignee` therefore resolves names, and keeps the older
rule by being deliberately unclever - see §1.20.3.

#### Three defects, all measured

**1. Every team read TEAM 18's queue tab.** `_collect` called
`rlc.operational_sheet_id()`, which reads `run_live_checkpoint`'s own
module global `DELIVERY`. This module's `set_team` rebinds `TEAM_KEY`,
`CONFIG`, `TEAM_ID` and `STAFF_IDS` - and nothing in `rlc`. Proven by
calling `set_team(t)` then `operational_sheet_id()` for each team and
comparing with that team's own delivery id: **four of five returned team
18's workbook**. So teams 19, 20, 22 and 23 reconciled their own people
against team 18's assignments. `rlc.set_team(TEAM_KEY)` now runs first,
and a guard refuses the read outright if the id still is not the team's
own, because a wrong queue is a silent wrong answer rather than a
failure.

**2. Each queue row was attributed to EVERY member of the team.**
`mine_queue` tested only that `assigned_to` was **non-empty**, never that
it was *this* employee. The name said "mine"; the filter was unfinished.

**3. `reconcile` defaulted the owner to whoever was being processed.**
`staff_id=row.get("staff_id", staff_id)`, in all three queue branches.
The queue has no `staff_id` column, so that default fired on every row.
It is gone, and a test asserts the two-argument form never returns.

Together: `BP-479516`, which has exactly one owner
(`person_board_post.staff_id = 356`), appeared on all five workbooks
under five different people.

#### 1.20.3 What the resolver will not do

* **Exact match on a normalised string.** No fuzzy matching, no edit
  distance, no prefix or substring rule, no initial expansion. Two
  members of *different* teams in the live roster have normalised names
  where one is a strict substring of the other, so any near-match rule
  would swap two real people the moment a row were read against the wrong
  team's roster - which is defect 1. A test pins this with an invented
  pair of the same shape.
* **Normalisation is limited to what cannot change identity**: NFKC,
  non-breaking and zero-width spaces, whitespace collapse, case folding.
  **Punctuation is not stripped**, because `X (Jaf)` and `X Jaffna` are
  not the same string and pretending otherwise is a guess.
* **Every alias is declared by a human**, in the git-ignored
  `config/queue_assignee_aliases.json` (template committed), and keyed to
  a `staff_id` rather than to another name, so it can never chain or
  point at two people. An alias naming a staff id that is not on that
  team is **reported as a configuration error, not obeyed**, and an alias
  can never override a real roster spelling.
* **More than one candidate resolves to nobody.** The first match is
  never taken.
* **A name absent from the team's roster resolves to nobody**, however
  confident it looks; so does an empty cell. There is no fallback to the
  employee being processed.
* **Ids are a check, not the key.** Once a name resolves,
  `verify_against_roster` confirms the staff id against the team's
  registry; a disagreement **downgrades to unresolved** rather than
  letting either side win.
* An unresolved row is **kept and reported**, never dropped and never
  reassigned: `out["queue_unresolved"]`, and the validation column says
  `REVIEW`. `eod_task_validation.classify` now refuses outright to judge
  a task whose `staff_id` is None - without that, it would have matched
  such a task to the cards of an employee whose own staff id is also
  None, and two teams have exactly such a person.

#### What the live data needed

Measured 2026-12-03 from all five queue tabs: **76 rows, 15 distinct
spellings, every one resolved to exactly one roster member, 0
unresolved.** Only two needed a declared alias - a surname-first form,
and a transposed double letter where **both spellings of one person
appear in the same tab**. One more resolved by case folding alone. Team
20's queue held 0 rows, so no alias has been invented for it.

#### Before and after

| Team | queue rows | members | attributions before | after |
|---|---|---|---|---|
| team18 | 28 (own) | 5 | 140 | **28** |
| team19 | 16 | 5 | 140 (team 18's 28 x 5) | **16** |
| team20 | 0 | 4 | 112 (team 18's 28 x 4) | **0** |
| team22 | 12 | 3 | 84 (team 18's 28 x 3) | **12** |
| team23 | 20 | 5 | 140 (team 18's 28 x 5) | **20** |

`after` is measured from five dry runs; `before` is rows x members, team
18's queue for the four teams that were reading it. **616 attributions
became 76**, and team 18 was the only team whose queue was even the right
one.

Sweep of all five renderings: **338 distinct BP references, 0 appearing
in more than one team, 0 carrying more than one staff id.**
`BP-479516` is now one row, staff 356, team 18 only.

Nothing was written to Google, to PostgreSQL or to any My Work Sheet, and
the 09:00 trigger is untouched.

### 1.19 The 09:00 task runs windowless — and what that kill was hiding

Added 2026-12-03, on the account owner's explicit approval ("I approve
fixing the existing 09:00 EOD scheduler using the verified hidden-VBS
launcher pattern… Do not create another scheduler or modify its 09:00
trigger time").

#### What happened

The 09:00 run started cleanly and was **killed**, not failed:

```
09:01:13   team18 B -> PASS
09:02:35   team19 B -> PASS
09:04:07   team22 B -> PASS
09:04:29   team23 B starting
09:04:36     team23/B attempt 1 rc=3221225786 (7.4s)   <- the log stops dead
```

`3221225786` = `0xC000013A` = `STATUS_CONTROL_C_EXIT`. The task was
registered under `InteractiveToken` executing `run_all_teams_0900.cmd`
**directly**, so a console window existed; a console process gets a
control event when that window closes or its session ends, and dies.
PHASE 2 — A (the previous working day's EOD → `EOD Summary` and the
Three-Source tabs) and A2 (`15-00 EOD Validation`) — was never reached,
so all five leads' tabs kept the previous block all morning while the
scheduler's own Last Run Result was a kill code rather than a business
failure. Same shape as 2026-12-01 (§ the rc=4 incident) and as open
item 19: **an outer signal that does not mean what it looks like.**

#### The change

One field: the task's **Action**. Now
`cscript //nologo run_all_teams_0900_hidden.vbs`, which starts the same
`.cmd` with window style 0 and **waits**, so Last Run Result is still the
run's own worst-outcome exit code. This is the third use of a pattern
already in `automation/` — `run_live_checkpoint_hidden.vbs` (2026-11-17)
and `publish_request_worker_hidden.vbs` (2026-12-02), both of whose
comments name `0xC000013A`. Applied by
`automation/set_0900_task_hidden_launcher.ps1`, dry-run by default, which
exports the pre-change XML to `~/.eod_secrets` and **compares the trigger
before and after**, failing if anything moved. Trigger, principal and
settings were not passed to `Set-ScheduledTask` at all. Read back:
`MSFT_TaskWeeklyTrigger start=2026-11-30T09:00:00+05:30 days=62` —
identical. `-Revert` restores the direct `.cmd`.

**A latent trap was corrected at the same time.**
`install_daily_0900_validation_task.ps1` still had
`$Launcher = run_daily_0900_validation.cmd` — the **single-team** path.
The live action was changed to the all-teams run on 2026-11-30 without
updating the installer, so any `-Live` run of it would have silently
dropped teams 19, 20, 22 and 23 off the 09:00 run *and* restored the
visible console. `run_daily_0900_validation.cmd` is unchanged on disk and
remains the deliberate single-team rollback target.

#### What the kill was hiding, and this is the bigger finding

Even without the kill, **phase A would have failed for all five teams
today.** §1.18 appended `Assigned Task vs EOD Validation` as column 21 of
`Three-Source Task Detail` in code at 08:52:11 — eight minutes before the
09:00 trigger — and §1.18 itself records "Nothing has been written to
Google". The live tabs still carry twenty columns, so the writer does the
right thing and **refuses**:

```
Three-Source Task Detail   REFUSED_HEADER_MISMATCH  +0 ~0  missing ['Assigned Task vs EOD Validation']
```

That refusal makes A return `rc=1`, and A2 is then skipped by design —
"a block built from a failed read would be a confident wrong row". So the
recovery run reads `B PASS / A FAIL / A2 SKIPPED` for team18, team19,
team20, team22 and team23.

**`EOD Summary` was still written and read back for every team**, because
each tab is written independently and only the one mismatched tab was
refused: `+6 ~6 written and read back; 3 date band(s)`. Verified against
the live sheets by `06_QA/read_back_eod_summary.py --all-teams`:
READ-BACK PASS for all five, 2026-12-02 present at the exact roster size
(team18 5, team19 6, team20 4, team22 3, team23 6), one row per employee,
no duplicate `Employee Key`, KPI rows reconciling, and 2026-12-01 and
2026-11-30 still present.

So at 09:13 the EOD recovery was **complete for `EOD Summary`** and **not
complete for `15-00 EOD Validation`**, which A2 would have written.

#### Both halves closed, and the launcher proven in the same run

The column migration landed at ~09:15 (§1.18, open item 28 — `U1` written
and read back on all five tabs), so the run started at **09:14:56 through
the new hidden launcher** was the first that could pass. It did, for every
team:

| team | B | A | A2 |
|---|---|---|---|
| team18 | PASS | PASS (attempt 2) | PASS 09:19:12 |
| team19 | PASS | PASS | PASS 09:20:36 |
| team22 | PASS | PASS | PASS 09:22:04 |
| team23 | PASS | PASS | PASS 09:23:30 |
| team20 | PASS | PASS | PASS 09:24:58 |

`finished rc=0`, and the scheduler's own `LastTaskResult = 0` — **not**
`3221225786`. That is the launcher fix verified the only way it can be:
the run was started with `Start-ScheduledTask` from a short-lived shell,
which is precisely what reproduced the kill every time before.

`15-00 EOD Validation` read back on all five workbooks afterwards, with
2026-12-02 at the exact roster size and every older block intact:

| team | 2026-12-02 | validated at | older blocks |
|---|---|---|---|
| team18 | 5 rows | 09:19 | 10, oldest 2026-11-17 |
| team19 | 6 rows | 09:20 | 3 |
| team20 | 4 rows | 09:24 | none — **this is team 20's first block** |
| team22 | 3 rows | 09:21 | 3 |
| team23 | 6 rows | 09:23 | 3 |

team20's tab held **no dated rows at all** before this run, so A2 had
never completed for that team. It has now.

**Note on A's retry.** team18/A read `attempt 1 rc=1 (37.4s)` then
`attempt 2 rc=0 (32.4s)` — attempt 1 raced the migration. The retry that
saved it is the transient-classification path added 2026-12-01; the 09:05
run got one attempt and no retry. Worth knowing that this run's green is
partly that retry's doing, not only the launcher's.

---

### 1.22 There are THREE My Work layouts, and we could read one

Added 2026-12-03 on the account owner's instruction ("yes reader fix
pannu"). Read-only change: `collector.mywork_sheet` only ever reads.

#### What was wrong

`mywork_sheet` knew a single layout. Measured on the live sheets:

| Layout | Who | Employee col | Ref | Note | Proof | Updated |
|---|---|---|---|---|---|---|
| **v2** | teams 18/19/22/23 + 16 DM | A `MY UPDATE` | **C** | J `MY NOTE` | K `PROOF LINK` | B |
| **v2-evidence** | **Renuha, staff 114** | A `MY UPDATE` | C | **J `Your evidence / reply`** | **none — J carries both** | B |
| **v3** | **staff 36, 144, 324** | A **`MY ANSWER`** | **B** | **J `MY FEEDBACK`** | **none — J carries both** | **none** |

So every one of Renuha Team's four sheets was unreadable: 114 returned
`LAYOUT_CHANGED` and 36/144/324 returned `EMPTY`, all with **0 rows**.

They were not empty. Read raw, they held **34, 3, 6 and 8** BP rows, and
every single open task in `person_board_post` was present on the right
sheet — `open-in-DB missing from sheet: 0` for all four. Renuha's sheet
carried all five of that day's new tasks. **Team 20's My Work evidence
could therefore only ever read `NOT VERIFIED` — for a column caption,
not for anything those four people did or failed to do.**

#### The change

`Layout` — name, caption patterns, required keys, and three honesty flags.
`choose_layout` returns the first layout whose **required captions are all
present**. Columns are still found **by caption, never by position**, and
a sheet matching no layout still returns `LAYOUT_CHANGED`. Nothing guesses
which column is which; the refusal path is unchanged.

**Two things are reported rather than papered over:**

1. `note_carries_proof` — on both new layouts one column holds the note
   *and* the proof. A URL in that cell **is** the proof (that is what the
   employee is told to put there); anything else stays a note. Each row
   carries `proof_from_note=True` and the sheet carries
   `proof_column_separate=False`, because a blank proof here is weaker
   evidence than a blank v2 proof column — the person may have described
   their evidence in words. A consumer that penalises a missing proof must
   say which of the two it saw.
2. `has_refresh_stamp` — v3 has **no `Updated` column at all**, so an
   empty refresh stamp is the layout's answer, not a stale feed.
   `feed_refresh_note` now says exactly that.

**A latent bug fixed in passing:** `parse_csv` read `cols.get("g_detail")`
but `g_detail` was never defined in the column map, so `detail_link` came
back **empty on every task of every sheet of every team**, and
`eod_employee_summary` has been publishing a blank Details Link all along.
Now defined for all three layouts.

#### One regression I introduced and caught

The first version picked the "closest" layout by **fewest requirements
missing**. A v2 sheet whose PROOF column was deleted lacks one requirement
under v2 (`k_proof`) and one under v2-evidence (`j_note`) — so it was
reported as a *v2-evidence* sheet, sending whoever read the message after
the wrong column. An existing test caught it. Now "closest" means **most
captions actually found**, which puts it back on v2 where the real answer
is. Pinned by
`test_a_v2_sheet_missing_its_proof_column_is_still_diagnosed_as_v2`.

#### Verified

`06_QA/tests/test_mywork_renuha_layouts.py`, **13 tests**; suite **3290
passed, 5 skipped**. Live: all four team-20 sheets now `OK` with exactly
the counts measured raw (34 / 3 / 6 / 8), zero open tasks missing. Every
v2 sheet re-read as `layout=v2` with unchanged row counts, **including
Prasath's NOHEAD sheet** (staff 216, `v2`, 15 rows) — the path
`_find_header` was changed on. Nothing was written to any sheet.

**The gap was wider than team 20: SIX employees, not four.**
`Team 22`'s two v3 members were unreadable for the same reason and now
read: **Ilakkiya (198) `v3` 16 rows** and **Mothajini (33) `v3` 10 rows**.
This is a code-level certainty for any v3 sheet before today, not only an
inference from the retry: the old `_find_header` needed `MY UPDATE`, which
a v3 header does not carry, and its NOHEAD fallback needs **3** of
`updated / colour / what to do / when / status` while a v3 header supplies
exactly **2** (`Colour`, `What to do`). So it returned `None` and every v3
sheet read `EMPTY`. Full list repaired: **114** (`LAYOUT_CHANGED`) plus
**36, 144, 324, 198, 33** (`EMPTY`).

**One sheet is unreadable for a reason that is not ours — open item 31.**
Jubista (110, team 22). Narrowed by call type:

```
open metadata    OK   "My Work - Jubista"
worksheet list   OK   ['Untitled', 'NLED Listings to validate']
grid size        OK   (1000, 26)
header A4:L4     APIError [503] The service is currently unavailable
A1:L60           APIError [500] Internal error encountered
single cell      hangs in gspread's 5xx retry loop (>300s)
```

So the file, its tabs and its grid metadata all answer, and **every read
of her cell VALUES fails 5xx** — three separate attempts over ~20 minutes.
That is a Google-side fault on that spreadsheet's data, not a layout, not
a quota and not this reader: a 500/503 is not a 429, and no amount of
waiting cleared it. Her My Work evidence is therefore **unavailable**
today and the 2026-11-18 rule applies — an unanswered source has no rows,
and no rows is not zero rows. It must never be reported as Jubista having
filed nothing.

**A prediction of mine that was wrong, recorded because it changes how to
read a sweep:** nine reads failed in the first pass and I attributed them
to the Sheets **429** per-minute read quota, this project's usual culprit.
On retry eight succeeded and the one failure was a **503**, so at least
that one was a service outage. `APIError` alone does not say which; read
the status code before blaming the quota.

#### What this does NOT fix

The feed writes **oldest-first**, so today's tasks land at the bottom of
the sheet — rows 48-51 of 51 on Renuha's. That ordering is inside
`fn_job_person_sheet_feed_v2/_v3`, owner `mcp_dbhub`. **Open item 31.**

---

### 1.23 The queue offered another team's people, so no task could reach anybody

Asked on 2026-12-03 why Renuha Team's `Central Task Queue` dropdown listed
Utharsika's team. It did. Measured live, the `Assigned To` list on that
tab was:

    Arudchelvi · Abinaya · Utharsika · Jathisha · Yathushan

Those are **team 18's** members. None of team 20's four appeared, and
resolved against team 20's own roster through `collector.queue_assignee`
— the same module §1.20 added, and the one the publish path uses — **all
five returned `UNRESOLVED_NAME_NOT_ON_THIS_TEAM`**.

So the tab offered the lead five values and every one of them was
undeliverable. A row typed with any of them reaches
`run_queue_publisher`, `staff_id` is `None`, and the row is refused:
*"the Assigned To cell does not match any name on this team's roster, so
there is no staff_id to deliver to"*. Nothing is written to PostgreSQL,
no `person_board_post` row is created, and no feed renders it — the task
reaches **nobody's** My Work sheet. That is the answer to "how would this
get to Renuha's team": it could not.

**It did not leak to team 18 either**, which is the one piece of luck
here. `sync_queue_to_board._roster()` starts from `config/team20_pilot.json`,
which carries team 20's four staff ids and no others, so Utharsika's name
had no staff id to resolve *to* in this workbook. Had the clone copied the
pilot config as well as the sheet, picking her name would have published a
team-20 task to a team-18 employee.

#### The cause is a literal written once at build time

`build_team18_workbook._dv` writes the list as a quoted literal —
`'"' + ",".join(names) + '"'` — with the prompt "One of the five Team 18
members." Team 20's workbook was cloned from team 18's, so it inherited
that literal and nothing has ever rebuilt it. The same shape produced the
Publisher defect recorded in `set_queue_publisher_dropdown.py`'s
docstring, for the same reason.

#### Measured on all five teams, not just the one asked about

| Team | options offered | resolve to nobody | roster members not offered |
|---|---|---|---|
| team18 | 5 | 1 — `Abinaya` | `Abinayaa` |
| team19 | 6 | 3 — `Sarbavi`, `Tharsika Jaffna`, `Mathumathy` | `Sarbavi B`, `Tharsika (Jaf)` |
| **team20** | 5 | **5 — all of them** | **all four** |
| team22 | 3 | 0 | — |
| team23 | 6 | 1 — `Neethira Bens` | — |

Only team 22 was correct, and only because adding a member there happened
to go through a script that rebuilt the list. The other four drifted in
three different ways: a clone (20), a spelling the roster does not carry
(18, 19), and a real member the registry cannot map at all (19, 23 —
`unresolved_members`, no `ph_holder_staff_map` row, so no staff id to
deliver to; item 7 and item 14's family).

#### The change

`automation/set_queue_assignee_dropdown.py`, built on the publisher
script's pattern: dry run by default, backs the old rule up to
`03_Data/`, writes one `setDataValidation` over exactly the rows that
already carried a rule, and reads the list back.

The options are **computed from `queue_assignee.build(...).members`** —
the resolver that reads this column — so the dropdown cannot drift from
the gate in either direction. Before anything is sent, every name it is
about to offer is re-resolved through that resolver and a single failure
refuses the whole write. A person in `unresolved_members` is deliberately
**not** offered and is printed as a blocker instead: offering them lets a
lead assign work that is then refused, and their missing bridge row is a
human confirmation, never a name match.

Applied to team 20 only, and verified by read-back:

    current list : ['Arudchelvi','Abinaya','Utharsika','Jathisha','Yathushan']
    new list     : ['Renuha','Shanthini','Tharshana','Vaishnavi']
    read back    : ['Renuha','Shanthini','Tharshana','Vaishnavi']
    dropdown set : True

Two more columns on that same cloned tab were wrong in the same way, and
the existing scripts fixed one of them:

* **`Publisher`** offered `Utharsika, Sathees, MD, Discord, SYSTEM` —
  **not one of them is an approved publisher for team 20**, where the only
  authorised publisher is Renuha. So even a correctly assigned row had no
  valid publisher to pick, and `tq.resolve_publisher` would have refused
  it at the gate. `set_queue_publisher_dropdown.py --team team20 --apply`
  set it to `['Renuha','SYSTEM']`, read back.
* **`Objective`** is **free text on team 20** where team 22 has a
  dropdown. That is the one column where a filled-in wrong value is
  expensive: `OBJ-9` reads `OK` in the tab's own `Required Fields`
  formula, trips MD-094 Q19 at the gate, and the task is accepted into
  `person_board_post` and closed in the same instant with `QUALITY_HOLD`,
  invisibly. That is how `BP-294275` was lost. `set_queue_objective_dropdown.py`
  is ready and its dry run is clean (0 existing values the gate would
  hold) — **the apply was refused to the agent as a destructive action**
  and needs the account owner. Carried as item 33.

#### Does a task published here now reach PostgreSQL? Measured, not assumed

Asked immediately after the dropdown fix. The worker side is ready and
the sheet side was not.

**Ready, verified live 2026-12-03:** `Team20_Publish_Request_Worker` is
`Running` in LIVE mode, its heartbeat is seconds fresh
(`state: idle`, `14:20:50`), `--status` reports `writes permitted True`,
`approved publishers ['Renuha']` and **`BLOCKERS on live publishing:
none`**. The idempotency key is `TEAM20-QUEUE-<Task ID>`, `owner_bot`
`TEAM20_QUEUE` — this team's own namespace, not team 18's.

**How fast, when it works:** team 22's `Publish Requests` tab carries the
only end-to-end evidence in the system. `TMP-22-0001` requested
`2026-12-01T14:44:04`, processed `14:44:12` → `BP-690381`. **Eight
seconds.** So "udana" is accurate once a request exists: the worker polls
every 20 s and `fn_task_submit` answers in one pass. That tab also holds
the two rejections before it, and the second reads *"Illakiya is not a
Team 18 …"* — the same wrong-team family as the dropdown defect above.

**What was missing:** team 20's `Publish Requests` tab holds **a header
row and nothing else** — not one request in its lifetime, and the
worker's last pass read 0. The cause is not the worker and not the gates:
`generate_team_apps_script.TEAMS` covered **19, 22 and 23 only**, under
the note *"Team 20 … has no pilot config and no workbook, so it is absent
here rather than half-supported"*. That was true when written and has
been false since 2026-12-02. So Renuha's workbook had no `Publish`
menu and no queue validator: there was no button to press, and nothing
could append a `PUBLISH_REQUESTED` row for the ready worker to find.

Team 20 is now in `TEAMS` and its five files are generated —
`team20_appsscript.json`, `team20_checkpoint_config.gs` (`teamId: 20`,
`TMP-20-`, `TEAM20-QUEUE-`), `team20_queue_validation.gs`,
`team20_queue_request.gs`, `team20_queue_validation_menu.gs`. Derived from
the team 18 source by the declared substitution table, so
`test_queue_rules_gs_parity` polices their rules too; the only `Team 18`
strings left in them are the two provenance comments. The suite's
per-team parametrisation now covers four teams: **3340 passed, 5 skipped**.

**Three things still stand between a typed row and a `BP-` ref**, and
none is code:

1. **Nobody has installed those files.** They are generated into
   `09_Documentation/`; the lead pastes them into the workbook's bound
   Apps Script project. This machine cannot do it — the Apps Script API
   is unreachable from here (item 24) — and until it is done the tab
   still cannot be written.
2. **The Task ID must be typed by hand.** `task_id_prefix.issuing` is
   `MANUAL_ONLY` for this team: the issuer reads and reports, it writes
   no cell, and no `TMP-20-` id has ever been issued.
3. **`Objective` is still free text** (item 33). With the menu installed,
   this is the one remaining way to lose a task invisibly.

Until step 1 happens, item 21's closing recipe — "the lead types one
queue row and clicks Publish" — had no button to click. That is corrected
in item 21.

#### What this does NOT fix

* **Rows already typed with an old spelling stay unresolved.** `Abinaya`
  for `Abinayaa`, `Tharsika Jaffna` for `Tharsika (Jaf)`. Those are for a
  human to declare in the team's git-ignored alias file, one spelling to
  one staff id. This stops the *next* row being typed wrong; it does not
  reinterpret an existing one, and a near match is still never accepted
  as identity.
* **The other three drifted teams are untouched.** 18, 19 and 23 each
  have options that resolve to nobody. The script is ready for them; a
  write to three more leads' live workbooks is the account owner's call.
* **A dropdown is help, not enforcement.** A pasted cell still carries
  anything, and the publisher re-resolves the name regardless.

Verification: 8 new tests in `06_QA/tests/test_queue_assignee_dropdown.py`
(all names invented), including that another team's names are reported
unresolvable, that an ambiguous name is never offered, and that the alias
file used to compute the list is the one
`run_three_source_checkpoint` reads. Suite **3307 passed, 5 skipped**.

### 1.24 Every team's EOD is now validated the same evening, and the first live run was put to sleep

Requested 2026-12-04 (session of 2026-12-03 evening): *"ph odathu all team
members odathum eod validate panrathu 17.55 ku run aagaanum"* — every
team's EOD validated the same evening, not the next morning.

#### What was actually true before

The only PH EOD validation registered on this machine was phases **A** and
**A2** of `run_all_teams_0900.py`, and both read the **previous** working
day. So Wednesday's EOD was first validated on Thursday morning, and a
lead who opened the workbook on Wednesday evening was reading Tuesday's
figures. Two older single-team tasks existed and were **Disabled**:
`Team18_EOD_Validation_1500` (last ran 2026-11-24) and
`Team18_Assignment_QA_0900` (2026-11-30), both superseded by the one
all-teams morning run.

#### 17:55 is not a new business time

It is the already-approved `1745` checkpoint — the assigned-task vs
PH-register reconciliation — run at the minute `collector.checkpoints`
already documents for the scheduler:

| | |
|---|---|
| **cutoff** | each team's own `reconciliation_cutoff`, **17:45**, measured per team: `APPROVED` for team18 (Apirame 2026-11-25T12:31:27+05:30), team19/22/23 (2026-11-30) and team20 (2026-12-02). `live writes True` on all five. **Superseded 2026-12-04 by 17:15 — §1.30.** |
| **scheduler** | **17:55**, the value `Settings.reconciliation_run_at` documents, ten minutes clear of `Team18_Central_Queue_Publisher_1745` because the Sheets quota counts requests per minute per user. **Superseded 2026-12-04 by 17:15 — §1.30.** |

Because 17:55 is **after** the cutoff, no `--force` is needed and nothing
is read early — `run_three_source_checkpoint` still refuses a 1500 or 1745
checkpoint before its cutoff, and `cutoff_for('1745')` still **raises** for
a team that records no `approved_by`/`approved_at`. The new runner reports
and skips such a team rather than measuring it against a borrowed time.

#### What was built

* **`automation/run_all_teams_1755.py`** — phases **A then A2 for TODAY**,
  every approved team, reusing `run_all_teams_0900`'s own `load_config`,
  `run_phase`, pacing and rc vocabulary so there is **one** definition of
  each. **Phase B is not run**: B is the 09:00 assignment snapshot, and a
  17:55 reading of it would either be relabelled 09:00 or become a second
  snapshot nobody approved.
* `_phase_cmd` gained an optional `date`. Omitted, the morning run behaves
  exactly as before (`--eod-previous-day`, no `--date`); given, phase A
  runs `--checkpoint 1745 --date <d>` and A2 `--date <d>`. The two are
  mutually exclusive in the checkpoint itself, so only one is ever built.
* **`run_all_teams_1755.cmd` + `run_all_teams_1755_hidden.vbs`** — the
  hidden-launcher pattern from the first day rather than after the
  incident, because an evening job is the most exposed of all.
* **`Team18_All_Teams_EOD_1755`** registered Mon–Fri 17:55, Interactive /
  Limited, `IgnoreNew`, `StartWhenAvailable`, `WakeToRun`, limit PT1H —
  the same principal and settings as the 09:00 task.
* **The 09:00 run is unchanged** and still does B, A and A2 for the
  previous working day. That is deliberate: it is the safety net for an
  evening this run fails or the PC is off, and it is idempotent —
  `history_block.merge` replaces the block for the date being written and
  keeps every other date.

#### The first live run, measured: nothing hung, the PC slept

`Team18_All_Teams_EOD_1755` was started at 17:59:29 on 2026-12-03.

```
17:59:45  team18 A  rc=0 (30.8s)   PASS   live
18:00:19  team18 A2 rc=0 (12.2s)   PASS   live
18:00:41  team19 A  starting
18:01:11  Kernel-Power 42: "The system is entering sleep"
05:59:33  Power-Troubleshooter 1: returned from a low power state
          -> subprocess.TimeoutExpired after 1800s, UNCAUGHT
```

Two separate findings, and neither is the one it looked like:

1. **team19's phase A was never broken.** Re-run as a dry pass at 06:01 the
   next morning it returned **rc=0 in 12 seconds**. The machine went to
   sleep 30 seconds into the phase and froze the process for twelve hours;
   the 1800-second timeout fired the instant it thawed. The AC idle
   timeout is **30 minutes** and a background scheduled task does **not**
   reset Windows' idle timer, so a 17:55 start is structurally exposed:
   by then nobody is touching the PC and the countdown is already running.
2. **`run_phase` did not catch `TimeoutExpired`**, so it left `main()` as a
   traceback. team19 was never recorded and **team22, team23 and team20
   never ran at all**. The docstring's promise that "one team's failure
   does not stop the others" was true for a non-zero exit and **false for
   a hang** — which is the failure mode a scheduled job actually meets.
   This was a pre-existing defect in the **morning** runner too; the
   evening run only exposed it.

#### What was changed because of it

* `run_phase` catches `TimeoutExpired`, keeps whatever the phase had
  already printed, records `RC_TIMEOUT = -1` (negative, so it can never
  collide with a real exit code) and **carries on with the next team**. It
  is not retried: the phase has already held the run for its full timeout.
* `RC_MEANING[RC_TIMEOUT] = (FAIL, "timed out - the phase never returned")`,
  and `exit_code_for` maps it to **1** for the scheduler, because Windows
  would report a negative exit as `0xFFFFFFFF` and nobody would know a
  phase hung.
* `keep_system_awake` holds `ES_CONTINUOUS | ES_SYSTEM_REQUIRED` across the
  **whole** evening loop — not per phase, because the 22-second gap
  between phases is exactly when an already-counting idle timer fires. It
  is released afterwards, it never fails the run, and it does **not**
  override a sleep the user chooses, a lid close or a shutdown. Those stay
  the user's decision, which is why the 09:00 safety net is kept.
* `WakeToRun` on the task, so a PC already asleep at 17:55 is woken.

#### What this does NOT fix

* **2026-12-03's EOD was live-validated for team18 only** by the evening
  run. The other four were closed the next morning — by the 09:00 run, as
  designed. Measured on the live tabs at 09:10 on 2026-12-04, column A of
  `15-00 EOD Validation`:

  | team | latest block then | validated at |
  |---|---|---|
  | team18 | **2026-12-03** | 2026-12-03T18:00:07 — the evening run |
  | team19 / team22 / team23 / team20 | 2026-12-02 | 2026-12-03T09:20–09:24 |

  **The safety net worked, and an agent reading one field concluded it had
  not.** The PC slept 08:31:32 and resumed 09:03:38, so the 09:00:30
  trigger was missed; `Team18_Daily_0900_Validation` carries `WakeToRun =
  False` and could not wake it. But `StartWhenAvailable` launched the run
  **6 minutes after resume, at 09:06:36**. At 09:05:28 — one minute before
  that — `Get-ScheduledTaskInfo` showed `LastRunTime 2026-12-03` and
  `NextRunTime 2026-12-07`, and **`NextRunTime` was read as proof the day
  had been skipped**. It is not: it is the next *scheduled* occurrence and
  says nothing about a missed one still pending. The run was in fact
  already due to start and then ran for ~20 minutes.

  **The cost of that misreading was real.** A recovery pass was started at
  09:06:59 for the four teams, so two runs were reading the same five
  workbooks on the same account at once, and the Sheets read quota —
  counted per minute per user — was exhausted: team22's phase A took
  `APIError [429] Read requests per minute per user` on all three attempts
  (09:11, 09:12, 09:13) and FAILED, A2 was correctly skipped, and it had to
  be re-run alone at 09:19. Nothing was corrupted (both passes write the
  same date and `history_block.merge` replaces only that block) but the
  recovery was redundant and it broke a team that would otherwise have
  passed. **Before starting a pass by hand, check the other run's `State`,
  not its `NextRunTime`.**
* A **shutdown** or a user-chosen sleep before 17:55 still means no evening
  run. `WakeToRun` wakes a sleeping PC; it cannot wake a powered-down one.
* Nothing here changes what the EOD validation concludes. The cutoffs,
  rosters, `source_gate` and the `NOT VERIFIED` rule are untouched.

Verification: 20 new tests in `06_QA/tests/test_all_teams_1755.py` —
including that phase B is never run in the evening, that the default work
date is today and not the previous working day, that the morning run's
command is byte-for-byte unchanged when no date is given, that a team with
no approved cutoff is skipped rather than borrowed, that a `TimeoutExpired`
does not propagate and is not retried, that the remaining teams still run
after one times out, and that the scheduler never sees a negative exit
code. Suite **3360 passed, 5 skipped**.

### 1.30 The PH evening EOD moved to 17:15, and the cutoff had to move with it

Requested 2026-12-04: *"ph oda all team sheet um eod vanthu 17.15 ku eod
script run aaganum"* — the PH all-teams EOD script to run at **17:15**
instead of 17:55.

#### The trigger could not be moved on its own

Two guards, both deliberate, both already in the tree:

* `checkpoints.load` refuses a `run_at` **earlier** than its cutoff —
  *"a run cannot pin a snapshot to a time it has not reached"*
  (`test_a_trigger_before_the_cutoff_is_refused`);
* `run_three_source_checkpoint.py:267` refuses a `1500` or `1745`
  checkpoint before its cutoff unless `--force`.

So a 17:15 trigger against a 17:45 cutoff was buyable only with `--force`,
which would read the day 30 minutes early **and label it a 17:45 reading**.
That is the opposite of what the 17:45/17:55 split was built to prevent.
The honest form of the request is to move **both** values and record who
asked, so **cutoff and trigger are both 17:15** in all five PH configs.

`run_at == cutoff` is explicitly permitted (`test_run_at_may_equal_the_cutoff`).
A team read minutes after 17:15 still labels itself `LATE VERIFICATION: read
N min AFTER the 17:15 cutoff`, so no reading claims a precision it lacks.

#### What was changed, exactly

| | |
|---|---|
| `config/team{18,19,20,22,23}_pilot.json` | `reconciliation_checkpoint.time` `17:45 → 17:15`; `run_at` `17:55 → 17:15`; `approved_by` / `approved_at` rewritten to the requesting user and `2026-12-04`; the superseded 17:50 and 17:45/17:55 records kept in `_approval_history` |
| `Team18_All_Teams_EOD_1755` | trigger `17:55 → 17:15`, via `Set-ScheduledTask -Trigger` alone. Action, principal, `WakeToRun`, `StartWhenAvailable`, `MultipleInstances` and `DaysOfWeek 62` are the originals, re-read afterwards. The task **name** is unchanged |
| `run_all_teams_1755.py` | the trigger minute is now **read** from `Settings.reconciliation_run_at` and printed, instead of a `17:55` literal in the log line |
| tests | `test_the_live_repository_config_is_the_approved_1745`, `test_the_trigger_avoids_the_publisher_minute`, `test_management_signoff_is_recorded_as_pending`, `test_the_eod_reporting_cutoff_was_not_touched`, `test_dm_task_report`'s isolation test |

**Apirame approved 17:45, was not asked about 17:15, and is not recorded as
approving it.** `test_management_signoff_is_recorded_as_pending` now fails if
the approver field credits Apirame with any time other than 17:45, and
`management_signoff` stays `PENDING` — the requester's instruction is an
operational approval and is not written as a management sign-off.

#### What it costs — measured, not estimated

1. **The evening reading closes 30 minutes earlier.** An EOD filed between
   17:15 and 17:45 is not in that evening's reconciliation. It is **not
   lost**: the next working day's 09:00 run reads the same work date as its
   phase A and `history_block.merge` **replaces** that date's block, so the
   late filing lands the following morning.
2. **No timeliness verdict moved.** The `eod_checkpoint` deadline is still
   15:00; lateness is measured against that, not against this cutoff.
3. **No quota cost, and the figure that said otherwise was mine and wrong.**
   17:15 shares a minute with nothing (measured 2026-12-04: the other
   evening Sheets triggers are 17:25, 17:45 and 17:55). Before the run I
   wrote that five teams of A+A2 take ~13 minutes and would therefore run
   through 17:25 — that extrapolated from the 09:00 run, **which also
   carries phase B**. The real figure: **17:15:01 → 17:21:38, 6m37s**,
   58–65 s per team, all ten phases PASS on attempt 1, **no 429**. The run
   ends about three minutes before 17:25. The margin is thin: one more team,
   or one phase that retries, puts the tail inside the minute where
   `Team18_Central_Queue_Publisher_1745` and `DM_Dashboard_EOD_1755` each
   carry a second trigger. 17:55 had the opposite shape — a clean start that
   shared its minute with `eBay_EOD_Validation_1745`. The ceiling is real
   (`team23_publish_worker.log`: six 429s between 09:04 and 09:18), so the
   bounded backoff (20s, 40s, then skip that phase) stays the absorber.
   **If the overlap ever starts costing phases, the fix is moving one of the
   three jobs — an approval decision, not a quieter report.**

#### Two things the first 17:15 run exposed, neither of them the new time

**1. `0xC000013A` on this task does NOT mean the run stopped.** Task
Scheduler logged event **201**, *"successfully completed … with return code
3221225786"*, at **17:15:57** — 57 seconds into the run — and
`LastTaskResult` read the kill code. The run had **not** died: the `cscript`
launcher had, while the `cmd` and `python` beneath it carried on detached
and finished every team. `WScript.Quit shell.Run(cmd, 0, True)` is meant to
wait, and here it did not survive to. I reported the evening as dead on that
exit code, then proved otherwise from the work itself — one live `python`
PID started 17:15:01, and `starting the PH evening EOD run` appearing
**once** in the log while `PASS` lines kept arriving. **After a
`0xC000013A`, look for the process and count the started blocks before
concluding anything, and do not restart**: two `--live` runs on the same
five workbooks against a per-minute quota is a worse outcome than the one
being recovered. A second instance was suppressed here only by
`MultipleInstances = IgnoreNew`.

**2. The test suite was writing fabricated `PASS` blocks into the
production evidence log.** `test_all_teams_1755.py` calls `main()` nine
times with `run_phase` mocked, and `main()` appended its summary to
`%LOCALAPPDATA%\ph_all_teams_1755_summary.log` unconditionally. Blocks
stamped **16:47:29** and **17:15:42** on 2026-12-04 each claim all five
teams `PASS` for today with `elapsed 0.0s`, and no run happened at either
time; 17:15:42 landed *inside* the real run, so the two logs disagree about
the same evening. `run_all_teams_0900.py` had the same defect. Both now
refuse to write while `PYTEST_CURRENT_TEST` is set unless a test names its
own directory in `PH_RUN_SUMMARY_DIR`, pinned by
`test_a_test_run_never_appends_to_the_production_summary_log`, which also
exercises the writer through that variable so the guard is not merely a
disablement. **Blocks in that file dated before 2026-12-04 17:20 with
`elapsed 0.0s` on every team are test artefacts, not runs.**

#### Verified

**The first 17:15 run is done, live, and PASSED for every team.** Triggered
by the scheduler at 17:15:01 for work date 2026-12-04, `rc=0` at 17:21:38:

```
team     A       A2      overall     elapsed
team18   PASS    PASS    PASS        65.2s   17:15:01 - 17:16:07
team19   PASS    PASS    PASS        61.4s   17:16:29 - 17:17:30
team22   PASS    PASS    PASS        59.0s   17:17:52 - 17:18:51
team23   PASS    PASS    PASS        64.3s   17:19:13 - 17:20:17
team20   PASS    PASS    PASS        58.6s   17:20:39 - 17:21:38
```

This is the first all-teams evening run to finish: the 2026-12-03 one was
slept on after team18 (§1.24). PASS here still means only that the phase ran
and its writes were read back — unresolved identities stay `NOT VERIFIED`.

Also verified: `cutoff_for('1745')` returns `17:15` for all five teams and
`reconciliation_approved` is `True` on each; `--status` prints
`trigger 17:15 Asia/Colombo` and `cutoff 17:15` per team; the re-timed task
reports `State Ready`, `DaysOfWeek 62`, `WakeToRun True`. Suite **3507
passed, 5 skipped, 0 failed** after the summary-log guard was added.

One honest caveat on that number: an earlier run of the same suite reported
`3490 passed, 1 failed` —
`test_verify_ebay_delivery.py::test_reading_an_employee_sheet_refuses_while_the_layout_is_unverified`,
message *"no sheet_id recorded for staff 242"*. It passed on the next run
with no change to that file or its subject. **So it is order- or
state-dependent, not green**, and it is an eBay registry concern unrelated
to this change. Recorded rather than papered over; **not investigated
here**.

### 1.31 The PH Workspace reads five workbooks, and three things had to change first — IMPLEMENTED 2026-12-10

All five PH teams (18, 19, 20, 22, 23) are now configured sources for the
**PH Workspace dashboard**, and each is read from its own workbook. Nothing
about the **publishing** schedules changed; see "What this does NOT touch".

#### Where the configuration lives, and why not `config/sheets.json`

The dashboard reads group ids through `department_eod.sheet_registry`, which
honours `DEPARTMENT_EOD_SHEETS_JSON` (inline) before
`DEPARTMENT_EOD_SHEETS_FILE` before `config/sheets.json`.

* **Production** carries the five ids in the Vercel Production secret
  `DEPARTMENT_EOD_SHEETS_JSON` (387 bytes, five groups, five distinct ids).
* **This workstation** carries them in
  `~/.eod_secrets/department_eod_sheets.json`, outside the repo.

`config/sheets.json` was deliberately **not** created. The live EOD
publisher (`automation/publish_to_sheets.py`) reads that same file, so
writing it to configure a dashboard would have handed the publisher five
ids it did not have before. Two concerns, two files.

Each id was taken from that team's own `~/.eod_secrets/teamNN_delivery.json`,
which carries `approved_by` / `approved_at` provenance. **No id is shared
and none is inferred**: `sheet_registry` refuses a duplicate and has no
default, because the only id available to fall back on would be another
team's.

Provenance as recorded in those files:

| Team | Lead | `approved_by` | `approved_at` |
|---|---|---|---|
| 18 | Utharsika | Account owner (Yarl PH Team 18 operator) | 2026-11-19 |
| 19 | Thuwaraga | Apirame, written instruction | 2026-11-30 |
| 20 | Renuha | Account owner, written instruction 2026-12-02 | 2026-12-02 |
| 22 | Jubista | Apirame, written instruction | 2026-11-30 |
| 23 | Jasmini | Apirame, written instruction | 2026-11-30 |

Team 20's instruction says *"Management approval has now been granted"* but
**names no approver**, so it is the account owner's own authorisation on the
same basis as the other three — **not** a named management sign-off.

#### Why configuring them was not enough: four defects, none visible

Every one of these was dormant only because Team 18 was the single
configured team, so `team.can_open` was false for the other four and the
code path never ran. Configuring a second team would have published a page
that looked perfect and was wrong.

1. **One workbook for everybody.** `ph_workspace` called
   `ph_sheet.cached(store=store)`. `cached` defaults to Team 18's
   `SHEET_ID`, and `cache_store.active_store()` returned one cache for all
   callers. Every team would have shown Team 18's assignments, EOD summary
   and 15:00 validation beside its own roster. The view now takes the id
   from the registry and namespaces the cache per team — one file, or one
   shared-cache key, per workbook.

2. **A 500 on two of the five teams.** `ph_report.build` ran
   `int(staff_id)` on the raw cell. Thuwaraga's sheet holds
   `NOT_VERIFIABLE` and Jasmini's holds `NO ID` in `Canonical Staff ID` —
   sentinels those sheets write on purpose — and each raised `ValueError`
   straight out of the view.

3. **An empty page on two more.** Renuha's and Jubista's staff ids are
   numbers but not Team 18's, so every row was filtered out and the page
   showed nothing, with no error. That reads as *"this team filed
   nothing"*, which is the one reading this project forbids.

4. **A colleague's name on the wrong team's page.** `roster_absent` was
   built from Team 18's `(id, name)` pairs whatever workbook was open, so
   Thuwaraga's page would have named Utharsika, Arudchelvi, Abinayaa,
   Jathisha and Yathushan as absent from *her* Sheet's record.

#### The roster rule, and what is still undefined

`ph_report.build` now takes `roster`, this team's approved
`(staff id, name)` pairs, and `ph_report.roster_for(team)` supplies it.

**Only Team 18 has approved canonical staff ids.** `config/teams.json` says
so in its own provenance note: *"sub_team and expected_staff_ids are only
known for team 18 ... For the other teams they are null until checked
against staging_ai."* That has not been done, and **no roster was invented
to fill the gap**.

So an empty roster means **do not filter, and say so** — never "filter
everything out". The page carries a note naming why the ids are unknown,
`PhReport.roster_filtered` is `False`, and nobody is reported absent.
`roster_for` is all-or-nothing on purpose: a roster missing one person's id
would hide that colleague's rows while reporting the team as complete.

**Open item.** Resolving teams 19, 20, 22 and 23 against `staging_ai` is
owed. Until it is done, those four tabs are the workbook's own rows,
unchecked against an approved roster, and say so.

#### The workspace was dropping every statement the report made

`ph.html` includes the data-quality panel with `notes=report.notes`.
`ph_workspace.html` included the same panel with only the workspace's own
notes, so everything `ph_report` computed was dropped: the unverified
cutoff, who is absent from the Sheet, which tabs the detail came from, and
the roster note above. Verified on production before the fix — the
Thuwaraga EOD Summary tab rendered six of her own employees with exactly
one note, and the roster note was not among them. The view now merges them.

#### Verified, on the live workbooks and on production

Read directly from Google, one team at a time with a bounded backoff and a
pause between teams (the per-minute read quota is shared with six publish
workers polling every 20 seconds; **no production worker was stopped**):

| Team | Workbook title names | Rows for 2026-12-09 | Roster | Another team's people |
|---|---|---|---|---|
| 18 | Utharsika | 5 | filtered, 5 approved ids | none |
| 19 | Thuwaraga | 6 | not established | none |
| 20 | Renuha | 4 | not established | none |
| 22 | Jubista | 3 | not established | none |
| 23 | Jasmini | 6 | not established | none |

All five answered all five dashboard tabs. An earlier probe reported team20
and team23 as `404 SpreadsheetNotFound`; re-probing after the 09:00 run had
finished returned both as readable with their own titles, so **those 404s
were read-quota artifacts, not permission failures or wrong ids**.

Then 119 authenticated checks in a real browser against the production
alias: 25 team×tab combinations, each rendering, each marking the right
current tab, each naming its own lead, and each compared against every
other team's roster with the team selector removed from the page (the
selector names all five leads by design, which is a team picker and not
leaked data). Plus the roster note present on four teams and absent on
Team 18, search behaviour, the MD-067 field, and 1024px / 390px with no
horizontal overflow and no JavaScript error.

Jasmini's workbook reports **six** people where `config/teams.json` lists
**five**. Recorded, not reconciled: the roster file is the approved
document and changing it is not a dashboard concern.

#### What this does NOT touch

* No publishing schedule, trigger, cutoff or `--live` flag.
  `Team18_Central_Queue_Publisher_1745` still carries **no `--live`** and
  remains a dry run.
* No `config/sheets.json`, so `automation/publish_to_sheets.py` is
  unchanged.
* No `collector/` module, and the scheduled automation runs from a separate
  checkout that contains no `department_eod/` at all.
* `ph_report.ROSTER` and Team 18's behaviour are unchanged and asserted.

#### Enforced by

* `06_QA/tests/test_all_five_teams_configured.py` — 17 tests: per-team id
  resolution, no shared id, `cached` passing the id it is given, one cache
  file and one cache key per team, a namespace that cannot climb out of the
  cache directory, and the view wiring pinned as source.
* `06_QA/tests/test_ph_report_per_team_roster.py` — 24 tests: every
  sentinel id, the empty-roster behaviour, the note's wording, that no name
  from another roster can reach a page, and that only Team 18 has
  `expected_staff_ids`.
* The PH workspace tests no longer read whichever `config/sheets.json`
  happens to exist on the machine, which is what made three behaviour tests
  depend on the environment.

Full suite 4486 passed, 42 skipped, 2 failed — both pre-existing and
confirmed failing on a clean tree:
`test_dm_matches_utharsika_tabs.py::test_the_reference_still_matches_the_live_team18_sheet`
(Team 18's live `EOD Summary` header changed from `Summary Key` to
`Employee Key`, so the reference in that file is stale) and
`test_live_team18.py::test_every_url_comes_from_the_registry_and_none_is_composed_by_hand`
(needs `config/team18_mywork_sources.json`, which is git-ignored and absent
on this checkout). Neither is investigated here.

#### Still owed — the Developer Standard records, which are NOT drafted here

D2 must be written by the developer without an LLM, so it is not drafted in
this file. D1's dated binary record and the S-series operational results
are the developer's to file.

### 1.32 Add Task could never have saved a row, and `Value £/week` could not take `NOT_MEASURED` — FIXED 2026-12-10

#### The header row was assumed to be row 1

`sheet_writer.append_task` read `worksheet.row_values(1)` and called it the
header. The live Team 18 `Central Task Queue` puts a title banner on row 1
(*"Yarl PH - Utharsika Team Central Task Queue & EOD | Tab 1 of 8 — task
entry..."*), the NOT VERIFIED notice on row 2, a blank row 3, and the
twenty columns on **row 4**.

So the writer compared the twelve required columns against one banner
sentence, found all twelve "missing", and refused every write. **The PH
Workspace Add Task form had therefore never saved a row to the real
workbook.** It refused safely rather than writing to the wrong columns,
which is why it was never noticed.

`_find_header` now scans the first ten rows in a **single** `get_values` —
the Sheets quota counts requests — and takes the row carrying the columns.
A workbook with no banner still resolves to row 1. The append is anchored
with `table_range=f"A{header_row}"` so the banner rows cannot be mistaken
for the data block.

#### The row number came from a column that new rows leave blank

`row_number = len(worksheet.col_values(1))`. Column A of that tab is
`Task ID`, which a new row leaves **blank by design** — the publisher
issues it. So the count returned the last row that already had an id, and
the read-back would have verified **a different employee's task** and
reported it as confirmation of this one.

It now comes from Sheets' own `updatedRange`. When that cannot be parsed
the result is `FAILED`, not `REFUSED`: the append has already happened, and
`REFUSED` would tell the operator nothing was written and invite a second
attempt, which is how a duplicate is made.

#### `Value £/week` was rendered as a number field

MD-067 Q2 accepts three different answers, and `queue_rules.is_value_stated`
is the rule: an amount above zero, a stated time saving (`30 minutes`,
`2 hrs`), or `NOT_MEASURED`. The form rendered
`<input type="number">`, which **cannot submit any of the two non-numeric
answers**. A task whose saving is genuinely not measurable could not be
created at all, and `0` is refused by the rule — correctly.

The field now has its own kind, renders as `type="text"` with
`inputmode="decimal"`, and offers the accepted non-numeric answers as
`<datalist>` suggestions. **The business rule is unchanged**:
`is_value_stated` still decides, and zero is still not a value.

#### The approved write test

Apirame relayed on 2026-12-10 that **Suman approved the previously proposed
Team 18 test task** — that exact twelve-field payload, to Team 18's
`Central Task Queue`, assigned to and published by Utharsika. The approval
covers **the Sheet write only**.

Executed once, through the production UI, after a read-only pre-flight
(workbook identity by title, the tab, all twelve columns on the header row,
the row not already present, the idempotency key unused). 21 of 21 checks
passed: `SAVED_TO_SHEET`, `Central Task Queue` **row 33**, all twelve
fields read back from the Sheet matching what was sent, **exactly one row**
created, `Sync Status` blank (which `queue_intake` reads as
`PENDING_SYNC`), `BP Ref` empty and `NOT ISSUED` on the page.

**No BP publishing is claimed.** No BP reference was read back, because
none exists: the 17:45 publisher carries no `--live`.

Cleaned up by the approved method, **not** by deleting the row:
`Current Status` was set to `CANCELLED`, which is in
`queue_reconcile.CLOSED_STATUSES`, so `queue_intake` classifies the row
`CLOSED` and no publisher can act on it. Physical deletion is Utharsika's
to do — the approved task text asks her to confirm the row and then delete
it.

#### The production audit log does not survive the request

`sheet_writer.audit_path()` is `~/.eod_secrets/department_eod_writes.jsonl`
unless `DEPARTMENT_EOD_WRITE_AUDIT` overrides it. On Vercel that path is on
an **ephemeral** filesystem and the env var is not set, so the
application's own audit entry does not outlive the invocation — and
`seen_key` therefore cannot enforce idempotency across two production
requests. The test row was submitted exactly once and the Sheet was counted
to prove one row; the attempt, its result and the approval were recorded in
the audit log on this workstation, explicitly marked as written by the QA
run rather than by the application.

**Open item.** Point `DEPARTMENT_EOD_WRITE_AUDIT` at durable storage, or
move the idempotency check to the Sheet, before the form is handed to leads
for day-to-day use. Until then its duplicate guard is per-invocation only.

#### Enforced by

* `06_QA/tests/test_task_form_value_field.py` — 31 tests: every accepted
  and refused form of the value asserted against the live rule, the field
  kind, the rendered input, and end-to-end validation.
* `06_QA/tests/test_sheet_writer_header_row.py` — 11 tests against a fake
  worksheet shaped like the real tab, including that the row number is not
  the count of `Task ID`s and that no publisher-owned column can be
  written.
* `06_QA/tests/test_ph_task_write.py` — the existing writer fake updated to
  the gspread contract it was always standing in for.

### 1.33 Duplicate prevention must ask the Sheet, not only the audit log — FIXED 2026-12-10

`sheet_writer.seen_key` checks the write-audit log for an idempotency
key before appending. On this PC that log is a file under
`~/.eod_secrets` and the check works. **On Vercel it does not.**
`audit_path()` falls back to a path inside the serverless instance, so
the log does not outlive the request: a retry that lands on a fresh
instance arrives with a new key and an empty log, and the guard passes.
The visible effect is a second identical task in a lead's queue, with
no error anywhere.

The Sheet is the record that survives, so the Sheet is now what gets
asked. `_existing_row` matches **`TWIN_KEYS = ("Task Title",
"Assigned To", "Assignment Date")`** against the tab below its header
row and refuses an identical triple as `DUPLICATE` **before** the
append. Case and surrounding space are ignored; a blank title matches
nothing; banner rows above the header are never matched; and a read
that fails returns 0 rather than blocking the write, because this guard
is not allowed to be the thing that refuses a legitimate task - the
append's own read-back still has to agree before anything is reported
as saved.

It cannot refuse legitimate repeat work. `queue_rules` already refuses
a repeat task whose wording is identical to an earlier one - the text
must name the round or the ids - so a genuine second round never
produces that triple in the first place.

**What this does NOT do:** it is not durable transaction storage. That
needs a writable store, and the dashboard has none: it connects as
`apirame_ro`, the session is READ ONLY at the server,
`assert_read_only` refuses an INSERT before it reaches a cursor, and
CLAUDE.md forbids writing to a source system. Until a writable store is
provisioned and the dashboard is explicitly permitted to write to it,
the Sheet is the only durable record of a write, and the key protects
only against a retry inside one invocation.

Tests: `06_QA/tests/test_sheet_writer_header_row.py`,
`06_QA/tests/test_ph_task_write.py`.

### 1.34 A refresh control is an unrestricted Google read unless it is bounded — 2026-12-10

`?refresh=1` re-reads the selected team's workbook, bypassing the cache
TTL (`ttl=0`). It is honoured **only** when the cached reading is
already older than `views.MIN_REFRESH_SECONDS` (90); otherwise it is
refused, the reason is shown as a note, and the cached figures stay on
the page - they are still true, just not newer.

The bound is the feature. The Sheets quota counts **read requests per
minute per user**, and six `*_Publish_Request_Worker` jobs already poll
at 20-60 second intervals against the same quota. This is not
hypothetical: on 2026-12-10 `team18_publish_worker.log` recorded

```
2026-12-10 09:04:32   pass failed: APIError: [429]: Quota exceeded for
                      quota metric 'Read requests' and limit 'Read
                      requests per minute per ...
2026-12-10 09:06:35   pass failed: APIError: [429]: ...
```

while the 09:00 run was reading five workbooks. An unbounded reload
button turns one impatient operator into that failure.

`ph_sheet.age_of` returns **None**, not 0, when there is no usable
cached reading - None means "nothing to protect, re-read", whereas 0
would read as "just now" and refuse. The control is a link, not a
script: the module ships no JavaScript, and the server, not the
browser, decides whether the read is affordable.

Tests: `06_QA/tests/test_hard_refresh.py`.

### 1.35 `config/teams.json` is a dated capture, and it has drifted — 2026-12-10

The file's own provenance names its source:
`ph_dashboard.ph_allocation_team` joined to `ph_allocation_employee`,
captured **2026-11-09**. It is a snapshot, and the live table has moved
since.

Reconciled 2026-12-10: team 23 held **five** people and the live table
holds **six**. **Neethira Bens** (alloc_emp_id 169, staffUserId 273,
`joinedOn` NULL) was missing, so she was invisible on her own team's
page. Added. The five teams now total **24** people - 18:5, 19:6, 20:4,
22:3, 23:6.

**The `staff_user_id` values were deliberately left alone.** They match
`staging_ai.ph_holder_staff_map`, the bridge that resolves canonical
staff ids, **not** the live table, which has since moved Thuwaraga
122->229, Paul Roshan 49->123 and Saranya 66->213. The bridge still
holds the old values, so "correcting" this file would break identity
resolution instead of fixing it. Refresh and confirm the bridge first.

The bridge also cannot establish the other four teams'
`expected_staff_ids`: `confirmed_by` is NULL on every row, several
matches are fuzzy (`NAME_NEAR`, `NAME_EXACT_FIRST`), and two people
(Mathumathy, Neethira Bens) have no row at all. Team 19 resolves 3 of
6. A partial roster would silently hide three people, so a team with no
established ids still filters nothing and says so.

Evidence:
`07_Evidence/2026-12-10_automation_audit/PHASE2_DEPARTMENT_INTEGRATION.md`.

### 1.36 A daily PH source health check on Vercel Hobby Cron — IMPLEMENTED 2026-12-10

`GET /api/cron/ph-source-health/`, once a day, read-only. It answers one
question per PH team: **is the approved workbook configured, reachable with
this deployment's credential, and does it carry EOD rows for the last
working day?** Code: `04_Build/department_eod/source_health.py` (the
decisions) and `vercel_app/cron.py` (transport and authorisation only).

#### What it may conclude, and what it may not

Four verdicts, and they are the four this package already uses — no fifth
word was coined: `FRESH`, `STALE`, `UNAVAILABLE` (from `ph_sheet`) and
`NOT_CONFIGURED` (from `sheet_registry`). The run as a whole reports
`OK` / `ATTENTION` / `NOT_CHECKED` plus an **exit code in §5.1's
vocabulary**: `0` ok, `2` setup error (a synthetic deployment checked
nothing), `3` a human is owed an action (stale or unconfigured), `4` a
source was unavailable.

**No score, no rank, no PASS, and no statement about any person.** A
`STALE` source is a fact about a workbook. Nobody is late because a
spreadsheet is behind, and the wording says so on the row itself:
*"This is a statement about the workbook, not about the team."*
`test_source_health.py` asserts that no team entry ever carries `PASS`,
`FAIL`, `rank`, `score`, `late` or `overdue`.

`sheet_registry`'s four-way configuration verdict is **not collapsed**.
`CONFIGURED` / `NOT_CONFIGURED` / `INVALID` / `DUPLICATE` are four
different facts and the registry refuses to flatten them; the health row
carries the registry's own word in `config_status` beside its own
`state`.

#### The freshness rule carries no new number

`FRESH` means the newest work date in the workbook is **on or after the
previous working day**. That is not a threshold anybody chose: the run
that writes these rows is the evening one, and this check fires at 06:00
before the day's 09:00 run, so the previous working day is the newest
date that *can* be present. Anything older is behind, and **by how many
days is reported rather than judged**. There is no tolerance, no grace
period and no configurable allowance — there is no approved policy to set
one from, and a developer choosing one would be writing a business rule.

`previous_business_date` and `is_working_day` are **mirrored** from
`collector.eod_previous_day`, for the reason `readonly.py` gives: this
package is vendored into a Django application where `collector` does not
exist. `HOLIDAYS` is empty in both, because **no approved holiday
calendar exists in this system**. A parity test walks every day of 2026
and 2027 and fails on the first disagreement. **Change
`collector/eod_previous_day.py` first.**

#### Three hazards it is shaped around

1. **It must never write the page cache.** `ph_sheet.cached()` stores what
   it reads. A reading holding only `EOD Summary` stored under a team's
   cache key would leave the PH Workspace rendering an empty KPI row,
   empty assignments and an empty queue for up to a day — a health check
   that breaks the page it checks. So it calls `read_live` directly and
   never a store; the test monkeypatches `cached`, `save_cache` and
   `FileStore` to raise.
2. **A 429 is a Google failure, not a source failure** — the distinction
   the 2026-11-19 `PARTIAL_WRITE` incident turned on. `reason_kind` tells
   `QUOTA` apart from `ACCESS`, and the report says in words that a quota
   answer *"is not evidence about the workbook"*. `AUTH` is separate
   again: when every unavailable team failed to authorise, the report says
   the credential is the suspect, not five workbooks.

   **`TAB_UNREADABLE`, added the same day the endpoint went live.** Minutes
   after the first deploy teams 22 and 23 — the last two read — came back
   `UNAVAILABLE` saying *"none of the requested tabs exists: EOD Summary"*,
   and the very next call read all five `FRESH`. The tab had not moved:
   `read_live` wraps its per-tab fetch in `except Exception` and appends
   the name to `missing`, so **a rate-limited request and a deleted
   worksheet produce the identical sentence**. With five tabs one casualty
   still left four and the reading survived; with **one** tab the same blip
   becomes "the tab does not exist", and an operator is sent hunting for a
   worksheet that is right where it was. It is now classified rather than
   swallowed, and the kind says plainly that the two cannot be told apart
   at this layer, which is likelier, and not to go looking for a deleted
   worksheet. The limitation is pinned by a test that fails if `read_live`
   stops producing that message — at which point absence can finally be
   reported as itself.
3. **No team may be probed with another team's id.** The id comes from
   `sheet_registry`, which has no fallback by design, and a team whose
   entry is not `usable` is reported `NOT_CONFIGURED` **with no network
   call at all** — asserted by `reader.calls == []`. There is no code path
   on which an unconfigured team is read.

#### One tab, not the workbook

`ph_sheet.TABS` is eight tabs. This check reads **one**, `EOD Summary`,
and asks `ph_report.available_dates` — the same function the workspace
page uses to decide which dates a workbook holds. Five workbooks, one tab
each, once a day. The reason is measured, not theoretical: the six publish
workers took Sheets **429** answers at 09:04:32 and 09:06:35 on
2026-12-10, and a scheduled run was already lost to a read quota in
November.

Measured cost, live, 2026-12-10: **10.1 s** for all five workbooks,
against `vercel.json`'s `maxDuration: 60`. The PH 09:00 run takes ≈912 s
and could never be this endpoint.

#### Authorisation

Vercel sends `Authorization: Bearer <CRON_SECRET>`, from the
**deployment's own copy captured at build time** — so the variable must be
set *before* the deploy that is to use it.

* **No secret configured is `503`, never `200`.** A missing variable must
  never read as "authorised". This mirrors `api/index.py`, which answers
  503 when no publish token is configured.
* **A secret shorter than 16 characters is also `503`.** Vercel's own
  guidance is at least 16 random characters; the URL is public and the
  data behind it is five teams' operational workbooks. Refused, not warned
  about.
* `hmac.compare_digest`, so response time carries no partial-match signal.
* **The token is read from the header only** — never a query string, which
  is recorded in access logs and browser history. **This is not
  theoretical.** On 2026-12-10 the first production smoke test probed the
  refusal by putting the live secret in a query string, and Vercel's request
  log and Django's access log both recorded the URL verbatim:
  `"GET /api/cron/ph-source-health/?secret=<the secret> HTTP/1.1" 401`.
  The refusal worked; the probe did not. **The secret was rotated and the
  deployment remade**, and the smoke script now sends a decoy value for that
  probe. A bearer token in a header is not logged; one in a URL always is.
* `GET`/`HEAD` only, and the view's `405` is returned **before**
  authorisation is considered, so a mistaken `POST` cannot read as a
  credential problem. **Measured on production 2026-12-10: every unsafe
  method actually answers `403`, not `405`** — Django's
  `CsrfViewMiddleware` rejects it before the view is reached
  (`Forbidden (Referer checking failed - no Referer.)`), for `POST`, `PUT`,
  `PATCH` and `DELETE` alike. The view's `405` is defence in depth behind
  that, and is what the tests exercise. Either way no unsafe method reaches
  any code; the recorded behaviour is the middleware's.
* A `401` says `{"error": "unauthorized"}` and nothing else. Whether the
  header was absent, malformed or wrong is not the caller's business.
* **Nothing about the secret is logged or returned** — not its value, not
  its length, not how far a presented token matched. The log line records
  the outcome and the user agent, which is the evidence an operator needs.
* The `vercel-cron/1.0` user agent is **reported as evidence and decides
  nothing**: it is trivially spoofable, and a request carrying it with no
  token is still a `401`.

#### HTTP 200 is not a health claim

The status code says the check **ran**; the body says what it found. An
unavailable source still answers `200` with `status: ATTENTION` and
`exit_code: 4`, and the body carries the sentence
`"the check ran to completion. It does NOT mean the sources are healthy"`.
Collapsing the two would be §5.1's mistake again — and the
2026-12-09 schedule monitor's, which turned nine different outcomes into
nine undifferentiated reds.

#### What does not travel in the answer

No employee name, no roster, no task row, and **not the spreadsheet id** —
only its last four characters, as the workspace page already shows.
Enough to tell two teams' sources apart in a report; not enough to open
one. Two tests assert it, one of them by planting a name and an id and
searching the serialised body for them.

#### No durable run record exists, and none is claimed

**There is no writable store in this deployment.** The dashboard role is
`apirame_ro`, §3.1 forbids writing to a source system, and the serverless
filesystem does not outlive the request (§1.32). So this check keeps **no
audit trail of its own**. Its only evidence is Vercel's execution logs,
which are bounded retention and not an audit store, and the answer the
caller holds. Nothing here may be read as persistent run history; a
durable record needs the shared-store decision that is still open in §7.

#### The schedule, and the plan it fits

`"schedule": "30 0 * * *"` — 00:30 **UTC**, which is 06:00 Asia/Colombo
all year (Vercel cron expressions are always UTC; Asia/Colombo has no
daylight saving). Verified against Vercel's documentation 2026-12-10: a
**Hobby** account's crons may run **once per day** — a more frequent
expression "will fail during deployment" — and scheduling precision is
**per-hour (±59 min)**. So **the time of execution is not guaranteed**:
a run configured for 06:00 may fire anywhere up to 06:59, and no claim of
exact-time execution is made anywhere in this implementation. Crons run
on **production deployments only**.

`vercel.json` is the registration, and the Django URL pattern is the same
fact in a second file. `test_cron_ph_source_health.py` compares them, and
`cron.PH_SOURCE_HEALTH_PATH` is the single declaration both read — a
one-character drift would fire a daily `404` that nothing in the
application would notice. Both spellings of the path are registered,
with and without the trailing slash: `APPEND_SLASH` answers `301` to the
bare one, and a redirect is not where to gamble an `Authorization`
header.

#### What was NOT touched

No Windows scheduled task, no existing publisher, no schedule and no gate.
Nothing was enabled for live publishing. `vercel.json`'s function block is
byte-identical and a test asserts it. The 17:45 queue publisher is still
dry-run. No PostgreSQL publishing was enabled. The `crons` array is the
only addition, and it is the project's **first** cron — none was deleted,
because there was none.

#### Enforced by

* `06_QA/tests/test_source_health.py` — 46 tests: the four borrowed
  states, §5.1's exit codes, one-tab probing, the freshness boundary
  including Monday→Friday, a date the Sheet spells unexpectedly, a
  readable tab with no work date (shape, never "0 days behind"), every
  error classification, the three unusable registry verdicts costing no
  request, five teams getting five distinct ids, no employee name and no
  full id in the output, the cache-write refusal, and the day-for-day
  calendar parity with `collector`.
* `06_QA/tests/test_cron_ph_source_health.py` — 53 tests: every
  authorisation path including a prefix token and a superstring token, the
  two 503 server faults, `405` before authorisation, the secret absent
  from every response and every log line, the security headers, the
  `vercel.json` ↔ Django path comparison, a real `resolve()` of the
  declared path, the Hobby one-run-per-day arithmetic, and that 00:30 UTC
  is 06:00 Colombo in both December and July.

#### Still owed — the Developer Standard records, which are NOT drafted here

**D1 is not satisfied for this work.** §7's DM-7 records that D1 itself is
`AWAITING REQUESTER CONFIRMATION`, and no requester-authored binary
pass/fail rule carrying a number and a date exists on the Developer
Dashboard for a source health check. None is drafted here: a rule written
by the developer or by an LLM is a false compliance record. **D2 must be
written by the developer in their own words with no LLM**, naming the
existing capability extended (`department_eod.ph_sheet` /
`sheet_registry` / `ph_report`), the code tool, its `CONTRACT.md` and its
`SKILL.md`. The S-series operational results are the developer's to file.

**No BLOS key is claimed.** All 113 keys under `department = 'eod engine'`
are still `proposed`, so this check issues no validated figure — which is
consistent with it issuing no score at all.

## 2. Checkpoint names are identifiers, not settings

`0900`, `1500`, `1745` and the run keys `ASSIGNMENT_0900` / `EOD_1500` are
**names**. Move a cutoff and the name does not move with it, because the name
is what a reader has to find in the `Daily Archive Index` of every day already
published.

This checkpoint's name was moved **twice, deliberately, before any run of it
existed**: `1745` → `1750` when 17:50 was approved, then back to **`1745`** when
17:45 was approved as the cutoff. Both moves were safe for one reason only — **no
archive row ever carried either label**, because the only run under the `1750`
name exited 2 before writing anything. The name is now frozen like the others.

The name tracks the **cutoff**, not the trigger: it is `1745`, not `1755`,
following the convention `ASSIGNMENT_0900` and `EOD_1500` already set.
`test_name_survives_a_moved_minute` covers this.

The approved column headings — `New By 09:00`, `Updates Verified by 09:00`,
`Minutes After 09:00` — are a published contract. The computation behind them is
configurable; their names are not.

---

## 3. Database access

### 3.1 Read-only is absolute

Every source connection is read-only, and investigation is read-only too: no
`INSERT`, `UPDATE`, `DELETE`, DDL, or temporary/staging tables, not even in a
sandbox schema. The only sanctioned write path in the wider system is
`staging_ai.fn_task_submit` through the Central Queue publishing doors, which is
a product action and not part of this system's reads.

### 3.1a The second sanctioned write: one employee's feed — APPROVED 2026-12-02

**On written instruction of 2026-12-02**, `PostgresBoardWriter` may call one
more function: `staging_ai.fn_job_person_sheet_feed_v2(p_only => <staff id>)`,
and `..._v3` as well for an employee the live
`engine_config.mywork_v3_staff_ids` names. Nothing else changed: the whitelist
still names every write-capable statement, each is still checked against the
class constant before it runs, and every read still goes through
`assert_read_only`.

**Why.** TMP-23-0001 reached `person_board_post` at 13:31:50 on 2026-12-02 and
staff 216's own sheet some time after 14:00, because `PERSON_SHEET_FEED`
rebuilds each person about every **30 minutes** and has no idea a task was just
published. The publisher now rebuilds that one person's feed itself.

**What it writes.** `person_sheet_position` for that employee, and that
employee's CSV and page JSON into Supabase. It creates no task, closes no task
and touches no other employee: `p_only` is the whole scope.

**On the Google side it writes exactly one cell**, `B4`, the
`=IMPORTDATA(B3&"&r=<stamp>")` formula, and only when B3 already carries that
employee's own `ph_sheet_link.feed_key`. `collector.sheet_refresh.plan_refresh`
refuses every other formula shape rather than rewriting it, and
`_MyWorkSheets.write_refresh_cell` refuses any address but `B4`. Columns A, J
and K — the employee's update, note and proof — are read and never written.

| `blos_keys` name | Value in force | State | Where |
|---|---|---|---|
| `sheet_refresh_read_attempts` | 6 | PROPOSED — a bound on waiting for Google, not a business rule | `collector.sheet_refresh.DEFAULTS`, overridable by `EOD_SHEET_REFRESH_ATTEMPTS` |
| `sheet_refresh_read_pause_seconds` | 10 | PROPOSED — as above | `collector.sheet_refresh.DEFAULTS`, overridable by `EOD_SHEET_REFRESH_PAUSE_SECONDS` |

`DELIVERED` is issued only when the BP reference was read back from a sheet
that belongs to the intended `staff_id`. A sheet that is still stale is
`SHEET_REFRESH_PENDING`, which is not a failed delivery; `DELIVERY_FAILED` is
reserved for a concrete fault.

### 3.2a The owner role is authorised, on the record

**2026-11-25.** The account owner explicitly and repeatedly authorised
`ph_pgsql` — the `ph_dashboard` **owner** — for the scheduled job, having
stated the risk themselves. It is configured and the 17:50 task is registered.

**`ph_pgsql` was not removed from `FORBIDDEN_USERS`.** The guard still refuses
every privileged role by default; an authorisation recorded in
`ph_dashboard_privileged_role_authorised` (keys `role`, `authorised_by`,
`authorised_at`) permits exactly the role it names. That shape was chosen over
editing the list because an edit leaves no record of who decided, when, or
that a decision was made at all.

| Property | Behaviour |
|---|---|
| Default | refusal, for every role in `FORBIDDEN_USERS` |
| Partial authorisation | authorises nothing — both fields required |
| Revocation | delete either field. No code change. |
| Scope | the one named role; an authorisation for another role does not open the gate |
| Visibility | every run prints a WARNING naming the role and the authority, and the launcher appends it to the run log |

**Risk accepted by the owner.** Measured 2026-11-25: `ph_pgsql` holds
`SELECT`, `INSERT`, `UPDATE`, `DELETE` on `daily_task`,
`ph_allocation_employee`, `ph_allocation_team` and `accounts_user`, plus
`CREATE` on the database and on schema `public`. Every session is opened
`default_transaction_read_only=on` and `ph_reader` screens each statement, so a
write would take a code change or a misconfiguration — but the grants are
present, which a dedicated read-only role would not have.

**Replace it** with `dbhub_readonly` or `ph_ops_readonly` when the DBA delivers
the password and one `pg_hba.conf` host rule (§3.5), then delete the
authorisation block. No `GRANT` is required for that role.

### 3.2 Forbidden roles

`collector.ph_reader.FORBIDDEN_USERS` = `("ops_admin", "postgres", "ph_pgsql")`.

`build_dsn` refuses all three by name, and so does the three-source runner's
`_require_ph_dsn`, which imports that one list rather than holding a second
opinion. `ph_pgsql` is the **`ph_dashboard` owner**: it holds
`INSERT`/`UPDATE`/`DELETE` on every relevant table plus `CREATE` on the
database, and a credential for it sits in the operator's Downloads folder, so
the guard has to name it. Added 2026-11-25.

**Which paths the name refusal actually covers — corrected 2026-11-26.** Not
all of them, and this paragraph used to imply otherwise:

| Path | Name refusal |
|---|---|
| `ph_dashboard`, via `ph_reader.build_dsn` | **yes** |
| the three-source runner, via `_require_ph_dsn` | **yes**, importing the same list |
| **Digital Marketing**, via `dm_sources.connect` → `live_team18.LiveDb` | **no.** Neither module imports `ph_reader`, so no role is refused by name on the DM path |

That gap is not theoretical. `run_dm_checkpoint.py --status` on 2026-11-26
connects to `order_management_copy` as **`ops_admin`** — one of the three
names above — holding **5,733** `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` grants
and 2,797 `SELECT`, with `rolsuper` / `rolcreatedb` / `rolcreaterole` /
`rolbypassrls` all false. `config/dm_pilot.json` records **no**
privileged-role authorisation, so there is no §3.2a decision behind it: no
`role`, no `authorised_by`, no `authorised_at`, nobody on the record.

**Two protections are in force, and both were checked on 2026-11-26.**
`live_team18.LiveDb` opens the session `readonly=True`, and
`collector.sources.assert_read_only` screens every statement and refuses
anything not beginning with a read verb — it refused a bare `SHOW` during this
investigation. So the DM path **is not a write path**, and nothing here says a
write occurred or could occur without a code change. What is missing is the
third layer: the name refusal, and a recorded decision about the role.

**It has not been switched on.** Adding the refusal to the DM path would stop
the two installed preview jobs reading the database from their next run.
Which role Digital Marketing should hold is the owner's decision, carried as
**DM-1**, not one to take inside a status command. What changed instead is
that `--status` now reports the role and raises it as a named blocker rather
than printing a green `CONNECTED`.

### 3.3 No fallback to another database

**Fixed 2026-11-25, and it was a live defect.** `live_team18.LiveDb.__init__`
does `dsn or read_dsn()`, and `read_dsn()` returns the
**order_management_copy** credential. The runner passed
`cfg["ph_dashboard_dsn"]` straight through, so with no PH credential configured
source C silently connected to order_management_copy as `ops_admin` and ran the
allocation query there.

It surfaced only because `ph_allocation_employee` does not exist in that
database. **A table name that happened to collide would have attributed one
database's rows to the other's people, and the run would have reported OK.**

`_require_ph_dsn` now refuses an absent DSN rather than falling back, and
refuses a privileged role in it. Covered by
`06_QA/tests/test_ph_dsn_no_fallback.py`.

### 3.4 Two database contexts, never interchangeable

| Database | Host | Holds | Used by |
|---|---|---|---|
| `order_management_copy` | the OMC server, port 5435 | `staging_ai` — assignments, board posts, engine config | sources A and B |
| `ph_dashboard` | `169.58.91.229:5432`, PostgreSQL 18.4 | `public.daily_task` and the `ph_allocation_*` tables | source C |

Never copy a DSN or password between them. `tech_user` has `CONNECT = False` on
`ph_dashboard`; its credential opens `ledsone` on the same server and has no
route to `ph_dashboard` at all.

### 3.5 The outstanding blocker

Source C cannot run unattended. Read access **exists** — the hosted Database
MCP bridge reads `ph_dashboard` as `dbhub_readonly` — but that bridge connects
from `207.148.78.148`, a server. It is a claude.ai-side connector with no client
on the scheduling machine and no route from it.

`dbhub_readonly` already holds exactly the privileges this system needs,
verified live on 2026-11-25:

```
CONNECT on ph_dashboard                                  true
USAGE on schema public                                   true
SELECT on daily_task / ph_allocation_employee /
         ph_allocation_team                              true
INSERT / UPDATE / DELETE on all three                    false
CREATE on database and on schema                         false
```

**No `GRANT` is required.** What is required, and is the remaining blocker:

1. the password for `dbhub_readonly` (or `ph_ops_readonly`), stored in
   `~/.eod_secrets/`, outside the repository;
2. one `pg_hba.conf` host rule admitting that role to `ph_dashboard` from the
   scheduling machine's egress IP — host-based authentication, not a privilege.

Until both land, every reconciliation run exits 4 with
`ph_dashboard UNAVAILABLE`, and the installer refuses to register the task.

### 3.6 Identity, and the join that must never be written

`daily_task."employeeId"` is `ph_allocation_employee.id`, **not** a staff id.
For Team 18 only the value `153` exists as a `staff_id`, and there it is a
different person: the Operations Manager. A direct join drops four of five
employees and files the lead's submissions under the wrong person, raising
nothing.

The only bridge is `staffUserId`, through `collector.identity_bridge`, which
refuses a person whose mapping does not resolve. Confirmed mapping, 2026-11-25:
150→122, 151→85, 152→325, 153→136, 166→356.

All 24 rows of `ph_holder_staff_map` have `confirmed_at IS NULL` (**B-07**,
open). The mapping is usable for reading and **authorises nothing**.

### 3.7 Digital Marketing — the objects that may be read, and the roles

Digital Marketing reads **two** databases. The authoritative object list, with
column names, keys and the module that opens each one, is `SKILL.md` §7b; this
section records what is **permitted** and what is **refused**.

| Database | Objects a DM run may read | Objects it may not read |
|---|---|---|
| `order_management_copy` | `staging_ai.person_board_post`, `staging_ai.task_gate_log`, `staging_ai.person_sheet_position`, `staging_ai.completion_review`, `staging_ai.v_staff_directory` | everything else. `registry.dm_eod_reports` and `staging_ai.person_board_event` are **not read by any DM module**; adding either needs a reason recorded here first |
| `dm_dashboard` | `eod.daily_reports`, `eod.members`, `eod.report_versions` | everything else, including `eod.import_runs` |

**`staging_ai.person_board_post` is the only assignment authority.** Nothing
else may raise an assigned-task count — not the DM Dashboard, not the Central
Task Queue tab, not a My Work sheet render.
`dm_dashboard_eod.CONTRIBUTES_ASSIGNED_COUNT` is `False` and a test fails if
it flips.

**`registry.dm_eod_reports` must never substitute for `eod.daily_reports`.**
It holds six columns — `report_id`, `member_name`, `staff_key`,
`report_date`, `status`, `loaded_at` — and **no report text**. Row 84 of
`registry.data_location` records that the text is not copied, by design. The
sync is alive (2,146 rows, 21 distinct members, newest `report_date`
2026-11-25, `loaded_at` 08:20 SL, verified read-only 2026-11-26), which makes
it tempting and no less wrong: a submission *status* cannot be validated
against, because every task line, duration, tier and evidence link is inside
the `content` column it does not carry.

**Three access paths exist. One is a least-privilege read-only role.**

| Path | Role | Privileges | Verdict |
|---|---|---|---|
| `dm_dashboard`, runtime | `dev_reader` | 192 SELECT grants; `rolsuper` / `rolcreatedb` / `rolcreaterole` / `rolbypassrls` all **false**; no `CREATE`. Checked, not inferred from the name | **permitted.** Its password is exposed and awaiting rotation — prerequisite **P4** — and must be percent-encoded at the same time |
| `order_management_copy`, runtime | **`ops_admin`** — verified by `SELECT current_user` through the runner's own session, 2026-11-26 | **5,733** INSERT / UPDATE / DELETE / TRUNCATE grants and 2,797 SELECT; `rolsuper` / `rolcreatedb` / `rolcreaterole` / `rolbypassrls` all false. It is in `FORBIDDEN_USERS`, and the DM path applies no name refusal (§3.2) | **connects, and should not.** No §3.2a authorisation is recorded for it. The session is `readonly=True` and every statement passes `sources.assert_read_only`, so it is not a write path — but the grants are present and unsigned-for. This is prerequisite **P1**, and the earlier record that the credential was an unusable `postgres` one is **superseded**: it connects |
| `order_management_copy`, investigation | `mcp_dbhub`, the hosted Database MCP bridge | SELECT on 2,302 objects in `staging_ai` + `registry` — **and INSERT / UPDATE / DELETE / TRUNCATE on 2,291 of them**, verified 2026-11-26 | **must never appear in a scheduled job or a credential file.** It is read-only by discipline, not by grant, and it **does not satisfy P1** |

That last row is the point of this section. Schema verification through a
read-write bridge is fine when a human is driving and every statement is a
`SELECT`. It is not a substitute for the role P1 asks for, and a document
that said "read-only access exists" without naming which role would be
false in the way that matters.

**The forbidden-role rule is absolute.** `FORBIDDEN_USERS` refuses by name,
before a connection is attempted, so a DSN that happens to carry one of them
fails loudly instead of running with privileges nobody approved.

---

## 4. What the reconciliation may and may not conclude

### 4.1 Reconcile by person and date only

`daily_task` has **no task-reference column** among its 25, and a `BP-<n>`
string appears once in `description` and twice in `proof` across 4,576 rows
examined. Same person, same day: the register held 4 tasks and 8.45 hours while
the My Work pipeline held 29 items with 0 updated.

So the approved reconciliation key is **`(staff_id, work_date)`**, reported as
two independent facts. Anything finer is a guess about which log entry
corresponds to which board item, and uncertain relationships are classified
`REVIEW`.

### 4.2 Fields that do not exist — never synthesised

No country column, no marketplace column, no seller-account column (all three
are embedded in the free-text `account`). No revision history: the unique key
`("employeeId","workDate","taskNo")` means an edit overwrites and `updatedAt`
is the only trace, so duplicates are impossible by construction. `createdById`
is populated on 59 of 4,576 rows, so "who typed it" is **not verifiable** in
general.

### 4.3 Values that must not be read as evidence

| Field | Reality | Approved handling |
|---|---|---|
| `review` | empty string on **every** row ever submitted | `NOT_VERIFIABLE`, never "Pending" — the label is the frontend's, not a reviewer's decision |
| `status` | `Done` on 99.87% of rows | a **claim**, never evidence of completion |
| `proof` | 58% a URL, 1890 empty, 22 non-URL text | presence only; nothing opens the link, so `PROOF_NOT_VERIFIED` |

Every text column is `NOT NULL`, so "empty" is `''` and a filter written
`proof IS NULL` finds nothing. The session timezone is `Europe/Berlin`: any
query without `AT TIME ZONE 'Asia/Colombo'` reports a time four and a half
hours out and looks plausible.

### 4.4 Never a failure, never a score

System-held, rejected, withdrawn, superseded, administrative and bot-only
closures stay visible but are **excluded from employee-completion numerators**.
`closed_at` alone is never employee achievement — on this system the most
common `closed_at` is a gate hold set in the same microsecond as `created_at`,
for a task no human ever saw.

**No score, rank or PASS is issued for any employee**: management has not
approved a scoring policy. No lateness finding is raised against the register
either, because no deadline for it has been approved. A submission arriving
after the snapshot is distinguished from one absent at snapshot time by
`Snapshot Basis`, as a fact and not a judgement.

A missing source is `SOURCE_UNAVAILABLE` or `NOT VERIFIED`, **never zero**.

---

## 5. The approved schedulers

| | |
|---|---|
| Task name | `Team18_EOD_Reconciliation` |
| Trigger | **17:55 Asia/Colombo**, Monday–Friday — for the **17:45** cutoff (§1.2) |
| Action | `automation/run_reconciliation_checkpoint.cmd` → `run_three_source_checkpoint.py --checkpoint 1745 --live` |
| Principal | Interactive / LeastPrivilege (S4U and Highest are unavailable here, and the run needs no elevation) |
| Overlap | `MultipleInstances IgnoreNew` — a run still going at the next trigger is left alone, never joined by a second copy reading the same sources |
| Restart-safe | `StartWhenAvailable`, 2 retries 10 minutes apart, 1-hour time limit |
| Log | `%LOCALAPPDATA%\team18_eod_reconciliation.log`, one timestamped block per run with its exit code |
| Installer | `automation/install_reconciliation_checkpoint_task.ps1` (dry run by default; `-Live` registers; `-Remove` unregisters) |
| **Registered?** | **Yes — 2026-11-25**, updated in place (not duplicated). **State `Disabled` as of 2026-11-26**: the account owner disabled it on 2026-11-25 to run it by hand, then asked on 2026-11-26 for it back (§5.4). Enabling it is one command and is the owner's to run; it was refused to the agent as a destructive action. Reads `ph_dashboard` as the authorised owner role (§3.2a). |
| **Executed?** | **No — never once, and now measured rather than assumed.** `Get-ScheduledTaskInfo` on 2026-11-26 returns `LastRunTime 30/11/1999` with `LastTaskResult 267011`, which is Windows for *this task has never run*. That is an absence, not a failure. The first real 17:55 run, its exit code in the log, and a Google Sheet read-back are all still owed, and until those three exist the scheduled EOD validation is **not** PASS. |

### 5.0a The 17:55 evening run that actually exists — all five teams

The task above is **team 18 only** and has **never executed**
(`LastTaskResult 267011`, `LastRunTime 30/11/1999`, state `Disabled`,
re-verified 2026-12-04). On 2026-12-04 the requester asked for every
team's EOD to be validated at 17:55, so the all-teams successor was
registered. **`Team18_EOD_Reconciliation` must stay disabled**: enabling it
would read team 18's sources twice in the same minute, against a Sheets
quota counted per minute per user.

| | |
|---|---|
| Task name | `Team18_All_Teams_EOD_1755` |
| Trigger | **17:15 Asia/Colombo**, Monday–Friday — for each team's own approved **17:15** cutoff. 17:55/17:45 from registration until 2026-12-04; moved on the requesting user's written instruction (§1.30). The task **name** keeps `1755`, which in this repo is a name and not a clock reading. |
| Action | `cscript //nologo automation/run_all_teams_1755_hidden.vbs` → `run_all_teams_1755.cmd` → `run_all_teams_1755.py --live` |
| Scope | every team in `config/ph_morning_run.json` — team18, team19, team22, team23, team20 — phases **A then A2 for TODAY**. **Phase B is not run.** |
| Principal | Interactive / LeastPrivilege, identical to the 09:00 task |
| Overlap | `MultipleInstances IgnoreNew` |
| Restart-safe | `StartWhenAvailable`, **`WakeToRun`**, 2 retries 10 minutes apart, 1-hour time limit |
| Sleep | the run holds `ES_SYSTEM_REQUIRED` for its whole duration. It does **not** override a sleep the user chooses, a lid close or a shutdown. |
| Log | `%LOCALAPPDATA%\ph_all_teams_1755.log` and `ph_all_teams_1755_summary.log` |
| **Registered?** | **Yes — 2026-12-03**, Mon–Fri, state `Ready`. Trigger re-timed **17:55 → 17:15 on 2026-12-04 17:12**; `Set-ScheduledTask -Trigger` only, so the action, principal, `WakeToRun`, `StartWhenAvailable` and `DaysOfWeek 62` (Mon–Fri) are the originals, re-read after the change. |
| **Executed?** | **Yes, once, and only partly.** Started by hand at 17:59:29 on 2026-12-03: team18 A and A2 both PASS **live**; the PC went to sleep at 18:01:11 and teams 19, 22, 23 and 20 were abandoned. Cause, measurement and the two fixes it produced are §1.24. |

### 5.1 Exit codes

`0` ok · `1` failed · `2` setup or approval error · `3` nothing to do ·
`4` a required source was unavailable · `5` partial write.

**`rc=0` never means "the data is right"** — it means the run completed. The
2026-11-18 incident exited `OK` rc=0 while deleting six verified assignments,
because "OK" only ever meant "Google accepted what we sent".

### 5.2 Two gates on registration

The installer refuses, and these are not advisory:

1. **Approval gate** — refuses while `approved_by` or `approved_at` is blank,
   **even with `-Live`**. A Windows trigger is a second copy of a business
   rule; registering one for an unapproved time would let whoever typed the
   schedule decide it. *Currently passes.*
2. **Credential gate** — refuses unless a read-only `ph_dashboard`
   credential is configured, **even with `-Live`**. A trigger whose job cannot
   read its source would exit 4 every weekday and bury a real failure in daily
   noise. A privileged role passes only with a recorded authorisation, and the
   installer prints the role and the authority when it does. *Currently passes
   on the owner-role authorisation of §3.2a.*

### 5.3 Jobs that must not be disturbed

`Team18_Central_Queue_Publisher_1745`,
`Team18_Central_Queue_Publisher_0830`, `Team18_Publish_Request_Worker`.
Verified unchanged 2026-11-25 after this work, and again 2026-11-30 after the
09:00 registration.
`test_the_installer_does_not_touch_the_two_existing_qa_schedules` guards the
installer against them.

**`Team18_Assignment_QA_0900` has left this list — it was retired on
2026-11-30**, because it **is** operation B and running it beside
`Team18_Daily_0900_Validation` would put two writers in the same minute
(§5.4). Its function is not withdrawn: operation B inside the new task is the
same `run_live_checkpoint_hidden.vbs 0900` call. Disabled only — not deleted,
history not cleared — and its definition was exported **before** the change to
`~/.eod_secrets/Team18_Assignment_QA_0900.disabled_2026-11-30.xml`, so it can
be restored exactly. The installer does this only when asked with
`-DisableOldQa0900`, and refuses to register at all while that job is enabled
and the flag is absent.

**`Team18_EOD_Validation_1500` is the one exception, and it was disabled on
explicit instruction** on 2026-11-25 — disabled only: not deleted, its history
not cleared. Its full definition was exported to
`~/.eod_secrets/Team18_EOD_Validation_1500.disabled_2026-11-25.xml` **before**
the change, so it can be restored exactly. No other job was touched.

The reconciliation runs in `run_three_source_checkpoint.py`, deliberately
**separate** from `run_live_checkpoint.py`, which produces the report a lead
reads every morning and has been through three incidents to get where it is.
Adding a third source to it would put a new database connection, a new Google
read and a new set of writes inside that job, and the first failure would be in
production.

### 5.4 The 09:00 job, and why both schedulers now run

| | |
|---|---|
| Task name | `Team18_Daily_0900_Validation` |
| Trigger | **09:00 Asia/Colombo**, Monday-Friday |
| Action | `automation/run_daily_0900_validation.cmd` - B then A then A2, sequentially |
| B | today's 09:00 assignment QA -> `09-00 Assignment QA` |
| A | the **previous approved working day's** EOD -> `EOD Summary` + the three-source tabs |
| A2 | the same EOD -> `15-00 EOD Validation`, **skipped when A fails** |
| Approved | **Apirame, 2026-11-26** (`daily_0900_validation.approved_by` / `.approved_at`). Scheduling only; it does **not** grant the sign-off still owed in §7 item 2 |
| Installer | `automation/install_daily_0900_validation_task.ps1` (dry run by default; `-Live` registers) |
| **Registered?** | **Yes — 2026-11-30**, on Apirame's written instruction to complete the previous-working-day EOD automation. Registered with `-Live -DisableOldQa0900`; all three installer gates passed (approval, `ph_dashboard` credential, no duplicate 09:00 writer). State `Ready`, trigger `2026-11-30T09:00:00+05:30` `DaysOfWeek=62` (Mon–Fri), principal Interactive / LeastPrivilege / `LED 222`, `MultipleInstances IgnoreNew`, `StartWhenAvailable`. Next run **2026-12-01 09:00:30**. Reads `ph_dashboard` as the authorised owner role (§3.2a) |
| **Executed?** | **Yes — 2026-11-30 10:03:33, `LastTaskResult 0`**, started through Task Scheduler (not by calling the launcher directly), so the registration itself is what ran. Log `%LOCALAPPDATA%\team18_daily_0900_validation.log` records `finished rc=0 (B=0 A=0 A2=0)`. B was a no-op because run key `2026-11-30:ASSIGNMENT_0900:T18` was already spent at 09:00:08, so today's 09:00 snapshot was **not** restamped. A wrote `+0` new rows to all five tabs (`~5`, `~257`, `~10`, `~128`, `~5` rewritten identically) and A2 reported `PRESERVATION OK` / `READ-BACK PASS` across 8 work dates. A before/after read of all seven tabs showed identical row counts and the **only** cell changes were the `Validated At` / `Collected At` run stamps (09:48:03 → 10:03:26) and the banner and Reason strings that embed them — no business value moved. That is the idempotency evidence for §7 |

**The original change request said the 17:55 job must not remain active beside
this one. The account owner reversed that on 2026-11-26** and asked for both.
Recorded here rather than left as a silent divergence between the document and
the machine.

The two are not duplicates, because they answer different questions:

* **17:55** reads the EOD **at** the cutoff - who had filed by 17:45. That is
  the deadline judgement, and it can only be taken on the day.
* **09:00** re-reads the **same work date** the next morning, when the day is
  closed and cannot change, so an EOD filed after the cutoff is counted as
  **LATE** rather than missing. On 2026-11-25 two of five employees filed after
  17:45, one of them at 08:14 the next morning - exactly the case the evening
  reading alone records as nothing filed.

Two hazards, and what keeps them shut:

1. **Quota.** The Sheets quota is counted **per minute per user**, which is the
   contention that killed the 09:00 checkpoint on 2026-11-19. 17:55 and 09:00
   never share a minute. The installer no longer refuses merely because the
   17:55 job is enabled; it compares the two triggers and refuses only if they
   fire **in the same minute**.
2. **Overwrite.** Both assess the same work date, and `EOD Summary` keys on
   `<work date>:<staff id>` with **no checkpoint in the key**, so the morning's
   retrospective row **replaces** the evening's. That is intended: the
   surviving row still carries `Submitted At` and `Timeliness`, so a late
   filing stays visible as `LATE`. `Three-Source 09-00 QA` keys **with** the
   checkpoint, so a 09:00 snapshot still cannot be overwritten by a 17:45
   reading - the mistake of 2026-11-25.

**A second collision now exists, and it is NOT in this job's gate.** `main`
PR #19 registered `DM_Dashboard_EOD_1755`, so the DM sweep and
`Team18_EOD_Reconciliation` both trigger at **17:55**. The reconciliation was
moved off 17:45 precisely to stop it sharing a minute with
`Team18_Central_Queue_Publisher_1745`, because both read Google Sheets and the
quota counts requests per minute **per user** - so the collision it was moved
to avoid has been recreated against a different job. Both times are approved
config carrying `approved_by`/`approved_at`, and changing an approved time is
not a merge decision, so it is reported here and in §7 item 10 rather than
altered. **Enabling the 17:55 job before one of the two times moves walks
into that contention.**

`Team18_Assignment_QA_0900` is still a genuine conflict and the installer still
refuses it: that job **is** operation B, so running it beside this one would put
two writers in the same minute. `-DisableOldQa0900` retires it, exporting its
definition first.

---

---

## 6. Reporting

Output goes to the **existing** Utharsika workbook — never a second workbook —
on tabs prepared for it: `Three-Source 09-00 QA`, `Three-Source 15-00 QA`,
`Three-Source Task Detail`, `PH Daily Register Validation`,
`Three-Source Escalations`. Schema version `3src-v1`.

The register gets its **own tab**, not a column on `15-00 EOD Validation`: the
two measure different things (§4.1) and merging them would destroy the
distinction that makes either useful.

No historical row is deleted or overwritten. Every written row is read back and
checked. A source that did not answer leaves its tabs **unwritten** — not
written empty, not written with a warning row in place of the data — and the
last verified reading stays on them. That rule is `collector.source_gate`, and
`DB_DERIVED_TABS` names the three tabs at risk.

**The five tabs do not exist in the production workbook as at 2026-11-25.**
`write_tab` returns `REFUSED_MISSING_TAB` rather than creating them — they were
prepared in the staging workbook, which was cancelled. Their authoritative
headers are `collector.three_source_report.TABS` (schema `3src-v1`, headers in
row 1, data from row 2); read them from there rather than retyping, because
`validate_headers` refuses a tab whose headers differ. Creating five new tabs
touches no existing row, but it is still a change to the workbook a lead reads.

Live writing is additionally gated by `three_source_enabled` in
`~/.eod_secrets/team18_three_source.json`, which is now **true** — turned on as
a deliberate human act on 2026-11-25. Setting it back to `false` returns
reporting to dry-run without a code change.

### 6.1 Digital Marketing — the output contract

**One workbook, and it already exists.** Output goes to the **existing** DM
EOD Validation workbook and never to a second one.
`collector.workbook_guard.assert_target` refuses a book that is not the DM
team's, and the id is read from the out-of-repository credential file, never
committed. **Eleven tabs already exist and no new tab may be created** — the
seven the D1 requirement names plus `Late Arrival Reconciliation`,
`Daily Archive Index`, `DM Sheet Links` and `Publish Requests`. A tab the
writer cannot find is a refusal, not a creation.

**Layout is a published contract**, not a setting (§2): title row 1, note row
2, blank row 3, headers row 4, data from row 5, on every reporting tab.
`Publish Requests` has headers on row 1 because it is an interface between two
programs. The per-tab sources, writers, write modes and dedupe keys are
`SKILL.md` §7b, generated from `collector.dm_workbook.TABS`; read them there
rather than retyping them, because a heading spelled differently is a
different tab to the writer.

**Validation output schema.** `15-00 EOD Validation` carries **23 columns: the
23 approved My Work columns, then 9 DM Dashboard ones appended at the
right-hand end.** Appended, never inserted — a column inserted in the middle
moves every heading to its right and silently re-points every rule keyed on
header text. What the schema may and may not say:

| | |
|---|---|
| `Decision` may be | `REVIEW` or `NOT VERIFIED`, each with a named reason |
| `Decision` may never be | a score, a rank, `PASS` or `FAIL`. No scoring policy is approved. `automation/write_dm_eod_row.py` **refuses** a payload containing `PASS` |
| An unknown is | `NOT VERIFIED` or the named state, **never `0`** |
| An unresolved identity is | `IDENTITY_UNRESOLVED`. `mapping_confirmed` is false for all 16 members, so fuzzy name matching must not be used (§3.6 is the same rule on the PH side) |
| A gate-held, never-delivered task is | excluded from the workload **and shown** — `Held / Never Delivered` on `09-00 Assignment QA`. Excluding it without showing it would hide the delivery failure |
| A DM Dashboard submission is | a **claim**. It may never raise an assigned-task count, and it is never inferred from a My Work status or folded into one |

**Historical data preservation — the rules, and what enforces each.**

| Rule | Enforced by |
|---|---|
| No historical row is deleted or overwritten | `collector.history_block.merge` — the existing data region is read first, grouped by work date, and rewritten with today's block on top and every other date underneath, newest first |
| A history tab written without a work date is **refused** | `dm_writer.write_block` raises. Merging against `''` would treat the whole tab as one undated block and replace it |
| A history tab whose existing rows cannot be READ is **not overwritten** | `dm_writer.write_block` re-raises. Writing today's block alone would silently delete the record the tab exists to keep |
| A re-run replaces its own date's block, never appends a second reading | `history_block.merge`. Two readings of one day with no way to tell which was real is the failure this prevents |
| Formulas, headers, frozen panes and formats are never in range | only `A5:<last col>` is touched, sized from the sheet's own dimensions |
| One checkpoint may not overwrite another's | `run_dm_checkpoint.SNAPSHOT_TABS` pins `09-00 Assignment QA` to 09:00 and `15-00 EOD Validation` to 15:00, and `--only` is refused on both |
| Every written cell is confirmed by read-back | `dm_writer.write_block` and `write_dm_eod_row.write_and_verify`. A mismatch raises and stops the run — Google accepting a request has never meant the values landed |
| A destructive live write before preservation tests pass | **refused.** `--live` asks; `live_reporting_enabled` in the out-of-repository credential file permits. A `--live` left in a scheduled job's arguments before anyone meant it still runs dry |

**This supersedes the blocker in D1 v3 §14.** That annex, dated 26 November,
reports that `write_block` clears the tab before writing and that the runner
does not preserve other work dates, and concludes a full-roster live write
could delete the read-back-verified 24 November row. **That was true and it
was fixed before the annex was written** — `collector.history_block` landed in
`69829de`. The remaining gap is not the code: it is that every preservation
test runs against a **fake** worksheet, so the proof still owed is a
read-only preview, a recoverable backup, then one authorised `--live` write
with full read-back. That has not happened.

**Source-health classification.** A source that did not answer has no rows,
and **no rows is not zero rows**. The states are `collector.source_gate`'s,
not invented per run:

| State | Meaning | Effect on the tabs |
|---|---|---|
| `COLLECTED` | the source answered | tabs written normally |
| `DB_UNAVAILABLE` | the database refused or was unreachable | `DB_DERIVED_TABS` are **held**: `dm_writer.preserve()` writes `HELD: <reason>` into the note row and clears nothing. Run status `DB_UNAVAILABLE`, **exit 4** |
| `COLLECTION_FAILED` | the read started and failed | as above |
| `NOT_CONSULTED` | the source was not opened on this run | as above; never reported as a zero |
| `SOURCE_UNAVAILABLE` | a named source has no access on this machine — e.g. the My Work summary endpoint, which has no key | recorded by name with its reason, on `Source Health` |
| `SOURCE_THROTTLED` | HTTP 429 after paced retries | a **source fault**, reported separately from a genuine 404, and **never a finding about the employee** |
| `NOT_VERIFIABLE` | no source anywhere declares the answer — e.g. `dm.expected_assignment_schedule` | the cell reads `NOT_VERIFIABLE`, never `0`, and **no employee is reported as missing an assignment** |
| `IDENTITY_UNRESOLVED` | the member's mapping is unconfirmed | the employee is reported, not skipped and not guessed |

`DB_DERIVED_TABS` names the four tabs at risk: `09-00 Assignment QA`,
`15-00 EOD Validation`, `Today's Assignments`, `Late Arrival Reconciliation`.
Only a successful run spends its run key, so the recovery run needs no
`--force`.

**Open item — `Source Health` cannot be made fully idempotent as it stands.**
Its key is `(Work Date, Checked At, Source, Scope)`. Three narrower keys were
each tried and each loses a row: `(Work Date)` let the 09:00 run claim the
date and the 15:00 run append nothing; `(Work Date, Source)` keeps one of the
sixteen `My Work sheet` rows and drops fifteen; `(Work Date, Source, Scope)`
collapses the two checkpoints, so a source that answered at 09:00 and failed
at 15:00 would lose its failure. `Checked At` is therefore in the key, and it
is a wall clock, so **a re-run minutes later appends a second timestamped
set.** Duplication was chosen over a dropped failure. Closing it needs a
`Checkpoint` or `Run Key` column on the tab — a change to a published schema,
and so an approval. Carried in §7 below.

---

## 6.2 Approved BLOS keys, read from the database

Verified 2026-12-09 by a read-only query against `staging_ai.engine_config`
in `order_management_copy` (host 178.18.248.100:5435). These are the values
the engine itself holds; nothing in this section is a value this project
chose.

| Key | Value | What it governs |
|---|---|---|
| `eod_deadline_sl` | **15:00** | The approved EOD submission deadline, Asia/Colombo. |
| `eod_deadline_departments` | 14 departments, `\|`-separated | Who the deadline applies to. Includes `Portfolio Holders`, `Amazon`, `EBay`, `Digital Marketing`. |
| `eod_extra_departments` | `Workflow Automation Team\|Development Team\|Technical Team` | Departments carrying an additional obligation. |
| `eod_announce_windows_sl` | `06:30-08:30\|10:30-17:30` | When the engine may announce. |
| `eod_outcome_window_days` | `7` | Outcome measurement window. |
| `eod_outcome_exclude_status` | `Cancelled\|Canceled\|Refunded` | Statuses excluded from outcome. |
| `eod_outcome_flat_pct` | `5` | Flat percentage used in outcome calculation. |
| `eod_pilot_lead_staff_id` | `136` | The pilot lead: Utharsika. |

### 6.2.1 What 17:15 is, and what it is not

**17:15 is not an approved EOD submission deadline.** It is the pilot
*reconciliation cutoff* carried in `config/team18_pilot.json`, and the
database holds no such value: a query for any row storing `17:15`, `17:45`,
`17:50` or `17:55` in `engine_config` returns **zero rows** (verified
2026-12-09). The approved deadline is `eod_deadline_sl = 15:00` and nothing
else.

The two measure different acts. 15:00 is when an employee must have filed.
17:15 is when this project stops waiting for the board to catch up before
comparing the two sources. Treating the later time as the deadline would
silently forgive 2 hours 15 minutes of lateness.

Teams 19, 20, 22 and 23 carry Team 18's cutoff marked
`INHERITED_FROM_TEAM18_NOT_INDEPENDENTLY_VERIFIED`. That marking is accurate
and must not be removed without a measurement of each team's own working
pattern. Every team's management sign-off is still `PENDING`.

### 6.2.2 No scoring policy is approved

`staging_ai.person_eod_daily` and `staging_ai.completion_review` both carry a
`score` column, and `completion_review` carries `verdict` and
`human_verdict`. **This project reads none of them as an employee score.** No
BLOS scoring policy has been approved, so no score, rank, grade or PASS is
emitted - the rule in `CLAUDE.md` and section 4.4 above. The columns exist;
their approval does not.

## 6.3 The platform brief: what Phase 0 found

The central work-management platform brief (all departments, task
management, escalation, scheduling, UI redesign) was audited on 2026-12-09.
The record is `09_Documentation/PLATFORM_PHASE0_AUDIT.md`, and it is the
reference for what is verified versus claimed. Headlines:

* **1 of 8 groups has a readable source.** `config/sheets.json` does not
  exist, so seven groups have no spreadsheet id. The reader is already
  group-agnostic: this is configuration, not code.
* **Amazon is Firestore-backed with no credential** and must not be marked
  enabled.
* **No approved 09:00 escalation rule exists.** `engine_config` holds no key
  or value of that shape, and `eod_escalation_log` has been dormant since
  2026-10-26. The approved deadline remains `eod_deadline_sl = 15:00` (§6.2).
* **Gate recovery for teams 19 and 20 has never executed** (Windows last-run
  sentinel 30/11/1999), though both tasks are registered.
* **All 29 live automations run on one desktop.** Publishing, validation and
  gate recovery stop when that machine is off. Section 15 of the brief asks
  for that dependency to be accepted and monitored; it is currently neither.
* **The production deployment carries no git commit**, because it was a CLI
  upload. Rollback and incident review have no provenance until
  `vercel git connect` is run.
* Task creation, escalation and bidirectional Sheet sync are **unbuilt and
  unapproved**. No employee score or PASS threshold may be built: none is
  approved.

## 7. Open items

| # | Item | Owner | Blocks |
|---|---|---|---|
| 1 | `dbhub_readonly` password + one `pg_hba.conf` host rule (§3.5). No `GRANT` needed — re-verified live 2026-11-25. **The egress IP is dynamic**: `123.231.101.52` on 24 Nov, `123.231.100.182` on 25 Nov, so a `/32` rule will break. See `09_Documentation/TEAM18_1750_REMAINING_WORK.md` §1. | DBA | the whole PH side; scheduler registration |
| 1b | ~~The five report tabs do not exist~~ — **CLOSED 2026-11-25.** All five existed when checked (created outside this session); the ADD-ONLY migration verified their schema instead of duplicating them. 25/37/20/27/14 headers all pass. | — | — |
| 1c | ~~The 08:30 reconcile pass crashes on every run~~ — **CLOSED 2026-11-25.** `is_imported_ref` now skips `BOT-BP-*` mirrors at all three call sites; the pass exits 3 instead of raising. First clean report since 19 Nov. | — | — |
| 2 | **Management sign-off from Suman (or another authorized approver)** for the 17:45/17:55 schedule. `management_signoff: "PENDING"`. Apirame's approval satisfies the operational gate; this does not bypass it. | Suman | organizational compliance, not function |
| 3 | **Neither scheduled job has ever executed, and the 17:55 one is `Disabled`.** Measured 2026-11-26: `LastRunTime 30/11/1999`, `LastTaskResult 267011` — never run. **Two owner actions are outstanding:** (a) `Enable-ScheduledTask -TaskName 'Team18_EOD_Reconciliation'` — refused to the agent as a destructive action; (b) run `install_daily_0900_validation_task.ps1 -Live -DisableOldQa0900` to register the 09:00 job. Until each has run, logged an exit code and been read back from Google, neither is PASS. | account owner | the PASS claim itself |
| 4 | **Five stale rows keyed `2026-11-25:0900:*`** on `Three-Source 09-00 QA` are artefacts of the pre-fix run and describe a 12:34 reading, not a 09:00 snapshot. Left in place rather than silently deleted. A real 09:00 run overwrites them. | account owner | nothing; they mislead a reader of that tab |
| 5 | Real AL name for the relayed approval (§1.4); `approved_by` now carries a supplied personal name | account owner | audit-trail completeness, not function |
| 6 | D1 requester and dated acceptance criterion on the Developer Dashboard | requester | D1 / S1 compliance |
| 7 | B-07: `ph_holder_staff_map.confirmed_at` is NULL on all 24 rows | Suman | nothing today; the mapping authorises nothing |
| 8 | `Team18_Central_Queue_Publisher_0830` exit 1 — **root cause found and fixed**, see item 1c | — | — |
| 9 | **The two-scheduler decision of 2026-11-26 reverses the change request's own instruction** that the 17:55 job be retired (§5.4). Recorded, approved by the account owner, and the installer gate narrowed from *17:55 must be disabled* to *the two must not fire in the same minute*. Open only until both jobs have run once and the `EOD Summary` overwrite has been observed behaving as §5.4 describes. | account owner | nothing today; it is a claim awaiting evidence |
| 10 | **`DM_Dashboard_EOD_1755` and `Team18_EOD_Reconciliation` both fire at 17:55** (§5.4), against a Google quota counted per minute per user. Found by the DM side on its own merge and not altered: both are approved times, and moving one is an approval decision, not a merge decision. One of the two must move before both run. | account owner + DM owner | running the two 17:55 jobs together |
| 11 | **The suite does not pass from a clean checkout of `main`.** Measured 2026-11-26 on an exported `origin/main` tree: **18 failed, 2494 passed, 12 skipped, 7 errors**, and `test_publish_api_fastapi.py` and `test_publish_requests_gs_parity.py` cannot even be collected. Every cause is a file that exists only as **uncommitted work in the working directory**: the `06_QA/conftest.py` fixture isolating the tests from `~/.eod_secrets/team18_publishers.json` (11 of the failures - that overlay is present on this PC), the untracked `09_Documentation/team18_queue_*.gs` (12 failures and errors), and the untracked `api/` (1 uncollectable file). Any green run reported from this working directory, including this branch's 2,572, depends on them. | account owner | a clean-checkout green suite; nothing in production |

| 12 | **Post 589157 carries Team 18's publishing identity for a Digital Marketing employee** (§1.8). `source_ref = TEAM18-QUEUE-TMP-DM-0001`, `owner_bot = TEAM18_QUEUE`, staff 51. The code defect is fixed and the task is protected from a second submission, but the row itself is **not corrected**: an `UPDATE` on `person_board_post` is a production write nobody has authorised, and the system is read-only against every database by contract (§3.1). The assessment and its risks are in `09_Documentation/BP-589157_REMEDIATION.md`. **No remediation performed.** | account owner + DBA | nothing today; the row misreports which team sent the task |
| 13 | **Post 589157 was rejected by the lead at 14:17:01 SL on 2026-11-27** (`REJECTED BY LEAD (staff 24): Reason OK`), so `closed_at` is set and `PERSON_SHEET_FEED` (every 5 min) will not render it again. Row 14 of the DM Central Task Queue still reads `SYNCED` with a blank `Current Status`, which is true of the submission and **not** of the delivery. The 08:30 reconciliation now reports it correctly as `NEEDS_HUMAN`, "the task was closed before it could be delivered". Whether a rejected task should be re-raised is a business decision, not a code one. | DM owner | nothing; the tab overstates the outcome until someone acts |

| 14 | **`config/team19_mywork_sources.json` is behind the live allocation by two members** (§1.12). The registry lists 4 of team 19's 6 `ph_allocation_employee` members; Thuwaraga (alloc 144, staff 135) and Paul Roshan (alloc 148, staff 134) are missing. Their rows are correct on the tab and now carry their names from `ph_allocation_employee.name`, but the registry is also where each member's **My Work sheet id** lives, so until it is updated those two sheets are not read for the My Work indicator. Adding an entry needs the sheet opened and its title confirmed — the same verification every other entry carries — so it is **not** written from a name match. | account owner | the My Work source for two team-19 members; nothing on `EOD Summary` |
| 15 | **`Assigned Task Count` is not evenly derived across employees** (§1.12 column 7). It is `EodOutcome.assigned_actionable`, unchanged by this redesign, and on 2026-12-01 it read 25 for Jasmini, 11 for Theepana, 3 for Dilani and 1 for Prasath against 3-4 work cards each. Whether a lead's count should include tasks she raised for others is a business question about the existing count, not about the aggregation. Reported, not changed. | requester | nothing; the column may mislead a reader comparing it to the card count |

| 16 | **Immediate My Work delivery reaches 1 of Renuha Team's 4 members** (§1.13). Shanthini (36), Tharshana (144) and Vaishnavi (324) use the v3 one-screen layout and their sheets contain **no formula at all** (`A1:K60` has not one cell starting with `=`), so `collector.sheet_refresh` has nothing to rewrite and no BP-Ref read-back is possible from here. **The v3 sheet writer is not in this repository.** The PostgreSQL submit and the immediate Supabase v2+v3 feed rebuild are unaffected and would work for all four. Two ways forward, both decisions rather than code: have the v3 writer expose a per-employee push this worker may call, or accept that v3 members see a task at the v3 writer's own cadence and stop promising immediate delivery for them. Until one is chosen, nothing here may report DELIVERED for those three. | DM/v3 owner + requester | immediate delivery for 3 of 4 Renuha members; nothing on the EOD reporting |
| 17 | ~~**Renuha Team has no authorised publisher and no publish worker**~~ — **CLOSED 2026-12-02** (§1.15). All three gates are open on the account owner's instruction and `Team20_Publish_Request_Worker` is registered `--live`. Two things that were part of this item are **not** closed and are carried as 20 and 21: no named management sign-off exists, and no task has actually been published for this team. | — | — |
| 20 | **No named management sign-off exists for live task publishing, on any team** (§1.15). CLAUDE.md records it as needing Suman's approval. Every team — 18, dm, 19, 22, 23 and now 20 — is enabled on `approved_by = "Account owner …"` and nothing more; `_management_signoff` is `PENDING` in all six pilot configs. The 2026-12-02 instruction stated that "management approval has now been granted" but **named no approver, date or reference**, and forbade fabricating any of them, so nothing further could be recorded. This is a governance gap, not a code gap: if Suman's approval exists, it needs recording; if it does not, six teams are publishing on the account owner's authority alone. | account owner + Suman | nothing technically; the audit trail for every team's live publishing |
| 21 | **No task has been published for team 20, so its end-to-end chain is unverified** (§1.15). The `Central Task Queue` holds no task row, Task IDs are `MANUAL_ONLY` for this team, and the instruction said to use an explicitly approved pilot request and not to invent a production employee task — none was supplied. The gates, idempotency key, feed-key isolation and refusal paths are all tested; `fn_task_submit` → real `BP-` ref → sheet read-back is not. To close it: the lead types one queue row with a hand-issued `TMP-20-` id and clicks Publish, **or** the requester names a pilot task to use. **Corrected 2026-12-03 (&sect;1.23): there was no Publish to click.** `generate_team_apps_script.TEAMS` covered 19, 22 and 23 only, so this workbook had no queue validator and no `Publish` menu, and its `Publish Requests` tab has never held a row in its lifetime. The five `team20_*.gs` files are now generated; a human must paste them into the workbook's bound Apps Script project, which this machine cannot do (item 24). The worker itself is ready: `Running`, LIVE, heartbeat fresh, `BLOCKERS: none`. | requester / team lead | the only remaining unproven link in team 20's publishing |
| 22 | **The publishing role cannot build a v3 feed — which costs immediacy, not correctness** (§1.16 supersedes the framing in §1.15). `staging_ai.fn_job_person_sheet_feed_v3` has `prosecdef = false`, so it runs as the caller, and `ops_admin` holds **no** privilege on `staging_ai.mywork_feed_slot` (owner `mcp_dbhub`; SELECT/INSERT/UPDATE/DELETE all false). So v3 rebuilds raise permission denied — `V3_FEED_NOT_BUILT` — and since `ops_admin` cannot even SELECT that table, the `slot + 5` read-back is unavailable to the worker too. `fn_task_submit` and the v2 feed are SECURITY DEFINER, which is why those work. **It is not an outage.** `PERSON_SHEET_FEED` (`fn_job_person_sheet_feed_mw`, owner Claude MyWork Bot) rebuilds v2 **and** v3 every **5 minutes** as `mcp_dbhub`, which has the rights, so the three v3 members do receive their tasks — within ~5 minutes rather than instantly. The prepared migration (`11_Closure/sql/2026-12-02_v3_feed_security_definer.sql`, with rollback) would make it immediate: one `ALTER FUNCTION … SECURITY DEFINER`, granting `ops_admin` **no** table privilege. The GRANT alternative is recorded as rejected because two of the four tables hold employees' own answers. **Applied on the recorded approval 2026-12-02, then ROLLED BACK**: SECURITY DEFINER forces the definer `mcp_dbhub`, which has no `dblink` user mapping on `supabase_discord`, so the live push failed for every caller while a dry run still passed. Needs Option C (the missing mapping, which takes a credential) before Option A can be re-applied. See §1.17. Also supersedes item 16's claim that the rebuild "would work for all four". | database owner | immediacy for staff 36, 144, 324 — not their delivery |
| 23 | **A green `PERSON_SHEET_FEED` row is not evidence that a v3 feed was pushed.** Its wrapper `fn_job_person_sheet_feed_mw` has an `EXCEPTION` handler and does no pushing; the `dblink` push is in the inner `fn_job_person_sheet_feed_v3`. On 2026-12-02 the inner push failed for ~14 minutes and the job logged `status = OK`, `error = (none)` twice. Same shape as the 2026-11-18 incident: an outer layer reporting OK over an inner failure. Found while testing something else, not yet fixed, and not ours to fix — the wrapper belongs to `mcp_dbhub`. | database owner / MyWork Bot owner | trustworthy v3 feed monitoring |
| 24 | **The Apps Script Execution API cannot be reached from this machine, so immediate v3 *sheet* refresh stays blocked.** Four things are missing and three are the script owner's to grant: our OAuth token holds only `auth/spreadsheets` (no Apps Script scope); the My Work script project is not in this account's Drive at all (`get_file_metadata` → "Requested entity was not found") and all five visible script projects are `canEdit: false`; the script is not deployed as an *API executable*; and the calling OAuth client is not in the script's GCP project. The one reachable deployment, `mywork_page_base_url` → `/exec`, answers an anonymous GET with a 7.7 KB shell titled only "My Work" and exposes no documented refresh operation — parameters were NOT guessed at on a production endpoint. Scheduled delivery is therefore retained, as instructed. | Apps Script owner (outside this project) | immediate sheet refresh for staff 36, 144, 324 |
| 25 | **The item-ID substitute key is unapproved, so `MATCH` is currently unreachable.** The Daily Task Register has no BP Ref field and employees never type one, so the only route to `MATCH` cannot fire. Item-ID overlap is deterministic and ready (`substitute_key_approved=True`), but approving a substitute key for "the assignment and the EOD agree" is a management decision, not ours. Until then full coverage reports `REVIEW`. | management | `MATCH` ever appearing in the column |
| 26 | **Assigned item IDs are not available at checkpoint time.** They live in `person_board_post.detail`; the My Work feed's Details column is a link, not the text, so `detail=""` is passed. Harmless while item 25 is open (REVIEW either way), but it is the prerequisite for closing it. | us, next change | the item-ID key doing real work |
| 27 | **The assigned-task side is feed-derived, so it forgets closed tasks.** A 2026-12-02 run showed `BP-710256` (open) but not `BP-710252` or `BP-710257`, closed that afternoon and gone from the feed. The same blindness produced the BP-479516 "not started" closure. Historical validation needs the assigned side read from `person_board_post`, which retains them. | us, next change | historical revalidation being trustworthy |
| 28 | **Column 21 exists in code but not on the live tabs, so phase A fails and A2 is skipped for all five teams** (§1.19). §1.18 appended `Assigned Task vs EOD Validation` to `tsr.DETAIL_HEADERS` at 08:52 on 2026-12-03 and correctly wrote nothing to Google; the 09:00 run eight minutes later therefore hit `REFUSED_HEADER_MISMATCH` on `Three-Source Task Detail`, which returns `rc=1` from A and skips A2 by design. `EOD Summary` is unaffected and was written and read back for all five teams. The fix is one Google write per workbook — `automation/add_eod_validation_column.py`, which appends the header at the right-hand end so the twenty existing columns keep their positions — and CLAUDE.md requires the user's go-ahead before any `--live` Google write. **Until it runs, `15-00 EOD Validation` is not refreshed by the 09:00 job and every run will exit 1.** **RESOLVED 2026-12-03**, go-ahead given: `add_eod_validation_column.py --live` wrote `U1` on all five workbooks and read it back, and `validate_headers` now accepts `Three-Source Task Detail` on each. Two obstacles it met: the tabs were exactly **20 columns wide**, so `U1` was outside the grid (`add_cols` widens by one empty column first), and a 429 that was waited out. The 09:14:44 run was the first able to populate the column. | closed | A/A2 passing, and the 09:00 job's exit code meaning something again |
| 29 | **Every Central Task Queue row is attributed to EVERY member of the team, so one BP reference is claimed by several people.** Found 2026-12-03 by the new column, which is the first thing to compare a queue row against one named employee's own EOD. `BP-479516` has exactly one owner in PostgreSQL (`person_board_post.staff_id = 356`, Yathushan, team 18) yet appears on **all five** workbooks' `Three-Source Task Detail`: correctly as staff 356 in team18 (`MY_WORK+CENTRAL_TASK_QUEUE`), and as **staff 324** (team20), **staff 33** (team22) and `NOT_VERIFIABLE`/`alloc 168`/`alloc 169` (team19, team23) - all via `CENTRAL_TASK_QUEUE`. Two causes, both pre-existing: `run_three_source_checkpoint.py:720` builds `mine_queue` with a predicate that only tests `assigned_to` is **non-empty**, never that it is *this* employee - the name says "mine" and the filter is unfinished; and `source_reconcile.reconcile` then does `staff_id=row.get("staff_id", staff_id)`, defaulting an unattributed queue row to **whichever employee is being processed**. The `board` (My Work) side is correctly per-employee (`by_staff_posts.get(sid)`), so only the queue side fans out. Consequences: Detail row counts are inflated roughly by team size, and **column U verdicts on `CENTRAL_TASK_QUEUE`-sourced rows are about the wrong person** and must not be read as findings about that employee. NOT fixed here: the correct filter is `assigned_to` resolved through the identity bridge, which changes every team's Detail content and row counts - a business-visible change, and not what "populate the column" authorised. **RESOLVED 2026-12-03** (§1.20), on the requester's instruction to match by employee NAME. Three defects, not two: the `mine_queue` filter and `reconcile`'s fallback as recorded here, plus the root cause they masked - **every team was reading team 18's queue tab**, because `rlc.operational_sheet_id()` reads `run_live_checkpoint`'s own `DELIVERY` global and this module's `set_team` never rebound it. `collector.queue_assignee` now resolves the typed name against the team's verified roster: exact on a normalised string, declared aliases only, ambiguity and absence resolve to nobody. Measured after: 616 attributions became 76, 338 BP refs across five teams, **0 in more than one team and 0 with more than one staff id**. | closed | column U meaning anything on queue-sourced rows |
| 30 | **244 pre-fix contaminated rows are still on the live sheets, and the fix cannot remove them.** §1.20 stopped NEW cross-team attribution, and five live refreshes on 2026-12-03 confirmed the current code produces none. But `three_source_writer` **upserts on `Task Key` and never deletes a key it has stopped generating** - that is what `append_only` means and it is why a lead's filters survive - so every row the pre-fix runs wrote is still there. Measured on the live `Three-Source Task Detail` tabs after the refresh, against `person_board_post.staff_id` as the authority: **196 FOREIGN rows** (team19 56, team20 28, team22 56, team23 56 - every one owned by **team 18**, the exact signature of the `rlc.DELIVERY` defect) and **48 WRONG-STAFF rows inside team 18** (its own queue fanned out across its five members). Dates 2026-11-27..2026-12-02; team 20 only 12-01..12-02 because it joined on 12-02. 27 BP references appear on more than one team's sheet; `BP-479516` is on all five. Column U now carries a verdict for these rows too, so a wrong row reads as a confident wrong statement about a real person. NOT cleaned up: removing them means deleting or rewriting historical rows on five leads' workbooks, the instruction was to preserve task history, and whether they are deleted, blanked or marked `SUPERSEDED_BY_ATTRIBUTION_FIX` is a business decision. | account owner / requester | the historical half of the Task Detail tabs being trustworthy |
| 31 | **The My Work feed writes oldest-first, so today's tasks are at the bottom of the sheet** (§1.22). Measured 2026-12-03 on Renuha's sheet: `BP-252968` (16 Nov) at row 18, and the day's four new tasks at rows **48, 49, 50, 51 of 51**. Same on the v3 sheets (`BP-710446`, raised that morning, is the last row of 17). A person opening their sheet therefore sees November's overdue items first and must scroll to the end to find what they were given today — which is what prompted "today's tasks should show on the My Work sheet" when in fact all of them were already there, every open task present, nothing missing. Row order is produced inside `staging_ai.fn_job_person_sheet_feed_v2` / `_v3`, owner `mcp_dbhub`, so newest-first is a database-owner change and not ours. Nothing in this repository re-orders a sheet, and nothing should: the sheet carries employees' own typed answers in A/J/K beside each row, so re-sorting rows elsewhere would move their answers away from the task they answered. | database owner / MyWork Bot owner | today's work being visible without scrolling |
| 32 | **Jubista's My Work sheet values cannot be read at all: Google answers 5xx** (&sect;1.22). Staff 110, team 22, measured 2026-12-03 over ~20 minutes and three attempts. The file opens, its two tabs list (`Untitled`, `NLED Listings to validate`) and its grid size reads (1000x26) - but **every read of her cell values** fails: `A4:L4` -> `APIError [503] The service is currently unavailable`, `A1:L60` -> `APIError [500] Internal error encountered`, and a single-cell read hangs in gspread's 5xx retry loop past 300s. **This is not the layout fix, not a quota and not this reader**: a 500/503 is not a 429, metadata on the same file answers fine, and waiting did not clear it. Consequence: her My Work evidence is UNAVAILABLE, and the 2026-11-18 rule governs - an unanswered source has no rows, and no rows is not zero rows, so she must never be reported as having filed nothing. To close: re-read her sheet; if it persists it is a Google-side fault on that spreadsheet and the owner should try resaving or recreating it. | Google / sheet owner | Jubista's EOD evidence being readable at all |
| 33 | **Three more teams' `Assigned To` dropdowns still offer names that resolve to nobody, and team 20's `Objective` column is still free text** (&sect;1.23). Measured 2026-12-03: team18 offers `Abinaya` where the roster says `Abinayaa`; team19 offers `Sarbavi`, `Tharsika Jaffna` and `Mathumathy`; team23 offers `Neethira Bens`. A lead picking one of those gets the row refused for no `staff_id`, so the task reaches nobody's My Work sheet. `automation/set_queue_assignee_dropdown.py --team <key> --apply` fixes each in one write and reads it back, but it writes to three more leads' live workbooks, so it is the account owner's call. Two of those names (`Mathumathy`, team 19, and team 23's) are a **different** cause and the script will deliberately not offer them: they have no `ph_holder_staff_map` row, so there is no staff id to deliver to and a human must confirm the bridge (items 7 and 14's family). Separately, team 20's `Objective` column had no dropdown where team 22 has one. **CLOSED for team 20 on 2026-12-03** once the requester asked for it: `['OBJ-1','OBJ-2','BOTH']` applied to Q5:Q981, 0 existing values the gate would have held, old rule backed up to `03_Data/_queue_objective_validation_before_team20.json`, read back after. Until the same is done elsewhere, `OBJ-9`-class free text reads `OK` in the sheet's own formula and is held invisibly at the gate — how `BP-294275` was lost. | account owner | the next task typed on four teams' queues; nothing already published |
| 34 | **Two of the three DM checkpoints still run `python.exe` behind a console, so a closed window kills them** (§1.24's cause, measured on the DM side). `DM_Dashboard_EOD_1755` was re-pointed at the new `run_dm_checkpoint_hidden.vbs` on 2026-12-03; **`DM_EOD_Validation_1500` and `DM_Assignment_QA_0600` were not** — the identical `Set-ScheduledTask` call was refused to the agent as a destructive action after the first one succeeded. Both wrappers are written and committed (`automation/run_dm_checkpoint.cmd`, `automation/run_dm_checkpoint_hidden.vbs` in the DM worktree) and the pre-change task XML of all three is at `~/.eod_secrets/<task>.backup_2026-12-03_preconsolefix.xml`, so each is one command. The cost of leaving them: `0xC000013A` at 2026-12-01 17:55:04, 2026-12-02 17:55:02, 2026-12-03 15:00:02 and 2026-12-03 17:55:25, each dying ~2s after start, and `03_Data/dm_live_runs.json` proving the loss rather than implying it — `DM:DASHBOARD_EOD_1755` exists for 2026-11-26, 11-27 and 11-30 and then **stops**, and there is no `DM:EOD_1500` for 2026-12-03. **Three consecutive working days of the DM dashboard EOD never happened** while the scheduler reported a kill code instead of a business failure. | account owner (one approval per task) | the DM dashboard EOD existing at all on any given day |
| 35 | **Nothing checks that every working day is actually on the tab, so a hole is only ever found by a lead noticing.** Surfaced 2026-12-04 by the requester — *"15-00 EOD Validation la 03rd oda data kaanala"* — which was correct for four of the five teams at the moment they looked (§1.24). The gap closed itself minutes later when the late 09:00 run reached those teams, but **no code would have reported it either way**. Two things remain. First, **`--eod-previous-day` looks back exactly one working day**, so a day that is genuinely missed is passed over in silence: a run on Monday reads Friday, never the Thursday before it. Recovery is only ever by naming the day — `run_all_teams_1755.py --date <missed day> --live`. Second, nothing compares the dates present in column A of `15-00 EOD Validation` against the working days that should be there. A gap detector reported at 09:00 — the tab's own dates vs the working calendar — is the durable fix and **is not written**. Separately and much more weakly: `Team18_Daily_0900_Validation` carries `WakeToRun = False`, so a sleeping PC makes the run **late** rather than lost (`StartWhenAvailable` recovered it in 6 minutes on 2026-12-04); setting the flag would make it punctual and is one command, refused to the agent as a destructive action. A PC that stays asleep or off all day is the real exposure, and no flag fixes that. | this repo (the gap detector) / account owner (the `WakeToRun` command) | knowing whether a day is missing, rather than being told by a lead |
| 18 | **A worker that starts at logon does not run while the PC is logged off or powered off.** Stated here because the brief asked for it explicitly: the keep-alive trigger restarts a crashed worker, it does **not** make one execute on a machine nobody is logged into. All five publish workers share this limitation, and it is a hosting decision — moving them to a service or a server — not something this repository can fix. | account owner | unattended processing outside logged-on hours, for every team |
| 19 | **A worker behind a visible console window dies with `0xC000013A`** (§1.15). Found 2026-12-02: `Team19_` and `Team20_Publish_Request_Worker` both exited `STATUS_CONTROL_C_EXIT` and left their heartbeats stuck at `starting`, while team18/22/23 — processes started in the logon session at 13:31 and never restarted — were `idle` and seconds fresh. The 10-minute keep-alive dutifully restarted the dead ones, and each new instance died the same way, so the keep-alive masked the fault instead of fixing it. A console process receives a control event when its window closes or its starting session ends. The remedy was already in this repository for the same exit code — `run_live_checkpoint_hidden.vbs` — so `publish_request_worker_hidden.vbs` plus `-Hidden` was added and used for team 20. **`-Hidden` defaults OFF and team18/22/23 were left alone:** re-registering three working workers to fix two broken ones would have stopped the three. Team 19 **recovered by itself** before the session ended (all five heartbeats `idle` at 11–21 s), but still carries the visible-console action and so remains susceptible; the same one-line fix applies, and since it restarts a live worker it is the account owner's call. | account owner | any worker that is ever restarted rather than started at logon — team 19 first |

**Digital Marketing**, added 2026-11-26. P1–P5 are the prerequisite numbers
the D1 v3 requirement §7 uses; they are repeated here under their own ids so
this file carries them too.

| # | Item | Owner | Blocks |
|---|---|---|---|
| DM-1 (**P1**) | **A least-privilege read-only role on `order_management_copy`, and a decision about the one in use.** Restated 2026-11-26: the earlier record — an unusable `postgres` credential — is superseded. The DM runner **connects**, as **`ops_admin`**, holding 5,733 write grants, with **no §3.2a authorisation recorded** and **no name refusal on the DM path** (§3.2). The session is read-only and every statement is screened, so it is not a write path; the grants are present and nobody signed for them. Either record an authorisation under §3.2a or supply a least-privilege role. The `mcp_dbhub` bridge is not a substitute either — it holds the same write grants (§3.7) | Suman, with infrastructure | a role that is either least-privilege or authorised on the record; CP3, the whole-roster run |
| DM-1a | **`run_dm_eod_validation.py` had never read an assigned task** — found and fixed 2026-11-26 (`a608c69`). `collect()` queried `LiveDb` without calling `connect()`, so every run reported `order_management_copy UNAVAILABLE` with a bare `RuntimeError` and `identity UNRESOLVED`. The cause was recorded as the changed `postgres` credential; it was a missing call, and the credential works. **Two runners, two unrelated faults, one shared symptom** — DM-1 is the checkpoint runner's role, this was the validation runner's. Closed, but listed because the earlier record of DM-1 was wrong about it | — | closed |
| DM-1b | **The name refusal does not cover the DM path.** `FORBIDDEN_USERS` is enforced in `ph_reader.build_dsn` and the three-source runner; `dm_sources.connect` → `live_team18.LiveDb` imports neither. Switching it on would stop the installed preview jobs reading the database from their next run, so it is **deliberately not switched on** pending DM-1. `--status` reports the role and raises it as a blocker instead | development, on DM-1's outcome | nothing today; it is the guard that should have caught DM-1 |
| DM-2 (**P2**) | **One human tick on the identity mapping.** `mapping_confirmed` is false for all 16 members. The directory is a system of record for employment, not a sign-off that a given My Work sheet is the one to read. 8 of 13 active Dashboard members do not match on name, and one EOD id already resolves to two different people in the older EOD app — so fuzzy matching must not be used; report `IDENTITY_UNRESOLVED` | Muguntha, with Suman | any per-employee published figure being attributable |
| DM-3 (**P3**) | **An approved execution time and access policy for a LIVE run.** Two **preview-only** jobs are installed and publish nothing (§1.6); a job that *writes* is not approved and not installed | Suman | `--live` on a schedule; `Today's Assignments` and `Employee Task Updates` going stale |
| DM-4 (**P4**) | **The `dm_dashboard` password must be rotated** — exposed in a development session transcript on 2026-11-25 — and **percent-encoded** at the same time: it contains `@ # $ & !` un-encoded, so the stored URL is not parseable as a URL | infrastructure | immediate; nothing else waits on it, which is why it is easy to leave undone |
| DM-5 (**P5**) | **The My Work summary endpoint access key** is not supplied. Recorded as `SOURCE_UNAVAILABLE`; the database and `person_sheet_position` are used instead and are stronger delivery evidence | the project | nothing today; it is a weaker source than what replaced it |
| DM-6 | **`Source Health` has no checkpoint discriminator** (§6.1). Its key has to include the wall-clock `Checked At`, so a re-run appends a second timestamped set. A `Checkpoint` or `Run Key` column would close it — a change to a published schema | account owner | exact re-run idempotency on one tab, not correctness of any figure |
| DM-7 | **D1 is not complete.** The requirement document itself records `AWAITING REQUESTER CONFIRMATION`: neither Muguntha's requester confirmation nor Suman's sign-off has been posted as text on the Developer Dashboard task. **No approval recorded anywhere in this repository may be read as given** | Muguntha; Suman | D1 / S1 compliance. Nothing technical |
| DM-8 | **A scheduled DM run leaves almost no evidence.** `team_profile.DM` already declares `log_name = dm_live_checkpoint.log` and `TeamProfile.log_path` already resolves it — but **nothing calls it on the DM path**, the installer adds no redirect, and the file does not exist on this machine. So `LastTaskResult` is the only trace a scheduled DM run leaves anywhere, where Team 18 has `%LOCALAPPDATA%\team18_live_checkpoint.log`. The declaration without the write is the whole of the gap | development | diagnosing any scheduled run, live or preview |
| DM-9 | **`15-00 EOD Validation` has two writers that have never been run against each other.** `run_dm_checkpoint.py` merges a block keyed on work date; `write_dm_eod_row.py` upserts one row keyed on `(Work Date, Employee)`. Both preserve other dates; no test exercises one after the other on the same tab | development | an untested ordering, before any full-roster live write |

---

## 8. Provenance

Every value and every claim in this file was read from the live systems or the
repository on **2026-11-25**, read-only: trigger function bodies via
`pg_get_functiondef`; `send_permit`, `engine_config`, `task_kind_rule`,
`job_registry` and `v_person_canonical` by `SELECT`; `daily_task`'s 25 columns
and `dbhub_readonly`'s privileges by `SELECT` against `ph_dashboard`; the
scheduled tasks by `Get-ScheduledTask`; the test counts by running the suite
(**2,255 passed, 5 skipped** on 2026-11-25, after the DM pilot was merged in).

No password, DSN, spreadsheet id or feed key appears in this file. People are
identified by id and role, following `CLAUDE.md`.

**Version 1.1.0, 2026-11-26.** Added §3.7 (the Digital Marketing objects that
may be read, and the three access paths), §6.1 (the DM output contract,
validation output schema, historical-preservation rules and source-health
classification), the BLOS integration status block in §1.5, and nine DM open
items in §7. Everything new was read read-only that day: column names, types,
keys and row counts from `information_schema` and `pg_constraint` against
`order_management_copy`; the grants held by the investigation role itself; the
fourteen tab shapes and their write modes by importing
`collector.dm_workbook`; the two scheduled tasks by `Get-ScheduledTask` and
`Get-ScheduledTaskInfo`; and the test counts by running the suite. `dm_dashboard`
was **not** re-read — no bridge, and its only credential is DM-4.

Two statements in version 1.0.0 were **wrong and are corrected, not quietly
dropped**: §1.6 said no DM job is installed (two preview-only jobs are), and
the D1 v3 annex's history-loss blocker was already fixed by
`collector.history_block` before the annex was written.

**No production database row and no Google cell was created, changed or
deleted.** No approval is recorded here that has not been given: D1 itself is
`AWAITING REQUESTER CONFIRMATION` (DM-7).

### 1.37 The PH Workspace renders the worksheet, not a summary of it — IMPLEMENTED 2026-12-10

#### Six tabs, one worksheet each

`workspace.SOURCE_TAB` maps each tab to exactly one worksheet, and
`workspace.TABS` carries six in this order: Today's Assignments,
**Today's Tasks**, 09:00 Assignment QA, Escalation History, EOD Summary,
15:00 EOD Validation. The five original keys are unchanged, so a URL
anyone has already shared still opens the same panel.

| Tab | Worksheet | Header row | Columns |
|---|---|---|---|
| assignments | `Today's Assignments` | 4 | 16 |
| tasks | `Central Task Queue` | 4 | 20 |
| qa0900 | `09-00 Assignment QA` | 4 | 17 |
| escalations | `Escalation History` | 4 | 22 |
| summary | `EOD Summary` | **1** | 25 |
| validation | `15-00 EOD Validation` | 4 | 23 |

#### Why the page was showing summaries

Not the templates. `ph_sheet.TABS` listed five worksheets, so three were
never read at all; and `EOD Summary` has no banner, so its header is on
row 1 while the other five are on row 4. One hard-coded header row is
wrong for both — it eats the banner as data or the header as a banner.

#### Headers are read by name, every time

`ph_tabs.SCHEMA` is the capture verified against all five live workbooks
on 2026-12-10. It is used **only to report drift**, never to decide what
to render: the columns shown are the worksheet's own, in its own order,
read from its own header row. A renamed column therefore appears under
its new name beside a `SCHEMA_DRIFT` warning, instead of vanishing.

Verified: one header signature per worksheet across all five teams. No
team needed a special case, and none is coded.

#### One batched read

`read_live` fetches every worksheet in a single `values_batch_get`.
Eight worksheets per team would otherwise be eight requests against a
per-minute read quota already shared with six publish workers.

#### Role scope on dict rows, failing closed

`access.filter_rows` matches `row.staff_id` on report objects and cannot
be used on worksheet rows; two of the six worksheets carry no staff id
at all. `ph_tabs.narrow` uses the id column where the worksheet has one
and the person's name where it does not, and when it can identify the
reader by **neither** it returns **no rows** with a note saying so.
Showing every colleague's figures to someone scoped to their own renders
perfectly and is the reason this fails closed rather than open.

#### What a published task is

`ph_tabs.queue_states` counts SAVED_TO_SHEET, PENDING_SYNC, PUBLISHED,
FAILED and system-closed separately. **PUBLISHED is decided by a BP
reference being present**, never by a `Sync Status` cell claiming
success — the cell is written by the same code that would be wrong about
it. A row with no Task ID is counted, not skipped: that skip once hid an
URGENT task for a whole day. Cancelled, withdrawn, superseded,
system-closed and QUALITY_HOLD rows are shown, labelled, and are never
employee completions.

#### Task origin is read, never inferred

From the worksheet's own `Task Source` cell. A blank cell reads
**UNKNOWN** and stays that way. A Discord task and a lead's task can be
worded identically, so a title is not evidence of an origin.

#### No CSS and no JavaScript were added

The module ships neither (§1.1), including inline `style` attributes.
The instruction's expandable rows and column-visibility control are met
with `<details>`, a server-side `?cols=all`, the host's existing
`.table-scroll`, and a plain GET form for the filters.

A template filter was built for the dynamic columns and then **removed**:
`{% load %}` resolves only from an installed app's `templatetags`, and
this module is vendored into hosts whose `INSTALLED_APPS` and template
`libraries` it does not control. `Table.display_rows` pairs each column
with its value in Python instead. It rendered locally and would have
raised `TemplateSyntaxError` in production; the render tests caught it.

#### The work date travels

With every tab link and every team link. Choosing a date and changing
tab must not reset to every date, because the next tab then reads as a
much busier day than the one being looked at. A date another team has no
rows on shows as "no rows match" with a way to clear it — never as a
different day's work.

The dates offered are the worksheet's own, never the clock: on a Monday
the newest date it holds is Friday's. The default is **every date**, so
Escalation History shows the history the instruction asks for; no date
is invented and no new business limit is introduced.

#### A refresh is bounded, filtering is free

Filtering narrows the cached reading and costs no Google quota. Only
`?refresh=1` re-reads, and only once every `MIN_REFRESH_SECONDS` (§1.34).

#### A form save is still not a publish

`ph_add_task` reports the Sheet write, the readback, `PENDING_SYNC`, and
`NOT ISSUED` for the Task ID and BP reference, and now links to Today's
Tasks. That link is the only step a reader can verify independently: the
readback re-reads the row it just wrote, whereas the queue tab reads the
worksheet from the start. No publisher is activated and no dry-run
restriction is bypassed.

### 1.38 Dashboard Add Task enrols for publication — IMPLEMENTED 2026-12-10

#### The step that was missing

The chain existed from a lead's Apps Script click
(`09_Documentation/team18_queue_request.gs` appends a
`PUBLISH_REQUESTED` row) and **not** from the dashboard's Add Task form,
which wrote the queue row and stopped. A task created on the dashboard
waited for someone to open the spreadsheet and click. `publish_enroll`
closes that gap and nothing else.

#### It is not a publisher

It writes ONE row, on ONE tab, and that row is an intent. Only
`staging_ai.fn_task_submit` returning a `post_id` makes a task, and only
`automation/publish_request_worker.py`, on the authorised machine, may
call it. `publish_enroll` holds no DSN and no URL — asserted by a test
that greps its own source — and writes no `Task ID`, `BP Ref`,
`Sync Status` or `Current Status`.

Every column name, state and id format is **imported** from
`collector.publish_requests`. None is retyped: a second spelling of
`Request ID` is how the Apps Script mirror and the Python worker would
drift.

#### The Task ID is a prerequisite, not an output

A request is keyed `<work date>:REQ:<Task ID>:<n>` and the worker rejects
a queue row carrying no `Task ID`. The dashboard cannot issue one —
`sheet_writer.PROTECTED_COLUMNS` forbids it, because a form that can
write `Task ID`, `BP Ref` and `Sync Status` can fake a publishing state.
A row saved without one is `AWAITING_TASK_ID`: nothing is written, the
reason says what has to happen, and `enrol` is idempotent so calling it
again once the id exists is how the row is picked up.

#### Concurrency: no lock is available, and none is pretended

The dashboard runs on Vercel, where the filesystem does not outlive the
request, the Django cache is `LocMemCache`, the only PostgreSQL
credential opens **READ ONLY** sessions at the server, and no Redis, KV
or Blob store is provisioned. The Google Sheet is the only durable medium
it can write, and the Sheets API has no compare-and-swap.

So three things carry the weight instead:

1. **The Request ID is deterministic** — sequence pinned to 1 — so two
   concurrent executions compute the *same* id. Identical ids collide and
   are caught by `publish_requests.duplicate_request_ids`; `:1` and `:2`
   would look like two legitimate requests and be worked twice.
2. **`dedupe_claimable` leaves at most one claimable row per Request ID
   and per Task ID**, tie-broken on row position so every worker and
   every retry chooses the same row. `superseded_duplicates` returns the
   rest so they can be marked rather than left looking unprocessed.
3. **`task_delivery.existing_submission` on `source_ref` remains
   load-bearing** and is not reimplemented. Two duplicate requests cannot
   become two tasks; the second is `RECOVERED`, not inserted.

#### The seven states, all mapped to something that already exists

`ph_tabs.publish_state` returns one of `AWAITING_TASK_ID`,
`SAVED_TO_SHEET`, `PENDING_SYNC`, `PUBLISH_REQUESTED`, `PUBLISHING`,
`PUBLISHED`, `FAILED`, `CLOSED`. No new state is written anywhere:
`PUBLISHING` is a display label for `publish_requests.PROCESSING`, and
nothing writes the word.

Precedence is **closure, then reference, then request, then cell**. A
withdrawn task is not publishable however recently someone asked; a BP
reference outranks every cell because it means the board has the task.

`PUBLISHED` is decided by a reference, never by `Sync Status = SYNCED`.
`PublishState.has_reference` is deliberately not called `published`:
`state == PUBLISHED` with `has_reference` False is correct and real — a
`SUBMITTED` or `WRITEBACK_PENDING` request means the task exists while
the reference has not reached the row yet, and one flag would force those
two facts into one.

#### `Publish Requests` is read, never written, by the dashboard

Added to `ph_sheet.TABS` read-only, header on row 1, so the page can
report `PUBLISH_REQUESTED` and `PUBLISHING` at all. `assert_no_write`
still guards every call. `requests_from` returns **None** when the tab
was not read and `()` when it was read and is empty — collapsing them
would make a stopped reader look like an empty queue.

#### Hand-typed queue rows are NOT enrolled, and do not need to be

`run_queue_publisher.eligible_rows` requires only a usable `Task ID` and
`Sync Status = PENDING_SYNC`; it does **not** require a request. So the
17:45 pass already publishes every eligible row however it got there.
Enrolment buys immediacy, not coverage.

A blanket sweep was investigated and rejected: a Sheet write per row
against a quota already shared with six publish workers, and a request
for a row a lead is still typing — a hand-typed row is edited over
minutes, so enrolling it the moment a Task ID appears would queue a
publication of a half-written task that `queue_rules` then REJECTS,
which reads as "the system refused my task". `eligible_for_enrolment`
therefore only reports, takes no client and performs no I/O.

Apps Script `onEdit` is not an alternative: Google does not fire it for
API writes, so a trigger-based design would miss every row the dashboard
and the bots create — exactly the rows at issue.

#### Team 18 only

`ENROLLED_TEAMS = ("team18",)`. The other four keep their existing
workflow: their publisher contracts, identity mappings and
authorisations are unverified, and a task enrolled for a publisher who
may not be allowed to publish it would fail at submission time, on real
work, in front of a lead.

#### This is not PC-independent

`worker_health` reads the worker's own `HEARTBEAT_CELL` off the request
tab, because a local log file proves nothing to a dashboard. `ALIVE`,
`STALE`, `NEVER_SEEN` and `UNKNOWN` are four different answers, and
`UNKNOWN` is never reported as `STALE` — saying "the worker is down" on
a failed read would be a guess.

While the authorised machine is off or logged out, a request stays
`PUBLISH_REQUESTED` and nothing publishes. Every one of those jobs runs
`Interactive`, so it stops at logout, not only at shutdown. The page
says this where a request has been queued.

#### Writes are OFF until armed — §12 of the instruction

`DEPARTMENT_EOD_ENROL_PUBLISH` must be explicitly set to `1/true/yes/on`
before any request row is written. Unset — the production default — the
request is computed, shown in full, and **not written**; the task itself
saves normally and the 17:45 pass still publishes it.

Writing a request is not itself a publication, but a tab accumulating
real requests would publish them all the moment a worker started with
`--live`, and nobody would have approved those tasks individually.
`commit` alone cannot arm it: `commit` means the user confirmed, the
switch means this deployment may write requests, and both are required.
Arming does not bypass any refusal.

### 1.39 Automatic enrolment, per department — IMPLEMENTED 2026-12-10

Management approval for automatic task publishing was confirmed on
2026-12-10. The instruction was to extend enrolment to all five PH teams
and every other supported department, using each one's verified
publishing contract, and to leave a department DISABLED with its exact
blocker where that contract is not verified.

#### Seven departments, three gates, and a list nobody can edit

`publish_departments` judges each department against gates, not against
a roster. Adding a department is not a code change; it is approving that
department's Task ID namespace and arming its switch. Nothing below can
be satisfied by editing the module.

1. **A publishing contract.** `publish_profile` must know the
   department, which gives its bot identity and `source_ref` prefix.
   Without both there is no request the worker could act on and nothing
   that could recognise the task again.
2. **A Task ID namespace approved for AUTOMATIC issuing.**
3. **That department's own armed switch**,
   `DEPARTMENT_EOD_ENROL_PUBLISH_<KEY>`.

The switch is deliberately **last**. Arming a department whose namespace
is MANUAL_ONLY does not enable it, and a test asserts that.

#### The real blocker, measured

| Department | Contract | Namespace | Enrolment |
|---|---|---|---|
| Team 18 / Utharsika | `TEAM18_QUEUE` | `TMP-18-` **AUTOMATIC** | **ENABLED** |
| Team 19 / Thuwaraga | `TEAM19_QUEUE` | `TMP-19-` MANUAL_ONLY | blocked |
| Team 20 / Renuha | `TEAM20_QUEUE` | `TMP-20-` MANUAL_ONLY | blocked |
| Team 22 / Jubista | `TEAM22_QUEUE` | `TMP-22-` MANUAL_ONLY | blocked |
| Team 23 / Jasmini | `TEAM23_QUEUE` | `TMP-23-` MANUAL_ONLY | blocked |
| Digital Marketing | `DM_QUEUE` | `TMP-DM-` MANUAL_ONLY | blocked |
| eBay | `EBAY_QUEUE` | `TMP-EBAY-` MANUAL_ONLY | blocked |

Six of the seven are blocked by **gate 2**, and that is not a
technicality. A publish request is keyed on a Task ID; the worker
rejects a queue row without one; and the dashboard cannot issue one
because `sheet_writer.PROTECTED_COLUMNS` forbids it — a form that can
write `Task ID`, `BP Ref` and `Sync Status` can fake a publishing state.
Under MANUAL_ONLY the issuer writes **no cell** and exits 3, by a dated
written approval per team (Apirame, 2026-11-27 to 2026-12-04).

So those six have no route from "saved on the dashboard" to "has an id",
and enrolling them would produce requests the worker must refuse — on
real work, in front of a lead. Flipping MANUAL_ONLY to AUTOMATIC is a
decision about **who may mint identifiers on a shared board**, taken per
team and recorded with its approver. It is not implied by approval to
publish automatically, and the module will not infer it.

Their existing workflow is unchanged and is not broken: a lead's Apps
Script Publish menu still works, and the 17:45 pass still publishes
every eligible row.

#### Worker liveness is reported, not gated

A request for a department whose worker is stopped is not wrong, it is
waiting: the row is durable and is claimed when the worker next runs.
Gating on liveness would mean refusing to record intent during a
restart. Verified 2026-12-10: all six `*_Publish_Request_Worker` tasks
(DM, Team 18, 19, 20, 22, 23) are Running with `--live` on a 20s
interval. There is no eBay worker, so eBay would not have a 20-second
path even with its namespace approved.

#### The running workers are a DIFFERENT checkout, and were verified

The five PH workers run from `Peries-EOD-Validation-Team-Configurable`
(branch `feature/team18-three-source-eod`, head `03fa3fe`) and DM from
`dm-eod-d1` — not from this repo. The request contract was therefore
compared field by field across all three checkouts before arming
anything: `TAB`, `COLUMNS`, `STATES`, `CLAIMABLE`, `OPEN`, `TERMINAL`,
`MAX_ATTEMPTS`, `HEARTBEAT_CELL`, `STALE_PROCESSING_MINUTES` and the
`Request ID` format are **identical**. The only difference is
`dedupe_claimable`, which exists here and not there: an addition, so the
live workers read a dashboard-written row correctly.

The consequence is honest: duplicate *resolution* is weaker on the live
workers until that checkout is updated, because they claim with
`claimable`. Duplicate *publication* is unaffected, since
`existing_submission` is in all three.

#### Atomic duplicate prevention: PREPARED, NOT APPLIED

The instruction said never to treat a read-before-insert lookup alone as
a guaranteed concurrency lock. Measured on `staging_ai.person_board_post`
in `order_management_copy`:

- `person_board_post_pkey` is on `post_id`, not `source_ref`.
- `person_board_post_source_ref_idx` is `(staff_id, source_ref)` and is
  **NOT unique**.
- `person_board_post_gap_ledger_src_uk` IS unique on
  `(source_ref, staff_id)` but only `WHERE created_by = 'Daily gap
  ledger'`, which excludes every queue bot.

So there is no atomic guard today, and `existing_submission` is exactly
the read-before-insert the instruction names. In practice it has held —
36 queue posts across TEAM18/20/22/23, zero duplicates — but practice
is not a constraint.

`05_Database/migrations/2026-12-10_queue_source_ref_unique.sql` adds the
real one, scoped `WHERE created_by LIKE '%\_QUEUE via fn\_task\_submit'`.
It is **not table-wide on purpose**: across all 27,752 rows, 54 groups
and 80 excess rows share a `(source_ref, staff_id)` under other bots —
`Grok Bot t35u` has 15 posts on one `source_ref` — so a table-wide
unique index would be a false statement about the data and would fail to
build. The `_QUEUE` bots are strictly 1:1.

It is **not applied**: `CREATE INDEX` needs ownership of the table,
which belongs to `dbhub_mcp`. This session's role, `mcp_dbhub`, has
schema CREATE but is not the owner, and its connection is read-only in
any case. Applying it needs `dbhub_mcp` or a superuser in a read-write
session.

Once applied, a race ends correctly: `fn_task_submit` is a bare INSERT
with no `ON CONFLICT` and no exception block, so the loser gets a unique
violation recorded as FAILED, and its retry finds the winner's post and
returns RECOVERED. One task, one post, one reference, and the near-miss
becomes visible instead of silent.

#### TMP-18-0010 stays excluded, with evidence

Its request is `FAILED`, attempts 1 of 3, `bp_ref` empty — it failed
because KIND:GENERAL was CLOSED (SELFTEST FAIL LPT-022-L1 at 05:41,
closed by `dbhub_mcp` at 05:45). `CLAIMABLE` is `(PUBLISH_REQUESTED,)`
only, so nothing retries a FAILED row on its own; `retryable` is
advisory, meaning a human may click Publish again to make a NEW request.
Its queue row is CANCELLED, so `eligible_rows` skips it regardless.
Pinned by a test asserting such a row does not even open a connection.

#### Enabling a worker publishes no backlog

Arming enrolment changes only what happens on a *future* dashboard save.
It runs no sweep, and `eligible_for_enrolment` takes no client and
performs no I/O. The existing `PUBLISH_REQUESTED` backlog is empty:
0 claimable rows on Team 18 today.

### 1.40 Team 18 autopublish — the Task ID step, and what it proved

#### The gap it closes

A task created on the dashboard saved correctly and stopped: it had no
Task ID, a publish request is keyed on one, and nothing issued ids on a
schedule. `automation/run_team18_autopublish.py` closes that on the
authorised machine, where the credentials and the live worker already
are. It calls `queue_intake`, `issue_task_ids` and `publish_enroll`
unmodified, holds no DSN, and a test greps it to prove so.

#### It enrols only ids it issued in the same run

Structural, not a filter. A row that already has an id cannot be issued
one, so it can never enter the enrolment list. `TMP-18-0005` (URGENT,
2026-11-20, never published) and `TMP-18-0010` (CANCELLED) both already
have ids, so neither can be reached — asserted by test, and printed by
`--status` so the exclusion is visible rather than merely true.

#### Serialization, because the index is not applied

The uniqueness migration needs the table owner `dbhub_mcp`; it is not
applied, so `existing_submission` is still a read-before-insert. Two
things stand in:

1. **Exactly one writer.** `DEPARTMENT_EOD_ENROL_PUBLISH_TEAM18` was
   **removed from Vercel**, so no web execution can create a request.
   The job arms enrolment inside its own process only. This is a
   standing condition: setting that variable again makes the claim
   false, and `warn_if_second_writer` says so.
2. **That one writer is serialized** by an exclusive `O_CREAT|O_EXCL`
   lockfile on a real filesystem — the thing Vercel lacks — plus
   `MultipleInstances IgnoreNew`. A stale lock is taken over so a
   crashed run cannot block the schedule for ever.

#### VERIFIED END TO END, AND NOT A PASS

Run 2026-12-10 14:31–14:32 Asia/Colombo, one controlled task created
through the production dashboard:

| Step | Result |
|---|---|
| Dashboard save | SAVED, readback confirmed, row 34 |
| Enrolment at save time | `AWAITING_TASK_ID` — correct, no id yet |
| Task ID issued | `TMP-18-0011` WRITTEN |
| Re-read | confirmed in the cell |
| Publish Request | `2026-12-10:REQ:TMP-18-0011:1`, PUBLISH_REQUESTED |
| Worker claim | PROCESSING at 14:32:13, run `20261210T081120-0a11d3` |
| Submission | **FAILED at 14:32:22** |
| PostgreSQL post | **none** — 0 rows for `TEAM18-QUEUE-TMP-18-0011` |
| BP reference | **none** |

The failure is external and pre-existing: `KIND:GENERAL` is `CLOSED`,
changed by `dbhub_mcp` at 2026-12-10 05:45:00, reason `SELFTEST FAIL
10 Dec 05:41 SL (DAILY_0530): LPT-022-L1`, reopening only on a full
self-test PASS. Verified directly in `staging_ai.send_permit`, not taken
from the worker's message.

The worker's own detail says *"NOT submitted, and the Task ID is NOT
spent"*, so `TMP-18-0011` publishes under the same reference once the
scope reopens. Nothing was lost and nothing was double-written.

**This is not a PASS.** Every step this work owns behaved correctly, and
no real BP reference exists. The scheduled task is therefore prepared
(`automation/install_team18_autopublish_task.ps1`, dry run by default,
`-Remove` to roll back) and **not registered**: running it unattended
now would accumulate FAILED requests against a shut gate.

#### Two production bugs found by doing this

**`ModuleNotFoundError: No module named 'google_credentials'`.**
`automation` is not on `sys.path`, so a bare import of the credential
helper works only if something else walked the tree in the same process.
`ph_sheet` did; `sheet_writer` and `publish_enroll` did not. So the same
Add Task saved on one serverless instance and failed on a cold one — and
the earlier successful write was luck, not a working path. The walk now
lives in `department_eod/google_client.py`, once, with tests asserting
no caller imports the helper directly and that the walk exists in
exactly one module.

**The failure was unreadable.** The handler reported only
`type(exc).__name__`, which is safe and undiagnosable. `safe_error` now
keeps the message and masks anything credential-shaped **by value, not
by key** — an exception message does not label its parts, so a filter
looking for a `password` key sails past a DSN or a bare OAuth token. The
first bug was only findable once the second was fixed.

#### Not PC-off

Every job is `LogonType Interactive`, so it stops at logout, not only at
shutdown. `10_Deployment/CLOUD_MIGRATION_PLAN.md` holds the no-cost
plan: SL02 as Plan A (38 units ready, blocked on authentication only),
GitHub Actions as Plan B for enrolment only — Actions cannot host a
20-second publisher and would move the Google credential off this
machine. The plan's checklist makes the point that matters: a second
machine able to publish makes the single-writer lock false, so the
uniqueness migration must be applied before any publisher moves.

### 1.41 There is no Team 23 publishing mechanism — INVESTIGATED 2026-12-10

It was reported that Team 23 Jasmini had a publishing mechanism able to
work while `KIND:GENERAL` was CLOSED, and that Team 18 should reuse it.
**No such mechanism exists.** Nothing was implemented, because there was
nothing to reuse.

The belief is understandable: Team 23 published successfully as recently
as 2026-12-09 09:55, which was before the permit shut at 05:45 the next
morning. The difference was the date, not the code.

#### What Team 23 actually uses

The same thing every team uses, parameterised by `--team`:

| | Team 18 | Team 23 |
|---|---|---|
| script | `automation/publish_request_worker.py` | the same file |
| checkout | `Peries-EOD-Validation-Team-Configurable` | the same |
| function | `staging_ai.fn_task_submit` | the same |
| writer | `PostgresBoardWriter` | the same class |
| bot | `TEAM18_QUEUE` | `TEAM23_QUEUE` |
| source_ref | `TEAM18-QUEUE-<Task ID>` | `TEAM23-QUEUE-<Task ID>` |

`PublishProfile` has nine fields and **all nine are identity**: team
key, source_ref prefix, bot name, log and heartbeat filenames and their
env overrides, and the publisher overlay. There is no field in which a
team could differ in *how* it publishes. Pinned by
`06_QA/tests/test_one_publisher_for_every_team.py`.

`automation/add_team23_fresh_queue_rows.py` is the only Team-23-named
script, and it is not a publisher: it copies two approved queue rows to
fresh Task IDs and makes no database call. It exists because
`TMP-23-0004/0005` were **HELD by the Prime provenance gate** and the
remedy was new ids for the same approved content — the opposite of a
bypass.

#### Why Team 23 published and Team 18 did not

The permit is on the **task kind**, and the kind comes from the task's
own text by regex in `staging_ai.task_kind_rule` (five rules: DESIGN,
LISTING_CONTENT, PPC, PURCHASE, SALES_PRICING). Text matching none falls
through to `GENERAL`.

Of Team 23's 11 posts, **nine resolve to `GENERAL`** and were SENT on 2,
4, 8 and 9 December — while that permit was OPEN. Its other two resolved
to `LISTING_CONTENT` and were HELD by `PRIME_GATE` anyway.

Since the closure at 2026-12-10 05:45, measured across **every** bot:

| Resolved kind | SENT | HELD |
|---|---|---|
| GENERAL | **0** | 92 |
| LISTING_CONTENT | 9 | 77 |
| PPC | 0 | 26 |
| PURCHASE | 0 | 1 |
| SALES_PRICING | 0 | 9 |

Zero GENERAL tasks have been sent by anything since the gate shut. Team
23 can no more publish one right now than Team 18 can. `LISTING_CONTENT`
passing is the gate working correctly, not a route around it.

There is also no per-team `SENDER_JOB` permit: no scope matching the
queue bots exists, so all seven departments are gated identically at
`TASK_KIND` and nowhere else.

#### The route that would "work", and why it is not taken

A task whose text genuinely resolves to `LISTING_CONTENT` or another
open kind publishes today. Rewording a GENERAL task to match one would
be **misclassification** — expressly excluded by the instruction, and
the gate exists precisely to stop a task reaching a department that does
not own that work.

#### The authorised way out

`automation/recover_kind_general.py`, which already exists. It runs the
whole leader-promise bank through the runner PART F recognises so
`LPT-022-L1` passes, which is what
`fn_job_send_permit_own_tests_reopen` requires. It needs
`--i-am-the-database-owner`, previews by default, and **refuses to
commit unless each OPEN → CLOSED collateral transition is named**: the
same run closes scopes whose tests fail, and at least one guards another
team's delivery. Reopening PH's publishing can stop someone else's. That
is a decision for the database owner, not a side effect.

No permit record was changed, no self-test disabled, no task kind
reclassified, and no lower-level function called.

### 1.42 KIND:GENERAL recovery previewed — DO NOT COMMIT IT

Previewed 2026-12-10 ~14:59 Asia/Colombo with
`automation/recover_kind_general.py --i-am-the-database-owner`. Preview
is the default and the transaction is always rolled back; the run
reported `rolled back; nothing persisted`. No permit record was changed.

#### It does not work, and it costs another team

```
BEFORE  LPT-022-L1  FAIL  SENT mirrors=0        KIND:GENERAL = CLOSED
        fn_leader_promise_run: total=316 pass=292 fail=24
        fn_job_send_permit_own_tests_reopen: nothing to reopen
AFTER   LPT-022-L1  FAIL  SENT mirrors=0        KIND:GENERAL = CLOSED
        scopes OPENED (0): none
        scopes CLOSED (1): JOB:CONTENT_DELIVERY
```

So committing would close `JOB:CONTENT_DELIVERY` — currently **OPEN**,
reopened 2026-11-16 because every self-test of that scope passed — and
would **still leave `KIND:GENERAL` closed**. There is no upside to
weigh against the collateral. It must not be committed in this state.

#### THE COLLATERAL IS AN ARTIFACT OF THE CREDENTIAL, NOT A REAL FAILURE

`JOB:CONTENT_DELIVERY` re-ran 13 tests and 10 failed, all with:

    ERROR: permission denied for table listing_sku_index

Verified directly: `staging_ai.listing_sku_index` is owned by
`mcp_dbhub`, and **`ops_admin` — the writable credential this script
uses — has no SELECT on it**. The tests did not find a defect in content
delivery. They failed because of who ran them.

**This is a defect in the recovery route, and it is the important
finding here.** The self-test bank's verdicts are credential-dependent,
so running it under a lesser role manufactures failures, and the bank
closes a scope on each one. A healthy scope guarding another team's
delivery would be shut by a permission error in the role that happened
to run the bank — silently, and recorded as a self-test failure
indistinguishable from a real one.

Anyone committing this route must therefore either run it as a role
holding SELECT on every table the bank's tests read, or accept that the
named collateral may be spurious. `--accept-collateral` makes the choice
explicit, which is why the script refuses without it, but the flag
cannot tell a real failure from a permission one.

#### Why LPT-022-L1 still fails

`SENT mirrors=0`: the post is sent, and no `LEAD_REVIEW_MIRROR` row is
created for the lead. The mirror insert in
`fn_person_board_content_gate` writes an APPROVE row with
`source_ref = 'LEADREV:'||post_id`, and the test wants one.

PART F is **not** the obstacle, contrary to what
`recover_kind_general.py`'s own docstring assumes. It reads:

```sql
AND NOT (sp.reason LIKE 'SELFTEST FAIL%'
         AND current_setting('staging_ai.lpt_running', true) = 'on'
         AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\(')
```

`fn_leader_promise_run` is exactly the runner the script uses, and
`KIND:GENERAL`'s reason does start `SELFTEST FAIL`, so the closure is
skipped inside the bank as intended. The permit is not what is stopping
the mirror.

What is stopping it has not been established. It needs
`automation/diagnose_lpt022.py`, which calls `fn_lpt_case` twice — plain,
and with the two session settings `fn_lpt_run_scope` applies — and
rolls back. Whichever flips the result names the cause. That script's
own documentation says running it is **a deliberate human act**, because
the credential's standing approval is scoped to queue publishing only,
so it was not run here.

#### Where that leaves Team 18

`TMP-18-0011` sits on the queue with its request `FAILED` and its Task
ID **not spent**, so it publishes under the same reference once the
scope reopens. Nothing is owed in this repository. The reopen is a
database-owner decision and, on this evidence, needs the LPT-022-L1
mirror fault diagnosed first — not the bank run committed.

### 1.43 ROOT CAUSE: three full boards stopped all PH publishing

Diagnosed 2026-12-10 with `automation/diagnose_lpt022.py`
(`--i-am-the-database-owner`; always rolls back, no DDL — it reported
`rolled back; connection closed. Nothing was committed.`) plus read-only
inspection. **Nobody's publisher is broken. The leads' boards are
full.** This is a capacity problem wearing a permissions problem's
clothes.

#### The chain, each link evidenced

1. `trg_board_post_staff_guard` (enabled) enforces
   `engine_config.board_open_task_cap = 25`. Its own comment:

   > a new open TASK/URGENT item for a person who already has
   > `board_open_task_cap` open TASK/URGENT items is put in
   > `person_board_hold` instead (**RETURN NULL: the insert reports 0
   > rows**)

   No error. The caller sees success.

2. Three sub-team leads sit **at** the cap — Jasmini (139) 25/25,
   with Thuwaraga and Utharsika also holding.

3. So `person_board_hold` has **620 undelivered rows**, oldest
   **2026-11-23** — 17 days. `BOARD_HOLD_RELEASE` is enabled, runs every
   30 minutes 06:00–18:00, and last ran today 15:06:46 `OK`. It reports
   OK because it can only release a row when the person is below cap,
   and they never are. **The backlog is invisible in the job's status.**

4. **174 of those 620 are `LEADREV:` lead-approval mirrors** —
   Thuwaraga 119, Jasmini 41, Utharsika 14. Those approvals were
   silently voided; the employees never received the tasks. That is the
   real business damage here, and it is larger than the publishing
   outage.

5. `LPT-022-L1` posts a test task for Theepana (79), whose
   `review_staff_id` is **139, Jasmini**. `lead_review_mode = PARALLEL`,
   so the member's post goes through — `SENT` — and the gate tries to
   put the APPROVE mirror on Jasmini's board. She is at 25/25, so the
   mirror is held. `fn_lpt_case` counts
   `source_ref ~ '^LEADREV:(.*,)?<id>(,|$)'` and finds none:
   **`mirrors=0`**, test FAIL.

6. The 05:30 self-test recorded that failure and closed `KIND:GENERAL`
   at 05:45 — which is why no team could publish a GENERAL task today
   (92 posts, 0 SENT; see 1.41).

#### Two faults, and both must clear

**Fault A — capacity.** The mirror cannot be delivered while the
reviewing lead is at cap. Fix: the leads close open items, or
management raises `board_open_task_cap`. Then `BOARD_HOLD_RELEASE`
drains the 620 by itself.

**Fault B — the latch.** `LPT-022-L1` is itself inside `KIND:GENERAL`,
so once that scope closed, the gate holds the test's own post on the
closed permit. That sets `v_q`, and a non-null `v_q` means the mirror
branch is never reached — `mirrors=0` whatever the capacity. The scope
can never reopen on its own. PART F is the designed escape, but it
requires the call stack to name `fn_leader_promise_run` while the daily
05:30 bank runs through `fn_lpt_run_scope`. Both set
`staging_ai.lpt_running`, so the call-stack regex is the only
difference — and it is enough to make the daily self-test unable to
clear the latch it created.

`recover_kind_general.py` runs **through** `fn_leader_promise_run`, so
it does satisfy PART F — which is why 1.42's preview showed `SENT`
rather than `HELD`. It clears Fault B. It showed `mirrors=0` only
because Fault A is still there. Its docstring's `SENT mirrors=1` of
2026-12-04 was recorded when Jasmini's board was not yet full; it
proves the route, not the escape from a full board.

#### Order of operations

1. The three leads clear their boards, or the cap is raised.
   `BOARD_HOLD_RELEASE` then drains `person_board_hold` unaided.
2. Run `recover_kind_general.py --commit` with each collateral scope
   named — ideally as a role holding SELECT on every table the bank
   reads, so the collateral is real and not the `ops_admin` permission
   artifact of 1.42.
3. `KIND:GENERAL` reopens; `TMP-18-0011` publishes under its unspent
   Task ID.

Step 1 is a management decision about workload, and step 2 a
database-owner decision. Neither is a code change, and nothing in this
repository is owed.

Also seen: `MYWORK_FEEDBACK_FIRST_HOLD` is enabled with
`last_status = PERMIT_CLOSED` and `last_run_at` null — a second job
stopped by a closed permit.

### 1.44 The 24-25 Nov KIND:GENERAL recovery, and why today's is different

Investigated 2026-12-10, read-only. The November recovery was real, but it
does **not** transfer, and the reason is structural.

#### What caused the 24 Nov failures

`KIND:GENERAL` was CLOSED 2026-11-24 23:03:20 by `dbhub_mcp`, reason
`SELFTEST FAIL 24 Nov 23:01 SL (RECHECK_AFTER_FAIL)`, naming nine tests:
LPT-001-N1, LPT-001-V1, LPT-002-L1, LPT-012-L1, LPT-029-L1, LPT-031-N1,
LPT-038-L1, LPT-050-L1, LPT-059-L1. All nine are `runner = GATE`, all for
staff 68, and all their own posts resolve to kind GENERAL.

**None of the nine guards `KIND:GENERAL`** (`'KIND:GENERAL' = ANY(scopes)`
is false for every one). They were downstream casualties — their posts held
on an already-closed GENERAL — not the cause of the closure.

The original trigger cannot be recovered: `leader_promise_test.last_got`
and `last_result` are overwritten on every run, and there is **no self-test
history table**. `send_permit` keeps only the current row; the sole snapshot
is `send_permit_backup_20261124`.

#### What changed before it reopened

**No test code changed.** `leader_promise_test_fix_log` holds seven entries,
dated 20 Nov and 4 Dec — **nothing on 24 or 25 Nov**.

The reopen falls between **2026-11-24 23:03:20** (closure) and
**2026-11-25 01:31:09** (first GENERAL task SENT afterwards).
`SEND_PERMIT_OWN_TESTS_REOPEN` ran every ~11 minutes across that window.
So the underlying condition cleared on its own and the automatic reopener
opened the scope. No permit was edited by hand.

#### Why the precedent does not transfer

`fn_job_send_permit_own_tests_reopen` opens a scope only when, for a scope
that is in `engine_config.send_permit_own_tests_reopen_scopes` (KIND:GENERAL
is), is `CLOSED`, and has `reason LIKE 'SELFTEST FAIL%'`:

```sql
NOT EXISTS (SELECT 1 FROM leader_promise_test t
            WHERE <scope> = ANY(t.scopes) AND t.runner <> 'MANUAL'
              AND (t.last_result IS DISTINCT FROM 'PASS'
                OR t.last_run_at IS DISTINCT FROM v_last))
-- v_last = max(last_run_at) over ALL non-MANUAL tests
```

70 non-MANUAL tests guard `KIND:GENERAL`. At the 05:41 DAILY_0530 run today
**69 PASS and 1 FAIL** — `LPT-022-L1`, which is the **only** one of them that
both guards the scope and whose own post falls inside it. In November the
failing tests sat outside the scope they were blamed for, so the scope's own
guard could still pass. Today it cannot:

* the post is held on the closed permit — `QUALITY_HOLD (MD-067):
  SEND_PERMIT CLOSED (KIND:GENERAL)` — which sets `v_q`;
* a non-null `v_q` means the mirror branch is never reached, so `mirrors=0`
  whatever else is true.

**So `SEND_PERMIT_OWN_TESTS_REOPEN` cannot break this latch.** It only reads
results; it has no way to make that test pass.

#### Capacity alone is not enough either

Neither `fn_leader_promise_run` nor `fn_lpt_run_scope` sets
`staging_ai.board_release`, so a test run does **not** bypass the cap guard:
at 25/25 the mirror is dropped regardless. Capacity must therefore be fixed.
But fixing it does not clear the latch, because the post is held *before* the
mirror branch. PART F is the only escape and it requires the call stack to
name `fn_leader_promise_run` — which `fn_lpt_run_scope`, the daily 05:30
runner, never satisfies.

A single-test re-run cannot help: the reopener needs all 70 to share the
**global max** `last_run_at`, and only a bank run produces that.

**Both are required, in order.**

#### The 174 approvals release safely, but slowly

`fn_job_board_hold_release` (every 30 min, 06:00-18:00) skips anyone with
`v_room <= 0`, releases **oldest first**
(`ORDER BY held_at, hold_id LIMIT v_room`), re-dates anything already overdue
to the next SL working day "so they never arrive already overdue", sets
`board_release='on'` so the re-insert clears the guard, and records
`released_at` + `released_post_id`, so it is idempotent.

**The trap:** it releases only up to the free room. Jasmini holds **98**
rows. Close five items and the next tick refills all five — she is back at
25/25 within thirty minutes. Closing a handful will not hold her under cap
long enough for the test to pass.

#### Recommended order of operations

1. **Decide the backlog** (management). Of the 620 held rows, **407** are
   `PH_DAILY_TO_BOARD` `[HIGH POTENTIAL]` suggestions stacked since 23 Nov,
   **174** are lead approvals, 16 are content delivery. The approvals matter;
   17-day-old daily suggestions likely should not be delivered at all.
   Without this decision the backlog simply refills the boards.
2. **Create real headroom for staff 139** — raise `board_open_task_cap`
   temporarily, or close enough that Jasmini stays under cap through a
   release tick. Re-check the open count immediately before step 3.
3. **Run `recover_kind_general.py --commit`** as a role holding SELECT on
   what the bank reads — **not `ops_admin`**, which cannot read **414 of
   2204** `staging_ai` relations, all owned by `mcp_dbhub`. Under `ops_admin`
   the 10 Dec preview manufactured permission failures and would have closed
   `JOB:CONTENT_DELIVERY`, a healthy scope (1.42). Name every collateral
   scope in `--accept-collateral`.
4. **Let `SEND_PERMIT_OWN_TESTS_REOPEN` open it** — it ticks every 10 minutes
   and needs only this scope's 70 tests, not the whole 316-test bank. Do not
   edit the permit by hand.
5. `TMP-18-0011` then publishes on its unspent Task ID.

Disruption is bounded: `JOB:CONTENT_DELIVERY` and `JOB:LISTING_SKU_INDEX` are
themselves in the reopen-scopes list, so a spurious closure of either
reopens automatically once its tests pass under a proper role. Running
step 3 with the right role avoids the problem outright.

Nothing was modified in this investigation; every statement was a SELECT.
### 1.45 Three access roles, and the team scope that did not exist — IMPLEMENTED 2026-12-10

The requester confirmed on 2026-12-10 that **three** access roles are
required and no others: `MAIN_ADMIN`, `DEPARTMENT_HEAD`, `TEAM_LEADER`.
Employee, QA Validator and Supervisor were ruled out by name.

Built on branch `feature/rbac-three-roles`, in a worktree of its own so
that the automatic-publishing work on
`feature/all-department-eod-dashboard` was not disturbed. **Not
deployed** — see "What has to happen before this goes live" below.

#### What was actually wrong

Two of the three roles already existed under other names: `ALL` and
`DEPARTMENT`. The third did not exist at all, and its absence was a live
authorization gap rather than a missing feature.

`views.ph_workspace` resolved its team with
`workspace.team_for(request.GET.get("team"))`. That function honours
whatever the parameter says and, when the value is not a team at all,
falls back to the registry's **default** team. Nothing checked the
result against the reader's scope. So every signed-in reader of the PH
Workspace could page through all five teams' workbooks one query string
at a time, and anyone typing rubbish was handed Team 18's. The write
path read the team from `POST` first, so the form field was a second way
in. The module's own comment recorded the limitation — "the access model
has no per-TEAM granularity today" — and the page said so, which is
honest, but a stated limitation is still a gap.

Two further pages were passed `scope` and never applied it:

* the group overview rendered all eight configured groups to every
  signed-in user, with their names, roster sizes and readiness, and put
  the whole company's headcount in its header;
* the schedule monitor handed over all 26 Windows jobs across every
  department, with their names, last runs and failures.

#### What the roles mean now

`MAIN_ADMIN` every department and every team. `DEPARTMENT_HEAD` the
departments named, and every team inside them. `TEAM_LEADER` the teams
named, and **no department page at all.**

That last point is deliberate and is the one worth re-reading. Every
department page is either department-wide or narrowed to **one** team's
roster — `ph-utharsika` is narrowed to Team 18's five people — so giving
one to the leader of Team 23 would show them another team's rows. A team
leader gets the per-team workspace, which reads that team's own
workbook.

A team is spelled as the registry already spells it, `team18` …
`team23`, derived from `ph_teams.PH_TEAM_IDS` rather than listed a second
time, so a sixth PH team cannot become unreachable by every role because
one of two lists was never updated. **Team-level access exists only
where a team registry does, which is PH.** There is nowhere else a team
could be checked against anything, and inferring one from a job name or
a person's name is what the requester ruled out.

#### Default deny, and never a partial widening

An unauthorised team is answered with `Http404`, not `PermissionDenied`:
a 403 on `?team=23` confirms that team 23 exists and has a workbook,
which is the first thing worth learning if you are trying the parameter
at all. An unauthorised team is answered exactly as a nonexistent one. A
reader who holds **no** team gets a 403 with the reason instead, because
the page's existence is not the secret and a dead end gets reported as a
bug.

Three things deny where they previously widened or crashed:

1. **A `role` and a `scope` in one entry that disagree grant nothing.**
   Not the narrower of the two — that would let a typo in the wider
   field pass unnoticed until somebody checked.
2. **`SELF` reaches only the teams whose approved roster names its
   `staff_id`.** It was previously handed a whole department, and the
   workspace shows a team's roster and workbook title in the page shell
   before any row filter applies, so a PH employee could read four other
   teams' rosters. `expected_staff_ids` is established for Team 18 only,
   and an empty roster means *not established*, not *nobody*, so such a
   team is excluded rather than guessed at.
3. **A malformed `users` value denies instead of raising.** A string or
   a list there raised `AttributeError`, and the access file is read on
   every request, so it was a 500 on every page for every user. Never a
   way in; found by one of the new tests, not by reading the code.

#### Digital Marketing

Registered as a department on 2026-12-10. It was the only one of the
four departments the requester named that had no entry, which meant an
assignment naming it was accepted and then **silently dropped as
unknown**. Its source department name is taken from the live read of
2026-12-08 already recorded in `contracts.py`. That read was a list of
**names**: nobody has since counted this department's staff or its rows,
because the alignment DSN is not present on the machine this was added
from. The entry is `PROVISIONAL` and says exactly that. Its figures are
unverified until someone opens the tab against the live source.

#### Assignment, and why it is not a page

`automation/manage_access.py`, read-only unless `--write`. Every entry
it is about to write is validated by **resolving it through
`department_eod.access` itself**, and refused if the application would
not grant what was asked — a tool that checked assignments against its
own copy of the rules is how you get a file the admin was told is
correct and the dashboard reads as no access at all.

There is no in-app editor, and the reason is a constraint rather than a
preference. A page would have to write somewhere: the dashboard's
database role is `apirame_ro` and READ ONLY (§3.1), the deployment's
filesystem is ephemeral, and no approved writable store exists. An
in-app editor would therefore either need a privilege this project does
not have, or would save assignments that vanish on the next restart.
Access that silently reverts is worse than access that has to be typed.

#### Enforced by

130 net new tests, all passing. 62 on the model
(`test_access_roles.py`), 36 through real Django views with real
requests (`test_rbac_enforcement.py`), 31 on the assignment tool
(`test_manage_access.py`), and one existing template test split in two.
Every malformed, unknown, contradictory and half-filled entry asserts
`NONE` rather than "not `ALL`" — the difference being that the second
passes on the day a typo quietly promotes a team leader.

Three of the enforcement tests read the module's own source, to pin that
the check cannot drift back into a template: both PH views reach
`views._team_for`, `workspace.team_for` is called from exactly one
place, and `_scope` reads `request.user` and never a parameter.

Full suite, same machine, same environment, both runs reconciling
exactly against their collected totals:

| | collected | passed | failed | skipped |
|---|---|---|---|---|
| baseline `70bb68a` | 5045 | 4994 | 2 | 49 |
| `feature/rbac-three-roles` | 5175 | 5124 | 2 | 49 |

The two failures are the documented pre-existing pair
(`test_dm_matches_utharsika_tabs`, `test_live_team18`), identical at the
branch point. No existing test was deleted; the id sets differ by
exactly the 131 added and the 1 renamed.

#### What was NOT touched

No Windows scheduled task, no publisher, no publishing gate, no
schedule, no Google write, no database write, no migration, no
`vercel.json`, and nothing on the
`feature/all-department-eod-dashboard` branch. `/admin/` is Django's own
and is governed by `is_staff`/`is_superuser`, which this file cannot
narrow — a user given Django staff rights is outside the three-role
model entirely, and that is stated in the operating note rather than
implied.

#### What has to happen before this goes live

1. **Read the live access configuration first.**
   `DEPARTMENT_EOD_ACCESS_JSON` is set in Vercel production as a hidden
   secret and its contents were **not** read here — it names people.
   Run `python automation/manage_access.py --check` against the live
   value and confirm what each person resolves to under the new model.
   The old `scope` spellings are preserved and tested, so `ALL` and
   `DEPARTMENT` holders are unaffected; a `SELF` holder loses the team
   workspaces they were never meant to reach.
2. **Decide whether `SELF` is withdrawn.** It is not one of the three
   roles and grants less than any of them. It is kept so that a
   redeploy cannot lock out whoever holds it today. Withdrawing it is
   the requester's call, not an engineering one, and it is owed.
3. Confirm the Digital Marketing mapping against the live source.

#### Still owed — the Developer Standard records, which are NOT drafted here

D1 is not satisfied for this work and none was drafted: §7 DM-7 records
D1 itself as `AWAITING REQUESTER CONFIRMATION`, and no requester-authored
binary rule with a number and a date exists for an access model. **D2
must be written by the developer with no LLM assistance.** The S-series
results are the developer's to file. No BLOS key is claimed; all 113
under `department = 'eod engine'` remain `proposed`.

### 1.46 The RBAC production-readiness review — REVIEW 2026-12-10

The three-role model of §1.43 reviewed for production integration. The
code is ready and compatible; **it was not deployed**, for two reasons
that are not engineering ones, both recorded here rather than worked
around.

#### The live configuration cannot be read from a terminal, by design

`DEPARTMENT_EOD_ACCESS_JSON` is a Vercel **secret**. `vercel env pull`
writes `[SENSITIVE]` in its place and no CLI reads it back, which is
correct — it names people. So the audit was built to run where the value
already is, and to emit nothing that identifies anybody:
`manage_access.py --from-env --check --redact` replaces every username
with `user-<6 hex of sha256(name)>`.

The first version of `--redact` **leaked every denied user's name**
anyway: `describe()` prints the resolver's own reason, and that reason
quotes the username — `no access entry for 'jsmith'`. A pseudonymised
label is not enough on its own when the text beside it is verbatim. Found
by running it and grepping the output for each real name, not by reading
the code. Fixed, and pinned by a test that asserts the absence of four
names rather than the presence of four pseudonyms.

`--migrate --from-env --write` with no `--file` is refused outright: it
would write a file naming people into the repository working tree, which
is the one thing the variable exists to avoid.

#### The migration changes spelling, not access

`ALL → MAIN_ADMIN`, `DEPARTMENT → DEPARTMENT_HEAD`. Every entry is
resolved **before and after** on `(kind, departments, teams, staff_id)`,
and if any single one of them would open a different set the **whole**
migration is refused — all or nothing, because a half-applied access
migration is the state nobody can reason about. A typo that grants
nothing keeps granting nothing: preserving access means preserving the
absence of it, not quietly repairing a slug nobody approved.

**`SELF` is not migrated**, and there is nothing to migrate it to:
`TEAM_LEADER` would widen one person's own rows to a whole team, and
deleting the entry would lock the holder out. The guard sits in `migrate`
*before* the mapping table is consulted, so a later edit to that table
cannot quietly promote an employee; a test pins exactly that.

#### `/admin/` cannot be narrowed by the access file, and was reviewed separately

* `/admin/` is live on production and registers User and Group — the only
  models installed, since `dashboard` and `department_eod` declare none.
* Accounts come from `PH_USERS`, re-applied on every cold start by
  `ph_host.bootstrap.restore_accounts`, which sets `is_superuser`,
  `is_staff`, `is_active` and the password and grants **no permission and
  no group** to anybody. So a bare `staff: true` account reaches the admin
  index and finds it empty.
* A `superuser: true` account is scope `ALL` **whatever the access file
  says**. That is the break-glass path and is deliberate. What it must not
  be is invisible: role authority otherwise lives in two places, and an
  audit reading only the access file would report one main admin while
  production had three. `--check` now reads `PH_USERS` too and lists them
  as unaudited main admins. The recommendation is one break-glass account
  and `MAIN_ADMIN` entries for everyone else.
* Editing the access file cannot demote a superuser. Worth knowing before
  someone tries; a test pins it.

#### Mappings verified against authorized sources

**The five PH teams: verified live, read-only.** All five resolve from
`~/.eod_secrets/department_eod_sheets.json` — outside the repository — to
**five distinct** workbooks, `CONFIGURED`, no duplicate id, and all five
read `FRESH` for work date 2026-12-09 through `source_health.check()`,
one worksheet per workbook.

**Digital Marketing: established as a department, mapping still
unverified.** `config/dm_pilot.json` carries it as "Digital Marketing"
with a 16-person roster at readiness `CONFIG_ONLY`, and it has its own
scheduled jobs and its own Task ID namespace (§1.7), so it is a real
supported department and assignable — which is what §1.43 added it for.
What is **not** verified is the alignment-table mapping: nobody has
counted its staff or its rows against `staging_ai.eod_task_alignment_daily`.
Reading a credential to do so was refused by this environment's own
guard, and that refusal was not worked around. So Digital Marketing is
the least verified of the five departments, it is `PROVISIONAL`, its
`mapping_owed` says what is missing, and a test pins that some template
surfaces `mapping_note` — without which an unverified tab renders
indistinguishably from a verified one.

#### Compatible with the publishing work

Merged with `origin/feature/all-department-eod-dashboard` in a throwaway
worktree. **No code conflict.** The only conflict is in `CONTRACT.md`,
and it is positional rather than semantic: both branches append sections
to the end of the same file, so git reports a conflict every time even
when the content does not overlap. Resolution is to keep both sides in
order.

Correcting an earlier claim in this file: renumbering these sections does
**not** make the merge clean. It was renumbered 1.41 → 1.43 to clear a
duplicate, the other branch then added its own 1.43, and the positional
conflict was never about the numbers. **The section numbers here are
provisional and are the merger's to assign.** They currently read 1.45
and 1.46, clear of that branch at `9912e99`.

Full suite on the merged tree, re-measured against that branch's head
`9912e99`: **5220 collected = 5169 passed + 2 failed + 49 skipped**, the
two being the documented pre-existing pair. (An earlier run against
`bb4e11a` gave 5188 = 5137 + 2 + 49.)

#### Why it was not deployed, and that is the finding

Production ran **`8c6113a`** (`yarl-eod-validation-preview-810j0fgut`),
deployed from `feature/all-department-eod-dashboard` by the other
session. That branch had **four commits beyond production** that it had
not deployed: `b4236f3`, `70bb68a`, `06503f8`, `bb4e11a`. This branch is
forked from `70bb68a`, already ahead of production.

So deploying it would also have shipped another session's undeployed
work — the one thing the brief forbids. Which tree goes to production is
therefore a coordination decision, not an engineering one. The procedure,
the two gates, the per-role verification matrix and the rollback are
written up in `09_Documentation/RBAC_DEPLOYMENT_AND_ROLLBACK.md`.

Rollback, for the record, is a promotion of the previous deployment and
undoes nothing, because this change writes nothing: no migration, no
table, no column, no record, no Sheet, no scheduled job. If the access
file is migrated first, the old spellings still resolve on a rolled-back
build, so the migration is safe to leave in place.

#### Still owed

1. Gate A and Gate B, which need the live secret values — one shell
   command each, and the output is already redacted.
2. The requester's decision on whether `SELF` is withdrawn.
3. Three independent accounts to verify production per role. `PH_USERS`
   is a secret and these passwords are not held here, so this cannot be
   done from this terminal.
4. The Digital Marketing alignment mapping, counted against the live
   source.
5. D1 (unsatisfied, §7 DM-7), D2 (the developer's, no LLM), the S-series
   records. No BLOS key claimed.
### 1.47 A Sensitive variable is not a build variable — DEPLOYED 2026-12-10

For part of 2026-12-10 **every commit of this project was unbuildable**,
the one already serving production included. Worth writing down, because
nothing about the symptom pointed at the cause.

Vercel's Python builder imports the Django settings module during the
**build**, to find the WSGI application and run `collectstatic`. A Vercel
**Sensitive** environment variable is exposed at runtime and **not to the
build step**. All twelve of this project's variables are Sensitive, so
`DJANGO_SECRET_KEY` is legitimately absent during a build, and
`ph_host/settings.py` answered that with
`raise RuntimeError("DJANGO_SECRET_KEY is not set")`. The deployment died
before any of our code ran, and the message Vercel surfaced was
`Failed to read Django application settings from /vercel/build/manage.py`
with the actual exception truncated off the end of the traceback.

**How it was pinned on the platform rather than on the change**, in the
order the evidence arrived:

1. The integration branch failed. Plausibly mine.
2. The publishing base, with no RBAC present, failed **identically**.
3. `8c6113a` — the commit production was serving at that moment — failed
   identically. A commit that is live cannot be broken by code, so the
   build environment had changed underneath it.
4. Identical on CLI 64.2.0 and 68.9.0, which rules the CLI out: the build
   runs on Vercel's side regardless of which CLI uploads it.

**The fix keeps the guard and moves it.** The guard never meant "refuse
to import"; it meant "never serve with an invented key". So a build is
allowed to finish the import with a throwaway key, `settings` sets
`SECRET_KEY_IS_THROWAWAY`, and `vercel_app/wsgi.py` refuses the moment it
would matter. That is **stricter** than what it replaced: the old check
was satisfied by any non-empty value present at import time, while the
new one is made inside the process that answers requests, so no
build-time condition can satisfy it on a request's behalf. The check sits
**above** the bootstrap `try/except`, which deliberately logs and carries
on, because this must not. A request cannot claim to be a build: the
signal is `CI`, which Vercel sets during a build and not inside a running
function, and a test asserts the detector reads nothing a request could
supply. Tests: `06_QA/tests/test_build_time_settings_import.py`.

**The alternative, not taken:** changing `DJANGO_SECRET_KEY` from
Sensitive to plain Encrypted would also have worked, by making it visible
to the build. It makes a signing key readable to anyone with CLI access
to the project, to fix a problem that is not about secrecy.

### 1.48 Three stray Vercel projects, and why — 2026-12-10

`vercel deploy` run inside a git worktree deployed to a **new project
named after the directory**, not to the linked one: `integ`, `base` and
`live` were created by three of those commands. A worktree carries no
`.vercel/`, and the CLI's answer to an unlinked directory is to create a
project rather than to refuse. The deploy that looked like it had failed
to reach production had in fact succeeded somewhere else.

The fix is to copy `.vercel/project.json` from the main checkout into the
worktree before deploying. Nothing was exposed - a new project has no
environment variables, so `DJANGO_SECRET_KEY` was absent and §1.47's
runtime guard refused to serve - but the deployment command's own report
of success is not evidence that it went where it was aimed. **Read back
which deployment is live, never the deploy command's exit code.**
