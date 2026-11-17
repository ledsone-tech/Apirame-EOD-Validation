# Unresolved blockers — Yarl PH EOD Validation (Utharsika Team pilot)

Status as at **2026-11-05 09:00 Asia/Colombo**.

Each blocker states what is blocked, the exact evidence for the blocker, who
can clear it, and what the system does in the meantime. Nothing here is
worked around by guessing: every blocked output renders `NOT VERIFIED`.

---

## B-01 — Employee My Work Sheets are not shared (CRITICAL)

**Blocks:** the employee claim channel — column A status, column J note,
column K proof link — for all five pilot members.

**Evidence.** A Google Drive search of the operating account
(`technicaldigitweb@gmail.com`) for spreadsheets titled "My Work" returns
exactly one file: **My Work - K.Tharsika**, who is a Thuwaraga Team member
and outside pilot scope. None of Utharsika, Arudchelvi, Abinayaa, Jathisha or
Yathushan appear.

**Why it matters more than it looks.** The database fallback does not cover
the gap. `staging_ai.person_board_event` holds rows for **only staff_id 136
(Utharsika)**. Members 85, 122, 325 and 356 have **no event rows at all**, so
even a correctly submitted DONE claim would be invisible to this system.

**Consequence now.** Four of five employees report `NOT VERIFIED` for every
task and for EOD timeliness. This is an access gap, **not** a performance
finding, and must not be read as one.

**Required to clear:** Viewer access for the operating account on the five
members' My Work Sheets. **Owner:** Suman (permissions).

---

## B-02 — Ramakrishnan CA Tool is unreachable (CRITICAL)

**Blocks:** all correction-quality validation (dashboard page 5).

**Evidence.** `staging_ai.ca_result_push` exists with the right shape
(`asin`, `sku`, `result_kind`, `payload`, `analysed_at`, `ca_record_id`) but
holds **0 rows**. `staging_ai.ca_link_watch` logs 8 consecutive failures, the
last on 2026-10-28, every one identical:

```
step = SERVER_MISSING
next = "Prime creates server ca_dashboard once Ramakrishnan replies with
        host, port, database (task BOT-20261027-PRIME-CA-MCP-01)"
```

**A second blocker sits behind the first.** `ca_result_push` has **no employee
column**. Connecting the server is necessary but not sufficient: an approved
rule is also needed to decide which employee a correction belongs to.
Attributing via the SKU's portfolio owner would repeat the
ownership-is-not-action error described in B-04.

Also undefined: the approved correction categories, grading criteria and PASS
thresholds. None are invented here.

**Required to clear:** host, port and database for `ca_dashboard`, plus the
approved correction categories, grading rules and thresholds.
**Owner:** Ramakrishnan (access) and management (rules).

---

## B-03 — No read-only DSN for the PH Dashboard database (HIGH)

**Blocks:** automated collection of PH Dashboard data (roster and
`analytics_listingchange`). Currently supplied by a manually captured slice
file, `03_Data/ph_dashboard_slice.json`.

**Evidence.** `ph_dashboard` is reachable only through the read-only MCP
bridge, which an unattended collector cannot call. A direct attempt with the
ledsone credentials is refused by the server's host-based access rules:

```
FATAL: no pg_hba.conf entry for host "123.231.101.58", user "tech_user",
       database "ph_dashboard"
```

**Consequence now.** The roster and listing-change figures are a point-in-time
capture. `run_pilot.py` does **not** refresh them; the dashboard displays the
slice's capture time so staleness is visible. A daily automated run would
serve a stale slice without this being corrected.

**Required to clear:** a read-only Postgres role on `ph_dashboard` with a
`pg_hba.conf` entry for the operating host, limited to
`ph_allocation_employee`, `ph_allocation_team`, `analytics_listingchange` and
the `zsar_*` tables. **Owner:** DBA, via Suman.

---

## B-04 — Listing changes cannot be attributed to an actor (HIGH)

**Blocks:** proving that a specific employee performed a specific listing
optimisation.

**Evidence.** `analytics_listingchange` carries `phUserId`/`phName`, which is
the listing's **portfolio owner**, not the person who made the edit. There is
no actor column. Separately, every row for a given day shares one identical
`detectedAt` (2026-11-04 = 01:30:02 UTC, 2026-11-05 = 01:30:03 UTC), so it is
a nightly batch diff and cannot order work within a day or be compared with
the 15:00 deadline. Only 2 days are retained.

The only actor-linked records in scope are `zsar_zsardraftedit`
(`editedByName`) and `zsar_zsarsectionreview` (`reviewedByName`), and for this
team they cover the lead alone — 7 edits and 13 reviews.

