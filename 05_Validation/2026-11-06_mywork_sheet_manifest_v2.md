# Apirame My Work sheet — manifest v2 (delta) · 06 Nov 2026, 15:11 SL

**Status: `SHEET_WRITE_BLOCKED`** — this session still has no Sheets cell-write capability.
No cell was written by me. No write is claimed. No read-back of my own write is reported.

**Sheet:** `My Work - Apirame` (`1weK4CXL7Rc…AV-0`), tab `Untitled`, grid `A1:N77`
**Re-read:** 2026-11-06 after 15:05 SL, read-only (Drive CSV export of the full grid)
**Sheet's own last auto-refresh shown in column B:** `14:16 · 06 Nov`
**Evidence:** `07_Evidence/2026-11-06_proof/BP-63290_afternoon_jobs_validation.md` (15:11:07 SL snapshot)
**Sanitised:** the sheet's feed key appears in its own columns B and G and is not reproduced here.

---

## 1. What a third party already applied — verified by re-read

Most of manifest v1 **has been applied** to the sheet by someone with write access.
Confirmed present on re-read:

| Column C | Row* | Col A now | Col J | Col K | v1 outcome |
|---|---|---|---|---|---|
| `BP-59557` | 27 | `OK` | correct | proof | unchanged, correct |
| `BP-59559` | 28 | `DONE` | **applied but now stale** | proof | **needs §2.1** |
| `BP-60417` | 29 | `DONE` | correct | proof | unchanged, correct |
| `BP-63089` | 30 | `DONE` | v1 §2.2 **not applied** | proof | optional §2.4 |
| `BP-63290` | 31 | `STARTED` | applied | proof | optional §2.5 |
| `BP-94117` | 35 | `STARTED` | **applied but one line now wrong** | proof | **needs §2.2** |
| `BP-94116` | 42 | **`DONE`** | applied | proof | ✅ complete |
| `BP-72419` | 47 | **`STARTED`** | applied | proof | ✅ acceptable |
| `BP-75540` | 49 | **empty** ⚠️ | applied | proof | **needs §2.3** |
| `BP-89467` | 50 | **`STARTED`** | applied | proof | ✅ acceptable |

\* Row numbers as at the 14:16 refresh. **Locate every row by its exact column-C value**,
not by row number — the sheet reorders itself, and BP-59559 closing at 15:05 will move it
from the AMBER band to BLUE 🔵 COMPLETED at the next refresh.

**Database-side confirmation is partial.** `person_board_event` holds a new
`CLOSED_WITH_PROOF` for `BP-59559` at **15:05:25**, and `person_board_post.post_id = 59559`
now has `closed_at = 2026-11-06 15:05:25`. The A-column changes on BP-94116, BP-72419 and
BP-89467 carry **no event yet** — the poller writes an event only when it next sees column
A change (~31-min cadence), so they are typed on the sheet but not yet applied bot-side.
That is expected lag, not a failure.

**Column A on BP-72419 / BP-89467 was applied as `STARTED` rather than the `DONE` v1
proposed. That is the more defensible choice and should be left alone** — both notices
explicitly name BP-63290, which is not closable today (§3).

---

## 2. Cells still to change — 3 required, 2 optional

### 2.1 `BP-59559` — column J is now factually wrong (REQUIRED)

Column A: **leave `DONE`.** Column K: **leave** the BP-59559 proof URL.

The applied note ends: *"bot-side closed_at remains NULL / NEEDS_VALIDATION per database
report; EOD Bot to reconcile, despite Sheet A=DONE."* That was true at 14:46. It is
**false as of 15:05:25** — the task is closed with proof. It also contains a stray
`23 EOD% runs` typo.

Column J — **replace with**:

```
PASS - CLOSED 06 Nov 15:05:25 SL. Revalidated at 15:11:07 SL: 23 EOD job runs today,
23 OK, 0 non-OK, 0 error strings (14 EOD_LIST_CHECK 05:30-08:49; 6 EOD_ONE_TO_ONE_1430
13:00-13:39; EOD_PREFLIGHT_0805, EOD_RULE_DRIFT_0615, EOD_RULES_ANNOUNCE_0635). All three
Section 11 functions resolve live. Known Stage-1 gaps L02=94 / L04=2 / L05=9 remain and
are excluded per BP-63290. RESOLVED: the earlier "closed_at NULL / NEEDS_VALIDATION" note
is superseded - person_board_post 59559 now has closed_at = 2026-11-06 15:05:25 and
person_board_event shows CLOSED_WITH_PROOF at the same instant, the EOD Port having
reconciled after Sheet A=DONE (apply lag). No EOD Bot action outstanding on this row.
Afternoon deadline/subteam/score jobs were still NOT DUE at the snapshot - see BP-63290.
```

