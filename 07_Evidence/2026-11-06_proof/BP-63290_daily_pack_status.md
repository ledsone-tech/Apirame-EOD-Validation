# BP-63290 — daily EOD validation pack, revalidated (2026-11-06)

**As of:** 2026-11-06 12:22:33 Asia/Colombo  
**Validator:** Apirame (312) — QA / read-only validation only  
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs, host addresses or private Sheet URLs

## Verdict: PARTIAL — must not be recorded as complete

Every check below was **re-run now**, not carried forward from the morning
snapshot.

| Check | Question | Window | Verdict | Basis |
|---|---|---|---|---|
| 1 | Are the fixes live? | none | **PASS** | `to_regproc` returns all three functions non-NULL |
| 2 | Did the EOD jobs run without failure today? | none | **PASS** | 17 `EOD%` runs today, 17 OK, 0 failed |
| 3 | Team results today | after 15:05 | **PENDING** | `eod_deadline_result` has 5 pilot rows, but `EOD_SHEET_DEADLINE_1505` has **not run today** |
| 4 | Team checks | after 15:20 | **PENDING** | `LIST:136` 5 rows; `SUBTEAM:136` **0 rows**; `EOD_SUBTEAM_CHECK_1514` has **not run today** |

### Why checks 3 and 4 are PENDING, not PASS

It is **12:22 SL**. None of the four jobs the afternoon checks depend on
has executed today:

| Job | Window (SL) | Ran today? | Last run | Last status | Next run | Window |
|---|---|---|---|---|---|---|
| `EOD_SHEET_DEADLINE_1505` | 15:05:00–15:30:00 | **no run today** | 2026-11-05 15:15:29.106651+05:30 | `OK` | 2026-11-06 15:15:29.106651+05:30 | NOT reached |
| `EOD_SUBTEAM_CHECK_1514` | 15:14:00–15:30:00 | **no run today** | 2026-11-05 15:16:44.358706+05:30 | `OK` | 2026-11-06 15:16:44.358706+05:30 | NOT reached |
| `EOD_SCORE_1540` | 15:40:00–16:05:00 | **no run today** | 2026-11-04 15:40:02.655832+05:30 | `PERMIT_CLOSED` | 2026-11-06 15:46:01.538597+05:30 | NOT reached |
| `EOD_SCORE_CHECK_1610` | 16:10:00–16:30:00 | **no run today** | 2026-11-05 16:16:57.839863+05:30 | `OK` | 2026-11-06 16:16:57.839863+05:30 | NOT reached |

Check 3 is subtle and worth stating precisely: `eod_deadline_result` **does**
already hold 5 pilot rows for 2026-11-06, written by the early day-mark pass
at 11:51 SL. But `lead_told_at` is NULL for every row, and the scheduled
`EOD_SHEET_DEADLINE_1505` run has not happened. The data exists and reconciles;
the scheduled check the task specifies has not run. That is **PENDING**, and
recording it as PASS would claim a run that did not occur.

Check 4 cannot pass at all yet: `SUBTEAM:136` has 0 rows because
`EOD_SUBTEAM_CHECK_1514` fires at 15:14.

### Stage-1 gaps, kept separate from unexpected failures

| Scope | Check | Verdict | Measured | Classification |
|---|---|---|---|---|
| `LIST:136` | `EOD-L01` | **PASS** | 0 |  |
| `LIST:136` | `EOD-L02` | **FAIL** | 94 | known Stage-1 gap |
| `LIST:136` | `EOD-L03` | **PASS** | 0 |  |
| `LIST:136` | `EOD-L04` | **FAIL** | 2 | known Stage-1 gap |
| `LIST:136` | `EOD-L05` | **FAIL** | 9 | known Stage-1 gap |

Unexpected failures (anything failing that is **not** a documented Stage-1 gap):
**0** — none. `EOD-L02`,
`EOD-L04` and `EOD-L05` are owned by EOD Port and are **not escalated**, per the
task.

### Evidence now available that was not this morning

The 2026-11-06 day marks are live: BP-93897–BP-93901 for the five members and
BP-93902 for the team, all written 11:51:51 SL. Those are validated in the two
companion reports in this pack, and they satisfy the day-mark element of this
pack. They do **not** substitute for the 15:05 / 15:14 scheduled runs.

### What remains before BP-63290 can close

1. `EOD_SHEET_DEADLINE_1505` runs (15:05–15:30) and `lead_told_at` is set.
2. `EOD_SUBTEAM_CHECK_1514` runs (15:14–15:30) and writes `SUBTEAM:136`.
3. Re-run `06_QA/validate_bp63290_pack.py` and this script after **15:20 SL**.
4. `EOD_SCORE_1540` and `EOD_SCORE_CHECK_1610` complete, for the score element.

Column A should stay **STARTED** until all four have actually passed.
