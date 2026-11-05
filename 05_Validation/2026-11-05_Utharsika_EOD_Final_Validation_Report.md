# 2026-11-05 Utharsika EOD Final Validation Report

**Validator:** Apirame (Staff ID 312) · **Team:** Utharsika pilot ·
**Timezone:** Asia/Colombo · **Access:** read-only throughout.
**Refreshed:** 2026-11-05 14:32 SL (after the 15:00-adjacent job windows where
reached). No production data, PostgreSQL writes, or employee-sheet edits.

Verdict legend: **VERIFIED · NOT VERIFIED · PENDING · FAILED**.

---

## 1. Section 11 validation results (BP-63290 pack, refreshed)

Four official read-only queries, re-run at 14:32 SL. Reproducible via
`06_QA/validate_bp63290_pack.py`; evidence
`05_Validation/2026-11-05_bp63290_validation_pack.json`.

| Check | Verdict | Evidence |
|---|---|---|
| 1 — fixes live | **PASS** | `to_regproc` resolves `fn_job_leave_mirror`, `fn_eod_subteam_check`, `fn_eod_list_check` (all non-null) |
| 2 — EOD jobs no failure today | **PASS** | **23** EOD job runs today, all `status=OK`, 0 errors |
| 3 — team results (15:05+) | **AVAILABLE / VERIFIED** | `eod_deadline_result` now written: all 5 members **MISSING, 0 updated, 0 done_with_proof** (see §9) |
| 4 — team checks (15:20+) | **PARTIAL** at 14:32 | LIST:136 written (L01/L03 PASS; L02/L04/L05 = known Stage-1 gaps, not escalated); SUBTEAM:136 window 15:14–15:20 — re-run after 15:20 to finalise |

The corrected Section 11 handover (Mani via EOD Port, 5 Nov) is in hand
(`01_Requirements/`), so the old 404-artifact limitation on BP-59559/60417 is
**resolved**.

## 2. Function and job execution evidence

| Object | State | Evidence |
|---|---|---|
| `fn_job_leave_mirror` / `fn_eod_subteam_check` / `fn_eod_list_check` | **live** | present in `staging_ai` |
| `EOD_LIST_CHECK` | **HEALTHY** | 25+ runs today, 0 failed |
| `LEAVE_MIRROR` | **HEALTHY** | 30+ runs today, 0 failed |
| `EOD_SUBTEAM_CHECK_1514` | **HEALTHY** | ran 04 Nov 15:14; today's run after 15:14 |
| `EOD_SCORE_1540` | **HEALTHY** | ran 04 Nov 15:40; today's after 15:40 |
| `EOD_SCORE_CHECK_1610` | **HEALTHY** | ran 04 Nov 16:10; today's after 16:10 |
| `EOD_DAY_MARK_1510` | **NEVER RAN** | enabled, but 0 rows in `job_run_log`, `last_run_at` NULL (see §11) |

## 3. BP task statuses and proof links

| Task | Verdict | Proof |
|---|---|---|
| BP-59557 — 5-min VALIDATE | **PASS** (1 REVIEW item: 92 vs 90) | `05_Validation/2026-11-05_overdue_task_validation.json` |
| BP-59559 — EOD jobs verification | **PASS** | `..._bp63290_validation_pack.json` (checks 1–2 PASS; 3 confirms MISSING; 4 partial) |
| BP-60417 — READY parts 1–3 | **PASS** | overdue_task_validation.json |
| BP-63089 — day-mark private path | **REVIEW → record BLOCKED** | job never ran; `eod_day_mark_send_log` empty; permit CLOSED |
| BP-63290 — final validation pack | **50% → DONE after 15:20** | bp63290_validation_pack.json |

BP-59557 open item: the drafted HOWWORK says "92/92 output checks pass" but the
repo's only report (27 Oct, v001) records 90/90; 92 appears nowhere — a
correction for Apirame to confirm.

## 4. Utharsika Team verified roster

Confirmed read-only via `ph_holder_staff_map` / `sub_team_member`;
`engine_config.eod_pilot_lead_staff_id = 136` matches the roster lead; none on
`eod_roster_exclusion`.

| Employee | staff_id | staffUserId | Configurator user | bridge |
|---|---|---|---|---|
| Utharsika (lead) | 136 | 109 | not in audit scope | NAME_EXACT |
| Arudchelvi | 85 | 74 | not in audit scope | NAME_EXACT |
| Abinayaa | 122 | 94 | not in audit scope | NAME_NEAR |
| Jathisha | 325 | 230 | not in audit scope | NAME_EXACT |
| Yathushan | 356 | 254 | not in audit scope | DIRECTORY |

## 5. Assigned listing tasks checked

**59 enumerated listing rows across the team's quantity/buy-box tasks, 31
distinct SKUs** (`05_Validation/2026-11-05_listing_multisource_matrix.json`).

## 6. Matching Audit Log events

**0.** The Narthanan audit log (`/api/role-audit-logs`, read-only) carries
full actor attribution (`user_id`, `user_name`, `user_role`, `action`,
`entity_id`/SKU, `listing_ref`, `status`, `created_at`, `request_id`) — but
within Apirame's authorized role-scope ("Listings") it holds **95 events from
8 non-pilot users (Thinesh, Akeeban, keethana, Jubista, Renuha, Tharshana,
Illakiya, Mathumathy), ending 2026-10-26**. The main `/api/audit-logs` is
**RBAC-forbidden (HTTP 403)** to this account. Evidence:
`07_Evidence/2026-11-05_audit_log_investigation.json`.

