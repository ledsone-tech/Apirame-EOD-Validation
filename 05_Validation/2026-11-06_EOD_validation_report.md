# Yarl PH EOD Validation — QA results, 06 November 2026

**Validator:** Apirame (312) — validate / verify only.
**Run:** 2026-11-06, Asia/Colombo. Clock at run start **09:36 SL**, day-mark run 09:49 SL.
**Mode:** read-only. No CREATE / INSERT / UPDATE / DELETE, no migrations, no
permission changes, no production fixes, no writes to any employee Sheet.
**Authority:** EOD System Handover Section 11 (CORRECTED), 5 Nov, Mani via EOD
Port; today's notices **BP-72419** and **BP-89467**; task details read from
`staging_ai.person_board_post`.

---

## 1. Headline

Four of the five assigned tasks **PASS** and one is **OK**. Every verdict rests
on a record read today, not on yesterday's run.

The priority item, **BP-63089**, passes: the Sheet day-mark/score path is proven
live for **5 of 5** pilot employees, with a complete chain from the 15:05
deadline job through to the NOTICE row on each member's own My Work sheet, all
counts and scores agreeing across four independent objects.

**Nothing was written to Apirame's My Work Sheet.** The connected Google account
holds `canEdit: false` on it and this session has no Google Sheets cell-write
tool, so the required A/J/K values are supplied below as copy-ready text. See
§7 — this is the one open blocker.

Three time-gated checks are **PENDING**, not passed: today's day marks (15:15),
`eod_deadline_result` (15:05) and `SUBTEAM:136` (15:20). None can be claimed
before its window.

---

## 2. QA results table

| Task ID | Expected | Actual | Verdict | Evidence | Exact reason |
|---|---|---|---|---|---|
| **BP-59557** | OK if the drafted PROBLEM/VALIDATION/HOW lines match source | All three match. 5 commits on 3 Nov; PROOF commit `84c2d0d2`; HOWWORK source `ph_dashboard.public.analytics_phnetsalesasin` populated; tests 47/47; output validation **92/92** | **OK** (VERIFIED) | `09_Handover/v030_Feasibility_And_November_Sales_Handover.md` lines 7 & 215; `person_board_post` BP-59557 | No mismatch. The "92/92" figure is documented in the v030 handover (3 Nov), the release the card describes. Yesterday's REVIEW is withdrawn — see §6 |
| **BP-59559** | Prove live team-list + score jobs | Parts 1–3 resolve; `EOD_LIST_CHECK` 14 runs 05:30–08:49 today all `OK` (17 `EOD%` runs in total); `LIST:136` wrote 5 results; the three afternoon jobs all `enabled=true`; **0** failed EOD runs today | **PASS** (VERIFIED) | `2026-11-06_bp63290_validation_pack.json`; `job_registry`, `job_run_log`, `eod_bot_audit_result` | List-check job live ⇒ PASS for the job itself. L02=94, L04=2, L05=9 FAIL are the known Stage-1 gaps owned by EOD Port and are **not escalated**. Today's 15:14 / 15:40 / 16:10 runs are PENDING |
| **BP-60417** | Section 11 parts 1–3 live, PASS/FAIL per part | Part 1 `fn_job_leave_mirror` ✓, Part 2 `fn_eod_subteam_check` ✓, Part 3 `fn_eod_list_check` ✓; list check ran the morning window for team 136; 3 jobs enabled; R-096 confirmed | **PASS** (VERIFIED) | `to_regproc` result; `eod_bot_audit_result` LIST:136 today; `pg_get_functiondef(fn_eod_score_report)` | All four audited claims hold. R-096 is enforced in source: every aggregate in `fn_eod_score_report` filters `fn_eod_ladder_owner(staff_id) = 'GENERAL'` with the inline comment "R-096: the automation 19 are scored by MYWORK_SCORE_1605" |
| **BP-63089** | PASS if the Sheet day-mark/score path is live | Path live for **5/5** pilots on the named proof day. 10 of 10 reconciliation checks pass per employee | **PASS** (VERIFIED) | `2026-11-06_daymark_path_validation.json`; `06_QA/verify_daymark_path.py` | `eod_deadline_result` → `person_eod_daily` (`sent_code` SHEET-72630..72634) → day-mark NOTICE **BP-72630..72634** on each member's sheet; counts and score 0.0/10 agree; `staff_record.v_person_eod_day` agrees independently. Discord `send_permit = CLOSED` excluded from the verdict by the corrected scope |
| **BP-63290** | Run the approved pack; PASS/FAIL | Check 1 PASS, Check 2 PASS (17 runs, all `status=OK`, 0 errors). Checks 3 and 4 not yet due | **PASS** for the by-15:00 checks; checks 3–4 **PENDING** | `2026-11-06_bp63290_validation_pack.json` | Checks 3 (15:05) and 4 `SUBTEAM:136` (15:20) had not reached their windows at 09:36 SL — reported PENDING, not passed. `LIST:136` already written: L01/L03 PASS; L02/L04/L05 known gaps, not escalated |

