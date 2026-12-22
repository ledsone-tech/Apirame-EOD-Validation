# EOD source consolidation and server-migration readiness — 2026-12-22

All End-of-Day automation that ran from the Windows PC `C:\Users\LED 222\`
now has its source in this repository, `ledsone-tech/Apirame-EOD-Validation`,
and nowhere else.

Nothing in production was changed. No scheduled task was stopped, edited,
disabled or redirected; no database was written; no local directory was
deleted; the personal GitHub repository was not modified.

---

## 1. What moved

| EOD code base | Jobs | Was | Now |
|---|---|---|---|
| PH EOD Validation | 19 | this repo | unchanged |
| DM EOD | 4 | this repo (`dm-eod-d1` worktree, `feature/dm-eod-dilaksi-pilot`) | unchanged |
| Amazon Team (AH) EOD | 2 | **personal** `apiramedigit-Web/Amazon_Team_EOD_Validation` | `modules/amazon_team_eod/` |
| eBay EOD Validation | 2 | **no git remote at all** (4 commits, 42 MB, that PC only) | `modules/ebay_eod_validation/` |

Branch: `feature/consolidate-amazon-ebay-eod`
Baseline: `272643c` (`origin/main`, 2026-12-10, PR #48)
Commit: `5c072f0` — 119 files, +54,759, **0 deletions**

Separate directories were used deliberately. This repository already carried
an older copy of the AH scripts in `automation/`, and **every one of those
files differs from the copy the scheduler actually runs**
(`collect_ah_1750.py`, `run_ah_sheetpg.py`, `build_ah_workbook.py`,
`sheet_pg_source.py`, `publish_ah_workbook.py`, `firestore_reader.py`,
`config/ah_morning_run.json`). Merging would have overwritten working PH and
AH files. Verified: 0 tracked files modified or deleted outside
`.gitignore`, and 0 path collisions.

## 2. The live tree was captured, not the last commit

The committed state is the **working tree as it ran on 2026-12-22**, which is
ahead of every remote:

- Amazon: last commit `402da5f` **+ 27 modified tracked files**, including
  `collect_ah_1750.py` and `run_ah_sheetpg.py` — the scripts the 17:50 and
  09:00 jobs execute. None of that was in any remote.
- eBay: last commit `02c3ac1` + 3 modified + 24 untracked, including the
  whole `config/`, `tools/` and 8 test files.

115 of the 119 committed files are **byte-identical** to the originals on
disk (md5-compared). The other four are this report, `modules/README.md`,
one config template, and `.gitignore`.

## 3. Deliberately excluded

| Excluded | Why |
|---|---|
| `03_Data/` (106 files) | evidence packs and workbooks carrying `roster` and leave data |
| `09_Logs/` | runtime logs |
| eBay `snapshots/` (305 files) | `CLAUDE.md`: never commit snapshots |
| eBay `reports/*.xlsx` (7) | generated output |
| `config/ah_sheets.json`, `config/ah_mywork_sources.json`, `config/ah_queue_workbook.json` | real spreadsheet ids |
| `__pycache__/`, `*.bak_pre_queue` | generated / backup |

`ah_queue_workbook.example.json` was generated in place of the excluded real
file, with every id replaced and **verified to contain none of the originals**.
The root `.gitignore` now blocks each real path, confirmed with
`git check-ignore`, not by eye. No `.env`, service-account JSON, private key
or token was copied; none exists in either tree.

## 4. Secrets scan

Run over the exact staged content, 119 files, before committing:

| Pattern | Result |
|---|---|
| private key block, service-account JSON, `*.iam.gserviceaccount.com` | 0 |
| OAuth `client_secret` / `refresh_token`, Google API key | 0 |
| GitHub / OpenAI / AWS / Slack tokens | 0 |
| DSN with embedded password, `PGPASSWORD` | 0 |
| credential-shaped filenames | 0 |

Two `secret = "..."` hits in `06_QA/test_ah_sheetpg.py` were inspected and are
synthetic `monkeypatch`/`tmp_path` fixtures for the credential gate; that file
is already committed in `main`.

**Disclosed, not blocked:** 6 real 44-character Google spreadsheet ids appear
in the consolidated source — 3 in code (`collector/sheets_writer.py`,
`collector/queue_tabs.py`, `collector/sheet_design.py`,
`collector/workbook.py`) and the rest in documentation. They were **not**
redacted, because `sheets_writer.py` pins its id by design ("the project
owner's selected workbook. Not configurable by accident") and
`tests/test_sheets_writer.py:21` asserts the literal. Rewriting it would
override a design decision and break its guard test. `origin/main` already
contains 16 such ids, so this is a pre-existing repository-wide pattern, not
one introduced here. A spreadsheet id grants no access on its own — access is
Google-Sheets sharing plus the OAuth token in `~/.eod_secrets/`. Flagged for
the owner to rule on; see blocker B3.

## 5. Tests, from a clean checkout

Run in a fresh clone of this branch, configured only from the committed
templates:

| Suite | Result |
|---|---|
| `modules/ebay_eod_validation/tests` | **393 passed, 30 skipped** |
| `modules/amazon_team_eod/06_QA` | **137 passed, 2 failed, 13 skipped** |

The Amazon suite needed `config/ah_sheets.json`, which is git-ignored. Copying
`ah_sheets.example.json` and filling in dummy values — the documented
procedure — let collection proceed, which is the reproducibility check passing.

The 2 failures are the exclusion, not a defect:
`test_the_two_status_vocabularies_are_genuinely_different` and
`test_blocked_has_no_value_in_the_source` both read
`03_Data/evidence_pack_*.json` via `next(glob(...))` with no guard, so they
raise `StopIteration` when that data is absent. **Baseline: all 151 pass in
the live directory**, where the pack exists. The other 13 skips are the same
suite's own data-absent guards. Fix is a 2-line skip guard, owned by AH — B4.

## 6. The 26 vs 27 discrepancy — reconciled

Both numbers are right; they count different things.

- **26 unique Windows scheduled tasks** in the EOD cluster.
- **27 scheduler actions**, because `Team18_Daily_0900_Validation` is one task
  with **two** actions:
  1. `...\Peries-EOD-Validation-Team-Configurable\automation\run_all_teams_0900_hidden.vbs`
  2. `...\Amazon_Team_EOD_Validation\automation\run_ah_sheetpg_hidden.vbs`

25 single-action tasks + 1 two-action task = 27 actions across 26 tasks.
This repository's own `10_Deployment/sl02_systemd/README.md`, built from the
2026-12-10 machine audit, independently says "26 Windows scheduled jobs" and
ships `yarl-ah-sheetpg-0900` with the note "(action 2)", which is the same
reconciliation reached independently.

**The operational consequence:** the Amazon AH 09:00 run has no scheduler
entry of its own. It is carried inside a PH task. Migrating or disabling that
PH task without arming the AH unit silently drops the AH morning pass.

## 7. Verified scheduler inventory (26 tasks, captured 2026-12-22)

Captured with `Get-ScheduledTask` + `Get-ScheduledTaskInfo`. "Last result" is
the Windows return code, decoded. A non-zero code is reported as found; this
audit changed nothing to fix one.

| # | Windows task | State | Code base | Last result |
|---|---|---|---|---|
| 1 | `Amazon_AH_Daily_1750_Collection` | Ready | Amazon_Team_EOD_Validation | terminated (Ctrl-C) |
| 2 | `DM_Assignment_QA_0600` | Ready | dm-eod-d1 | ok |
| 3 | `DM_Dashboard_EOD_1755` | Ready | dm-eod-d1 | ok |
| 4 | `DM_EOD_Validation_1500` | Ready | dm-eod-d1 | terminated (Ctrl-C) |
| 5 | `DM_Publish_Request_Worker` | Running | dm-eod-d1 | running |
| 6 | `KIND_GENERAL_Morning_Watch` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 7 | `PH_Auto_Publish_Gate_Recovery_dm` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 8 | `PH_Auto_Publish_Gate_Recovery_team18` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 9 | `PH_Auto_Publish_Gate_Recovery_team19` | Ready | Peries-EOD-Validation-Team-Configurable | terminated (Ctrl-C) |
| 10 | `PH_Auto_Publish_Gate_Recovery_team20` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 11 | `PH_Auto_Publish_Gate_Recovery_team22` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 12 | `PH_Auto_Publish_Gate_Recovery_team23` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 13 | `Team18_All_Teams_EOD_1755` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 14 | `Team18_Assignment_QA_0900` | Disabled | Peries-EOD-Validation-Team-Configurable | ok |
| 15 | `Team18_Central_Queue_Publisher_0830` | Ready | Peries-EOD-Validation-Team-Configurable | path not found |
| 16 | `Team18_Central_Queue_Publisher_1745` | Ready | Peries-EOD-Validation-Team-Configurable | ok |
| 17 | `Team18_Daily_0900_Validation` | Ready | Peries-EOD-Validation-Team-Configurable + Amazon_Team_EOD_Validation | terminated (Ctrl-C) |
| 18 | `Team18_EOD_Reconciliation` | Disabled | Peries-EOD-Validation-Team-Configurable | never run |
| 19 | `Team18_EOD_Validation_1500` | Disabled | Peries-EOD-Validation-Team-Configurable | ok |
| 20 | `Team18_Publish_Request_Worker` | Running | Peries-EOD-Validation-Team-Configurable | already running |
| 21 | `Team19_Publish_Request_Worker` | Running | Peries-EOD-Validation-Team-Configurable | already running |
| 22 | `Team20_Publish_Request_Worker` | Running | Peries-EOD-Validation-Team-Configurable | already running |
| 23 | `Team22_Publish_Request_Worker` | Running | Peries-EOD-Validation-Team-Configurable | already running |
| 24 | `Team23_Publish_Request_Worker` | Running | Peries-EOD-Validation-Team-Configurable | already running |
| 25 | `eBay_EOD_Baseline_1130` | Ready | ebay_eod_validation | ok |
| 26 | `eBay_EOD_Validation_1745` | Ready | ebay_eod_validation | ok |

Seven of these run continuously as workers (`*_Publish_Request_Worker`,
`BBOX_Job_Worker`), started at logon on 21/12/2026 08:34 and still alive.
Three are `Disabled`. Several non-zero codes predate this work and are listed
as observed, not diagnosed.

---

## 8. Server-migration readiness

**A migration plan already exists in this repository and is the plan of
record:** `10_Deployment/sl02_systemd/`, built 2026-12-10 from the machine
audit `07_Evidence/2026-12-10_automation_audit/scheduler_audit_full.json`,
with 38 units, an idempotent `install.sh`, `eod.env.example`, and
`06_QA/tests/test_sl02_units.py` (34 tests) pinning every trigger time and
day mask. This consolidation does not replace it.

What it already covers, so it need not be re-planned:

| Requirement | Where it is handled |
|---|---|
| Schedules | `units/*.timer`, `Timezone=Asia/Colombo`, `Persistent=false` so a booted-late server does not replay a missed run |
| Dependencies | `/opt/yarl/venv`, `EnvironmentFile=/etc/yarl-eod/eod.env`, `pwsh` for the two eBay units |
| Access permissions | `User=yarl`; secrets at `/etc/yarl-eod/secrets` (0640) and `/home/yarl/.eod_secrets` (0700/0600); every database role **SELECT only** |
| Duplicate-run protection | `ConditionPathExists=/etc/yarl-eod/cutover/<unit>.approved` on every writing unit, per template instance, so enabling a unit by accident cannot double-publish |
| Monitoring | `journalctl -u`, `/var/log/yarl-eod` |
| Rollback | per job: untick the guard, re-enable the Windows task with `Enable-ScheduledTask` |
| Cutover order | 8 stages, read-only pilot `yarl-kind-general-watch` first, the six pollers last |

**New gap this consolidation creates.** The units expect two *sibling*
checkouts:

```
WorkingDirectory=/opt/yarl/Amazon_Team_EOD_Validation
WorkingDirectory=/opt/yarl/ebay_eod_validation
```

Those directories no longer correspond to a repository: the source is now at
`modules/amazon_team_eod/` and `modules/ebay_eod_validation/` inside this one
repo. Before install, either deploy the repo and point the units at
`/opt/yarl/eod/modules/<module>`, or symlink the two old paths at those
subdirectories. Changing them means editing `build_units.py` (the single
source of truth — the units are generated, never hand-edited) and updating
`test_sl02_units.py`. Scheduler paths on Windows stay exactly as they are
either way; nothing has been redirected.

## 9. Remaining blockers

| # | Blocker | Owner | Status |
|---|---|---|---|
| B1 | **No SSH key for SL02**, and which host is SL02 is unconfirmed (`149.28.134.54` vs `158.220.99.127`, both Ubuntu 24.04) | infrastructure | **blocking** all migration; pre-existing, recorded 2026-12-10 |
| B2 | SL02 unit paths vs the new `modules/` layout (§8) | this repo | **must fix before install** |
| B3 | 6 real spreadsheet ids in consolidated source (§4) | AH / eBay owner | decision needed: accept (matches the 16 already in `main`) or refactor `sheets_writer.py` and its guard test |
| B4 | 2 AH tests fail from a clean checkout — unguarded `next(glob(...))` over excluded `03_Data` | AH owner | 2-line skip guard |
| B5 | Two AH copies now coexist: `automation/*ah*` (older) and `modules/amazon_team_eod/` (live). De-duplication deliberately not attempted | AH owner | needs a ruling on which is authoritative |
| B6 | `pwsh` not confirmed on SL02 — the two eBay units need it | infrastructure | decision: install, or leave eBay on Windows |
| B7 | `yarl-team18-reconciliation-1755` `ExecStart` names a script with no shell equivalent in the repo; task is Windows-disabled and has never run | this repo | pre-existing |
| B8 | No cross-host lock for the six pollers; single-instance protection is per Windows task | infrastructure | recommended default: never run both — disable the Windows worker in the same window as arming the Linux one |
| B9 | `AFTCV_Amazon_FineTune_Change_Verification` — two tasks (hourly, nightly) fire against a directory that **no longer exists** on this PC, one of them with `AFTCV_PUSH_PROD=1`. Source survives at `ledsone-tech/Apirame-Amazon_FineTune_Change_Verification`. Outside EOD scope; reported because it was found | automation owner | broken since at least 21/12 |

## 10. Verification that production was not disturbed

Re-checked after the push:

- All 26 EOD tasks in their original `Ready` / `Running` / `Disabled` states.
- 8 worker processes still alive; jobs continued to fire normally during the
  work (e.g. `PH_Auto_Publish_Gate_Recovery_team23` at 14:30).
- All four live directories at their original `HEAD` and dirty counts:
  `402da5f`/27, `02c3ac1`/3, `03fa3fe`/7, `0018c12`/0.
- Personal repository `pushed_at` still `2026-12-07T09:30:24Z` — untouched.
- Only one branch was written: `feature/consolidate-amazon-ebay-eod`.
  `main` was not modified.
