# BP-63290 — checks 3 and 4 COMPLETE (06 Nov 2026)

**Final snapshot:** 2026-11-06 **15:33:53 Asia/Colombo**
**Validator:** Apirame (312) — read-only QA. No job executed, restarted, modified or rescheduled.
**Source:** `order_management_copy` (PostgreSQL 18.6), SELECT only via the approved read-only MCP route

> **Note on the clock.** The instruction asked for a recheck *after 16:30 SL*. It is
> **15:33 SL** — 57 minutes before that. The recheck was performed anyway because the two
> jobs that actually gate checks 3 and 4 were due at **15:15:29** and **15:16:44**, not
> 16:30. Both have now run, so **checks 3 and 4 are complete without waiting for 16:30.**
> The 16:30 figure came from my own earlier manifest, which conservatively bundled in
> `EOD_SCORE_CHECK_1610` (due 16:16:57) — that job is **not** part of either check.

---

## 1. Verdict

| Check | Previous (15:11 SL) | **Now (15:33 SL)** |
|---|---|---|
| 1 — fixes live | PASS | **PASS** |
| 2 — EOD jobs ran without failure | PASS (23 runs) | **PASS — 29 runs, 29 OK, 0 non-OK, 0 errors** |
| 3 — deadline result | PENDING | **PASS** |
| 4 — sub-team result | PENDING | **PASS — 13/13 SUBTEAM:136** |

**All four checks of BP-63290 are complete and passing. The task is now substantively
closable** (subject only to the `MYWORK_PROBLEM_CARD_MISSING` write gate — §6).

---

## 2. A correction to my 15:27 SL reading — no sub-team anomaly exists

At 15:27:05 I reported `EOD_SUBTEAM_CHECK_1514` as *"due 15:16:44, zero runs, 10+ minutes
late"* and flagged it as a possible discrepancy. **That was wrong, and I am retracting it.**

The job had in fact already run:

```
job_id     = EOD_SUBTEAM_CHECK_1514
started_at = 2026-11-06 15:18:05.854294+05:30
finished_at= 2026-11-06 15:18:05.957211+05:30
status     = OK        duration = 0.1s
```

It fired **1m21s after its due time** and completed in a tenth of a second — exactly in
line with its siblings (`EOD_SHEET_DEADLINE_1505` 32s late, `EOD_ALIGN_SNAPSHOT_1510` 57s
late). **There was never a missed or late run.**

### Why my reading was stale — a method caveat worth recording

What I observed on this connection:

| Query time (SL) | `job_run_log` rows today | `job_registry.last_run_at` |
|---|---|---|
| 15:11:07 | 0 | 2026-11-05 15:16:44 |
| **15:27:05** | **0** | **2026-11-05 15:16:44** |
| 15:32:59 | 1 (`started_at` 15:18:05) | 2026-11-06 15:18:05 |

The run existed at 15:18:05 but was not visible to this connection until somewhere between
15:27:05 and 15:32:59 — a lag of roughly 9–15 minutes. The 0.1s duration rules out "still
in flight".

The same pattern repeated within one minute: at 15:32:59 `EOD_SHEET_ESCALATE_1515` (due
15:31:04) and `EOD_STREAK_ESCALATE_1525` (due 15:31:13) both showed 0 runs; by 15:33:53
both showed 1 run, `OK`.

**Caveat for future QA runs: on this read path, the absence of a `job_run_log` row is NOT
proof that a job did not run.** A due-but-unseen job must be re-queried a few minutes later
before any discrepancy is recorded. My 15:11 readings were sound (those jobs were genuinely
not yet due); the 15:27 reading was not.

---

## 3. Check 3 — deadline result: **PASS**

`EOD_SHEET_DEADLINE_1505` ran **15:16:01.758 → 15:16:19.930, OK, 18.171s**.

`eod_deadline_result` for `day_sl = 2026-11-06`, pilot team — all five present, all
stamped with the deadline job's instant, all with a notice id and the lead notified:

| staff_id | name | items | updated | done_with_proof | status | lead_id | `sheet_post_id` | `lead_told_at` = `checked_at` |
|---|---|---|---|---|---|---|---|---|
| 136 | Utharsika | **42** | 0 | 0 | MISSING | 29 | 96854 | 15:16:01.431288 |
| 122 | Abinayaa | 21 | 0 | 0 | MISSING | 136 | 96852 | 15:16:01.431288 |
| 85 | Arudchelvi | 26 | 0 | 0 | MISSING | 136 | 96844 | 15:16:01.431288 |
| 325 | Jathisha | 6 | 0 | 0 | MISSING | 136 | 96866 | 15:16:01.431288 |
| 356 | SATHIYASIVAM YATHUSHAN | 16 | 0 | 0 | MISSING | 136 | 96868 | 15:16:01.431288 |

Every field check 3 requires is satisfied: five employee records, correct work date,
item counts, updated counts, MISSING statuses, proof counts, deadline results, **and the
lead notification timestamp that was NULL all morning**.

### Cross-source agreement

