# Read-only pilot test results — Amazon Team (AH), work date 2026-12-07

Captured 2026-12-07 ≈11:00 Asia/Colombo, **four hours before the 15:00 EOD
deadline**, so 2026-12-07 is an *open* day. A second, fully-synced date
(**2026-12-04**) was built alongside it so the tabs also show a closed day.

Every test is one the requirement asked for. Where a case does not exist in the
data, it is reported absent — **no test evidence was invented**.

Totals built: TAB 01 = 36 rows (9 for 12-07, 27 for 12-04) · TAB 02 = 0 task
rows (template) · TAB 03 = 10 rows (5 people × 2 dates).

---

| # | Case | Source record | Expected | Actual | Verdict |
|---|---|---|---|---|---|
| 1 | An employee with multiple tasks | REG rows 2–6, `2026-12-07 / staff 176` | all 5 rows appear on TAB 01 under one employee, and TAB 03 shows 5 register rows | 5 rows on TAB 01; TAB 03 `(dx) Register Rows = 5`, Claimed Completed 3, Pending/In Progress 2 | **PASS** |
| 2 | A completed task | `2026-12-07 / staff 176 / FPC001` — *FBA product Choose*, `Status = Done` | Dashboard Completion Status reads `Done`; Verified Completed stays NOT VERIFIED | reads `Done`; Verification Status = `NOT VERIFIED - no approved AH verification rule exists` | **PASS** |
| 3a | A pending / in-progress task | `2026-12-07 / staff 27 / AH002` — *LEDSone Brand Aprovel … SRM Good Listings*, `Status = In progress` | counted as Pending / In Progress, not as Done | counted in Pending / In Progress (staff 27 2026-12-07: done 2, in progress 2) | **PASS** |
| 3b | A **blocked** task | — | a blocked row would land in the Blocked column | **CASE DOES NOT EXIST.** The only two `Status` values ever used in AH are `Done` and `In progress` (checked across all 292 live rows). No row has ever read `Blocked`. The Blocked column therefore reads 0 for everyone, which means *the value has never been used* — not *nobody was blocked* | **NOT VERIFIED** (absent, not fabricated) |
| 4 | A task carrying an ASIN | `2026-12-04 / staff 27 / LF001` — *CA Dashbaord Listings Issues - Validation*, `ASINs / IDs = B0CVDV7PNL` | the ASIN is carried through unchanged, and no ASIN is invented where the cell is blank | `B0CVDV7PNL` on TAB 01; 5 of 27 rows on 2026-12-04 carry ASINs (`LF001`, `LF002`, `LF003`, staff 30's `LF001`, staff 176's `LF001`), and **all 9 rows on 2026-12-07 have an empty ASIN cell, left empty** | **PASS** |
| 5 | An EOD row with remarks / evidence | `2026-12-07 / staff 27 / RK002` — *Orders Unshiped Issue DCVoltage - Confirmation Late*, two `drive.google.com` image links | both links land in Evidence / Proof Link; link count 2; Evidence Verified stays NOT VERIFIED | 2 links extracted, `(dx) Evidence Link Count = 2`; Evidence Verified = `NOT VERIFIED - no link was opened by this pilot` | **PASS** |
| 6 | A missing EOD submission | **staff 164 (staff 164)**, 2026-12-07: zero register rows **and no leave record** in `registry.staff_leave` for that date | not `NO` — the 15:00 deadline has not passed, so the day is still open | `NOT VERIFIED - no register row yet; the 15:00 deadline has not passed`; `(dx) Day Closed At Capture Time = NO` | **PASS** (the correct answer is “not yet”, not a fail) |
| 6b | A missing submission that is **explained** | **staff 37 (staff 37)**: zero rows on 2026-12-07 *and* on 2026-12-04; `registry.staff_leave` shows urgent leave 1.0 day APPROVED for 12-07 and nopay leave 1.0 day APPROVED for 12-01→12-04 | not treated as a failure to submit | `NOT VERIFIED - no register row; approved full-day leave`; Reviewer Notes carries `approved urgent leave 1.0 day (APPROVED)` | **PASS** |
| 6c | A **half-day** leave | **staff 30 (staff 30)**, 2026-12-07: urgent leave **0.5** day APPROVED, zero register rows so far | half-day leave does not excuse the day, so the verdict must stay open rather than be written off | `NOT VERIFIED - no register row yet; the 15:00 deadline has not passed`, with the 0.5-day leave recorded in Reviewer Notes | **PASS** |
| 7 | A carry-over task | — | a task carried from an earlier day is distinguished from one newly assigned | **CANNOT BE ANSWERED, and is reported as such.** There is no AH assignment source (`registry.team_assigned_tasks` holds CPPC only), and the register's `Task ID` is a per-person/per-day/per-category counter — staff 27's `AH001` is *“Account Health Check”* on 12-04 **and** on 12-07, i.e. a daily routine, not one carried task. 8 of the 9 rows on 2026-12-07 reuse an id first seen as early as 2026-11-23. Columns 9, 10 (TAB 01) and 6 (TAB 03) read NOT VERIFIED | **NOT VERIFIED** (blocker B-03) |
| 8 | A Dashboard-vs-mirror mismatch | 2026-12-07: the sheet holds 9 rows; `registry.team_eod` holds **0** for that date (newest mirrored work date is 2026-12-04; last loader run 2026-12-06 20:00) | the mismatch is detected and named, not silently resolved to one side | TAB 03 reconciliation reads `SHEET 4 row(s) / MIRROR 0 row(s) - MIRROR BEHIND: the loader has not read this date` (staff 27) and `SHEET 5 / MIRROR 0 - MIRROR BEHIND` (staff 176); TAB 01 `(dx) In DB Mirror = NO - loader has not read this date yet` on all 9 | **PASS** |
| 8b | Mirror agreement on a closed day | 2026-12-04 | sheet and mirror counts agree | staff 27 8/8, staff 30 11/11, staff 176 8/8 — `counts agree` on all three; staff 37 and staff 164 0/0 | **PASS** |
| 9 | Identity resolution | the register's `person_id` (`staff 27`, `staff 30`, `staff 37`, `staff 164`, `staff 176`) | each resolves to exactly one canonical `staff_id` and one employee id | 5/5 resolved: 27/DWL053, 30/DWL010, 37/DWL069, 164/DWL 164, 176/DWL 168 — agreeing with `staging_ai.v_staff_directory` (department `Amazon`, exactly 5 rows) and `management_aios.staff_dashboard_records`, and with the `staff_id` the mirror already carries on all 283 rows | **PASS** on resolution, **NOT VERIFIED** on sign-off (no per-employee written confirmation — blocker B-02) |
| 10 | Attribution: did the employee file their own row? | `2026-12-04 / staff 176` rows, `Saved by = the application owner's account` (a different account from staff 176's own) | the mismatch is surfaced as a fact, with no conclusion drawn | `(dx) Saved By Is The Employee = NO - saved by the application owner's account`; TAB 03 Reviewer Notes: *“at least one row was saved by a different Google account than this employee's”*. Same pattern on staff 30's 2026-12-04 rows | **PASS** (reported, not judged) |
| 11 | Account / marketplace carried through | `2026-12-07 / staff 176 / AH001`, `Accounts / Warehouses = LEDSone UK, SRM UK, Homin IT, LEDSone FR, LEDSone IT` | the account dimension appears on TAB 01 and is aggregated on TAB 03 | present on TAB 01; TAB 03 column 4 lists the distinct accounts per person+date. **Note: this field is reachable only from the sheet — `registry.team_eod.account` is NULL on all 283 rows** | **PASS**, with the mirror gap recorded |
| 12 | No PASS is issued without an approved rule | every row of TAB 03 | Validation Result never reads PASS | all 10 rows read `NOT VERIFIED - no management-approved AH PASS/FAIL rule exists`; Verified Completed likewise | **PASS** |
| 13 | On-time / late | 2026-12-04, a closed day | a lateness verdict only if the filing time is knowable | `NOT VERIFIED - the register keeps only the latest save, so the original filing time is unrecoverable`. Evidence: staff 176's 12-04 rows carry `Last saved = 2026-12-05 20:17`, staff 27's `2026-12-07 10:09` — both *after* the 12-04 deadline, because later edits overwrote the field. `(dx) Max Added At` (entry time of day) is given instead: 09:59 for staff 27 on 12-07, all at or before 15:00 | **NOT VERIFIED** (blocker B-05) |
| 14 | Nothing was written anywhere | the builder, `automation/build_ah_workbook.py` | no write to Google, no write to any database, no employee sheet touched | the file contains no `update`, `append_row`, `create`, `clear` or `--live`; its only inputs are two local read-only snapshots; every database read in this pilot was a `SELECT` through the read-only MCP | **PASS** |

---

## Not tested, and why

* **Central Task Queue publishing (TAB 02).** Not tested at all: four gates are
  shut (see BLOCKERS B-06…B-09) and publishing needs a separate
  production-write authorisation. No task was created, no Task ID was issued, no
  `fn_task_submit` call was made.
* **My Work delivery read-back.** Not tested, because nothing was published.
  The rail was only *inspected*: all five staff hold a live
  `mywork_sheet_state` row reading `OK` at 10:52 today, with `link_sent_at`
  set, and 207 `person_board_post` rows exist for them historically.
* **Evidence links.** None was opened. 46 of 283 mirrored rows carry a link;
  several are `drive.google.com` files whose access was not checked.
* **The loader itself.** Observed through `registry.sheet_sync_log` only. Its
  code, host, owner and real schedule were not found and are not claimed.

> Email addresses in this document are replaced with role labels: it is committed to a repository, and the distinction the evidence rests on is *which* account, not its address.
