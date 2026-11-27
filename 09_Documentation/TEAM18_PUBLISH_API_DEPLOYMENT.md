# Team 18 Publishing API — deployment and rollback

**Status on 2026-11-19: NOT DEPLOYED.** No Vercel project was created, no
origin exists, and `PH_PUBLISH_API_URL` has no value. Everything below is
the prerequisite list and the procedure, written so the deployment can be
done in one sitting once the blockers clear.

Nothing here has been exercised against a live host. The only connectivity
evidence that exists is over loopback TLS with a self-signed certificate —
see **Verified** below.

---

## 1. What exists

| Component | File | State |
|---|---|---|
| Decision logic | `04_Build/collector/*` | unchanged; the one source of rules |
| Stdlib server | `automation/publish_api.py` | works; loopback TLS verified |
| FastAPI app | `api/index.py` | works; loopback TLS verified |
| Apps Script client | `09_Documentation/team18_queue_publish.gs` | installed items appear in the single `Task Queue` menu |
| Tests | `06_QA/tests/test_publish_api*.py`, `06_QA/tests/gs/` | 1323 Python pass / 5 skipped; 112 Apps Script checks pass |

The FastAPI conversion is a **transport swap only**. `health()`,
`validate_task()` and `publish_task()` in `publish_api.py` are
transport-free, so `api/index.py` re-exposes them. No rule, gate or
idempotency check was reimplemented. If you are about to add a rule to
`api/index.py`, it belongs in `collector` instead, where the 17:45 and
08:30 schedules will also honour it.

---

## 2. Blockers — none of these can be cleared from this machine

### 2.1 No least-privilege PostgreSQL role

Audited read-only on 2026-11-19 against `order_management_copy` as the
configured role:

```
connected as : ops_admin        superuser=False
staging_ai table         SELECT INSERT UPDATE DELETE
person_board_post          YES    YES    YES    YES
person_board_event         YES    YES    YES    YES
person_sheet_position      YES    YES    YES    YES
task_gate_log              YES    YES    YES    YES
ph_holder_staff_map        YES    YES    YES    YES
sub_team_member            YES    YES    YES    YES
EXECUTE fn_task_submit               YES
EXECUTE fn_job_person_sheet_feed_v2  YES
```

`~/Downloads/ordermanagement.txt` supplies the **same** `ops_admin` role,
so it is not an alternative.

The specific danger, which is worse than "not least privilege": `ops_admin`
holds `UPDATE` on `ph_holder_staff_map`. That is the table whose
`confirmed_at` column **is** the B-07 publisher authorisation. An
internet-facing endpoint backed by this role could write its own standing
authorisation and then publish under it. The authorisation check and the
credential that can forge it must not be on the same side of the network
boundary.

**Needed:** `apirame_ro` (or equivalent) with `SELECT` on the six tables
and `EXECUTE` on `fn_task_submit` only — explicitly **no** INSERT, UPDATE
or DELETE, and **no** rights on `ph_holder_staff_map`. From WA / Rajiv.

`api/index.py` enforces this: `least_privilege_blockers()` refuses to
enable publishing while the DSN role is in `FORBIDDEN_DSN_ROLES`
(`ops_admin`, `postgres`, `root`, `admin`).

### 2.2 No serverless-compatible Google credential

The current mechanism is a **personal user OAuth refresh token**:

```
~/.eod_secrets/gsheets_token.json
  keys   : account, client_id, client_secret, expiry, refresh_token,
           token, token_uri, scopes, universe_domain
  scopes : https://www.googleapis.com/auth/spreadsheets
```

A browser login by the Apirame account grants **that browser session**
access. It does not grant a server anything. Shipping this file to Vercel
would give the function a human being's Google identity, with
`spreadsheets` scope over every sheet that account can reach — not just
Team 18's — and the refresh token would sit in a third-party environment
store indefinitely.

**Needed:** a Google **service account**, its key held as an environment
variable, and the Central Task Queue plus the five My Work sheets shared
to its address with the narrowest role that works (Editor on the queue
only, Viewer on the five feeds). `api/index.py` already accepts it as
`EOD_GSHEETS_SA_JSON` and materialises it at cold start.

### 2.3 No shared rate-limit store

