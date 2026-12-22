# Sheet + PostgreSQL source mode — built 2026-12-07, NOT scheduled

The approved-scope AH EOD validation, implemented without a Firebase
service-account credential. Tests pass and a dry run completes end to end.
**Nothing is scheduled, nothing was published, and the PH 09:00 task is
untouched** — verified below, not assumed.

---

## 1. What was built

| File | Role |
|---|---|
| `automation/sheet_pg_source.py` | the source adapter: reads the Register, reads `registry.team_eod` when allowed, emits a Firestore-shaped capture |
| `automation/pg_credential_gate.py` | requirement 2: refuses PostgreSQL until the exposed password is rotated and stored outside Downloads |
| `automation/run_ah_sheetpg.py` | the phase, end to end: capture → revisions → build → refresh, dry run by default |
| `06_QA/test_ah_sheetpg.py` | 30 regression tests for this mode |
| `automation/build_ah_workbook_firestore.py` | **extended**, not duplicated: `--source sheet+postgres` |
| `automation/run_ah_0900.py` | **extended**: `--source`, and `revision_token()` for hash-based detection |

### The design decision worth knowing

The adapter emits **the same `documents` shape the Firestore capture has**.
That is why the builder gained a source switch and three mode-aware cells
rather than a second copy of the tab logic: one set of tab rules, one set of
NOT VERIFIED reasons, one place a bug can live. The 28 pre-existing tests still
pass unchanged, which is the evidence that the Firestore mode did not regress.

---

## 2. Requirement 2 — PostgreSQL is BLOCKED, by design

The exposed `ops_admin` password **has not been rotated**, so the gate is shut
and this mode runs Sheet-only. The gate checks two independent things:

* **LOCATION** — the credential must be at `~/.eod_secrets/ah_omc.json`. It is
  not; it is still only the plaintext file in `Downloads`.
* **ROTATION** — its password must not be the exposed one. A 16-character
  one-way SHA-256 fingerprint of the exposed string is recorded in the gate, so
  reuse is detected without the secret ever being stored. A fingerprint cannot
  produce the password.

Live gate state:

```
expected_exists                     : false
legacy_downloads_file_still_present : true
rotated                             : false
usable                              : false
```

Consequence, visible in every output rather than hidden: the reconciliation
cell reads `MIRROR NOT VERIFIED - no credential at …`. It does **not** say
"has not loaded", because that would assert something not observed.

### To open the gate

1. Rotate `ops_admin` on the server (not something this automation can do).
2. Re-confirm SELECT-only: `rolsuper`/`rolcreatedb`/`rolcreaterole` false,
   `registry.team_eod` INSERT/UPDATE/DELETE false, SELECT true.
3. Write the new credential as JSON to `~/.eod_secrets/ah_omc.json`.
4. Delete the plaintext file in `Downloads`.

No code change is needed afterwards — the gate opens on its own and the mirror
column starts carrying live figures.

---

## 3. Dry run, 2026-12-07 14:0x SL

```
AH 09:00 refresh - sheet+postgres   2026-12-07T14:02:56+05:30
  mode        : DRY RUN
  work date   : 2026-12-04  (previous working day)
  OPERATIONAL : SHUT - ah_morning_run.json has approved_by=None approved_at=None
  captured    : 34 person-days, 300 task rows -> sheetpg_capture_2026-12-07T1402.json
  PG reading  : NOT VERIFIED - no credential at …\.eod_secrets\ah_omc.json
  revisions   : 34 (NEW)            # first run; second run reported 0
  history     : ah_revision_audit_sheetpg.jsonl appended, ledger rewritten
  TAB 01      : 29 rows
  TAB 03      : 5 rows
  workbook    : AH_EOD_Workbook_SHEETPG_2026-12-04.xlsx
  TARGET gate : open - Amazon Team (AH) - EOD Validation 2026-12-07 (read-only pilot)

DRY RUN complete. All gates reported; the workbook was NOT refreshed.
```

**29 TAB 01 rows = the Register's 10 + 8 + 11 for 2026-12-04.** 5 TAB 03 rows =
all five roster members, including the two who filed nothing (requirement 6).

### Revision detection proven, not assumed (requirements 10, 11)

Run twice with no change: **0 revisions** — the hash is stable, so the signal
is not noise. Then one ledger entry was tampered to simulate the real B-20
case, and the next run reported:

```
REVISED 2026-12-04_staff 176: rows 8 -> 10, token block_hash, backdated=None
```

That is exactly what happened in reality — staff 176's closed 12-04 block gained
`AH002` and `LI001` on 12-07 — and `backdated=None` is the honest answer: a
hash can say **that** a block changed, never **when**. The block hash excludes
`Last saved` on purpose, because that column moves for a whole block on every
push and would flag every re-push as an edit.

History is append-only: `ah_revision_audit_sheetpg.jsonl` is appended and
`ah_revision_ledger_sheetpg.json` rewritten; snapshots are never deleted.

---

## 4. Field preservation (requirement 7)

TAB 01, 29 rows, 25 columns:

| Field | Filled |
|---|---|
| Amazon Account / Marketplace | 29/29 |
| Dashboard Task ID · Task Category · Task Description | 29/29 |
| ASIN / Product Reference · Dashboard Completion Status | 29/29 |
| Remarks / Work Description | 7/29 (only where the employee wrote one) |
| Hours | 27/29 |

**The account survives here but not in PostgreSQL** (`account` is NULL on all
283 mirror rows), which is one reason the Register is authoritative in this
mode rather than the database.

Four cells were corrected during the build because they would have stated
things this mode cannot know. Each now reads NOT VERIFIED with the reason:

