# Checkpoint configuration: one file, three languages

| | |
|---|---|
| Source of truth | `config/team18_pilot.json` |
| Reader and validator | `04_Build/collector/checkpoints.py` |
| Apps Script copy | `09_Documentation/team18_checkpoint_config.gs` — **generated** |
| Generator | `automation/generate_gs_checkpoint_config.py` |
| Tests | `06_QA/tests/test_checkpoints.py`, `test_gs_checkpoint_config.py`, `test_checkpoint_config_gs_suite.py`, `06_QA/tests/gs/test_checkpoint_config_gs.js` |

## What changed and why

The 09:00 cutoff, the 15:00 EOD deadline, the Asia/Colombo zone and the
30-day task-history window were literals in eight places:

| Where | Was |
|---|---|
| `09_Documentation/team18_0900_checkpoint.gs` | `CUTOFF_HOUR = 9`, `CUTOFF_MIN = 0`, `TZ = 'Asia/Colombo'`, `TEAM_ID = 18` |
| `09_Documentation/team18_1500_eod.gs` | `EOD_HOUR = 15`, `EOD_MIN = 0` |
| `09_Documentation/team18_sheet_setup.gs` | `TZ = 'Asia/Colombo'` |
| `09_Documentation/team18_queue_request.gs` | `'Asia/Colombo'` ×2 |
| `04_Build/collector/rules.py` | `EOD_DEADLINE = time(15, 0)`, `SL = ZoneInfo(...)` |
| `04_Build/collector/assignment_facts.py` | `TIME '09:00'`, `AT TIME ZONE 'Asia/Colombo'` |
| `04_Build/collector/task_grain_queries.sql` | `INTERVAL '30 days'` |
| `automation/capture_snapshot.py` | `DEADLINE = time(15, 0)`, `MORNING_CUTOFF = time(12, 0)`, `TIME '15:00'` |
| `automation/run_live_checkpoint.py`, `run_checkpoint.py`, `run_0900_mywork.py`, `load_real_0900.py` | `time(9, 0)` / `time(15, 0)` |
| `automation/issue_task_ids.py` | `TEAM_ID = 18` |

Eight copies of a business rule drift, and they drift quietly, because each
copy keeps working. The specific failure this guards against: move the
checkpoint to 09:30 in Python and the spreadsheet script keeps pinning its
snapshot to 09:00, with both reports claiming to be *the* 09:00 reading.

## The settings

```json
  "timezone": "Asia/Colombo",
  "assignment_checkpoint": "09:00",
  "eod_checkpoint": "15:00",

  "windows": {
    "work_date_morning_cutoff": "12:00",
    "task_history_lookback_days": 30,
    "recent_engine_output_lookback_days": 7
  }
```

The first three keys were **already in the file** and nothing read them.
`windows` is new.

| Key | Default | What it governs |
|---|---|---|
| `timezone` | `Asia/Colombo` | every day boundary, every cutoff, the spreadsheet's own zone |
| `assignment_checkpoint` | `09:00` | the instant the assignment snapshot is pinned to; the `new_before` / `new_after` split; what `late_arrivals` calls late |
| `eod_checkpoint` | `15:00` | the deadline an update is measured against; the event bound in the capture queries |
| `windows.work_date_morning_cutoff` | `12:00` | before it, an automatic work date is the previous working day; from it, today |
| `windows.task_history_lookback_days` | `30` | how far back the task-grain event window reaches |
| `windows.recent_engine_output_lookback_days` | `7` | how much existing engine output is shown for reconciliation |

### Validation

`collector.checkpoints.load()` raises `CheckpointConfigError` — naming the
file and the key — for a missing file, unreadable JSON, a missing key, a
time that is not 24-hour `HH:MM`, a zone this machine cannot resolve, a
lookback outside 1–3650 days, or an assignment cutoff that is not strictly
before the EOD deadline. There is **no silent fallback**: a run that quietly
used 09:00 because the file said `"9am"` would publish a snapshot nobody
could reproduce, and this project does not state figures it cannot evidence.

## What is deliberately NOT configurable

| | Why |
|---|---|
| The run keys `ASSIGNMENT_0900`, `EOD_1500` | They are in the `Daily Archive Index` of every published day. A run key identifies a run; it does not describe its clock. Move the cutoff to 09:30 and the morning key still reads `ASSIGNMENT_0900`, or `--recover-archive` and the duplicate guard stop matching their own history. |
| The approved column headings — `New By 09:00`, `Updates Verified by 09:00`, `Minutes After 09:00` | Those fifteen columns are the approved shape of the tab. A historical report has to keep reading the way it read on the day. The *computation* behind them follows the configuration; their names are a published contract. |
| `04_Build/collector/dev_fixture.py` | A fixture. Its `09:00` strings are the data of a test case, not a business rule anyone sees. Wiring them to the live configuration would make the fixtures change meaning whenever the configuration did, which is the opposite of what a fixture is for. `test_the_development_fixture_keeps_its_own_literals` exists so the next audit does not report it as a finding. |
| Employee display labels in the `.gs` `ROSTER` | They differ from the JSON (`Abinayaa`/`Abinaya`, `SATHIYASIVAM YATHUSHAN`/`Yathushan`) and are what a lead reads on the tab; renaming a column value would change a historical report. The **staff ids** are the business fact and are asserted equal to the configured roster by `test_the_apps_script_roster_is_the_configured_roster`. |

## SQL: validated placeholders, not string formatting

Two kinds of value reach the queries, and they are handled differently.

**Bound parameters**, where the query is executed by this code:

```sql
-- assignment_facts.ASSIGNMENT_COUNTS_SQL
((DATE %(work_date)s) + %(cutoff_time)s::time)::timestamp
  AT TIME ZONE %(tz)s AS cutoff
```

