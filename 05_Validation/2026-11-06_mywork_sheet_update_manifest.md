# Apirame My Work sheet — cell-update manifest (06 Nov 2026)

**Status: `SHEET_WRITE_BLOCKED`** — no cell was written. See §4 for why.

**Target sheet:** `My Work - Apirame` (file id `1weK4CXL7Rc…AV-0`), tab `Untitled`, grid `A1:N77`
**Read performed:** 2026-11-06, read-only, via the authorised Drive connector (natural-language read + CSV export)
**Sheet's own last auto-refresh at read time:** `14:16 · 06 Nov` (column B on every task row)
**Evidence re-executed:** 2026-11-06 **14:46–14:53 SL** against `order_management_copy`, SELECT only
**Sanitised:** the sheet's `ph-sheet-feed` / Apps-Script feed key appears in columns B and G of the live sheet and is **deliberately not reproduced** anywhere in this manifest or in any committed artefact.

---

## 1. Row positions as read (column C is the key, not the row number)

The sheet refreshes and reorders itself, so **every row below must be re-located by its
exact column-C value at write time.** Row numbers are recorded only as they stood at the
14:16 refresh.

| Column C ref | Row (as at 14:16) | Column D band | Column A now | Column K now |
|---|---|---|---|---|
| `BP-59557` | 27 | AMBER 🟠 URGENT – DUE SOON | `OK` | BP-59557 proof |
| `BP-59559` | 28 | AMBER 🟠 URGENT – DUE SOON | `DONE` | BP-59559 proof |
| `BP-60417` | 29 | BLUE 🔵 COMPLETED | `DONE` | BP-60417 proof |
| `BP-63089` | 30 | BLUE 🔵 COMPLETED | `DONE` | BP-63089 proof |
| `BP-63290` | 31 | LIGHT RED 🔴 URGENT – AFTER RED | `STARTED` | BP-63290 proof |
| `BP-94117` | 35 | LIGHT RED 🔴 URGENT – AFTER RED | `STARTED` | BP-93897-93901 proof |
| `BP-94116` | 42 | 📢 NOTICE | *(empty)* | *(empty)* |
| `BP-72419` | 47 | 📢 NOTICE | *(empty)* | *(empty)* |
| `BP-75540` | 49 | 📢 NOTICE | *(empty)* | *(empty)* |
| `BP-89467` | 50 | 📢 NOTICE | *(empty)* | *(empty)* |
| `BP-94126` | 36 | BLUE 🔵 COMPLETED | *(empty)* — "nothing to do" | *(empty)* |

Vocabulary constraint carried from the sheet's own header (row 2) and honoured below:
**column A accepts `DONE` / `50%` / `STARTED` / `BLOCKED`, plus `OK` / `VALIDATED` /
`CHALLENGE`. `PASS` is not an allowed column-A value**, so every PASS / FAIL / REVIEW
verdict is carried in column J, which is free text.

---

## 2. Cells to change — 7 rows, 16 cells

### 2.1 `BP-59559` (row 28) — refresh a stale count, keep `DONE`

Column A: **leave `DONE`** (no change).
Column K: **leave** `https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/07_Evidence/2026-11-06_proof/BP-59559_eod_jobs_validation.md` (no change).

Column J — **replace**. The existing note says "17 total EOD job runs … pending at 10:19 SL";
re-execution at 14:46 SL counts 23:

```
PASS — 06 Nov 14:46 SL re-check: 23 EOD job runs today, all status OK, 0 execution
failures (14 EOD_LIST_CHECK 05:30-08:49, 6 EOD_ONE_TO_ONE_1430 13:00-13:39, plus
EOD_PREFLIGHT_0805, EOD_RULE_DRIFT_0615, EOD_RULES_ANNOUNCE_0635). All three
Section 11 functions resolve live. L02/L04/L05 remain known Stage-1 audit gaps
(BP-63290 says do not escalate). Job-level PASS only. NOTE: person_board_post
post_id 59559 still has closed_at = NULL, so this task is open in the database
despite BP-94126 having been closed as "superseded"; see BP-94116 note.
```

### 2.2 `BP-63089` (row 30) — add the render proof, keep `DONE`

Column A: **leave `DONE`**. Column K: **leave** the BP-63089 proof URL.

Column J — **replace** (adds the Sheet-render evidence the earlier note lacked):

