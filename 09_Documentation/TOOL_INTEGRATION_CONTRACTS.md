# Tool integration contracts

Status as at **2026-11-05**, Asia/Colombo. One contract per system, each
classified **VERIFIED**, **PARTIAL**, **BLOCKED** or **NOT VERIFIED** against
what was actually tested — never against what a tool is assumed to do.

No authentication was bypassed, no MFA or CAPTCHA was attempted, and no
credential appears in this document.

| System | Status |
|---|---|
| 3A PH Dashboard | **PARTIAL** — database verified, web app blocked |
| 3B Narthanan Configurator | **PARTIAL** — authenticated; change-queue forbidden to this account |
| 3C Vintage Interior Listing Tool | **VERIFIED (read)** — authenticated; no actor/history route, so B-04 not cleared |
| 3D Ramakrishnan CA Dashboard | **VERIFIED** — authenticated via web and MCP; holds no correction-quality data |

> **Credentials supplied 2026-11-05 unblocked 3B and 3D.** Both are now
> authenticated and tested. Secrets are held only in `.secrets/tools.json`
> (gitignored, chmod 600) and are redacted from every saved artefact; a
> repository-wide scan confirms zero occurrences.

---

## Headline finding: "CA" means **Competitor Analysis**

The approved workflow plan listed this as an open question — *"what does 'CA'
mean officially?"*. It is now answered from the tool itself.

The CA Dashboard is a **competitor-analysis** system: one job = one SKU on one
marketplace (UK/DE/FR/IT), grouped into named work batches. It holds keyword
and competitor data and SKU performance.

**It does not hold listing correction-quality assessments, correction
categories, grading criteria or PASS thresholds.** The EOD validation plan
assumed it would supply "correction quality"; that assumption does not match
the tool.

This changes the nature of blocker B-02. Correction quality is not blocked by
an unreachable server — the server is reachable. It is unavailable because
**no system in scope produces that measurement**, and the business rules for
it have never been defined.

---

## 3A — PH Dashboard · **PARTIAL**

**Web application:** `https://ph-dashboard.ledsone.co.uk`

Tested unauthenticated. Returns HTTP 200 after redirecting to
`/login/?next=/`, title *"Sign in · PH Dashboard"*, with a
`csrfmiddlewaretoken` field — a Django session-auth login. Confirms the web
app is the front end of the `ph_dashboard` database already in use.

- **Connection method:** HTTPS, Django session cookie
- **Authentication:** username/password form + CSRF token. **Not supplied to
  this session**, so no authenticated page, export or API was exercised.
- **Integration status:** web UI **BLOCKED**; database **VERIFIED**.

**Database:** `ph_dashboard`, 81 tables, reached read-only through the
approved MCP route as `dbhub_readonly`.

| Contract item | Detail |
|---|---|
| Authoritative tables | `ph_allocation_employee`, `ph_allocation_team`, `ph_allocation_assignment`, `analytics_listingchange`, `zsar_*` |
| Employee identifiers | `ph_allocation_employee.id`, `.staffUserId`. **`staffUserId` is the only safe bridge** to `staging_ai.staff_id` |
| Listing identifiers | `analytics_listingchange.listingRef` (ASIN, eBay item id, or EAN/Mirakl SKU), `.sku`, `.marketplace`, `.accountName` |
| Timestamps available | `detectedOn` (date), `detectedAt` (**nightly batch instant, one value per day**) |
| Quality fields | none — the change log carries no verdict or score |
| Data ownership | `phUserId` is the **portfolio owner**, not the actor |
| Evidence limitation | only 2 days retained; no actor column; cannot be timed within a day |
| Tested operations | `SELECT` on roster, team, listing-change aggregates and before/after values; `analytics_phnetsalesasin` row counts |

**Verified claim about the table name resemblance warning.** `ph_allocation_*`
was not assumed authoritative because of its name: it was cross-checked
against `staging_ai.sub_team_member` and `ph_holder_staff_map`, and the five
pilot members reconcile across all three.

**Exact blockers**

