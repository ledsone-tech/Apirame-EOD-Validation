# BP-63290 — afternoon scheduled EOD jobs validation (06 Nov 2026)

**Snapshot taken:** 2026-11-06 **15:11:07 Asia/Colombo** (`now() AT TIME ZONE 'Asia/Colombo'`)
**Validator:** Apirame (312) — read-only QA. No job was executed, restarted, modified or rescheduled.
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only, via the approved read-only MCP route
**Method rule:** a job is reported as having run **only** when a row exists in
`staging_ai.job_run_log` for today. `enabled = true` and a scheduled window are **not**
treated as evidence of execution.

---

## 1. Verdict in one line

**Checks 1–2 PASS. Checks 3–4 remain PENDING — and legitimately so.** At the snapshot
instant the 15:05 deadline job and the 15:14 sub-team job had **not executed**, because
their scheduler `next_run_at` values (15:15:29 and 15:16:44) had not yet been reached.
This is **NOT DUE**, not a failure. **BP-63290 must stay STARTED.**

---

## 2. Job-by-job, from the live execution log

`EOD%` jobs today: **23 runs, 23 OK, 0 non-OK, 0 with an error string.**

| Job | Window (SL) | `next_run_at` | Actual runs today | Last actual run | Status | Duration avg / max | QA verdict |
|---|---|---|---|---|---|---|---|
| `EOD_SHEET_DEADLINE_1505` | 15:05–15:30 | **15:15:29** | **0** | 2026-11-05 15:15:29 | `OK` (yesterday) | — | **NOT DUE / PENDING** — 4m22s after snapshot |
| `EOD_SUBTEAM_CHECK_1514` | 15:14–15:30 | **15:16:44** | **0** | 2026-11-05 15:16:44 | `OK` (yesterday) | — | **NOT DUE / PENDING** — 5m37s after snapshot |
| `EOD_SCORE_1540` | 15:40–16:05 | 15:46:01 | **0** | 2026-11-04 15:40:02 | **`PERMIT_CLOSED`** | — | **NOT DUE**; also permit-gated (see §5) |
| `EOD_SCORE_CHECK_1610` | 16:10–16:30 | 16:16:57 | **0** | 2026-11-05 16:16:57 | `OK` (yesterday) | — | **NOT DUE / PENDING** |
| `PERSON_EOD_SHEET` | 09:00–18:00, /30m | 15:10:28 | **12** | 2026-11-06 14:40:28 | `OK` | 1.229s / 1.498s | **PASS** — ran all day, no failure |
| `EOD_LIST_CHECK` | 05:30–09:00, /10m | 2026-11-09 05:30 | **14** | 2026-11-06 08:49:03 | `OK` ×14 | 0.012s / 0.066s | **PASS** — window complete for today |
| `EOD_ONE_TO_ONE_1430` | 13:00–13:45, /5m | 2026-11-09 13:00 | **6** | 2026-11-06 13:39:01 | `OK` ×6 | 7.288s / 37.889s | **PASS** — window complete for today |

Supporting EOD runs today, all `OK`: `EOD_PREFLIGHT_0805` ×1 (08:21:43),
`EOD_RULE_DRIFT_0615` ×1 (06:19:02), `EOD_RULES_ANNOUNCE_0635` ×1 (06:48:02).
14 + 6 + 3 = **23**, which reconciles exactly to the `EOD%` total.

Also relevant and **ran OK today**: `MYWORK_EOD_COLLECT_1500` ×1 at **15:01:21**,
`MYWORK_SHEET_STATE_SYNC` ×36, `MYWORK_SHEET_FAULT_ANSWER` ×60, `LEAVE_MIRROR` ×19.

> On `EOD_LIST_CHECK` and `EOD_ONE_TO_ONE_1430`: `job_registry.last_status` reads
> `SKIPPED_WINDOW` and `next_run_at` points at Monday 09 Nov. That is the scheduler
> recording that the window has **closed for today after a complete set of runs** — the
> run log shows 14 and 6 successful executions respectively. It is not a missed run.

### Why the two key jobs had not fired

Both are `every_minutes = 1440`, so `next_run_at` = previous run + 24h:

- `EOD_SHEET_DEADLINE_1505`: 2026-11-05 15:15:29 → **2026-11-06 15:15:29**
- `EOD_SUBTEAM_CHECK_1514`: 2026-11-05 15:16:44 → **2026-11-06 15:16:44**

Both land inside their declared windows (15:05–15:30 and 15:14–15:30). At 15:11:07 the
windows were open but the due time had not arrived. **No discrepancy, no missed run.**

---

## 3. Check 3 — deadline result: PENDING

`eod_deadline_result` for `day_sl = 2026-11-06`, pilot staff:

