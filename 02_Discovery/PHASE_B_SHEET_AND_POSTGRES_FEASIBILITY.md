# Can the Google Register + PostgreSQL replace Firestore access?

Investigation of 2026-12-07 (afternoon). **Read-only throughout.** Nothing was
written to the EOD Register, to any employee sheet, to any database or to any
scheduler.

**Short answer: for ~93% of the work, yes. For full validation, no** — and the
gap is precisely measured below, not estimated.

---

## 1. Google Sheet access — **PASS**

Opened the supplied workbook and gid: `13kLuSB…`, **gid `1825061518` is the
`Amazon Team` tab** (the only tab). 15 columns, unchanged from the verified set.
**300 data rows** at 13:48 SL (292 at 11:00, so the register is live and moving).
Our account can read it and **cannot edit** it.

### 1.3 / 1.4 — how a Dashboard change reaches the Sheet, and how fast

Employee saves in the app → Firestore (immediate) → the app POSTs that
**person-day block** to a Google Apps Script web app → the script rewrites that
block in the Sheet.

Two mechanical facts, both observed:

* The export is a **per-person-per-day block rewrite, pushed on save** — not an
  append of individual rows. Evidence: all ten of staff 176's 2026-12-04 rows
  carry the *same* `Last saved` value, `2026-12-07 12:37`, including rows first
  entered on 09:22 and 13:59 of 2026-12-04.
* **`Last saved` is therefore a sync time, not a filing time.** It moves for
  every row in the block whenever any row in that block is touched.

Observed delay: **minutes, when a save occurs.** 2026-12-07 rows typed at 11:55
were in the Sheet by 13:48. But the push only happens *on save*, and the browser
uses `mode:"no-cors"` so it cannot read the response — a failed push is
undetectable and is never retried (B-16). A person-day that is never re-saved
keeps whatever the Sheet already had.

### 1.6 — Note and Team Related Tasks: **EXCLUDED, confirmed live**

`eod_tasks/settings_app.sheetSkipTypes = ["Note", "Team Related Tasks"]`.
Across all 300 Sheet rows: **0 rows of either type, ever.**

### 1.7 — do changes, backdated edits and proof links appear correctly? **Yes**

| Thing | Result |
|---|---|
| new records | yes — 2026-12-07 grew 5→8 (staff 176), 1→3 (staff 164) during the investigation |
| changed statuses | yes — **0 status mismatches** between Firestore and the Sheet across every person-day compared |
| **backdated edits** | **yes.** The 2026-12-04 rows added at 11:23 and 11:31 today (`AH002`, `LI001`) *are* in the Sheet, with the whole block stamped `2026-12-07 12:37` |
| **proof images** | **yes — this corrects my earlier finding.** The Apps Script uploads them to Drive and writes `Image 1: https://drive.google.com/file/d/…` into `Remarks / Links`. **9 Sheet rows carry Drive links.** Images are *not* lost downstream |
| leave | **no.** The 15 columns have no leave column |

### 1.8 — is the Sheet alone sufficient? **No, but it is close**

It carries the account/marketplace, ASINs, remarks, links, image links, hours,
status and `Added at`. It is missing: the two filtered task types, leave, task
priority, the stable per-task id, and the Firestore server timestamp.

---

## 2. PostgreSQL access — **PASS**

`ordermanagement.txt` (137 bytes, 5 lines, last modified 2026-11-18) names host,
port, user **`ops_admin`**, database **`order_management_copy`**, a password and
`SSL require`. The password is not recorded in this document or any evidence
file. Connected over TLS, session opened **READ ONLY**.

> **Credential hygiene incident, recorded deliberately.** While inspecting the
> file structure, a masking pattern that expected `key: value` or `key=value`
> failed to mask `Password - value`, and the value was printed to the console.
> **`ops_admin`'s password should be rotated.** It was not written to any file,
> evidence pack, sheet or repository.

### 2.3 — authorised scope: genuinely read-only for this purpose

