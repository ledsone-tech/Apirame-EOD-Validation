# BP-93897–BP-93901 — individual Day-Mark notice validation (2026-11-06)

**As of:** 2026-11-06 13:43:53 Asia/Colombo  
**Validator:** Apirame (312) — QA / read-only validation only  
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs, host addresses or private Sheet URLs

## Verdict: 4/5 PASS, 1 REVIEW, 0 FAIL

### Notice-to-employee mapping, resolved from records

The mapping was taken from `person_board_post.staff_id` and the `source_ref`
(`EOD-DAY-MARK-<staff_id>-20261106`), **not** from the BP number order. Both
agree for all five, and that agreement is itself the first check below.

| Notice | staff_id | Employee | `source_ref` | Written (SL) |
|---|---|---|---|---|
| BP-93897 | 136 | Utharsika | `EOD-DAY-MARK-136-20261106` | 11:51:51 |
| BP-93898 | 122 | Abinayaa | `EOD-DAY-MARK-122-20261106` | 11:51:51 |
| BP-93899 | 85 | Arudchelvi | `EOD-DAY-MARK-85-20261106` | 11:51:51 |
| BP-93900 | 325 | Jathisha | `EOD-DAY-MARK-325-20261106` | 11:51:51 |
| BP-93901 | 356 | SATHIYASIVAM YATHUSHAN | `EOD-DAY-MARK-356-20261106` | 11:51:51 |

### Reconciliation

| Notice | Staff | Employee | Work date | Notice asserts | `person_eod_daily` items/upd/score | `v_person_eod_day` | `eod_deadline_result` | `sent_code` | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| BP-93897 | 136 | Utharsika | 2026-11-06 | MISSING 0/41 upd, 0 proof, 0.0/10 | 42/0/0.0 | 42/0/0.0 | 41 MISSING | `SHEET-93897` | **REVIEW** |
| BP-93898 | 122 | Abinayaa | 2026-11-06 | MISSING 0/21 upd, 0 proof, 0.0/10 | 21/0/0.0 | 21/0/0.0 | 21 MISSING | `SHEET-93898` | **PASS** |
| BP-93899 | 85 | Arudchelvi | 2026-11-06 | MISSING 0/26 upd, 0 proof, 0.0/10 | 26/0/0.0 | 26/0/0.0 | 26 MISSING | `SHEET-93899` | **PASS** |
| BP-93900 | 325 | Jathisha | 2026-11-06 | MISSING 0/6 upd, 0 proof, 0.0/10 | 6/0/0.0 | 6/0/0.0 | 6 MISSING | `SHEET-93900` | **PASS** |
| BP-93901 | 356 | SATHIYASIVAM YATHUSHAN | 2026-11-06 | MISSING 0/16 upd, 0 proof, 0.0/10 | 16/0/0.0 | 16/0/0.0 | 16 MISSING | `SHEET-93901` | **PASS** |

### Check matrix

| Check | 136 | 122 | 85 | 325 | 356 |
|---|---|---|---|---|---|
| notice staff_id matches source_ref | PASS | PASS | PASS | PASS | PASS |
| employee is a pilot member | PASS | PASS | PASS | PASS | PASS |
| notice work date is the report date | PASS | PASS | PASS | PASS | PASS |
| person_eod_daily row exists | PASS | PASS | PASS | PASS | PASS |
| sent_code points at this notice | PASS | PASS | PASS | PASS | PASS |
| notice items == person_eod_daily.items | **FAIL** | PASS | PASS | PASS | PASS |
| notice updated == person_eod_daily.updated | PASS | PASS | PASS | PASS | PASS |
| notice proof count == done_with_proof | PASS | PASS | PASS | PASS | PASS |
| notice score == person_eod_daily.score | PASS | PASS | PASS | PASS | PASS |
| v_person_eod_day agrees with person_eod_daily | PASS | PASS | PASS | PASS | PASS |
| notice items == eod_deadline_result.items | PASS | PASS | PASS | PASS | PASS |
| notice status == eod_deadline_result.status | PASS | PASS | PASS | PASS | PASS |
| employee sheet read OK today | PASS | PASS | PASS | PASS | PASS |
| sheet reader healthy and key valid | PASS | PASS | PASS | PASS | PASS |

### Staff 136 (Utharsika) — REVIEW, point-in-time drift of +1

| Source | Items |
|---|---|
| Notice BP-93897 text | **41** |
| `eod_deadline_result` (the frozen snapshot the mark was computed from) | **41** |
| `person_eod_daily` now | **42** |

The notice agrees with the deadline snapshot it was computed from. The
difference is that `person_eod_daily.items` is recomputed continuously by
`PERSON_EOD_SHEET`, and posts landed on this person's board **after** the mark
was written at 11:51:51 SL:

