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
