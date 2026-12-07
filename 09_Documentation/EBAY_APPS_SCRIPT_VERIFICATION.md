# eBay Apps Script and Task Publishing — Implementation and Verification

**Date** 2026-12-04 · **Status** NOT FULLY OPERATIONAL — the lead's half is
built and executed; delivery is blocked on three approvals that are not mine
to grant.

The brief's instruction 12 is honoured literally: nothing below claims
FULLY OPERATIONAL, because `Add → Validate → Approve → Publish → My Work`
has **not** been run end to end. No eBay task has been submitted, no
`person_board_post` row exists under `EBAY-QUEUE-`, and no script or trigger
is installed in any workbook.

---

## 1. Function-by-function verdict

Executed by `node 06_QA/tests/gs/test_ebay_queue_validation_gs.js` — the
generated code running against an in-memory spreadsheet. **78 checks, 0
failed.** The fake sheet throws on any attempt to write a cell *value*, so
"writes no cell" is enforced by the harness, not asserted by a test.

| # | Function | Verdict | Evidence |
|---|---|---|---|
| 1 | **Add Task** (validate a typed row) | **PASS** | A complete row returns `READY_TO_PUBLISH` with 0 problems. |
| 2 | **Edit Task** (`onEdit` re-marking) | **PASS** | `qvOnEdit` recolours and re-notes; a snapshot of every cell is byte-identical before and after. |
| 3 | **Validate Required Fields** | **PASS** | All **twelve** required fields block individually when emptied (12/12). The four eBay-only columns are correctly **not** required. |
| 4 | **Priority and Status validation** | **PASS** | `NOTICE` → `INVALID`, naming the `Priority` cell. `OBJ-9` → `INVALID`. Deadline before assignment date → `INVALID`. `VERIFIED_COMPLETED` → `CLOSED`. `Sync Status=SYNCED` → `ALREADY_PUBLISHED`. |
| 5 | **Approve Task** | **PASS, as a verdict only** | `READY_TO_PUBLISH` is a judgement on the row's contents, not an approval to send. Who may publish stays with `task_queue.resolve_publisher`, which answers **nobody** for eBay (§4). The dialog never prints `SYNCED` and never shows a BP reference. |
| 6 | **Publish Request** | **PASS** | One click appends **exactly one** row to `Publish Requests` with `State=PUBLISH_REQUESTED` and an **empty** `BP Ref`. A second click on an open request appends nothing and says why. An `INVALID` row appends nothing. Declining the confirmation appends nothing. The queue tab is not written at all. |
| 7 | **Sync Status and BP Reference** | **PASS by absence** | Neither is writable by either script: `Sync Status`, `BP Ref (Phase 2)`, `Task ID`, `Current Status`, `Required Fields` and `Missing` are outside `QV_WRITABLE_HEADERS`, and `qvAssertWritable_` throws if asked. The request script names neither column. |
| 8 | **Error Reporting** | **PASS** | A missing `Publish Requests` tab is reported in words naming the tab and stating "Nothing was requested". Every validation problem carries a field and a reason, and the dialog names the offending cell. |
| — | Menu wiring | **PASS** | 7 items, every target resolving: `qvValidateSelected`, `qvValidateAllPending`, `prqWorkerCheck`, `prqCheckSelected`, `prqRequestSelected`, `qvClearHighlights`, `qvAbout`. |
| — | 24-column layout | **PASS** | Columns addressed by **name**: `Priority`→9, `Task Source`→20, `Account`→21, `SKU`→24. Positions 1–20 unshifted. |
| — | Publish-API client | **PASS by absence** | `pubPublishSelected`, `pubValidateSelected`, `pubTestConnection`, `pubConfig_`, `pubOnOpen` are all undefined. |

### Blocked, and why

| Step | Verdict | Exact reason |
|---|---|---|
| **Publish → PostgreSQL** | **BLOCKED** | The Task ID namespace `TMP-EBAY-` is **PROPOSED**. `task_id_namespace.namespace("ebay")` refuses: *"Nothing issues, validates against or publishes under an unapproved Task ID namespace."* Owed: `approved_by` / `approved_at` in `config/ebay_pilot.json`. |
| **Publish → PostgreSQL** | **CLEARED 2026-12-04** | The owner approved the publisher; `resolve_publisher(242)` returns `allowed=True` (§4). The two gates below still refuse. |
| **PostgreSQL → My Work** | **BLOCKED on sign-off, not on evidence** | The mapping is now resolved to evidence for 7 of 8 (§3) and all eight own a My Work sheet, but `mapping_confirmed` is `false` for every member pending the owner's confirmation. Staff 205 has no Dashboard id at all. |
| **Controlled live test** (instruction 10) | **BLOCKED** | Depends on all three above. Not attempted. |
| **Install scripts / triggers** (instruction 6) | **NOT DONE, by instruction** | Pasting a file into a workbook's Apps Script project is a human act; installing a trigger is a separate one. |

