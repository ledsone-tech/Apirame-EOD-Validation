# Phase A — Amazon Team (AH) EOD: architecture and data-source findings

Captured read-only on **2026-12-07**, Asia/Colombo. Every statement is marked
**VERIFIED**, **PROPOSED** or **NOT VERIFIED**. Nothing in this document was
written to any source system.

---

## 0. The screenshot was not supplied — NOT VERIFIED

The task says *"Study the Amazon Team Dashboard shown in the supplied
screenshot"*. **No screenshot arrived with the request.** Everything below was
found by searching the company's own systems instead, and the UI description in
the task was used only as a set of search terms.

That matters in one specific way: the task describes **"a saved-to-database
indicator"**, **"employee and profile selection"** and **"progress
indicators"** — a web-app front end. What was found is a Google Sheet whose
columns carry exactly those fields (`Saved by`, `Last saved`, `Person`,
`person_id`, `Status`). Whether the team types into the sheet directly, or into
a form/web page that writes those columns, **is not established** and the answer
does not change any mapping below. Confirm it before Phase D, because a web form
would be a second place a refresh could be triggered from.

---

## 1. The real Amazon Dashboard source — VERIFIED

| What | Value |
|---|---|
| Source of record | Google Sheet **“EOD Register”**, tab **`Amazon Team`** |
| Spreadsheet id | `13kLuSBpwT9z1SkhX0m99CwwT357vSzNkvQCki-6qNHk` |
| Registered as | `registry.team_eod_source` → `team = 'Amazon'`, title *“Amazon team EOD (new sheet from 4 Dec 2026)”*, `layout = 'task_rows'`, `staff_department = 'Amazon'`, `active = true` |
| Owner | `the Team Lead's Google account` = staff_id **27**, **DWL053**, the AH Team Lead (corroborated by `management_aios.staff_dashboard_records.email`) |
| Added by | `tharsika`, 2026-12-04 15:23 |
| Branch | `Nelliyadi` |
| Our access | **read-only** (Drive reports `canEdit = false` for the account running this pilot) |
| Live size at capture | 292 data rows, 1 tab |

### Its 15 columns, verified on the live tab

```
Date | Person | Task ID | Task type | Task | Accounts / Warehouses |
ASINs / IDs | Remarks / Links | Hours | Other fields | Status |
Added at | Last saved | Saved by | person_id
```

This is the whole dashboard. The task's UI observations map onto it one for
one: *task categories* = `Task type` (`Account Health Related`, `Amazon Mail
Related`, `Listings Detail page and fine tuning related tasks`, `Manage
Orders`, `Manage stores`, `Promotions Work`, `FBA product Choose`, `Youtube
Video`), *task references* = `Task ID` (`AH001`, `AH002`, `AH003`, `ML001`,
`RK001`, `LF001`, `FPC001`, `KR001`, `AAH001`, `YV001`), *accounts* =
`Accounts / Warehouses` (`LEDSone UK`, `LEDSone FR`, `LEDSone IT`, `LEDSone
IE`, `SRM UK`, `DCVoltage UK/IE`, `Homin DE/IT`), *ASINs* = `ASINs / IDs`,
*remarks/links/images* = `Remarks / Links`, *saved-to-database* = `Last saved`
+ `Saved by`.

### A legacy sheet exists and must not be read as current — VERIFIED

`@DAILY EOD REPORT - Amazon Team_2026` (`16cM8-…`), same owner, last modified
2026-11-26, per-day tabs stopping at 25 Nov. `registry.team_eod_source` does
not list it. It carries three fields the new register dropped — **Role**,
**Account** (from a controlled `Lists` tab) and a per-day **leave** note
(`Full day`, `Half day (Morning)`). Keep it as history; never merge its rows.

---

## 2. The authorised read path — VERIFIED

```
AH “EOD Register” sheet, tab “Amazon Team”
        │
        │  server-side loader, job name TEAM_EOD_AMAZON
        ▼
registry.team_eod          one row per task line  (283 rows for Amazon)
registry.team_eod_daily    one row per person per day (counts)
        │                  database: order_management_copy
        ▼
read-only SELECT by this pilot (MCP user mcp_dbhub)
```

* Loader evidence: `registry.sheet_sync_log WHERE sheet = 'TEAM_EOD_AMAZON'` —
  **21 runs**, 2026-11-23 15:07 → 2026-12-06 20:00, every one `status = ok`.
* **Observed** cadence: 16:00 daily from 2026-11-23, plus a second 20:00 run
  from 2026-12-04. This is run history, **not** a documented schedule — the job
  does not run on this PC (whole-disk grep finds no file referencing
  `registry.team_eod`, and no Windows scheduled task carries an EOD/Amazon
  name). **Its owner and its real schedule are NOT VERIFIED**; `added_by` says
  `tharsika`.

### Three facts about this path that change the design