`eod_task_alignment_daily` (written by `EOD_ALIGN_SNAPSHOT_1510`, ran 15:16:58→15:17:01, OK)
now has all five rows at `snapshot_at = 15:16:01.431288`:

| staff | allocated | with_proof | done_no_proof | progressed | blocked | not_updated | due_today_not_updated |
|---|---|---|---|---|---|---|---|
| 136 | 42 | 0 | 0 | 0 | 0 | 42 | 40 |
| 122 | 21 | 0 | 0 | 0 | 0 | 21 | 21 |
| 85 | 26 | 0 | 0 | 0 | 0 | 26 | 20 |
| 325 | 6 | 0 | 0 | 0 | 0 | 6 | 6 |
| 356 | 16 | 0 | 0 | 0 | 0 | 16 | 16 |

`person_eod_daily` and `staff_record.v_person_eod_day` agree on items, updated,
done_with_proof and score for all five (`sent_code` = `SHEET-93897…93901`;
`eod_status = NOT ASKED`, `score 0.0` throughout).

### The deadline notices reached the member sheets

All five new EOD-MISS notices rendered, confirmed in `person_sheet_position`:

| post | staff | rendered | row pos | `first_shown_at` |
|---|---|---|---|---|
| 96844 | 85 | ✅ | 8 | 15:18:02.287401 |
| 96852 | 122 | ✅ | 3 | 15:18:02.287401 |
| 96854 | 136 | ✅ | 20 | 15:18:02.287401 |
| 96866 | 325 | ✅ | 4 | 15:18:02.287401 |
| 96868 | 356 | ✅ | 1 | 15:18:02.287401 |

(At 15:27 these showed unrendered — the same visibility lag as §2.)

The deadline job also posted EOD-MISS notices company-wide (staff 27, 29, 33, 36, 51, 59,
75, 90, 93, 96, 110 and more, `created_by = 'EOD sheet deadline (MD-064)'`), which
independently confirms a full execution rather than a partial one.

---

## 4. Check 4 — sub-team result: **PASS**

`EOD_SUBTEAM_CHECK_1514` ran 15:18:05, OK. `eod_bot_audit_result` for today now holds
`SUBTEAM:136` = **13 checks**, matching the job's description ("13 sub-team EOD checks").

**`SUBTEAM:136` — EOD-S01 … EOD-S13: 13 PASS, 0 FAIL.** Every row reads
`measured = 0`, `0 failure(s) for sub-team of staff 136`.

`LIST:136` — unchanged from the morning, 5 checks:

| check | verdict | measured |
|---|---|---|
| EOD-L01 | PASS | 0 |
| EOD-L02 | **FAIL** | 94 |
| EOD-L03 | PASS | 0 |
| EOD-L04 | **FAIL** | 2 |
| EOD-L05 | **FAIL** | 9 |

The three L-failures are the **pre-declared Stage-1 build gaps** that BP-63290 names
explicitly with *"do not escalate"*. They are kept strictly separate from new errors.

**No new or unexpected validation failure was found.** The five pilot employees are all
covered by the sub-team scope, and the team notice BP-93902 and individual notices
BP-93897–93901 all reconcile (§5).

Also present today: `DESKMAP` scope, 5 checks (outside pilot scope).

---

## 5. Day-Mark records and BP-93897 — REVIEW retained, but the split has narrowed

Team notice **BP-93902 — PASS**, reconfirmed: text reads *"team avg 0.0/10 (5 members)"*;
recomputed from `person_eod_daily` gives **5 members, avg 0.00**.

Individual notices **BP-93898–93901 — 4 PASS**, all four sources agreeing per member
(notice text, `person_eod_daily`, `eod_deadline_result`, `v_person_eod_day`).

**BP-93897 (staff 136) — REVIEW retained**, and the picture has changed materially. The
15:16 deadline job **recomputed `eod_deadline_result.items` from 41 to 42**, so:

| Source | items |
|---|---|
| `eod_deadline_result` | **42** (was 41 at the 11:51 pass) |
| `person_eod_daily` | **42** |
| `staff_record.v_person_eod_day` | **42** |
| `eod_task_alignment_daily` | **42** |
| **BP-93897 notice text (frozen 11:51)** | **41** |

**All four live sources now agree at 42. Only the frozen employee-facing notice still says
41.** In effect the system has answered the denominator question through its own behaviour —
the countable base **does** include the post-snapshot `LEAD_REVIEW_MIRROR` task BP-94124
(created 12:02:21 by `LEAD_REVIEW_MIRROR for post 94123`, `owner_bot = Prime`).

It stays **REVIEW, not PASS**, for two reasons:

1. **No written policy exists.** A search of `person_board_post` from 12:02 SL onward found
   no ruling from Suman or the EOD Bot on counting post-snapshot lead-approval mirrors —
   only the original 12:02 notices and the company-wide 15:16 EOD-MISS batch.
2. **The notice the employee actually reads now under-states the denominator by one**
   (41 against a system of record saying 42). That is a real inconsistency in the
   employee-facing artefact, even though `updated`, `done_with_proof`, `score` (0 / 0 / 0.0)
   and `status = MISSING` are correct and unaffected on every source.