---

## 2. What the PH source actually is, and what is proven to run

Instruction 2 says not to assume a PH template function works. The four PH
files were read and classified:

| PH file | State | Evidence |
|---|---|---|
| `team18_queue_validation.gs` | **Operational, and the rules are policed** | Its `QV_RULES` block is a mirror of `collector.queue_rules`, which imports its thresholds from `collector.task_delivery` (the live engine config). `test_queue_rules_gs_parity.py` — **15 tests, passing** — fails if any value differs. |
| `team18_queue_request.gs` | **Operational** | PH's `Publish Requests` tab holds real rows (`SUBMITTED`, `FAILED`, `REJECTED`) and a live worker heartbeat in L1, observed 2026-12-04T12:49:13+05:30. |
| `team18_queue_publish.gs` | **NOT ported** | Its own header says the HTTPS API it calls is not deployed and should not be. It is also the only candidate reading a credential from Script Properties (`PH_PUBLISH_API_URL`, `PH_PUBLISH_API_TOKEN`). |
| `team18_manual_publish.gs.gs` | **NOT ported** | Not a generator source, and its doubled extension means it is not a deployable file name. No evidence it runs anywhere. |

**PH's `Central Task Queue` row 1 says "TEMPLATE — NOT OPERATIONAL".** So for
most of the chain there is no live PH behaviour to compare against; the
request ledger is the one part of PH that is demonstrably live. That is why
the eBay verification above executes the code rather than citing PH.

**Script Properties, triggers, permissions.** The generated eBay files need
**none**: no `PropertiesService`, no `getScriptProperties`, no `openById`, no
token, no DSN — asserted by `test_no_generated_ebay_file_holds_a_credential`.
They bind to whichever workbook they are installed in via
`SpreadsheetApp.getActive()`. Triggers required: `onOpen` (the menu) and
optionally `onEdit` (recolouring while typing), both **simple** triggers that
run as the editing user with no authorisation prompt. `Code.gs` in the PH
source explains why they live in a separate file: a second `onOpen` in one
project silently replaces the first.

---

## 3. Employee identity mapping — RESOLVED to evidence, pending sign-off

**Two corrections to earlier drafts of this report.** First, I said no table
maps an email to a canonical `staff_id`; `registry.team_directory` carries
both columns, and I had checked one database and generalised. Second, I said
there were six Dashboard assignee ids; there are **seven** — `id=14` was
missing from my count. Both claims below are re-derived.

### The two number spaces, and the join

The queue's `Assignee` column carries an eBay **Dashboard** id. Everything
downstream — `person_board_post`, `person_sheet_position`, every `mywork_*`
table — keys on `staff_id`. The pairs were read from the `(assignee,
assignee_name)` values in **25 captured snapshots** and resolved by name.

**The check that makes a name resolution acceptable here:** each of the seven
Dashboard names matches **exactly one** person in
`staging_ai.v_staff_directory` *across the whole company*, and that person is
in department `EBay`. There is no same-name person on another team to
mis-deliver to. Verified 2026-12-04.

| Dashboard id | staff_id | Status | Evidence |
|---|---|---|---|
| 6 | **242** | **VERIFIED** | Unique name **and** `team_directory` links the nominated account → 242 (DWL222). The only documentary pair. |
| 5 | 111 | NAME_UNIQUE | 1 company-wide match, dept `EBay`. `employee_id DWL065`, Active. |
| 4 | 258 | NAME_UNIQUE | 1 match. `DWL213`, Active. |
| 7 | 334 | NAME_UNIQUE | 1 match. `DWL323`, Active. |
| 3 | 335 | NAME_UNIQUE | 1 match. **No `team_directory` row.** |
| 14 | 339 | NAME_UNIQUE | 1 match. **No `team_directory` row.** |
| 12 | 349 | NAME_UNIQUE | 1 match. **No `team_directory` row.** |
| — | 205 | **MISSING** | No Dashboard id in any of the 25 snapshots, and no `team_directory` row. |