| staff_id | name | items | updated | done_with_proof | status | lead_id | `sheet_post_id` | `lead_told_at` | `checked_at` |
|---|---|---|---|---|---|---|---|---|---|
| 85 | Arudchelvi | 26 | 0 | 0 | MISSING | 136 | **NULL** | **NULL** | 11:51:24 |
| 122 | Abinayaa | 21 | 0 | 0 | MISSING | 136 | **NULL** | **NULL** | 11:51:24 |
| 136 | Utharsika | 41 | 0 | 0 | MISSING | 29 | **NULL** | **NULL** | 11:51:24 |
| 325 | Jathisha | 6 | 0 | 0 | MISSING | 136 | **NULL** | **NULL** | 11:51:24 |
| 356 | SATHIYASIVAM YATHUSHAN | 16 | 0 | 0 | MISSING | 136 | **NULL** | **NULL** | 11:51:24 |

Five rows exist for five pilot members, so the shape is right — **but `checked_at` is
11:51:24 for all five**, which is the morning day-mark pass, not the 15:05 deadline job.
`sheet_post_id` and `lead_told_at` are NULL on every row, i.e. **the deadline notice has
not been posted and the lead has not been told.**

**Check 3 = PENDING.** The rows must not be read as the deadline job's output.

`eod_task_alignment_daily` for today: **0 rows** for the pilot team
(`EOD_ALIGN_SNAPSHOT_1510` due 15:16:01, unrun). Same timing cause.

---

## 4. Check 4 — sub-team result: PENDING

`eod_bot_audit_result` for `audit_date = 2026-11-06`:

| scope | result |
|---|---|
| **`SUBTEAM:136`** | **0 rows — job has not run** |
| `LIST:136` | 5 checks present, from the morning pass |

`LIST:136` detail (unchanged all day, consistent with the 08:49 final morning run):

| check | verdict | measured | note |
|---|---|---|---|
| EOD-L01 | **PASS** | 0 | — |
| EOD-L02 | **FAIL** | 94 | **known Stage-1 gap** — BP-63290: *"do not escalate"* |
| EOD-L03 | **PASS** | 0 | — |
| EOD-L04 | **FAIL** | 2 | **known Stage-1 gap** |
| EOD-L05 | **FAIL** | 9 | **known Stage-1 gap** |

**Check 4 = PENDING** on the `SUBTEAM:136` half. The three L-failures are the
pre-declared unfinished-build gaps and are kept strictly separate from new errors:
**no new validation failure was found today.**

---

## 5. Day-Mark records — 4 of 5 fully consistent, 1 split

All four sources cross-checked for `day_sl = 2026-11-06`: notice text,
`person_eod_daily`, `eod_deadline_result`, `staff_record.v_person_eod_day`.

| Notice | staff | notice | `person_eod_daily` | `eod_deadline_result` | `v_person_eod_day` | updated | proof | score | All agree |
|---|---|---|---|---|---|---|---|---|---|
| BP-93897 | 136 | **41** | **42** | **41** | **42** | 0 | 0 | 0.0 | **NO** |
| BP-93898 | 122 | 21 | 21 | 21 | 21 | 0 | 0 | 0.0 | **YES** |
| BP-93899 | 85 | 26 | 26 | 26 | 26 | 0 | 0 | 0.0 | **YES** |
| BP-93900 | 325 | 6 | 6 | 6 | 6 | 0 | 0 | 0.0 | **YES** |
| BP-93901 | 356 | 16 | 16 | 16 | 16 | 0 | 0 | 0.0 | **YES**

**BP-93898–93901: 4 PASS** (reconfirmed, not reused).
**BP-93902 team notice: PASS** — recomputed from `person_eod_daily`: 5 members,
`avg(score) = 0.00`, 5 of 5 scores zero. Matches the notice's "team avg 0.0/10 (5 members)".

**BP-93897: REVIEW retained.** The split is `notice + eod_deadline_result = 41` against
`person_eod_daily + v_person_eod_day = 42`. `updated`, `done_with_proof` and `score`
agree on every source, so **no employee figure is wrong** — only the countable
denominator differs.

### The cause, and why no policy exists yet

`BP-94124` — `staff_id 136`, `created_at 2026-11-06 12:02:21.51479`,
`created_by = 'LEAD_REVIEW_MIRROR for post 94123'`, `source_ref = 'LEADREV:94123'`,
`owner_bot = 'Prime'`, `closed_at = NULL`. Created **10m57s after** the 11:51:24 snapshot.

It is **system-generated**, not employee work, and is **not counted as an employee
completion** anywhere in this validation.

A targeted search of `person_board_post` for any notice created at or after 12:02 today
mentioning a countable/denominator/mirror/94124/93897 decision returned only the three
original 12:02 notices (BP-94118, BP-94119, BP-94126) — **no policy ruling from Suman or
the EOD Bot exists.** Per instruction, **BP-93897 stays REVIEW.**