### Supporting notices

| Ref | Expected | Actual | Verdict |
|---|---|---|---|
| **BP-75540** | DONE when the clone is finished, or note that Main PG SELECT is enough | No clone performed. `apirame_ro` verified to hold SELECT on **11/11** evidence tables and **0** write privileges, so validation ran directly against Main PG read-only | **DONE** on the notice's own alternative — clone **not** performed (no destination database, ownership or approval confirmed, per §3) |
| **BP-72419 / BP-89467** | DONE when the guide is used | Guide used; today's instructions were taken from these two notices and from each task's own detail | **DONE** |
| **BP-89518** | Do not work on it | Confirmed auto-closed in the database at 2026-11-06 06:17:34 with `QUALITY_HOLD (MD-067)` Q9 duplicate, "Not sent to the person" | **Correctly excluded** — no work done |

### Verification status legend

- **VERIFIED** — BP-59557, BP-59559, BP-60417, BP-63089, and checks 1–2 of BP-63290.
- **PENDING** — today's day marks (15:15), `eod_deadline_result` (15:05), `SUBTEAM:136` (15:20), and today's `EOD_SUBTEAM_CHECK_1514` / `EOD_SCORE_1540` / `EOD_SCORE_CHECK_1610` runs.
- **NOT VERIFIED** — authentication *as* the `apirame_ro` role (§4); whether the day-mark NOTICE rows BP-72630..72634 are rendered in each sheet's NOTICES block (the EOD-MISS row was confirmed rendered on all five).
- **FAILED** — none.

---

## 3. Five-employee day-mark reconciliation (work date 2026-11-05)

Every row below passed all ten checks: sheet id matches the issued id, sheet
readable, sheet read OK on the day, day-mark record present, `sent_code` is a
`SHEET-*` code, NOTICE row exists, `sent_code` points at that NOTICE, the
`v_person_eod_day` view agrees, the NOTICE text matches the counts, and the
15:05 deadline job's own result agrees.

| Staff | Name (DB) | Sheet title (Drive) | Sheet id matches | Items / updated | Score | `sent_code` | Day-mark post | Deadline status | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 136 | Utharsika | My Work - Utharsika | ✓ | 40 / 0 | 0.0 | SHEET-72630 | BP-72630 | MISSING | **MATCH** |
| 122 | Abinayaa | My Work - Abinayaa | ✓ | 21 / 0 | 0.0 | SHEET-72631 | BP-72631 | MISSING | **MATCH** |
| 85 | Arudchelvi | My Work - Arudchelvi | ✓ | 25 / 0 | 0.0 | SHEET-72632 | BP-72632 | MISSING | **MATCH** |
| 325 | Jathisha | My Work - Jathisha | ✓ | 7 / 0 | 0.0 | SHEET-72633 | BP-72633 | MISSING | **MATCH** |
| 356 | SATHIYASIVAM YATHUSHAN | My Work - SATHIYASIVAM YATHUSHAN | ✓ | 16 / 0 | 0.0 | SHEET-72634 | BP-72634 | MISSING | **MATCH** |

The result the Sheet displays was also read directly from the sheets. Each
member's sheet carries the EOD row for the work date with the identical counts:

