# Setup, run and verification

---

## 1. Prerequisites

| Need | Version used | Check |
|---|---|---|
| Python | 3.13 | `python --version` |
| `psycopg2` | installed | `python -c "import psycopg2"` |
| `pytest` | 9.2.0 | `python -m pytest --version` |
| Node.js | 22.21.1 | `node -v` |
| npm | 10.9.4 | `npm -v` |

```bash
pip install psycopg2-binary pytest
```

---

## 2. Credentials

The collector reads credentials **from files at runtime**. They are never
logged, echoed, committed or written into any dataset.

| Source | File | Used for |
|---|---|---|
| SRC-B `order_management_copy` | `C:\Users\LED 222\Downloads\temp_user new-Server.py` (the `DB_CONFIG` literal defaults) | tasks, events, identity, existing engine output |
| SRC-L `ledsone` | `C:\Users\LED 222\Downloads\credintials.txt` | live listing state for outcome checks |
| SRC-A `ph_dashboard` | none — MCP only | roster and listing changes, via the slice file |

The ambient `DATABASE_URL` is deliberately **ignored**: it times out from this
host, and pinning to the operator-supplied DSN keeps a run reproducible.
`sources.py` parses the literal defaults rather than the `os.getenv` values
for the same reason.

To relocate the credential files, edit `OMC_SCRIPT` and `LEDSONE_CRED` at the
top of `04_Build/collector/sources.py`.

---

## 3. Run

```bash
cd "C:\Users\LED 222\Yarl_PH_EOD_Validation"

# everything in one step: collect -> QA -> reconciliation record
python automation/run_pilot.py
python automation/run_pilot.py --date 2026-11-04
```

Or step by step:

```bash
cd 04_Build
python -m collector.extract                  # -> 03_Data/dataset_<date>.json
cd ..
python 06_QA/run_qa.py                       # -> 06_QA/qa_log.json
```

### Serve the dashboard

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

Expected healthy output:

```
rules-engine tests : 62 passed
live checks        : 15/15 passed, 0 critical failures
overall            : PASS
```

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
  /TR "python \"C:\Users\LED 222\Yarl_PH_EOD_Validation\automation\run_pilot.py\"" ^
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
| `SRC-B ... is unavailable` | VPN/DSN. Confirm the connection script's host is reachable. |
| `ReadOnlyViolation: ... keyword 'create'` | A query contains a mutating keyword as a whole word. Identifiers such as `created_at` are fine by design. |
| `invalid input syntax for type json` | A jsonb column was passed to a string function. Cast with `::text` first. |
| `No dataset at ... dataset_latest.json` | Run the collector before starting the dashboard. |
| Dashboard shows an old date | `npm run start` serves a build; the dataset is read per request, so just re-run the collector and reload. |
| `ABORTED: PH Dashboard slice is N days old` | Re-capture the slice via MCP, or pass `--allow-stale-slice` knowingly. |
