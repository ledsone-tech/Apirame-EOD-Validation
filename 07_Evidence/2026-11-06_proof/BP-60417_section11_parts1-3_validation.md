# BP-60417 — Section 11 parts 1–3 validation (PASS)

**As of:** 2026-11-06 12:22:58 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

**Task:** READY — the list of what Grok and Claude finished (Section 11):
parts 1–3 live. Prove PASS/FAIL only, do not dig or build.

## Verdict: PASS — all four audited claims hold

| # | Audited claim (Section 11 CORRECTED) | Result |
|---|---|---|
| 1 | parts 1–3 live: `fn_job_leave_mirror`, `fn_eod_subteam_check`, `fn_eod_list_check` | **PASS** |
| 2 | `EOD_LIST_CHECK` ran the morning window for team 136 | **PASS** — 5 `LIST:136` checks written today |
| 3 | `EOD_SUBTEAM_CHECK_1514`, `EOD_SCORE_1540`, `EOD_SCORE_CHECK_1610` enabled | **PASS** — all `enabled = true` |
| 4 | score report counts the general ladder only (R-096) | **PASS** — enforced in function source |

### 1. Function existence (read-only catalogue)

```sql
SELECT to_regproc('staging_ai.fn_job_leave_mirror') AS part1,
       to_regproc('staging_ai.fn_eod_subteam_check') AS part2,
       to_regproc('staging_ai.fn_eod_list_check')   AS part3;
-- all three return a non-NULL regproc
```

| Function | Returns | Language | State |
|---|---|---|---|
| `staging_ai.fn_eod_list_check` | `integer` | plpgsql | exists |
| `staging_ai.fn_eod_subteam_check` | `integer` | plpgsql | exists |
| `staging_ai.fn_job_leave_mirror` | `text` | plpgsql | exists |

Resolved names: `staging_ai.fn_job_leave_mirror`, `staging_ai.fn_eod_subteam_check`, `staging_ai.fn_eod_list_check`.

### 2. R-096 — GENERAL ladder condition, verified in source

Taken from `pg_get_functiondef(staging_ai.fn_eod_score_report)`. Every
aggregate in the score report is filtered on the GENERAL ladder, with the rule
cited inline:

```
  WHERE e.day_sl = v_day AND fn_eod_ladder_owner(e.staff_id) = 'GENERAL' /* R-096: the automation 19 are scored by MYWORK_SCORE_1605 */
  WHERE e.day_sl = v_prev AND fn_eod_ladder_owner(e.staff_id) = 'GENERAL' /* R-096: the automation 19 are scored by MYWORK_SCORE_1605 */
  WHERE e.day_sl = v_day AND fn_eod_ladder_owner(e.staff_id) = 'GENERAL' /* R-096: the automation 19 are scored by MYWORK_SCORE_1605 */
  WHERE (c.claimed_at AT TIME ZONE 'Asia/Colombo')::date = v_day AND fn_eod_ladder_owner(c.staff_id) = 'GENERAL' /* R-096: the automation 19 are scored 
  WHERE (c.claimed_at AT TIME ZONE 'Asia/Colombo')::date = v_day AND fn_eod_ladder_owner(c.staff_id) = 'GENERAL' /* R-096: the automation 19 are scored 
  WHERE e.day_sl = v_day AND e.department = v_dept AND e.status = 'PARTIAL' AND fn_eod_ladder_owner(e.staff_id) = 'GENERAL' /* R-096: the automation 19 
```

11 filter clauses in the function carry
`fn_eod_ladder_owner(...) = 'GENERAL'`, each annotated
*"R-096: the automation 19 are scored by MYWORK_SCORE_1605"*. So the score
report counts the general ladder only, as the Section 11 list claims.

`R-096` is not a row in `eod_rule_announcement` or `eod_methodology`; it is
enforced in the function body. That is where it was verified.

### 3. Stage-1 enforcement

Stage 1 (`L02`–`L05`) is confirmed **not live** and is owned by EOD Port.
Not escalated, per the task. Detail is in the BP-59559 report.