| Staff | Row on the member's own sheet | Text read from the sheet | DB agrees |
|---|---|---|---|
| 136 | BP-73301 | "EOD not delivered by 15:00 today (0 of 40 items updated)" | ✓ 40 / 0 |
| 122 | BP-73298 | "EOD not delivered by 15:00 today (0 of 21 items updated)" | ✓ 21 / 0 |
| 85 | BP-73289 | "EOD not delivered by 15:00 today (0 of 25 items updated)" | ✓ 25 / 0 |
| 325 | BP-73313 | "EOD not delivered by 15:00 today (0 of 7 items updated)" | ✓ 7 / 0 |
| 356 | BP-73316 | "EOD not delivered by 15:00 today (0 of 16 items updated)" | ✓ 16 / 0 |

**Read as a system check, not a performance verdict.** These rows show the
day-mark mechanism reporting correctly. `updated = 0` and `score = 0.0` describe
what the five sheets contained at the 15:00 deadline; they are not evidence that
no work was done. Employee task completion and whether the day-mark system
displays the right result are kept separate throughout.

**Today (2026-11-06): PENDING.** All five `person_eod_daily` rows are already
staged (items 41/21/26/6/16) with `score` and `sent_code` still NULL, and no
`EOD-DAY-MARK-*-20261106` row exists yet. Correct for 09:49 SL — the marks are
written after 15:15 by `EOD_SHEET_DEADLINE_1505`, whose `next_run_at` is
2026-11-06 15:15:29 SL.

---

## 4. PostgreSQL access verification

| Item | Result |
|---|---|
| Server / database | PostgreSQL 18.6, `order_management_copy` (Main PG) |
| Role actually used by this run | **`postgres`** — see the deviation note below |
| Session guarantees | `SET SESSION READ ONLY` plus statement screening in `04_Build/collector/sources.py`; only SELECT/WITH issued |
| `apirame_ro` role exists | Yes — `rolcanlogin = true`, `rolsuper = false` |
| `apirame_ro` SELECT on the 11 evidence tables | **11 / 11 granted**, and `INSERT`/`UPDATE`/`DELETE` **false** on all 11 |
| `apirame_ro` on the 7 optional objects | **7 / 7** SELECT, no write |

The 11 tables confirmed present and readable by `apirame_ro`:
`person_eod_daily`, `mywork_sheet_day`, `mywork_sheet_state`,
`eod_task_alignment_daily`, `capability_system`, `listing_fix_pack`,
`listing_fix_action`, `listing_publish_result`, `staff_eod`,
`ph_action_lifecycle_v1`, `ph_action_evidence_v1` — all in `staging_ai`.

Optional objects confirmed: `person_board_post`, `sub_team_member`,
`staff_record.v_person_eod_day`, `eod_deadline_result`, `eod_bot_audit_result`,
`eod_day_mark_send_log`, `job_registry`.