| Cell | Was going to say | Now says |
|---|---|---|
| `Data Source` | `FIRESTORE eod_tasks/…` | `GOOGLE REGISTER 'Amazon Team' row … (a filtered copy of Firestore, which was not read)` |
| `(dx) Leave` | `none recorded in the source` | `NOT VERIFIED - the Register has no leave column` |
| `(dx) Carry-over` | `0 by this proposed rule` | `NOT VERIFIED - the export drops the stable per-task id (B-03)` |
| `(dx) Edited after the work date?` | `no` | `NOT VERIFIED by server clock … Block hash 355fdd71e82c, sheet 'Last saved' 2026-12-07 12:37` |
| `(dx) Image proofs` | `0` | `NOT VERIFIED - the export converts image proofs to Drive links inside Remarks` |

The leave case is the one that mattered most: staff 37 and staff 164 **were** on
leave on 2026-12-04, and "none recorded" would have been plainly false.

---

## 5. Requirement 12 — the exclusion is flagged, never worked around

`Note` and `Team Related Tasks` are dropped by
`eod_tasks/settings_app.sheetSkipTypes`, so they are not in the Register and
this mode cannot see them. Every run prints:

```
SCOPE : EXCLUDES the task types Note and Team Related Tasks (7.4% of rows on
        measured dates); leave, task priority, the stable task id and the
        server write clock are NOT VERIFIED in this mode (B-13, B-15)
```

and the capture carries the same statement as data. Until management approves
an export-configuration change (B-15) or read-only Firestore access (B-13),
7.4% of task rows stay invisible to this mode. Measured, not estimated: 215
Firestore rows versus 199 Register rows on closed dates to 2026-12-04.

---

## 6. Tests (requirement 16)

**58 passed** — the 30 new ones plus all 28 pre-existing, unchanged.

The new tests pin the things that actually went wrong while building this:

* `test_labels_are_code_label_pairs_not_a_bare_string` — a bare string unpacks
  character by character in the builder; that bug happened.
* `test_block_hash_ignores_last_saved` — the noise trap.
* `test_a_hash_token_never_claims_to_know_whether_an_edit_was_backdated` —
  unknown must stay `None`, not become `False`.
* `test_leave_is_not_verified_rather_than_none_recorded` and the two beside it
  — the invented-finding trap.
* `test_gate_refuses_the_exposed_password` — requirement 2 itself.
* `test_the_gate_state_never_carries_a_secret`,
  `test_no_module_embeds_a_password_or_a_dsn`.
* `test_the_runner_still_refuses_an_unapproved_config` — the shipped config
  must stay unapproved.

---

## 7. Nothing was deployed (requirements 15, 17)

Checked live, after the work:

```
task      : Team18_Daily_0900_Validation  state=Ready
actions   : 1
  -> cscript.exe //nologo "…\run_all_teams_0900_hidden.vbs"
last run  : 12/07/2026 09:00:30  rc=0
```

**Still one action — the PH one.** It ran this morning successfully. No AH
phase was added.

The target workbook, read back after the dry run:

```
Amazon Team (AH) - EOD Validation 2026-12-07 (read-only pilot)
  '01 DAILY TASK DETAILS'  49x25  frozen=1
  '02 CENTRAL TASK QUEUE'  12x18  frozen=1
  '03 EOD VALIDATION'      21x28  frozen=1
```

Three tabs, frozen header rows intact, **not refreshed**. The refresh path
rewrites only the three tab value ranges and refuses any target whose tab
titles are not exactly those three.

---

## 8. Deployment checklist — every item is somebody else's decision

| # | Gate | State | Who |
|---|---|---|---|
| 1 | Rotate `ops_admin`, store at `~/.eod_secrets/ah_omc.json`, delete the Downloads copy | **NOT DONE** | DB administrator |
| 2 | Re-confirm SELECT-only after rotation | pending #1 | DB administrator |
| 3 | B-15: widen `sheetSkipTypes`, or accept a 7.4% blind spot in writing | **OPEN** | management |
| 4 | OPERATIONAL: fill `approved_by` and `approved_at` in `config/ah_morning_run.json` | **SHUT** (both null) | operations owner |
| 5 | DEPLOYMENT: approve adding a phase to a task five teams depend on | **NOT REQUESTED** | scheduler owner |
| 6 | Export the task XML as a rollback before any change | not done | whoever makes #5 |
| 7 | Add the AH phase **last**, behind a `cscript` hidden wrapper | not done | pending #5 |
| 8 | Confirm installation in Task Scheduler **and** a real refresh with its exit code | not done | pending #7 |

Items 7 and 8 matter mechanically: a console action in that task dies with
`0xC000013A`, and the AH phase must run last so a failure in it cannot
abandon the five PH teams.

**Nothing here is reported as enabled.** A dry run is not a deployment.

### Commands, for whoever executes this later

```bash
# dry run, no workbook touched
python automation/run_ah_sheetpg.py --work-date 2026-12-04

# dry run plus the target gate
python automation/run_ah_sheetpg.py --work-date 2026-12-04 \
    --workbook 12s8T4Buk5tlFwIhRD4LUjZCFceEn103fiHbIhY5YUrM

# tests
python -m pytest 06_QA/ -q

# PostgreSQL gate state (prints no secret)
python automation/pg_credential_gate.py
```

The live refresh needs `--live` **and** every gate above open. It will refuse
otherwise, which is the point.

---

## 9. Central Task Queue

Untouched. `config/ah_pilot.json` remains registration-only and inert —
`collector.publish_profile._PROFILES` still lists seven teams without `ah`.
No real task was published, no `TMP-AH-` reference was issued, and the
namespace still needs authorisation before registration.
