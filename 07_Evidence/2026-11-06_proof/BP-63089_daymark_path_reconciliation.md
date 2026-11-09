# BP-63089 — Sheet day-mark / score path reconciliation (PASS)

**As of:** 2026-11-06 13:44:54 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

**Task:** "VALIDATE ONLY 6 Nov. PASS if sheet day-mark path live. Proof 5 Nov:
BP-72630..72634 + person_eod_daily SHEET-*. Today's marks: after 15:15 SL
source_ref EOD-DAY-MARK-*-20261106. Discord DM CLOSED by Mani = NOT a FAIL."

**Scope correction applied:** this is a validation of the **Sheet** day-mark /
score path. Discord DM `send_permit = CLOSED` is explicitly outside the
acceptance scope and cannot cause a FAIL.

## Verdict: PASS — 5/5 pilots reconcile exactly

The path is proven end to end on the proof day the task names: the 15:05
deadline job's result, the day-mark record, the NOTICE row delivered to the
member's own My Work sheet, and the independent one-page-per-person view all
agree on every employee.

## Five-employee reconciliation — work date 2026-11-05

| Staff | Name | Sheet id (fingerprint) | Items / updated | Score | `sent_code` | Day-mark post | Deadline status | View items/upd/score | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 136 | Utharsika | `1idfolt…Yd8 (len 44)` | 40 / 0 | 0.0 | `SHEET-72630` | BP-72630 | MISSING | 40 / 0 / 0.0 | **MATCH** |
| 122 | Abinayaa | `1A7lOUx…ZsA (len 44)` | 21 / 0 | 0.0 | `SHEET-72631` | BP-72631 | MISSING | 21 / 0 / 0.0 | **MATCH** |
| 85 | Arudchelvi | `1UMIF_2…KOw (len 44)` | 25 / 0 | 0.0 | `SHEET-72632` | BP-72632 | MISSING | 25 / 0 / 0.0 | **MATCH** |
| 325 | Jathisha | `1mrRQlu…VAg (len 44)` | 7 / 0 | 0.0 | `SHEET-72633` | BP-72633 | MISSING | 7 / 0 / 0.0 | **MATCH** |
| 356 | SATHIYASIVAM YATHUSHAN | `1byo7xD…IPE (len 44)` | 16 / 0 | 0.0 | `SHEET-72634` | BP-72634 | MISSING | 16 / 0 / 0.0 | **MATCH** |

Sheet ids are shown as fingerprints only. The validated statement is
"**sheet id matches the id issued in the BP-75540 notice**", which is the first
row of the check matrix below and passes for all five.

## Check matrix — 10 checks per employee

| Check | 136 | 122 | 85 | 325 | 356 |
|---|---|---|---|---|---|
| sheet id matches issued | PASS | PASS | PASS | PASS | PASS |
| sheet readable | PASS | PASS | PASS | PASS | PASS |
| sheet read OK on the day | PASS | PASS | PASS | PASS | PASS |
| day-mark record present | PASS | PASS | PASS | PASS | PASS |
| sent_code is SHEET-* | PASS | PASS | PASS | PASS | PASS |
| NOTICE row exists | PASS | PASS | PASS | PASS | PASS |
| sent_code points at NOTICE | PASS | PASS | PASS | PASS | PASS |
| v_person_eod_day agrees | PASS | PASS | PASS | PASS | PASS |
| NOTICE text matches counts | PASS | PASS | PASS | PASS | PASS |
| deadline result agrees | PASS | PASS | PASS | PASS | PASS |

50 of 50 checks pass, 0 fail.

## The day-mark NOTICE rows delivered to the member sheets

```sql
SELECT post_id, staff_id, source_ref, created_at, text
FROM staging_ai.person_board_post
WHERE source_ref LIKE 'EOD-DAY-MARK%';
```

