# Setup, run and verification

---

## 1. Prerequisites

| Need | Version used | Check |
|---|---|---|
| Python | 3.13 (3.12.10 also verified) | `python --version` |
| `psycopg2` | installed | `python -c "import psycopg2"` |
| `tzdata` | needed on Windows | `python -c "import zoneinfo; zoneinfo.ZoneInfo('Asia/Colombo')"` |
| `pytest` | 9.2.0 (8.4.2 also verified) | `python -m pytest --version` |
| Node.js | 22.21.1 (only for the webapp) | `node -v` |
| npm | 10.9.4 (only for the webapp) | `npm -v` |

```bash
pip install psycopg2-binary pytest tzdata
```

`tzdata` is required on Windows: without it `zoneinfo` cannot find
`Asia/Colombo`, the rules engine fails on import and no test runs.

---

## 2. Credentials

The collector reads credentials **from files at runtime**. They are never
logged, echoed, committed or written into any dataset.

| Source | File (outside the repo) | Setting | Used for |
|---|---|---|---|
| SRC-B `order_management_copy` | `<secrets dir>\omc_connection.py` (a script holding a `DB_CONFIG = {...}` block with `host`, `port`, `dbname`, `user`, `password` defaults) | `EOD_OMC_CRED_FILE` | tasks, events, identity, existing engine output |
| SRC-L `ledsone` | `<secrets dir>\ledsone_credentials.txt` (lines such as `host <value>`, `port <value>`, `database <value>`, `user <value>`, `password <value>`) | `EOD_LEDSONE_CRED_FILE` | live listing state for outcome checks |
| SRC-A `ph_dashboard` | none — MCP only | — | roster and listing changes, via the slice file |

`<secrets dir>` is `EOD_SECRETS_DIR`, defaulting to `.eod_secrets` in your user
profile folder. Never put these files inside the project. If a file is missing,
the collector stops with a message naming the setting to use; it never prints a
value.

The ambient `DATABASE_URL` is deliberately **ignored**: it times out from this
host, and pinning to the operator-supplied DSN keeps a run reproducible.
`sources.py` parses the literal defaults rather than the `os.getenv` values
for the same reason.

To relocate the credential files, set the three variables above; no code edit
is needed.

---

## 3. Run

```bash
cd <project folder>

# everything in one step: collect -> QA -> reconciliation record
python automation/run_pilot.py                    # default team
python automation/run_pilot.py --team 19          # one team from config/teams.json
python automation/run_pilot.py --all-teams        # every configured team
python automation/run_pilot.py --date 2026-11-04
```

Or step by step:

```bash
cd 04_Build
python -m collector.extract --team 19        # -> 03_Data/dataset_t19_<date>.json
cd ..
python 06_QA/run_qa.py --team 19             # -> 06_QA/qa_log_t19.json
```

Without `--team`, the team named by `default_team_id` in `config/teams.json` is
used. Output files carry the team id, so teams never overwrite each other. For
the default team only, the un-stamped names (`dataset_latest.json`,
`dataset_<date>.json`, `qa_log.json`) are also written, for readers that predate
team selection.

The team list lives in `config/teams.json`; see the README, "Teams".

### Serve the dashboard

`04_Build/webapp` is **empty in this clone** (it was committed upstream as a
link to a nested repository that was never published). The steps below need
that source from its author. Without it, use the Python team report in the
README ("Team report"), which needs no Node.js and no database login.

```bash
cd 04_Build/webapp
npm install            # first time only
npm run build
npm run start -- -p 3977
```

Open **http://localhost:3977**.

For development with hot reload: `npm run dev -- -p 3977`.

The app resolves data at `../../03_Data` and `../../06_QA`. Override with
`EOD_DATA_DIR` and `EOD_QA_DIR` if you run it from elsewhere.

---

## 4. Verification after a run

Expected healthy output (the test count grows as tests are added; this clone
has 129):

```
rules-engine tests : 129 passed
live checks        : all passed, 0 critical failures
overall            : PASS
```

The tests need no database: `python -m pytest 06_QA/tests -q`. They include
runs of the collector for every configured team against an in-memory fake
database.

`run_qa.py` checks L12 (the roster has every configured member) and L17 (the
engine's single pilot lead matches the roster lead, enforced for the pilot team
that carries `expected_staff_ids`; for any other team it only requires exactly
one lead on the roster).

Then confirm the dashboard responds:

```bash
for p in / /employees /employees/136 /tasks /listings /quality /reports /qa; do
  curl -s -o /dev/null -w "%{http_code} $p\n" "http://localhost:3977$p"
done
```

All eight routes must return `200`. Exports:

```bash
curl -s "http://localhost:3977/api/export/employees?date=2026-11-05" | head -2
```

### What a healthy run looks like today