`live_team18.query_params()` is the one builder of `cutoff_time`, `tz` and
`staff_ids`, so a call site cannot forget one and leave a query half
configured.

**Validated placeholders**, where the file is also pasted into a psql or MCP
session by hand and a bind parameter would have nothing to bind to:

```sql
-- task_grain_queries.sql, mcp_snapshot_queries.sql
AND e.at >= (DATE '<WORK_DATE>' - INTERVAL '<LOOKBACK_DAYS> days')
AND e.at <  (DATE '<WORK_DATE>' + TIME '<EOD_CUTOFF>') AT TIME ZONE '<TZ>'
```

`checkpoints.fill_windows()` substitutes `<CUTOFF>`, `<EOD_CUTOFF>`, `<TZ>`
and `<LOOKBACK_DAYS>`. It writes **only values it produced and
re-validated** — an `HH:MM` that matches the time pattern, an integer inside
the lookback bounds, a zone name `ZoneInfo` resolved and that contains no
quote. No caller-supplied text reaches the statement through it, so there is
no injection path. `capture_snapshot.fill()` chains it with its own existing
checks on `<WORK_DATE>` (a `\d{4}-\d{2}-\d{2}` full match) and
`<STAFF_USER_IDS>` (integers only).

```
python -c "import sys; sys.path.insert(0,'04_Build'); \
  from collector import checkpoints as c; \
  print(c.fill_windows(open('04_Build/collector/task_grain_queries.sql').read()))"
```

## Changing a value

1. Edit `config/team18_pilot.json`.
2. `python automation/generate_gs_checkpoint_config.py --write`
3. `python -m pytest 06_QA/tests -q`
4. `python automation/run_live_checkpoint.py --checkpoint 0900` (dry run) and
   read the `cutoff` line.
5. **Apps Script is a separate, human deployment.** Paste
   `team18_checkpoint_config.gs` into the Apps Script project. Until that is
   done the spreadsheet's own scripts keep the previous values, and the two
   sides disagree. `09_Documentation/TEAM18_APPS_SCRIPT_INSTALL.md` covers
   the install; the scripts are **not installed on the live sheet** today.
6. **The Windows schedules carry the clock too.** `--checkpoint 0900` keeps
   working whatever the cutoff is, but the *trigger* is 09:00 in Task
   Scheduler. Moving the cutoff without moving the trigger leaves every run
   `LATE (after the cutoff)`. Re-register with
   `automation/install_live_checkpoint_tasks.ps1`.

Steps 5 and 6 are production changes and need their own authorisation.

## BLOS / `staging_ai.engine_config`: a separate dependency

Checked read-only on 2026-11-20. `staging_ai.engine_config` is a live
602-key configuration table and it holds an EOD cutoff:

```
eod_time_task_cutoff   15:00    updated 2026-11-04
eod_time_list_ready    08:00
eod_time_approval_close 16:00
```

Three findings:

1. **`extract.py` was reading a key that does not exist.** It asked for
   `eod_deadline_sl`, which is absent from all 602 keys, so it always fell
   through to the literal `15:00` while reporting
   `"engine_config.eod_deadline_sl not found"`. It now asks for both names,
   prefers the explicit one if it is ever added, falls back to the
   **approved** value in `config/team18_pilot.json` rather than a literal,
   and states which it used in `eod_deadline_source`. It also says
   `DISAGREES` if the database value differs from the approved one.
2. **There is no key for the 09:00 assignment cutoff, and none for the
   task-history lookback.** So `engine_config` cannot be the source of
   truth for this project's checkpoints even if it were authorised for it;
   two of the four values are simply not there.
3. **A checkpoint must not depend on the database for its own cutoff.** On
   2026-11-20 the 09:00 run was refused by that database
   (`too many connections for role "ops_admin"`). A cutoff read from
   `engine_config` would have been unavailable exactly when the checkpoint
   needed it most, and the run would have had no cutoff to pin its snapshot
   to. The repository file is readable with no network at all.

So the repository file stays authoritative, `engine_config` stays an
observed cross-check in `extract.py`, and adopting it as the source of truth
is a **separate, later dependency**: it needs the two missing keys added and
a recorded approval, in the same `approved_by` / `approved_at` shape the rest
of `team18_pilot.json` uses.

## Known residuals

Values still literal, deliberately, with the reason:

| Where | Value | Why it is left |
|---|---|---|
| `04_Build/collector/extract.py`, `mywork_sheet.py`, `publish_requests.py` | `'Asia/Colombo'` in SQL text and docstrings | `extract.py` is the older snapshot path and is not on the checkpoint's critical route. Parameterising ~30 further query sites is a large diff for no behavioural gain; `test_no_checkpoint_script_hard_codes_the_zone` and the `task_grain_queries.sql` assertion cover the paths the checkpoints use. |
| `04_Build/collector/checks_0900*.py`, `late_arrivals.py`, `escalation.py` | `09:00` / `15:00` inside column names and operator-facing prose | Published column names and report text. See "not configurable" above. |
| `09_Documentation/team18_0900_checkpoint.gs` | `HOLIDAYS = []` | Already an empty list at the top of the script, meant to be edited there. Adding a holiday calendar to the JSON would be placeholder prep for a rule nobody has approved. |
| `04_Build/collector/rules.py` | `POLL_UNCERTAINTY = 31 minutes` | A measured property of the My Work poller, not a business decision. |
| `04_Build/collector/task_queue.py`, `capture_snapshot.py` | `weekday() < 5` | Mon–Fri. A working-week calendar is a different, unapproved question from a checkpoint time. |