1. **B-03** — no read-only DSN. `tech_user` on the ledsone host is refused:
   `FATAL: no pg_hba.conf entry for host "…", user "tech_user", database
   "ph_dashboard"`. The MCP bridge cannot be called by an unattended
   collector, so the roster/listing slice is captured manually.
2. Web-app credentials not supplied, so assignment views, completion rules
   and any export/API endpoint remain unverified.

---

## 3B — Narthanan Listing Management / Configurator · **PARTIAL**

**URL:** `https://configurator.ledsone.co.uk/` · **Authenticated 2026-11-05**

A Laravel application: jQuery 3.6.0 + Bootstrap + Select2 shell, CSRF token in
a `<meta name="csrf-token">`, JSON API under `/api/`. Routes below were
**extracted from the app bundle `/js/Account.js`**, not guessed.

| Contract item | Detail |
|---|---|
| Connection method | HTTPS + JSON; `POST /api/auth/login` with `{email, password}`, `X-CSRF-TOKEN` header, session cookie |
| Authentication | **VERIFIED** — logged in as user id **23, "Apirame", role `Listings`**, `full_access: false` |
| Permission check | `GET /api/rbac/my-permissions` → 200 |
| Listing/product export | `GET /api/local-products/export` → 200, **4,310,695 bytes of CSV** |
| Export columns | `ID, Product Name, SKU, Parent SKU, Product Type, Price, Currency, Quantity, Status, Image URL, Updated At` |
| Change history / actor | `GET /api/ai-listing-pipeline/listing-queue/updates` → **403 `rbac.forbidden`** |
| Discovery queue | `GET /api/ai-listing-pipeline/listing-queue/discovery` → **403 `rbac.forbidden`** |
| CA handoff | `/api/ca-listing-handoff/` → 404 at the collection root (needs an id or sub-path); the **permission is granted** |

**Permissions held by this account**

```
amazon_listings          view create publish transfer_ebay transfer_shopify delete transfer_amazon edit
local_products           view create edit delete publish request_sot transfer_ebay transfer_shopify
variation_products       view create edit delete publish request_sot transfer_ebay transfer_shopify
shopify_listings         view create edit delete publish request_sot
ca_listing_handoff       view create edit delete publish
ebay_end_listings        end
settings_components_sot  mark_sot_read mark_sot_added
```

**Two findings that matter for the EOD pilot**

1. **The actor-linked change history is forbidden to this account.** The
   `ai_listing_pipeline` area is absent from the permission set, so the
   listing-queue update and discovery endpoints both return
   `403 rbac.forbidden`. That queue is the most likely home of per-edit actor
   attribution, so **blocker B-04 is not cleared** by these credentials.
2. **The product export carries no actor field.** It has `Updated At` but no
   editor, so it can date a change and never attribute one.

**Safety note.** This account holds **write** permissions (create, edit,
delete, publish, transfer, end). Only `GET` requests were issued; no mutation
endpoint was called and nothing was written back.

**Required to unblock fully:** `ai_listing_pipeline → view` for a read-only
account, or an export of the change queue with its actor column.
**Owner:** Narthanan.

**Relationship to other systems — now partly established.** The Configurator
has a dedicated `ca_listing_handoff` permission area and API, so the
Configurator and the CA Dashboard are **designed to exchange listings**. The
exact contract needs the correct sub-path, which the bundle does not expose.

---

## 3C — Vintage Interior Listing Management Tool · **BLOCKED (credentials rejected)**

**URL:** `https://listings.vintageinterior.co.uk/` · credentials supplied
2026-11-05 but **rejected by the server**.

**Login contract — read from the app bundle, not guessed.** The same
Laravel/Vue codebase family as 3B (`/js/Account.js`, `<meta name="csrf-token">`).
The Vue login component does exactly this:

```js
var data = { user_email: this.email, user_password: this.password };
axios.post('/api/login', data).then(r => localStorage.setItem('token', r.data.token));
```

So: `POST /api/login` with `{user_email, user_password}`, returning a bearer
token. The rendered sign-in screen labels the first field **"Username or
Email"**, so a username is acceptable there.

