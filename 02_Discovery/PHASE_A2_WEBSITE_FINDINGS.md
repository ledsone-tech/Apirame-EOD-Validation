# Phase A2 — the Amazon Team EOD Review System website

Date of this record: **2026-12-07**. Supersedes part of `PHASE_A_FINDINGS.md`:
the Google Sheet *is not* the origin of the Amazon Team's EOD data. It is a
**downstream, deliberately filtered copy** of a Firestore database.

Everything below is marked **VERIFIED** (observed in the application's own
source or read back from its own API), **PROPOSED** (a design suggestion of
this pilot) or **NOT VERIFIED**.

---

## 1. Website architecture and the actual data source — VERIFIED

| Layer | What it actually is |
|---|---|
| URL | `https://amazonaitool6-sketch.github.io/Amazon-Team-EOD-Review-System/` |
| Hosting | **GitHub Pages — static.** One self-contained `index.html`, 477,120 bytes. No server, no backend of its own, no server-side code anywhere. |
| Page title | `EOD - Dashboard` |
| Only external code | Firebase JS SDK 10.12.2 (`app`, `auth`, `firestore`) from `gstatic.com`; SheetJS `xlsx` 0.18.5 from `cdnjs` (used for the page's own Excel export button). |
| **The database** | **Google Firestore, project `<firestore-project, in the git-ignored config>`**, one collection **`eod_tasks`**, 132 documents at capture time. |
| Google Sheet | **not** a source. An *optional, filtered export destination*. |

So the chain is:

```
employee's browser
      │  (Firestore SDK, onSnapshot + setDoc)
      ▼
Firestore  eod_tasks            ← THE SYSTEM OF RECORD
      │  (client-side fetch, POST, mode:"no-cors", fire-and-forget)
      ▼
Google Apps Script web app
      │
      ▼
Google Sheet "EOD Register", tab "Amazon Team"
      │  (loader job TEAM_EOD_AMAZON, off this PC, ~16:00 then ~20:00)
      ▼
registry.team_eod / registry.team_eod_daily       ← what the pilot was reading
```

The pilot built on 2026-12-07 was reading the **fourth** link in that chain.

### Document key shapes — VERIFIED

| Shape | Meaning |
|---|---|
| `<YYYY-MM-DD>_<personId>` | one Amazon employee's whole day, e.g. `2026-12-07_staff 176` |
| `team_<teamId>_<YYYY-MM-DD>_<personId>` | the same for the *other* teams in the app |
| `settings_access`, `settings_logins`, `settings_app`, `settings_task_types`, `settings_teams` | configuration |
| `img_<id>` | a remark image, stored base64 **inside Firestore** |
| `amzcal_<year>`, `bizreport_*`, `brandreport_*` | calendar notes, other reports |

### A day document's fields — VERIFIED

Top level: `date`, `person`, **one array per task type**, `hideCats`,
`sheetPending`, `leave`, `leaveType`, `leaveNote`, `updatedAt`.

A task row inside those arrays:

| Field | Meaning | Reaches the Google Sheet? |
|---|---|---|
| `tid` | the Task ID, e.g. `AH001` | yes |
| **`id`** | **a stable, unique, permanent per-task id** (e.g. `mxcp7h9i5mf`) | **NO** |
| `name` | task description | yes |
| `account` | accounts / marketplaces, comma-joined | yes |
| `asins` | ASIN / product ids | yes |
| `remarks` / `remarksHtml` | work notes and links | yes |
| `imgs[]` | ids of proof images held in Firestore | as images only |
| `cf{}` | custom columns, including **Hours** | yes |
| `status` | `pending` \| `progress` \| `done` | yes, as To do / In progress / Done |
| `at` | entry time `HH:MM`, **client clock** | yes, as `Added at` |
| **`priority`** | **High / Medium / Low** | **NO** |

Document-level `_updateTime` is a **Firestore server timestamp** of the last
write — a real, un-spoofable clock, which the Google Sheet does not carry.

---

## 2. Authentication and authorised read access — VERIFIED

* **Authentication:** Firebase Authentication, email/password
  (`signInWithEmailAndPassword`). The Firebase web `apiKey` is embedded in the
  page; that is normal and is not a secret.
* **Authorisation:** Firestore document `eod_tasks/settings_access`:
  `users[<key>] = {email, role, teams[]}`. The page uses it to decide which
  teams a signed-in user may see.
* **Read path used here:** the Firebase Identity Toolkit REST endpoint to
  obtain an id token, then **`GET`** against the Firestore REST API v1. This is
  the app's own authorised API — no browser automation, no scraping, no
  authentication bypass. The reader is
  `fs_read.py` (session scratchpad): it takes the credential on **stdin**, holds
  the token in memory only, and contains no write, patch, commit or delete call.
* **Credentials were supplied by the requester** in the task brief and are
  **not stored anywhere** in this project. See `BLOCKERS.md` B-13.

### Who can sign in — VERIFIED (`settings_access`, updated 2026-12-07 04:08Z)

| Name | Role | Teams |
|---|---|---|
| Varnan (`varnanv6@…`) | **super** | amazon |
| staff 27 | admin | amazon, inventory, ppcteam |
| Rosan | admin | inventory, ppcteam, amazon |
| staff 30 | admin | amazon |
| staff 164 | admin | amazon |
| staff 176 | admin | amazon |
| two accounts | `removed` | — |

Three findings in that table:

1. **staff 37 has no login at all.** She is on the Amazon roster and has day
   documents, but no `settings_access` entry — so she cannot file her own EOD.
   Her documents are written by somebody else.
2. **Everyone active is `admin` or `super`.** There is no least-privilege
   `user` role in use: five people can read and write every Amazon employee's
   records. This is what explains the attribution anomaly found earlier —
   rows for one employee saved under another account's name.
3. **Rosan has Amazon access but is not on the Amazon roster** of five in
   `staging_ai.v_staff_directory`.

### Two more teams live in the same application — VERIFIED

`settings_teams` holds **Inventory Team** (Manoranjani, Mithusha, Tharshika,
Akalika) and **PPC Team** (Sarujan, Meshika, Akshani, Thushyanthini). Their
EOD data is in the same Firestore collection, and `sheetSkipTeams`
(§5) means **none of it reaches any Google Sheet**.

---

## 3. Actual Amazon Team task records for 2026-12-07 — VERIFIED

Read from Firestore at 12:05 +05:30. Four day documents exist; a fifth person
has none.

### staff 176 — 5 tasks, document last written 04:52:58Z (10:22 SL)

| Task ID | Type | Task | Accounts | Status | Entered | Hours | Priority | Evidence |
|---|---|---|---|---|---|---|---|---|
| FPC001 | FBA product Choose | FBA product Choose | LEDSone UK | **done** | 08:46 | 0:20 | Medium | Google Sheets link |
| ML001 | Amazon Mail Related | Mail Checking | LEDSone UK, SRM UK | **done** | 08:45 | 0:30 | Medium | — |
| AH001 | Account Health Related | Account Health Check | LEDSone UK, SRM UK, Homin IT, LEDSone FR, LEDSone IT | in progress | 08:45 | 0:50 | Medium | — |
| RK001 | Manage Orders | Orders, cancellations, price, stock | LEDSone UK, SRM UK, LEDSone FR, LEDSone IT | **done** | 08:46 | 0:30 | Medium | — |
| YV001 | Youtube Video | New SKill Learning | — | in progress | 10:12 | — | Medium | YouTube link |

### staff 27 — 4 tasks, document last written 05:33:59Z (11:03 SL)

| Task ID | Type | Task | Accounts | Status | Entered | Hours | Priority | Evidence |
|---|---|---|---|---|---|---|---|---|
| RK001 | Manage Orders | Orders, cancellations, price, stock | LEDSone, DCVoltage | **done** | 09:44 | 0:30 | Medium | — |
| RK002 | Manage Orders | Orders Unshiped Issue DCVoltage – Confirmation Late | DCVoltage UK | in progress | 09:48 | 0:10 | Medium | **2 images** |
| AH001 | Account Health Related | Account Health Check | LEDSone IE, DCVoltage IE, LEDSone IT, LEDSone FR | **done** | 09:43 | 0:40 | Medium | — |
| AH002 | Account Health Related | LEDSone Brand Approval for SRM Developers Account… | SRM UK | in progress | 09:59 | 0:30 | Medium | Google Sheets link |

### staff 30 — 0 tasks, **approved half-day leave**

`leave: true`, `leaveType: "half"`, `leaveNote: "Morning Leave"`, document
written 03:15:04Z (08:45 SL). Corroborates `registry.staff_leave` (0.5 day).
**This record exists only in Firestore — the Google Sheet has no leave column.**

### staff 37 — 0 tasks, **leave**

`leave: true`, written **2026-11-23** 04:00Z as part of a multi-day leave span.

### staff 164 — **no document exists** (HTTP 404)

Not a zero and not a leave: nothing has been filed for her at all for
2026-12-07. Reported as **NOT VERIFIED**, not as "no work done".

No ASIN was recorded by anybody on 2026-12-07 — every `asins` field is empty.

---

## 4. EOD submission details and statuses — VERIFIED, with one hard limit

**There is no EOD submission event in this system.** The application has no
submit button, no submission record and no submission timestamp. It autosaves
every keystroke (`setDoc … {merge:true}` on a debounce) and shows
*"Saved to database"*. What exists instead:

| Candidate clock | What it really is | Usable for lateness? |
|---|---|---|
| per-task `at` | `HH:MM` typed-row time, **client clock**, not server-verified | weak evidence of when work was recorded |
| document `_updateTime` | Firestore **server** timestamp of the **last** write | proves the day was touched by then; **not** a filing time |
| `updatedAt` field | the client's own copy of the same | no better than the above |
| sheet `Last saved` | overwritten by later edits | no (pilot B-05) |

So "EOD Submitted YES/NO/at" cannot be read from the source — it can only be
**defined** by management as a rule over these clocks. The pilot's
`NOT VERIFIED` verdicts on `EOD Submitted At`, `On-Time / Late` and
`Submission Deadline` were correct, and this round explains **why** rather than
removing the gap.

Employee-wise position for 2026-12-07 (as evidenced, no PASS issued):

| Employee | Claimed done | In progress | Blocked | Leave | Day record |
|---|---|---|---|---|---|
| staff 176 | 3 | 2 | 0 | — | present, last touched 10:22 SL |
| staff 27 | 2 | 2 | 0 | — | present, last touched 11:03 SL |
| staff 30 | 0 | 0 | 0 | **half day, "Morning Leave"** | present, leave only |
| staff 37 | 0 | 0 | 0 | **leave** | present, leave only |
| staff 164 | — | — | — | none recorded | **absent — NOT VERIFIED** |

`Blocked` is 0 because **the status value does not exist** in this application.
Its vocabulary is exactly `pending` / `progress` / `done`. "Blocked" cannot be
expressed by an employee at all — so a blocked-task count can never be
anything but 0, and the pilot must say so rather than imply nobody was blocked.

---

## 5. Comparison against the Google Sheet and the database — VERIFIED

### 5.1 The sheet is filtered by configuration

`eod_tasks/settings_app`, last changed **2026-12-05 14:46Z by the super user**:

| Setting | Value | Effect |
|---|---|---|
| `sheetSkipTeams` | `["ppcteam","inventory"]` | the other two teams never reach any sheet |
| **`sheetSkipTypes`** | **`["Note","Team Related Tasks"]`** | **two Amazon task types never reach the sheet, for anybody, on any date** |
| `sheetSkipStatus` | `[]` | — |
| `sheetSkipFields` | `[]` | — |
| `sheetUrl`, `sheetKey` | set | the Apps Script endpoint and its shared key (redacted from the evidence pack) |

### 5.2 Proof that the filter is live — VERIFIED

**2026-12-03, staff 27:**

| Source | Rows |
|---|---|
| Firestore | **10** — AH001-004, LF001-002, ML001-003, **`TRT001` "Team Related Tasks"** |
| Google Sheet | **9** — the `TRT001` row is absent |

And across the whole 292-row sheet history, there is **not one** row of type
`Note` or `Team Related Tasks`. The filter has always been in force.

### 5.3 Where they do agree — VERIFIED

For a **closed** day and the **unfiltered** types, all three layers match exactly:

| 2026-12-04 | Firestore | Google Sheet | `registry.team_eod_daily` |
|---|---|---|---|
| staff 176 | 8 | 8 | 8 |
| staff 27 | 8 | 8 | 8 |
| staff 30 | 11 | 11 | 11 |

2026-12-07 so far: Firestore 9 task rows (5 + 4), sheet 9 — **in step**, and the
database mirror still holds **nothing** for the date.

### 5.4 Everything the downstream copies lose — VERIFIED

| Lost | Lost at which hop | Why it matters |
|---|---|---|
| task types `Note`, `Team Related Tasks` | sheet export filter | under-reports work; staff 27's team tasks are invisible |
| the other two teams entirely | sheet export filter | Inventory and PPC EOD data reaches no PH system |
| **leave, leaveType, leaveNote** | the sheet has no column | the pilot had to go to `registry.staff_leave` for what the source already knew |
| **`priority`** | not exported | TAB 02 wants Priority; the source has it per task |
| **the stable task `id`** | not exported | **this is the carry-over key** (§7.2) |
| future-dated rows (`sheetPending`) | sent as empty | planned work is invisible downstream |
| proof images | sent as base64 payloads | fragile, and a silent failure is undetectable |
| server `_updateTime` | not exported | the only trustworthy clock is dropped |
| **delivery success itself** | `mode:"no-cors"` | the website **cannot read the Apps Script response**, so a failed append is never detected, never logged and never retried |

### 5.5 Synchronisation delays — VERIFIED

| Hop | Delay observed |
|---|---|
| browser → Firestore | immediate (same-document autosave) |
| Firestore → Google Sheet | seconds, **when it works** — but unverifiable by design (5.4) |
| Google Sheet → `registry.team_eod` | **hours.** Loader last ran 2026-12-06 20:00; nothing for 2026-12-07 |

---

## 6. Proposed three-tab workbook mapping — PROPOSED

Switching the pilot's input from the sheet to Firestore closes five of the
existing `NOT VERIFIED` columns and leaves the rest honestly open.

### TAB 01 — Daily Task Details (17 required columns)

| Column | New source | Change |
|---|---|---|
| Work Date | day doc `date` | — |
| Employee Name / Employee ID | `person` → `settings_access.name` → `v_staff_directory` | unchanged |
| Amazon Account / Marketplace | task `account` | now from the **source**, not a lossy mirror |
| Dashboard Task ID | task `tid` | unchanged, still **not unique** |
| Task Category | category key → `settings_task_types` code + name | **now includes the two filtered types** |
| Task Description | task `name` | — |
| ASIN / Product Reference | task `asins` | — |
| Assigned Date | — | still **NOT VERIFIED** — no assignment source |
| Due Date / Deadline | — | still **NOT VERIFIED** |
| Dashboard Completion Status | task `status` | **vocabulary is now authoritative**: pending/progress/done, and *blocked does not exist* |
| Completion Timestamp | task `at` + doc `_updateTime` | **NEW** — `at` is the entry time, `_updateTime` the server clock |
| Remarks / Work Description | task `remarks` | — |
| Evidence / Proof Link | URLs in `remarks` **+ `imgs[]` count** | **NEW** — image proofs were previously invisible |
| Data Source | `FIRESTORE eod_tasks/<doc>` | **changed** |
| Last Synced At | capture time | — |
| Verification Status | — | **NOT VERIFIED** — no approved rule (B-09) |

Plus proposed diagnostics: `(dx) Stable Task id`, `(dx) Priority (source)`,
`(dx) Not In Google Sheet` (true for the two filtered types),
`(dx) Server Last Write`.

### TAB 02 — Central Task Queue (18 required columns)

**Unchanged: template only, zero task rows.** The website gives a Team Leader
no task-assignment feature at all — `settings_task_types` defines *types*, not
assignments, and nothing in the application records "X assigned this to Y".
So the queue must stay on the approved PH publishing rail
(`fn_task_submit` → `person_board_post` → My Work), and all four gates stay
shut (B-06, B-07, B-08, B-09).

### TAB 03 — EOD Validation (23 required columns)

| Column | New source | Change |
|---|---|---|
| Assigned Tasks | — | still **NOT VERIFIED** |
| **Carried-Over Tasks** | stable task **`id`** present on an earlier date and still not `done` | **now computable — PROPOSED rule, needs sign-off** |
| Claimed Completed | `status == done` | — |
| Verified Completed | — | **NOT VERIFIED** (B-09) |
| Pending / In Progress | `status in (pending, progress)` | — |
| **Blocked** | — | **permanently 0 — the value does not exist in the source** |
| EOD Submitted | day doc exists **and** holds ≥1 task row | **"no submission event exists" is now the evidenced reason** |
| EOD Submitted At | doc `_updateTime` (server) | **NEW — a real clock**, but it is *last touch*, not filing |
| Submission Deadline / On-Time | — | **NOT VERIFIED** — no approved AH filing deadline (B-04) |
| Evidence Submitted | `remarks` URLs + `imgs[]` | improved |
| Evidence Verified | — | **NOT VERIFIED** — nothing opened |
| **Dashboard vs Task Reconciliation** | Firestore vs sheet vs `registry.team_eod` | **now a three-way check, and it detects the filtered types** |
| Leave | day doc `leave` / `leaveType` / `leaveNote` | **NEW — from the source itself** |
| Validation Result | — | **no PASS issued** (B-09) |

---

## 7. The 09:00 scheduler integration plan — PROPOSED

### 7.1 Reuse, don't build

`Team18_Daily_0900_Validation` already runs at 09:00 Asia/Colombo and already
covers five PH teams plus Digital Marketing. **No new scheduler is needed.**
AH joins it as one more team, reading the **previous working day**, which
avoids the open-day lag in §5.5.

**But a previous day is not frozen.** Observed live on 2026-12-07: the
2026-12-04 document was rewritten at **11:35 SL, three days later**, gaining two
task rows stamped with *today's* clock. So the previous-day read needs a drift
check — keep each day's server `_updateTime` and re-read any date whose value has
moved. **B-20.** The builder already flags this: `(dx) Edited after the work
date?`, and the reconciliation cell names the edit when it explains a mismatch.

Smallest safe integration, in order:

1. Register `ah` in `collector.publish_profile` and `collector.team_profile`
   (both are explicit tuples — a config file alone is inert). **B-08.**
2. Add a Firestore reader as a new capability beside the existing
   `collector.sources`, with `assert_read_only` extended to cover it.
3. Make the AH reader three-source: Firestore (authoritative) → sheet →
   `registry.team_eod`, and emit the reconciliation verdict of §6 TAB 03.
4. Run it dry for a full week beside the existing jobs, writing nothing.
5. Keep each reading's `_updateTime` and re-read any date that moved (B-20).
6. Only then consider publishing, under its own authorisation.

### 7.2 What must be settled before step 1 — NOT VERIFIED

* **A service credential.** The read done today used a human's email/password.
  A scheduled job must not. The correct instrument is a **Firebase service
  account with a read-only Firestore rule**, held outside the repo in
  `~/.eod_secrets/`. Nobody has approved or issued one. **B-13.**
* **Firestore security rules.** Unreadable from this account. Until somebody
  with project access confirms them, the blast radius of any credential is
  unknown. **B-14.**
* The nine BLOS keys already listed at the end of
  `SOURCE_TO_FIELD_MAPPING.md`, three of which still have no value at all.

---

## 8. Exact missing permissions and implementation blockers

New or changed this round — the full list is in `11_Closure/BLOCKERS.md`:

| # | Blocker |
|---|---|
| **B-13** | No service credential for Firestore. A scheduled job cannot run on a person's password. |
| **B-14** | Firestore security rules not readable; the write surface of the collection is unknown. |
| **B-15** | `sheetSkipTypes` silently removes two task types from every downstream system. A business decision is owed: widen the export, or read Firestore directly, or accept the gap in writing. |
| **B-16** | The sheet export is `mode:"no-cors"` fire-and-forget. A failed append is undetectable. No monitoring exists at that hop. |
| **B-17** | staff 37 has no login; her records are written by somebody else. Either issue her one or record who files on her behalf. |
| **B-18** | Five people hold `admin` over every Amazon employee's EOD records, and one holds `super`. No least-privilege role is in use. |
| **B-19** | Inventory and PPC EOD data exists in this app and reaches no PH system at all. Out of this pilot's scope; somebody should own the decision. |
| **B-03** | *Partly cleared.* A stable per-task `id` exists in Firestore, so carry-over becomes computable — but the **rule** still needs sign-off. |
| **B-05** | *Explained, not cleared.* There is no submission event in the source; `_updateTime` is a server clock but it is last-touch. |

### Resolved by this round

* The authoritative source is identified: **Firestore `<firestore-project, in the git-ignored config>/eod_tasks`**.
* The status vocabulary is authoritative, not merely observed: `pending`,
  `progress`, `done` — and **`blocked` does not exist**.
* The account/marketplace dimension is available from the source.
* Leave is available from the source.
* Priority is available from the source.
* `Task ID` non-uniqueness is explained by design: the code is per **task
  type** (`settings_task_types[].code`), the number is a per-person, per-day
  counter within that type.