1. **The mirror lags the sheet.** At capture time the sheet held **9 rows for
   2026-12-07** and `registry.team_eod` held **none** — its newest work date is
   2026-12-04. A DB-only reader cannot see today's work until the loader next
   runs. *The pilot therefore reads the sheet live for the open day and uses the
   mirror only to reconcile.*
2. **The mirror drops the account dimension.** `registry.team_eod.account` is
   NULL on **0 of 283** rows populated — i.e. never populated — although
   `Accounts / Warehouses` is filled on nearly every sheet row. `role` and
   `remarks` are likewise empty; the sheet's `Remarks / Links` lands in
   `reference`, and `ASINs / IDs` in `details`. **“Amazon Account /
   Marketplace” is reachable only from the sheet.**
3. **Deleted sheet rows vanish silently.** `rows_loaded` went 288 (2026-12-05
   20:00) → 283 (2026-12-06 16:00). The loader replaces, so five source rows
   disappeared with no record of what they were.

### `Task ID` is not unique — VERIFIED

`AH001` belongs to **both** staff 176 and staff 27 on 2026-12-04. It is a
per-person, per-day, per-category counter. Any join or de-duplication must use
**(work_date, person_id, task_id, line_no)**. A join on `task_id` alone would
merge two employees' work.

---

## 3. Roster and identity mapping — VERIFIED (mapping itself not signed off)

Three independent sources agree on **five** people, and the department label is
`Amazon`:

* `staging_ai.v_staff_directory WHERE department = 'Amazon'` — exactly 5 rows
* `management_aios.staff_dashboard_records` — all 5, `delete_status = false`,
  each with an email and a `staff_code`
* Google Sheet *“Nelliyady Team Registry - PH/AH/FBA Details”*, tab
  **`AH Details`** (owner `a second staff Google account`, modified
  2026-12-07)

| staff_id | Register `Person` | Employee ID | Role in AH | My Work sheet | Board posts (ever / open) |
|---|---|---|---|---|---|
| 27 | staff 27 | DWL053 | **Team Lead**, AH oversight all accounts | OK, layout `UPDATE@A REF@C RIGHT@O` | 86 / 1 |
| 30 | staff 30 | DWL010 | Sub Team Lead — LEDSone FR / IT | OK, layout `V5 ANSWER@A …` | 33 / 3 |
| 37 | staff 37 | DWL069 | Team Member — LEDSone DE / DCVOLTAGE DE | OK, layout `V5 …` | 28 / 2 |
| 164 | staff 164 | DWL 164 | Team Member — Homin GmbH DE | OK, layout `V5 …` | 31 / 2 |
| 176 | staff 176 | DWL 168 | Team Member / FBM+FBA holder — SRM UK, LEDSone UK | OK, layout `V5 …` | 29 / 0 |

* **`registry.team_directory` holds no Amazon row at all** (only Centralized
  PPC, eBay Ads, Google Ads, Inventory Team, Management). It is *not* the AH
  identity bridge — `management_aios.staff_dashboard_records` is, keyed on `id`
  = canonical `staff_id`.
* **AH has no PH team id, and must never be given one.**
  `ph_dashboard.ph_allocation_team` holds exactly 18, 19, 20, 22, 23.
* **The delivery rail already exists and already carries work.** All five hold a
  live `staging_ai.ph_sheet_link` PERSON row with `link_sent_at` set (26–27 Oct
  2026), all five `mywork_sheet_state` rows read `OK` at 10:52 today, and 207
  `person_board_post` rows have been created for them with 8 open now. This is a
  *better* starting position than the eBay pilot, where three of eight had never
  been sent their link.
* **staff 27's My Work sheet uses a different layout** from the other four.
  Delivery verification must not assume one layout.
* `mapping_confirmed` is **false for all five**: the sheet's `person_id` →
  `staff_id` join is already what the mirror itself uses on all 283 rows, so it
  is not this pilot's invention, but **no per-employee written confirmation
  exists**, and a wrong `staff_id` puts one employee's task on another's sheet.

### Employee-ID spelling drift — note before any join on it

`DWL053` / `DWL010` / `DWL069` have no space; `DWL 164` and `DWL 168` do, and
`registry.team_eod` stores them without the space (`DWL164`, `DWL168`). Same
numbers, inconsistent spacing. Join on `staff_id`, never on the employee id
string.

---

## 4. The EOD submission deadline — VERIFIED, and it is not ours

| Key | Value |
|---|---|
| `staging_ai.engine_config.eod_deadline_sl` | **15:00** Asia/Colombo |
| its note | *“MD-064: SL time every My Work sheet item must be updated by”* |
| `eod_deadline_departments` | contains **`Amazon`**, note: *“27 Oct 14:15 SL EOD Bot: Amazon (AH) added on MD instruction — EOD from every individual in PH, AH, website, PPC and automation (MDI-20261027-39)”* |
| `eod_time_task_cutoff` | 15:00 |
| `eod_reminder_sl` | 13:00 |
| `eod_rules_effective_from` | 2026-11-02 |

