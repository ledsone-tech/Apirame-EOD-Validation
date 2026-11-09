# Recommended My Work Sheet updates — Apirame, 2026-11-05

**These are proposals for Apirame to review and enter herself.**
Nothing here was written to the sheet. The sheet is also read-only to this
account (`canEdit: false`), so it could not have been.

Sheet: *My Work - Apirame*
Evidence behind every line: `05_Validation/2026-11-05_overdue_task_validation.json`
and `02_Discovery/2026-11-05_overdue_task_requirements_matrix.md`.

A note on honesty: the sheet says DONE needs a proof link in column K. Three
of the four rows below are proposed as **DONE** because the validation asked
for was completed with evidence. One is proposed as **BLOCKED**, not DONE,
because the thing it asks to prove is not in the state the row claims.

---

## BP-59557 — problem card VALIDATE

| Field | Recommended entry |
|---|---|
| **Column A** | `DONE` |
| **Column J** | BP-59557 VALIDATE complete 05 Nov 2026 (read-only). CONFIRMED against source: 5 commits on 3 Nov in Apirame-ASIN-Net-Sales-Target-Recovery-Growth-Advisor (exactly 5); PROOF commit 84c2d0d2 exists (3 Nov 11:54, 9 files); HOWWORK source ph_dashboard.public.analytics_phnetsalesasin exists and is populated (186,396 rows, 19,002 ASINs, 25 PH users); 47/47 tests confirmed by commit 5298aec2 "Tests to 47/47". CORRECTION to the draft: HOWWORK says "92/92 output checks pass" but the only validation report in the repo (07_Validation/results/ASIN_Data_Validation_Report.md, dated 27 Oct, v001) records 90 assertions / 90-90 PASS, and 92 appears nowhere. Please change 92/92 to 90/90 or regenerate the report at the current count. REVIEWED / ROI / NEXT written separately by me as human-only lines. |
| **Column K** | *(Apirame's own proof link — e.g. the validation JSON uploaded to Drive, or the GitHub commit URL)* |

**Still needs Apirame personally:** the human-only REVIEWED + ROI (time
freed) + NEXT (one step) lines, the work email on row/post 51 if still blank,
and a decision on the 92 vs 90 correction. The COVER backup (Sebamalai Peries,
341) still awaits Vithusali's confirmation.

---

## BP-59559 — EOD validation: team-list + score jobs

| Field | Recommended entry |
|---|---|
| **Column A** | `DONE` |
| **Column J** | BP-59559 FULL VALIDATION complete 05 Nov 2026 (read-only, Main PG). Supersedes the 04 Nov PARTIAL. ALL FOUR previously NOT VERIFIED jobs now PASS with run_log proof: EOD_SUBTEAM_CHECK_1514 ran 04 Nov 15:14:02; EOD_SCORE_1540 ran 15:40:02; MYWORK_SCORE_1605 ran 16:05:34; EOD_SCORE_CHECK_1610 ran 16:10:35 — 1 run each, 0 failures. LIVE: EOD_LIST_CHECK 25 runs since 04 Nov, 0 failed, last 05 Nov 08:59; LEAVE_MIRROR 34 runs, 0 failed, last 05 Nov 09:53. Morning list check LIST:136 wrote 5 results today: L01 PASS, L03 PASS, L02 FAIL (94), L04 FAIL (1), L05 FAIL (8) — known Stage-1 gaps owned by EOD Port, not escalated per the task. SUBTEAM:136 wrote 13 checks (S01-S13) on 04 Nov 15:14, all PASS, 0 failures. CONFIRMED my 04 Nov reading: L05 was 4, not the 7 the handover stated. No failed run exists for any job checked. Handover artifact still 404; not needed — every claim was verified directly against job_registry, job_run_log and eod_bot_audit_result. |
| **Column K** | *(Apirame's own proof link — evidence workbook / validation JSON in Drive)* |

**Process point worth raising with Suman:** the 15:00 sheet deadline precedes
the required job windows (15:14, 15:40, 16:05, 16:10). This row was therefore
*impossible* to close honestly on 04 Nov. Either the deadline or the job
windows should move, or this check should be a next-morning task by design.

---

## BP-60417 — section 11 list, parts 1–3 live

| Field | Recommended entry |
|---|---|
| **Column A** | `DONE` |
| **Column J** | BP-60417 VALIDATE/INFO complete 05 Nov 2026 (read-only). PASS: all three part 1-3 functions exist in staging_ai — fn_job_leave_mirror, fn_eod_subteam_check, fn_eod_list_check. PASS: EOD_LIST_CHECK ran for team 136 (25 runs since 04 Nov, 0 failed; LIST:136 audit rows written 05 Nov 07:46). PASS: EOD_SUBTEAM_CHECK_1514, EOD_SCORE_1540 and EOD_SCORE_CHECK_1610 all enabled with a successful 04 Nov run. Stage 1 enforcement (L02-L05) confirmed NOT live and not escalated, per the task. Handover artifact RXWZP3oWNA5AhAezU6F6H1 returns 404 but was not required — all claims verified directly in the database. |
| **Column K** | *(Apirame's own proof link)* |

---

## BP-63089 — EOD day mark private path (Utharsika pilot)

| Field | Recommended entry |
|---|---|
| **Column A** | `BLOCKED` — **not DONE** |
| **Column J** | BP-63089 VALIDATE/INFO 05 Nov 2026 (read-only). The row is titled "day mark private path LIVE" but the live path is NOT live. PASS: job EOD_DAY_MARK_1510 exists, enabled, window 15:10-15:55 SL. FAIL: the job has NEVER executed — 0 rows in job_run_log and job_registry.last_run_at is NULL. FAIL: eod_day_mark_send_log holds 0 rows in total and 0 for 04 Nov, so no day-mark NOTICE or private DM has been delivered to any of 136/122/85/325/356, and no lead digest exists. Therefore the "compare the five My Work sheets for day-mark NOTICE text" step cannot be performed — there is nothing to compare. REVIEW (expected, not a defect): send_permit JOB:EOD_DAY_MARK_1510 = CLOSED, reason "New sender job added 04 Nov 2026 14:20 SL by Grok Bot t50u - not tested yet" — the task itself says the permit stays CLOSED until the EOD Bot audit opens it. The dry-run proof quoted in the task is valid; only the live path is unproven. Escalating to the build owner per the task rule (write FAIL + proof and escalate). Owner: Grok Bot t50u / EOD Port. |
| **Column K** | *(Apirame's own proof link)* |

**Why BLOCKED and not DONE:** the task asks to prove a live path and compare
delivered NOTICE text on five sheets. Neither is possible while the job has
never run and nothing has been sent. Marking this DONE would record a
verification that did not happen.

---

## BP-63290 — today's EOD validation pack (NEW, from Section 11 CORRECTED handover)

The corrected Section 11 handover (Mani via EOD Port, 5 Nov) resolves the old
404 artifact and supplies four exact read-only queries. Run read-only on Main
PG; verdicts reproducible via `06_QA/validate_bp63290_pack.py`, evidence in
`05_Validation/2026-11-05_bp63290_validation_pack.json`.

| Check | Query | Result |
|---|---|---|
| 1 — fixes live | `to_regproc` on the 3 functions | **PASS** — fn_job_leave_mirror, fn_eod_subteam_check, fn_eod_list_check all resolve |
| 2 — EOD jobs no failure today | `job_run_log … 'EOD%'` | **PASS** — 18 runs today, all `status=OK`, 0 errors |
| 3 — team results (after 15:05) | `eod_deadline_result` | **PENDING** — empty; window not reached (ran at 12:37 SL). Not a failure |
| 4 — team checks (after 15:20) | `eod_bot_audit_result` SUBTEAM/LIST:136 | **PARTIAL/PENDING** — LIST:136 written (L01/L03 PASS; L02=94/L04=1/L05=8 are the known Stage-1 gaps, **not escalated** per the handover); SUBTEAM:136 pending 15:14 window |

### Recommended entries

**BP-59559** (the handover says: "by 15:00 write PASS or FAIL in row 59559 with the query result as proof"):

| Field | Recommended entry |
|---|---|
| Column A | `DONE` |
| Column J | BP-63290 pack, by-15:00 checks PASS (read-only Main PG). Check 1 fixes live: to_regproc returns fn_job_leave_mirror + fn_eod_subteam_check + fn_eod_list_check (all non-null). Check 2 EOD jobs: 18 runs today, all status=OK, 0 errors. Checks 3 (eod_deadline_result) and 4 SUBTEAM:136 are after 15:05/15:20 — PENDING, will complete after those windows. LIST:136 already written: L01/L03 PASS; L02/L04/L05 FAIL = known Stage-1 gaps owned by EOD Port, NOT escalated per Section 11. Section 11 handover 404 is RESOLVED (corrected PDF received 5 Nov, archived in 01_Requirements). |
| Column K | proof = `05_Validation/2026-11-05_bp63290_validation_pack.json` (upload to Drive / paste link) |

**BP-63290** itself:

| Field | Recommended entry |
|---|---|
| Column A | `50%` (checks 1–2 done & PASS; checks 3–4 run after 15:05/15:20) — change to `DONE` after re-running the pack post-15:20 |
| Column J | Checks 1–2 PASS (read-only). Checks 3–4 time-gated: re-run `validate_bp63290_pack.py` after 15:20 SL to complete. Known gaps L02/L04/L05 not escalated. |
| Column K | same evidence JSON |

**Effect on BP-59559 / BP-60417 earlier verdicts:** both referenced the 404
artifact as a limitation. That limitation is now **cleared** — the corrected
Section 11 is in hand and confirms exactly the live functions/jobs I verified.
No change to those PASS verdicts; the caveat is removed.

---

## For `#eod-handover-apirame` (blockers and questions only)

Three items, phrased as questions for the owners. No routine progress should
be posted.

1. **To EOD Port / Grok Bot t50u (BP-63089):** `EOD_DAY_MARK_1510` is enabled
   but has never run — 0 rows in `job_run_log`, `last_run_at` NULL — and
   `eod_day_mark_send_log` is empty, so no day mark has reached any pilot
   sheet. The send permit is still CLOSED ("not tested yet", 04 Nov 14:20).
   Is the audit due to open the permit, and should the row keep the word
   "live" until it does?

2. **To Suman (process, BP-59559):** the 15:00 sheet deadline falls before the
   15:14 / 15:40 / 16:05 / 16:10 job windows this row must verify, so it could
   not be closed honestly on the day. Should the deadline move, the windows
   move, or should this check be a next-morning task?

3. **To the ASIN advisor owner (BP-59557):** the drafted HOWWORK line says
   "92/92 output checks pass", but the repository's only validation report
   (27 Oct, v001) records 90/90 and 92 appears nowhere. Which is correct?

## Still required for the wider pilot

- **Viewer access to the five members' My Work sheets** (blocker B-01).
  BP-63089 confirms these sheets exist and lists them, which narrows the
  blocker but does not clear it.
- **`apirame_ro` Main PG read-only role**, password at
  `/home/box/agent-data/secrets/apirame_ro_312.pgpass` on the WA box, handed
  over by WA/Rajiv — never via Discord (BP-59559, section 11 correction t31u).
  Note the same correction states explicitly: **do not request Supabase
  access; staff never use Supabase.**

## Copy-ready QA note — "Verify actual work vs live listing values"

For Apirame's own QA task row (Apirame's sheet is read-only to this account;
enter it yourself). Evidence files:
`05_Validation/2026-11-05_task_outcome_matrix.json` and
`05_Validation/2026-11-05_task_outcome_employee.md`.

- **Column A (status):** `DONE - verified read-only`
- **Column J (what I did):**
  `Compared the expected outcome of all 153 open team tasks against the actual`
  `current ledsone listing value (status/title/quantity). Outcome kept separate`
  `from attribution.`
- **Column K (proof / result):**
  `0 verified completions. 9 outcomes contradict the live value (2 publish SKUs`
  `have no listing on the target channel: BP-16712 PHSF2BWRWH/Amazon,`
  `BP-14892 ENC771/B&Q; 1 Amazon title BP-124 LSHQ180BG2PK still non-English`
  `(Italian); 6 quantity tasks 0/target met). 144 UNKNOWN: listing is live but`
  `the approved content_id cannot be matched from listing tables, or the task`
  `has no single listing value (step-of-9, buy-box, admin) or no ledsone source`
  `(Facebook). Attribution for every task = ACTOR_NOT_VERIFIED (audit log holds`
  `0 pilot events). ledsone updated_at is a bulk feed stamp, not an edit time,`
  `so it is not used as evidence of work. See 05_Validation task_outcome files.`

Do not place a local Windows path alone in a proof cell; the evidence lives in
the repository and is reproducible via `06_QA/verify_task_outcomes.py`.