**Consequence now.** Listing optimisation is reported as `PARTIAL` with the
attribution caveat shown on every figure. Content-field changes are counted;
`Listing status` flips (the majority) and price changes are excluded and shown
separately, because counting them would overstate optimisation roughly 4x.

**Required to clear:** either an actor field on the change log, or a written
management rule stating that portfolio ownership is accepted as attribution
for this metric. **Owner:** Narthanan (tool) and management (rule).

---

## B-05 — Scoring policy not approved (HIGH)

**Blocks:** every numeric employee score.

**Evidence.** No approved denominator, weighting or threshold exists. The
`completion_review` engine already in `staging_ai` implements a 0–5 scale
(0–2 UNSATISFACTORY, 3 NEEDS_WORK, 4–5 SATISFACTORY), but it is a bot's own
scheme, it is not documented as management-approved, and it holds **0 rows for
this team**, so it covers none of these five people.

**Consequence now.** `rules.SCORING_POLICY_APPROVED` is `False` and every
score renders `NOT AVAILABLE — Scoring policy not approved`. Live QA check
**L03** fails the build if any numeric score ever appears while the flag is
off.

**Required to clear:** approved denominator (which task types count), weights,
thresholds, exclusion rules and weekend/working-day policy.
**Owner:** management (Suman / Mani).

---

## B-06 — Authoritative EOD submission channel undecided (MEDIUM)

**Blocks:** a defensible lateness verdict.

**Evidence.** The current My Work instruction states EOD is completed in the
Sheet and nothing is sent to Discord. Earlier management messages referred to
personal Discord updates. The two conflict.

**Consequence now.** Discord is **excluded** and marked
`EXCLUDED_PENDING_POLICY`. Timeliness is derived from the Sheet poll trail
only. Policy ambiguity is reported as a dependency, never rendered as employee
lateness (QA test TC08).

**Required to clear:** a written decision naming the authoritative channel.
**Owner:** management.

---

## B-07 — Team roster and identity bridges lack sign-off (MEDIUM)

**Blocks:** pilot acceptance criterion 1 ("five members have approved identity
mapping, or exceptions explicitly documented").

**Evidence.** All five members reconcile cleanly across namespaces via
`staffUserId`, and the historical handover IDs are confirmed correct. But in
both `staging_ai.sub_team_member` and `staging_ai.ph_holder_staff_map`,
`confirmed_by` and `confirmed_at` are **NULL for every row**. The roster is
derived (`source = 'ph_dashboard 19 Oct'`), never signed off.

Two mappings are additionally weak:

| Employee | `match_basis` | Concern |
|---|---|---|
| Abinayaa | `NAME_NEAR (Abinaya/Abinayaa)` | fuzzy name match |
| Yathushan | `DIRECTORY 356, EOD-UTHARSIKA-001` | not a direct name match |

**A live collision proves the risk.** Yathushan's `ph_employee_id` is **114**,
but `staff_id` **114** is a *different person* — a lead of another team. Any
join on the bare number silently moves one person's work onto another. The
collector therefore joins only on `staffUserId -> staff_id` and refuses
numeric-only matching.

**Consequence now.** Every employee shows `DERIVED_NOT_CONFIRMED` and each
weakness is logged as an identity exception on the Employees page.

**Required to clear:** sign-off populating `confirmed_by`/`confirmed_at`.
**Owner:** Suman.

---

## B-08 — Column A is not a controlled vocabulary (MEDIUM, upstream)

**Blocks:** confident reading of some employee claims.

**Evidence.** `person_board_event.progress` held **66-67 distinct values** at capture across
the board, including `Done`/`DONE`/`done`/`donr`/`DONE.`/`Complete`,
`BLOCKED`/`Blocked`/`BlOCK`/`Block`, `IN PROGRESS`/`Inprogress`/`IN PROCESS`/
`IN pr`, `50%`/`0.5`/`25%`, plus whole EOD paragraphs, pasted email addresses
and pasted URLs.

**Consequence now.** `rules.normalise_claim` maps spelling variants,
percentages and keyword-led notes onto a canonical claim and records the basis
for each decision. Anything it cannot read confidently becomes `UNPARSEABLE`
and the task becomes `AMBIGUOUS` for a human to resolve — it is never guessed.

**Required to clear (optional):** a data-validation dropdown on column A in
the My Work Sheets. **Owner:** Sheet owner.

---

## Defects found and fixed during this build

Both were real cross-attribution faults caught by live checks, now covered by
regression tests.

| ID | Defect | Fix | Regression test |
|---|---|---|---|
| D-01 | Events were joined to tasks by task reference alone, so the lead's updates on a member's task were read as that **member's** own claim (4 on Abinayaa's, 1 each on Jathisha's and Arudchelvi's), and staff 201's updates were read as the lead's. Three employees wrongly showed a readable claim channel and `ON_TIME`. | An event evidences a claim only when `event.staff_id == task.staff_id`. Third-party updates are retained and displayed as context. | **L13** |
| D-02 | EOD timeliness used the latest update on *any* date, so Utharsika's 2026-11-04 16:20 update was measured against the 2026-11-05 deadline and reported `ON_TIME`. | Timeliness considers only updates made on the work date; with none, it is `PENDING` before 15:00. | **L14** |
| D-03 | A stale `next start` process kept serving a build manifest whose CSS had been deleted by a later rebuild, so every stylesheet request returned HTTP 400 and the app rendered unstyled. `npm start` then failed silently with `EADDRINUSE`. | `scripts/serve.mjs` frees the port before starting; use `npm run serve`. | documented in `05_Validation/2026-11-05_phase1_ui_repair.md` |
| D-04 | Tailwind classes were built by interpolation (`text-${align}`), so `.text-right` and `.text-left` were never generated and every right-aligned number silently rendered left. | Static `ALIGN` lookup in `ui.tsx` so the literals appear in source. | compiled-CSS check in the Phase 1 evidence |
| D-05 | Job health counted a LEFT JOIN null row as a failed run (`NULL IS DISTINCT FROM 'OK'` is true), so a job that had never run showed `failed=1`. | Guarded with `l.run_id IS NOT NULL`. | **L20** |

