# Team 18 Central Task Queue — QA handover

**For:** Apirame (independent QA)
**From:** development, branch `dev/team18-central-task-queue`
**Date:** 2026-11-16
**State:** built and tested against synthetic data. Nothing deployed, nothing
committed, nothing written to any database, Google Sheet or scheduler.

---

## 1. How to run everything yourself

```
cd Peries-EOD-Validation-Team-Configurable
git checkout dev/team18-central-task-queue

python -m pytest 06_QA/tests -q                 # 482 passed, 4 skipped

python automation/publish_task.py --check-auth  # who may publish (nobody)
python automation/publish_task.py --template > draft.json
python automation/publish_task.py --from-json draft.json

python automation/run_checkpoint.py --checkpoint 0900 --fixture
python automation/run_checkpoint.py --checkpoint 1500 --fixture
python automation/run_checkpoint.py --checkpoint 1500 --fixture   # re-run:
                                                 # raises 0, suppresses 7

powershell -ExecutionPolicy Bypass -File automation\schedule_team18.ps1
                                                 # prints only
```

Outputs land in `03_Data/team18_<checkpoint>_<date>.html` (git-ignored).

Every one of these is safe. None of them can reach production: the runner
refuses `--live`, the publisher refuses `--publish`, and the scheduler
script only prints.

---

## 2. What to check first

The five things most worth an independent look, in order:

1. **`collector/feed_health.py`** — does a broken feed genuinely block every
   green verdict, on both checkpoints? Try setting
   `treat_loading_as_unavailable` false in `config/team18_pilot.json` and
   confirm the tests notice.
2. **`collector/task_identity.py`** — is BP identity really carried end to
   end? `test_reordering_the_same_tasks_changes_nothing` is the claim;
   check it is testing what it says.
3. **`task_queue.apply_status_update`** — can you find any path from a DONE
   claim to VERIFIED_COMPLETED set by the assignee? There should be none.
4. **`escalation.dedupe_key`** — does anything about the *run* leak into the
   key? If it does, a re-run escalates twice.
5. **`config/team18_pilot.json`** — does any entry claim an approval that
   does not exist?

---

## 3. Test evidence

| Suite | Tests | Covers |
|---|---:|---|
| `test_feed_health.py` | 20 | F-10: LOADING, ERROR, stale, unknown, recovery, incidents |
| `test_task_identity.py` | 35 | F-12: refs, duplicates, orphan/foreign updates, reordering |
| `test_task_queue.py` | 75 | T01–T04, T07–T09, T15: publishers, validation, priority, statuses, versions |
| `test_checks_0900.py` | 30 | nine assignment checks, T05, "no new task ≠ no work" |
| `test_checks_1500.py` | 38 | fourteen EOD checks, T06–T09, T14, seven categories |
| `test_escalation.py` | 26 | T10, T11: tiers, dedupe, suppression, routing |
| `test_sheets_team18.py` | 28 | T12: eight tabs, non-destructive writes, reproducibility |
| `test_run_checkpoint.py` | 31 | T10, T13: calendar, run keys, retries, live refusal |
| **new total** | **283** | |
| pre-existing suites | 199 | unchanged, still passing |
| **overall** | **482 passed, 4 skipped** | |

The 4 skips are pre-existing and unrelated to this work.

### Requirements acceptance tests

| ID | Covered | Where |
|---|---|---|
| T01 publisher authorisation | yes | `test_task_queue.py` |
| T02 assignee outside the team | yes | `test_task_queue.py` |
| T03 unstructured rejected with exact errors | yes | `test_task_queue.py` |
| T04 deterministic priority with tie-breaks | yes | `test_task_queue.py` |
| T05 no-task declaration | yes | `test_checks_0900.py` |
| T06 no update, without inferring no work | yes | `test_checks_1500.py` |
| T07 PARTIAL / BLOCKED with reason, not DONE | yes | `test_checks_1500.py` |
| T08 DONE without proof stays REVIEW_REQUIRED | yes | both |
| T09 SYSTEM_CLOSED excluded from achievement | yes | both |
| T10 duplicate run, no duplicate escalation | yes | `test_escalation.py`, `test_run_checkpoint.py` |
| T11 advance only through approved tiers/SLA | yes | `test_escalation.py` |
| T12 sheet matches the data, shows source errors | yes | `test_sheets_team18.py` |
| T13 historical export reproducible | **partial** | reproducible from a fixed work date; not yet proven against a re-queried database |
| T14 broken feed is SOURCE_UNAVAILABLE | yes | both |
| T15 concurrent updates, version conflict | yes | `test_task_queue.py` |

**T13 is the honest gap.** Reproducibility is proven over synthetic data and
over the F-02/F-11 event bound. It has not been proven by capturing the same
work date twice from the live database on different days, because the
runner has no database path yet.

---

## 4. Known blockers

### Needing Suman

| # | Blocker | Blocks |
|---|---|---|
| Q1 | Route A or Route B | migration 001, everything persistent |
| Q2 | Who is "MD" as a staff record | one of three publishers |
| Q3 | Is Satheesvaran 153 the intended "Sathees" | one of three publishers |
| Q4 | Who is HR; parallel or sequential with Arun | escalation tier 3 |
| Q5 | Reuse or replace the existing priority kinds | P0–P3 going live |
| Q6 | Does 09:00 mean assignments must already exist | the assignment policy |
| Q7 | Does 15:00 need an update or verified completion | EOD decisions |
| Q8 | Is the output read-only | Sheets write-back |
| Q9 | Escalation SLAs, channels, acknowledgement | any transmission |
| Q10 | Do the dead feeds get fixed before the pilot | the pilot's validity |
| B-07 | Confirm the five identity mappings | go-live, all of it |
| — | Rule A or Rule B for the event cutoff | merging `6d41b8a` |
| — | Tier 2 "Bietrick"/"Bietruc" and tiers 4, 5 identities | escalation |