`QA: PASS` with **0 verified completions** is the current correct result. It
means the pipeline is sound and its figures reconcile, while the evidence
needed to verify employee completion is unavailable (blockers B-01, B-02). QA
PASS is a statement about the system, not about the team.

---

## 5. Scheduling

`automation/run_pilot.py` is written but **deliberately not registered** as a
scheduled task. The PH Dashboard slice cannot refresh automatically (blocker
B-03), so an unattended daily run would silently serve a stale roster. The
script aborts when the slice is older than 3 days.

Once a read-only `ph_dashboard` DSN exists:

1. Move the slice query into `collector/extract.py` as a live query.
2. Delete the `check_slice_age` guard from `automation/run_pilot.py`.
3. Register the task to run after 09:00 SL — the listing diff lands at 01:30
   UTC and the task generator runs about 06:16 SL.

Suggested registration (run elevated, adjust the path):

```
schtasks /Create /TN "Yarl_PH_EOD_Validation_Daily" ^
  /TR "python \"<project folder>\automation\run_pilot.py\" --all-teams" ^
  /SC DAILY /ST 09:30 /RL LIMITED /F
```

A second run after 15:00 SL is needed for a final timeliness verdict, since a
run before the deadline can only report `PENDING`.

### 5.1 Google Sheets for team leads (`automation/publish_to_sheets.py`)

Gives each lead a colour-coded Google Sheet of their own team. One spreadsheet
per team, shared only with that lead. Lead-facing explanation:
`09_Documentation/LEAD_GUIDE.md`.

**What exists today:** the publisher and its tests. **Nothing is scheduled** and
nothing has been written to Google yet; the live path is untested against real
Google (tests use a fake client).

**Input.** The newest `03_Data/mcp_snapshot_<date>.json` (the no-credentials path).
The full dataset from `collector.extract` is not read yet: it has no
`proof_unverified` or `tasks_in_scope` counts, so it cannot be mapped to the same
statuses exactly. Until that adapter exists, `--run-engine` runs the engine (and
reports its failure on the sheet) but the sheet is still built from the snapshot.

**One-time setup**

1. `pip install -r requirements.txt` (adds `gspread` and `google-auth`).
2. Create a Google service account and download its key file. Keep it outside the
   project. Set `EOD_GSHEETS_CRED_FILE` to its path (never commit it).
3. Create one empty spreadsheet per team. Share each with **that team's lead and
   the service account's email only** (Editor for the service account).
4. Copy `config/sheets.example.json` to `config/sheets.json` (git-ignored) and
   paste each spreadsheet id.

**Try it safely (default, never contacts Google)**

```bash
python automation/publish_to_sheets.py --all-teams            # dry run
python automation/publish_to_sheets.py --team 19 --dry-run    # same
```

It writes `03_Data/sheets_preview_t<team>_<date>.html` (git-ignored; contains
names). Open one in a browser to see exactly what a lead will see.

**Publish for real**

```bash
python automation/publish_to_sheets.py --all-teams --live
python automation/publish_to_sheets.py --all-teams --live --run-engine
```

**Sheet layouts and rollback.** Two formats exist:

- `classic`: the original single tab with nine columns. Kept unchanged as the
  rollback target (git tag `sheets-classic-v1`, commit `656d47a`).
- `new`: a slim main tab (Person, Status, Reason, What to do next, with a
  colour icon beside each status) plus an `EOD Details` tab holding the numbers,
  with "New today", "Carried over" and "Closed today" split out.

Which one a team gets, highest priority first: `--layout classic|new` on the
command line (every team in that run), then that team's `"layout"` in
`config/sheets.json`, then the file's top-level `"layout"`, then `classic`.

**My Work sheet column (`new` layout only).** The fifth column is a link to each
person's own My Work sheet. The ids come from `03_Data/mywork_links.json`
(git-ignored; `{"links": {"<staff_user_id>": "<spreadsheet id>"}}`), built from
`staging_ai.ph_sheet_link` (`kind = 'PERSON'`) joined through
`staging_ai.ph_holder_staff_map` (`ph_staff_user_id` to `staff_id`). 21 of the 23
people have one (the other 2 have no staff-record link and show a blank). Refresh
the file when people or sheets change; a missing file just leaves the column
blank. The tool shares nothing: a lead without access to a person's sheet sees
Google's "Request access" page. Use `--links <file>` for a different file.