### 2.2 `BP-94117` — the render line is now disproved (REQUIRED)

Column A: **leave `STARTED`** — the row is behind `NEEDS_VALIDATION` (13:03:02) and the
gate must not be bypassed. Column K: **leave** the BP-93897-93901 proof URL.

The applied note says *"rendered Sheet NOTICE row still not independently seen."*
`staging_ai.person_sheet_position` disproves that.

Column J — **replace with**:

```
QA 06 Nov 15:11 SL - TEAM PASS, 4 INDIVIDUAL PASS, 1 REVIEW. BP-93902 team notice PASS:
5 members, avg recomputed 0.00/10 from person_eod_daily, 10/10 team checks. BP-93898 (122,
21), BP-93899 (85, 26), BP-93900 (325, 6), BP-93901 (356, 16) PASS - notice text,
person_eod_daily, eod_deadline_result and v_person_eod_day all agree per member.
BP-93897 (136) REVIEW: notice and eod_deadline_result say 41, person_eod_daily and
v_person_eod_day say 42. Cause is system-generated LEAD_REVIEW_MIRROR task BP-94124
(source_ref LEADREV:94123, owner_bot Prime) created 12:02:21, 10m57s after the 11:51:24
snapshot. Not counted as an employee completion. updated/proof/score agree (0/0/0.0) on
every source, so no employee figure is wrong - only the countable denominator differs.
CORRECTION: the rendered NOTICE rows ARE now independently evidenced -
staging_ai.person_sheet_position shows all 11 day-mark notices on the correct member sheet
with row positions (BP-72630-72634 05 Nov; BP-93897-93902 06 Nov). Still the writer's own
record, not a Google Sheets read-back. Searched person_board_post from 12:02 onward: NO
policy ruling exists on counting post-snapshot lead-approval mirrors, so BP-93897 stays
REVIEW and is not promoted. Cannot close: unresolved REVIEW plus NEEDS_VALIDATION gate.
Do not claim all five PASS.
```

### 2.3 `BP-75540` — column A is empty (REQUIRED)

J and K were applied correctly; only the status is missing.

Column A: **set to** `DONE`
*(BP-75540's own closure condition is "DONE when cloned, **or** note Main PG SELECT live —
clone optional." The second branch is satisfied and recorded in J. If a lead prefers the
row stay visible, `BLOCKED` is the alternative — but then J must keep stating the clone is
optional and was not performed.)*

Columns J and K: **leave exactly as applied** — they already say
*"NO clone performed and no destination DB approved. Do not mark clone as completed."*
**Do not overwrite that.**

### 2.4 `BP-63089` — add the render proof (OPTIONAL)

Column A `DONE` and column K are correct; the row is already closed
(`closed_at = 11:30:01`). Appending one sentence to column J would complete the record:

```
ADDED 06 Nov 15:11 SL: the Day-Mark-Notice-to-Sheet leg is positively evidenced -
person_sheet_position shows all 11 notices rendered with row positions. Caveat: writer's
own record, not a Sheets read-back; first_shown_at is a sync-run instant (BP-93900's stamp
precedes its created_at).
```

### 2.5 `BP-63290` — refresh the timing line (OPTIONAL, but keep `STARTED`)

Column A: **must remain `STARTED`.** Checks 3 and 4 had not run at 15:11:07.
The applied J is substantively right; only the timing detail has sharpened:

```
PARTIAL - STILL STARTED at 06 Nov 15:11:07 SL. Checks 1-2 PASS: all three Section 11
functions resolve; 23 EOD runs today, 23 OK, 0 errors. Check 3 PENDING:
EOD_SHEET_DEADLINE_1505 has ZERO runs today, next_run_at 15:15:29 - the five
eod_deadline_result rows carry checked_at 11:51:24 (morning pass) with sheet_post_id and
lead_told_at NULL, so they are not the deadline job's output. Check 4 PENDING:
EOD_SUBTEAM_CHECK_1514 has ZERO runs today, next_run_at 15:16:44, SUBTEAM:136 returns 0
rows; LIST:136 still shows the morning L01 PASS, L02 FAIL 94, L03 PASS, L04 FAIL 2,
L05 FAIL 9 - the pre-declared Stage-1 gaps, not new errors. EOD_ALIGN_SNAPSHOT_1510
(15:16:01), EOD_SCORE_1540 (15:46:01) and EOD_SCORE_CHECK_1610 (16:16:57) also unrun.
All NOT DUE, not failures. Completable only after 16:30 SL. MYWORK_PROBLEM_CARD_MISSING
gate still reported. Not an employee-work completion.
```

---

## 3. Rows that must NOT be closed today

| Ref | Why |
|---|---|
| `BP-63290` | Checks 3 and 4 have not run. Only closable after the 15:15 / 15:16 jobs, realistically after 16:30 SL. |
| `BP-94117` | Contains an unresolved REVIEW (BP-93897) **and** sits behind `NEEDS_VALIDATION`. Its acceptance criteria do not permit closure with a documented exception while the denominator policy is undecided. |
| `BP-72419`, `BP-89467` | Literal condition met, but both name BP-63290 explicitly. Keep `STARTED`. |
| `BP-94126` | Closed 12:46:44. **No longer needs reopening** — BP-59559 closed at 15:05:25, so its premise is now satisfied. Earlier escalation withdrawn. |

---

## 4. Why `SHEET_WRITE_BLOCKED` still applies

Unchanged from v1 and re-checked this session: `Google_Drive__update_file` changes file
**metadata** only (title, parent, starred, lock); `Google_Docs__update_doc` is Google
**Docs** `batchUpdate`, which does not reach Sheets; `create_file` can only make a *new*
file. A fresh targeted search for a Sheets `values.update` / `values.batchUpdate`
equivalent returned **no matching tool**. Rewriting the file wholesale was rejected again:
it is not a cell edit and would destroy the live feed formulas and every unrelated cell.

---

## 5. Blockers for Suman / EOD Bot

1. **Denominator policy — the one blocker on BP-93897 and therefore BP-94117.** Does a
   `LEAD_REVIEW_MIRROR` task created after the day-mark snapshot enter the countable base?
   No ruling exists in any notice from 12:02 onward.
2. **Clear `NEEDS_VALIDATION` on BP-94117** (set 13:03:02) so a status can apply.
3. **Clear `MYWORK_PROBLEM_CARD_MISSING` on BP-63290**, or confirm the problem-card row
   must be filled first.
4. **`ORGANIC_TASKS` is failing 26 times today**, 07:30→15:01, every run `ERROR`:
   *"GOV-028: task BOT-20261102-ORGANIC-UK-06 cannot be closed — team lead approval is
   PENDING, needs APPROVED or CHANGED with a reason and direction from Muguntha (24)."*
   Outside the EOD pilot and affecting no figure here, but it is the **only** non-OK job
   in the whole scheduler today. Needs Muguntha (24)'s approval.
5. **`EOD_DAY_MARK_1510` and `EOD_SCORE_1540` are `PERMIT_CLOSED`**; `EOD_DAY_MARK_1510`
   has `last_run_at = NULL` and has never executed. Confirm this is permanent scope
   exclusion rather than a pending enablement.
6. **Deliver the `apirame_ro` credential** (B-12, WA / Rajiv) — BP-75540 step 1 remains
   unexecutable by Apirame.
7. **Grant SELECT** on `person_board_event`, `v_mywork_day_record`, `ph_holder_staff_map`,
   `ph_sheet_link`, `person_sheet_position`.
8. **Supply the task-to-tool mapping or withdraw the BP-94116 claim** (still NOT FOUND).
9. **A Sheets write grant** (or an operator) for the three required cells in §2.

---

## 6. Compliance

- Read-only throughout; production database SELECT only.
- **No job executed, restarted, modified or rescheduled.** Three jobs reported NOT DUE.
- No cell written by this session, on this sheet or any other. No other employee's sheet opened.
- No validation gate bypassed; both live gates reported as still closed.
- No fabricated PASS: BP-93897 REVIEW, BP-63290 STARTED, BP-94117 not closed, task-to-tool NOT FOUND.
- System-generated tasks not counted as employee completions (BP-94124 excluded by name).
- No credential, DSN, feed key or private employee sheet URL reproduced.