`RATE_LIMIT_BACKEND=memory` counts per instance. Vercel runs many
instances, so the configured `/publish 6 per 300s` would become *6 per
instance*. `least_privilege_blockers()` therefore refuses to enable
publishing on the memory backend, and `SharedRateLimiter.check()` raises
`NotImplementedError` rather than silently degrading.

**Needed:** an Upstash/Redis URL as `RATE_LIMIT_REDIS_URL`, plus the
backend wired into `SharedRateLimiter`.

### 2.4 B-07 standing publisher authorisation is absent

Verified read-only, not assumed:

```
ph_holder_staff_map, staff_id 136 -> confirmed_at IS NULL
config/team18_pilot.json          -> approved_by null, approved_at null
~/.eod_secrets/team18_delivery.json -> enabled false, approved_by null
```

**This is one signature, not a per-task step.** `enabled` + `approved_by`
is a *standing* flag: once set, every eligible task publishes with no
further supervisor involvement. The per-task friction came from
`automation/publish_one_approved_task.py`, which was written for a single
recovery and is **not** the model for normal operation. Removing per-task
approval needs no code change.

**Needed:** WA / Rajiv to confirm the identity mapping (`confirmed_at` for
staff 136), and Suman's one-time `approved_by`. Neither can be written
from here: it would be fabricating an approval, and it is a production
write.

### 2.5 Hosting: plan and data-residency

The only available account is `apiramedigit-labs-projects`, **Hobby plan**.
Two separate questions:

1. **Plan terms.** Vercel's Hobby plan is for non-commercial use. I could
   not retrieve the exact clause through the documentation index, so
   confirm it at <https://vercel.com/docs/limits/fair-use-guidelines> and
   the plan page before relying on it. A Team 18 production publishing
   endpoint is company use.
2. **Staff data would leave this machine.** A deploy uploads the project
   files, and the API cannot function without these:

   | File | Contents | Tracked? |
   |---|---|---|
   | `config/team18_pilot.json` | 15 staff-name labels, 5 `staff_id`s | **git-tracked** |
   | `config/team18_mywork_sources.json` | 5 staff names, 5 `staff_id`s, **5 spreadsheet ids** | git-ignored |

   `CLAUDE.md` forbids committing "credentials, spreadsheet ids, staff
   names". Deploying them to a personal third-party account is a wider
   disclosure than committing them, and the second file is git-ignored
   *because* of that rule — yet `_MyWorkSheets` needs it to confirm
   delivery.

   **This needs an explicit decision before any deploy**, and ideally a
   company-owned account. A mitigation exists — move both files to
   environment variables so they live in Vercel's encrypted store rather
   than the deployment bundle — but it is still staff data in a personal
   account.

---

## 3. Deployment procedure (for when 2.1–2.5 clear)

Run from the repo root. Replace nothing with a guess; if a value is not to
hand, stop.

```bash
# 1. Isolated project. Never touch openclaw or any existing project.
vercel link --yes --project team18-eod-publish-api \
            --scope <company-team-slug>

# 2. Secrets, one at a time, production only. Values are pasted at the
#    prompt and never appear in a command line or a shell history.
vercel env add EOD_PUBLISH_API_TOKEN  production
vercel env add TEAM18_DELIVERY_JSON   production   # inline delivery config
vercel env add EOD_GSHEETS_SA_JSON    production   # service-account key
vercel env add RATE_LIMIT_REDIS_URL   production
vercel env add RATE_LIMIT_BACKEND     production   # value: shared
#    ALLOW_PUBLISH is deliberately NOT set yet.

# 3. Deploy with publishing disabled.
vercel deploy --prod

# 4. Authenticated health check against the real origin.
curl -sS https://<origin>/health -H "Authorization: Bearer $TOKEN" | jq
```

Step 4 must show `"publishing_enabled": false`, an empty
`"unconfigured"`, and `"deployment_blockers": []`. If `deployment_blockers`
is non-empty, the role or the limiter is still wrong — fix that, do not
proceed.

Only then:

```bash
vercel env add ALLOW_PUBLISH production    # value: 1
vercel deploy --prod
```

Finally set, in the spreadsheet's **Extensions → Apps Script → Project
Settings → Script Properties**:

```
PH_PUBLISH_API_URL    https://<origin>      # origin only, no path, no trailing slash
PH_PUBLISH_API_TOKEN  <the rotated token>
```