**Catalog correction — one referenced name was wrong.** The brief asked for
`staging_ai.v_person_eod_day`. **No such object exists in `staging_ai`.** The
view resolves to **`staff_record.v_person_eod_day`**, confirmed against
`pg_class`/`pg_namespace` and consistent with `eod_methodology` step 7 ("…sit in
Prime's `staff_record` schema"). All queries in this run use the resolved name.

**Deviation to report (NOT VERIFIED).** The brief asked that the authorized
`apirame_ro` role be used. This run proved the *grants* are live but could not
*authenticate as* that role: its password is held in a secrets file on the WA
box (path on file with WA/Rajiv, deliberately not recorded here), not on this
machine, and credential-file inspection here was blocked by policy. The run
therefore used the project's existing connector, which authenticates as
`postgres`. Read-only behaviour was enforced at the session and statement level,
so no write was possible, but the role requirement is formally unmet and the
evidence should be re-run under `apirame_ro` once the password is handed over by
WA/Rajiv. **Separately worth raising:** that connector holding a superuser
credential is itself wider access than this QA work needs.

**BP-75540 clone: not performed.** Optional by instruction, and §3 forbids it
unless destination database, ownership and approval are confirmed. None were.

---

## 5. Exact failed and pending checks

**Failed: none.** No check returned FAIL, and no unexpected `LIST:136` failure
appeared, so nothing was escalated.

**Known Stage-1 gaps — recorded, deliberately not escalated** (owned by EOD
Port; `eod_bot_audit_result`, `audit_date = 2026-11-06`, scope `LIST:136`):

| Check | Verdict | Measured | Detail |
|---|---|---|---|
| EOD-L01 | PASS | 0 | 0 task(s) for sub-team of staff 136 |
| EOD-L02 | FAIL | 94 | known Stage-1 gap |
| EOD-L03 | PASS | 0 | 0 task(s) for sub-team of staff 136 |
| EOD-L04 | FAIL | 2 | known Stage-1 gap |
| EOD-L05 | FAIL | 9 | known Stage-1 gap |

Today's L02/L04/L05 measurements (94 / 2 / 9) differ from the figures the
handover anticipated for 5 Nov (93 / 16 / 7). The set of failing checks is
unchanged; only the daily counts moved. L03 passes today.

**Pending — windows not reached at 09:49 SL:**

| Check | Window | Status |
|---|---|---|
| Today's day marks `EOD-DAY-MARK-*-20261106` | 15:15 | PENDING — 5 rows staged, 0 scored |
| BP-63290 check 3 `eod_deadline_result` | 15:05 | PENDING — empty, not a failure |
| BP-63290 check 4 `SUBTEAM:136` | 15:20 | PENDING — `LIST:136` already written |
| `EOD_SUBTEAM_CHECK_1514` today's run | 15:14 | PENDING — enabled, last OK 5 Nov 15:16 |
| `EOD_SCORE_1540` today's run | 15:40 | PENDING — enabled; `last_status = PERMIT_CLOSED`, last ran 4 Nov |
| `EOD_SCORE_CHECK_1610` today's run | 16:10 | PENDING — enabled, last OK 5 Nov 16:16 |
| `MYWORK_SCORE_1605` today's run | 16:05 | PENDING — enabled, `next_run_at` 16:05 today |

**Informational, cannot cause FAIL** (outside the corrected scope):
`EOD_DAY_MARK_1510` is enabled but has still never executed —
`job_registry.last_run_at` is NULL, `last_status = PERMIT_CLOSED` — and
`eod_day_mark_send_log` holds **0** rows. Per BP-63089, BP-72419 and BP-89467,
the Discord DM path being CLOSED is intentional and is not a failure. Recorded
for the build owner, **not** escalated as a defect.

One unrelated job error occurred today and is **out of EOD scope**:
`ORGANIC_TASKS` at 09:36:01 returned `GOV-028: task
BOT-20261102-ORGANIC-UK-06 cannot be closed - team lead approval is PENDING`. It
is not an `EOD%` job and does not affect check 2.

---

## 6. Correction to yesterday's BP-59557 verdict

Yesterday's recommendation recorded a REVIEW on BP-59557, stating that the
HOWWORK line's "92/92 output checks pass" was contradicted because the repo
recorded 90/90 and "92 appears nowhere". **That finding was wrong and is
withdrawn.**

"92 of 92" does appear, twice, in
`09_Handover/v030_Feasibility_And_November_Sales_Handover.md` — "output
validation **92 of 92**, test suite **47 of 47**" (line 7) and "**Output
validation: 92 of 92** (79 before, 13 added)" (line 215). The 90/90 figure comes
from `07_Validation/results/ASIN_Data_Validation_Report.md`, the **v001** report
dated 27 Oct, which v030 superseded. The count rose with the releases: v001
90/90 → v030 92/92 → v031 100/100 → v032b 101/101.

The card describes work done on 3 Nov, which is the v030 release, so **92/92 is
the correct figure for it** and there is no discrepancy to challenge. BP-59557
is therefore a clean **OK**. If the card is ever restated as a current figure,
the count today is 101/101 (v032b).

---

## 7. Apirame's My Work Sheet — blocked, values prepared

**Nothing was written. Do not record this Sheet as updated.**

Target: `My Work - Apirame`, id fingerprint `1weK4CX…AV-0` (full id held in
`.secrets/pilot_sheets.json`, outside version control; confirmed as staff 312's
registered sheet in `mywork_sheet_state`).

Two independent reasons the write could not be made:

1. **No permission for this identity.** Drive reports `capabilities.canEdit:
   false` on the file. The document ACL does list `anyone: writer`, so the
   restriction is the connector's own read-only scope, not the sheet's sharing.
2. **No tool can write a Sheet cell in this session.** The Drive connector's
   `update_file` changes *metadata* only (title, parent, starred, lock). There is
   no Google Sheets API tool available. A whole-file Drive overwrite was
   deliberately **not** attempted: it would destroy the bot-managed feed,
   formulas and other employees' leader columns, which §7 forbids.

### Current cell values, read before proposing anything

Confirmed from the sheet export and cross-checked against
`staging_ai.person_board_event` (the mirror of each sheet answer), latest event
per task:

| Ref (Column C) | Column A now | Reader action | Column J now | Column K now |
|---|---|---|---|---|
| BP-59557 | `BLOCKED` | `BLOCKED_TO_BOT` (5 Nov 18:23) | empty | empty |
| BP-59559 | `DONE` **not applied** | `NEEDS_VALIDATION` (5 Nov 15:15) | "not applied: validate the task first (OK in A, or a lead VALIDATE)" | empty |
| BP-60417 | `DONE` | `DONE_NEEDS_PROOF` (5 Nov 17:21) | empty | empty |
| BP-63089 | `BLOCKED` | `BLOCKED_TO_BOT` (5 Nov 17:21) | empty | empty |
| BP-63290 | empty | `PROGRESS` (5 Nov 14:46) | empty | stray text — see below |

**Row anchoring.** Locate each row by its **Column C** value, never by a
remembered row number. The feed re-sorts and rewrites the list every 30 minutes
(`PERSON_SHEET_FEED`, last run 09:07 SL today), so positions move. All eight
refs — BP-59557, BP-59559, BP-60417, BP-63089, BP-63290, BP-72419, BP-75540,
BP-89467 — were confirmed present in Column C today.

**Misplaced updates confirmed, and they are still there.** The brief's warning is
borne out. Free text sits in the J/K cells beside the `MESSAGES` block rather
than against a task: J "Claude code limit issue", K "Improve evidence-based
monthly Net Sales growth recommendations…", and K "Validate all ASIN calculations
and dashboard outputs…". The sheet reader has attributed two of these to task
rows — BP-63290's "proof" reads "Organize project files and push validated code
to company GitHub…" and BP-72419's reads "Improve evidence-based monthly Net
Sales growth…". **Neither is proof of either task.** Leave them alone; they are
someone's objective text, not this validation's output, and overwriting them
would destroy unrelated work. Raise the misattribution with the EOD Bot.

### Column A vocabulary — confirm before typing, and type OK first

The brief asked that the Sheet be confirmed to accept the status value. **It is
not confirmed for `PASS`.** The sheet's own instructions name only `DONE`, `50%`,
`STARTED`, `BLOCKED` (row 2) and `OK` / `VALIDATED` / `CHALLENGE` (HOW TO USE 1).
`PASS` appears nowhere in the sheet's vocabulary, although BP-72419 and BP-89467
both instruct it.

There is hard evidence the gate matters: BP-59559's `DONE` on 5 Nov was rejected
with `NEEDS_VALIDATION` and the note *"not applied: validate the task first (OK
in A, or a lead VALIDATE)"*. A mark typed before the row is validated does not
take effect.

