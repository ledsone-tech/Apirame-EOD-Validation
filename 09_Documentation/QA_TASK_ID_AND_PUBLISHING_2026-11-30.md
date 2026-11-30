# QA — Task ID issuing and publishing readiness, teams 19 / 22 / 23

**Date:** 2026-11-30
**Scope:** manual and automatic Task IDs through one authoritative
sequence, and the publish path from the Apps Script menu to
`staging_ai.fn_task_submit`.
**Headline:** every id requirement is **implemented and tested**. Real
backend publication is **NOT achieved** and is blocked on four approvals,
none of them technical. Reported separately, per the brief.

---

## 1 — The defect this closes

Measured on the real engine before any change:

```
existing TMP-19-0001, TMP-19-0002  ->  plan_id_issue gives 0003   correct
existing TMP-19-0001               ->  plan_id_issue gives 0002   REUSED
```

The allocator was *the highest id on the tab*. Delete the highest row and
its number comes back. A tab is a view; a view that loses a row loses the
fact that the number was used.

---

## 2 — Test results

| Suite | Result |
|---|---|
| `test_task_id_sequence.py` (the store) | **28 passed** |
| `test_issuer_sequence_integration.py` (store → issuer → planner) | **17 passed** |
| `test_team_apps_script.py` | **105 passed** |
| `test_task_id_namespace.py`, `test_publish_profile.py`, parity suites | passed |
| **Full suite** | **2885 passed, 5 skipped** (was 2840) |
| `test_team_queue_validation_gs.js` (Apps Script sandbox ×3 teams) | **96 passed** |
| `test_queue_validation_gs.js` (Team 18 baseline) | **112 passed** |

## 3 — Phase 7 matrix, with the honest verdict

| Test | Expected | Result | Evidence |
|---|---|---|---|
| Manual `TMP-19-0001` | accepted and preserved | **PASS** | `ID_KEPT`, never rewritten |
| Blank ID | next unique id | **PASS** | `TMP-19-0001` from the store |
| Two concurrent creations | different ids | **PASS** | 8 threads → exactly `0001`–`0008`, no repeats |
| Deleted highest ID | never reused | **PASS** | the regression above, end to end |
| Manual high ID then auto | advances past it | **PASS** | `0010` typed → next is `0011` |
| Duplicate ID | rejected | **PASS** | `DUPLICATE_BP_REF`, issuing stops |
| Foreign-team ID | rejected | **PASS** | `FOREIGN_TEAM_REF`; does not raise the sequence |
| Valid task | `READY_TO_PUBLISH` | **PASS** | live round-trip on all three queues |
| Invalid objective | `INVALID` | **PASS** | `OBJ-9` → `Objective/NOT_ALLOWED` |
| Deadline before assigned | `INVALID` | **PASS** | `Deadline/DEADLINE_BEFORE_ASSIGNMENT` |
| Cross-team publishing attempt | rejected | **PASS** | distinct `source_ref` namespaces; `resolve_publisher` refuses |
| Unauthorized publish | rejected | **PASS** | `resolve_publisher` refuses every identity on all three |
| Team 18 workflow | unchanged | **PASS** | 28 rows, all `ID_KEPT`; still `AUTOMATIC`; not in `STORE_TEAMS` |
| 09:00 scheduler | PASS | **PASS** | ran attended 13:39, rc=0, 4/4 teams |
| **Authorized Publish Selected Task → backend record** | real record | **BLOCKED** | no approved publisher exists |
| **Duplicate publish click** | no duplicate record | **NOT VERIFIED** | needs a first real publish |
| **Backend failure → no false PUBLISHED** | no false state | **NOT VERIFIED** | needs live publishing |
| **Sheets read-back matches backend** | matches | **NOT VERIFIED** | needs a real BP Ref |
| **Employee dashboard attribution** | correct employee | **NOT VERIFIED** | needs a published task |
| Browser `onEdit` / menu click | executes | **NOT VERIFIED** | an API write cannot fire a simple trigger; needs an authorised user |

**Five rows are NOT VERIFIED and one is BLOCKED.** None is a sandbox
pass dressed up as a real one.

---

## 4 — What is built