No `CONFLICT` and no `INACTIVE` row: every `team_directory` row found is
`status = 'Active'`, no two staff share a Dashboard id, no two Dashboard ids
share a `staff_id`, and no name matched twice. The one `eBay Ads` row with
`status = 'Left'` has a NULL `staff_id` and is excluded by that.

### My Work sheet ownership — all eight already own one

This is the part that was never actually missing. Cross-checked against
`staging_ai.mywork_confirm` and `staging_ai.mywork_sheet_state`:

* **8 of 8** have a My Work sheet: `sheet_url` present, `sheet_id` present,
  `department = 'EBay'`, `last_read_status = "OK UPDATE@A REF@C RIGHT@O"`.
* Last confirmation run for all eight: **2026-10-28**.
* `assert_on_roster` accepts all eight (tested), and **refuses** every
  Dashboard id 3–14 passed as a `staff_id` (tested) — the mis-delivery this
  mapping exists to prevent.

So the delivery target exists for every employee. The open question was never
"does the sheet exist" but "which id belongs to which sheet".

### The four without directory records — exactly what is missing

Staff **205, 335, 339, 349** have no `registry.team_directory` row. Each is
missing precisely:

| Field | Consequence of its absence |
|---|---|
| `email` | No account → `staff_id` path, so a name is the only evidence available for them. |
| `employee_id` (`DWL###`) | No second identifier to corroborate the name against. |
| `role`, `unit`, `reports_to`, `status` | No independent confirmation they are still on the eBay team, or who approves their work. |

They are **not** missing a `staff_id` (the directory has it), nor a My Work
sheet (they own one), nor — for three of the four — a Dashboard id. Staff
**205** is missing the Dashboard id as well, and is the only member a queue
row cannot be resolved for at all.

**What unblocks it:** the owner confirms the seven pairs above, and supplies
either a Dashboard id for staff 205 or a statement that they receive no queue
tasks. `mapping_confirmed` is `false` for all eight until then — an
unambiguous name is evidence, not a sign-off. Pinned by
`06_QA/tests/test_ebay_identity_mapping.py` (12 tests).

## 4. Publisher authorization — **APPROVED 2026-12-04**

The account owner answered *"Publisher Authorization: not approved → now
approved"* on 2026-12-04. Recorded and verified:

```
resolve_publisher(242) allowed=True
  "authorised by Account owner (Yarl PH operator), written instruction 2026-12-04"
authorised_publishers: ['eBay Team Lead (nominated)']
```

**Where it lives.** `~/.eod_secrets/ebay_publishers.json`, outside the
repository. The tracked `config/ebay_pilot.json` **still approves nobody** —
tested — so deleting that one file withdraws the approval completely and
every publish is refused again. The overlay can fill only `approved_by`,
`approved_at` and `session_emails`; it cannot set a `staff_id`, promote a
candidate or add a publisher, so a standing approval can never conjure the
identity it approves. Also tested.

**The identity it approves** was verified on documentary evidence, not a
name: one `registry.team_directory` row (PPC/12) for that exact address →
`staff_id 242`, `DWL222`, unit `eBay Ads`, `Active`;
`v_staff_directory` agrees on department; a live
`staff_dashboard_records` row corroborates `DWL 222` (its second row is a
soft-deleted tombstone, excluded). Staff 242 was already on the eBay roster,
so this grants rights to an existing member and adds no account.

**Scope — one person, not the team.** Every other roster id, and a missing
id, still resolve to `allowed=False`. Tested.

### Two things recorded alongside it, neither of which blocks

* **No management sign-off.** This is the requester's own approval — the
  same authority that approved the two Digital Marketing publishers on
  2026-11-23 and 2026-12-03. No MD or Operations Manager sign-off was
  produced, and none is represented as though it had been.
* **A role discrepancy.** The brief calls this person the eBay *Team Lead*;
  `team_directory` records their role as **Account Holder** in eBay Ads,
  reporting to Rajiv. The one eBay Ads row whose role *is* `Team Leader` has
  status `Left` and a NULL `staff_id`, so that position reads as vacant. The
  approval is for a named individual, so this does not affect it.

### What this approval does NOT unlock

Publishing is **still refused**, and that is by design, not an oversight:

| Gate | State | Proof |
|---|---|---|
| Task ID namespace | **PROPOSED** | `namespace("ebay")` raises: *"Nothing issues, validates against or publishes under an unapproved Task ID namespace"*. `profile.task_id_prefix` raises too. |
| Roster mapping | **0 of 8 confirmed** | `mapping_confirmed` false for every member; staff 205 still has no Dashboard id. |
| `KIND:GENERAL` | **CLOSED** | External delivery gate, unchanged and not bypassed. |

One gate of three is now clear.

## 5. The Priority conflict — resolved, with the business rule identified

Instruction 4 asked for the approved rule *before* changing either side. It
was traced to three independent copies that agree:

1. `automation/sync_queue_to_board.py` → `GoogleQueueReader.PRIORITY_MAP`
   has exactly **eight** keys — the four coloured bands and `P0`–`P3` — and
   the lookup is `PRIORITY_MAP.get(sheet_priority, "TASK")`.
2. `collector/queue_rules.py` → `PRIORITY_VALUES`, the same eight, whose
   comment says a label outside the set *"is silently published as a plain
   TASK"*.
3. `QV_RULES.priorityValues` in the Apps Script, the same eight, policed
   against (2) by `test_queue_rules_gs_parity.py`.

**The SHEET is the side that was wrong**, and the failure is silent:

* plain `URGENT` is **not** a key — only `🔴 URGENT` is — so a lead marking a
  task `URGENT` from PH's dropdown gets an ordinary **TASK**;
* `NOTICE` and `INFO` behave the same way;
* `P0`–`P3`, which **are** mappable, were missing from the dropdown entirely.

**Action taken.** The eBay workbook's `Priority` dropdown now carries the
approved eight. Read back live:

```
('🔴 URGENT', '🟠 DUE SOON', '🟡 NEEDS TO BE DONE', '🟢 LATER',
 'P0', 'P1', 'P2', 'P3')
URGENT / TASK / NOTICE / INFO : all rejected
```

**Not done, deliberately:** PH's own sheet was not modified — it is not this
project's to change, and the divergence is reported for its owner. Nor was
`PRIORITY_VALUES` narrowed to match the sheet, which would have made the
silent downgrade the rule.

---

## 6. The `Publish Requests` contract — VERIFIED on the live eBay tab

All eight checks PASS against `collector.publish_requests`:

| Check | Result |
|---|---|
| Tab exists | PASS |
| Headers on **row 1** | PASS — `Request ID … Detail`, in order |
| Exactly ten header names | PASS |
| Grid wide enough for the heartbeat | PASS — 12 columns |
| Frozen rows = 1 | PASS |
| Heartbeat cell = `L1` | PASS |
| Heartbeat column beyond the ten headers | PASS — column 12 > 10 |
| State vocabulary = 7 | PASS |

```
grid        : 500 rows x 12 cols, frozen 1
states (7)  : PUBLISH_REQUESTED, PROCESSING, SUBMITTED, RECOVERED,
              WRITEBACK_PENDING, FAILED, REJECTED
open states : PUBLISH_REQUESTED, PROCESSING, FAILED
rows        : 0 — no request has ever been made
```

The seven-state vocabulary is the Python's, not the Apps Script's: the `.gs`
defines only the three it writes or reads as open, and the worker writes
`SUBMITTED`, `RECOVERED`, `WRITEBACK_PENDING` and `REJECTED`. PH's live tab
shows `SUBMITTED` and `REJECTED` rows, which is how that was confirmed rather
than assumed.

PH applies **no** data validation to this tab and neither does eBay. That is
deliberate: an earlier pass had put `Escalation History`'s `State` list onto
this tab, which would have flagged every row the worker wrote as invalid.

---

## 7. Reuse of the existing publisher and delivery mechanism

Instruction 8. Nothing was reimplemented:

* **`collector/publish_profile.py`** — eBay registered as a seventh profile:
  `queue_ref_prefix="EBAY-QUEUE-"`, `bot="EBAY_QUEUE"`, its own worker log,
  heartbeat and approvals overlay. The isolation checks enforce that no two
  teams share any of those, and that no prefix is a prefix of another — so an
  eBay post can never be mistaken for a PH one in `person_board_post`.
  **Registering grants nothing**: `task_id_prefix` raises while the namespace
  is PROPOSED, and `publishers.entries` authorises nobody.
* **`publish_request_worker.py`** — already team-aware through
  `use_profile()`. Unchanged. It previously answered `unknown team 'ebay'`;
  now it can identify an eBay request instead of refusing it. This is the
  gap that left Team 20's ledger unable to hold a row for a month.