```
PASS — 05 Nov sheet/day-mark/score path: 5/5 records reconciled. 06 Nov notices:
BP-93898-93901 4 PASS; BP-93897 (staff 136) REVIEW: notice/deadline 41 items vs live
daily/day-view 42, caused by system-created lead-approval TASK BP-94124 at 12:02,
after the 11:51 snapshot. Updated, proof and score agree; team BP-93902 PASS.
ADDED 06 Nov 14:53 SL: the Day-Mark-Notice-to-Sheet leg is now positively evidenced -
staging_ai.person_sheet_position shows all 11 day-mark notices rendered on the correct
member sheet with row positions (BP-72630-72634 on 05 Nov; BP-93897-93902 on 06 Nov).
Caveat: that is the writer's own record, not a Google Sheets read-back, and
first_shown_at is a sync-run instant (BP-93900's stamp precedes its created_at).
```

### 2.3 `BP-63290` (row 31) — stays `STARTED`; mandatory checks still pending

Column A: **leave `STARTED`** — **must not become `DONE`.** At 14:53 SL the 15:05
deadline had not passed, so checks 3 and 4 cannot be completed.
Column K: **leave** the BP-63290 proof URL.

Column J — **replace**:

```
PARTIAL - STILL STARTED. 06 Nov 14:53 SL read-only re-run of all four pack queries:
check 1 PASS (fn_job_leave_mirror, fn_eod_subteam_check, fn_eod_list_check all resolve);
check 2 PASS (23 EOD runs today, all OK, 0 failures); check 3 RUNS BUT PROVISIONAL
(5/5 pilot rows, all MISSING, but lead_told_at and sheet_post_id are NULL because
14:53 is before the 15:05 deadline the pack specifies); check 4 PARTIAL (LIST:136
returns L01 PASS, L02 FAIL 94, L03 PASS, L04 FAIL 2, L05 FAIL 9 - the known gaps -
while SUBTEAM:136 returns 0 rows because EOD_SUBTEAM_CHECK_1514 has not run).
eod_task_alignment_daily also has no 06 Nov row yet (EOD_ALIGN_SNAPSHOT_1510 due 15:16);
that absence is a timing effect, not a defect. Checks 3-4 are only completable after
15:20 SL. Not an employee-work completion.
```

### 2.4 `BP-94117` (row 35) — record Team PASS + 4 PASS + 1 REVIEW, correct the render line

Column A: **leave `STARTED`** (see the write gate in §3).
Column K: **leave** `…/07_Evidence/2026-11-06_proof/BP-93897-93901_individual_daymark_notices.md`.

Column J — **replace**:

```
06 Nov 14:53 SL - TEAM PASS, 4 INDIVIDUAL PASS, 1 REVIEW. Team BP-93902 PASS: 5 members,
avg 0.00/10 recomputed from person_eod_daily, 10/10 team checks. BP-93898 (122, 21 items),
BP-93899 (85, 26), BP-93900 (325, 6), BP-93901 (356, 16): PASS - notice text, person_eod_daily
and eod_deadline_result agree on all three counts for each. BP-93897 (136): REVIEW - notice
and deadline say 41 items, person_eod_daily says 42; cause is system-created LEAD_REVIEW_MIRROR
task BP-94124 (source_ref LEADREV:94123, owner_bot Prime) created 12:02:21, after the 11:51:24
snapshot. Not counted as an employee completion. Updated/proof/score agree (0/0/0.0) either way.
CORRECTION to the earlier note: the rendered NOTICE rows ARE now independently evidenced -
person_sheet_position confirms 11/11 day-mark notices rendered with row positions - though
still from the writer's record, not a Sheets read-back. Denominator policy question stands
with EOD Bot / Suman: does a post-snapshot LEAD_REVIEW_MIRROR task enter the countable base?
Until answered, BP-93897 stays REVIEW and is not promoted to PASS.
```

### 2.5 `BP-94116` (row 42) — acknowledge as read, and state the missing mapping

Column A: **set to** `OK`
*(`OK` is the sheet's acknowledgement token; the row is a NOTICE whose status reads
"👀 please read". It is **not** marked DONE, because BP-94116 is informational.)*

Column J — **set to**:

```
READ AND ACKNOWLEDGED 06 Nov 14:53 SL - with one claim NOT VERIFIED. Confirmed live:
apirame_ro exists, rolcanlogin true, rolsuper false, SELECT on all 11 BP-75540 evidence
tables and the 7 optional objects, and INSERT/UPDATE/DELETE false on every one, with no
group-role inheritance. The live grant set is in fact 36 objects, so "11" is BP-75540's
clone list, not the privilege record. NOT VERIFIED: "Task-to-tool + RO queries live" is
only half true. The read-only queries exist and were executed (BP-63290 checks 1-4).
A task-to-tool mapping does NOT exist - BP-94116 carries none inline and links none,
BP-75540 is a table list, BP-72419 is validation instructions, and nothing in the three
reference resources supplies one. capability_system has no task-type column (7 systems
only); routine_task_catalog holds 1 pilot-team row with platform and current_system both
NULL and is not granted to apirame_ro. Recorded NOT FOUND. Also noted: 3 of the 11 tables
(listing_publish_result, ph_action_lifecycle_v1, ph_action_evidence_v1) hold 0 rows, and
apirame_ro has no SELECT on person_board_event, v_mywork_day_record, ph_holder_staff_map
or ph_sheet_link, so the updated and done-with-proof counts cannot be re-derived from
source. Configurator NOT_LINKED confirmed and left out of scope. This acknowledgement
does not claim any mapping was supplied or any integration is complete.
```

Column K — **set to**:
`https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/05_Validation/Yarl_PH_EOD_Support_Evidence_Audit_2026-11-06.md`

### 2.6 `BP-72419` (row 47) and `BP-89467` (row 50) — close; requirement genuinely met

Both notices state their own closure condition as **"DONE when guide used"**. The guide
was used for today's marks, so the condition is satisfied in substance.

Column A: **set both to** `DONE`

Column J — `BP-72419` **set to**:

```
DONE - guide used. Followed for today's marks: OK on BP-59557; PASS + one-line proof with
GitHub URL on BP-63089, BP-59559, BP-60417; BP-63290 held at STARTED because its own
checks 3-4 are not yet completable (15:05 / 15:20 SL gates). Verdicts carried in column J
because PASS is not an allowed column-A value. QA re-verified live 06 Nov 14:53 SL.
```

Column J — `BP-89467` **set to**:

```
DONE - guide used, marks typed on THIS My Work sheet only. No other employee's sheet was
written or read beyond the read-only checks the day-mark validation requires. OK on
BP-59557; PASS + proof on BP-63089 / BP-59559 / BP-60417; BP-63290 remains STARTED pending
its 15:05 and 15:20 SL checks. QA re-verified live 06 Nov 14:53 SL.
```

Column K — **set both to**:
`https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/05_Validation/Yarl_PH_EOD_Support_Evidence_Audit_2026-11-06.md`

### 2.7 `BP-75540` (row 49) — close on the notice's own alternative; clone NOT performed

BP-75540's closure condition is *"DONE when cloned, **or** note Main PG SELECT live —
clone optional."* The second branch applies.

Column A: **set to** `DONE`

Column J — **set to**:

```
DONE on the notice's own alternative - Main PG SELECT is live, clone optional and NOT
PERFORMED. No clone was made and none is claimed. Verified live 06 Nov 14:46 SL: SELECT
true and INSERT/UPDATE/DELETE false for apirame_ro on all 11 listed tables and the 7
optional objects; role has no group memberships. Three of the 11 are empty
(listing_publish_result, ph_action_lifecycle_v1, ph_action_evidence_v1), so cloning them
would copy empty tables. BLOCKER: step 1 of the HOW ("connect as apirame_ro") has never
been executed by anyone - the apirame_ro password has not been handed over (blocker B-12,
owner WA / Rajiv). Today's verification ran as the operator-supplied read-only MCP role,
and the earlier day-mark validation ran as postgres. Grants are proven; the login is not.
Also flagged: the 11 tables alone cannot re-derive the employee update counts, because
apirame_ro lacks SELECT on person_board_event, v_mywork_day_record, ph_holder_staff_map
and ph_sheet_link. Configurator deliberately not investigated (NOT_LINKED, out of scope).
```

Column K — **set to**:
`https://github.com/ledsone-tech/Apirame-EOD-Validation/blob/main/05_Validation/Yarl_PH_EOD_Support_Evidence_Audit_2026-11-06.md`

---

## 3. Rows deliberately left alone

