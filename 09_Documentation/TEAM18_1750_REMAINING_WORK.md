# Team 18 — 17:50 reconciliation: the remaining work

Read-only investigation, 2026-11-25. Every claim carries its evidence. No
production source was modified, no permission was changed, and no scheduled
task was registered.

This file holds the three things somebody other than a developer has to do,
and one defect found in an adjacent workflow.

---

## 1. The DBA request — exact, and smaller than it looks

**No `GRANT` is required.** Verified live on 2026-11-25 as `dbhub_readonly`
through the hosted Database MCP bridge:

```sql
SELECT current_user,
       has_database_privilege(current_database(),'CONNECT'),
       has_database_privilege(current_database(),'CREATE'),
       has_schema_privilege('public','USAGE'),
       has_schema_privilege('public','CREATE');
-- dbhub_readonly | true | false | true | false

SELECT has_table_privilege(t,'SELECT'), has_table_privilege(t,'INSERT'),
       has_table_privilege(t,'UPDATE'), has_table_privilege(t,'DELETE')
  FROM (VALUES ('public.daily_task'),('public.ph_allocation_employee'),
               ('public.ph_allocation_team')) v(t);
-- SELECT true on all three; INSERT/UPDATE/DELETE false on all three
```

The role already holds exactly what the collector needs and nothing more.
Re-checked today specifically to confirm the privileges have not changed since
2026-11-24, as instructed. **Do not request new privileges.**

### 1.1 What is actually missing

| # | Item | Why |
|---|---|---|
| 1 | The **password** for `dbhub_readonly` (or `ph_ops_readonly`), delivered securely | The scheduling PC holds no credential for it. The hosted MCP bridge has one, but the bridge is not on this machine. |
| 2 | One **`pg_hba.conf` host rule** admitting that role to database `ph_dashboard` from this PC | Host-based authentication, not a privilege. The role's only current route is from the bridge host. |

Target server: `169.58.91.229:5432`, PostgreSQL 18.4, database `ph_dashboard`,
`sslmode=require`.

### 1.2 The egress IP is dynamic — this matters

| Reading | Date | Egress as the server sees it |
|---|---|---|
| recorded in `~/.eod_secrets/team18_three_source.json` | 2026-11-24 | `123.231.101.52` |
| measured by `inet_client_addr()` from this PC | 2026-11-25 11:24 | **`123.231.100.182`** |

The address **changed within one day**. A single-host `/32` rule will break the
job the next time the ISP reassigns it, and the failure will look like a
credential problem rather than a routing one.

So the request should be for **one of**:

* the `/24` the address sits in — `123.231.100.0/24` **and** `123.231.101.0/24`
  if both are in the pool, which needs confirming with the ISP; or
* a static IP for this machine, so a `/32` rule stays valid; or
* a `hostssl` rule keyed to a DNS name that tracks the address.

Whichever is chosen, record it in the three-source config so the next
diagnosis starts from the right place. The `123.231.101.52` currently in that
file is already stale.

### 1.3 Secure password delivery

Do **not** send it in chat, email, a ticket body, or a screenshot, and do not
commit it. The established pattern on this machine is a file outside the
repository, in `~/.eod_secrets/`, which the project's own rules already treat
as the credential location and which `.gitignore` never sees because it is
outside the tree.

Delivery options, in order of preference:

1. The DBA sets it directly in `~/.eod_secrets/team18_three_source.json`
   (`ph_dashboard_user` and `ph_dashboard_password`, or a single
   `ph_dashboard_dsn`) on this machine, so it never transits a third party.
2. A password manager share with a one-time link, pasted into that file by the
   operator and the link then revoked.
3. A rotated temporary password the DBA changes after first use, if the role's
   password must be shared with more than one consumer.

After delivery, verify with `python automation/run_ph_evidence.py --status`,
which names the missing grant or credential rather than failing with a bare
permission error. `collector.ph_reader` then refuses the connection anyway if
the role is privileged — `FORBIDDEN_USERS` is
`("ops_admin", "postgres", "ph_pgsql")`.

### 1.4 What must not be used

`ph_pgsql` is the `ph_dashboard` **owner**. Measured on 2026-11-25 it holds
`SELECT`, `INSERT`, `UPDATE` and `DELETE` on `daily_task`,
`ph_allocation_employee`, `ph_allocation_team` and `accounts_user`, plus
`CREATE` on both the database and schema `public`. Opening its session
read-only is a mitigation, not a boundary: the grants remain one
misconfiguration away.

A credential for it is present on this machine in `Downloads`. It is used for
**attended** validation only (§2) and is not configured anywhere.

---

## 2. Attended reconciliation — the logic is proven

Run attended and read-only on 2026-11-25 against real data, using the real
collector modules and their real SQL (`identity_bridge.ALLOC_SQL` / `MAP_SQL`,
`ph_daily_register.ROWS_SQL`, `build`, `collect`), so what passed is the
shipped logic and not a reimplementation. Nothing was written: no Google tab,
no database row, no scheduler.

**Identity bridge: 5/5 resolved** — alloc 150→122, 151→85, 152→325, 153→136,
166→356, all via `staffUserId`. No naive join, and an unresolved person would
have been refused rather than guessed.

Work date 2026-11-24, 11 `daily_task` rows:

| staff | alloc | open | gate-held | EOD tasks | hours | product ids | with proof | late |
|---|---|---|---|---|---|---|---|---|
| 122 | 150 | 19 | 84 | 0 | 0 | 0 | 0 | 0 |
| 85 | 151 | 25 | 198 | 3 | 8.00 | 11 | 0 | 0 |
| 325 | 152 | 18 | 80 | 4 | 6.75 | 19 | 3 | 0 |
| 136 | 153 | 50 | 88 | 4 | 7.50 | 21 | 0 | 4 |
| 356 | 166 | 16 | 13 | 0 | 0 | 0 | 0 | 0 |