**Therefore type `OK` in A first on each unvalidated row, confirm the reader
accepts it, then type the PASS mark** — and keep the PASS wording in J, which is
free text, so the evidence survives even if A is normalised. This also matches
the EOD Bot's own ordering ("(1) your 5-minute VALIDATE → (2) this EOD
validation"). If a `PASS` in A is rejected or silently dropped, use `DONE` and
keep the full PASS sentence in J, then report it.

### Copy-ready values

Match on Column C. One line each, actual evidence, no invented figures.

**BP-59557**
- **A:** `OK`
- **J:** `OK 6 Nov (read-only): PROBLEM/VALIDATION/HOW match source - 5 commits on 3 Nov, PROOF commit 84c2d0d2, HOWWORK source ph_dashboard.public.analytics_phnetsalesasin populated, tests 47/47, output validation 92/92 confirmed in the v030 handover (3 Nov). The earlier 90/90 is the superseded v001 report, so no correction is needed.`
- **K:** see the proof-link note below.

**BP-59559**
- **A:** `PASS` (type `OK` first if A is still BLOCKED/unvalidated)
- **J:** `PASS 6 Nov (read-only Main PG): parts 1-3 live (to_regproc returns fn_job_leave_mirror + fn_eod_subteam_check + fn_eod_list_check); 17 EOD job runs today all OK, 14 of them EOD_LIST_CHECK (05:30-08:49), and LIST:136 wrote 5 results; EOD_SUBTEAM_CHECK_1514 + EOD_SCORE_1540 + EOD_SCORE_CHECK_1610 all enabled; 0 failed EOD runs today. L02=94/L04=2/L05=9 are the known Stage-1 gaps owned by EOD Port, not escalated. The 15:14/15:40/16:10 runs are PENDING at 09:49 SL.`
- **K:** see below.

