# Amazon AH Central Task Queue — deployment record, 2026-12-07

**Registered and wired. NOTHING HAS BEEN PUBLISHED.** Production writes are
off by three deliberate switches, and no task exists to publish.

---

## 1. What exists now

| Step | State | Evidence |
|---|---|---|
| Queue workbook | **CREATED** | Two tabs, built from `collector.dm_queue` — the PH contract — not retyped. Read back: `Central Task Queue` 202×21, band row 1, headers row 2, frozen 2; `Publish Requests` 500×12, the 10 columns the worker asserts on row 1, heartbeat label K1. |
| Team Lead Editor access | **NOT INDEPENDENTLY VERIFIED** | §5. |
| Publisher identity | **RESOLVED** | §2. |
| Apps Script | **INSTALLED AND BOUND** | `--verify`: project `Amazon Team Queue`, `parentId` verified against AH's workbook, all 5 files byte-identical. |
| Engine registration | **DONE, additive** | §3. |
| Publisher authorisation | **GRANTED (operational), management sign-off PENDING** | §4. |
| BP publication | **NOT TESTED** | §6 — and why it must not be faked. |
| My Work delivery | **PROVEN, not exercised by us** | 8/8 existing `BP-<n>` refs resolve to a `person_board_post` row whose `staff_id` matches that employee. |

## 2. Publisher identity — a refusal, then six sources

At the start of the day the gate refused this email, and correctly:
`team_publisher_identities.json` had 4 entries (teams 19, 20, 22, 23) and none
was AH; `staging_ai.website_staff_sheet` has an email column, 7 rows and no
match; `v_person_links` and `ph_holder_staff_map` have no email column at all.
`publisher_identity`'s verdict was **`EMAIL_NOT_IN_IDENTITY_REGISTRY`**.

What resolved it was not the email becoming more convincing. Six authoritative
sources already held the link and simply had not been looked in:

| Source | What it gives |
|---|---|
| `staff_record.person` | staff **27**, department Amazon, `is_team_lead` true, `leads_departments ['Amazon']`, ACTIVE |
| `staff_record.v_person` | the same, `people_led` 4 |
| `registry.staff_contacts` | `ledsone_staff_id` 27, Amazon, "Department Head", DWL053 |
| `management_aios.staff_dashboard_records` | id 27, DWL053 |
| `registry.branch_roster` | team **AH**, "Amazon overall head (AH Team Lead)" |
| `registry.ph_alloc_user` | username `staff 27` |

**A trap worth naming.** `staff_dashboard_records` holds a *second* row for
this email — id **228**, designation "Team Lead", `delete_status: true`. It is
a deleted duplicate. This matters more than it looks:
`publisher_identity.registry_from_rows` **drops** an email that maps to two
different staff ids, so a builder that ingested both rows would have refused
the lead outright rather than pick wrongly. Any automated feed for this entry
must filter `delete_status`.

Only `Requested By` is trusted — written by Apps Script from
`Session.getActiveUser().getEmail()`. The `Publisher` **cell** is not, because
anyone who can edit the sheet could type the lead's name into it.

### The gate, demonstrated rather than asserted

```
lead, staff 27 approved   allowed=True   OK                 -> staff 27
lead, nobody approved     allowed=False  NOT_AN_APPROVED_PUBLISHER_FOR_THIS_TEAM
a member impersonating    allowed=False  EMAIL_NOT_IN_IDENTITY_REGISTRY
no session identity       allowed=False  NO_SESSION_IDENTITY
AH lead on team19's queue allowed=False  NOT_AN_APPROVED_PUBLISHER_FOR_THIS_TEAM
```

## 3. Engine registration — the seven survived

Four additive places: `team_profile` (AH, a **department** team, `team_id`
None, like `dm` and `ebay`), `publish_profile` (`AH-QUEUE-`, `AH_QUEUE`),
`task_id_namespace` via `config/ah_pilot.json` (`TMP-AH-`, APPROVED), and the
Apps Script generator's team table.

**The engine's own suite: 3534 passed / 5 skipped before, 3567 passed / 5
skipped after.** Every new test is AH's own parameterisation and no existing
test changed its verdict.

`config/ah_pilot.json` is a **merge onto the version committed in `1f07383`**,
not a replacement. I overwrote that file by accident and restored it from git;
it carries things a fresh file lost, above all `source_of_record` — the
correction that the Google Sheet is not the origin of AH's EOD data.

Two things in it deserve reading before anyone relies on them:

* **`assignment_checkpoint` was null for BLOCKER B-03**, "there is no AH
  assignment source anywhere". That was true of the EOD Review *application*
  and still is. What changed is that a source now exists **elsewhere** — the
  queue workbook. B-03 is answered for queue-assigned work and **still stands
  for the application**, so an AH task assigned outside the queue has no
  source and is still NOT VERIFIED.
* **`priority.levels`** was added because `load_pilot_config` requires it. It
  is the **engine's** P0–P3 queue ladder, the vocabulary the queue's Priority
  column already offers — not an AH business rule. `approved_ladder` stays
  null: no AH-specific ladder has been approved by anybody.

## 4. Authorisation — identity in the repo, approval outside it

The design splits these and the split is load-bearing. `config/ah_pilot.json`
carries the **identity** (label `Amazon Team Lead`, `staff_id` 27) and
deliberately **no** `approved_by`/`approved_at`, so the committed file
authorises nobody — a fresh clone of this repo cannot publish to a real
employee. `~/.eod_secrets/ah_publishers.json` supplies the approval and
nothing else; it cannot create an identity or change a staff id.

```
committed file alone : authorised = []
with the overlay     : authorised = [('Amazon Team Lead', 27)]
```

**Deleting that one file withdraws publishing, with no commit.**
`management_signoff` is **PENDING**: an operational approval from the account
owner is not a management sign-off and neither is written as the other.

## 5. What is still blocked, precisely

1. **Editor access is not independently verified.** The Drive connector is a
   different Google account and cannot see the file ("Requested entity was not
   found"); our own Sheets token carries **one** scope,
   `auth/spreadsheets`, so it cannot read a permission list either — which is
   also why sharing the workbook from here failed `403 insufficient
   authentication scopes`. The user's confirmation is the only evidence, and
   that is recorded as what it is.
2. **No task to publish.** The queue tab is empty. A row must be typed by the
   lead.
3. **Production writes are off**, by three switches in
   `~/.eod_secrets/ah_delivery.json`: `enabled` false, no
   `approved_by`/`approved_at` pair, `dsn` null. `publish_request_worker
   --team ah --status` names all three rather than crashing — which is what
   registering a profile is for.
4. **Management sign-off** on both the namespace and the publisher.

## 6. Why no BP was published, and why that is not a shortfall

A `Publish Requests` row can only be created by the lead's own click, because
Apps Script writes `Session.getActiveUser().getEmail()` into `Requested By`.
That is the one identity in the path nothing on the sheet can forge, and it is
the only one the gate accepts. **Writing that row myself would have forged
exactly the signal the design exists to protect** — and it would have produced
a "successful publication" that proved nothing. A request row is not a
publication; the system says so in its own code.

So the remaining step is one a person takes: type a real task, click Publish.

## 7. Worker status, captured 2026-12-07

```
request tab         'Publish Requests'
spreadsheet id      set
database dsn        NOT SET
writes permitted    False
approved publishers ['Amazon Team Lead']
source_ref          AH-QUEUE-<Task ID>
owner_bot           AH_QUEUE
BLOCKERS on live publishing
  - dsn (task database) is not configured
  - approved_by is empty: nobody has authorised production writes
  - enabled is false
```

A dry `--once` pass exits 0 over the empty tab.

## 8. Two cosmetic inaccuracies in shared code, not fixed

Reported rather than changed, because both are in the shared engine and
neither affects a decision:

* `resolve_publisher`'s refusal says "not one of the **three** permitted
  publishers" — Team 18's wording. AH has one.
* The worker's status line mentions "the 17:45 and 08:30 schedules". AH's are
  17:50 and 09:00.

## 9. Rollback

| To undo | Do this |
|---|---|
| Publishing authority | delete `~/.eod_secrets/ah_publishers.json` |
| The publisher identity | delete the `ah` entry in `~/.eod_secrets/team_publisher_identities.json`; a backup is beside it as `.bak_2026-12-07_pre_ah` |
| Delivery pointer | delete `~/.eod_secrets/ah_delivery.json` |
| Engine registration | `git revert 03fa3fe` in the engine repo |
| The Apps Script | delete the `ah` entry from `~/.eod_secrets/team_apps_script_ids.json` and remove the bound project in the Apps Script editor |
| The queue workbook | trash it in Drive; `config/ah_queue_workbook.json` is git-ignored |

The two schedulers are untouched: the PH action is still first in the shared
09:00 task and both AH wrappers still `exit /b 0`.