Work date 2026-11-25 read at 11:30 SLT: **0 register rows for all five**, which
is expected rather than a finding — the register is filled in the evening.

Assigned and reported are reported as **two independent facts**, joined only on
`(staff_id, work_date)`. `daily_task` carries no task-reference column, so no
task-level match is asserted. Gate-held tasks are shown separately and are
never an employee failure.

---

## 3. The Google Sheet does not yet have the five tabs

**This is a FAIL, and it blocks reporting even after the credential lands.**

The production Utharsika workbook has 27 tabs. None of the five the
reconciliation writes to exists:

| Tab | Columns | Present? |
|---|---|---|
| `Three-Source 09-00 QA` | 25 | **ABSENT** |
| `Three-Source 15-00 QA` | 37 | **ABSENT** |
| `Three-Source Task Detail` | — | **ABSENT** |
| `PH Daily Register Validation` | — | **ABSENT** |
| `Three-Source Escalations` | — | **ABSENT** |

`three_source_writer.write_tab` does **not** create them. It returns
`REFUSED_MISSING_TAB` with "the five tabs were prepared by hand and are not
created here." They were prepared in the staging workbook, and that workbook
was cancelled (`403 PERMISSION_DENIED`, then superseded by the decision to
report into the production workbook).

So a **schema migration is owed**: create the five tabs with their exact
headers in row 1, data from row 2, schema version `3src-v1`. The authoritative
header lists are `collector.three_source_report.TABS` — read them from there
rather than retyping, and `validate_headers` refuses a tab whose headers do not
match exactly, which is the guard that makes a half-migrated tab safe.

Per the brief, a schema change needs documenting, approval, a safe migration
and row-level preservation checks. Creating five **new** tabs touches no
existing row, which makes this the low-risk kind of migration — but it is still
a change to the workbook a lead reads, so it needs the owner's go-ahead. The
writer also refuses any workbook whose id is not the configured target, so a
mistaken target is not a risk here.

---

## 4. Defect found in an adjacent workflow: the 08:30 reconciliation

**Not modified — investigated only, as instructed.**

`Team18_Central_Queue_Publisher_0830` has been returning exit 1. Reproduced
read-only on 2026-11-25 at 11:28:

```
collector.task_identity.TaskRefError: BOT-BP-474443 mirrors a task that
already exists; it has no queue idempotency key and must never be submitted
from the Central Task Queue
```

Call path: `run_queue_publisher.run_reconcile` → `queue.rows(pending_only=False)`
→ `sync_queue_to_board.py:359` → `queue_reconcile.source_ref_for(temp_ref)`.

**Root cause.** `rows(pending_only=False)` builds a `source_ref` for *every*
row on the tab, and `source_ref_for` raises `TaskRefError` on a `BOT-` id **by
design** — that refusal is one of the three guards that stop a read-only bot
mirror becoming a second real task. The intake path handles those rows
correctly (it classifies them `IMPORTED`); the reconcile path crashes on them.
So a guard working exactly as intended takes down the pass that calls it
indiscriminately.

**It has been broken for five days, not one.** The audit trail holds 20
`reconcile_pass_started` events and only 16 `reconcile_pass_finished`, and the
last finish was **2026-11-19T12:17:12+05:30**. Every pass since the bot mirror
rows were introduced has crashed: 2026-11-20, 2026-11-24, 2026-11-25 08:37,
and the read-only reproduction above.

**What has been lost in that window.** The 08:30 pass is what recovers a failed
BP-Ref write-back, reports whether each task reached its employee's sheet, and
lists approved tasks still awaiting submission. That is precisely the safety net
that would have surfaced TMP-18-0008's gate hold on the morning of 2026-11-25
instead of leaving it to be noticed by hand.

**The shape of the fix** (not applied): skip rows whose Task ID is not a `TMP-`
reference when building reconciliation inputs — `task_identity.is_temp_ref`
already exists for exactly this test and is already used by `eligible_rows`.
The reconcile path should ask it first rather than letting `source_ref_for`
raise. A regression test should assert that a tab containing `BOT-BP-*` rows
reconciles without raising.

This is an unrelated production workflow, so it is reported rather than
changed. It needs its own approval.

---

## 5. Open items

| # | Item | Owner | State |
|---|---|---|---|
| 1 | `dbhub_readonly` password + `pg_hba.conf` rule, with the dynamic-IP question settled (§1) | DBA | **BLOCKED** |
| 2 | Create the five report tabs in the production workbook (§3) | account owner | **FAIL** — owed |
| 3 | Fix the 08:30 reconcile crash (§4) | development, on approval | **FAIL** — 5 days broken |
| 4 | Real requester and AL names for `approved_by` | account owner | **NOT VERIFIED** |
| 5 | Correct the stale egress IP in the three-source config (§1.2) | development | pending the §1 decision |

---

## 6. Provenance

Read-only throughout on 2026-11-25: `dbhub_readonly` privileges and
`daily_task` by `SELECT` against `ph_dashboard`; the roster, bridge and register
through the real collector modules; the workbook tab list by authorized Google
read; the 08:30 crash by running the read-only `--checkpoint 0830` pass; its
history from `~/.eod_secrets/team18_delivery_audit.jsonl`.

No password, DSN or spreadsheet id appears in this file. People are identified
by id and role.