- Pilot-member audit events: **0**
- SKU overlap with today's 31 task SKUs: **none**

## 7. Employee-attributed successful changes

**0 verified.** No audit event is attributable to any pilot member within
accessible scope, and no audit event matches a today-task SKU. Attribution =
**NOT VERIFIED** (scope/coverage limitation, not a tool gap).

## 8. Outcome-only matches

**0 counted as completion.** Of the 59 listing rows, 3 matched a stock target
but their listing feed **predated the task** (pre-existing state, not new
work); the rest remained below target. None promoted to verified completion.

## 9. Employee-wise reconciliation (PostgreSQL → My Work → Audit → Listing)

Authoritative sources: direct Google-Sheet read (row-level A/J/K),
`eod_deadline_result` (official 15:00 snapshot), audit log, ledsone live state.

| Employee | Items | Col A status | Proof (K) | Deadline result | Audit events | Verdict |
|---|---|---|---|---|---|---|
| Utharsika | 40 | **blank** | none | MISSING, 0 updated | 0 | **NOT VERIFIED** |
| Arudchelvi | 25 | **blank** | none | MISSING, 0 updated | 0 | **NOT VERIFIED** |
| Abinayaa | 21 | **blank** | none | MISSING, 0 updated | 0 | **NOT VERIFIED** |
| Jathisha | 7 | **blank** | none | MISSING, 0 updated | 0 | **NOT VERIFIED** |
| Yathushan | 16 | **blank** | none | MISSING, 0 updated | 0 | **NOT VERIFIED** |

**Three independent systems agree:** direct sheet read (no column-A status or
column-K proof on any task), `eod_deadline_result` (all MISSING, 0 updated at
15:00), and the EOD bot's own overdue messages. No task was *claimed* DONE, so
there is nothing to mark FAILED — the honest verdict is **NOT VERIFIED for
completion**, i.e. no evidence of completion exists.

**Deadline (separate from quality):** the 15:00 SL deadline has passed; the
official result marks all five MISSING. Today's newly-assigned tasks (issued
06:16) remain unactioned.

## 10. Employee-wise PASS/FAIL/REVIEW

All five: **NOT VERIFIED** (no completion claimed, no proof, no attributable
change). Not FAILED — unseen work is not a verified failure. No scores
(policy unapproved).

## 11. Pending jobs and known Stage-1 gaps

- **BP-63089 / `EOD_DAY_MARK_1510`:** enabled but **NEVER RAN** (0 run-log
  rows, NULL `last_run_at`); `eod_day_mark_send_log` empty; `send_permit`
  CLOSED ("not tested yet", added 04 Nov 14:20). Dry-run proof is valid; the
  live path is not live. **Record BLOCKED.** Owner: Grok Bot t50u / EOD Port.
- **LIST:136 Stage-1 gaps:** L02 (94), L04 (1), L05 (8) FAIL — owned by EOD
  Port, documented, **not escalated** per the handover.
- **SUBTEAM:136 check:** window 15:14–15:20; re-run `validate_bp63290_pack.py`
  after 15:20 to finalise check 4.

## 12. My Work Sheet update confirmation

**NOT WRITTEN — Sheet is read-only to this account.** `My Work - Apirame`
(owner uraikal@gmail.com) returns `canEdit: false`. Exact copy-ready Column
A/J/K entries for BP-59557, BP-59559, BP-60417, BP-63089, BP-63290 are in
`11_Closure/MY_WORK_UPDATE_RECOMMENDATIONS.md` for Apirame to enter herself.
No employee sheet was edited. **My Work rows successfully updated: 0 (write
access blocked).**

## 13. Unresolved blockers for Suman / EOD Port

| # | Blocker | Owner |
|---|---|---|
| 1 | My Work - Apirame is read-only to the validating account — grant edit, or Apirame enters the prepared entries | Suman |
| 2 | `EOD_DAY_MARK_1510` has never run; send permit CLOSED (BP-63089) | EOD Port / Grok t50u |
| 3 | Audit log main endpoint RBAC-forbidden; pilot members outside the "Listings" role-scope — widen scope or confirm pilot members have no Configurator activity | Configurator admin / Suman |
| 4 | `ai_listing_pipeline → view` still 403 — the other actor-attribution route | Narthanan |
| 5 | 15:00 deadline precedes the 15:14+ job windows (BP-59559) | Suman |
| 6 | BP-59557 "92/92" vs repo's 90/90 — confirm correct figure | ASIN advisor owner |
| 7 | Scoring policy unapproved — scores remain unavailable | management |

---

## Final acceptance summary

- Production listing data modified: **none**
- PostgreSQL writes: **none**
- Unauthorized employee-sheet edits: **none**
- Invented activity/scores: **none**
- System-closed counted as completion: **none**

**Exact counts:**
- Listing tasks checked: **59 rows / 31 SKUs**
- Audit events matched to pilot work: **0**
- Employee-attributed successful changes: **0**
- Outcome-only matches (not counted): **3** (all pre-date the task)
- **Verified employee completions: 0**
- Unresolved exceptions/blockers: **7**
- My Work rows updated: **0** (sheet write-blocked; copy-ready entries prepared)

**Overall: NOT a complete PASS.** The validation pipeline is sound and its
checks reconcile, but significant access/evidence gaps remain (audit scope,
sheet write access, day-mark job) and **no employee completion could be
verified**. This is an evidence-based finding, not a performance judgement.