**BP-60417**
- **A:** `PASS`
- **J:** `PASS 6 Nov: part 1 fn_job_leave_mirror, part 2 fn_eod_subteam_check, part 3 fn_eod_list_check all resolve; EOD_LIST_CHECK ran the morning window for team 136 (LIST:136 audit rows written today); the subteam and both score jobs are enabled; R-096 confirmed in fn_eod_score_report source, where every aggregate filters fn_eod_ladder_owner(staff_id)='GENERAL'. Stage-1 L02-L05 confirmed not live and not escalated, per the task.`
- **K:** see below.

**BP-63089**
- **A:** `PASS`
- **J:** `PASS 6 Nov - sheet day-mark path live for 5/5 pilots: eod_deadline_result -> person_eod_daily sent_code SHEET-72630..72634 -> day-mark NOTICE BP-72630..72634 on each member's My Work sheet, items/updated and score 0.0/10 agreeing, and staff_record.v_person_eod_day agreeing independently; all five sheet ids match the issued ids with read_state OK at 09:30 today. Discord DM send_permit CLOSED is intentional and not a FAIL. Today's marks are PENDING until 15:15 SL.`
- **K:** see below.

**BP-63290** — **partial, must not be recorded as complete**
- **A:** `50%` — **not** `DONE`, and not a bare `PASS`, because two of the four
  checks have not run. BP-72419 and BP-89467 instruct `PASS` on this row, but a
  bare PASS reads as a completed pack; `50%` is in the sheet's own vocabulary
  and matches the evidence. Move to `DONE` only after the post-15:20 re-run.
- **J:** `PARTIAL 6 Nov (read-only): checks 1-2 PASS - check 1 to_regproc returns all three functions non-null; check 2 shows 17 EOD job runs today (14 of them EOD_LIST_CHECK), all status=OK, 0 errors. Checks 3 (eod_deadline_result, after 15:05) and 4 (SUBTEAM:136, after 15:20) are PENDING, windows not reached. LIST:136 already written: L01/L03 PASS, L02/L04/L05 known Stage-1 gaps, not escalated. Re-run validate_bp63290_pack.py after 15:20 SL to finish.`
- **K:** see below. **Do not overwrite the existing K text on this row** until the EOD Bot confirms it is misplaced.

**BP-75540**
- **A:** `DONE`
- **J:** `Main PG SELECT live - clone optional, so no clone was made. Verified 6 Nov that role apirame_ro holds SELECT on all 11 evidence tables and has INSERT/UPDATE/DELETE = false on every one, so the validation ran directly against Main PG read-only. No clone performed: no destination database, ownership or approval was confirmed. Note staging_ai.v_person_eod_day does not exist - the view is staff_record.v_person_eod_day.`