**Rollback:** run `python automation/publish_to_sheets.py --all-teams --live
--layout classic` (or set the team's `"layout": "classic"` and run normally).
It rewrites the main tab in the old format, clears the `EOD Details` tab and
marks it "not used" (it is never deleted), and removes the new formatting. To
return to the exact old code, check out the `sheets-classic-v1` tag. Tested
against real Google on the pilot sheet (team 19): new, back to classic, new.

**Failure behaviour.** If the data file is missing or unreadable, older than
`--max-snapshot-age-hours` (default 36; skipped when `--date` is given), or the
engine run fails, the data rows are left alone and only the top banner turns red:
`Update failed at <time>: <reason> Showing data from <last good time>.`
Exit code 1. Other exit codes: 0 ok, 2 setup or usage error.

**Scheduled run without Claude (Monday to Friday, 09:30 and 15:30 Sri Lanka time).**
The scheduled command is `python automation\run_scheduled.py`. It has two steps:

1. **Capture** (`automation\capture_snapshot.py`): runs the read-only queries from
   `04_Build/collector/mcp_snapshot_queries.sql` straight against `staging_ai`
   and saves `03_Data/mcp_snapshot_<work date>.json` (and refreshes
   `03_Data/mywork_links.json`). Nothing is saved unless the people, groups and an
   independent task total all agree, so a bad capture never replaces a good file.
2. **Publish** (`publish_to_sheets.py --all-teams --live`): updates every team's
   sheet from that snapshot.

Work date: before 12:00 Sri Lanka time, the previous working day's closing
picture (Monday shows Friday; the banner adds "work date YYYY-MM-DD"); from 12:00,
today. The 15:30 run is the one to trust for the day. There is no holiday
calendar: a public holiday still runs and shows the previous working day.

If the capture or the database fails, every sheet's top banner turns red with a
plain reason ("Database credentials are not set up on this machine." / "The task
database could not be reached.") and the last good rows stay. Each run appends one
line (counts and reasons, never names) to `%LOCALAPPDATA%\yarl_eod_publish.log`.

**What the machine needs:** Windows, on at the run times, Python with
`requirements.txt`, the project folder (with `config/sheets.json`,
`config/teams.json`), `EOD_GSHEETS_CRED_FILE`, and the `staging_ai` connection
script (`omc_connection.py` in `~/.eod_secrets`, or `EOD_OMC_CRED_FILE` /
`EOD_SECRETS_DIR`) with network access to that database. It does **not** need the
PH Dashboard (B-03) or the ledsone credentials: the snapshot path only reads
`staging_ai`.

**Try it:** `python automation\run_scheduled.py --dry-run` (captures and builds
local previews, never writes to Google; add `--force` on a weekend or `--date
YYYY-MM-DD` for a specific day). **Schedule it:** `powershell
-ExecutionPolicy Bypass -File automation\schedule_task.ps1` **only prints** the
`Register-ScheduledTask` block (one task, two triggers, set to run when next
available if the PC was off, and only while you are logged on) and checks the
time zone, the Google key variable, `config\sheets.json` and whether the database
connection script exists; you run the printed block yourself. Not yet tested
against the real database: this machine has no connection script.

---

## 6. Access and deployment policy

- **Not deployed publicly.** The app binds to localhost. Publishing it
  requires written authorisation.
- PostgreSQL access is read-only, enforced twice: the session is opened
  `READ ONLY`, and `assert_read_only` rejects any statement that does not
  begin with `SELECT`/`WITH` or that contains a mutating keyword as a
  standalone word. Eight mutating statements are covered by tests.
- The browser never contacts a database; it renders a server-side snapshot.
- Sheet permissions are not bypassed and Discord is not scraped.
- QA annotations stay in `06_QA/`, separate from source records.

---

## 7. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ZoneInfoNotFoundError: ... 'Asia/Colombo'` on import or in pytest | Windows has no time-zone database. `pip install tzdata`. |
| `credential file not found: ... set EOD_..._CRED_FILE` | Create the file under your secrets folder, or point the named setting at it. See "Credentials". |
| `unknown team id N; configured: [...]` | The id is not in `config/teams.json`; add the team or pass a configured id. |
| `TeamConfigError: team N must have exactly one lead` (or duplicate id / person) | Fix the entry in `config/teams.json`; the message names the rule. |
| A team's listing figures read `NOT_VERIFIED` | The manual `ph_dashboard_slice.json` has no capture for that team. Re-capture it; the figures are unknown, not zero. |
| A person is `UNMAPPED` | No `staging_ai.ph_holder_staff_map` row bridges their `staffUserId`; nothing can be read for them. Not zero work. |
| `SRC-B ... is unavailable` | VPN/DSN. Confirm the connection script's host is reachable. |
| `ReadOnlyViolation: ... keyword 'create'` | A query contains a mutating keyword as a whole word. Identifiers such as `created_at` are fine by design. |
| `invalid input syntax for type json` | A jsonb column was passed to a string function. Cast with `::text` first. |
| `No dataset at ... dataset_latest.json` | Run the collector before starting the dashboard. |
| Dashboard shows an old date | `npm run start` serves a build; the dataset is read per request, so just re-run the collector and reload. |
| `ABORTED: PH Dashboard slice is N days old` | Re-capture the slice via MCP, or pass `--allow-stale-slice` knowingly. |
