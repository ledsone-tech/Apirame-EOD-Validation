# Proof pack — Apirame (312) QA, 2026-11-06

**As of:** 2026-11-06 13:44:54 Asia/Colombo  
**Validator:** Apirame (312) — validate / verify only  
**Source:** `order_management_copy` (PostgreSQL 18.6), read-only SELECT (session READ ONLY + statement screening)  
**Sanitised:** no credentials, tokens, sheet-feed keys, DSNs or host addresses; Sheet ids reduced to fingerprints

One evidence report per BP task from the 2026-11-06 validation run. Every figure
was read from the live system at the timestamp above; nothing is transcribed
from an earlier run without being re-read.

| Task | QA result | Report |
|---|---|---|
| BP-59557 | OK | [BP-59557_problem_card_validation.md](BP-59557_problem_card_validation.md) |
| BP-59559 | PASS | [BP-59559_eod_jobs_validation.md](BP-59559_eod_jobs_validation.md) |
| BP-60417 | PASS | [BP-60417_section11_parts1-3_validation.md](BP-60417_section11_parts1-3_validation.md) |
| BP-63089 | PASS | [BP-63089_daymark_path_reconciliation.md](BP-63089_daymark_path_reconciliation.md) |
| BP-93897–BP-93901 | 4 PASS, 1 REVIEW | [BP-93897-93901_individual_daymark_notices.md](BP-93897-93901_individual_daymark_notices.md) |
| BP-93902 (team) | PASS | [BP-93902_team_daymark_notice.md](BP-93902_team_daymark_notice.md) |
| BP-94116 + related notices | mixed — see report | [BP-94116_notice_closure_assessment.md](BP-94116_notice_closure_assessment.md) |
| BP-63290 | **PARTIAL** — checks 1–2 PASS, 3–4 PENDING | [BP-63290_daily_pack_status.md](BP-63290_daily_pack_status.md) · [earlier morning snapshot](BP-63290_daily_pack_partial.md) |

## Reproducing

```bash
py -3 06_QA/validate_bp63290_pack.py    # BP-63290 / BP-59559 pack
py -3 06_QA/verify_daymark_path.py      # BP-63089 sheet day-mark path
py -3 06_QA/verify_daymark_notices.py   # BP-93897-93902 notices + BP-63290 status
py -3 06_QA/collect_proof_pack.py       # regenerates this pack
```

All three are read-only: SELECT only, session `READ ONLY`, with every statement
screened for mutating keywords before execution.

## Sanitisation statement

This pack is published to a **private** company repository. Even so:

* **Sheet ids are redacted** to a short fingerprint. The pilot My Work sheets
  carry link-based sharing, so a full id functions as an access token. The
  validated claim is the MATCH against the id issued in the BP-75540 notice.
* **No sheet-feed keys** (Apps Script / Supabase `?k=…` parameters) appear
  anywhere in this pack. Those keys grant access to a person's feed.
* **No credentials, tokens, passwords, pgpass paths, DSNs or host addresses.**
* **No screenshots of employee sheets** — they would carry other employees'
  task content and leader comments.
* Employee data is limited to work identity (staff id, name) and the day-mark
  fields actually under validation.

## Scope

QA and evidence only. No production data was modified, no permission changed,
no development fix made, and nothing was written to any employee's Sheet.

## Known limitation on this run

The validation ran under the project's existing read-only connector rather than
authenticating as the `apirame_ro` role, because that role's password is held
on the WA box and is not available on this machine. The role's grants were
verified independently: SELECT on all 11 evidence tables, and
INSERT/UPDATE/DELETE false on every one. Re-running under `apirame_ro` once the
password is handed over would close this gap.
