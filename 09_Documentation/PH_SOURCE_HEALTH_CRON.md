# The daily PH source health check — operating notes

`GET /api/cron/ph-source-health/` on
<https://yarl-eod-validation-preview.vercel.app>. One Vercel Cron Job,
once a day, read-only. Contract: `CONTRACT.md` §1.36.

---

## What it tells you

One line per PH team — 18 Utharsika, 19 Thuwaraga, 20 Renuha, 22 Jubista,
23 Jasmini — answering: **is the approved workbook configured, reachable
with this deployment's credential, and does it carry EOD rows for the last
working day?**

| `state` | Means | What to do |
|---|---|---|
| `FRESH` | the newest work date is on or after the previous working day | nothing |
| `STALE` | readable, but behind — `days_behind` says by how much | ask why the evening EOD run did not write; check `reason_kind` first, `SHAPE` means a header moved, not a missed run |
| `UNAVAILABLE` | the read failed — read `reason_kind` before anything else | see the table below |
| `NOT_CONFIGURED` | no usable workbook id for this team; **no request was made** | fix `DEPARTMENT_EOD_SHEETS_JSON`; `config_status` says whether it is absent, invalid or claimed by two teams |

`reason_kind`, when the read failed:

| Kind | Means | It is **not** evidence that |
|---|---|---|
| `AUTH` | this deployment could not authorise a Google client at all | any workbook is broken — if every unavailable team says `AUTH`, the credential is the suspect |
| `QUOTA` | Google answered with a rate/quota error | the workbook is unhealthy. **Re-check before acting.** |
| `ACCESS` | Google refused or could not find it (403/404) | — the id is wrong, or the document is not shared with the deployment's credential |
| `TRANSPORT` | the request did not complete | anything about the data |
| `SHAPE` | the workbook opened but no work date could be read | the run did not happen — a renamed header does this, and `EOD Summary` has been renamed once (`Summary Key` → `Employee Key`) |

### Read `status`, not the HTTP code

`200` means **the check ran**. It does not mean the sources are healthy.
A quota failure on all five teams is still a `200`, with
`status: ATTENTION` and `exit_code: 4`. The body carries that warning in
`http_200_means`, so nobody has to remember it.

`exit_code` uses `CONTRACT.md` §5.1's vocabulary: `0` ok, `2` the
deployment is synthetic and checked nothing, `3` a human is owed an action
(stale or unconfigured), `4` a source was unavailable.

---

## Calling it by hand

```bash
# The secret is in the Vercel project, not in this repository.
curl -sS -H "Authorization: Bearer $CRON_SECRET" \
  https://yarl-eod-validation-preview.vercel.app/api/cron/ph-source-health/
```

```bash
# Ask Vercel to fire the registered schedule now (CLI 65+):
vercel crons run /api/cron/ph-source-health/
```

Locally, through the real URLconf and the real workbooks:

```bash
# read-only; reads five workbooks, one tab each
DEPARTMENT_EOD_SOURCE=live \
DEPARTMENT_EOD_SHEETS_FILE=~/.eod_secrets/department_eod_sheets.json \
CRON_SECRET=<any 16+ characters> \
python manage.py runserver   # then curl the path above against 127.0.0.1:8000
```

Expect `401` on a wrong or absent bearer token, `503` if `CRON_SECRET` is
unset or shorter than 16 characters, and **`403` on `POST`, `PUT`, `PATCH`
and `DELETE`** — Django's CSRF middleware refuses an unsafe method before
the view is reached, so the view's own `405` never gets to answer in
production. Measured 2026-12-10.

**Never put the secret in a URL.** A query string is recorded verbatim in
Vercel's request log and Django's access log. The endpoint refuses to read
a token from one, and the first production smoke test proved why by leaking
the live secret into the log while demonstrating that refusal — it had to be
rotated. Use the `Authorization` header; headers are not logged.

---

## The schedule, and what may NOT be claimed about it

```json
"crons": [{ "path": "/api/cron/ph-source-health/", "schedule": "30 0 * * *" }]
```

`30 0 * * *` is **00:30 UTC**, which is **06:00 Asia/Colombo** all year —
Vercel cron expressions are always UTC and Asia/Colombo has no daylight
saving.

On the **Hobby** plan (verified against Vercel's documentation
2026-12-10):

* crons may run **once per day**; a more frequent expression *"will fail
  during deployment"*;
* scheduling precision is **per-hour, ±59 minutes**. A job set for 06:00
  may fire anywhere up to 06:59. **Do not claim exact-time execution**;
* crons fire on **production deployments only**;
* the limit on the *number* of crons is 100 per project, not two.

Changing the time means editing `vercel.json` and redeploying.

---

## Setting or rotating the secret

`CRON_SECRET` is read from the **deployment's own copy, captured at build
time**. Editing the variable changes nothing until the next deployment —
which is how an endpoint answers `401` to every scheduled call while the
dashboard shows the right value.

```bash
vercel env rm CRON_SECRET production          # if rotating
vercel env add CRON_SECRET production         # paste 32+ random characters
vercel deploy --prod                          # REQUIRED: the old build keeps the old copy
```

Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
Never paste it into this repository, a commit message, or an evidence
file.

---

## What it does not do, and cannot

* **No write of any kind.** No Sheet cell, no database row, no task, and
  **not the page cache** — writing a one-tab reading under a team's cache
  key would leave the PH Workspace rendering empty panels for up to a day.
  There is no code path from this endpoint to `sheet_writer`,
  `task_delivery` or any publisher, and two tests assert it from the
  module's own syntax tree.
* **No score, rank, PASS or FAIL, and no statement about any person.** A
  `STALE` source is a fact about a workbook.
* **No durable run record.** There is no writable store in this
  deployment: the role is `apirame_ro`, `CONTRACT.md` §3.1 forbids writing
  to a source system, and the serverless filesystem does not outlive the
  request. The only evidence is **Vercel's execution logs** — bounded
  retention, operational, **not an audit store** — and the answer the
  caller holds. Nothing here may be read as persistent run history.
* **It did not touch any existing automation.** No Windows scheduled task,
  no publisher, no gate, no schedule. `vercel.json`'s function block is
  byte-identical to the one production already ran on.

---

## Where to look when it misbehaves

```bash
vercel logs <deployment-url>                       # runtime logs
vercel inspect <deployment-url>                    # which build is live
vercel crons list                                  # what is registered (CLI 65+)
```

The log lines to look for, neither of which carries the secret:

```
ph-source-health ran: status=... exit_code=... counts={...} agent='vercel-cron/1.0'
ph-source-health rejected an unauthorised request (agent=...)
ph-source-health refused: the cron secret is not usable.
```

`agent='vercel-cron/1.0'` is how a real scheduled invocation is told from
a manual smoke test. It is **evidence, not authorisation**: it is
trivially spoofable and a request carrying it with no token is still a
`401`.
