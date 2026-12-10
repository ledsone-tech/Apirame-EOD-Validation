# Phase 1 — audit of every existing scheduled automation

Captured 2026-12-10 on this PC. Machine evidence:
`scheduler_audit_full.json` (26 jobs, `Get-ScheduledTask` +
`Get-ScheduledTaskInfo`, every trigger, action, principal and last
result). Log tails quoted below are from `%LOCALAPPDATA%`.

Nothing here is inferred from a job's name. Where a name and its real
time disagree, both are given.

---

## 0. The finding that reframes Phase 5

**All 26 jobs run as `Interactive` / `Limited`** (`principal_user =
LED 222`). Not `S4U`, not `Highest`. An Interactive task does not run
when the PC is on — it runs when **this user is logged in**. So the
brief's "continues operating when the Windows PC is OFF" understates the
current fragility: these jobs already stop at logout, lock-screen
restart, or any reboot that lands on the login screen. The six
`*_Publish_Request_Worker` jobs are `Logon`-triggered, which makes the
dependency explicit.

This is the dependency to remove, and it is a stronger argument for
migration than "the PC is off" alone.

---

## 1. The schedule map (real triggers, not names)

Day masks: 62 = Mon–Fri, 30 = Mon–Thu, 32 = Fri. Times are
Asia/Colombo (UTC+05:30) as registered.

| # | Job | Real time | Days | State | Last result | Exec limit |
|---|---|---|---|---|---|---|
| 1 | `Team18_Daily_0900_Validation` | 09:00 | Mon–Fri | Ready | `0x0` | PT1H |
| 2 | `Team18_All_Teams_EOD_1755` | **17:15** | Mon–Fri | Ready | `0x0` | PT1H |
| 3 | `Team18_Central_Queue_Publisher_1745` | 17:45 | **Mon–Thu** | Ready | `0x0` | PT30M |
| 3b| — same job, Friday variant | **17:25** | Fri | Ready | — | — |
| 4 | `Team18_Central_Queue_Publisher_0830` | 08:30 | Mon–Fri | Ready | `0x3` | PT30M |
| 5 | `Team18_Assignment_QA_0900` | 09:00 | Mon–Fri | **Disabled** | `0x0` | PT30M |
| 6 | `Team18_EOD_Validation_1500` | 15:00 | Mon–Fri | **Disabled** | `0x0` | PT30M |
| 7 | `Team18_EOD_Reconciliation` | 17:55 | Mon–Fri | **Disabled** | `0x41303` (never ran) | PT1H |
| 8–12 | `Team{18,19,20,22,23}_Publish_Request_Worker` | Logon + repeat **20 s** | — | **Running** | `0x800710E0` | **PT0S** (none) |
| 13 | `DM_Publish_Request_Worker` | Logon + repeat **60 s** | — | **Running** | `0x41301` (running) | PT0S |
| 14 | `PH_Auto_Publish_Gate_Recovery_team18` | 17:45 + every 15 min | Mon–Fri | Ready | `0x800710E0` | PT72H |
| 15 | …`_team19` | 17:48 + 15 min | Mon–Fri | Ready | `0x800710E0` | PT72H |
| 16 | …`_team20` | 17:51 + 15 min | Mon–Fri | Ready | `0x800710E0` | PT72H |
| 17 | …`_team22` | 09:03 + 15 min | Mon–Fri | Ready | **`0xC000013A`** | PT72H |
| 18 | …`_team23` | 09:00 + 15 min | Mon–Fri | Ready | `0x0` | PT72H |
| 19 | …`_dm` | 06:06 + 15 min | Mon–Fri | Ready | `0x0` | PT72H |
| 20 | `DM_Assignment_QA_0600` | 06:00 | Mon–Fri | Ready | `0x0` | PT30M |
| 21 | `DM_Dashboard_EOD_1755` | 17:55 | **Mon–Thu** | Ready | `0x0` | PT30M |
| 21b| — same job, Friday variant | **17:25** | Fri | Ready | — | — |
| 22 | `DM_EOD_Validation_1500` | 15:00 | Mon–Fri | Ready | `0x0` | PT30M |
| 23 | `eBay_EOD_Baseline_1130` | 11:30 | daily | Ready | `0x0` | PT30M |
| 24 | `eBay_EOD_Validation_1745` | **17:55** | daily | Ready | `0x0` | PT30M |
| 25 | `Amazon_AH_Daily_1750_Collection` | 17:50 | Mon–Fri | Ready | `0x0` | PT1H |
| 26 | `KIND_GENERAL_Morning_Watch` | 06:00 | daily | Ready | **`0x1`** | PT10M |