So the company EOD deadline that **does** reach Amazon is **15:00**, with a
named authority. The task's warning was right in substance: the Team 23 / eBay
**17:50–17:55** reporting cutoff is a different team's value and is **not**
applied here.

**What is still missing:** 15:00 is the deadline for *My Work sheet items*. **No
approved deadline for filing a row in the AH “EOD Register” exists in any
source.** Until one does, lateness against the register is NOT VERIFIED.

---

## 5. Sources that hold no Amazon data — VERIFIED ABSENT

| Source | What it holds instead |
|---|---|
| `registry.team_assigned_tasks` | 15 rows, `team = 'CPPC'` only → **no assignment, deadline or priority source for AH** |
| `ph_dashboard.*` | five PH allocation teams; no Amazon team, no AH task table |
| EOD database (`eod_report`, `daily_eod_log`, `config_departments`) | Website, PH, Multi-channel, Google Ads, SEO, Technical and the five PH teams. No Amazon department |
| `ledsone` warehouse | no task/EOD/account-health tables in any of its 20 schemas |
| Vercel (this account's scope) | one project, `digital-marketing-member-pages`. No AH dashboard app |

Consequence: **Assigned Date, Due Date / Deadline, Completion Timestamp,
Assigned Tasks and Carried-Over Tasks have no authorised source for AH.** They
are written `NOT VERIFIED` in the pilot, not zero and not inferred.

---

## 6. What the register does not record

* **Leave.** `registry.team_eod.is_leave` is `false` on all 283 rows and
  `team_eod_daily.leave_noted` is `false` on every day. Leave comes from
  **`registry.staff_leave`** or it is unknown. On 2026-12-07: staff 30
  (urgent, 0.5 day, APPROVED) and staff 37 (urgent, 1.0 day, APPROVED). The old
  sheet *did* carry a leave column; the new register dropped it.
* **A completion time.** `Added at` is the time the row was *entered*
  (time-of-day only, no date); `Last saved` is the time the row was last
  *written*, and later edits overwrite it — staff 176's 2026-12-04 rows read
  `2026-12-05 20:17`, staff 27's read `2026-12-07 10:09`. **The original filing
  time is unrecoverable**, so on-time/late cannot be judged from this field.
* **Who did the work, as opposed to who typed it.** `Saved by` on staff 176's
  2026-12-04 rows is `the application owner's account` — not staff 176's account. The pilot
  reports this as a fact (`(dx) Saved By Is The Employee`) and draws no
  conclusion from it.
* **`Blocked`.** No AH row has ever carried that status. A zero in the Blocked
  column means *the value has never been used*, which is not the same as
  *nobody was blocked*.

---

## 7. Existing capability reused, and what a green toggle does not prove

Reused unchanged (nothing in them was modified):

| Capability | Where | Used for |
|---|---|---|
| Team profile / registration pattern | `Peries-EOD-Validation-Team-Configurable/config/*_pilot.json` | the shape of `config/ah_pilot.json` |
| Task ID namespace guard | `collector.task_id_namespace` | refuses a `PROPOSED` prefix — why TAB 02 is shut |
| Publisher authorisation | `collector.task_queue.Publisher.authorised`, `collector.publisher_registry` | an identity is not an authorisation |
| Publish identity isolation | `collector.publish_profile` | AH has **no** profile, so no `source_ref` prefix or `owner_bot` exists for it |
| Google credential helper | `automation/google_credentials.py` | the read-only sheet read (OAuth token, `auth/spreadsheets` scope) |
| Read-only access verifier pattern | `06_QA/verify_google_access.py` | the no-write-path discipline this pilot's builder copies |
| Identity bridge precedent | `config/ebay_pilot.json` + `collector.identity_bridge` | a DEPARTMENT team has no PH team id |
| Delivery vs submission vocabulary | `collector.publish_profile` (`SUBMITTED` / `DELIVERED_TO_MY_WORK`) | TAB 02's Sync Status wording |

**Not reused:** no PH or eBay business rule was copied. PH's 09:00 assignment
checkpoint, eBay's 11:30 baseline and the 17:45 publish cutoff are other teams'
approved values and appear nowhere in the AH pilot.

**A green toggle is not a verified completion.** `Status = Done` in the register
is an employee's own claim, typed by whoever held the sheet. It is reported as
*Claimed Completed*. *Verified Completed* stays NOT VERIFIED, because (a) no
management-approved AH verification rule exists, (b) 46 of 283 rows carry any
link at all and this pilot opened none of them, and (c) `Saved by` shows at
least one person's rows were typed by another account.

> Email addresses in this document are replaced with role labels: it is committed to a repository, and the distinction the evidence rests on is *which* account, not its address.