**Authentication — VERIFIED 2026-11-05.** The working identifier is the
**e-mail address**, and the working password is the value stored in the
operator's `pwlmt.txt` (held only in `.secrets/tools.json`; never reproduced
here). Earlier attempts with the bare username, and with the Configurator's
password, returned 401 — confirming the earlier diagnosis that the two tools
have **separate user stores** with different passwords for this account.

Endpoint health was confirmed along the way: an empty body returns **422**
naming `user_email` / `user_password`; a missing CSRF token returns **419**;
there were no rate-limit headers. So the 401s were genuine credential
rejections, not protocol errors.

**Secret handling note.** The password was read from `pwlmt.txt` into
`.secrets/tools.json` by a script and **never printed**. A parsing slip —
treating the file's `pw - ` label prefix as part of the value — was caught
and corrected.

| Contract item | Detail |
|---|---|
| Connection method | HTTPS + JSON; `POST /api/login {user_email, user_password}` → `{token}`; bearer token in `Authorization` |
| Authentication | **VERIFIED** (e-mail identifier + pwlmt.txt password) |
| Accounts | `GET /api/accounts` → 200; eBay/Amazon/Shopify sub-sources with `ss_name` (e.g. `led_sone`) and fetch timestamps |
| Products | `GET /api/get-products` → 200 — **but only 20 products visible to this account** (`{sku, image}`) |
| SKU search | `GET /api/search-skus` → 200 |
| Templates | `GET /api/fetch-templates` → 200 (listing templates by channel) |
| Listing data | `/api/updated-listing-data` is **POST-only** (405 on GET); `/api/product-data/{sku}` returned 404 for a sample SKU (likely keyed by product id, not SKU) |
| Editor identity / change history | **none** — see below |
| Integration status | **VERIFIED (read access)** |

**Safety.** This account holds write-capable permissions. Only `GET` was
issued; no POST other than the login itself, and nothing was written back.

**The decisive finding for the pilot — B-04 is still not cleared.** The bundle
exposes **87 endpoints** (product/listing CRUD, templates, images, AI
generation, cross-marketplace transfers, CSV exports) and **not one is a
history, audit, version or change-log route.** A probe of the listing data
confirmed no actor, editor or modification-author field. So Vintage Interior,
like the Configurator export and `analytics_listingchange`, can describe a
listing's current content but **cannot attribute a change to the person who
made it.** No source now in scope can.

**Account scope caveat:** only 20 products are visible to this login, so it is
not a full catalogue view.

**Required to go further:** a listing-level change/version endpoint carrying
an actor field (does not appear to exist), or a broader-scope read account.
**Owner:** tool owner via Suman.

**Note on naming.** The page title says *LEDSone* while the domain is
*vintageinterior.co.uk*, which suggests a shared platform across brands.
That is an observation from the title tag only and is **not** confirmed.

---

## 3D — Ramakrishnan CA Dashboard · **VERIFIED (reachable) / NOT AVAILABLE (correction quality)**

**URL:** `https://ca-dashboard.vintageinterior.co.uk/competitor-analysis`
**Authenticated 2026-11-05** by two independent routes.

### Route 1 — web application

Django. Login form posts `username`, `password`, `next`,
`csrfmiddlewaretoken`. The sign-in page states *"Sign in with your Order
Management account"*, so it shares identity with the OMS.

`GET /api/me` → 200:

```json
{"username":"apirame","fullName":"apirame","role":"User","isStaff":false,
 "isSuperuser":false,"isAccessAdmin":true,
 "allowedTabs":["competitor-analysis","jobs","notifications","tasks"]}
```

| Endpoint (from the SPA bundle) | Result |
|---|---|
| `/api/me` | 200 — identity and allowed tabs |
| `/api/tasks` | 200 — **`[]`**, empty |
| `/api/notifications/badge` | 200 — `{"unacknowledgedFailed": 0}` |
| `/api/notifications/` | 200 — scheduler run log, e.g. `listing_draft_watch_hourly`, *"58 product page(s) looked for: 0 seen live"* |
| `/api/asin-segmentation` | 200 but returns the SPA shell, not JSON |