---

## Blockers added 2026-11-05 (second working session)

### B-09 — `EOD_DAY_MARK_1510` has never executed (HIGH)

**Blocks:** BP-63089, "EOD day mark private path **live** (Utharsika pilot)".

**Evidence.** The job is enabled with window 15:10–15:55 SL, and both master
switches are on (`eod_day_mark_enabled = true`,
`eod_day_mark_dm_enabled = true`, set 04 Nov 14:20). But:

- `staging_ai.job_run_log` holds **0 rows** for it and
  `job_registry.last_run_at` is **NULL** — it has never run.
- `staging_ai.eod_day_mark_send_log` holds **0 rows in total** — no NOTICE or
  private DM has reached any pilot member's sheet, and no lead digest exists.
- `send_permit JOB:EOD_DAY_MARK_1510` = **CLOSED**, reason *"New sender job
  added 04 Nov 2026 14:20 SL by Grok Bot t50u — not tested yet"*.

**Consequence.** The dry-run path is genuinely proven, but the live path is
not live. The task's "compare the five My Work sheets for day-mark NOTICE
text" step cannot be performed — there is nothing to compare. Recommended
sheet status is **BLOCKED**, not DONE.

The CLOSED permit is **expected**, not a defect: the task itself states the
permit stays closed until the EOD Bot audit opens it. The substantive
findings are the zero runs and zero sends.

**Required to clear:** the EOD Bot audit opens the permit and the job runs
once successfully. **Owner:** Grok Bot t50u / EOD Port.

### B-10 — The 15:00 deadline precedes the jobs it must verify (MEDIUM, process)

**Blocks:** honest same-day closure of BP-59559.

**Evidence.** `engine_config.eod_deadline_sl = 15:00` (MD-064), but the jobs
that row must verify run at **15:14, 15:40, 16:05 and 16:10**. On 04 Nov
Apirame correctly recorded all four as *NOT VERIFIED, NOT FAILED — enabled but
not due at check time*. The row was impossible to close honestly on the day.

**Consequence.** A validation row of this shape can only ever be completed the
following morning. All four jobs are now confirmed to have run successfully.

**Required to clear:** a management decision — move the deadline, move the job
windows, or define this check as a next-morning task. **Owner:** Suman.

### B-11 — Tool credentials and the CA MCP endpoint were not supplied (HIGH)

**Blocks:** Phase 3 integrations 3B, 3C, 3D and the authenticated half of 3A.

**Evidence.** All three web tools are reachable and were probed
unauthenticated, without any bypass attempt:

| Tool | Result |
|---|---|
| `ph-dashboard.ledsone.co.uk` | 200 → `/login/?next=/`, *"Sign in · PH Dashboard"*, `csrfmiddlewaretoken` — Django session auth |
| `configurator.ledsone.co.uk` | 200, *"Product Configurator"*, 2,936-byte jQuery shell, no content or API before auth |
| `listings.vintageinterior.co.uk` | 200, *"Listing Management - LEDSone"*, 2,664-byte shell, same pattern |

The brief states an authorised CA Dashboard **MCP endpoint** was supplied. **It
did not reach this session**, so nothing was attempted and no integration
result is claimed. The earlier `SERVER_MISSING` record predates that endpoint
and does **not** prove it unusable — the question is simply untested.