The `.gs` client strips trailing slashes and builds `origin + path`, and
refuses any URL that is not `https://`.

### `vercel.json`

Not written yet, deliberately — the runtime and region depend on the host
decision. It will need the Python runtime for `api/index.py` and
`psycopg[binary]` plus `gspread`/`google-auth` in a requirements file
scoped to the function.

---

## 4. Verification checklist

Each line needs its own evidence. Do not infer one from another.

| # | Check | How | Evidence required |
|---|---|---|---|
| 1 | HTTPS reachable | `curl https://<origin>/` | 200, no token |
| 2 | Auth rejects | `curl /health` with no token | **401** |
| 3 | Auth rejects wrong token | `curl /health -H "...Bearer wrong"` | **401** |
| 4 | Auth accepts | `curl /health` with the token | **200**, `publishing_enabled:false` |
| 5 | Token matches Apps Script | `Task Queue → Test API Connection` | dialog shows OK, not 401 |
| 6 | Validate submits nothing | `Check Selected Task (no publish)` | verdict dialog; queue row unchanged |
| 7 | Gate refusal | validate a known-held row | 409, gate reason shown |
| 8 | Idempotency | `/publish` an already-SYNCED row | `recovered:true`, **no second post** |
| 9 | Rate limit | 7 `/publish` calls in 5 min | 6 pass, 7th is **429** with `Retry-After` |
| 10 | Real submission | one authorised task | real `BP-<n>` from `person_board_post` |
| 11 | Sheet write-back | read the queue row | `BP Ref` set, `Sync Status` `SYNCED` |
| 12 | Employee delivery | read the employee's My Work sheet | the BP ref on their row |

Checks 10–12 are **three separate confirmations** and must not be collapsed.
A `post_id` is not delivery: BP-294275 had one and was held by the gate;
BP-314501 had one and sat 13 minutes before the feed placed it, then waited
on the employee's own `IMPORTDATA`.

**Never** write `SYNCED` or a BP Ref before the database has returned the
real `post_id`. `sync_one` already orders it correctly — gate pre-flight,
`existing_submission` idempotency lookup, `fn_task_submit`, read back, then
write back — and that order is the thing not to "optimise".

---

## 5. Rollback

The deployment is additive: nothing existing depends on it.

| To undo | Do this | Effect |
|---|---|---|
| Stop publishing, keep the endpoint | `vercel env rm ALLOW_PUBLISH production` + redeploy | `/validate` still answers; `/publish` returns dry-run |
| Stop the endpoint, keep the menu | clear `PH_PUBLISH_API_URL` in Script Properties | the three menu items fail with "Not configured"; validation untouched |
| Remove the menu items | delete `team18_queue_publish.gs` from the Apps Script project | `qvPublishClientPresent_()` returns false and `qvAddMenu` falls back to the four validation items. **Nothing dangles** — tested |
| Remove the deployment | `vercel remove team18-eod-publish-api` | the project goes; `openclaw` and others untouched |
| Revoke the token | rotate `~/.eod_secrets/publish_api_token`, redeploy, update Script Properties | every existing caller gets 401 |
| Revert the code | `git revert` the publish-API commits | the 17:45 / 08:30 schedules are unaffected — they never call the API |

The scheduled publisher is the fallback throughout. It shares the same
`source_ref = TEAM18-QUEUE-<Task ID>` idempotency key through
`queue_reconcile.source_ref_for`, looked up by
`task_delivery.existing_submission` before every submission, so a task
submitted by the API is never submitted again by the 17:45 pass, and vice
versa. That is a property of the code, not of timing.

---

## 6. Token rotation record

| When | Why | Action |
|---|---|---|
| 2026-11-19 ~09:59 | first issue | generated, 64 chars, never displayed |
| 2026-11-19 12:08 | **exposed in a screenshot** | rotated; previous value archived as `~/.eod_secrets/publish_api_token.rotated_2026-11-19_120824` |

The archived value must not be reused. Delete it once Script Properties
carries the new one. To move the new token into Apps Script without it
reaching a screen or a transcript:

```powershell
Get-Content "$env:USERPROFILE\.eod_secrets\publish_api_token" | Set-Clipboard
# paste into Script Properties, then:
Set-Clipboard -Value " "
```
