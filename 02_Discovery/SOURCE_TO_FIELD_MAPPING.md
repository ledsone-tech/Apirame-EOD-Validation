# Source-to-field mapping — Amazon Team (AH) workbook

Every required column of all three tabs, with the exact source or the exact
reason there is none. Captured 2026-12-07.

Legend: **V** = VERIFIED source · **D** = DERIVED in the pilot, rule unapproved
· **NV** = NOT VERIFIED, no authorised source exists.

Short names used below:
* **REG** = Google Sheet “EOD Register”, tab `Amazon Team` (live read-only)
* **MIR** = `registry.team_eod` / `registry.team_eod_daily` (DB mirror)
* **DIR** = `staging_ai.v_staff_directory` + `management_aios.staff_dashboard_records`
* **LV** = `registry.staff_leave`
* **CFG** = `staging_ai.engine_config`

---

## TAB 01 — DAILY TASK DETAILS

| # | Column | Source | St. | Note |
|---|---|---|---|---|
| 1 | Work Date | REG `Date` | V | |
| 2 | Employee Name | REG `Person` | V | |
| 3 | Employee ID | DIR `staff_code`, joined on staff_id | V | spacing differs between sources; never join on this string |
| 4 | Amazon Account / Marketplace | REG `Accounts / Warehouses` | V | **only in the sheet.** `MIR.account` is NULL on all 283 rows. Blank cell → `NOT VERIFIED - blank in the register` |
| 5 | Dashboard Task ID | REG `Task ID` | V | **not unique.** Composite key in `(dx) Row Key` |
| 6 | Task Category | REG `Task type` | V | |
| 7 | Task Description | REG `Task` | V | |
| 8 | ASIN / Product Reference | REG `ASINs / IDs` | V | blank left blank — never invented. Populated on 63 of 283 mirror rows |
| 9 | Assigned Date | — | **NV** | no AH assignment source. `registry.team_assigned_tasks` holds CPPC only |
| 10 | Due Date / Deadline | — | **NV** | no per-task deadline anywhere for AH |
| 11 | Dashboard Completion Status | REG `Status` | V | vocabulary declared in the evidence pack, not approved |
| 12 | Completion Timestamp | — | **NV** | the register stores no completion time. `Added at` (entry time) is carried in `(dx) Added At`, clearly labelled as not a completion |
| 13 | Remarks / Work Description | REG `Remarks / Links` + `Other fields`, URLs stripped out | V | |
| 14 | Evidence / Proof Link | URLs extracted from the same two fields | V | extraction only; **no link was opened** |
| 15 | Data Source | constant: `AH 'EOD Register' sheet, tab 'Amazon Team' (live read-only)` | V | |
| 16 | Last Synced At | REG `Last saved` | V | the row's own last write. The mirror's own `last_synced_at` is in the evidence pack |
| 17 | Verification Status | — | **NV** | no approved AH verification rule exists, so no row may read anything else |

Appended diagnostics (`(dx)` prefix, after the required 17): Row Key, Staff ID,
Added At (entry time, not completion), Hours Claimed, Evidence Link Count,
Saved By, Saved By Is The Employee, Task ID Reused From An Earlier Date (NOT
carry-over evidence), Source Row, In DB Mirror.

### Carry-over vs newly assigned cannot be answered — and why

The requirement asks TAB 01 to distinguish them. **It cannot be done from the
sources that exist, and the pilot says so rather than approximating it.**

There is no AH assignment source at all, and the obvious fallback — “the same
Task ID appeared earlier, so it was carried over” — is **wrong for this
register**. `Task ID` is a per-person, per-day, per-category counter: staff 27's
`AH001` is *“Account Health Check”* on 2026-12-04 and again on 2026-12-07. That
is a daily routine recorded twice, not one task carried across three days. 8 of
the 9 rows on 2026-12-07 reuse an id first seen as far back as 2026-11-23.

So `(dx) Task ID Reused From An Earlier Date` reports **id reuse only**, says so
in its own header, and column 9/10 of TAB 01 and column 6 of TAB 03 stay
**NOT VERIFIED**. Answering carry-over properly needs either a stable per-task
identity in the register or an assignment record — see BLOCKERS.md B-03.

---

## TAB 02 — CENTRAL TASK QUEUE

Header only. **Zero task rows, by design.** Nothing may be entered or published
until four gates open, and the tab says so in its own note row.

| # | Column | Intended source when open | St. |
|---|---|---|---|
| 1 | Task ID | typed by the lead from the approved AH namespace (`TMP-AH-` is **PROPOSED**) | NV |
| 2 | BP Ref | written back by `fn_task_submit` on a successful publish | NV |
| 3 | Assigned To | dropdown built at run time from the AH roster resolver — **never a committed literal** | NV |
| 4 | Publisher | `~/.eod_secrets/ah_publishers.json` (does not exist) | NV |
| 5 | Task Title | lead | NV |
| 6 | Instructions | lead | NV |
| 7 | Deliverable | lead | NV |
| 8 | Acceptance Criteria | lead | NV |
| 9 | Priority | **no approved AH priority ladder.** The PH P0–P3 ladder is another team's | NV |
| 10 | Assignment Date | lead | NV |
| 11 | Deadline | lead; a *business* deadline must come from a BLOS key, not from code | NV |
| 12 | Current Status | `person_board_post` after publish | NV |
| 13 | Created At | `person_board_post.created_at` | NV |
| 14 | Sync Status | `SUBMITTED` → `DELIVERED_TO_MY_WORK`, read back from `person_sheet_position` | NV |
| 15 | Required Fields / Missing Fields | `collector.queue_validation.REQUIRED` (12 fields) — built from the module, never typed | NV |
| 16 | Objective | lead | NV |
| 17 | Business Value / Expected Benefit | lead | NV |
| 18 | Task Source | constant `AH CENTRAL QUEUE` — the value that keeps queue tasks apart from register-originated ones | NV |