### Name-versus-time mismatches (do not migrate from the name)

- `Team18_All_Teams_EOD_1755` fires at **17:15**, not 17:55.
- `eBay_EOD_Validation_1745` fires at **17:55**, not 17:45.
- `DM_Assignment_QA_0600` runs at 06:00 but passes
  **`--checkpoint 0900`** — the checkpoint is a *name* in
  `collector/checkpoints.py`, not a time.
- `Team18_Central_Queue_Publisher_1745` and `DM_Dashboard_EOD_1755`
  each carry a **second Friday trigger at 17:25**. A migration that
  copies one trigger silently loses Friday.

### Failures standing right now

- `0x800710E0` — "the operator or administrator has refused the
  request" — on all five PH workers and three gate-recovery jobs. This
  is a refused **start**, not a crash: the task was already running
  (`IgnoreNew`) or the session was not interactive.
- `0xC000013A` on `…_team22` — console kill. Known: a worker dies this
  way when its console host is closed.
- `0x1` on `KIND_GENERAL_Morning_Watch` — and its action uses a
  **relative** path (`06_QA\check_kind_general.py`), so it depends on
  the working directory being right. Log says KIND:GENERAL is CLOSED,
  which is true and expected, but the non-zero exit is unhandled.
- `0x3` on the 08:30 pass is **documented and correct**: "rows owed an
  action".

---

## 2. Per-job detail (the brief's ten columns)

Four separate checkouts own these jobs:

| Checkout | Owns |
|---|---|
| `~\Peries-EOD-Validation-Team-Configurable` | PH teams 18/19/20/22/23, queue publisher, gate recovery, KIND watch |
| `~\dm-eod-d1` | Digital Marketing |
| `~\ebay_eod_validation` | eBay |
| `~\Amazon_Team_EOD_Validation` | Amazon AH |

The dashboard repo (`~\eod-dev\Apirame-EOD-Validation`) owns **no
scheduled job**. It is a reader.

### A. PH morning validation — `Team18_Daily_0900_Validation`

- **Two actions, not one.** (1) `run_all_teams_0900_hidden.vbs` →
  `run_all_teams_0900.cmd` → `python run_all_teams_0900.py --live`.
  (2) `run_ah_sheetpg_hidden.vbs` → `run_ah_sheetpg_0900.cmd` →
  `python run_ah_sheetpg.py --refresh-now` in the **Amazon AH**
  checkout. One job spans two projects; migrating it as a unit moves
  both.
- **Input:** the PH task database (read-only) + each team's Google
  workbook. **Output:** five Google workbooks, phases B/A/A2.
- **Secrets:** `EOD_GSHEETS_CRED_FILE` (user env var, set),
  `~/.eod_secrets/gsheets_token.json`,
  `~/.eod_secrets/team18_delivery.json` (DSN).
- **Writes production:** yes — `--live` writes Google Sheets. Database
  access is READ ONLY (`assert_read_only`).
- **Gates:** `source_gate` (`DB_UNAVAILABLE` / `COLLECTION_FAILED` →
  exit 4), `key_is_spent`, `archive_pending` → `PARTIAL_WRITE` exit 5.
- **Idempotency:** run keys per checkpoint; only a successful run
  spends its key. Phase A for the previous working day is explicitly
  idempotent (summary log states this).
- **Real last run:** 2026-12-10 09:15:12, `0x0`, "teams FAIL/BLOCKED :
  none". **Duration 09:00:00 → 09:15:12 ≈ 912 s.**
- **Cloud target: NOT Vercel.** See §3.

### B. PH evening EOD — `Team18_All_Teams_EOD_1755` (fires 17:15)

- `run_all_teams_1755.py --live`. Phases A and A2 for **today**; not
  phase B — tomorrow's 09:00 run is the safety net.
- Writes Google live. Same secrets and gates as A.
- Last run 2026-12-09 17:22:18 → ≈ 438 s.
- **Cloud target: NOT Vercel.**

### C. Central Queue Publisher — 17:45/17:25 and 08:30