* **`KIND:GENERAL` and every CLOSED permit** — untouched. No gate was
  bypassed, and no database write of any kind was made.

### A defect found and fixed in the shared code

`PublishProfile.task_id_prefix` raises for an unapproved namespace, and
`test_publish_profile.py` read that property to check all teams' prefixes
were distinct. Registering eBay therefore turned a seven-team uniqueness
check into an **error that checked nobody** — one unapproved team blinding the
check for the six approved ones. Fixed with `declared_task_id_prefix`, which
reads the declaration and leaves approval enforced where an id is actually
issued. This is the second instance of the same defect class in this project;
the first was `task_id_namespace.assert_isolated`, fixed the same way.

---

## 8. Test results

| Suite | Result |
|---|---|
| PH Python suite | **3437 passed, 5 skipped** |
| `test_ebay_apps_script.py` (new) | **38 passed** |
| `test_publish_profile.py` | **55 passed** (was 52 + 1 failing) |
| `test_queue_rules_gs_parity.py` | **15 passed** |
| eBay repo suite | **310 passed** |
| `test_ebay_queue_validation_gs.js` (new) | **78 checks, 0 failed** |
| `test_queue_validation_gs.js` (Team 18) | **112 checks, 0 failed** — unchanged |
| `test_team_queue_validation_gs.js` | **96 checks, 0 failed** — unchanged |
| `generate_ebay_apps_script.py` (check) | all four files **up to date** |

**The ten eBay tabs are preserved** (instruction 11). The six reporting tabs
are byte-identical to the pre-change backup across values, grid properties,
formatting, validations and formulas; the only change to the four management
tabs was the `Priority` dropdown in §5. Backups:
`ebay_eod_validation/snapshots/2026-12-04/sheet_backup/`.

---

## 9. What exists now

| File | |
|---|---|
| `automation/generate_ebay_apps_script.py` | new — derives eBay's Apps Script from Team 18's by a declared substitution table |
| `09_Documentation/ebay_queue_validation.gs` | generated, 32 functions |
| `09_Documentation/ebay_queue_request.gs` | generated, 13 functions |
| `09_Documentation/ebay_queue_validation_menu.gs` | generated, 2 functions |
| `09_Documentation/ebay_checkpoint_config.gs` | generated — states the PROPOSED namespace and refuses to hand the prefix out |
| `06_QA/tests/test_ebay_apps_script.py` | new — 38 tests; regenerates and compares |
| `06_QA/tests/gs/test_ebay_queue_validation_gs.js` | new — executes the generated code, 78 checks |
| `04_Build/collector/publish_profile.py` | eBay profile + `declared_task_id_prefix` |
| `06_QA/tests/test_publish_profile.py` | isolation check strengthened |
| `config/ebay_pilot.json` | candidate publisher entry; `escalation` block (empty, `send_enabled: false`) |

`config/ebay_pilot.json` gained an `escalation` block because
`task_queue.load_pilot_config` requires the key — without it the eBay config
could not be read at all, which is how the gap was found. **No eBay
escalation policy is approved, so none was invented**: recipients
UNRESOLVED, `send_enabled: false`, `tiers: []` — the same shape
`config/dm_pilot.json` carries for the same reason.

---

## 10. The three approvals that unblock delivery

1. **Task ID namespace.** Written approval of `TMP-EBAY-` and `MANUAL_ONLY`
   → `approved_by` / `approved_at` in `config/ebay_pilot.json`. **Now the
   binding gate**: with the publisher approved, this is what stops a publish.
2. ~~**Publisher.**~~ **DONE 2026-12-04** — approved by the account owner,
   recorded in `~/.eod_secrets/ebay_publishers.json`, verified
   `allowed=True` for staff 242 and `False` for everyone else (§4).
3. **Employee identity mapping.** Confirmation of the **seven** pairs in
   §3 — they are derived from company-wide-unique names, one of them
   corroborated by email — plus a Dashboard id for staff 205 or a statement
   that they receive no queue tasks.

With all three in place, the controlled single-task live test of instruction
10 can run: one task, then `person_board_post` checked for exactly one row
under `EBAY-QUEUE-<Task ID>`, then `person_sheet_position` and the
employee's own My Work sheet checked for exactly one appearance. Delivery is
a separate fact from submission — `publish_profile` keeps `SUBMITTED` and
`DELIVERED_TO_MY_WORK` as different words because on the three Team 18 tasks
traced on 2026-11-23 the gap was 7, 23 and several minutes — and neither will
be reported as the other.