**Duplicate-avoidance rule (design, not yet implemented):** a Central Queue task
is identified by its `TMP-AH-####` id and an `AH-QUEUE-<Task ID>` `source_ref`;
a register row is identified by `(work_date, person_id, task_id, line_no)`. The
two namespaces cannot collide, so a Dashboard-originated task can never be
mistaken for a queue-originated one.

---

## TAB 03 — EOD VALIDATION

One row per roster member per selected work date (5 × 2 = 10 rows).

| # | Column | Source | St. | Note |
|---|---|---|---|---|
| 1 | Work Date | selected | V | |
| 2 | Employee | DIR / REG `Person` | V | |
| 3 | Employee ID | DIR `staff_code` | V | |
| 4 | Amazon Account / Marketplace | distinct REG `Accounts / Warehouses` for that person+date | V | |
| 5 | Assigned Tasks | — | **NV** | no assignment source |
| 6 | Carried-Over Tasks | — | **NV** | no assignment source, and id reuse is not carry-over evidence (see TAB 01 above). `(dx) Task IDs Reused From Earlier Dates` reports reuse only |
| 7 | Claimed Completed | count of REG `Status` in the `done` vocabulary | V | a **claim**, not a verification |
| 8 | Verified Completed | — | **NV** | no approved AH verification rule |
| 9 | Pending / In Progress | count in the `in_progress` vocabulary | V | |
| 10 | Blocked | count in the `blocked` vocabulary | V | always 0: the value has never been used in AH. Not the same as “nobody was blocked” |
| 11 | EOD Submitted | ≥1 REG row → `YES`; none + approved full-day leave → NV with the reason; none + deadline not yet passed → NV with the reason; none + day closed → `NO` | V/D | the submit/no-submit rule itself is **D** — no approved AH rule says a register row *is* an EOD submission |
| 12 | EOD Submitted At | max REG `Last saved` for that person+date | V | it is the **last save**, not the filing time |
| 13 | Submission Deadline | CFG `eod_deadline_sl` = 15:00 Asia/Colombo, MD-064, `eod_deadline_departments` contains `Amazon` | V | company My-Work deadline. **No approved register-filing deadline exists** |
| 14 | On-Time / Late | — | **NV** | the register keeps only the latest save, so the original filing time is unrecoverable. `(dx) Max Added At` and `(dx) All Added At At Or Before Deadline` give the entry-time signal, **D** |
| 15 | EOD Work Description | REG `Task` values joined, 900 chars | V | |
| 16 | ASIN / Task References | distinct REG `Task ID` + any `ASINs / IDs` | V | |
| 17 | Evidence Submitted | count of that person's rows carrying a URL | V | |
| 18 | Evidence Verified | — | **NV** | no link was opened by this pilot |
| 19 | Dashboard vs Task Reconciliation | REG row count vs MIR `team_eod_daily.tasks` | V | `MIRROR BEHIND` when the loader has not read the date |
| 20 | Missing Information | computed from the absent fields above | V | always names the three fields that have no AH source |
| 21 | Validation Result | — | **NV** | no management-approved AH PASS/FAIL rule exists. **No PASS is issued anywhere by this pilot** |
| 22 | Reviewer Notes | facts only: approved leave from LV, a `Saved by` mismatch, and whether the reading was taken before the deadline | V | left for the lead to extend |
| 23 | Last Validated At | the evidence pack's `captured_at` | V | |

---

## Business values that must become BLOS keys before Phase D (D7)

None of these may stay in code, env or a plain config once this runs on a
schedule. They are listed here so the gap is on the record; **this pilot invents
no approval for any of them.**

| Proposed key | Pilot's value | Where it comes from today |
|---|---|---|
| `AH_EOD_REGISTER_FILING_DEADLINE` | **none** | does not exist; 15:00 is the My-Work deadline, not this |
| `AH_EOD_COMPANY_DEADLINE` | `15:00` | read at run time from CFG `eod_deadline_sl` — already external, kept as a key for the record |
| `AH_STATUS_DONE_VALUES` | `done` | declared in the evidence pack's `status_vocabulary`, observed from the source |
| `AH_STATUS_IN_PROGRESS_VALUES` | `in progress, to do, processing, pending` | same |
| `AH_STATUS_BLOCKED_VALUES` | `blocked` | same; never used in AH |
| `AH_TIMEZONE_OFFSET` | `+05:30` | declared in the evidence pack |
| `AH_TASK_ID_PREFIX` | `TMP-AH-` | **PROPOSED** in `config/ah_pilot.json`; refused by `collector.task_id_namespace` while PROPOSED |
| `AH_PASS_FAIL_RULE` | **none** | does not exist; every verdict column stays NOT VERIFIED |
| `AH_PRIORITY_LADDER` | **none** | does not exist; the PH P0–P3 ladder is not AH's |