`BP-94124` remains **system-generated and is not counted as an employee completion** anywhere
in this validation.

---

## 6. Closure assessment

| Task | Can it close? | Basis |
|---|---|---|
| **BP-63290** | **YES — substantively complete** | All four checks run and passing. Blocked only by the `MYWORK_PROBLEM_CARD_MISSING` gate (last seen 10:29:02), which requires PROBLEM / VALIDATION / HOW on Apirame's own problem-card row first. Not a QA failure. |
| **BP-94117** | **NO** | Team PASS + 4 individual PASS, but BP-93897 is still REVIEW and `NEEDS_VALIDATION` was still set at 13:03:02. Its acceptance criteria do not permit closure with a documented exception while the denominator policy is unwritten. |
| BP-72419 / BP-89467 | Now defensible | Both name BP-63290, which is now complete. Once BP-63290 is recorded DONE, both can move from STARTED to DONE. |
| BP-59559 | Already closed | `closed_at = 15:05:25` with proof. |

---

## 7. Scheduler state at 15:33:53

`EOD%` today: **29 runs, 29 OK, 0 non-OK, 0 error strings.**

| Job | Runs today | Status |
|---|---|---|
| `EOD_LIST_CHECK` | 14 | OK |
| `EOD_ONE_TO_ONE_1430` | 6 | OK |
| `EOD_SHEET_DEADLINE_1505` | 1 | OK ✅ new |
| `EOD_SUBTEAM_CHECK_1514` | 1 | OK ✅ new |
| `EOD_ALIGN_SNAPSHOT_1510` | 1 | OK ✅ new |
| `EOD_SHEET_ESCALATE_1515` | 1 | OK ✅ new |
| `EOD_STREAK_ESCALATE_1525` | 1 | OK ✅ new |
| `EOD_WEEKLY_REPORT_FRI` | 1 | OK ✅ new |
| `EOD_PREFLIGHT_0805` / `EOD_RULE_DRIFT_0615` / `EOD_RULES_ANNOUNCE_0635` | 1 each | OK |

Still **NOT DUE** at the snapshot: `EOD_COVERAGE_1535` (15:46:26),
`EOD_SCORE_1540` (15:46:01, `PERMIT_CLOSED`), `EOD_WATCHDOG_1550` (16:01:01),
`EOD_SCORE_CHECK_1610` (16:16:57). None is required by check 3 or 4.

`EOD_DAY_MARK_1510` has rolled to **07 Nov 15:15:01** with `last_run_at` still **NULL** and
`last_status = PERMIT_CLOSED` — it was skipped again today and **has never executed**.

**Only one failing job in the entire scheduler today:** `ORGANIC_TASKS`, now **27 runs, all
`ERROR`**, every one:
`GOV-028: task BOT-20261102-ORGANIC-UK-06 cannot be closed - team lead approval is PENDING,
needs APPROVED or CHANGED with a reason and direction from Muguntha (24)`.
Outside the EOD pilot; affects no figure here. **Owner: Muguntha (24).**

---

## 8. Remaining blockers for Suman / EOD Bot

1. **Write the denominator policy.** The system now counts 42, including the post-snapshot
   mirror. A written ruling would close BP-93897 and unblock BP-94117.
2. **Reissue or correct BP-93897's notice text** — it still shows 41 against a record of 42.
3. **Clear `NEEDS_VALIDATION` on BP-94117** (13:03:02).
4. **Clear `MYWORK_PROBLEM_CARD_MISSING` on BP-63290**, or confirm the problem-card row must
   be completed first — this is now the *only* thing standing between BP-63290 and closure.
5. **`ORGANIC_TASKS`** — 27 consecutive failures on one pending lead approval.
6. **Confirm `EOD_DAY_MARK_1510` / `EOD_SCORE_1540` `PERMIT_CLOSED`** is permanent scope
   exclusion; the former has never run.
7. **Deliver the `apirame_ro` credential** (B-12) and the outstanding SELECT grants.
8. **Task-to-tool mapping** — still NOT FOUND.
9. **Sheets write access** for the three cells in manifest v2 §2.

---

## 9. Compliance

- Read-only. SELECT only. **No job executed, restarted, modified or rescheduled.**
- No production data, schedule, permission or configuration changed.
- No job marked PASS before it ran: checks 3 and 4 are marked PASS **only after**
  `EOD_SHEET_DEADLINE_1505` (15:16:01) and `EOD_SUBTEAM_CHECK_1514` (15:18:05) were observed
  in `job_run_log` with `status = OK`.
- A false discrepancy I raised at 15:27 is retracted in §2 rather than quietly dropped.
- System-generated tasks not counted as employee completions (BP-94124 named and excluded).
- Known Stage-1 L02/L04/L05 gaps kept separate; no new failure found.
- BP-93897 not promoted to PASS; BP-94117 not closed.
- No credential, DSN, feed key or private employee sheet URL reproduced.