| Post | Priority | Created (SL) | Text |
|---|---|---|---|
| BP-94119 | NOTICE | 12:02:21 | Day mark 6 Nov is LIVE as 0.0 MISSING (0 of 41 updated, BP-93897). Update My Wor |
| BP-94124 | TASK | 12:02:21 | APPROVE for SATHIYASIVAM YATHUSHAN: Day mark 6 Nov is LIVE as 0.0 MISSING (0 of  |

Which of those posts can move `items` is decided by the **F12 rule**, quoted
from the source of `staging_ai.fn_job_person_eod_sheet`:

> *"F12 (Prime fix pass 1 Nov 2026): items = open TASK/URGENT that are not
> BLOCKED with a reason and not DONE waiting for proof (fn_eod_countable), plus
> items closed with proof today."*

So of the two posts above, only the **TASK** is countable; the **NOTICE** is
not. That accounts for the drift being exactly +1 rather than +2, and
`fn_eod_countable` confirms the TASK qualifies.

The chain is worth stating because it is self-inflicted. The day-mark pass
wrote a chase notice to each pilot (`EOD-PILOT-CHASE-<staff>-20261106`). Three
of those were appended to lead-approval tasks that already existed from 06:17,
so they added no countable item. The fourth, for staff 356, had no existing
approval task, so `LEAD_REVIEW_MIRROR` created a **new** one
(`LEADREV:94123`) on the lead's board — and that new TASK is countable, so the
lead's own denominator rose by one.

Recorded as **REVIEW**, not FAIL: no employee figure was wrong at the moment it
was computed, the `updated`, `done with proof` and `score` values all still
agree everywhere, and the other four members are unaffected. Flagged for the
EOD Bot because the mechanism's own output feeds the lead's denominator, so the
effect repeats and compounds for whichever member lacks an open approval task.

A note on measuring this: `items` is recomputed by `PERSON_EOD_SHEET` roughly
every 30 minutes (runs today include 11:36, 12:07), so the stored value is a
snapshot of the last run, not a live figure. Reproducing the exact number
outside that job also requires the second half of the F12 rule ("plus items
closed with proof today"), so a count of open countable TASK/URGENT rows alone
will not reconcile to it and should not be quoted as the live value.

### The open policy question — why this stays REVIEW

BP-94124 is a **lead-approval mirror**, not an employee completion. It carries
`source_ref = LEADREV:94123`, it was created by `LEAD_REVIEW_MIRROR` and not by
any person, and it is not a duplicate of any existing row on this board. It has
not been credited as work: `updated` and `done_with_proof` remain 0 everywhere.
So there is no mis-attributed completion here.

What is **not** settled is whether a system-generated lead-approval task should
count toward the team lead's own EOD workload at all. A read-only search of the
rule tables that govern EOD behaviour — `eod_methodology` and
`eod_rule_announcement` — returns **no rule** mentioning `LEADREV`, lead
approval, or mirrored tasks, in either direction. The F12 rule counts any open
countable TASK/URGENT and makes no exception for them.

So the counts are fully explainable, but the governing policy is undecided. The
verdict is therefore held at **REVIEW** rather than promoted to PASS, and the
decision is raised to EOD Bot / Suman:

> Should tasks generated by `LEAD_REVIEW_MIRROR` from the day-mark pass's own
> chase notices be excluded from the team lead's `items` denominator? Today they
> are included, so the lead's score denominator rises purely because a member
> lacked an open approval task when the day mark fired.

Until that is answered in writing, this row is REVIEW. It is not a FAIL: the
day-mark path delivered, attribution is correct, and the employee-facing result
is right.

### How to read a MISSING result

Every employee's day mark reads `MISSING` with `0` updated and `0.0/10`. That
is the **employee's** EOD outcome, and the brief is explicit that a correctly
reported MISSING is not a system validation failure. What is validated here is
that the mechanism reported the right numbers for the right person on the right
date, and it did.

### Queries used

```sql
-- the notices themselves
SELECT post_id, staff_id, source_ref, created_at, text
FROM staging_ai.person_board_post
WHERE source_ref LIKE 'EOD-DAY-MARK-%-20261106' ORDER BY post_id;

-- the day-mark record
SELECT staff_id, name, items, updated, done_with_proof, score, sent_code
FROM staging_ai.person_eod_daily
WHERE day_sl='2026-11-06' AND staff_id IN (136,122,85,325,356);

-- the independent one-page-per-person view
SELECT staff_id, board_items, board_updated, board_day_score, eod_status
FROM staff_record.v_person_eod_day
WHERE day_sl='2026-11-06' AND staff_id IN (136,122,85,325,356);

-- the deadline snapshot
SELECT staff_id, items, updated, done_with_proof, status, lead_told_at
FROM staging_ai.eod_deadline_result
WHERE day_sl='2026-11-06' AND staff_id IN (136,122,85,325,356);
```

Schema note: `staging_ai.v_person_eod_day` does not exist. The view is
`staff_record.v_person_eod_day`, confirmed against `pg_class`/`pg_namespace`
before querying.

### Sheet delivery

All five sheets read OK today (`mywork_sheet_day.had_ok_read = true`,
`was_broken = false`) and the reader is healthy with a valid key for each
(`mywork_sheet_state.read_state = OK`, `key_ok = true`). Each notice is bound
to one employee by `staff_id` + `source_ref`, and `person_eod_daily.sent_code`
points at that exact post, so there is no cross-attribution.

**Not verified:** the day-mark NOTICE row could not be *visually* confirmed in
the rendered grid of each sheet. The available Drive connector returns a
truncated sample of each spreadsheet that stops above the NOTICE block, and the
rows cannot be requested individually. The sheets' own refresh stamps
(`12:02 · 06 Nov`) are later than the 11:51 write, and the reader reports a
healthy read for all five, but the rendered row itself is recorded as
NOT VERIFIED rather than claimed.