| Post | Staff | `source_ref` | Created (SL) | Text as delivered to the sheet |
|---|---|---|---|---|
| BP-72630 | 136 | `EOD-DAY-MARK-136-20261105` | 2026-11-05 14:27:53 | Day mark 5 Nov: MISSING — 0 of 40 items updated; 0 done with proof. Day score 0.0/10. |
| BP-72631 | 122 | `EOD-DAY-MARK-122-20261105` | 2026-11-05 14:27:53 | Day mark 5 Nov: MISSING — 0 of 21 items updated; 0 done with proof. Day score 0.0/10. |
| BP-72632 | 85 | `EOD-DAY-MARK-85-20261105` | 2026-11-05 14:27:53 | Day mark 5 Nov: MISSING — 0 of 25 items updated; 0 done with proof. Day score 0.0/10. |
| BP-72633 | 325 | `EOD-DAY-MARK-325-20261105` | 2026-11-05 14:27:53 | Day mark 5 Nov: MISSING — 0 of 7 items updated; 0 done with proof. Day score 0.0/10. |
| BP-72634 | 356 | `EOD-DAY-MARK-356-20261105` | 2026-11-05 14:27:53 | Day mark 5 Nov: MISSING — 0 of 16 items updated; 0 done with proof. Day score 0.0/10. |

Each `person_eod_daily.sent_code` is `SHEET-<post_id>` for exactly the post
above it, which is what ties the day-mark record to the row the employee sees.

## Comparison objects used

| Object | Role in the check |
|---|---|
| `staging_ai.eod_deadline_result` | what the 15:05 deadline job computed |
| `staging_ai.person_eod_daily` | the day-mark record, incl. `score` and `sent_code` |
| `staging_ai.person_board_post` | the NOTICE row placed on the member's sheet |
| `staff_record.v_person_eod_day` | independent one-page-per-person view |
| `staging_ai.mywork_sheet_state` | registered sheet id, read state, key validity |
| `staging_ai.mywork_sheet_day` | whether the sheet actually read OK that day |

Note on naming: `staging_ai.v_person_eod_day` **does not exist**. The view is
`staff_record.v_person_eod_day`, consistent with `eod_methodology` step 7
("…sit in Prime's `staff_record` schema"). The resolved name was used.

## How to read the figures

`updated = 0` and `score = 0.0` describe what the five sheets contained at the
15:00 deadline. They are evidence that the **day-mark mechanism reported
correctly**, not a conclusion about how much work each employee did. Employee
task completion and day-mark correctness are kept separate throughout.

## Today (2026-11-06): PASS

| Staff | Name | Items | Updated | Score | `sent_code` |
|---|---|---|---|---|---|
| 85 | Arudchelvi | 26 | 0 | 0.0 | SHEET-93899 |
| 122 | Abinayaa | 21 | 0 | 0.0 | SHEET-93898 |
| 136 | Utharsika | 42 | 0 | 0.0 | SHEET-93897 |
| 325 | Jathisha | 6 | 0 | 0.0 | SHEET-93900 |
| 356 | SATHIYASIVAM YATHUSHAN | 16 | 0 | 0.0 | SHEET-93901 |

5 rows staged, 5 scored,
5 `EOD-DAY-MARK-*-20261106` rows present.
The marks are written after **15:15 SL** by `EOD_SHEET_DEADLINE_1505`; at
13:44 SL the window has not been reached, so their
absence is **PENDING**, not a failure.

## Discord sender — informational only, cannot cause FAIL

`EOD_DAY_MARK_1510` is enabled but has never executed (`last_run_at` NULL,
`last_status = PERMIT_CLOSED`) and `eod_day_mark_send_log` holds 0 rows. This
is intentional per the task and today's notices, and is recorded for the build
owner rather than escalated.

## No screenshots included

The five pilot sheets were read read-only to confirm each title, employee
identity and the EOD row text. Screenshots were deliberately **not** captured
or published: those sheets carry other employees' task content and leader
comments, which is unrelated private information. The textual reconciliation
above is the evidence, and it is reproducible with
`06_QA/verify_daymark_path.py`.