| Row | Ref | Why no write |
|---|---|---|
| 27 | `BP-59557` | `A = OK` already applied and correct (reader returned `ACCEPTED`). Nothing to add. |
| 29 | `BP-60417` | `A = DONE`, J carries the correct PASS, K resolves. Reader returned `CLOSED_WITH_PROOF`. |
| 36 | `BP-94126` | Closed by the bot at 12:46:44 on a premise that does not hold. **Reopening is the EOD Bot's call, not QA's** — raised in §5, not written here. |
| all others | — | Not in scope of this instruction. No unrelated cell is touched. |

### The two live write gates (unchanged, and they matter)

`BP-94117` and `BP-59559` both sit behind a reader rule that silently discards a status
write: the reader returns `NEEDS_VALIDATION` — *"not applied: validate the task first
(OK in A, or a lead VALIDATE)"*. `BP-63290` returns `MYWORK_PROBLEM_CARD_MISSING` —
*"write PROBLEM, VALIDATION and HOW on your problem-card row first"*.

So **even a successful cell write on those rows may not be applied as a task status.**
Column A values for them are therefore left as they stand; only column J is refreshed.
Clearing those gates is an EOD Bot / lead action.

---

## 4. Why `SHEET_WRITE_BLOCKED`

This session has **no Google Sheets write capability**. Specifically:

| Tool available | What it can do | Can it write a cell? |
|---|---|---|
| `Google_Drive__read_file_content` | Read the sheet as text | No — read only |
| `Google_Drive__download_file_content` | Export the grid (CSV used here) | No — read only |
| `Google_Drive__update_file` | File **metadata** only: title, parent, starred, lock | **No** |
| `Google_Docs__update_doc` | `documents.batchUpdate` — Google **Docs** only | **No** — not Sheets |
| `Google_Drive__create_file` | Create a *new* file | No — cannot edit this sheet's cells |

There is no `spreadsheets.values.update`, `values.batchUpdate` or equivalent in this
session's toolset, and a targeted search for one returned nothing. Rewriting the whole
file through `create_file` / `update_file` was **rejected as unsafe**: it would not be a
cell-level edit, and it risks destroying the live feed formulas and every unrelated cell —
the opposite of the instruction to preserve unrelated cells.

**No cell was written. No write is claimed. No read-back is reported, because there is
nothing to read back.** The manifest above is exact and ready for whoever holds Sheets
write access.

---

## 5. Hand-off — items only EOD Bot / Suman can resolve

1. **Denominator policy (blocks BP-93897 → PASS).** Does a `LEAD_REVIEW_MIRROR` task
   created *after* the day-mark snapshot enter the countable item base? BP-94124 was
   created 12:02:21 against an 11:51:24 snapshot. Until answered, BP-93897 stays REVIEW.
2. **BP-94126 was closed on a false premise.** Its `close_note` says *"BP-59559 already
   DONE PASS (Apirame QA)"*, but `person_board_post.post_id = 59559` still has
   `closed_at = NULL` (re-confirmed 14:46 SL). The only notice chasing BP-59559 is now
   retired. Reopen BP-94126, or accept BP-59559's published evidence and clear the
   `NEEDS_VALIDATION` gate.
3. **Clear the `NEEDS_VALIDATION` gate** on BP-59559 and BP-94117 so a status can apply.
4. **Deliver the `apirame_ro` credential** (B-12, WA / Rajiv) — BP-75540 step 1 is
   otherwise unexecutable.
5. **Grant SELECT** on `person_board_event`, `v_mywork_day_record`, `ph_holder_staff_map`,
   `ph_sheet_link` and `person_sheet_position`, or accept that Apirame's verification is a
   consistency check rather than an independent audit.
6. **Supply the task-to-tool mapping**, or withdraw the BP-94116 claim that it is live.
7. **Column-A vocabulary conflict:** notices instruct `PASS`/`FAIL` in column A, but the
   sheet's vocabulary is `DONE`/`50%`/`STARTED`/`BLOCKED`/`OK`/`VALIDATED`/`CHALLENGE`.
   Confirm that verdicts belong in column J.

---

## 6. Compliance

- Read-only throughout. Production database **SELECT only**; no write, no DDL, no
  permission change, no job triggered.
- **No cell written on any sheet**, this one or anyone else's. No other employee's sheet
  was opened.
- No code fix and no production configuration change.
- No fabricated PASS: BP-93897 is held at REVIEW, BP-63290 at STARTED, and the BP-94116
  mapping claim is recorded NOT FOUND.
- System-generated tasks are not counted as employee completions — BP-94124 is named
  explicitly as system-created and excluded.
- No credential, DSN, feed key or private employee sheet URL appears in this manifest.