### Needing technical access

| Blocker | Blocks |
|---|---|
| An approved **development** database | applying migration 001 |
| The Team 18 spreadsheet id, and the service account shared on it | any Sheets output |
| Wiring the read-only DB connection into `run_checkpoint.py` | running on real data |
| Upstream owner for `mywork_sheet_state` LOADING faults | F-10 at source |

---

## 5. The missing scheduled task

`Yarl_PH_EOD_Sheets` — recorded in `memory/sessions/2026-11-12.md` as
registered Mon–Fri 09:30/15:30, and verified running on 2026-11-12 15:30 and
2026-11-13 09:30 and 15:30 — **is not on this machine.**

What was checked on 2026-11-16, read-only:

| Check | Result |
|---|---|
| `Get-ScheduledTask`, all 219 tasks, by name | no match for Yarl / EOD / Peries |
| Same, by action path | no task whose action mentions the repo |
| `%SystemRoot%\System32\Tasks` recursive file search | no XML file |
| `%LOCALAPPDATA%\yarl_eod_publish.log` | absent |
| TaskScheduler/Operational log, newest 4,000 events (back to 2026-11-13 09:12) | no event mentioning the task |

A registered task always has an XML file under `System32\Tasks`. Its absence
means the task does not exist now. I could not establish *why*: the
operational log window begins 2026-11-13 09:12 and contains no registration,
deletion or run event for it — which is itself odd, because the 09:30 and
15:30 runs of 2026-11-13 fall inside that window.

**Not re-created.** Re-registering a production publishing job is a decision,
not a repair. The consequence meanwhile: the five team-lead sheets have not
refreshed since 2026-11-13 15:30 and will not refresh on their own.

---

## 6. Deployment procedure (when approved)

Nothing below has been performed.

1. **Approve Route A** (Q1) and record it.
2. **Apply the migration to a development database only:**
   ```
   psql "<dev dsn>" -v ON_ERROR_STOP=1 -f 04_Build/migrations/001_team18_task_ext.up.sql
   ```
   Verify: three `ph_team18%` tables exist; `person_board_post` and
   `person_board_event` row counts unchanged.
3. **Record approvals** in `config/team18_pilot.json`: set `approved_by` and
   `approved_at` on each confirmed publisher, each resolved escalation tier,
   and the priority block. Re-run `--check-auth`; it should exit 0.
4. **Confirm the five identity mappings** (B-07) by setting `confirmed_at`
   and `confirmed_by` in `ph_holder_staff_map`. Until then, set
   `mapping_confirmed` nowhere — the code reads the database, not the file.
5. **Grant** the named application role on the three new tables. The
   migration deliberately contains no GRANT.
6. **Configure the Team 18 spreadsheet** and share it with the service
   account. Run a dry run and read the preview before anything live.
7. **Register the two jobs** using the printed commands from
   `automation/schedule_team18.ps1`, after deciding the missing-task question
   above.
8. **Pilot** for one week with Apirame reading the output independently.

---

## 7. Rollback procedure

| Layer | How | Loses |
|---|---|---|
| Code | `git checkout main` | nothing; `main` never had this |
| Database | `psql -f 04_Build/migrations/001_team18_task_ext.down.sql` | only the three new tables' own rows |
| Approvals | revert `config/team18_pilot.json` | nothing |
| Scheduler | `schtasks /Delete /TN "Team18_..." /F` | nothing |
| Sheets | the tabs are additive; delete them | lead's own notes if they typed into a generated range |

The database rollback is total: the UP migration altered no existing table,
migrated no row and created no trigger. Export the three tables first if a
pilot has been running — the DOWN script's header has the `\copy` commands.

---

## 8. Independent QA checklist

Tick only what you have verified yourself.

**Safety**
- [ ] `git log origin/main..HEAD` shows nothing has been pushed
- [ ] No `ph_team18%` table exists in `order_management_copy`
- [ ] `person_board_post` / `person_board_event` counts match 2026-11-16
      (16,407 / 7,437 plus normal growth)
- [ ] No Team 18 scheduled task is registered
- [ ] `03_Data/` artefacts are git-ignored

**Correctness**
- [ ] 482 tests pass on your machine
- [ ] Reverting the F-10 gate in `checks_1500.classify_task` makes tests fail
- [ ] Reverting the version check in `apply_status_update` makes tests fail
- [ ] Removing the `post_id` term from `queue_sort_key` makes the shuffle
      test fail
- [ ] A hand-built draft with every field present and an unapproved
      publisher is still rejected

**Honesty**
- [ ] No output anywhere prints a score, a PASS or a FAIL verdict
- [ ] Every unapproved identity in `team18_pilot.json` has a blocker string
- [ ] The 09:00 report distinguishes "new today" from "open actionable"
- [ ] A SOURCE_UNAVAILABLE person is never counted as NO_UPDATE
- [ ] The escalation rows all read SUPPRESSED_UNAPPROVED

**Gaps you should expect to find**
- [ ] T13 is not proven against the live database
- [ ] No module has been run against real Team 18 data at all
- [ ] The Sheets writer does not exist — only the write plan
- [ ] `run_checkpoint.py` has no database path; `--fixture` is the only input
