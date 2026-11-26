# CONTRACT.md — Yarl PH EOD Validation System

Version 1.2.0 · 2026-11-26 · repository `ledsone-tech/Apirame-EOD-Validation`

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
| `reconciliation_checkpoint.time` | **`17:45`** (business snapshot cutoff) | **Apirame**, recorded as the person authorising this requested operational change | `2026-11-25T12:31:27+05:30` | `collector.checkpoints.cutoff_for('1745')` |
| `reconciliation_checkpoint.run_at` | **`17:55`** (scheduler trigger) | same approval record | same | the installer's trigger; `load()` refuses `run_at < time` |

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

### 1.2 The cutoff is 17:45; the trigger is 17:55

These are two different things, and conflating them is what made the earlier
17:50 compromise look necessary.

`Team18_Central_Queue_Publisher_1745` already triggers at 17:45. Both jobs read
Google Sheets, whose quota counts **requests per minute per user** (~60) — the
contention that broke a 09:00 checkpoint on 2026-11-19 and a publish-worker
pass on 2026-11-24. So the requested **17:45 is honoured as the business
snapshot cutoff**, while the job **fires at 17:55**, clear of the publisher's
minute. **The 17:45 publisher is unchanged.**

A run therefore reports `Snapshot Basis = RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT`:
it is a 17:55 reading of a 17:45 cutoff, and it never claims to have observed
17:45. `load()` refuses `run_at` earlier than `time`, because a run cannot pin a
snapshot to a time it has not reached.

Guards: `test_the_trigger_avoids_the_publisher_minute`,
`test_a_trigger_before_the_cutoff_is_refused`, and
`test_the_live_repository_config_is_the_approved_1745`, which fails if the
approved cutoff moves off 17:45.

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

| `blos_keys` | Value | State | Basis | Enforced by |
|---|---|---|---|---|
| `dm.timezone` | `Asia/Colombo` | inherited company standard | — | `collector.checkpoints` |
| `dm.eod_checkpoint` | **`15:00`** | **VERIFIED** | authority **MD-064**, quoted verbatim by a live bot in `person_board_post.detail`; the enforcing job raises URGENT posts against DM people, so it is a company rule and not a Team 18 setting | `checkpoints.cutoff_for('1500')`; published by `run_dm_eod_validation.eod_cutoff_label` |
| `dm.assignment_checkpoint` | `09:00` | APPROVED | project owner, written instruction 2026-11-23. **Contrary evidence is recorded, not hidden:** over the 21 days to 2026-11-23 DM task creation spread across the whole working day (peaks 07:00, 13:00, 15:00, 11:00, 19:00), so a 09:00 cutoff calls most DM tasks late arrivals. A late arrival is never an employee failure on that ground alone | `checkpoints.cutoff_for('0900')` |
| `dm.expected_assignment_schedule` | **absent** | **NOT_VERIFIABLE** | no source anywhere readable declares what any DM bot undertakes to deliver by 09:00 | `collector.dm_expectation` returns `NOT_VERIFIABLE` per employee; `Expected By 09:00` / `Missing At 09:00` read `NOT_VERIFIABLE`, never `0`, and **no employee is ever reported as missing an assignment** |
| `dm.windows.work_date_morning_cutoff` | `12:00` | PROPOSED | carried from Team 18; nothing in the DM evidence confirms or contradicts it | `collector.checkpoints` |
| `dm.windows.task_history_lookback_days` | `30` | PROPOSED | as above | `collector.checkpoints` |
| `dm.windows.recent_engine_output_lookback_days` | `7` | PROPOSED | as above | `collector.checkpoints` |
| `dm.feed_health.stale_minutes` | `90` | development default, **not an approved SLA** | — | `collector.feed_health` |
| `dm.event_cutoff_rule` | `B` | not approved | same development candidate as Team 18 | `collector.rules` |
| `dm.priority.levels` | `P0`–`P3` | PROPOSED, `approved_by` null | ordering is implemented and testable; production use is blocked | `collector.task_queue.resolve_publisher` |
| `dm.task_classification.*` | two creators | PROPOSED | classification is by `created_by`, a **source field**, never by task wording; anything unnamed is WORK and is counted | `collector.dm_sources` |

**Deliberately not `blos_keys`**, so the list is not padded with things that
only look like settings: `connect_timeout`, the `submission_times` sample
limit, `HEADER_ROW` / `FIRST_DATA_ROW`, the 23 approved column headings, the
tab names `15-00 EOD Validation` / `Source Health`, and the
`closed_at - created_at < 1s` test for a same-instant close. These are network
timeouts, sheet layout, a published naming contract, and a mechanical
comparison — see §2. Converting them would change semantics to satisfy a
checklist, which §9 of `SKILL.md` forbids.

### 1.6 The DM 15:00 trigger problem — PROPOSED, not installed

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
| `DM_EOD_Validation_1500` | 15:00 SL trigger, 15:00 cutoff. Writes all 32 columns. The nine DM Dashboard ones will usually read `NOT_SUBMITTED`, which is accurate at 15:00. |
| `DM_Dashboard_EOD_Sweep_<time>` | **New, unapproved.** A later trigger that fills **only the nine DM Dashboard columns** of the existing 15:00 row for the same work date. It must never touch the twenty-three My Work columns, so the 15:00 pinning survives intact. |

That narrow exception to the snapshot rule — nine columns, same work date,
append nothing — is the part that needs a decision. The alternative is to
accept `NOT_SUBMITTED` on every DM row and read the submission from the
`Source Health` row instead.

**No execution time is approved and no DM job is installed.** `--status`
reports `NOT INSTALLED (needs approval)` and that is the correct state.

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

`Team18_Assignment_QA_0900`, `Team18_Central_Queue_Publisher_1745`,
`Team18_Central_Queue_Publisher_0830`, `Team18_Publish_Request_Worker`.
Verified unchanged 2026-11-25 after this work.
`test_the_installer_does_not_touch_the_two_existing_qa_schedules` guards the
installer against them.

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
| **Registered?** | **No.** The approval is now recorded, so the gate that blocked it is satisfied; registering it is a separate step the owner runs |
| **Executed?** | **No.** Nothing may be reported as PASS before a real run, its exit code in `%LOCALAPPDATA%	eam18_daily_0900_validation.log`, and a Google read-back |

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

---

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