**The entire API surface is `me`, `tasks`, `notifications`,
`asin-segmentation`. There is no correction-quality endpoint.**

### Route 2 — CA MCP server (read-only)

The authorised CA MCP is already wired into this session as the **`claude.ai
CA`** server, so no endpoint value was needed. Tested read-only:

| Measure | Value |
|---|---|
| Jobs total | **57** — 40 completed, 7 needs action, 6 running, 4 failed |
| Work batches | **36** — 23 finished, 6 needs action, 4 failed, 3 running |
| Marketplaces | UK 17, DE 16, FR 3 |
| Brands | LEDSone 24, Homin GmbH 7, SRM Supplies 4, DCVoltage 1 |
| Job creators | `nivarnan`, `ajintha`, `Illakkiya`, `mothajini`, `MCP (Satheesvaran via PH_Ops)` |
| Jobs today | **0** |

**Data model:** one job = one SKU on one marketplace; jobs group into named
work batches; outputs are keyword analysis, competitor data and SKU
performance. Nothing can start or change a job through this route.

### Why correction quality is still unavailable — and it is not an access problem

1. **Wrong kind of data.** CA produces competitor and keyword analysis, not
   listing correction grading. No correction category, rule version, quality
   score or PASS threshold exists anywhere in it.
2. **No pilot-team coverage.** Not one of the 57 jobs or 36 batches was
   created by Utharsika, Arudchelvi, Abinayaa, Jathisha or Yathushan. The
   three batches tagged team `Ph` were created by `mothajini` and `Illakkiya`,
   who are **Jubista Team**, not the pilot team.
3. **No employee attribution path.** `createdByName` records who *started an
   analysis*, which is not the same as who performed a listing correction.

**Conclusion.** Dashboard page 5 correctly shows `NOT VERIFIED`, but the
reason must now be restated: **not "the CA server is missing" — the CA system
does not measure correction quality, and holds no pilot-team work.**

**Required for correction quality to exist at all:** management must name
which system produces it and define the correction categories, grading
criteria and PASS thresholds. None of these are invented here.

**What is independently known, from the database:**

- `staging_ai.ca_result_push` exists — `asin`, `sku`, `result_kind`,
  `payload`, `analysed_at`, `ca_record_id` — and holds **0 rows**.
- `staging_ai.ca_link_watch` logs 8 consecutive failures, last 2026-10-28,
  every one `step = SERVER_MISSING`, `next = "Prime creates server
  ca_dashboard once Ramakrishnan replies with host, port, database (task
  BOT-20261027-PRIME-CA-MCP-01)"`.

**The previous `SERVER_MISSING` result does not prove the new endpoint is
unusable** — it predates it. The question is simply untested.

**To test it, I need:** the endpoint value. It will be stored only as a local
secret (`CA_MCP_ENDPOINT` in an environment variable or a gitignored file,
exactly as `07_Evidence/.task_feed_key` is handled) and will never be written
into source, documentation, screenshots or logs. First call will be a minimal
read-only discovery request: list tools, list resources, read input/output
schemas. No mutation tool will be called.

**A second blocker sits behind the connection.** `ca_result_push` has **no
employee column**. Connecting the server is necessary but not sufficient: an
approved rule is required to decide which employee a correction belongs to.
Attributing via the SKU's portfolio owner would repeat the
ownership-is-not-action error in B-04. The approved correction categories,
grading criteria and PASS thresholds are also undefined and are not invented.

---

## Summary of what each unblock would deliver

| Unblock | Delivers |
|---|---|
| PH Dashboard read-only DSN (B-03) | automated daily collection; removes the manual slice and its staleness risk |
| PH Dashboard web account | assignment views, completion rules, export/API contract |
| Configurator read-only account | first chance at **actor-linked** listing evidence, which no current source provides |
| Vintage Interior read-only account | second listing source; lets identifier overlap with the Configurator be settled |
| `CA_MCP_ENDPOINT` | correction-quality validation (dashboard page 5), currently NOT VERIFIED for every task |
| Approved CA attribution rule + thresholds | turns CA results into per-employee verdicts without guessing |