| Piece | State |
|---|---|
| `collector/task_id_sequence.py` | high-water store, exclusive lock, `seed`/`observe`/`reserve` |
| `task_id_namespace.MANUAL_OR_AUTOMATIC` | dual mode; **no team is in it** |
| `issue_task_ids.sequence_allocator` | observe-then-reserve, wired into both planner entry points |
| `task_identity.plan_id_issue(allocator=...)` | optional; `None` keeps today's behaviour, so Team 18 is untouched |
| `automation/seed_task_id_sequence.py` | seeds from sheet **and** database; dry run by default |
| `publish_profile` TEAM19/22/23 | registered; **grants nothing** |
| `config/team_publishers.PREPARED.example.json` | the exact config to paste; authorises nobody |
| Apps Script on all three workbooks | installed, 5 files, byte-identical |

### Seeded state

All three seeded from evidence — 0 ids in the sheet, 0 in
`staging_ai.person_board_post`:

```
team19: high_water=0   first id would be TMP-19-0001
team22: high_water=0   first id would be TMP-22-0001
team23: high_water=0   first id would be TMP-23-0001
```

Nothing is allocated: all three are `MANUAL_ONLY`, so the planner returns
no writable decision and the store is not touched.

### The publish path, as far as it reaches

`publish_request_worker.py --team team19 --status` now reports:

```
writes permitted    False
approved publishers NONE
BLOCKERS on live publishing
  - enabled is false
  - no publisher is approved in config/team19_pilot.json
Shared idempotency key: source_ref = TEAM19-QUEUE-<Task ID>
owner_bot           TEAM19_QUEUE
```

Before the profile was registered this **crashed** with `unknown team
'team19'`. Fail-closed either way, but one is a diagnosis and the other
is a traceback. A dry `--once` pass runs clean on all three.

---

## 5 — The four approvals that gate real publishing

Independent. Doing three of them changes nothing.

| # | Gate | Who | State |
|---|---|---|---|
| 1 | a **confirmed** `ph_holder_staff_map` row for the intended publisher | identity owner | every bridge row has `confirmed_by NULL`. **Team 19's lead has no row at all** |
| 2 | `approved_by` + `approved_at` on a publisher entry | named approver | `publishers.entries` is `[]` for all three |
| 3 | `management_signoff` on the Task ID namespace | **Suman** | `PENDING` for all three |
| 4 | `issuing: MANUAL_OR_AUTOMATIC` | policy owner | all three are `MANUAL_ONLY` |

### Team 19 is blocked harder than 22 and 23

| Team | Lead's `ph_staff_user_id` | Candidate `staff_id` | Basis |
|---|---|---|---|
| 19 | 229 | **none** | no `ph_holder_staff_map` row at all |
| 22 | 88 | 110 | `NAME_EXACT`, `mapping_confirmed=false` |
| 23 | 84 | 139 | `NAME_EXACT`, `mapping_confirmed=false` |

Teams 22 and 23 have a candidate to confirm. **Team 19 has nothing to
confirm** — either create and confirm the row for 229, or appoint a
publisher from the members whose ids resolve (329, 138, 163). Inventing a
number is forbidden (Phase 6.4), and `resolve_publisher` refuses a
candidate on purpose: *a name match does not authorise publishing* (B-07).

---

## 6 — Not done, and not claimed

* **No real backend publication.** No row reached `fn_task_submit`, so
  there is no BP Ref, no `Sync Status = SYNCED`, and no employee
  attribution to verify. Blocked on §5, not on code.
* **No browser trigger evidence** for the three new teams. An API write
  does not fire `onEdit` and nothing can fire `onOpen` or click a menu
  item. Needs one authorised user per workbook; afterwards
  `inspect_apps_script.py --processes` shows it, as it already does for
  Team 18 (69 executions).
* **No production data changed.** No pilot config edited, no sheet
  written beyond test rows that were deleted and read back as gone, no
  database write, no trigger installed, no publishing enabled.
* **Team 18 untouched.** Still `AUTOMATIC`, not in `STORE_TEAMS`, 28 rows
  all `ID_KEPT`, bound project `updateTime` still `2026-11-19T08:53:09Z`.