---

## 6. BP-59559 resolved itself at 15:05:25 — the earlier escalation is now moot

A **new** `person_board_event` landed after my 14:46 snapshot:

```
item_id = BP-59559
progress = DONE        action = CLOSED_WITH_PROOF
at       = 2026-11-06 15:05:25.871823+05:30
note     = "PASS — Revalidated 06 Nov 14:46–14:53 SL: 23 EOD runs OK, 0 execution
            errors. EOD Port reconcile after sheet A=DONE (apply lag)."
proof    = .../07_Evidence/2026-11-06_proof/BP-59559_eod_jobs_validation.md
```

And `person_board_post.post_id = 59559` now has
**`closed_at = 2026-11-06 15:05:25.871823+05:30`** with the GitHub proof URL as its
`close_note`.

**Consequence for the record:** my 14:46 finding that BP-94126 had been closed on a
premise that did not hold was **accurate at the time** (`closed_at` was NULL then) and is
**now resolved by events** — the EOD Port reconciled the backlog, which the event itself
labels an *"apply lag"*. BP-94126 does **not** need reopening. That escalation is
withdrawn, and the apply-lag reading of the earlier `NEEDS_VALIDATION` is confirmed
correct: the write was pending, not lost.

Closure state of Apirame's tracked rows at 15:11:

| post | `closed_at` |
|---|---|
| BP-59559 | **2026-11-06 15:05:25** ✅ |
| BP-60417 | 2026-11-06 11:30:01 ✅ |
| BP-63089 | 2026-11-06 11:30:01 ✅ |
| BP-94126 | 2026-11-06 12:46:44 (premise now satisfied) |
| BP-59557, BP-63290, BP-72419, BP-75540, BP-89467, BP-94116, BP-94117 | **NULL** — open |

### Gate state (unchanged for two rows)

| item | latest action | at |
|---|---|---|
| BP-59559 | **`CLOSED_WITH_PROOF`** | 15:05:25 — **gate cleared** |
| BP-59557 | `ACCEPTED` | 10:29:02 |
| BP-94117 | **`NEEDS_VALIDATION`** | 13:03:02 — still gated |
| BP-63290 | **`MYWORK_PROBLEM_CARD_MISSING`** | 10:29:02 — still gated |

The gates were **not** bypassed.

---

## 7. One genuine system failure, outside the pilot — for escalation

`ORGANIC_TASKS` — **26 runs today, 0 OK, 26 `ERROR`**, 07:30:02 → 15:01:20, identical
error on every run:

```
GOV-028: task BOT-20261102-ORGANIC-UK-06 cannot be closed - team lead approval is
PENDING, needs APPROVED or CHANGED with a reason and direction from Muguntha (24)
```

It is **not** an `EOD%` job, not a Utharsika-pilot job, and does **not** affect any
figure in this report — the 23/23 EOD result stands. Recorded because it is a real,
repeating production failure blocked on one named approval. **Owner: Muguntha (24)
approval, then the Organic Search pipeline owner.** Not an Apirame QA item and not fixed
here.

Across **all** jobs today, `ORGANIC_TASKS` is the **only** job with a non-OK status.

---

## 8. Answers

1. **Did the 15:05 deadline job execute?** **No.** Zero runs today; due 15:15:29; snapshot 15:11:07. NOT DUE.
2. **Did the 15:14 sub-team job execute?** **No.** Zero runs today; due 15:16:44. NOT DUE. `SUBTEAM:136` empty.
3. **Are the five Day-Mark records correct?** Four fully consistent across all four sources; BP-93897 carries the 41-vs-42 denominator split. `updated`/`proof`/`score` correct for all five.
4. **Is BP-93897 still REVIEW?** **Yes** — no policy decision exists.
5. **Can BP-94117 close?** **No** — it contains an unresolved REVIEW and is behind `NEEDS_VALIDATION`.
6. **Can BP-63290 close?** **No** — checks 3 and 4 have not run. Stays STARTED.
7. **BP-72419 / BP-89467 ready?** Their literal condition ("DONE when guide used") is met, but both explicitly name BP-63290, which is not closable. Holding both at STARTED is the defensible reading.
8. **Sheet changes saved?** Not by this session — `SHEET_WRITE_BLOCKED` persists. See the manifest for what a third party has already applied and the four cells still wrong.
9. **Blockers:** see the manifest §5.

---

## 9. Compliance

- Read-only. SELECT only. No job executed, restarted, modified or rescheduled.
- No production data, schedule, permission or configuration changed.
- No job marked PASS before running: three jobs are reported **NOT DUE / PENDING**.
- System-generated tasks not counted as employee completions (BP-94124 named and excluded).
- Known Stage-1 L02/L04/L05 gaps kept separate from new errors; no new failure found.
- No credential, DSN, feed key or private employee sheet URL reproduced.