- `run_queue_publisher.py --checkpoint 1745` and `--checkpoint 0830`.
- **Neither action carries `--live`. Both are still dry-run.**
  Verified in the registered action strings today. The brief says not
  to enable a dry-run publisher without specific approval; it has not
  been enabled, and enabling it is not in this work.
- Idempotency: `source_ref = TEAM18-QUEUE-<TMP id>` via
  `queue_reconcile.source_ref_for`, looked up by
  `task_delivery.existing_submission` **before every submission**; an
  unavailable lookup refuses to submit.
- 08:30 exits 3 when a row is owed an action — expected, not a fault.
- **Cloud target: Vercel-incompatible on time accuracy** (see §3), but
  short enough to suit a managed scheduler.

### D. The six `*_Publish_Request_Worker` — the frequent pollers

- `publish_request_worker.py --team <t> --interval 20 --live`
  (DM: `--interval 60`). Team 20 goes through a `_hidden.vbs`.
- **No execution time limit (`PT0S`)**, restart 3× / 5 min, logon
  trigger + 10-minute repeat. These are **daemons**, not scheduled
  jobs.
- They write live.
- **They are already causing quota failures.** Today, from
  `team18_publish_worker.log`:
  ```
  2026-12-10 09:04:32   pass failed: APIError: [429]: Quota exceeded for
                        quota metric 'Read requests' and limit 'Read
                        requests per minute per ...
  2026-12-10 09:06:35   pass failed: APIError: [429]: ...
  2026-12-10 10:26:16   pass failed: ConnectionError: ...10054...
  ```
  Six workers at 20–60 s against the same per-minute read quota, while
  the 09:00 run is reading five workbooks. This is measured, not
  predicted.
- **Cloud target: an always-on worker, never Vercel Cron.** A 20-second
  poll is 4320 invocations/day/team; the Hobby plan allows one run per
  day per cron.

### E. Gate recovery — `PH_Auto_Publish_Gate_Recovery_*` (6 jobs)

- `run_auto_publish.cmd <team>` → `auto_publish_when_gate_shut.py
  --team <t> --live`. Every 15 min, `PT72H` limit, Mon–Fri, staggered
  starts (17:45/17:48/17:51/09:03/09:00/06:06).
- Per-team single-instance lock; output appended, never truncated.
- Writes live, and respects each team's own `publish_earliest`:
  ```
  team18 may not publish before 17:45 - its own approved
  publish_earliest - and it is 10:17. Not starting the recovery...
  ---- exit 0
  ```
- **Their `StartBoundary` carries no timezone offset**, unlike every
  other job. On a host whose local time is not Asia/Colombo this
  changes when they fire — a real migration hazard.
- **Cloud target: a managed scheduler at 15-minute cadence** (96/day),
  which the Hobby plan cannot express.

### F. Digital Marketing — 3 jobs

- `run_dm_checkpoint.py --checkpoint {0900,1500,1755} --live`.
  06:00 job passes `0900`.