| Check | Result |
|---|---|
| `current_user` / `session_user` | `ops_admin` / `ops_admin` |
| server | PostgreSQL 18.6 on Ubuntu |
| `rolsuper` / `rolcreatedb` / `rolcreaterole` | **false / false / false** |
| `registry.team_eod` INSERT / UPDATE / DELETE | **false / false / false** |
| `registry.team_eod` SELECT | **true** |

Port **5435 is reachable** — which supersedes an earlier note in this project
that it was not.

### 2.5 / 2.6 — the tables

`registry.team_eod_source` (1 Amazon row): sheet id matches the supplied
register, `tab_name = 'Amazon Team'`, `title = "Amazon team EOD (new sheet from
4 Dec 2026)"`, `layout = task_rows`, `active = true`,
`last_synced_at = 2026-12-06 20:00:03`, `rows_last = 283`,
`added_by = tharsika`.

`registry.sheet_sync_log`, job `TEAM_EOD_AMAZON`: **twice daily, 16:00 and
20:00, every run `status = ok`.** Row counts 285 → 288 → 288 → **283**. The
loader does a **full reload**, so the count tracks the Sheet's then-current
contents — and the 288→283 drop means **five rows were deleted from the Sheet**
between 2026-12-05 20:00 and 2026-12-06 16:00. A deletion is not recoverable
from this table.

`registry.team_eod`, `team = 'Amazon'`: **283 rows**, 2026-11-23 → **2026-12-04**
(nothing for 12-07), `max(loaded_at) = 2026-12-06 20:00`.

### 2.8 / 2.9 — what the mirror actually populates

Of 21 columns, fill rates across the sampled rows:

| Populated always | Sometimes | **Never** |
|---|---|---|
| `task_id`, `task_type`, `status`, `status_raw`, `is_leave`, `line_no`, `hours`, `work_date`, `person_name`, `staff_id`, `employee_id`, `source_tab`, `source_row`, `loaded_at` | `reference` (5/27), `details` (5/27) | **`account`** (0/283), **`remarks`** (0/283) |

Column mapping, established by inspection:

* `reference` ← the Sheet's **`Remarks / Links`** (free text *and* the
  `Image N: https://drive.google.com/…` proof links)
* `details` ← the Sheet's **`ASINs / IDs`**
* `remarks` is an unused column; `account` is **never loaded**

So the account/marketplace dimension is lost at the Sheet→PostgreSQL hop, while
**evidence links do survive** into `reference`.

`is_leave` exists as a column but is **false on every Amazon row** — the Sheet
has no leave column to feed it. Only three people ever appear
(`staff_id` 27, 30, 176); the other two filed nothing in the window.

---

## 3. Three-source comparison

All three read within three minutes of each other:
**A** Firestore 13:50:56 · **B** Register 13:48:00 · **C** PostgreSQL loaded
2026-12-06 20:00. Full per-person-day table:
`03_Data/three_source_comparison_2026-12-07T1351.json`; the generator is
`automation/compare_three_sources.py`.

### Headline numbers, closed dates up to 2026-12-04

| Measure | Value |
|---|---|
| Firestore task rows | **215** |
| Sheet task rows | **199** |
| Lost to the export filter | **16 rows = 7.4%** |
| Status mismatches, A vs B | **0** |
| Rows in the Sheet but not in Firestore | **0** |
| Rows in Firestore missing from the Sheet for any reason *other* than the filter | **0** |

Every filtered row is a `Note` (15, ids `AN00x`) or a `Team Related Tasks` row
(3, ids `TRT00x`). **The Sheet is an exact subset of Firestore — the filter and
nothing else.**

### Where B and C differ — one case, fully explained

| Date / person | A | B | C | Cause |
|---|---|---|---|---|
| 2026-12-04 staff 176 | 10 | 10 | **8** | the two backdated rows reached B at 12:37 today, *after* C's last load at 2026-12-06 20:00 |