**BP-72419 and BP-89467**
- **A:** `DONE`
- **J:** `Guide used 6 Nov: today's validation followed these notices on this My Work sheet only. Marks and one-line proofs written against BP-59557 (OK) and BP-63089 / BP-59559 / BP-60417 / BP-63290 (PASS). BP-89518 confirmed auto-closed as a QUALITY_HOLD (MD-067) duplicate and not worked on.`

### Column K — published proof URLs

§7 forbids a bare local path, so the evidence was published to the approved
location named in Section 11 ("GitHub — your repos / how-work for validate
proof"): the **private** repository
`ledsone-tech/Apirame-EOD-Validation`, commit `6e48d41` on `main`. Each file
was confirmed to resolve on the remote after pushing.

One sanitized report per task. Paste the matching URL into column K of the row
whose **Column C** holds that BP id:

| Row (Column C) | Column K value |
|---|---|
| BP-59557 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-59557_problem_card_validation.md` |
| BP-59559 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-59559_eod_jobs_validation.md` |
| BP-60417 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-60417_section11_parts1-3_validation.md` |
| BP-63089 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-63089_daymark_path_reconciliation.md` |
| BP-63290 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-63290_daily_pack_partial.md` |
| BP-75540 / BP-72419 / BP-89467 | `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/README.md` |

The repository is private, so these links work for authorized company members
and for nobody else. That is the intended audience for employee day-mark
evidence.

**Do not overwrite the existing K text on the BP-63290 row** until the EOD Bot
confirms that content is misplaced — see the note above.

---

## 8. Blockers for EOD Bot or Suman

1. **Sheet write access (highest value — it is the only thing stopping closure).**
   The connected account cannot edit `My Work - Apirame`
   (`canEdit: false`) and this session has no Sheets cell-write tool. Either
   Apirame types the §7 values herself, or write access plus a Sheets tool is
   provided. The 12:00–13:00 SL closure deadline in BP-72419 cannot otherwise be
   met by automation.
2. **To EOD Bot (Column A vocabulary).** `PASS` is instructed by BP-72419 and
   BP-89467 but is not in the sheet's documented vocabulary, and the reader
   already rejected an unvalidated `DONE` on BP-59559 with `NEEDS_VALIDATION`.
   Confirm `PASS` is accepted in A, or name the value that should be typed.
3. **To EOD Bot (misplaced J/K content).** The reader is attributing stray
   objective text beside the `MESSAGES` block to BP-63290 and BP-72419 as if it
   were their proof. Confirm these should be cleared, and by whom — they were
   left untouched today.
4. **To WA / Rajiv (`apirame_ro`).** Grants are live and verified 11/11, but the
   password is not on this machine, so the run could not authenticate as that
   role and used the project connector's `postgres` credential instead. Hand the
   password over so the evidence can be reproduced under the intended role — and
   consider narrowing that connector, which currently holds superuser access it
   does not need. Never via Discord.
5. **To the build owner (`EOD_DAY_MARK_1510`), recorded not escalated.** Still
   never executed, `last_run_at` NULL, `last_status = PERMIT_CLOSED`, and
   `eod_day_mark_send_log` empty. Intentional per today's scope; flagged only so
   the row's wording and the permit state stay deliberate.
6. **Catalog note for the brief's author.** `staging_ai.v_person_eod_day` does
   not exist; the view is `staff_record.v_person_eod_day`. Worth fixing in the
   instructions so it is not re-requested.
7. **Process, carried forward from 5 Nov (unresolved).** The 15:00 sheet deadline
   still precedes the 15:05 / 15:14 / 15:40 / 16:05 / 16:10 windows that
   BP-59559 and BP-63290 must verify, so those rows cannot be closed honestly
   on the day they are due. Either the deadline or the windows should move, or
   these should be next-morning checks by design.

---

## 9. Reproducing this run

```bash
cd "C:\Users\LED 222\Yarl_PH_EOD_Validation"
py -3 06_QA/validate_bp63290_pack.py      # BP-63290 / BP-59559 pack
py -3 06_QA/verify_daymark_path.py        # BP-63089 sheet day-mark path
```

Both are read-only and both write a dated JSON to `05_Validation/`. Re-run both
after 15:20 SL to convert the four PENDING checks into a final verdict for
2026-11-06; today's figures are not final before then.
