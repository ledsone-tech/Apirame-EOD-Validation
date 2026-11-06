# BP-63290 — daily EOD validation pack: PARTIAL

**As of:** 2026-11-06 13:44:54 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

**Task:** today's EOD validation pack. By 15:00 write PASS or FAIL with the
query result as proof. After 15:05 run check 3; after 15:20 run check 4.

## Verdict: PARTIAL — checks 1–2 PASS, checks 3–4 PENDING

**This task is not complete and must not be recorded as complete.** Two of the
four checks are time-gated and their windows had not arrived at 13:44 SL.

| Check | Question | Window | Verdict | Evidence |
|---|---|---|---|---|
| 1 | Are the fixes live? | none | **PASS** | `to_regproc` returns all three functions non-NULL |
| 2 | Did the EOD jobs run without failure today? | none | **PASS** | 23 runs, 23 `OK`, 0 failed |
| 3 | Team results today | after 15:05 | **PENDING** | `eod_deadline_result` has 5 rows for the pilots |
| 4 | Team checks | after 15:20 | **PENDING** | `LIST:136` 5 rows written; `SUBTEAM:136` 0 rows |

### Check 1 — are the fixes live? PASS

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
```

Returns `staging_ai.fn_job_leave_mirror`, `staging_ai.fn_eod_subteam_check`, `staging_ai.fn_eod_list_check` — all non-NULL.

### Check 2 — did the EOD jobs run without failure today? PASS

```sql
SELECT job_id, started_at, finished_at, status, error
FROM staging_ai.job_run_log
WHERE job_id LIKE 'EOD%'
  AND started_at >= (now() AT TIME ZONE 'Asia/Colombo')::date
ORDER BY started_at DESC;
```

**23 runs, all `status = OK`, 0 errors.** Per-job breakdown:

| Job | Runs today | First | Last |
|---|---|---|---|
| `EOD_LIST_CHECK` | 14 | 05:30:08 | 08:49:03 |
| `EOD_ONE_TO_ONE_1430` | 6 | 13:00:20 | 13:39:01 |
| `EOD_PREFLIGHT_0805` | 1 | 08:21:43 | 08:21:43 |
| `EOD_RULES_ANNOUNCE_0635` | 1 | 06:48:02 | 06:48:02 |
| `EOD_RULE_DRIFT_0615` | 1 | 06:19:02 | 06:19:02 |

One non-EOD job, `ORGANIC_TASKS`, returned a `GOV-028` team-lead-approval error
today. It is outside the `EOD%` filter and does not affect this check; it is
noted for completeness and is not an EOD defect.

### Check 3 — team results today: PENDING

```sql
SELECT name, items, updated, done_with_proof, status, lead_told_at
FROM staging_ai.eod_deadline_result
WHERE day_sl = (now() AT TIME ZONE 'Asia/Colombo')::date
  AND staff_id IN (136, 122, 85, 325, 356)
ORDER BY name;
```

Returns **5 rows**. The 15:05 window had not been reached at
13:44 SL, so an empty result is expected and is **not** a failure. The
"compare each person with their sheet, and check that nobody on full leave is
listed" step cannot be performed until rows exist.

### Check 4 — team checks: PENDING

`LIST:136` is already written (5 checks: `L01`/`L03` PASS;
`L02`/`L04`/`L05` are the known Stage-1 gaps, **not escalated**).
`SUBTEAM:136` has **0 rows** — it is written after 15:20 SL.

### What remains

Re-run `06_QA/validate_bp63290_pack.py` after **15:20 SL** to complete checks 3
and 4. Only then can a final verdict be recorded for 2026-11-06. Until then this
row stays PARTIAL and must not be moved to DONE.