Everywhere C has loaded, **B and C agree exactly** — 11-30 through 12-04, every
person. C is a faithful snapshot of B, taken twice a day.

Per the brief's instruction, none of these is called a synchronisation failure:
each is either snapshot freshness or the intentional export filter.

---

## 4. Automation feasibility

| Option | Verdict |
|---|---|
| **A — Google Sheet only** | Workable for the open day and the richest single source downstream of Firestore. Loses the filtered types, leave, priority, stable task id, server timestamp. No way to detect a silently failed export. |
| **B — PostgreSQL only** | **Not acceptable.** Loses everything A loses *plus* `account` (NULL on all 283 rows), and it is up to **17 hours stale** (16:00/20:00 loads). It cannot see today at all. |
| **C — Sheet + PostgreSQL reconciliation** | **Recommended for the approved scope.** The Sheet is authoritative for content, PostgreSQL supplies `staff_id`/`employee_id` and an independent second reading that catches deletions and drift. Needs **no new Firebase credential.** |
| **D — Firestore + Sheet + PostgreSQL** | The only option that is *complete*. Required for the two filtered task types, leave, priority, the stable task id and the server `_updateTime`. |

### Fields unavailable under Option C

| Field | Consequence |
|---|---|
| `Note` and `Team Related Tasks` rows | **7.4% of task rows invisible.** One person lost 5 of 22 rows on a single day |
| leave / leaveType / leaveNote | an absent EOD cannot be distinguished from approved leave using the Sheet alone — `registry.staff_leave` partially covers this |
| task priority | TAB 02's Priority column stays NOT VERIFIED |
| stable per-task `id` | **carry-over stays uncomputable** (B-03) |
| server `_updateTime` | historical-revision detection becomes heuristic: `Last saved` moves for a whole block and is a sync time, so it can flag *that* a block changed but not *what* |
| deleted rows | a full reload erases them with no trace (the 288→283 drop) |

Two gaps that **no** option closes: there is **no EOD submission event** in any
layer, and **no `blocked` status exists** in the source vocabulary.

---

## 5. Recommendation

**Adopt Option C now for a management-approved partial scope, and keep B-13 open
for full validation.**

Option C is implementable today with credentials that already exist and are
already proven read-only. It requires no Firebase service account, no new
secret, and no change to the Firestore project. Its one honest cost is that
every tab built from it must be labelled:

> *excludes the task types `Note` and `Team Related Tasks`; leave is taken from
> `registry.staff_leave`, not from the EOD source; carry-over and submission
> time are NOT VERIFIED.*

### Implementation plan (nothing below has been done)

1. Add a `sheet+postgres` source mode to `automation/run_ah_0900.py`, beside the
   existing Firestore mode. The ACCESS gate becomes satisfiable by the Sheets
   credential plus a read-only PostgreSQL DSN.
2. Keep the PostgreSQL credential in `~/.eod_secrets/ah_omc.json`, **not** in
   `Downloads` and never in the repository. Rotate the current password first.
3. Revision detection without `_updateTime`: hash each person-day block from the
   Sheet, store the hash in `ah_revision_ledger.json`, and report a changed hash
   as a revision. Weaker than the server timestamp, but it catches the
   2026-12-04 case.
4. Reconcile B against C each run and report `SHEET n / MIRROR m` with the cause,
   exactly as the current builder does.
5. Regression tests for the new mode before any schedule change.
6. The **OPERATIONAL** and **DEPLOYMENT** gates stay shut until approved; the
   scheduler is untouched until then.

---

## 6. Is B-13 still required?

**For a partial, labelled scope: no.** Option C needs no Firebase credential.

**For full EOD validation: yes, still required.** Only Firestore carries the two
filtered task types (7.4% of rows), leave, priority, the stable task id and the
server timestamp. B-13 is **downgraded from a blocker to a known limitation** of
the Option C scope — and the choice between "widen `sheetSkipTypes`" and "grant
read-only Firestore access" is the same business decision as B-15.
