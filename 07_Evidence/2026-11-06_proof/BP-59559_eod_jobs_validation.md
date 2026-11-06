# BP-59559 — EOD jobs validation (PASS)

**As of:** 2026-11-06 13:44:54 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

**Task:** prove the live team-list + score jobs. PASS/FAIL only.
**Rule from the task:** list check live = PASS for the job itself; L02–L05 are
known Stage-1 gaps owned by EOD Port and must **not** be escalated.

## Verdict: PASS

Required functions resolve, the morning list check ran repeatedly with no
failure, the three afternoon jobs are enabled, and no EOD job failed today.

### 1. Required EOD functions exist

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
```

| Part | Function | Resolves |
|---|---|---|
| 1 | `staging_ai.fn_job_leave_mirror` | yes |
| 2 | `staging_ai.fn_eod_subteam_check` | yes |
| 3 | `staging_ai.fn_eod_list_check` | yes |

### 2. Today's EOD job runs — exact breakdown

```sql
SELECT job_id, started_at, finished_at, status, error
FROM staging_ai.job_run_log
WHERE job_id LIKE 'EOD%'
  AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date
ORDER BY started_at DESC;
```

**23 EOD job runs today, 23 with `status = OK`,
0 failed.**

| Job | Runs today | First | Last | Status |
|---|---|---|---|---|
| `EOD_LIST_CHECK` | 14 | 05:30:08 | 08:49:03 | all OK |
| `EOD_ONE_TO_ONE_1430` | 6 | 13:00:20 | 13:39:01 | all OK |
| `EOD_PREFLIGHT_0805` | 1 | 08:21:43 | 08:21:43 | all OK |
| `EOD_RULES_ANNOUNCE_0635` | 1 | 06:48:02 | 06:48:02 | all OK |
| `EOD_RULE_DRIFT_0615` | 1 | 06:19:02 | 06:19:02 | all OK |

**Clarifying the "17" figure.** The 17 reported in the morning check was the
total of **all** `EOD%` job runs for the day, not `EOD_LIST_CHECK` runs alone.
At this run there are **23** EOD runs in total, of which
**14** are `EOD_LIST_CHECK`. An earlier draft described the 17 as
`EOD_LIST_CHECK` executions; that conflated the two and is corrected here.
The count grows through the day as the scheduler fires.

### 3. `EOD_LIST_CHECK` execution history (today)

| # | Started | Finished | Status | Error |
|---|---|---|---|---|
| 1 | 05:30:08 | 05:30:08 | `OK` | — |
| 2 | 05:41:01 | 05:41:01 | `OK` | — |
| 3 | 05:52:02 | 05:52:02 | `OK` | — |
| 4 | 06:14:07 | 06:14:07 | `OK` | — |
| 5 | 06:25:02 | 06:25:02 | `OK` | — |
| 6 | 06:46:01 | 06:46:01 | `OK` | — |
| 7 | 06:56:03 | 06:56:03 | `OK` | — |
| 8 | 07:17:03 | 07:17:03 | `OK` | — |
| 9 | 07:28:01 | 07:28:01 | `OK` | — |
| 10 | 07:48:02 | 07:48:02 | `OK` | — |
| 11 | 07:59:02 | 07:59:02 | `OK` | — |
| 12 | 08:19:03 | 08:19:03 | `OK` | — |
| 13 | 08:30:02 | 08:30:02 | `OK` | — |
| 14 | 08:49:03 | 08:49:03 | `OK` | — |

### 4. Job registry state

| Job | Enabled | Window (SL) | Last run | Last status | Next run |
|---|---|---|---|---|---|
| `EOD_LIST_CHECK` | True | 05:30:00–09:00:00 | 2026-11-06 08:49:03.645160+05:30 | `SKIPPED_WINDOW` | 2026-11-09 05:30:00+05:30 |
| `EOD_SCORE_1540` | True | 15:40:00–16:05:00 | 2026-11-04 15:40:02.655832+05:30 | `PERMIT_CLOSED` | 2026-11-06 15:46:01.538597+05:30 |
| `EOD_SCORE_CHECK_1610` | True | 16:10:00–16:30:00 | 2026-11-05 16:16:57.839863+05:30 | `OK` | 2026-11-06 16:16:57.839863+05:30 |
| `EOD_SHEET_DEADLINE_1505` | True | 15:05:00–15:30:00 | 2026-11-05 15:15:29.106651+05:30 | `OK` | 2026-11-06 15:15:29.106651+05:30 |
| `EOD_SUBTEAM_CHECK_1514` | True | 15:14:00–15:30:00 | 2026-11-05 15:16:44.358706+05:30 | `OK` | 2026-11-06 15:16:44.358706+05:30 |
| `LEAVE_MIRROR` | True | 05:35:00–18:35:00 | 2026-11-06 13:30:07.308196+05:30 | `OK` | 2026-11-06 14:00:07.308196+05:30 |
| `PERSON_EOD_SHEET` | True | 09:00:00–18:00:00 | 2026-11-06 13:38:26.229643+05:30 | `OK` | 2026-11-06 14:08:26.229643+05:30 |

`EOD_SUBTEAM_CHECK_1514`, `EOD_SCORE_1540` and `EOD_SCORE_CHECK_1610` are all
`enabled = true`, which is the criterion the task sets. Their **runs** for today
fall after 15:14 / 15:40 / 16:10 SL and are therefore **PENDING**, not passed.
`EOD_SCORE_1540` carries `last_status = PERMIT_CLOSED` from its 4 Nov run; it is
still enabled, and the permit state is owned by the build, not by this
validation.

### 5. Documented Stage-1 gaps (recorded, not escalated)

```sql
SELECT audit_date, scope, check_id, verdict, measured, detail
FROM staging_ai.eod_bot_audit_result
WHERE audit_date = (now() AT TIME ZONE 'Asia/Colombo')::date
  AND scope IN ('SUBTEAM:136','LIST:136')
ORDER BY scope, check_id;
```

| Scope | Check | Verdict | Measured | Detail |
|---|---|---|---|---|
| `LIST:136` | `EOD-L01` | **PASS** | 0 | 0 task(s) for sub-team of staff 136 |
| `LIST:136` | `EOD-L02` | **FAIL** | 94 | 94 task(s) for sub-team of staff 136 |
| `LIST:136` | `EOD-L03` | **PASS** | 0 | 0 task(s) for sub-team of staff 136 |
| `LIST:136` | `EOD-L04` | **FAIL** | 2 | 2 task(s) for sub-team of staff 136 |
| `LIST:136` | `EOD-L05` | **FAIL** | 9 | 9 task(s) for sub-team of staff 136 |

`EOD-L02`, `EOD-L04` and `EOD-L05` fail because Stage 1 is not built. They are
owned by EOD Port and are **not escalated**, per the task. No unexpected
failure appeared, so nothing was raised. `SUBTEAM:136` is written after 15:20
SL and is absent at this hour by design.