- 17:55 Mon–Thu + **17:25 Fri**.
- Writes live. Last run 2026-12-09 17:56:04 rc=0.
- Its own `config/teams.json` (separate from the dashboard's).

### G. eBay — 2 jobs

- `run_checkpoint.ps1 -Checkpoint {morning,evening}`, which runs
  `collector.collect` then `collector.publish`. **`-DryRun` is not
  passed, so it publishes live.**
- Last run 2026-12-09 17:55:57: "read back 5 tab(s); row counts match
  what was sent", "api bill 3 read(s), 8 write(s)", `OK`.
- The only project that reports its API bill per run.

### H. Amazon AH — 1 job (+ the 09:00 piggy-back)

- 17:50: `collect_ah_1750.py --refresh`.
- 09:00: `run_ah_sheetpg.py --refresh-now`, run as action 2 of the PH
  09:00 job.

### I. `KIND_GENERAL_Morning_Watch`

- `python 06_QA\check_kind_general.py --log` — **relative path**.
- Exits `0x1`; the log correctly reports KIND:GENERAL CLOSED and that
  recovery needs the full 281-test bank.
- Read-only watch. Safe to migrate, lowest risk, and a sensible first
  pilot precisely because it writes nothing.

---

## 3. Phase 5 — measured platform limits, and what they rule out

**Vercel plan: `hobby`.** Measured, not assumed.

| Limit | Value | Consequence |
|---|---|---|
| Cron jobs allowed | 100 | not the constraint |
| Cron frequency | **once per day, maximum** | a sub-daily expression **fails at deployment** |
| Cron accuracy | **± 59 minutes** | a 09:00 job may fire at 09:59 |
| `maxDuration` (`vercel.json`) | 60 s | — |
| Plan function ceiling | 300 s | — |

Measured job durations, from the summary logs:

| Job | Duration | Against 60 s | Against 300 s |
|---|---|---|---|
| PH 09:00 (5 teams) | **≈ 912 s** | 15× over | 3× over |
| PH evening | ≈ 438 s | 7× over | over |

### Verdict per class

| Class | Jobs | Vercel Cron? | Why |
|---|---|---|---|
| Strict-time daily, long | 09:00, 17:15 | **No** | ±59 min breaks a 09:00 cutoff; 912 s exceeds even 300 s |
| Strict-time daily, short | 1745/1725, 0830, DM ×3, eBay ×2, AH | **No** on Hobby | ±59 min is fatal to a cutoff; viable on a scheduler with real accuracy |
| 15-minute recovery | 6 gate-recovery jobs | **No** | 96 runs/day; Hobby allows 1 |
| 20–60 s pollers | 6 workers | **Never** | daemons, no time limit, already quota-bound |
| Read-only watch | KIND watch | **Yes, in principle** | daily, short, writes nothing |

So exactly **one** of 26 jobs fits Vercel Cron on this plan, and it is
the one that matters least.

### The SL02 VM — exact blocker

The brief names "the approved SL02 VM". **No reference to `SL02`
exists anywhere** in this repo or in `~/.eod_secrets`. I cannot reach,
authenticate to, or verify it from here, so I cannot build or test a
cloud adapter against it. This is the blocker for Phase 5 steps 2–10.
What is needed: the host, the access method, and who owns it.

### The second blocker: no writable store

The brief's Phase 3 asks for "durable transaction/audit storage". The
dashboard connects as **`apirame_ro`**; the session is **READ ONLY at
the server**; `source.py` records that of 1241 tables it can write to
exactly one, and `assert_read_only` refuses an INSERT before it reaches
a cursor. CLAUDE.md: "**Read-only against every database.** Never
write to a source system."

So durable audit storage cannot go in that database as configured. It
needs a separately provisioned writable store and an explicit decision
that the dashboard may write to it. Until then the write audit is
per-invocation on Vercel (`DEPARTMENT_EOD_WRITE_AUDIT`), which is why
duplicate prevention was moved onto the Sheet instead — the Sheet is
the record that survives.

### The third hazard: two publishers, one queue

The brief warns against running the Windows and cloud publishers
together. Concretely: the five PH workers hold no cross-host lock —
their single-instance guard is `IgnoreNew`, which is **per Windows
task**. A cloud worker polling the same queue would not see it. Any
cutover needs a lock both sides honour (a row in a shared table, or a
lease), and that needs the writable store above.

---

## 4. Proposed targets, in migration order

Ordered by risk, lowest first. Each needs the SL02 details before
step 2 of the brief's sequence can start.

| Order | Job(s) | Target | Note |
|---|---|---|---|
| 1 | KIND watch | Vercel Cron (daily) **or** VM | writes nothing; safest pilot; fix the relative path first |
| 2 | 08:30 reconcile | always-on VM scheduler | read-only, exit 3 is normal |
| 3 | eBay ×2, AH, DM ×3 | always-on VM scheduler | short, strict-time |
| 4 | 6 gate-recovery | always-on VM scheduler | 15-min cadence; **add the timezone offset** |
| 5 | PH 09:00 / 17:15 | always-on VM worker | 912 s; split the two actions of the 09:00 job |
| 6 | 6 pollers | always-on VM daemons | last, and only behind a shared lock |

**Not yet migrated, and I am not proposing to:** the 1745 publisher,
because it is dry-run and enabling it needs its own approval.

---

## 5. What is verified here, and what is not

**Verified:** all 26 jobs' triggers, actions, principals, limits and
last results; the real command behind every wrapper; which actions
carry `--live`; that the two queue-publisher actions do **not**; real
last-run evidence from seven logs including today's 429s; the Vercel
plan and its cron limits; two measured job durations.

**Not verified:** nothing was migrated, no cloud adapter was built, no
cutover was tested, and no old task was disabled. All of that waits on
the SL02 access the brief assumes and this machine does not have.