**Required to clear:** `CA_MCP_ENDPOINT` (to be held only as a local secret,
as `07_Evidence/.task_feed_key` is), plus read-only accounts for the three web
tools. **Owner:** operator / Suman / Ramakrishnan.

### B-12 — `apirame_ro` Main PG role not held (LOW for this build)

BP-59559 section 11 correction **t31u** specifies the access Apirame should
use: Main PG read-only role `apirame_ro`, password at
`/home/box/agent-data/secrets/apirame_ro_312.pgpass` on the WA box, handed
over by WA/Rajiv — **never via Discord**. The same correction states
explicitly: **do not request Supabase access; staff never use Supabase.**

This build used the operator-supplied `order_management_copy` DSN instead, so
it is not blocked, but Apirame's own re-run would need `apirame_ro`.
**Owner:** WA / Rajiv.

---

## Update to B-01 — narrowed, not cleared

BP-63089's data table **lists My Work sheet links for all five pilot
members**, which confirms the sheets exist. The full IDs could not be
extracted because the rendered page truncates them and the links sit inside a
session-bound Apps Script iframe that `--dump-dom` and PDF link extraction
both fail to reach.

B-01 therefore moves from *"sheets not found"* to *"sheets confirmed to exist;
viewer access still required"*. The requirement is unchanged: viewer access
for the operating account on the sheets of Utharsika, Arudchelvi, Abinayaa,
Jathisha and Yathushan.

**Independent corroboration of the pilot finding.** BP-63089 quotes the EOD
Bot's own 04 Nov dry run: 136 PARTIAL (6 of 39 updated, **0 done with proof**);
122, 85, 325 and 356 all MISSING (**0 updated, 0 with proof**). Two
independent systems now agree that no pilot member completed anything with
proof on 04 Nov, and that only the lead has any sheet activity at all.

---

## B-13 — an undelivered task has no category of its own at 15:00
**Raised 2026-11-17. Needs a rules decision, not code.**

A task can be open in `person_board_post` and absent from its owner's My Work
sheet: the gate held it, or the feed has not carried it yet. The employee
cannot update a task they cannot see, but `checks_1500.classify_task` has no
category for that state, so such a task falls to `NO_UPDATE` - a finding about
the person for what is a delivery failure. `route_eod_report` then raises a
`NO_UPDATE_1500` escalation against them for it.

**Not firing today.** All 96 tasks in the 15:00 scope on 2026-11-17 are on
their owner's sheet (`Not On Sheet` = 0 for all five). The path is live code,
not a live fault.

**Mitigated, not fixed.** `15-00 EOD Validation` carries `On Employee Sheet`
and `Not On Sheet`, and the reason line says in words that an off-sheet task
is a delivery gap and not a finding about the employee. The classification and
the escalation are unchanged.

**The decision needed:** should an open task that is not on the employee's
sheet (a) get its own 15:00 category, excluded from `No update` and from any
escalation against the employee, and (b) raise a delivery escalation against
the feed instead? That changes the approved 15:00 category set, which is why it
is not being taken unilaterally. Ask Suman.

---

## B-14 — live Central Queue publishing is not approved (HIGH)
**Raised 2026-11-17.**

**Blocks:** P3 in substance. `Team18_Central_Queue_Publisher_1745` is
registered and will run, but it is installed **dry run**: its action carries
no `--live`, so it reports what it would publish and submits nothing.

**Evidence.** Three independent switches are all off, and a `--live` pass
prints which:

- `~/.eod_secrets/team18_delivery.json`: `enabled: false`,
  `approved_by: null`. Its own `_approval_history` records that the account
  owner approved **one** task on 2026-11-16 (TMP-18-0001 to Jathisha 325,
  submitted as post 254178, gate verdict SENT) and that *"approval withdrawn
  afterwards"*.
- `config/team18_pilot.json`: **0 of 3 publishers authorised**. Utharsika is
  named but refused — B-07, `confirmed_at` is NULL, so there is no standing
  human sign-off on the identity mapping.
- the `--live` flag is absent from both installed actions.

**Consequence now.** The 17:45 schedule exists, runs on time and proves the
whole path except the write. The 08:30 schedule is fully live because it is
read-only. Delivery is proven for one employee (Jathisha) and cannot be
proven for the other four, because no task has been published to them —
that is an absence of work to deliver, **not** a delivery failure and not a
finding about anybody.

**Required to clear:** Suman's explicit approval for continuous publishing,
then `approved_by` and `enabled` set in the config and the installer re-run
with `-Live`. No code change. Clearing B-07 for at least one publisher is
part of it. **Owner:** Suman.
