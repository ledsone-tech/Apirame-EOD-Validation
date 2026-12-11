# Where we are

**2026-12-10 - the publishing chain is verified end to end and is NOT a
PASS: no BP reference, because the board scope is shut.**

Deployed `8c6113a`. 5001 tests pass (2 pre-existing live-Google
failures).

## 2026-12-11: UI/UX live, then a D7 audit of it

Production is `3517b73` (`yarl-eod-validation-preview-few53ln7p`),
rollback target `dfhnz5hv2` (`b06c1f9`). 10/10 live verification.
Delivered: accessibility (0 axe violations across six tabs x two
viewports x both themes), the scope-built sidebar, the PH relabel,
Graphic Designing hidden, and Digital Marketing reading its own
workbook (145 rows, source FRESH).

**The D7 audit of `5e8c1f8..30b0bdc` found 2 new hard-coded business
values; both corrected in `4a5bb44`, not yet deployed.** Report:
`05_Validation/2026-12-11_D7_audit_eod_dashboard_uiux.md`.

1. `_nav.html` carried `{% if nav_departments|length > 1 %}` - a count
   threshold with teeth. A department head scoped to ONE department was
   offered it and shown no link at all.
2. `visible=False` on Graphic Designing was a business switch in code.
   Now `DEPARTMENT_EOD_HIDDEN_DEPARTMENTS` via
   `contracts.hidden_departments()`, with the registry flags as its
   documented default. `CONTRACT.md` 1.5 carries it as **PROPOSED,
   approval fields blank** - nobody signed off the hiding.

**Next step: `4a5bb44` is pushed but production still serves `3517b73`.**
Deploying it changes nothing visible (unset env = today's behaviour) but
the single-department sidebar fix only reaches users once deployed.

Three pre-existing D7 items are recorded and NOT fixed, each needing a
decision rather than a refactor: `views.MIN_REFRESH_SECONDS = 90`,
`contracts.source_staff_ids`, and real spreadsheet ids in 12 tracked
files (CLAUDE.md forbids committing them; the branch added none).

Still open from before: Amazon AH and eBay workbooks are registered and
readable but render nothing - their worksheets are named differently and
no column layout has been defined for them.

## 2026-12-10, later: RBAC is IN PRODUCTION

Production is `e84b80e` on `integration/rbac-publishing-2026-12-10`
(`yarl-eod-validation-preview-gdocrzu4s`), which is the publishing branch
at `c8ac521` plus the three-role RBAC. Rollback target
`yarl-eod-validation-preview-810j0fgut` (`8c6113a`) is retained.

Publishing behaviour is unchanged by it: **no runtime file differs**
between `8c6113a` and `c8ac521` - the six commits were docs, tests and one
PowerShell installer nothing calls.

Two platform findings came out of the deploy, both in CONTRACT.md:
§1.47, a Vercel **Sensitive** variable is not available to the build, which
made every commit unbuildable for a while, production's own included;
§1.48, `vercel deploy` in a worktree creates a project named after the
directory instead of deploying to the linked one.

Still owed: the role-by-role production check needs three account
passwords from `PH_USERS` (a Vercel Secret), and three stray projects
(`integ`, `base`, `live`) need a human approval to delete.

## Parallel track: `feature/rbac-three-roles` (worktree `Apirame-RBAC`)

Separate branch, separate worktree, **nothing deployed**. Production is
still the publishing branch's `8c6113a`. The section above is that
branch's status and is not mine to change.

Three roles (MAIN_ADMIN / DEPARTMENT_HEAD / TEAM_LEADER) implemented and
enforced server-side. Head `8f46d04`. Suite 5207 = 5156 + 2 + 49; merged
with the publishing head `9912e99` it is 5220 = 5169 + 2 + 49, no code
conflict (only CONTRACT.md, positionally, because both branches append).

**Decision: REVIEW, not PASS.** Two things are owed and neither is code:

1. The live `DEPARTMENT_EOD_ACCESS_JSON` and `PH_USERS` values. They are
   Vercel secrets, `vercel env pull` returns `[SENSITIVE]`, and they name
   people. Run where the value already is:
   `manage_access.py --from-env --check --redact` and `--migrate --redact`.
2. Which tree RBAC deploys from. The publishing branch has commits beyond
   production, and this branch forks from one of them, so deploying would
   ship its unshipped work.

Also owed: three accounts to verify production per role (passwords live in
`PH_USERS`), the Digital Marketing alignment mapping (credential read was
refused here and not worked around), and the requester's call on whether
`SELF` is withdrawn.

Detail: `09_Documentation/RBAC_THREE_ROLES.md`,
`09_Documentation/RBAC_DEPLOYMENT_AND_ROLLBACK.md`, CONTRACT.md §1.45-1.46,
`memory/sessions/2026-12-10-rbac-three-roles.md`.

## The end-to-end run, 14:31-14:32 Asia/Colombo

One controlled task through the production dashboard:

| Step | Result |
|---|---|
| Dashboard save | SAVED, readback confirmed, row 34 |
| Enrolment at save | `AWAITING_TASK_ID` - correct, no id yet |
| Task ID | `TMP-18-0011` WRITTEN by the job |
| Re-read | confirmed in the cell |
| Request | `2026-12-10:REQ:TMP-18-0011:1` PUBLISH_REQUESTED |
| Worker | PROCESSING 14:32:13, run `20261210T081120-0a11d3` |
| Submission | **FAILED 14:32:22** |
| PostgreSQL | **0 rows** for `TEAM18-QUEUE-TMP-18-0011` |

**Cause, verified in `staging_ai.send_permit` and not taken from the
worker's message:** `KIND:GENERAL` is `CLOSED`, changed by `dbhub_mcp`
at 2026-12-10 05:45:00, `SELFTEST FAIL 10 Dec 05:41 SL (DAILY_0530):
LPT-022-L1`. Reopens only on a full self-test PASS.

The worker says the Task ID is **NOT spent**, so `TMP-18-0011` publishes
under the same reference once the scope reopens. It sits on row 34 of
the live Team 18 queue, assigned to Utharsika, priority LATER.

## What is installed, and what is not

* `automation/run_team18_autopublish.py` - works, verified live.
* `automation/install_team18_autopublish_task.ps1` - **prepared, NOT
  registered.** Unattended runs now would pile up FAILED requests
  against the shut gate. Dry run by default; `-Remove` rolls back.
* `DEPARTMENT_EOD_ENROL_PUBLISH_TEAM18` was **removed from Vercel** so
  the job is the only writer of requests. That is a standing condition
  of the serialization claim - setting it again makes it false.

## Two production bugs found by doing this

1. **`No module named 'google_credentials'`.** `automation` is not on
   sys.path; a bare import worked only if something else had walked the
   tree in the same process. `ph_sheet` did, `sheet_writer` and
   `publish_enroll` did not - so the same Add Task saved on a warm
   instance and failed on a cold one, and the earlier successful write
   was luck. The walk now lives in `department_eod/google_client.py`,
   once.
2. **The failure was unreadable** - the handler reported only the
   exception class. `sheet_writer.safe_error` keeps the message and
   masks credential shapes BY VALUE. Bug 1 was only findable after this.

## Next step

Nothing is owed in code. The open decisions:

1. Reopen `KIND:GENERAL` (needs a full self-test PASS), then re-run the
   job - `TMP-18-0011` should publish and get a real BP reference.
2. Register the scheduled task, once a publish has actually succeeded.
3. Apply `05_Database/migrations/2026-12-10_queue_source_ref_unique.sql`
   - needs table owner `dbhub_mcp` or a superuser.
4. Update the live workers' checkout for `dedupe_claimable`.
5. PC-off: `10_Deployment/CLOUD_MIGRATION_PLAN.md`. SL02 is Plan A, 38
   units ready, blocked on authentication only.

---

# Earlier

**2026-12-10 - automatic publishing: Team 18 ARMED in production; the
chain is NOT yet end-to-end automatic.**

Deployed `0bbc738`, deployment `dpl_41yE2zCUTEQLNk1Lj68Kh8fRHGJS`.
4956 tests pass (2 pre-existing live-Google failures). 379/379 + 17/17
+ 7/7 production checks pass.

`DEPARTMENT_EOD_ENROL_PUBLISH_TEAM18` is set in Vercel production and
deployed, so a confirmed Team 18 dashboard save now writes a real
`PUBLISH_REQUESTED` row. `CONTRACT.md` 1.38, 1.39.

## THE ONE REMAINING GAP, precisely

A dashboard save cannot get a Task ID, and a publish request is keyed on
one. The chain today is:

    save (no Task ID) -> AWAITING_TASK_ID -> [nothing] -> stalled

Two facts establish it:

* `issue_task_ids.py` is **not registered as a scheduled task** at all.
  Nothing issues ids automatically; a human runs it.
* `enrol` is called only inside the Add Task POST handler. A row whose
  id arrives later is never enrolled by the dashboard.

Verified NOT to be blockers, against earlier guesses of mine:

* The 19 legacy `BOT-BP-*` rows do **not** block issuance. The message
  "nothing is issued while any of these stand" is only a print; for an
  AUTOMATIC namespace the issuer proceeds. `plan_id_issue` on a
  synthetic id-less row returns `ID_ISSUED`, `writes=True`.
* The 17:45 pass does **not** publish. Both
  `Team18_Central_Queue_Publisher_1745/_0830` are installed WITHOUT
  `--live`. Earlier notes of mine said the 17:45 pass still publishes
  every eligible row - that is wrong. The ONLY live path is
  `Team18_Publish_Request_Worker --live`, which is how all 36 existing
  posts were published.

Closing it needs one of: a scheduled id issuer that also enrols (on the
authorised machine, where the credentials already are), or an enrolment
sweep over rows that are genuinely PENDING_SYNC. Neither is installed.

## Verified facts worth not re-deriving

* **All six workers run `--live`**, 20s interval: DM, Team 18, 19, 20,
  22, 23. No eBay worker exists.
* **They run a DIFFERENT checkout**: the five PH ones from
  `Peries-EOD-Validation-Team-Configurable` (`feature/team18-three-source-eod`,
  `03fa3fe`), DM from `dm-eod-d1`. The request contract was compared
  field by field across all three: TAB, COLUMNS, STATES, CLAIMABLE,
  OPEN, TERMINAL, MAX_ATTEMPTS, HEARTBEAT_CELL,
  STALE_PROCESSING_MINUTES and the Request ID format are IDENTICAL.
  Only `dedupe_claimable` differs, as an addition - so duplicate
  resolution is weaker there until that checkout is updated, while
  duplicate publication is not.
* **Only team18's Task ID namespace is AUTOMATIC.** `TMP-19-`, `TMP-20-`,
  `TMP-22-`, `TMP-23-`, `TMP-DM-`, `TMP-EBAY-` are all MANUAL_ONLY by
  dated written approval. That, not a list in code, is what blocks the
  other six from automatic enrolment.
* **There is NO unique constraint on `source_ref`.** The pkey is on
  `post_id`; `person_board_post_source_ref_idx` is not unique; the one
  unique index is scoped to `'Daily gap ledger'`.
  `05_Database/migrations/2026-12-10_queue_source_ref_unique.sql` adds a
  partial unique index over the `_QUEUE` bots. **Not applied**:
  `CREATE INDEX` needs the table owner `dbhub_mcp` or a superuser, and
  `mcp_dbhub` has schema CREATE but no ownership, read-only besides.
  Not table-wide on purpose - 54 groups and 80 excess rows legitimately
  share a `(source_ref, staff_id)` under other bots.
* **TMP-18-0005 is a live hazard that is now held back.** Assigned
  2026-11-20, URGENT, Jathisha, Sync Status BLANK, never published.
  `rows()` reads blank AS PENDING_SYNC, so it reaches `eligible_rows`.
  It now reports `NOT_PROMOTED`, and the live queue shows ZERO
  enrollable rows - the evidence that arming publishes no backlog.
* **TMP-18-0010 stays excluded**: request FAILED, 1 of 3, no bp_ref,
  behind a shut KIND:GENERAL (LPT-022-L1). `CLAIMABLE` is
  `(PUBLISH_REQUESTED,)` so nothing retries it.

## Open decisions (none are code)

1. Install a scheduled Task ID issuer + enrolment on the authorised
   machine, to close the gap above. Writes to the lead's live workbook
   on a timer.
2. Apply the atomic index - needs `dbhub_mcp` or a superuser.
3. Update the live workers' checkout to pick up `dedupe_claimable`.
4. Approve `TMP-19/20/22/23/DM/EBAY-` for AUTOMATIC issuing, if the
   other six are to enrol automatically.
5. PC-OFF remains unsolved: every worker is Windows-bound and
   `Interactive`, so they stop at logout, not only shutdown.
   `10_Deployment/sl02_systemd/` holds 38 ready units; SL02 is
   reachable but not authenticable.

---

# Earlier

**2026-12-10 - automatic publishing: implemented, writes DISARMED.**

Deployed `322cd80`, deployment `dpl_723ZQ1daU99H6rp8BAQgg2KzTMT5`.
4915 tests pass locally (2 pre-existing failures); 379/379 + 17/17
production checks pass.

The dashboard's Add Task now enrols a saved task for publication by
appending a `PUBLISH_REQUESTED` row - the one step the chain was
missing. New: `04_Build/department_eod/publish_enroll.py`,
`ph_tabs.publish_state` (7 states), `publish_requests.dedupe_claimable`.
`CONTRACT.md` 1.38.

## THREE FINDINGS THAT CHANGE THE RISK

1. **The Team 18 worker is running RIGHT NOW with `--live`.**
   `Team18_Publish_Request_Worker`, interval 20s, heartbeat ALIVE, mode
   LIVE. So a `PUBLISH_REQUESTED` row on the Team 18 tab is submitted to
   PostgreSQL within ~20 seconds. This is why
   `DEPARTMENT_EOD_ENROL_PUBLISH` defaults to OFF and must stay off
   until Suman approves: arming it IS enabling live publishing.

2. **The live worker runs a DIFFERENT checkout and branch.**
   `C:\Users\LED 222\Peries-EOD-Validation-Team-Configurable`,
   branch `feature/team18-three-source-eod`, head `03fa3fe`. Same
   remote. It does **not** contain `dedupe_claimable`, so the
   concurrency narrowing is NOT in effect for the running worker. Making
   it effective means updating that checkout and restarting a live
   publisher - a deployment decision, not done.

3. **TMP-18-0010 is safe, and here is why.** Its request is `FAILED`,
   attempts 1 of 3, `bp_ref` empty. It failed because KIND:GENERAL was
   CLOSED (SELFTEST FAIL LPT-022-L1, 05:41, closed by dbhub_mcp 05:45).
   `CLAIMABLE` is `(PUBLISH_REQUESTED,)` only, so nothing retries a
   FAILED row automatically - `retryable` is advisory, meaning a human
   may click Publish again to create a NEW request. Its queue row is
   CANCELLED, so `eligible_rows` would skip it anyway. Pinned by test.

## Carried-forward blockers

1. **Live publishing from the dashboard is NOT enabled.** Needs Suman's
   approval, confirmed DB write permissions, duplicate-prevention
   sign-off. The switch is the only thing to change.
2. **No lock is available on Vercel.** No durable filesystem, LocMem
   cache, READ ONLY DB credential, no KV/Redis/Blob. Determinism +
   dedupe + `source_ref` carry it instead; true mutual exclusion at
   request-creation time is not achievable with approved resources.
3. **The dashboard cannot issue a Task ID** (PROTECTED_COLUMNS), so a
   row saved without one is AWAITING_TASK_ID and is not enrolled.
4. **SL02 reachable, not authenticable** - 38 units ready in
   `10_Deployment/sl02_systemd/`.
5. **Teams 19/20/22/23 staff ids NOT VERIFIED**; only Team 18 is
   enrolled for publishing.
6. Two pre-existing test failures, both live-Google reference checks.

## Next step

Nothing is owed in code. The open decisions are arming the switch,
updating the live worker's checkout, the SL02 cutover, and live
publishing - all of which need someone's go-ahead.

---

# Earlier

**2026-12-10 — PH Workspace six-tab integration: DONE and verified in production.**

Deployed commit `1aa72f5`, deployment `dpl_86MQRcYnxnZugmcAeSNmSyUqPfa6`,
alias `https://yarl-eod-validation-preview.vercel.app/department-eod/ph/`.
4799 tests pass locally (2 pre-existing failures, below); 379/379
authenticated production checks pass across all 30 team/tab
combinations.

## What changed

Six tabs, `Today's Tasks` inserted second. Every tab renders its
worksheet's own columns, read by name from its own header row:
assignments 16, tasks 20, 09:00 QA 17, escalations 22, EOD Summary 25
(was 9 derived counters), 15:00 validation 23.

Root cause of the "empty tabs": `ph_sheet.TABS` listed five worksheets,
so three were never read; and `EOD Summary`'s header is on row 1 while
the other five are on row 4.

New: `04_Build/department_eod/ph_tabs.py` (Table, filters, `narrow`,
`queue_states`, `display_rows`), `_ph_table.html`, `_ph_filters.html`,
`_ph_tasks.html`. Contract in `CONTRACT.md` §1.37.

## Carried-forward blockers (unchanged)

1. **SL02 is reachable but not authenticable.** 38 deployment-ready
   systemd units are in `10_Deployment/sl02_systemd/`; the exact missing
   access is in its README. 25 of the 26 Windows jobs stay on Windows
   until the cutover is approved.
2. **Live PostgreSQL publishing is NOT activated.** No authorization.
   The Add Task form writes to the Sheet only and says so.
3. **Teams 19/20/22/23 staff ids remain NOT VERIFIED.**
   `staging_ai.ph_holder_staff_map` is unconfirmed, fuzzy, stale and
   incomplete. The pages say so rather than filtering on a guess.
4. **Vercel's write audit is ephemeral.** The Sheet is the durable
   duplicate record (`CONTRACT.md` §1.33).
5. **Two pre-existing test failures**, both live-Google reference
   checks, unrelated to this work:
   `test_dm_matches_utharsika_tabs.py::test_the_reference_still_matches_the_live_team18_sheet`
   and
   `test_live_team18.py::test_every_url_comes_from_the_registry_and_none_is_composed_by_hand`.

## Next step

Nothing is owed on the PH Workspace. The open decisions are the SL02
cutover and live publishing, both of which need someone's go-ahead.

---

# Earlier

# RESUME: read this first

**Last updated:** 2026-12-10 (Asia/Colombo). Overwrite this file at every checkpoint. A fuller handoff for a new session:
`memory/handoff-2026-11-11.md` (older but still valid for background).

## Update 2026-12-10 (latest) - Automation audit, roster reconciled, durable duplicate guard, bounded refresh

Suite **4515 passed, 2 failed, 42 skipped** - the same 2 pre-existing
failures. Head **`f9364fe`**, pushed and deployed. Production
**119/119** on `f9364fe`, plus **19/19** on the new refresh control.

Done this session:

- **Jasmini five-vs-six resolved.** `ph_allocation_employee` holds
  **six** for team 23; `config/teams.json` held five. **Neethira Bens**
  (alloc 169, staffUserId 273) was missing and so invisible on her own
  team's page. Added. Five teams now total **24** people, not 23 -
  **CLAUDE.md still says 23 and needs the owner's one-line fix.**
- **Duplicate prevention made durable.** `seen_key` reads the write
  audit, which on Vercel does not outlive the request, so in production
  the key stopped nothing. `sheet_writer._existing_row` now asks the
  **Sheet** - same title, person and assignment date is refused as
  DUPLICATE before the append. CONTRACT.md 1.33.
- **A bounded hard refresh.** `?refresh=1`, honoured only when the
  cached reading is older than 90 s, else refused with the reason. The
  workers took real 429s at 09:04 and 09:06 today, so the bound is the
  feature. CONTRACT.md 1.34.
- **Phase 1 + 2 audits written**, in
  `07_Evidence/2026-12-10_automation_audit/`.

### Blockers to carry forward (stated, not worked around)

1. **No SL02.** No reference to it exists in this repo or
   `~/.eod_secrets`. Nothing can be migrated off Windows until its
   host, access method and owner are supplied. **Nothing was migrated.**
2. **No writable store.** The dashboard is `apirame_ro`, READ ONLY at
   the server, and CLAUDE.md forbids writing to a source system. So
   "durable transaction/audit storage" is impossible as configured, and
   a cross-host publisher lock is impossible for the same reason.
3. **The staff-id bridge is unconfirmed, fuzzy and stale.**
   `ph_holder_staff_map` has `confirmed_by` NULL on every row, uses
   `NAME_NEAR`/`NAME_EXACT_FIRST`, and three staffUserIds have moved in
   the live dashboard (Thuwaraga 122->229, Paul Roshan 49->123, Saranya
   66->213). Team 19 resolves 3 of 6. Teams 19/20/22/23 therefore still
   filter nothing and say so.
4. **The 1745 queue publisher is still dry-run** - verified in its
   registered action. Enabling it needs its own approval.
5. DM, eBay and AH remain **unconfigured** in the dashboard. DM's
   authoritative source is **PostgreSQL**, not a workbook.

## Update 2026-12-10 (earlier) - All five PH teams live on the Workspace; the Add Task write path fixed

Suite **4488 passed, 2 failed, 42 skipped**; the same 2 failures are
pre-existing, confirmed failing on a clean tree. Branch
`feature/all-department-eod-dashboard`, head **`cbb4da9`**, pushed.
Production live on `cbb4da9`, **119/119** authenticated checks.
Session detail: `memory/sessions/2026-12-10.md`.
Evidence: `07_Evidence/ui_screenshots/2026-12-10_production_ph_workspace/`
(git-ignored; it carries employee names).

- **All five PH teams are configured sources**, each read from its own
  workbook, via the Vercel secret `DEPARTMENT_EOD_SHEETS_JSON`.
  `config/sheets.json` is deliberately **untouched** - the live EOD
  publisher reads that file. Four defects had to be fixed first, and none
  was visible on the page: a default sheet id and one shared cache (every
  team would have shown Team 18's figures), `int()` on the real sentinels
  `NOT_VERIFIABLE` / `NO ID` (a 500 on two teams), Team 18's roster
  filtering out Renuha's and Jubista's rows (an empty page reading as
  "filed nothing"), and `roster_absent` putting Team 18's staff names on
  other teams' pages. CONTRACT.md §1.31.
- **Only Team 18 has approved staff ids.** The other four are null in
  `config/teams.json` until checked against `staging_ai`, which is owed.
  An empty roster means *do not filter and say so*, never filter
  everything out and never invent ids.
- **The Add Task form had never saved a row.** `sheet_writer` assumed the
  header was row 1; the live `Central Task Queue` has a banner there and
  its columns on **row 4**. Also a row number counted from `Task ID`,
  which new rows leave blank, and a `Value £/week` number input that
  could not submit `NOT_MEASURED`. CONTRACT.md §1.32.
- **The approved Team 18 write test passed**, once, through the
  production UI: 21/21, row 33, all twelve fields read back, exactly one
  row, `PENDING_SYNC`. **No BP reference is claimed** - the 17:45
  publisher still carries no `--live`, and enabling it needs its own
  named approval.
- **Owed:** `staging_ai` identity resolution for teams 19/20/22/23;
  `DEPARTMENT_EOD_WRITE_AUDIT` on durable storage (on Vercel the audit
  path is ephemeral, so the idempotency guard is per-invocation only);
  Jasmini's sixth person vs the roster file. D1 and the S-series are the
  developer's to file; **D2 is not drafted anywhere.**

## Update 2026-12-09 - Platform priorities 1-3 and 5 delivered, deployed and verified live

Suite **4307 passed, 2 failed, 42 skipped**; the same 2 failures are
**pre-existing on `origin/main`**. In-house host 19/19. Branch
`feature/all-department-eod-dashboard`, head `1cadc4b`, pushed.
Production: <https://yarl-eod-validation-preview.vercel.app>, live on
`1cadc4b`, **0 application errors**.
Deploy and rollback: `09_Documentation/DEPLOYMENT_RECORD.md`.
Starting point for the work: `09_Documentation/PLATFORM_PHASE0_AUDIT.md`.

- **P1 Enterprise UI.** Dark mode, sticky headers, horizontal table
  scrolling, filtering, sorting, KPI tiles, state blocks, 2 more
  breakpoints, print styles. Extends the host's existing design tokens, so
  **no existing CSS rule changed** - dark mode is ~25 token redefinitions.
  It lives in the HOST stylesheet so `department_eod` keeps shipping no CSS
  and no JS and its vendored copy still works; two tests enforce that.
  271 lines of vanilla JS, progressive enhancement, every entry point in
  try/catch. No second frontend framework.
- **P2 Sheet configuration** for all eight groups, `sheet_registry.py` +
  `automation/validate_sheet_config.py`. **No invented ids and no
  fallback**: an unconfigured group is never given another group's workbook,
  and a duplicate id is refused for both groups naming it. Team 18 is
  reported as configured *in code* (`ph_sheet.SHEET_ID`), not unconfigured.
  Nothing in the live reading path changed.
- **P3 Schedule monitor**, read-only, from a snapshot the workstation
  writes - a Vercel function cannot query that machine's scheduler.
- **Build provenance** (`stamp_build.py` + `build_stamp.py`): a CLI deploy
  records no commit, so the page now states the commit it was built from,
  and says when the tree was dirty. It never falls back to the local HEAD.

### What the schedule snapshot actually found, 2026-12-09

Of 34 jobs: 12 OK, 6 running, 5 disabled, 1 asking for a human (exit 3),
1 source down (exit 4), 4 genuinely failed, **2 never run**, **3 killed by
console close**.

- `PH_Auto_Publish_Gate_Recovery_team19` and `_team20` are registered,
  enabled and have **never executed** (last run 30/11/1999). Two teams
  appear to have gate recovery and have none.
- **`Team18_Daily_0900_Validation` was killed at 09:00:30 this morning**
  with 0xC000013A - a console close, not a script error. So were
  `Team18_All_Teams_EOD_1755` and `Amazon_PH_Monthly_Dashboard`. This is the
  shared 09:00 validation for all five PH teams.

### Two findings worth keeping

- **Exit codes must not be flattened.** Calling every non-zero result
  FAILED produced nine undifferentiated reds, several of which were the
  system working as designed (exit 3 = a row is owed a human; exit 4 = a
  source was unavailable and the job refused to invent a reading). The
  vocabulary is CONTRACT.md §5.1 and is imported, not invented.
- **Probe the rendered page, not the code.** Browser probing found the
  theme toggle reporting `aria-pressed="false"` while dark was active. It
  also produced two false alarms whose corrected measurements justified
  leaving the code alone - `hidden` is an attribute, not an inline style,
  and the first sortable header belonged to a one-row table.

### Still open

- The schedule monitor shows **no job state in production**: the snapshot is
  not committed (CLAUDE.md forbids it, and it would be stale). Giving it
  live data needs a shared store decision nobody has made.
- **P4 integration interfaces** (task create/edit/assign, escalations,
  Sheets write-back, Firestore) are not started. None may be activated
  before its source contract and authorization are confirmed.
- Seven groups still have no workbook id. `validate_sheet_config.py` exits 3
  until they do.

## Update 2026-12-08 (latest) - Department EOD Validation module built, read-only, not integrated

Suite **3849 passed, 2 failed, 42 skipped**; the 2 failures are **pre-existing
on `origin/main`** (reproduced on a clean worktree at `63d6b86` before today's
code - a git-ignored `config/team18_mywork_sources.json` and a stale pinned
`EOD Summary` header reference). Branch `feature/all-department-eod-dashboard`.
Detail: `memory/sessions/2026-12-08.md`; doc:
`09_Documentation/DEPARTMENT_EOD_MODULE.md`.

- **Built `04_Build/department_eod/`** - the five-tab EOD validation module for
  Tamilselvan's Django app (`digitweb-eod` branch `prod`,
  `eod.ledsone.co.uk`): Department Overview, PH / Utharsika, Amazon AH, eBay,
  Graphic Designing. **184 new tests, all passing.**
- **It stores nothing.** No model, no migration, no table, no permission row,
  so `manage.py migrate` has nothing to do for it and it cannot corrupt any
  state. The numbers already exist - one source,
  `staging_ai.eod_task_alignment_daily` - and duplicating the collector that
  makes them was out of scope.
- **The Django layer is tested for real** against Django 6.0.2 (the host's
  version) using verbatim copies of the host's `signed_in` / `page_context` in
  `06_QA/tests/django_host/`; a parity test diffs them against the `prod-wt`
  checkout and **skips with a reason** when none is present.
- **Blocked on a GRANT, not on code.** `eod` has no `USAGE` on `staging_ai`
  and no `SELECT` on the alignment table, so **the module has never read live
  data** and every tab currently renders `DB_UNAVAILABLE` with its reason. The
  two-line least-privilege grant is in the doc; an owner must run it.
- **Nothing ships as CONFIRMED.** `PH / Utharsika` is `UNMAPPED` (PH is a team
  spread across several source departments, not a department);
  Amazon/EBay/Design team are `PROVISIONAL` pending each lead's confirmation.
- **Four columns are permanently NOT VERIFIED / NOT INSPECTED**, each with its
  reason on the cell - including Validation, because all 113 BLOS keys under
  `department = 'eod engine'` are still `proposed` with no approval.
- **Still owed by the owner:** the GRANT, the DSN file, the three mapping
  confirmations, D1's dated binary rule in the Developer Dashboard, and D2
  (written by the developer without LLM help).

## Update 2026-12-04, 17:22 - PH all-teams evening EOD moved to 17:15, and it RAN

Suite **3507 passed, 5 skipped**. Not committed. Detail: `CONTRACT.md` §1.30.

- **Requested:** *"ph oda all team sheet um eod vanthu 17.15 ku eod script
  run aaganum"*. Done, and **it ran live at 17:15:01 → 17:21:38, rc=0, all
  five teams A+A2 PASS** (team18 65.2s, team19 61.4s, team22 59.0s, team23
  64.3s, team20 58.6s). First all-teams evening run ever to finish - the
  2026-12-03 one was slept on after team18.
- **The cutoff had to move with the trigger, 17:45 → 17:15.** `load()`
  refuses `run_at < cutoff` and `run_three_source_checkpoint` refuses a 1745
  checkpoint before its cutoff without `--force`, so a 17:15 trigger on a
  17:45 cutoff was only reachable by bypassing a guard. Both moved in all
  five PH configs; `approved_by` is now the requesting user, **Apirame is
  not credited with 17:15**, `management_signoff` stays `PENDING`, and 17:50
  + 17:45/17:55 are kept in `_approval_history`.
- **Cost:** an EOD filed 17:15-17:45 misses that evening's reading and is
  picked up by the next 09:00 run (idempotent `history_block.merge`). The
  15:00 deadline did not move. No 429: the run ends ~3 min before the 17:25
  second triggers of the queue publisher and the DM sweep.
- **Two defects found and fixed, neither caused by the new time:**
  (a) `0xC000013A` on this task does **not** mean the run stopped - the
  `cscript` launcher died at 17:15:57 while `cmd`+`python` finished
  detached; count started blocks and look for the PID before restarting,
  or two `--live` runs hit the same workbooks. (b) **the test suite was
  appending fabricated all-`PASS` blocks (`elapsed 0.0s`) to the production
  summary logs** - both runners now refuse to write under
  `PYTEST_CURRENT_TEST` unless `PH_RUN_SUMMARY_DIR` is set. Blocks in those
  files before 2026-12-04 17:20 showing `elapsed 0.0s` are test artefacts.
- **Flaky, not investigated:** `test_verify_ebay_delivery.py::test_reading_an_employee_sheet_refuses_while_the_layout_is_unverified`
  failed once (*"no sheet_id recorded for staff 242"*) then passed with no
  change - order- or state-dependent.

## Update 2026-12-04, 17:12 - eBay queue dropdowns fixed LIVE

Suite **3506 passed, 5 skipped**; eBay repo 310; Node 79+112+96. Not committed.

- **The live `Central Task Queue` had no `Assigned To` and no `Publisher`
  dropdown.** Added, rows 5-500, strict, by
  `automation/repair_ebay_queue_dropdowns.py` (dry run default; `--live`
  backs up to `~/.eod_secrets/ebay_queue_backups/` first). Values come from
  `_roster()` and the authorised publishers at run time, so sheet and
  resolver cannot drift. Priority/Status/Sync/Objective were already correct
  at rows 5-500 - an earlier "rows 5-60" note was my own read-window artefact.
- **`config/ebay_mywork_sources.json` created** (git-ignored; the gitignore
  line was missing, which would have committed 8 staff names). It supplies
  the names `_roster()` needs - without it no eBay task can resolve an
  assignee. `sheet_id` left null: no employee sheet has been opened.
- Three key bugs fixed: the template and `verify_ebay_delivery.py` both read
  `employees` where the code reads `sources`; `POSITION_SQL` compared a
  bigint `post_id` to a text `item_id` holding `BP-<n>`.
- **Still blocked, unchanged:** `dsn`, `approved_by`, `enabled`. Plus
  authorisation to open employee My Work sheets, the lead's confirmation of
  the 7 Dashboard pairs, and who the LEADREV reviewer is.

## Update 2026-12-04, evening — eBay Apps Script derived and executed

Suite **3437 passed, 5 skipped**. Not committed. Detail:
`memory/sessions/2026-12-04.md`. Report:
`09_Documentation/EBAY_APPS_SCRIPT_VERIFICATION.md`.

- **eBay registered as a seventh publish profile**: `EBAY-QUEUE-` /
  `EBAY_QUEUE`, own log, heartbeat and overlay. Grants nothing:
  `task_id_prefix` raises while the namespace is PROPOSED, and no publisher
  is authorised. The worker can now IDENTIFY an eBay request instead of
  answering `unknown team 'ebay'`.
- **`automation/generate_ebay_apps_script.py`** derives four `.gs` files from
  the Team 18 source by a declared substitution table (eBay is DM-shaped:
  no `team_id`, word-shaped token, so it is not the numeric generator's).
  `test_ebay_apps_script.py` regenerates and compares — 38 tests.
- **The generated code was EXECUTED**, not just diffed:
  `06_QA/tests/gs/test_ebay_queue_validation_gs.js`, 78 checks, 0 failed,
  covering all eight functions the brief names. Add/Edit write no cell
  value; one click appends exactly one request row with an empty BP Ref; a
  second click, an INVALID row and a declined confirmation all append
  nothing.
- **Priority conflict resolved, and the sheet was the wrong side.**
  `PRIORITY_MAP` has eight keys (four bands + P0-P3) and
  `.get(label, "TASK")`, so a task marked plain `URGENT` from PH's dropdown
  publishes as an ordinary TASK. The eBay workbook now carries the approved
  eight. PH's own sheet was NOT changed.
- **Defect fixed in shared code**: `test_publish_profile.py` read
  `task_id_prefix`, which raises for an unapproved namespace — so one
  PROPOSED team turned a seven-team uniqueness check into an error that
  checked nobody. Added `declared_task_id_prefix`. Second instance of this
  class; the first was `assert_isolated`.
- **Still BLOCKED on three approvals**, none of them mine: the `TMP-EBAY-`
  namespace (PROPOSED), an authorised publisher (candidate staff_id 242
  from a NAME match only — `resolve_publisher` says a name match authorises
  nothing), and the per-employee Dashboard-id -> staff_id mapping
  (UNRESOLVED; `public.auth_user` holds no row for the nominated account).
  Nothing is installed and nothing was published.

## Update 2026-12-04, afternoon — teams 22/23 delivered; DOOR 0 added

Suite **3397 passed, 5 skipped**. Committed, `0a1207c`. Detail:
`memory/sessions/2026-12-04.md`.

- Three tasks reached employees and were verified on their own sheets:
  BP-714996 (Ilakkiya row 37), BP-714997 (Dilani row 45), BP-714998
  (Theepana row 45). LEADREV mirrors open to Jubista 110 / Jasmini 139.
- `publish_earliest` **09:00 APPROVED** for teams 22 and 23 (their own
  assignment checkpoint). Team 18 stays 17:45, and the 17:45/17:55
  reconciliation rule is untouched and now pinned by a test.
- **`submit()` now asks the gate first** (`fn_mywork_task_check`, DOOR 0).
  A task the gate would hold is NOT written, so its `source_ref` is not
  spent and the Task ID stays usable. Both live routes are covered. Two
  Task IDs were lost this morning exactly this way.
- Blocked on other people: Jubista (BP-714995 Q8 is a correct hold),
  Jasmini's `#REF!` sheet, `JOB:NLED_LISTING_PACK`'s owner, and
  `mcp_dbhub` for the two DDL fixes.

## Update 2026-12-04 — eBay Team registered, PROPOSED, nothing enabled

Suite **3365 passed, 5 skipped**. Uncommitted. Full detail:
`memory/sessions/2026-12-04.md`.

- A **seventh team profile**, `ebay`, plus `config/ebay_pilot.json`.
  eBay is a *department* in `v_staff_directory`, not a
  `ph_allocation_team` row, so it is modelled on `dm_pilot.json`, not on
  `_ph_team`.
- **Nothing is enabled.** `task_id_prefix.state = PROPOSED` (so
  `collector.task_id_namespace` REFUSES `ebay`), `publishers.entries` is
  empty, all 8 roster mappings are unconfirmed, no privileged-role
  authorisation, no Windows task, and **eBay is deliberately absent from
  `config/ph_morning_run.json`** — so the one approved all-teams trigger
  does not touch it. The five live teams are unchanged.
- Its checkpoint job names say **1130 / 1755**, eBay's own approved times,
  and both carry `Queue` so they cannot be mistaken for the separate eBay
  reporting project's `eBay_EOD_Validation_1745` task.
- **Latent defect found and fixed:** `assert_isolated()` used
  `all_namespaces()`, which raises for an unapproved team, so one PROPOSED
  namespace blinded the prefix-collision check for every approved team —
  blind exactly when a team is being added. It now compares **declared**
  prefixes (`declared_namespaces()`); approval still gates use. 2 tests
  repointed, 3 added.
- **The blocker that matters:** `ph_holder_staff_map` has 24 rows and
  **none** for any of the 8 eBay staff ids, so the `staffUserId` bridge
  does not reach eBay. eBay Dashboard assignee ids (3, 4, 5, 6, 7, 12)
  join to canonical staff ids through **no table anywhere**. Routing work
  needs a per-employee written confirmation.

Next: the requester owes four inputs — approval of `TMP-EBAY-`, the
authorised publisher(s), the per-employee identity confirmations, and
09:00 vs 11:30 for the eBay baseline. Nothing is waiting on me.

## Update 2026-12-03 (latest) - column U live AND populated on all five teams

`CONTRACT.md` **1.18 / item 28 closed / item 29 new**. Suite **3246
passed, 5 skipped**. Commits `8be91c9` (header) and `5e1a0da`
(populate + corrections), pushed.

- `Assigned Task vs EOD Validation` is at **U1** of all five
  `Three-Source Task Detail` tabs and `validate_headers` accepts each.
  The tabs were exactly **20 columns wide**, so `add_cols` widens by one
  first; a 429 was waited out.
- **Populated by the existing scheduler, not a new run.**
  `Team18_Daily_0900_Validation` is the ONE approved trigger for all five
  teams (`run_all_teams_0900_hidden.vbs` -> `.cmd` -> `.py` ->
  `config/ph_morning_run.json`). It ran 09:14:44-09:24:58, **rc=0, five
  PASS**. I had wrongly reported this scheduler absent; see 1.18.
- Read back with `06_QA/read_back_eod_validation_column.py` (read-only,
  22s-paced): **2045 rows, 500 REVIEW, 8 MISMATCH, 1537 blank**.
  Blank = historical rows written before the column existed; the tab is
  append-only and nothing back-fills a verdict.
- **No MATCH anywhere, by design**: `daily_task` has no BP Ref column, so
  the only route to MATCH is unreachable until the item-ID substitute key
  is approved (item 25).
- **OPEN ITEM 29, found by the new column:** every `Central Task Queue`
  row is attributed to EVERY member of the team, so `BP-479516`
  (truly staff 356) also appears as staff 324, staff 33 and two
  `NOT_VERIFIABLE` allocs. Causes: `run_three_source_checkpoint.py:720`
  `mine_queue` filters only on `assigned_to` being non-empty, and
  `reconcile` defaults an unattributed queue row to the employee being
  processed. **Queue-sourced verdicts are about the wrong person.** Not
  fixed: the fix changes every team's Detail content and row counts.

Next: requester's call on item 29 (the `assigned_to` filter) and item 25
(approve or reject the item-ID key). Nothing is waiting on me.

## Update 2026-12-03 — DILAKSI PUBLISHES; THE CLICK IS NOW CHECKED

Pushed to `ledsone-tech/Apirame-EOD-Validation`,
branch `feature/dm-eod-dilaksi-pilot`: `776fc28` (the 429 retry work below)
and `b05253c` (this). Suite **2652 passed**, same 14 pre-existing failures
and 2 collection errors, **zero regressions** (diffed against a baseline run
with the changes reverted).

- **Dilaksi (staff 51) is an approved DM publisher**, with Muguntha.
  Identity joined on `staff_id`, never the name — `v_staff_directory` 51 and
  `management_aios.staff_dashboard_records` 51 agree on name, `DWL 046`,
  designation and joined date 2022-11-29; `registry.staff_contacts`
  corroborates; the requested address is the one that table holds for id 51,
  on exactly one row; and Drive shows that address already holds **writer**
  on the DM workbook. `registry.staff_contacts.company_email` is **NULL** for
  her — recorded, not glossed. **No management sign-off beyond the
  requester** (she is not the lead; 24 is); the overlay records that in a
  `management_signoff` field.
- `config/dm_pilot.json` names four and approves **none**. The grant is in
  `~/.eod_secrets/dm_publishers.json`, which may now fill `approved_by`,
  `approved_at` **and `session_emails`** — nothing else. Deleting the file
  withdraws publishing; deleting one entry withdraws one person.
- **THE REAL FIX: the worker authorised the queue row's `Publisher` CELL and
  only logged the address of whoever clicked.** The workbook is
  `anyoneWithLink: writer`, so anybody could type an approved publisher's
  name in that cell and send work under their authority.
  `task_queue.authorise_click` now refuses blank / unregistered /
  unapproved / no-Publisher-named / **mismatched** clicks, and runs **before
  `_promote_if_ready`**, the first sheet write. It can only refuse:
  `Publisher.authorised` ignores addresses, and `resolve_publisher` is
  untouched so the 17:45 / 08:30 passes still work without one.
- **`DM_Publish_Request_Worker` registered, running, LIVE**, `--interval 60`
  (not 20 — see the quota note below), windowless host (a closed console
  killed `DM_Dashboard_EOD_1755` with 0xC000013A on 12-01). Heartbeat on the
  sheet at `Publish Requests!L1`. Installer now takes `-Team`.
- Publisher dropdown synced on the live tab: Muguntha, **Dilaksi**, Sathees,
  BOT. `sync_dm_workbook.py --apply`, structure only, no data row written.

**NEXT STEP — only Dilaksi can take it.** The four `.gs` files
(`DM_PUBLISHING_ACTIVATION.md` §2) have never been confirmed installed and
`Publish Requests` has never held a row. Nothing here can install a bound
Apps Script project (token is `spreadsheets` scope) or tell whether one is
there. She must sign in, add one genuine task, pick **Dilaksi** as Publisher
and click Publish. Do **not** write a `Requested By` row for her: that forges
the authorisation event the gate exists to check.

**TWO OPEN ITEMS, written up and deliberately not repaired:**

1. **`TMP-DM-0001` → `BP-589157` was published under `TEAM18-QUEUE-`**, with
   `owner_bot = TEAM18_QUEUE`, on 2026-11-27 — somebody omitted `--team dm`.
   It delivered (gate `SENT`, on staff 51's sheet at 13:59:01, **10m53s**
   after submit; `closed_at` NULL, so open). But the **DM duplicate guard
   looks for `DM-QUEUE-TMP-DM-0001`, which no post carries**, so
   **republishing that Task ID would create a second live task.** The DM
   reconciler already said so on 11-27 at 14:52:43. Repair is the
   `person_board_post` owner's call. `DM_PUBLISHING_ACTIVATION.md` §8.
2. **The DM workbook is `anyoneWithLink: writer`.** A link-holder cannot
   publish (blank session identity → refused) but can still edit queue rows
   and report tabs. Needs the owner in the Drive UI; this project's token has
   no Drive scope. §9.

Still open from 12-02: `team19/22/23_delivery.json` `poll_seconds: 20`;
no stdout logging on the three DM tasks; the `ops_admin` password I exposed
on 12-02 **still needs rotating**.

## Update 2026-12-02 — THE 429 WAS NOT THE DEFECT, THE RETRY WAS

Suites **2631 passed** (14 unrelated failures + 2 collection errors, all
pre-existing: publisher approvals, the node `.gs` suites, fastapi — none
reference `dm_writer`). Working tree: `dm_writer.py`, both DM runners, and
new `06_QA/tests/test_dm_writer_retry.py` (14 tests).

- **Root cause of a whole lost day: four publish-request workers poll Sheets
  every 20 seconds, for ever, and a failed pass polls again instead of
  backing off.** They keep the per-user read quota pinned, so every DM
  checkpoint meets 429 whenever it runs. `team18_delivery.json` uses
  `poll_seconds: 900`; **team19/22/23 were registered at 20** — still unfixed,
  needs a config decision. Stopping the four worker tasks clears the quota in
  about a minute; they relaunch on their own 10-minute trigger.
- **`dm_writer.retry` could not clear a per-minute quota.** 3 attempts, waits
  of 2s and 4s, gave up after **6 seconds**; the quota resets on a
  **60-second** boundary. Now 6 attempts / 2,4,8,16,32 = **62s**, plus
  `Retry-After` support capped at 64s. Team 18's `run_live_checkpoint.retry`
  already had this; DM was the weaker copy. **Copy the hardened one, do not
  write a third.**
- **`open_by_key` was outside `retry` in both DM runners.** It fetches
  workbook metadata, so it spends read quota and 429s like a tab read — it
  killed the 09:00 recovery before a single tab was touched. Wrapped in both;
  a structural test now fails if either calls it unprotected.
- **The three DM scheduled tasks redirect nothing**, so the 06:00 crash left
  no log at all and was only attributable via Task Scheduler event 201
  (`2147942401` = exit 1). Still unfixed. Team 18's `.cmd`-with-log pattern is
  the fix.
- Recovered: **2026-12-01 `dm_dashboard` + `DM EOD Summary`** (the 17:55 job
  was killed on 12-01, rc `0xC000013A`) via
  `run_dm_task_report.py --date 2026-12-01 --tab both --live` — the any-date
  runner, 16 rows per tab, no run key spent, 11-27/11-30 preserved. The 17:55
  checkpoint **cannot** do this: `work_date = now.date()`, no back-date path.
- Recovered: **2026-12-02 09:00 assignment checkpoint** at 17:03, labelled
  `MANUAL RUN ... RETROSPECTIVE: collected 663 min after the 06:00 cutoff`.
  16 QA rows, 21 today's assignments, archive row appended, ledger `OK`.
- **Still open:** the `staging_ai` reader is `ops_admin`, which
  `ph_reader.FORBIDDEN_USERS` names and `config/dm_pilot.json` does not
  authorise. `common` exists on the same host as a non-forbidden candidate but
  nothing records it as approved. Use
  `ph_dashboard_privileged_role_authorised` (role + `authorised_by` +
  `authorised_at`) or switch the role — do not edit `FORBIDDEN_USERS`.

## Update 2026-11-23 — DM WORKBOOK NOW MATCHES THE TEAM 18 WORKBOOK
## Update 2026-12-02 — `EOD Card Detail` DELETED, cards retired

`CONTRACT.md` **1.12.0 §1.14**. Suite **3123 passed**. Read §1.12 only
together with §1.14: **the "nothing is lost" guarantee was deliberately
reversed the same day.**

- The user asked for `EOD Card Detail` and
  `EOD Summary archive 2026-12-02` gone from **all five** workbooks and
  for per-card rows to stop being maintained. They were told first that
  the card tab was live and the only remaining copy, and chose it.
  **9 tabs, 384 rows, deleted on purpose** (team18 40+40, team19 65+65,
  team20 22, team22 24+24, team23 52+52).
- **`ph_dashboard.public.daily_task` is untouched** and is the full
  per-card record. Every deleted row was exported first to
  `03_Data/retired_eod_tabs/` (git-ignored: staff names + work text) by
  `automation/remove_retired_eod_tabs.py` — the only script here that
  deletes a worksheet. It matches the two titles **exactly**, not by
  pattern, so `EOD Summary archive 2026-12-01` survived untouched, and it
  refuses to delete if the export fails.
- **The switch: `EOD_CARD_DETAIL` is out of `tsr.TABS`**, so nothing
  writes it and nothing recreates it. Spec kept, unused, in the new
  `tsr.RETIRED_TABS`.
- `06_QA/read_back_eod_summary.py` now **FAILS if a retired tab
  reappears** (it used to read the tab as proof of preservation).
- Dangling pointers fixed: sweep-back sweeps 2 tabs not 3;
  `Details Link` names the workbook only; the `Work Summary` truncation
  marker points at `daily_task`; `setup_eod_tabs_for_team.py` no longer
  creates the tab, so the next team does not get it back.
- `EOD Summary` itself is unchanged — 24 columns, all §1.12 refusals, and
  rows per date still 5 / 6 / 4 / 3 / 6.

## Update 2026-12-02 — RENUHA TEAM IS PH TEAM 20, REPORTING LIVE

`CONTRACT.md` **1.11.0 §1.13**. Suite **3123 passed**. **FIVE teams** now:
18, 19, **20**, 22, 23.

- **4 of 4 identities resolve**, on `ph_staff_user_id` alone: Renuha
  (alloc 154 → staff **114**, the lead, confirmed independently by
  `sub_team_lead`), Shanthini (155 → **36**), Tharshana (156 → **144**),
  Vaishnavi (157 → **324**). No unresolved member.
  **Traps:** staff_id 144 is Tharshana but allocation id 144 is team 19's
  lead; and `daily_task.employeeId` is the **allocation** id (154-157),
  not the staffUserId.
- **EOD reporting is live and PASSES**: 4 rows per work date, verdicts
  REVIEW only, KPIs reconciling, 22 card rows. Checked against
  independent SQL. All five teams pass together: 5/6/**4**/3/6 rows
  per date. `06_QA/read_back_eod_summary.py --all-teams` picks team20 up
  on its own.
- **Joined the ONE 09:00 run** (`config/ph_morning_run.json`, order 5).
  **No scheduler created or modified.** Five teams on one trigger is a
  measured quota cost, recorded as `_fifth_team_cost`.
- **THE BLOCKER (item 16): 3 of 4 members cannot be delivered to.**
  Shanthini, Tharshana and Vaishnavi use the v3 one-screen My Work layout
  and their sheets hold **no formula at all**, so `sheet_refresh` has
  nothing to rewrite and **no v3 sheet writer exists in this repo**. Only
  Renuha's own sheet (v2) is refreshable. PostgreSQL submit and the
  Supabase v2+v3 rebuild would work for all four.
  `engine_config.mywork_v3_staff_ids` says which feed BUILDS run, **not**
  which layout a sheet uses — read the sheet.
- **Publishing is OFF and stays off** (item 17): `publishers.entries`
  empty, and `Team20_Publish_Request_Worker` deliberately **not**
  installed — it would run doing nothing. Needs a dated approval; being
  the lead is not one.
- New: `automation/install_team20_secrets.py` (copies the shared PH
  credentials file-to-file without reading or printing a value) and
  `automation/setup_eod_tabs_for_team.py` (team-generic; sets the three
  EOD tab headers on an EMPTY tab, refuses if it finds one data row).
- Item 18: a worker starting at logon does not run while the PC is logged
  off. True for all five teams; a hosting decision, not a code one.

## Update 2026-12-02 — `EOD Summary` IS EMPLOYEE-WISE, ALL FOUR TEAMS

One row per employee per work date, however many work cards they filed.
`CONTRACT.md` **1.10.0 §1.12**. Suite **3102 passed**, 5 skipped.

- **The tab was one row per work card** — 181 card rows across the four
  workbooks. All 181 moved whole to a new live **`EOD Card Detail`** tab
  and to a dated **`EOD Summary archive 2026-12-02`**, both verified cell
  for cell BEFORE the live tab was cleared. New **`EOD Dashboard KPIs`**
  tab, one row per work date, every counter summed from the summary rows
  themselves. Migration:
  `automation/migrate_eod_summary_to_employee_wise.py` (dry run default).
- **Read back from Google, all four PASS**: rows per date equal the live
  `ph_allocation_employee` membership — team18 5, team19 6, team22 3,
  team23 6 — each employee once, KPIs reconciling.
  Verifier: `06_QA/read_back_eod_summary.py --all-teams`.
- **No deadline and no scheduler changed.** `Timeliness` relabels the
  verdict the existing cutoff already produced; the new module holds no
  time value. The one 09:00 job was re-verified against the new code
  (B/A/A2 PASS, B's key already spent, snapshot not restamped).
- **No separate 15:00 EOD job exists for any PH team.**
  `Team18_EOD_Validation_1500` and `Team18_EOD_Reconciliation` are both
  **Disabled**; the only enabled 15:00 job is `DM_EOD_Validation_1500` —
  Digital Marketing, different repo (`~/dm-eod-d1`), a live dependency.
  **Do not disable it.**
- **`PASS`/`FAIL` stay unreachable** on `Validation Result`, `VERIFIED`
  unreachable on `Evidence Verification` (nothing fetches a proof link),
  and `Blocked` is 0 because `daily_task.status` has only `Done` and
  `In Progress` and `blocker` is empty on all 4,960 rows.
- **Defect found and fixed:** team 19's `EOD Summary` was right (6 rows)
  but `config/team19_mywork_sources.json` lists 4 of 6 live members, so
  Thuwaraga and Paul Roshan were reported as `staff 135` / `staff 134`.
  `ph_allocation_employee.name` is now carried on `Identity.alloc_name`
  as a **display-only** name fallback; resolution still goes through
  `staffUserId` alone. **The registry still owes those two entries with
  their My Work sheet ids** — open item 14.
- **Open:** item 14 (team-19 registry), item 15 (`Assigned Task Count`
  read 25 for Jasmini against 4 work cards — a question about the
  existing count, untouched here).

## Update 2026-12-02 — THE TEAM 23 PUBLISH WORKER WAS DOWN 09:56-13:31. KEEP-ALIVE TRIGGER ADDED

Jasmini published TMP-23-0001 at **09:56:24**; the worker only started at
**13:31:19** (at-logon trigger, nobody logged on) and submitted **BP-710253**
at 13:31:59. `automation/install_publish_request_worker.ps1` now registers a
second trigger - every **10 minutes**, indefinitely - and team23 was
re-registered: logon + `PT10M`, state Running, heartbeat 14:06:41 idle.
Then, on written instruction the same day, the worker was made to finish the
job: `publish_feed` (the second whitelisted write, `CONTRACT.md` §3.1a),
`collector/sheet_refresh.py` (rewrites the `r=` stamp in B4 and nothing else),
and `deliver_now` (`TASK_SAVED → FEED_UPDATED → SHEET_REFRESH_PENDING →
DELIVERED`). Commits **348d895** and **a044ebe**, pushed 14:27 SL. Suite
**3076 passed**, 5 skipped. Pilot on staff 216 / BP-710253 **DELIVERED**, read
back at row 34, employee cells intact.

**Open:** teams 18/19/22/DM still have the single at-logon trigger (re-run
`install_publish_request_worker.ps1 -Team <team> -Live`), and the two v3 pilot
employees (198, 33) have written sheets with no IMPORTDATA, so the B4 step is
correctly refused for them. Details: `memory/sessions/2026-12-02.md`.

## Update 2026-12-01 — THE 09:00 EOD WAS LOST TO A 4-MINUTE DB OUTAGE. RE-RUN, AND RETRY ADDED

Suite **2935 passed**, 5 skipped. Working tree has **uncommitted** changes to
`automation/run_all_teams_0900.py` and `06_QA/tests/test_all_teams_0900.py`.
No database row changed; one authorised live re-run.

- **`ph_dashboard` was unreachable ~09:04-09:08.** Phase B passed for all four
  teams; phase A returned **rc=4** for all four, each after a uniform 45.6s
  (two connect timeouts). A2 correctly skipped. Four leads' `EOD Summary` and
  `15-00 EOD Validation` tabs kept the 27 Nov block all morning.
- **Re-ran the real scheduler action** `run_all_teams_0900.cmd` at 09:37:38 →
  09:43:45, **rc=0, four teams PASS/PASS/PASS**. 11-30 is on both tabs
  (`Collected At 2026-12-01T09:39:51+05:30`), 11-27 preserved, and the 09:00
  snapshot was **not** restamped (B ~0.8s, original read times reported).
- **Fix 1: a source outage is now retryable.** `worth_retrying(rc, out)`
  retries rc=4 when `source_gate.is_transient` says the blocker is transient —
  the collector's own classifier, so a rejected password is still reported at
  once. Only the `ph_dashboard ... UNAVAILABLE: <detail>` line is classified,
  never the whole stdout: the run's own banner contains `"role "`, which
  `is_transient` reads as permanent.
- **Fix 2: a failed phase now logs its own reason.** The child's stdout was
  captured all along and dropped; the log said "a required source was
  unavailable" four times without naming the source or the error. Non-PASS
  phases now log their last 25 non-blank lines.
- **Open, for a human:** every 11-30 row reads `EOD Activities 0` /
  `EOD Submitted NO` and `PH Daily Register Validation` collected 0 rows for
  that date. A control re-derivation of 11-27 reproduced its EOD column
  exactly, and all five sources read OK, so this is the sources' true answer,
  not a collection failure — but whether nobody submitted an EOD on Monday
  30 Nov is a question for the leads. Details: `memory/sessions/2026-12-01.md`.

## Update 2026-11-27 — A DM TASK WENT OUT AS TEAM 18. FIXED

Branch `feature/team18-three-source-eod`, **committed and pushed**. Suite
**2610 → 2648 passed**, 5 skipped. `CONTRACT.md` 1.5.0 §1.8. Nothing
published to Google; **no database row changed** — every DB call read-only.

- **The incident.** `TMP-DM-0001` for Dilaksi (staff 51) was published at
  13:48:08 SL as **BP-589157** with `source_ref = TEAM18-QUEUE-TMP-DM-0001`,
  `owner_bot = TEAM18_QUEUE`. The lead rejected it at **14:17:01**
  (`REJECTED BY LEAD (staff 24): Reason OK`), so it is **closed** and
  `PERSON_SHEET_FEED` will not render it again — row 14 still reads `SYNCED`.
- **Root cause: `GoogleQueueReader.rows()`.** It stamped the literal
  `"TEAM18_QUEUE"` and called `source_ref_for(temp_ref)` with no team,
  although the reader knows its team from `pilot_path`. All three
  `sync_one` call sites (17:45 publisher, publish-request worker, publish
  API) take their row from it, so one fix covered all three.
- **`publish_profile.DM` already held the right values.** So did
  `dm_queue.source_ref_for` — which is **referenced only by tests**. The
  correct DM builders were dead code on the submission path.
- **Two more leaks found that the brief did not name.**
  `queue_reconcile.reconcile` rebuilt the key with no team, so every DM row
  came back `NEEDS_HUMAN` "no post carries this row's source_ref" about a
  post the caller had already fetched; and
  `import_assigned_tasks_to_queue.task_source` matched `TEAM18-QUEUE-` only,
  reporting a human-published DM task to the DM lead as bot-assigned.
- **New guard: `publish_profile.assert_identity`.** `source_ref` prefix names
  the team, `owner_bot` must be that team's bot, assignee must be on that
  team's roster — checked before `board.submit`, in dry run and live alike.
  This is the check that would have refused BP-589157.
- **Duplicate protection: `queue_reconcile.sibling_source_refs`.** The
  lookup now follows the **task id**, so correcting the prefix cannot
  resubmit what the old prefix already created. Verified live, read-only:
  `DM-QUEUE-TMP-DM-0001` finds 0 rows, `TEAM18-QUEUE-TMP-DM-0001` finds
  BP-589157 → recover, submit nothing.
- **No defaults left.** `Submission.bot` has none; `team_profile.key_for_config`
  raises on an unknown pilot path; a bot-less draft is a blocking
  `OWNER_BOT` finding.
- **Team 18 untouched and asserted** — prefix, bot, job names, `--status`
  banner, and `source_ref_for` with no team argument all byte-identical.

### Owed on this change

1. **BP-589157 is NOT corrected.** Assessment and risks:
   `09_Documentation/BP-589157_REMEDIATION.md`, `CONTRACT.md` §7 item 12.
   Needs authorisation; the system is read-only against every DB by contract.
2. **D1** (one binary rule, a number and a date, requester's own words) and
   **D2** (developer's own words, no LLM) — not drafted, deliberately.
3. **S3 breach, reported not hidden.** The commit carries BOTH this change
   (~230 non-test code lines) and the previous session's Task ID namespace
   work (~418), because they share four files and splitting them would
   create a commit whose suite does not pass.

## Update 2026-11-27 — DM TASK IDs ARE `TMP-DM-NNNN`, TYPED BY HAND

Branch `feature/team18-three-source-eod`. Shipped in the same commit as the
cross-team identity fix above. Suite **2572 → 2610 passed**, 5 skipped.
Nothing published to Google; no database touched.

- **`CONTRACT.md` §1.7 (new), contract version 1.4.0.** `dm.task_id_prefix` =
  `TMP-DM-`, `issuing: MANUAL_ONLY`, **APPROVED by Apirame
  2026-11-27T11:51:46+05:30**, `management_signoff` PENDING. The contract block
  was written and approved **before** the code.
- **`MANUAL_ONLY` means `issue_task_ids.py --team dm` writes no cell.** It
  reads, validates and reports: `MISSING_BP_REF` (malformed),
  `DUPLICATE_BP_REF`, `FOREIGN_TEAM_REF` (another team's id, new code),
  `ID_MANUAL_REQUIRED` (new), exit 3. The chosen option is the **weaker** one -
  a skipped sequence is a human error it reports, not one it prevents.
- **The real defect, confirmed:** `TEAM_ID` came from `team18_pilot.json` and
  `--team-id` was typed `int`, so the DM workbook could only ever have been
  given `TMP-18-` ids. DM is a DEPARTMENT and has no team number. `--team <key>`
  now, and **no default prefix exists** - an unapproved namespace raises.
- **`DM-TSK-` was a dead namespace.** Declared in `dm_queue.py`,
  `publish_profile.DM` and the generated `.gs`; `task_identity._TMP` matched
  none of them; the generated DM validator carried **Team 18's** pattern,
  because the substitution table rewrites `TMP-18-` and the pattern spells
  `TMP-` without the `18`. Nothing had ever issued one, so nothing to migrate.
- **Second real bug found and fixed:** `publish_requests._REQ_RE` retyped the id
  shape as `TMP-\d+-\d+`, so a Request ID built around a DM id would not parse
  back and the OPEN-state duplicate guard would have guarded nothing. Every
  pattern now derives from `task_identity._TOKEN_BODY`.
- **New:** `04_Build/collector/task_id_namespace.py` (the only reader of the
  configured prefix/mode) and `06_QA/tests/test_task_id_namespace.py` (35 cases).
- **Team 18 untouched:** `TMP-18-`, `AUTOMATIC`, `TEAM18-QUEUE-`, four jobs, all
  production ids. Its `task_id_prefix` block is `state: INHERITED` - the value
  the live pipeline already uses, so it carries no approval record and no date
  was invented for it.
- **DM `Task ID` column moved from the `AUTOMATIC` band to `YOU FILL IN`** and
  its header note now says to type the next unused id, resolved from the
  namespace rather than written in as a literal (D7).

### Owed on this change, not done

1. **D1** — one binary pass/fail rule with a number and a date, **in the
   requesting user's own words** on the Developer Dashboard task. Not drafted:
   a generated one is a false compliance record.
2. **D2** — the developer's own words, no LLM.
3. **S3** — ~418 non-test code lines over 19 files, against the 400 guideline.
   Splits in two if needed: namespace + identity, then issuer + Apps Script.
4. **Open decision** — whether to widen `QV_WRITABLE_HEADERS` so a malformed
   manual id is highlighted in the cell it was typed in. Today the Apps Script
   reports it in the dialog and sidebar only, because `qvAssertWritable_` keeps
   the validator out of the `Task ID` column on purpose.
5. Commit and push to `ledsone-tech` (D4) — not done, not asked for.

## Update 2026-11-23 — DM WORKBOOK NOW MATCHES THE TEAM 18 WORKBOOK

Commits `9e20051`, `99d2633`. Suites **1777 passed**, 5 skipped.

- **Root cause of the mismatch: Team 18's banner is FOUR rows** (title, note,
  BLANK, header on row 4). `style_team18_workbook.py` has `HEADER_ROW = 4`
  hard-coded. DM had three rows, so the styler read each header as data and
  every DM tab was one row short of every rule it owns. An off-by-one, not a
  missing stylesheet.
- Every DM tab's columns are now the Team 18 columns, same order, same
  spelling (incl. `BP Ref (Phase 2)`). **DM additions are APPENDED, never
  inserted.** Added `DM Sheet Links`. 10 tabs total.
- **The Team 18 styler runs on the DM book UNCHANGED** (`--sheet-id`). Apply
  it **tab by tab**: 10 in one pass trips the 429 read quota.
- `test_dm_matches_team18_layout.py` pins the parity, with the T18 column
  lists duplicated into the test deliberately.

## Update 2026-11-23 (later) — DM PIPELINE COMPLETE; 09:00 APPROVED, LEAD VERIFIED (newest)

Commit `13ca6e8` on `feature/digital-marketing-eod-validation`, PR #7.
Suites **1550 -> 1745 passed**, 5 skipped. Nothing published.

- **09:00 cutoff APPROVED by the project owner.** But approving WHEN to look is
  not knowing WHAT was owed by then. `collector/dm_expectation.py` returns
  NOT_VERIFIABLE for all 16; the new QA columns `Expected By 09:00` /
  `Missing At 09:00` print the string, never a figure. **No employee can be
  reported as missing an assignment.** A late task sets
  `is_employee_concern=False` unless a verified schedule says it was owed.
- **Muguntha (24) VERIFIED as DM lead**, already one of the 16. Corroborated by
  `v_staff_directory` (unique match), `staging_ai.team_lead` (DM -> 24), and
  `sub_team_member` (lead of Google PPC, confirmed_by MD 2026-10-27).
  **Identity verified is NOT delivery verified**: no Drive scope to share the
  workbook, and no approved notification channel. Both recorded as blockers.
- **Central Task Queue is the 9th tab**, first in the order. 21 columns in 3
  colour bands (YOU FILL IN / AUTOMATIC / SYSTEM). The 12 required fields are
  IMPORTED from `queue_validation.REQUIRED`. **MD is NOT a Publisher** - MD has
  no staff row, only authority citations - so MD gets an `Authority Ref`
  column. **Sathees = Satheesvaran 153, proven by `created_by =
  'Satheesvaran via fn_task_submit'`**, not by name. Nobody is approved.
- **Live writer exists.** `--live` + `live_reporting_enabled` in
  `~/.eod_secrets/dm_delivery.json` (currently FALSE). The flag asks; the file
  permits. Input-tab refusal means a checkpoint can never overwrite the queue.
  `dm_ledger`: a source failure does NOT spend the key, PARTIAL_WRITE does,
  archive row recorded BEFORE the append.
- **Bug found:** `--status` counted publisher ENTRIES not APPROVED ones - would
  have reported 3 authorised publishers for DM when the answer is 0. Fixed.
- **Scheduler script written, NOT installed.** `install_dm_checkpoint_tasks.ps1`
  reads its times from `dm_pilot.json`, carries no `--live`, and refuses on a
  PC whose clock is not Sri Lanka time. Team 18's four jobs untouched; the
  09:00 job ran rc=0 today.

### 3 blockers left, all decisions not code

1. No expected pre-09:00 schedule (so Expected/Missing stay NOT_VERIFIABLE).
2. `live_reporting_enabled` false.
3. No approved notification channel for the lead.

## Update 2026-11-23 — DIGITAL MARKETING ADDED; THE ENGINE IS NOW TEAM-CONFIGURABLE (newest)

Full write-up: `memory/sessions/2026-11-23.md` and
`09_Documentation/DM_SOURCE_INVESTIGATION.md`. Short version:

- Branch `feature/digital-marketing-eod-validation`, **PR #7** on Apirame.
  Commits `8e97a12`, `0c99e6a`. Suites **1550 -> 1685 passed**, 5 skipped.
  **Team 18 is untouched**: `checkpoints.settings()` with no argument still
  reads `config/team18_pilot.json`, the Team 18 profile reproduces today's
  literals exactly with a test that fails on drift, and the live 09:00 job
  ran normally at 09:00:30 today.
- **The supplied "DM Summary endpoint" is the My Work task-detail page** we
  already had in `07_Evidence/fetch_task_details.py`. Not a summary, not
  DM-specific, keyed per employee. Not used as a source.
- **DM is a department, not a PH team** (no `ph_allocation_team` row, no
  `ph_holder_staff_map` row for any of the 16). Roster =
  `staging_ai.v_staff_directory` department `Digital Marketing` = **16**, all
  16 verified live against posts, sheet positions and readable sheets.
- **The DB half needed no new query.** `live_team18`'s SQL is bound by
  staff_ids; `read_mywork_live` took the DM roster unchanged.
- **DM workbook created, structure only, 0 data rows.** Id lives in
  `~/.eod_secrets/dm_delivery.json`, never the repo. `gspread`'s `create`
  needs a DRIVE scope we do not have; the Sheets API's own
  `spreadsheets.create` works under `auth/spreadsheets`.
- **Cross-team isolation proven against the two real workbooks**, both
  directions, refused by name.
- **Still open, and both are management decisions:** the DM morning cutoff is
  PROPOSED (arrivals peak 07:00/11:00/13:00/15:00/19:00, so 09:00 would call
  most DM tasks late), and the DM lead is NOT VERIFIED.
- **Nothing live:** no report row written to the DM book, no DM scheduled job,
  no task published. `run_dm_checkpoint.py` has no `--live` flag at all.

## Update 2026-11-20 ~10:00 — the 09:00 checkpoint was MISSED, then failed on the DB (newest)

Full write-up: `memory/sessions/2026-11-20.md`. Short version:

- **Why it missed 09:00:** the PC was asleep (woke 09:19:48) and
  `Team18_Assignment_QA_0900` had **`WakeToRun=false`**. `StartWhenAvailable` caught the
  run up at **09:22:46** (scheduler event 114 "Missed task started").
- **Why it then failed:** the task DB answered
  `FATAL: too many connections for role "ops_admin"` → `DB_UNAVAILABLE`, **rc=4**, the two
  DB-derived tabs **HELD**, run key **not spent**. `source_gate` behaved correctly.
- **Nothing was recovered, on purpose.** `new_today` is day-bounded, and a read-only probe
  found **BP-337896 created 09:39:49** (Arudchelvi, TEAM18_QUEUE). A late re-run would have
  published it as a morning assignment — the BP-314501 trap. The 09:00 reading for
  2026-11-20 is **lost and correctly labelled as such**; `--recover-archive` does not apply
  (exit 4, and the archive row was written: exactly one row for the key).
- **Only change made:** `WakeToRun` False → True on the 09:00 job. Trigger/action
  unchanged. 15:00 job, queue jobs and the publish worker untouched.
- **Still open:** the `ops_admin` pool is **saturated and flapping** (refused again at
  09:57) — **today's 15:00 run is exposed to the same failure**; `WakeToRun` is still false
  on the 1500 and queue jobs; and every run logs a cosmetic
  `addBanding` 400 (`styled=FAILED`) that needs the banding request made conditional.
- **No run tomorrow (Sat 2026-11-21) by design** — trigger is Mon–Fri. Next:
  **Mon 2026-11-23 09:00:30**.

## Update 2026-11-19 ~15:15 — LIVE PUBLISHING IS ON, VIA A STANDING APPROVAL OVERLAY (newest)

**I had B-07 wrong, and said so.** `Publisher.authorised` is
`staff_id is not None and approved_by and approved_at`. It does **not** read
`confirmed_at`, and nothing in the publishing path does. B-07 is a data-quality
finding stored as a `blocker` *string* that no code consults. That is why the one-off
publishes of TMP-18-0001 and TMP-18-0004 worked with `confirmed_at` NULL. Earlier
sessions (mine included) reported it as a live-publishing blocker. It is not one.

**The per-task friction was `publish_one_approved_task.py`, not the design.** That tool
writes `approved_by`/`approved_at` into the tracked config, publishes one task, and
*withdraws the approval*. Right for a one-off recovery; wrong as a daily workflow. The
operator was correct to ask why it had become slow.

**New: `task_queue.PUBLISHER_OVERLAY`**, a standing approval kept at
`~/.eod_secrets/team18_publishers.json` (override `EOD_TEAM18_PUBLISHERS_FILE`), beside
the DSN and outside the repo. It may fill in **only** `approved_by` / `approved_at`, and
only for a publisher the shipped config already names. It **cannot** set a `staff_id`,
promote a `candidate_staff_id`, or add a publisher — so it can never invent the identity
B-07 is actually about. Missing, corrupt or half-filled approves nobody.
`load_pilot_config(use_overlay=False)` reads the shipped file alone.

**`06_QA/conftest.py` points the overlay at a nonexistent path for the whole session.**
Without that, the many tests asserting "publishing is refused because nobody is approved"
would silently start exercising the *approved* path and still pass — green while testing
the opposite of their name. That is the real hazard, not the one guard test.

**Authorisation recorded 2026-11-19** (the operator ran the grant script themselves; the
sandbox classifier refused to let the tool write it, which is the right guard — granting
publishing rights should be a deliberate human act). `approved_by` is
**"Account owner (Yarl PH Team 18 operator)"**. Suman's name is NOT in `approved_by`: his
agreement is relayed by the operator and was never confirmed to the tool, and the note
says exactly that. `ph_holder_staff_map.confirmed_at` for staff 136 is untouched, still
NULL. Withdraw by deleting the overlay file.

**The worker is LIVE.** Confirmed four ways, not from the install arguments alone:
process args `--interval 20 --live`; heartbeat file `"mode": "LIVE"` pid 25244 run
`20261119T145829-ead134`; sheet cell `L1` ends `| LIVE`; log line
`14:58:29 worker starting: ... mode=LIVE`. `--status` now exits **0** with
`writes permitted True`, `approved publishers ['Utharsika']`, no blockers. The four
pre-existing jobs are `Ready` and untouched. The tracked `config/team18_pilot.json` is
unchanged and still approves nobody (`git status config/` empty).

**Nothing was waived.** Mandatory-field validation, `queue_rules` value checks, the Prime
gate, the publisher check and the `source_ref = TEAM18-QUEUE-<Task ID>` duplicate guard
all still run on every task. The flag permits writing; it suspends no check.

**Suites: 1403 passed, 5 skipped. Apps Script 112 checks, 0 failed.**

### Still open

- **No end-to-end live submission yet.** `eligible_rows` = 0: the queue holds three
  SYNCED rows and `TMP-18-0002` SYNC_FAILED. Utharsika must add a row before the button
  can do anything.
- **Apps Script live install still NOT VERIFIED** — a bound script project is not
  returned by Drive search and the token is `spreadsheets` scope only. `qvCheckMenuWiring()`
  in the editor is the only proof.
- **The workbook's conditional-format rules are STALE on the live sheet.** `DONE` renders
  `#E6F4EA` (the pale "good" bucket) with dark text; the code has said
  `GREEN_DONE = #1E8E3E` with white text for a while. The live rules also show `VERIFIED`
  as `#CDEAD8` where the code says `#0B5A26`, and carry no `foregroundColor` at all — they
  predate both palette changes and no checkpoint rewrites conditional formats. Fix is to
  re-run `automation/style_team18_workbook.py --apply`. First attempt died on a Sheets
  **429 read quota** (18 tabs of `get_all_values`, plus the live worker's own reads) —
  the same quota class as the 09:00 incident. Apply it in smaller `--tabs` batches.

## Update 2026-11-19 ~13:55 — STAGE 5 VERIFICATION: THE WORKER IS LIVE, AND THE SUITE WAS WRITING INTO ITS LOG (newest)

The publish-request workflow was verified against the running system rather than against the
tests. Two real defects turned up in the process and were fixed.

**1. `pytest` was writing into the operational log and heartbeat.** `LOG` and `HEARTBEAT` were
plain module constants with no override, so every suite run appended its fixtures to
`%LOCALAPPDATA%\team18_publish_worker.log` and overwrote
`~/.eod_secrets/team18_publish_worker_heartbeat.json`. The live log still carries
`-> SUBMITTED  BP-777001`, `BP-777002`, a requester of `u@x` and a State of `WAT` — none of
which ever existed. An operator reading that log to find out what the worker did would have
seen submissions that never happened, and a suite run while the worker was up would have made
a health check report the suite's state instead of the worker's. Both paths now honour
`EOD_PUBLISH_WORKER_LOG` / `EOD_PUBLISH_WORKER_HEARTBEAT`, the test module redirects them
autouse, and `test_the_suite_never_writes_the_operational_files` proves the redirect is real.
A dated NOTICE block was appended to the live log marking everything above it as fixtures.

**2. The tab heartbeat was spending three Sheets writes a minute to say nothing changed.**
`RequestTab.heartbeat` ran once per pass; at a 20s interval that is 3 writes on top of the 3
reads `one_pass` needs, all day, for a tab that is empty most of it. **The 09:00 checkpoint has
already died on a Sheets 429, and the quota counts requests per minute**, so an idle worker
burning budget beside a checkpoint is that incident waiting to repeat. Now throttled to
`pr.HEARTBEAT_WRITE_SECONDS = 60`, far inside the 180s staleness threshold, with `force=True`
on any pass that actually did something so real activity is still stamped at once. A failed
write does not advance the clock, so one transient error does not buy a minute of silence.
Measured on the live worker: local file every ~20s, `L1` once per ~60s.

**Live state verified 13:55.** `Team18_Publish_Request_Worker` is registered at logon and
**running** (pid 16404, run `20261119T134732-524708`, DRY RUN, 20s). All four pre-existing jobs
are `Ready` with future next-run times and were not touched. The Apps Script heartbeat parser,
run on the real `L1` string, yields "Worker connection OK", mode DRY RUN — so that is what
`Test API Connection` will show, once the script is installed.

**The Apps Script live installation is NOT VERIFIED and must not be claimed.** A
container-bound script project is not returned by Drive search, and our OAuth token is
`spreadsheets` scope only, so the bound project cannot be read with the access available.
`qvCheckMenuWiring()` run in the editor is the only thing that proves it; its output was asked
for rather than assumed.

**Two blockers stop a live end-to-end test, not one.**

- Standing publisher authorisation: `ph_holder_staff_map` staff 136 has `confirmed_at` **and**
  `confirmed_by` NULL — and so do **all 24 rows in the table** (`COUNT(confirmed_at) = 0`), so
  B-07 was never resolved for anyone, not only for Utharsika. `config/team18_pilot.json` and
  `~/.eod_secrets/team18_delivery.json` both have `approved_by` null and `enabled` false.
  `task_queue.authorised_publishers()` returns `[]`. `--status` exits 3 and names all three.
- **There is no task to publish.** The Central Task Queue holds four rows: three SYNCED and
  `TMP-18-0002` SYNC_FAILED. `eligible_rows` returns **0**. Nothing is PENDING_SYNC, so even
  with authorisation there is nothing for the worker to submit until Utharsika adds a row.

**`TMP-18-0002` SYNC_FAILED is honest, not an owed write-back.** Read-only: BP-294275 exists,
gate verdict **HELD on rule Q19**, closed the same instant it was created — the documented
BP-294275 loss. It is the row that latches exit 3 on the 08:30 pass, which confirms the earlier
diagnosis. Duplicate protection verified live: four `TEAM18-QUEUE-*` source_refs, **exactly one
post each**.

**Suites: 1395 passed, 5 skipped** (1386 before; +9 for the two fixes). Apps Script **112
checks, 0 failed**. No credential in the log, heartbeat or audit file — the single regex hit was
my own 48-character test name.

Column names learned the hard way, read from `information_schema` rather than guessed:
`ph_holder_staff_map` has `ph_staff_user_id`, not `staff_user_id`; `person_board_post` has no
`state` and no `ref_code` — BP Ref is `lt.bp_ref(row)` = `BP-<post_id>`, and delivery state
comes from `lt.pg_status(row)`, which reads `close_note` and `closed_at`.

## Update 2026-11-19 — TASK QUEUE MENU: `Publish Selected Task` CALLED A FUNCTION THAT DOES NOT EXIST (newest)

Apps Script only; no sheet, no database and no API was touched, and nothing was published.

**The live menu's `Publish Selected Task` was wired to `publishSelectedTask`, which is defined
in no file of this project.** Every click of it raised "Script function publishSelectedTask
could not be found". The publishing client's real entry point is `pubPublishSelected`. An
`addItem` target is only a string and Apps Script does not resolve it when the menu is built,
so the item looked healthy until somebody used it.

The stale source is `Downloads\team18_queue_validation_updated.gs` — identical to the repo file
except for the two lines that add that dangling item. **Do not paste from it again**; the
canonical file is `09_Documentation/team18_queue_validation.gs`. It is left on disk untouched.

**One menu now, seven items, built by `qvAddMenu`:** Validate Selected / Validate All Pending /
Test API Connection / Check Selected Task (no publish) / Publish Selected Task / Clear
Validation Highlights / About this validation. The safe actions precede the irreversible one.
`pubOnOpen` is retired to an empty function rather than deleted, because an existing `onOpen`
may call it and "could not be found" thrown from a simple trigger puts a red bar in front of
whoever opened the sheet. Still exactly one `onOpen`/`onEdit`, both in the triggers file.

**The three publishing items appear only when `team18_queue_publish.gs` is in the project**
(`qvPublishClientPresent_`, a direct `typeof` — not a `globalThis` lookup, which is unreliable
for a V8 top-level declaration). Without that file the menu falls back to the four validation
items instead of offering three that cannot work. `qvCheckMenuWiring()` reports every target's
existence; it is editor-only, not a menu item, and publishes nothing.

**TEAM18_QUEUE_VALIDATION.md corrected on a security point:** it stated "no external request,
no `UrlFetchApp`", which stopped being true once the publishing client is added. That file
needs `script.external_request`, and the doc now says so, names it as the publishing client's
scope rather than the validator's, and adds the step-C install plus the properties.

**1291 tests pass, 5 skipped** (unchanged). The JS harness is **112 checks, 0 failed** (87
before): the seven items in order, every target resolving, the degraded four-item menu, and
`pubOnOpen` creating no second menu. `fake_sheet.js` gained the `Logger` stub it was missing —
its absence made a script line throw ReferenceError and read as a fault in the script.

**Owed:** install is still a human act — paste the corrected validator over the existing file
in the editor, then test with `Test API Connection`, which touches `/health` only.

## Update 2026-11-19 — BP-314501 DELIVERED; THE 09:00 JOB DIED ON A GOOGLE 429

Full account: `memory/sessions/2026-11-19.md`. Nothing was published this session and no
database was written to; the only writes were three Central Sheet tabs.

**BP-314501 (= TMP-18-0004, Jathisha 325) is delivered and visible.** Gate `SENT`, `closed_at`
NULL, one post for `source_ref TEAM18-QUEUE-TMP-18-0004`, `person_sheet_position` pos 7
`first_shown_at 09:24:01`, and it is on her own My Work sheet at **row 24** (P0 URGENT, due
TODAY, `employee_update = NO_UPDATE` — she has not answered yet). Published off-schedule at
09:11:38. The 09:11 `AWAITING_FEED` reading was the feed job's 13-minute lag, not a failure.

**The 09:00 scheduled run failed today and only the log says so.** `Last Result 1`; a Sheets
**429 read-quota** error inside `append_archive` (`run_live_checkpoint.py:750`). Tabs are
written before the archive row, so the four tabs hold the 09:00:01 reading, `Daily Archive
Index` has **no 2026-11-19 row**, and the run key was never spent. A 429 is not in
`source_gate` at all: it is a Google failure, not a source failure, and it lands *after* the
writes, so the "held tabs" machinery never engages.

**Reconciled with `--only`, deliberately not a full re-run.** The live QA tab has Jathisha at
`New Assignments Today = 1` stamped 09:00:01; the dry run put her at **2** stamped 10:17,
because `assignment_facts_live` counts the whole work date while `snapshot_at` is the cutoff.
A full run would have absorbed a 09:11 arrival into the 09:00 snapshot. So the QA tab is
byte-untouched and BP-314501 went where it belongs: `Late Arrival Reconciliation` row 11,
`2026-11-19:LATE:BP-314501`, `MISSING_AT_0900 -> DELIVERED`, `Sheet Row 24`, `+12 min`.
`Today's Assignments` row 17 = `DELIVERED_AND_VISIBLE`; `Employee Task Updates` row 168 =
`NO_UPDATE` / `NO_PROOF_LINK`. Banners carry `read 10:17:53 | LATE VERIFICATION`.

**The 429 guard is now built (code only, nothing published). 1291 tests pass, 5 skipped**
(1243 before; 48 added in `06_QA/tests/test_archive_reliability.py`). The real defect was not
the 429 but that **`save_ledger` ran after `append_archive`**, so the raise left `main()` and a
run with four complete tabs recorded nothing anywhere. Now: ledger-first (storing
`archive_pending` + the row), a transient failure there gives `PARTIAL_WRITE` and **exit 5**,
`key_is_spent` treats `PARTIAL_WRITE` as spent so nothing re-reads the sources, and
`--recover-archive` replays only the index row with the checkpoint's own `Generated At` and an
`INDEX_RECOVERED` mark. Read budget cut: column-A guards use `col_values(1)`, `write_block`
sizes its clear from `col_count`/`row_count`, and the styling pass is handed the blocks just
written. Verified by mutation. Details: `memory/sessions/2026-11-19.md`.

**Owed:** (1) **the live recovery for 2026-11-19, awaiting approval** —
`--recover-archive --reconstruct --checkpoint 0900 --date 2026-11-19 --live`. Dry run verified:
`Generated At 2026-11-19T09:00:01+05:30`, People 5, Tasks/Updates `NOT_RECOVERED` (the two tabs
holding those figures were overwritten by the 10:17 refresh, so a number would be a guess).
(2) Tests for `publish_one_approved_task.py` (from earlier today) are still owed.

The queue needed **no repair**: row 8 already carries `TMP-18-0004` / `BP-314501` / `SYNCED`,
no Task ID or BP Ref is duplicated. `Current Status` is blank on row 8 but it is a **human
dropdown** (`build_team18_workbook.py:222`), written by no automation. Publishing is shut
again: `enabled False`, `approved_by (nobody)`, no approved publisher.

## Update 2026-11-18 — THE 15:00 RUN PUBLISHED ZERO ASSIGNMENTS

**1204 tests pass, 4 skipped** (1160 earlier today; 44 added). Branch `dev/team18-central-task-queue`.
Full account: `09_Documentation/TEAM18_INCIDENT_2026-11-18_1500.md`.

**RECOVERED 15:52, verified.** The user supplied the `ops_admin` credential
(`Downloads\ordermanagement.txt`); it is now the `dsn` in `~/.eod_secrets/team18_delivery.json`
(old file kept as `team18_delivery.json.bak_2026-11-18_1500incident`, only the `dsn` key changed).
The 15:00 checkpoint was re-run live with approval: `Today's Assignments` **12 rows** (was 0),
`15-00 EOD Validation` scope **34/12/31/9/5** (was 0 for all five), `09-00 Assignment QA`
untouched, banners labelled `read 15:52:38 | LATE VERIFICATION`. **BP-294281 is on the tab**,
verified `SENT` in `task_gate_log`, and Jathisha is the one `REVIEW_NEEDED` because her `50%` is
the only update against 9 in-scope tasks. **`ops_admin` is not least privilege** - it holds
INSERT/UPDATE/DELETE on all four tables, so the read-only guarantee rests on our two code layers
(both verified to hold under it). Swap to `apirame_ro` when WA / Rajiv hand over its password; it
also needs SELECT on `person_board_event`, `person_sheet_position` and `task_gate_log`, and must
**not** get EXECUTE on `fn_task_submit`.

**Open, and NOT in this pipeline: every EOD-miss notice since 2026-11-10 is held by the gate.**
227 notices, 70 people, 5 days, all `QUALITY_HOLD (MD-067) Q2 no value`. Clean on 11-09, then
35/37/41/55/59 held. Nobody has been told they missed a deadline for five working days. The fix
belongs in the bot that composes them (`EOD sheet deadline (MD-064)`): it must state a value or an
honest `NOT_MEASURED`. Also new today: `BP-295487` held by **MD-094 Q20** - *"staff do not finish
this sender's tasks: 11 of 399 closed with proof (2.8%)"*, which blocks that sender wholesale.

**The original failure:** the task database at `178.18.248.100:5435` refused the
`postgres` password. It worked at 09:00:02 and was refused at 15:00:02 the same day, from an
unchanged `~/.eod_secrets/team18_delivery.json` (last modified 2026-11-16, identical to the
`PGPASSWORD` env var). TCP and TLS are fine; the server rejects the password, so it was **changed
server-side**. Nobody here can fix that. Ask for a read-only credential — `apirame_ro` has a
`hostssl` rule and this pipeline is read-only by construction, so it should not hold `postgres`
at all. Check its grants on `staging_ai` first.

**What the failure cost, before the fix:** the run caught the refusal, recorded `db=UNAVAILABLE`,
and carried on with `posts_today = []`. `write_block` clears the grid before writing, so
`Today's Assignments` lost the six assignments the 09:00 run had verified — and the tab's own date
still read 2026-11-18, so `archive_if_other_date` kept no copy. `15-00 EOD Validation` then
reported all five employees with `Tasks in scope = 0`. It exited `status OK` rc=0, because "OK"
only ever meant "Google accepted what we sent".

- **`collector/source_gate.py`** is the one definition of "a required source did not answer":
  `COLLECTED` / `DB_UNAVAILABLE` / `COLLECTION_FAILED` / `NOT_CONSULTED`, `may_write` keyed by tab,
  and `is_transient` (a rejected password is not retried, a refused socket is).
- **`DB_DERIVED_TABS`** names the three tabs built from `person_board_post`. When the source is
  silent they are **held**: `SheetWriter.preserve` writes the reason into the note row, touches one
  cell, clears nothing, and leaves row 1 alone because row 1 dates the surviving rows. The two
  sheet-derived tabs still write — the employees' feeds were read fine (196 rows).
- **Status and exit code**: `DB_UNAVAILABLE` / `COLLECTION_FAILED`, **exit 4**, `NOT COLLECTED`
  instead of any row count, and `key_is_spent` means only a successful run spends its key.
- **Verified by a live dry run at 15:16** with the database still refusing: three tabs HELD,
  nothing written, exit 4.

**Two tabs on the live workbook are false right now** (`Today's Assignments` empty, five people
shown with no task in scope) and stay false until the recovery run. The recovery command is in the
incident doc; it needs `--force` **only this once**, because the failed run recorded itself `OK`
before the fix existed. BP-294281 for Jathisha is verified delivered from the two surviving tabs
(`MISSING_AT_0900 → DELIVERED`, her own status `50%` → `PARTIAL`), which is also the plainest
proof that "no task in scope" was false. **FULL_PIPELINE_PASS is not declared.**

## Update 2026-11-18 — VALIDATION IN THE SHEET, BEFORE PUBLISHING

**1160 tests pass, 4 skipped** (1079 earlier today; 81 added). Branch `dev/team18-central-task-queue`.
Full account: `memory/sessions/2026-11-18.md`. Install steps and Utharsika's guide:
`09_Documentation/TEAM18_QUEUE_VALIDATION.md`.

A row can be completely filled in and still wrong, and that is the expensive kind. The tab's
formula judges emptiness only, so `Objective = OBJ-9` reads a confident `OK`, reaches
`fn_task_submit`, trips MD-094 Q19, and is accepted into `person_board_post` and closed the same
instant with `QUALITY_HOLD` — the employee never sees the task and nothing fails loudly. **That is
how BP-294275 was lost this morning**, and the hold cannot be released.

- **`collector/queue_rules.py`** is now the one definition of *valid* (next to `queue_validation`,
  which defines *present*): allowed objective, 20-char `Objective How`, MD-067 Q2 on
  `Value £/week`, a priority label `PRIORITY_MAP` can actually map, both dates readable
  (year-first only; `03/04/2026` is refused, not guessed), deadline not before assignment. Every
  constant is imported from `task_delivery` or asserted against its source. **Nothing invented:**
  no minimum length and no placeholder rule for Instructions / Deliverable / Acceptance Criteria,
  because none has been approved. The gate's 80-character rule on the *composed* detail is a
  **warning**, so it never withholds `READY_TO_PUBLISH` on this project's authority.
- **`09_Documentation/team18_queue_validation.gs`** gives Utharsika a `Task Queue` menu —
  Validate Selected Task (dialog), Validate All Pending Tasks (sidebar), Clear Validation
  Highlights, plus an optional `onEdit`. **It writes no cell value**: only cell backgrounds and
  `[VALIDATION]` notes, and only in the 12 mandatory columns (`qvAssertWritable_` throws
  otherwise), so Task ID, BP Ref, Current Status, Sync Status and the O/P formulas are out of
  reach. Allowed assignees and publishers are read from the tab's **own dropdown** at run time, so
  no roster and no real name is committed. A published row reads `ALREADY_PUBLISHED` and is never
  called publishable.
- **It is NOT installed on the live sheet.** Installing it is a human act: Extensions → Apps
  Script, add two *new* files, delete nothing. Check first for an existing `onOpen`/`onEdit` — a
  duplicate simple trigger silently replaces the first, which is why the triggers are in their own
  file with a one-line alternative in the doc.
- **The two validators cannot drift.** `06_QA/tests/test_queue_rules_gs_parity.py` parses the .gs
  and fails if any rule differs, or if a rule is added to one side only. **Change the rule in
  Python first.**
- **Backend repeats it.** `queue_intake` has an `INVALID` state in `NEEDS_ATTENTION`, never
  promotes such a row to `PENDING_SYNC`, and `IntakeReport.blockers()` is the single function all
  three pre-flight call sites now use. The 08:30 CONDITIONS block gained an
  `invalid field values` line. `task_delivery.preflight` still runs the real gate inside
  `sync_one` before submission.
- **The Apps Script is executed in tests, not just read**: `06_QA/tests/gs/` runs it in Node over
  a fake sheet whose `setValue` throws — 87 checks, including all five cases the brief named and a
  before/after snapshot proving no value changed. `node 06_QA/tests/gs/test_queue_validation_gs.js`.
- **Two defects found on the way:** an existing fixture used `Priority: "URGENT"` (the bare word),
  a label `PRIORITY_MAP` does not know, which would publish an urgent task as an ordinary one; and
  my first parity test silently compared 8 of 12 rules because its brace counter did not skip
  string literals. Both fixed and covered.
- **Open for the task owners:** should any gate warning block instead, and is a placeholder rule
  (`TBD`, `-`, `see above`) wanted. Both are business inputs; neither was guessed at.

## Update 2026-11-18 — THE SKIP THAT HID AN URGENT TASK, AND A FORMULA THAT CHECKED 9 OF 12

**1058 tests pass, 4 skipped** (1011 yesterday; 47 added). Branch `dev/team18-central-task-queue`.
Full account: `memory/sessions/2026-11-18.md`.

Row 6 of the live Central Task Queue — Jathisha (325), URGENT, 18/11, three VintageLite
product ids, publisher Utharsika — had been entered and nothing had happened to it.

- **`TMP-18-0002` issued** and read back into row 6. It was the next free sequence; no post
  carries `TEAM18-QUEUE-TMP-18-0002`, and **no post anywhere mentions any of the three product
  ids**, so there is no duplicate to worry about.
- **The validation formula checked nine of twelve fields.** `add_gate_columns.py` appended
  `Objective`, `Objective How`, `Value £/week` at Q/R/S and nothing widened
  `Required Fields` / `Missing`, which stayed `COUNTA(C..K)`. Row 6 therefore reported three
  missing fields when six were empty — and **row 5 (`TMP-18-0001`, SYNCED, delivered as
  BP-254178) read `OK` with `Value £/week` blank.** One definition now lives in
  `collector/queue_validation.py` (12 fields); the builder builds the formulas from it and
  `automation/repair_required_fields_formula.py` rewrote rows 5-204 of the live tab, 400 cells,
  0 read-back mismatches.
- **The 08:30 pass never saw row 6.** `GoogleQueueReader.rows()` opens with
  `if not temp_ref: continue`, and a row a lead has just typed has no Task ID by design. The row
  was dropped before any rule could refuse it. `QueueReader.intake_rows()` +
  `collector/queue_intake.py` now judge the whole tab; both passes run intake first; the 08:30
  pass prints a CONDITIONS block naming every P7 condition each time and **exits 3** when a row
  is owed an action. Proved live: it now names TMP-18-0002 with all six missing fields.
- **A blank `Sync Status` was being read as `PENDING_SYNC`** (`sync_status or ti.PENDING_SYNC`
  in `rows()`), so an untouched row offered itself to the publisher as ready. `eligible_rows`
  now takes `incomplete=` and refuses it, and intake promotes a row to `PENDING_SYNC` only when
  all 12 fields are present — never an `INCOMPLETE` one.
- **The six empty fields were NOT filled in**, by the user's instruction. `Objective`,
  `Objective How` and `Value £/week` are management inputs.
- **FORCED SUBMISSION, on the account owner's instruction: post 294275, HELD, NOT delivered.**
  `fn_task_submit` returned `outcome=HELD, rule=Q19` ("no objective ... Not sent to the
  person"); `person_board_post` 294275 has `still_open=False, held=True,
  objective='UNSTATED'`; `BP-294275` is **absent** from Jathisha's My Work sheet (23 rows,
  feed OK). `BP-294275` + `SYNC_FAILED` written back to row 6 and read back.
  **`TMP-18-0002` is now spent**: `TEAM18-QUEUE-TMP-18-0002` maps permanently to the held
  post, so that row can never be submitted again — delivering the real task needs the six
  fields **and a new Task ID**. Done through a one-off scratchpad script, deliberately not a
  repo tool, with no production config file changed.
- **`TMP-18-0003` (row 7) PASSED the gate: post 294281, `outcome=SENT`, open, routed to 325.**
  BP-294275 cannot be released — the hold is a BEFORE INSERT trigger and no release function
  exists for a held `person_board_post` — so a new row was the only route. The composition that
  worked, after reading the gates' SQL source: `Objective=OBJ-2`, `Objective How` 160 chars
  (Q19 needs >= 20), and **`Value £/week = NOT_MEASURED`**, which MD-067's Q2 accepts by regex
  (`value_gbp_week > 0` OR text/detail matching `NOT_MEASURED|...|time sav|saves you`) — so no
  financial figure was invented. Q20 is clear for `TEAM18-QUEUE-%`: the only live
  `task_objective_map` holds are `^PH-STOP` and `^PHP`. `BP-294281` + `SYNCED` on row 7.
  **Always read the gate source before composing a task** — every condition was verified
  read-only against the live `engine_config` first, including running Postgres' own Q2 regex.
- **DELIVERED AND VERIFIED: `BP-294281` is on row 23 of `My Work - Jathisha`** (tab
  `Untitled`), colour `LIGHT RED 🔴 URGENT – AFTER RED`, `from the TEAM18_QUEUE bot`, due
  Thu 19 Nov, status `👉 NEW`. Two independent reads agree (raw tab: 24 task rows,
  `BP-294281` once; `mywork_sheet` parser via poll: feed OK, 24 tasks, 1 occurrence);
  `person_sheet_position` corroborates at pos 6. The **three product IDs live in the task
  detail**, verified present in post 294281's 1059-char `detail`, served by column G's
  `🔗 Details & data` link — column F holds the task line only, as for every task on that
  sheet. No duplicates: one open post per Task ID (254178 open, 294275 held, 294281 open).
- Timing trap: both feed jobs showed `last_run_at` *earlier* than the submit instant while
  the row was already on the sheet, so `job_registry` stamps — like `first_shown_at` — prove
  nothing about when a delivery happened. Read the sheet. (`first_shown_at` for BP-294281 is
  **09:08:01**, before its own `created_at` of 09:27:10. There is no evidenced 09:54.)
- **Workbook reconciled WITHOUT rewriting the 09:00 snapshot.** New `collector/late_arrivals.py`
  and an append-only **`Late Arrival Reconciliation`** tab: `MISSING_AT_0900` → `DELIVERED` /
  `HELD_BY_GATE_NOT_DELIVERED`, guarded by `Arrival ID = <work date>:LATE:<BP ref>`. Written
  with `--only` (no run key spent, so the real 15:00 run still proceeds). Readback verified:
  `09-00 Assignment QA` still reads `Snapshot At 09:00:02` with BP-294281 absent;
  `Late Arrival Reconciliation` rows 5-6 (BP-294275 +15 held, BP-294281 +27 delivered, sheet
  row 23); `Today's Assignments` row 11 `DELIVERED_AND_VISIBLE`; `Employee Task Updates`
  row 165 `NO_UPDATE`/`NO_PROOF_LINK`. 15:00 collection proved: BP-294281 is in `eod_tasks`
  with `current_status=ASSIGNED`.
- The 09:00 run now also sweeps the **previous working day** for late arrivals, because the
  15:00 run is the last of the day and a 16:00 arrival would otherwise never be reported.
- B-07 itself is unchanged in config: `approved_by` null, `enabled: false`, 0 approved
  publishers.
- The 08:30 job still carries no `--live`, so it reports but does not write the Task ID or
  `PENDING_SYNC` itself. New installer switch for that: `-MorningSheetWrites` (08:30 only,
  asserted by test; that pass cannot submit in any mode).

## Update 2026-11-17 ~17:40 — THE 17:45 / 08:30 QUEUE SCHEDULES, AND A REAL IDEMPOTENCY GATE (newest)

**1011 tests pass, 4 skipped** (was 938 at the start of this session; 73 added).
Branch `dev/team18-central-task-queue`.

Independent verification of the six priorities, against live sources. What was already
done and what this session changed:

- **P2 was already real and is now re-proved live.** The live Central Task Queue row 5 reads
  `TMP-18-0001` / `BP Ref (Phase 2) = BP-254178` / `Sync Status = SYNCED`, assignee Jathisha.
  Read back from Google this session.
- **P5 proved end to end for Jathisha only.** The new 08:30 pass, run against the live sheet,
  the live `order_management_copy` and Jathisha's own My Work sheet, reports
  `TMP-18-0001 -> BP-254178 -> DELIVERED, on Jathisha's own My Work sheet at row 28`, feed OK,
  22 tasks on her sheet. **The other four employees have no published queue task, so their
  delivery is still unproven** — nothing to deliver, not a failure.
- **P1 WAS MISSING and is now built.** Nothing issued a Task ID: `publish_pilot_task.py` had
  `"Task ID": "TMP-18-0001"` hardcoded, so a lead would have typed it. New
  `task_identity.plan_id_issue` + `automation/issue_task_ids.py`. Automatic (fills an empty
  column A), unique (highest sequence on the tab + 1, **never a row count**, so a deleted row
  retires its id), permanent (a row with an id is never rewritten — sorting, editing and
  re-running change nothing; proved by test). A duplicate id on the tab refuses all issuing.
  Dry run against the live tab: 1 row, `ID_KEPT`, nothing written.
- **THE REAL DEFECT FOUND: there was no idempotency.** `delivery_worker`'s own docstring said a
  crash between submitting and writing back "is the safe direction, because `fn_task_submit`
  would then create a second task". It is not safe — that is a duplicate task on a real
  person's sheet, and P4 forbids it. The guard was the sheet's `Sync Status` column, set
  *after* the insert.
  Fixed: `task_delivery.FIND_BY_SOURCE_REF_SQL` + `existing_submission`, called by `sync_one`
  **before every submission**, keyed on `source_ref = TEAM18-QUEUE-<TMP id>`. One post found ->
  recover that reference, submit nothing. Two -> `NEEDS_HUMAN`, nothing sent, no reference
  written. Lookup unavailable -> `DUPLICATE_UNPROVEN`, refuse to submit. `BoardWriter.
  find_by_source_ref` **raises** rather than returning `[]`, because `[]` reads as "not
  submitted". One definition of the key (`queue_reconcile.source_ref_for`), asserted by test.
- **Write-back failure no longer loses the post id.** `sync_queue_to_board._write_back` catches
  it, reports `WRITEBACK_FAILED` with the reference, and the row stays `PENDING_SYNC` for the
  morning to repair. Two tests: the reference survives, and the retry does **not** resubmit.
- **P3 / P4 built: `automation/run_queue_publisher.py --checkpoint 1745|0830`**, plus
  `04_Build/collector/queue_reconcile.py` (pure reconciliation logic) and
  `automation/install_central_queue_publisher_tasks.ps1`.
  Registered and read back from Windows Task Scheduler, Mon-Fri, Interactive/LeastPrivilege:
  `Team18_Central_Queue_Publisher_1745` (17:45) and `Team18_Central_Queue_Publisher_0830`
  (08:30). **Both installed DRY RUN — neither action carries `--live`** (rule 7: no live
  publishing without Suman). `-Live` on the installer is the one switch that changes that, and
  it only ever reaches the 17:45 job.
  The 17:45 pass refuses `--live` before 17:45 (exit 4); the 08:30 pass has no cutoff, never
  submits (its board's `submit()` raises, its PG session is `READ ONLY`), and only writes a
  recovered BP Ref, with `--live`.
- **Eligibility is spelled out** in `run_queue_publisher.eligible_rows`: usable Task ID, Team 18
  member, queue row not closed, `PENDING_SYNC`, and an **explicitly approved** publisher. Every
  skip prints its reason. Today all 4 fixture rows skip on "Utharsika is not approved (B-07)" —
  the gate is working, not broken.
- **Both existing QA schedules untouched and verified executing today.**
  `Team18_Assignment_QA_0900` last ran 09:06:36 result 0 (archive row
  `2026-11-17:ASSIGNMENT_0900:T18`, 09:10:55, 31 tasks / 184 updates / 5 people, OK);
  `Team18_EOD_Validation_1500` last ran 15:00:30 result 0 (archive row
  `2026-11-17:EOD_1500:T18`, 15:00:02, same counts, OK, `rc=0` in the checkpoint log).
  A test asserts the new installer names neither of them and the new runner writes none of
  their tabs.
- **Still blocked, unchanged:** live publishing (`approved_by` null, `enabled` false, 0 approved
  publishers — B-07), and therefore P5 for the four employees with no task. The `claude.ai EOD`
  MCP server was down all session (404); the live DB reads above went through the project's own
  read-only path instead.
- **DEFECT FOUND IN MY OWN WORK, fixed: the test suite was writing the operational audit
  log.** `delivery_worker.AuditLog()` and `SingleInstanceLock()` defaulted to
  `~/.eod_secrets/team18_delivery_audit.jsonl`, and any test calling a runner's `main()` got
  that path. A frozen-clock test wrote **"not a working day" at a real 17:35 timestamp on a
  Tuesday** - unreadable afterwards from a real pass. This was pre-existing
  (`test_delivery_worker.py` has called `dw.main(["--once","--fixture",...])` for some time);
  my two `rp.main()` tests made it worse. Both paths now honour `TEAM18_DELIVERY_AUDIT` /
  `TEAM18_DELIVERY_LOCK`, and an autouse **session** fixture in `06_QA/conftest.py` redirects
  them so no future test can forget. Proved: a full 1011-test run adds **0** lines to the real
  log (279 before, 279 after). One `audit_correction` record is appended to the real log naming
  the markers of the test lines; nothing was deleted from an append-only file.
- Docs: `09_Documentation/TEAM18_CENTRAL_QUEUE_SCHEDULES.md`.

## Update 2026-11-17 09:20 — THE CHECKPOINTS NOW RUN THEMSELVES (newest)

**867 tests pass, 4 skipped.** Branch `dev/team18-central-task-queue`.

**USE THIS WORKBOOK:** the one in `~/.eod_secrets/team18_delivery.json`
(`spreadsheet_id`), i.e. the OPERATIONAL v2 sheet named in the 16 and 17 Nov briefs.
The RESUME note below pointing at "OPERATIONAL v4 `1tcAZTQu...`" is **superseded** —
the brief, the real TMP-18-0001 queue row and yesterday's delivery all live in v2.

- **`automation/run_live_checkpoint.py` is the unattended runner.** It reads the five My
  Work sheets live (gspread → `mywork_sheet.parse_csv`, same parser as the CSV path) and
  `staging_ai` READ ONLY (`collector/live_team18.py`), then writes four tabs with a
  read-back: `09-00 Assignment QA` (the 15 approved columns), **`Today's Assignments`**
  (new), **`Employee Task Updates`** (new) and `15-00 EOD Validation`. Dry run is the
  default; `--live` writes.
- **Today's 09:00 ran for real at 09:10:55** (3 tabs + archive row, read-back OK). All
  five feeds `OK` for the first time — Abinayaa's included. Scope 35/16/44/8/5, overdue
  21/5/14/5/2, New Assignments Today 1/9/10/1/1 **from the database**, not a literal.
- **Both assignment paths are unified** in `person_board_post`, deduplicated on `post_id`,
  and each row keeps its origin (`PATH_A_EXISTING_SYSTEM` / `PATH_B_CENTRAL_QUEUE`).
  31 tasks made today, 22 delivered and visible, **9 held by the gate** (`QUALITY_HOLD
  (MD-094) Q20`) — the hold rate is down from 34/37 yesterday but not gone.
- **Scheduler is REAL and proven to execute**, not just registered:
  `Team18_Assignment_QA_0900` (09:00) and `Team18_EOD_Validation_1500` (15:00), Mon-Fri,
  Interactive/LeastPrivilege, launched hidden through `run_live_checkpoint_hidden.vbs` →
  `run_live_checkpoint.cmd`. Both were started by hand and left log lines in
  `%LOCALAPPDATA%\team18_live_checkpoint.log`. Install with
  `automation/install_live_checkpoint_tasks.ps1`.
- **Two guards worth knowing.** A retry of a spent run key rewrites nothing and adds no
  second archive row (proved by the 09:06 task run). `--live` **refuses** before a
  cutoff, because a 15:00 report written at 09:14 would be a projection *and* would spend
  the key so the real run would skip (proved by the 09:14 task run, rc=3, nothing
  written).
- **Workbook time zone fixed**: `America/Los_Angeles` → `Asia/Colombo`, read back. Every
  `TODAY()` formula was ~13.5 h out.
- **Escalation**: `escalation.route_mywork_snapshot` is the 09:00 router for this source
  (`route_assignment_report` only speaks the Route A queue's shape). 47 overdue
  escalations recorded on `Escalation History`, all `SUPPRESSED_UNAPPROVED`, nothing
  transmitted, the tab's own ids as the duplicate guard. The trigger constant is called
  `CRITICAL_OVERDUE_P0` but the band comes from the feed colour, **not** the unapproved
  P0-P3 taxonomy.
- **Apps Script is still NOT installed and cannot be checked from here.** The stored token
  holds one scope, `auth/spreadsheets`; the Apps Script API needs its own and a browser.
  The automation above is the Windows-scheduler path instead, and it does the same job.
  The three `.gs` files remain the in-sheet alternative.
- **Still disabled, deliberately:** Central Queue submission. `team18_delivery.json` has
  `enabled: false`, no publisher is approved, and nothing in this runner calls
  `fn_task_submit`.

## Update 2026-11-16 late — 09:00 tab cut to ONE question; pushed to Apirame repo

**697 tests pass, 4 skipped.** Branch `dev/team18-central-task-queue` is pushed to
**`ledsone-tech/Apirame-EOD-Validation`** (admin access there; the Peries repo is read-only for
apiramedigit-Web, push 403). Commits: ae41376, d958790, d34ecbc, ebe34f3. `main` untouched.

**USE: OPERATIONAL v4** `1tcAZTQuGfmZSMMsI14mvsqzVFQzqgSZV72SGWCnJhOg` (10 tabs).
Backup `1K1pu_Sdz8...`. Earlier v1-v3 superseded.

- **"New Assignments Today = 0" was a HARDCODED LITERAL**, not a measurement
  (`checks_0900_mywork.py`, under my own comment saying "Reporting 0 would be a claim"). Real figures
  for 2026-11-16: 9 created, only **2 delivered** — Abinayaa(122) and Jathisha(325), both before
  09:00 from `Prime via fn_task_submit` 07:36. The other 7 were `PH stopped-selling triage` at 06:20,
  all stopped by `QUALITY_HOLD (MD-094) Q20`. Nothing after the cutoff.
  Verified: BP-250884 visible on Jathisha's feed; all 7 held absent from every feed; BP-250880 absent
  from Abinayaa's only because her feed reads `Loading...` — **she was given work she cannot see.**
- **No `assigned_at` column; `person_board_event.action` has no ASSIGNED/REASSIGNED** →
  reassignment is permanently `NOT_VERIFIABLE`. `created_at` (timestamptz NOT NULL) is the only
  assignment moment. SQL lives in `collector/assignment_facts.py`; counts captured in
  `03_Data/assignment_facts_2026-11-16.json`. Without them the column prints NOT_VERIFIABLE, never 0.
- **09-00 Assignment QA is now FIVE columns**: Work Date | Employee | Task Given By 9am? | How Many |
  Note. Verdict is only YES / NO / NOT CHECKED. Note appears only when action is needed (Jathisha's is
  blank by design). A person given a task they cannot see reads **YES** with the reason — reading NO
  would be the worse error. All 31 old columns moved to a new **09-00 Detail** tab; nothing lost.
- **15:00 EOD Apps Script now exists**: `09_Documentation/team18_1500_eod.gs`, shares the 09:00
  file's readers so install that first. Trigger not installed.
- **The queue→sheet bridge exists**: `automation/sync_queue_to_board.py`. `--fixture --submit`
  reaches all states against a fake gate incl. SHEET_VISIBLE. `--live` refuses with 3 blockers.
- **`automation/google_credentials.py` appeared in the tree (not written by me)** and was swept into
  commit ebe34f3 by `git add -A`. Scanned: **no credential value of any kind**; its token path is
  `~/.eod_secrets/gsheets_token.json`, outside the repo. It reveals the PC's Google credential is an
  **OAuth installed-app client** (project `windows-automation-monitor`), NOT a service account — so
  `gspread.service_account()` was always going to fail. `gspread` and `google_auth_oauthlib` are now
  installed, but `EOD_GSHEETS_CRED_FILE` is still unset and `~/.eod_secrets` does not exist.

## Update 2026-11-16 ~12:05 REAL GOOGLE READS PROVEN; TWO DEFECTS FIXED (newest)

**736 tests pass, 4 skipped.** OAuth consent was completed by the user, so the Python path now
reaches Google for real.

- **Proven, not assumed:** `06_QA/verify_google_access.py` built an authorised gspread client from
  the stored token (no browser), opened the operational workbook, listed **all 9 tabs**, read a
  sample range, and opened **all 5 employee My Work sheets** read-only. Nothing was written.
  `06_QA/test_verify_google_access.py` statically asserts that script calls no gspread write
  method, so it cannot quietly grow one.
- **The workbook time zone is `America/Los_Angeles`, not `Asia/Colombo`** (measured by the new
  `06_QA/verify_sheet_structure.py`). 0 named ranges, 0 protected ranges on all 9 tabs.
  **`setupTeam18Sheet` has never run.** Every `TODAY()` formula is ~13.5 h off. This was previously
  only predicted; it is now measured.
- **DEFECT FIXED - "assigned today" counted undated tasks.** `checks_0900.py` had
  `(_parse_dt(t.get("assigned_at")) or at).date() == at.date()`. The `or at` substituted the run
  time, which always matches today, so **every task with a missing or unparseable assignment time
  was counted as assigned today**. Now only a readable timestamp counts, and the new
  `assigned_at_unknown` counter plus a reason-line note report the rest, so a 0 is never mistaken
  for "nothing was assigned". 6 regression tests; the old and new expressions were run
  side by side to prove they disagree only on undated tasks.
- **DEFECT FIXED - mislabelled column.** The column headed `Snapshot At` carried the 09:00
  **cutoff**, not the moment the feeds were read, inviting a reader to treat a report built at
  10:46 as a 09:00 observation. Renamed **`Cutoff At`** in `checks_0900_mywork.py` and in
  `team18_0900_checkpoint.gs`; the real read time is already in the A1 banner.
- **Checked and found already correct** (no change made): `QUALITY_HOLD` and `HELD_BY_PRIME` are
  first in `rules._CLOSURE_PATTERNS`, map to `CLOSURE_SYSTEM_HELD` with
  `counts_for_employee: False`, and system lifecycle beats any claim - already covered by TC04 in
  `test_qa_matrix.py` and three other suites. Added the live `MD-094` variant to TC04 (every
  existing case used `MD-067`). Abinayaa's zeros on the live tab are **correctly** labelled
  `Feed Health = LOADING` / `SOURCE_UNAVAILABLE` with an exact reason, not a silent zero.
- **The live 09-00 tab is stale** (written 10:46, before the fixes): `New Assignments Today` reads
  `0` for all five where the DB says 0/1/1/1/0, and it has neither `Blocked Before Delivery` (34
  gate-held) nor `Assignment Evidence`. **Deliberately not rewritten:** 09:00 has passed, so any
  write today would be a reconstruction presented as a 09:00 snapshot. First honest run is
  tomorrow's trigger.

## Update 2026-11-16 ~11:40 GOOGLE AUTH PATH BUILT

**721 tests pass, 4 skipped** (was 692; 24 added here, 5 by the parallel session).

Written in a second, concurrent session. A separate Claude Code session was committing to this
same branch at the same time; its commit `ebe34f3` swept these files in under its own message.

- **The credential on this PC is an OAuth installed-app client, not a service account.**
  `client_secret_*.json`, project `windows-automation-monitor`, redirect `http://localhost`.
  `publish_to_sheets.py` and `sync_queue_to_board.py` both called `gspread.service_account()`,
  which can never accept it. New `automation/google_credentials.py` detects the kind and
  authorises either: service account unchanged, OAuth via stored token → silent refresh →
  browser consent **only** on explicit `--authorize`. Token at `~/.eod_secrets/gsheets_token.json`,
  outside the repo. One scope: `auth/spreadsheets`. 24 tests, no network, no browser.
- **`gspread` was not installed at all**, so no Google write path existed regardless of
  credentials. Installed 6.2.1 (user site) and added nothing new to `requirements.txt` (it was
  already listed).
- `GoogleQueueReader` now also refuses when the credential is an OAuth client with no token, so
  "credential path set" can no longer be mistaken for "credential usable".
- **Still blocked, unchanged:** `EOD_GSHEETS_CRED_FILE` is unset on this PC and no token exists,
  so `--live` cannot run. Apps Script install needs a browser.
- **New: `09_Documentation/TEAM18_APPS_SCRIPT_INSTALL.md`** — the full six-step install runbook
  for all three `.gs` files, the five `mywork.<staffId>` Script Properties keys, the dry-run
  figures to reconcile against, and why triggers stay off. All three scripts pass `node --check`
  (copy to `.js` first; node 22 rejects the `.gs` extension).
- **"New Assignments Today" re-verified independently against the DB** for 2026-11-16, and the
  answer is worse than a hardcoded zero: **34 of the 37 task posts created today are held by the
  Prime quality gate** (`QUALITY_HOLD (MD-094)`). Arudchelvi 15 posts / **0** real new tasks,
  Abinayaa 1, Utharsika 1 (created 10:54, i.e. **after** 09:00), Jathisha 1, Yathushan 0.
  Open from earlier days: 41 / 16 / 52 / 16 / 13. Needs Suman: the gate is holding ~92% of
  today's Team 18 task creation.
- **`HOLIDAYS` in `team18_0900_checkpoint.gs` is an empty array.** Every weekday counts as a
  working day, public holidays included. No approved calendar was supplied, so none was invented.

## Update 2026-11-16 REAL DATA LOADED — 4 of 5 remaining stages are NOT mine to do

**637 tests pass, 4 skipped.** Still `dev/team18-central-task-queue`, uncommitted.

**USE THIS SHEET:** OPERATIONAL v2, real data —
`<OPERATIONAL_SHEET_ID>` (9 tabs: the 8 plus `09-00 Task Trace`).
Earlier ones superseded: `1KHknltL_...` (clean, no data), `1UumB-FeDZ0...` (real data but
pre-oversight-fix, WRONG figures), `1lWQXyQs...` (sample), backup `1K1pu_Sdz8...`.

- **Real 09:00 data is in the sheet**, written as values (same shape the Apps Script writes), via
  `automation/load_real_0900.py`. Central Task Queue left EMPTY on purpose — the 81 tasks already
  live in `person_board_post` and on the employees' own sheets; copying them in would create the
  second queue the requirements forbid.
- **BUG FOUND AND FIXED: column E (headed "No") carries the row's SOURCE**, e.g. "from the PH bot",
  "from Grok", **"your team's tasks to check"**. A sub-team lead's feed includes their members'
  tasks to approve. Counting those as the lead's own work inflated Utharsika from **34 to 46
  tasks and 14 to 26 overdue**, and gave her a P0 that was actually somebody else's. Verified in
  the DB: each BP id has exactly one `person_board_post.staff_id` (BP-13358→85, BP-59348→356,
  neither a LEAD_REVIEW_MIRROR). `MyWorkTask.is_team_oversight` now excludes them from
  `is_actionable`; new column "Team Oversight (others' tasks)". Fix mirrored into
  `team18_0900_checkpoint.gs` (`cols.eSource`, `teamOversight`); both .gs pass `node --check`.
- **Verified real figures 2026-11-16:** Arudchelvi 35/22, Abinayaa SOURCE_UNAVAILABLE (feed
  `Loading...`), Utharsika 34/14 + 12 oversight, Jathisha 8/6, Yathushan 4/2. Totals 81 in scope,
  44 overdue, 0 unstructured, 0 updates verifiable by 09:00.
- **The other four stages cannot be done from here**, and I did not fake them:
  Apps Script setup needs a browser (no API creates or runs a container-bound script);
  the 09:00/15:00 trigger needs that script installed plus approval;
  PostgreSQL submission needs Suman (writes production `person_board_post`);
  employee-sheet delivery cannot be verified without a real submitted task.

## Update 2026-11-16 PHASE 1 TESTED AND CLEANED (newest) — three Google sheets now

Still `dev/team18-central-task-queue`, **uncommitted**. **633 tests pass, 4 skipped.**

**THE SPREADSHEETS — use the OPERATIONAL one:**
| Purpose | Id |
|---|---|
| **OPERATIONAL (clean, use this)** | `<CLEAN_SHEET_ID>` |
| Pre-cleanup BACKUP (sample data) | `<BACKUP_SHEET_ID>` |
| SUPERSEDED Phase 1 test sheet | `<PHASE1_TEST_SHEET_ID>` |
All three shared with apiramedigit@gmail.com as Editor; **owner is still
technicaldigitweb — ownership transfer is still a manual browser step.**

- **Phase 1 acceptance: `06_QA/phase1_acceptance.py` — 115 of 115 checks passed** against the live
  sheet's Google-computed values. Covered all 8 tabs, priority ordering, 09:00 QA, 15:00 EOD,
  task-ID matching, validation errors, formulas, dropdowns.
- **Cleanup verified: `06_QA/verify_clean_sheet.py` — 63 of 63 checks passed.** Zero sample tasks,
  updates, archive or error rows; all 8 tabs, 11 dropdowns, 12 conditional formats, frozen headers,
  filters, disclaimers and every formula preserved. 15:00 reads `NO TASK IN SCOPE` (not a failure).
  The roster rows on tabs 3/4/5 and the 5 tier rows on tab 6 are structure, deliberately kept.
- **DEFECT FOUND BY TESTING: the Task ID dropdown does NOT survive xlsx→Google conversion.**
  Cross-sheet list-from-range validation is dropped on import (local xlsx has
  `='Central Task Queue'!$A$5:$A$204`; the converted sheet has no rule on column B). The fix is
  already in `team18_sheet_setup.gs` → `namedRanges_()`, **which has never been run**. Until it is,
  employees type Task IDs free-hand — still guarded by the `Why` formula ("task id not in the queue").
- **Sample-data coverage gap:** no sample task had status `SYSTEM_CLOSED`, so the T09 exclusion was
  never exercised at sheet level (it is covered by `test_checks_1500.py`). Add one if a future
  sheet-level test of T09 is wanted.
- **Google re-exports SUMPRODUCT/TEXTJOIN as `ArrayFormula` objects**, not strings — a
  `str(v).startswith('=')` check reads them as "not a formula". `verify_clean_sheet.formula_of()`
  handles it. Remember this when inspecting any exported sheet.
- **In-place cleanup now exists:** `team18_sheet_setup.gs` → `previewSampleCleanup()` /
  `cleanupSampleData()`. It clears only rows whose id matches `TMP-18-00(0[1-9]|10)` or
  `U-000[1-7]`, uses `clearContent()` never `clear()`/`deleteRow()`, keeps real run keys matching
  `YYYY-MM-DD:(ASSIGNMENT_0900|EOD_1500):T\d+`, and reports anything it kept. Use it if you would
  rather clean the original sheet than switch URL. Both .gs files pass `node --check`.
- **Still true:** PostgreSQL untouched; employee My Work sheets untouched; no Apps Script installed;
  no trigger created; employee-sheet delivery **not** verified (all five stop at CREATED).

## Update 2026-11-16 DELIVERY PATHWAY TRACED (newest) — not yet proven end to end

Still `dev/team18-central-task-queue`, **uncommitted**. **633 tests pass, 4 skipped.**
Full detail: `09_Documentation/TEAM18_DELIVERY_PATHWAY.md`.

- **THE DOOR IS `staging_ai.fn_task_submit`.** Its own comment: "MDI-20261031-16 (MD 31 Oct 2026):
  ALL staff tasks come through Prime. This is the door." It validates staff_id against
  `v_person_canonical`, INSERTs one row into `person_board_post`, 12 BEFORE INSERT triggers decide,
  verdict lands in `task_gate_log`. **My earlier Route A plan of inserting directly would have
  violated that MD directive.** Use fn_task_submit.
- **Chain:** fn_task_submit → person_board_post → gate → `fn_job_person_sheet_feed_v2` (job
  `PERSON_SHEET_FEED`, ~every 40 min, maintains `ph_sheet_link.feed_key`) → Supabase
  `ph-sheet-feed?k=<feed_key>` → IMPORTDATA in the employee's sheet. **IMPORTDATA is read-only, so
  there is no way to push into a sheet directly.**
- **A HELD TASK LOOKS SAVED.** The gate still INSERTs it, then sets closed_at + close_note
  `QUALITY_HOLD%` / `HELD_BY_PRIME_GATE%`. It has a post_id and never reaches the person.
  `task_delivery.verify_saved()` exists for exactly this.
- **The real structured-task contract** (NOT my Phase 1 deliverable/acceptance fields):
  Q1 detail ≥ 80 chars; Q2 value_gbp_week>0 OR minutes/hours saved OR `NOT_MEASURED`;
  Q3 same text to <3 people/day; Q4 cap 100000 (off); Q19 objective OBJ-1/OBJ-2/BOTH +
  objective_how ≥ 20 chars (`two_objectives_gate='HOLD'`); Q20 sender not held in
  `task_objective_map` (4 held now). Priority vocabulary is **URGENT/TASK/NOTICE/INFO** —
  **P0–P3 does not exist in production.** `p_due_on` is a date (confirms I-03).
- **IDENTITY RESOLVED FROM `v_person_canonical`** (has `sheet_url`!): all five brief sheet ids match
  `sheet_url` AND `ph_sheet_link.sheet_id` — triple-confirmed. **Tier 2 Bietrick = staff 29**, and he
  is `team_lead_staff_id` for all five, so no longer a bare name match. Suman=277, Rajiv=88,
  Arunraj=131, Satheesvaran=153 (Operations Manager) — name matches only. **MD and HR still have no
  staff record.** `ph_holder_staff_map` still 0 of 24 confirmed (B-07).
- **09:00 check now runs on REAL data** (`mywork_sheet.py` + `checks_0900_mywork.py` +
  `run_0900_mywork.py`). Live layout verified: header row 4, A=update C=Ref J=note K=proof.
  **Column B is the FEED REFRESH time, one value per sheet — there is NO per-task update
  timestamp**, so everything reports `AS_OF_TIME_NOT_VERIFIABLE`. Column I is the SYSTEM status,
  not the employee's claim.
- **Column D is a ROW KIND, not a priority.** Values: LIGHT RED/AMBER/YELLOW (tasks, →P0/P1/P2),
  📢 NOTICE, ⬆️ ESCALATED TO YOU, BLUE 🔵 COMPLETED. Reading NOTICE as a task with a missing
  priority marked 39 real rows unstructured — a false finding against four real people. Fixed.
- **Real 09:00 figures for 2026-11-16:** 93 actionable tasks, 56 overdue, 0 unstructured.
  Arudchelvi 35/22, Utharsika 46/26, Jathisha 8/6, Yathushan 4/2, **Abinayaa feed `Loading...`
  → SOURCE_UNAVAILABLE** (the live F-10 symptom, caught twice: 09:22 and 10:16).
- **Apps Script** `09_Documentation/team18_0900_checkpoint.gs` does the 09:00 run in place (the only
  way to write the existing sheet — there is no Sheets API here). Sets TZ, writes bounded ranges,
  appends an immutable archive + audit row, idempotent run key, retries, dry-run.
  **Not installed, trigger not created.**
- **Delivery matrix: all five employees stop at CREATED.** Reaching SAVED means calling
  fn_task_submit against production. The feature is **NOT proven**; no acknowledgement recorded.
  Needs: a confirmed publisher, approval to write via fn_task_submit with an agreed p_bot, and one
  named employee to receive a test task (Jathisha 325 suggested; NOT Abinayaa, feed down).
- **Fixtures `06_QA/fixtures/mywork/` are git-ignored** — they hold real staff names and notes.

## Update 2026-11-16 PHASE 1 (newest) — the Team 18 Google Sheet is LIVE and tested

Still on `dev/team18-central-task-queue`, still **uncommitted**. **516 tests pass, 4 skipped.**
Full detail: `09_Documentation/TEAM18_SHEET_PHASE1.md` and `TEAM18_PHASE2_FIELD_MAPPING.md`.

- **Live spreadsheet** `Yarl PH — Utharsika Team Central Task Queue & EOD`, 8 tabs, formulas
  computing in Google: https://docs.google.com/spreadsheets/d/<PHASE1_TEST_SHEET_ID>/edit
  **OWNERSHIP IS NOT FINISHED.** Owner is still `technicaldigitweb@gmail.com`;
  `apiramedigit@gmail.com` has Editor. The user wants it in apiramedigit. The Drive API cannot
  transfer ownership (writer/commenter/reader only) and cannot create a file in another account's
  Drive, so the last step is manual: Share → Transfer ownership. Documented in the Phase 1 doc §1.
- **How it was built.** No Sheets API here, and gspread is absent / `EOD_GSHEETS_CRED_FILE` unset.
  Route used: build a fully-formatted `.xlsx` with openpyxl
  (`automation/build_team18_workbook.py`) and upload via the Drive connector, which converts it —
  dropdowns, conditional formatting, frozen headers and filters all survive. The four things that do
  not (time zone, protected ranges, named ranges, append-only archive guard) are in
  `09_Documentation/team18_sheet_setup.gs`, an Apps Script to run once. **It has not been run.**
- **Phase 1 identity is `TMP-18-nnnn`, not BP.** Added to `collector/task_identity.py`:
  `format_temp_ref`, `parse_temp_ref`, `next_temp_ref`, `is_any_ref`, `normalise_ref`, SYNC_STATES.
  `check_update_alignment` now accepts either kind.
- **Three real bugs were found only by reading the live sheet back**, and fixed: MINIFS returns 0
  over a text column (Highest Priority); Structured could exceed Assigned; and a misfiled update
  masked a real gap because No Update matched on task id alone — the F-12 failure reappearing in a
  formula. No Update now requires the **assignee's own** update.
- **All 9 acceptance tests from the brief ran against real Google Spreadsheets.** 8 pass; test 9
  (history intact across a refresh) is PARTIAL — Phase 1 has no in-place writer, so "refresh" means
  uploading a new file. A disposable test sheet with shuffled rows proved reordering changes nothing:
  four employees identical in every column, only Yathushan differs because he gained a task.
  Test sheet: <PHASE1_SCENARIO_TEST_SHEET_ID> (also shared with apiramedigit).
- **Known limitation to fix first:** until the Apps Script runs, the spreadsheet time zone is wrong
  and the Work Date column reads 2026-11-15 instead of 2026-11-16.
- **PostgreSQL untouched this phase**, as instructed. Phase 2 mapping, including the three schema
  changes migration 001 does NOT cover (`sheet_temp_ref UNIQUE`, a sheet column for
  `priority_justification`, an index on `correlation_id`), is in `TEAM18_PHASE2_FIELD_MAPPING.md`.

## Update 2026-11-16 (newest) — Team 18 central task queue BUILT on a dev branch, UNCOMMITTED

Branch **`dev/team18-central-task-queue`**, cut from `6d41b8a` (which is preserved and still on
`fix/f01-f02-verdict-and-event-window`). `origin/main` has moved to `0638efb`; the only overlap with
our branch is `memory/RESUME.md`, so there are **no code conflicts**. Everything below is
**uncommitted, unpushed, undeployed**. Full detail: `09_Documentation/TEAM18_HANDOVER.md`,
`TEAM18_ARCHITECTURE.md`, `TEAM18_REMEDIATION_STATUS.md`.

**Tests: 482 passed, 4 skipped** (was 199/4; 283 new).

- **Built** (all new files, all untracked): `config/team18_pilot.json`;
  `04_Build/collector/{feed_health,task_identity,task_queue,checks_0900,checks_1500,escalation,sheets_team18,dev_fixture}.py`;
  `04_Build/collector/task_grain_queries.sql`; `04_Build/migrations/001_team18_task_ext.{up,down}.sql`;
  `automation/{run_checkpoint.py,publish_task.py,schedule_team18.ps1}`; 8 new test files; 3 docs.
- **F-10 fixed in the new pipeline.** The live `mywork_sheet_state` now DOES report the fault
  (`LOADING n/3 (retried)` + `down_since` for staff 122 and 356 on 2026-11-16) — Deliverable A's
  "every health signal reports OK" no longer holds. `feed_health.blocks_green()` gates both
  checkpoints. **The existing five-team publisher still does not read it**; wiring it there is a
  change to a running production pipeline and was not made.
- **F-12 fixed in the new pipeline.** Root cause confirmed: `mcp_snapshot_queries.sql` query 2
  aggregates `post_id` away, so only row position remains. New task-grain capture keeps
  `BP-<post_id>` end to end; duplicate / orphan / foreign-update checks; reordering regression tests.
- **Route A implemented** as one additive table `ph_team18_task_ext` 1:1 on `post_id`, plus
  `ph_team18_checkpoint_run` and `ph_team18_escalation`. Migration written, **applied nowhere**
  (verified: 0 `ph_team18%` objects in `order_management_copy`). Rollback is total.
- **Gated by design, not by omission:** 0 of 3 publishers authorised (B-07 still 0 of 24 confirmed);
  3 of 5 escalation tiers have no staff record; every escalation records as `SUPPRESSED_UNAPPROVED`
  and transmits nothing; `run_checkpoint.py --live` and `publish_task.py --publish` both refuse.
- **`Yarl_PH_EOD_Sheets` IS GONE from this PC.** No task among 219, no XML under `System32\Tasks`,
  no `%LOCALAPPDATA%\yarl_eod_publish.log`, and no event mentioning it in the newest 4,000
  TaskScheduler/Operational records (back to 2026-11-13 09:12) — although the 09:30 and 15:30 runs of
  2026-11-13 fall inside that window. Not re-created: that is a decision, not a repair.
  **The five lead sheets have not refreshed since 2026-11-13 15:30 and will not.**
- **Next:** Suman answers Q1 (Route A/B), Rule A/B, B-07 and Q2-Q10; then authorise a commit.
  Commit with: `git add -A && git commit` on the dev branch (nothing is staged).

## Update 2026-11-13 late — F-01 and F-02 fixed on a branch, NOT merged, NOT published

Branch **`fix/f01-f02-verdict-and-event-window`**. Committed locally, **not pushed**, `main` untouched.
Requested by the user (Apirame's account) after an independent QA audit; Suman has **not** approved a
live publish. 199 tests pass (was 191; 8 added).

- **F-01 fixed** — `04_Build/collector/sheet_rows.py` `person_verdict()` read 4 of the 14 counters it
  is handed, so a person with every task unverified published as green. It now also reads
  `not_verified` and `in_progress`. `automation/publish_to_sheets.py` `plain_reason()` needed the same
  two counters, or a REVIEW raised only by those published with an **empty reason line**.
  Verified end to end via `--dry-run`: team 18 for work date 2026-11-12 goes from
  (Review 0, No update 4, Nothing to review 1) to **(Review 1, No update 4, Nothing to review 0)**.
  Utharsika now reads "🔴 Review needed · 42 tasks of 53 with no update to check". On 2026-11-13 the
  same row reads 43 of 43.
- **F-02 / F-11 fixed** — the event LATERAL join had **no date bound at all**, so a report for a past
  date absorbed events created after it and was not reproducible. Measured on work date 2026-11-12,
  staff 136: 20 tasks joined an event, **0 dated the work date**, 18 older (oldest 2026-10-29) and
  **2 dated 2026-11-13**. Now bounded to
  `e.at < (DATE '<WORK_DATE>' + TIME '15:00') AT TIME ZONE 'Asia/Colombo'` in **both** copies
  (`mcp_snapshot_queries.sql` and `capture_snapshot.py`). Chose "at or before the cutoff" over "on the
  work date" so a claim carried forward from an earlier day survives — filtering to the same calendar
  date would have deleted carried-forward claims. **This is still open for Suman to confirm.**
  `test_queries_match_the_documented_sql_file` already guards the duplication; it strips `--` comments
  from the .sql file only, so the Python copy must stay comment-free (noted above `GROUPS_SQL`).
- **Tests added (8).** `test_sheet_rows.py`: `not_verified`/`in_progress` never green, plus
  `test_every_counter_the_engine_emits_is_classified`, which fails if a 15th counter is added and never
  read. `test_scheduled_run.py`: the event bound is present in both copies and keyed on `<WORK_DATE>`,
  never on the clock. Confirmed the three F-01 tests fail with the fix reverted.
- **Fixtures corrected.** `_ZERO` / `_COUNTS` in the two test files lacked `not_verified` and
  `in_progress`; the real engines always emit all 14. Kept direct indexing rather than `.get(..., 0)`
  so a missing counter fails loudly — "missing data is never zero" applies to our own code too.
- **Not done, deliberately:** nothing published to Google, no commit pushed, `03_Data/mcp_snapshot_2026-11-12.json`
  is a local git-ignored capture used only for the dry run. F-10 (two My Work feeds intermittently stuck
  on `Loading…` while `mywork_sheet_state` reports `OK UPDATE@A REF@C`), I-01 (the two assignment views
  use different definitions), B-07 (no identity mapping confirmed) and F-12 (no `post_id` in the
  snapshot, so column A/J/K is anchored to row position) are all still open and need decisions, not code.

## Update 2026-11-13 (earlier)

- **09:30 run verified (checked 09:49):** task result 0, log shows a live publish for all 5 teams with
  work date 2026-11-12. Read back from Google: all 5 sheets (teams 18, 19, 20, 22, 23) show
  "Data as of 2026-11-13 09:30" and row counts equal people plus 4 header rows. So the 09:30 run and
  the teams 18, 22, 23 read-back are done. Still not seen: a run with VPN trouble or a sleeping PC.
- New doc: `09_Documentation/HR_PORTAL_DAILY_ENTRY.md` (HR portal daily entry fields and rules).
- **Sheet status labels renamed (uncommitted, 195 tests pass, dry-run only, not yet in Google):**
  red "Needs a look" is now **Review needed**; amber "We couldn't check this" is now **No update
  found**; green "No issues found" is now **Nothing to review**. The banner note also says "'Nothing to
  review' is not an approval." Changed in `automation/publish_to_sheets.py`, the tests and
  `09_Documentation/LEAD_GUIDE.md`. The 15:30 run publishes the new words if the code is in the
  folder. "Why a row shows No update found": no My Work update on any task in scope (an unlinked
  person gets the same colour, but its reason says "Not linked to a staff record"). Team 18 shows 4
  of 5 in this state in every run so far; cause not investigated (offered a read-only breakdown).
- Open question: whether to give unlinked people their own label.
- Remaining: step 5 (add each lead to their own sheet only, send the lead guide; needs the user's
  go-ahead), step 6 (staff links), delete `.env` later.

## Update 2026-11-12 (read this before the older text below)

- **The read-only task-database login arrived** and is in `~/.eod_secrets/omc_connection.py` (outside
  the repo). `SELECT 1` works. The capture script ran against the real database in dry-run mode
  (work date 2026-11-12: 94 groups, 766 tasks, 21 mapped people). Nothing written to Google.
- `.env` (the issuer's copy, repo root) is now git-ignored. Delete it once the scheduled runs are
  proven; the password should live in one place only.
- **Scheduled task `Yarl_PH_EOD_Sheets` is registered** (Mon to Fri 09:30 and 15:30, runs as the
  user, needs the PC on, logged in, on the VPN). It publishes **live** to all 5 sheets, which only
  the user can see. First run: 2026-11-12 15:30, **not yet verified**.
- So steps 1 to 4 of "Next steps" below are done. Remaining: check the first scheduled run (task
  result, log `%LOCALAPPDATA%\yarl_eod_publish.log`, sheet read-back), then step 5 (add each lead to
  their own sheet only, send the lead guide), then step 6 (staff links).
- **First scheduled run verified 2026-11-12 15:30 (checked 15:41):** task result 0, log shows a live
  publish for all 5 teams, snapshot stamped 15:30 by `capture_snapshot.py` (94 groups, 766 tasks),
  teams 19 and 20 read back from Google show "Data as of 2026-11-12 15:30" with the right row counts.
  Not yet seen: the 09:30 run, a run while the PC is on VPN trouble, teams 18, 22 and 23 read back.
- Details: `memory/sessions/2026-11-12.md`.

## State in one paragraph

All five team sheets (teams 18, 19, 20, 22, 23; 23 people) are **live in Google** in the new layout
(slim main tab + details tab + My Work link column), showing data captured on 2026-11-10 at 15:34,
after the 15:00 deadline. Nothing updates by itself: the sheets change only when someone runs the
capture and publish steps. A fully automatic Monday to Friday run (09:30 and 15:30) is **built,
committed and tested with fakes, but not registered and never run against the real database**. It
will run from the user's own PC. It is waiting for a read-only login to the task database, which has
been **requested in a message to the permissions owner (drafted; check whether it was sent)**.

## Done and verified

- Google Sheets publisher for team leads, one private sheet per team; lead guide and setup docs.
- New layout, 3-way task split, rollback switch (`--layout classic`; tag `sheets-classic-v1`),
  My Work link column (21 of 23 people have a link). Verified by reading the live sheets back.
- Rollback tested on the real pilot sheet (new, classic, new).
- Data refresh by hand for 2026-11-10 (14:52 and again 15:34): 871 tasks, 162 groups, 21 mapped
  people; saved file matched an independent database count.
- Today's counts at 15:34 (needs a look / couldn't check / no issues): team 18: 0/4/1,
  19: 3/2/1, 20: 2/2/0, 22: 3/0/0, 23: 4/1/0; total 12/9/2.
- Scheduled-run code (capture, wrapper, schedule helper, work-date banner) and 191 passing tests
  (fake database, fake Google). All committed and pushed, together with `CLAUDE.md` and `memory/`.
- A credentials template exists **outside the repo**: `~/.eod_secrets/omc_connection.py`, with five
  `PASTE_..._HERE` placeholders. Its shape is checked: the tool parses all five keys. It has no real
  values yet.
- Staff-link investigation done (read-only): of the 2 unlinked people, one has a likely directory
  match; the other has only a doubtful one (that record is already linked to an older PH entry that
  is no longer in the PH list). Details are in the message to the permissions owner, not stored here.
- Progress tracker updated (local, untracked file `claude/task-progress-tracker.md`): 19 of 28 steps
  done (68%). It complements this file: the tracker holds the checklist, this file the narrative.

## Uncommitted work

Modified, not committed (2026-11-13): `automation/publish_to_sheets.py`,
`06_QA/tests/test_publish_to_sheets.py`, `09_Documentation/LEAD_GUIDE.md`, new
`09_Documentation/HR_PORTAL_DAILY_ENTRY.md`, and the files in `memory/`. 195 tests pass. (The 2026-11-11 code was committed 2026-11-12.) Commit only when the
user says so. The old `claude/` and `docs_peries/handoff/` folders are untracked on purpose.

## Next steps, in order

0. **Done 2026-11-11 about 15:45:** hand refresh for work date 2026-11-11 (871 tasks, 119 groups,
   21 mapped people; group counts matched the independent count and a database md5 of the groups),
   dry run, then `--live` with the user's go-ahead: all 5 sheets published (13 need a look / 9 couldn't
   check / 1 no issues). Not read back from Google after publishing. Today's 871 equals yesterday's
   871 with a different group count (162 vs 119); each was checked on its own day.

1. **Send the access request** to the permissions owner (message drafted; it asks for a dedicated
   read-only account on the task database, a four-table minimum as fallback, two staff-link fixes,
   and a later PH Dashboard role). Credentials will arrive by Teams direct message. The final long
   and short wording is saved locally, untracked (it names people), in
   `claude/teams-message-permissions-owner.md`; if that file is missing, ask Claude to redraft it from
   this section and re-run the read-only staff-link search.
2. When the values arrive: paste them into `~/.eod_secrets/omc_connection.py` (five lines; keep the
   double quotes; do not change the shape). Then ask Claude to run a `SELECT 1` check, which prints
   nothing secret.
3. Run `python automation/run_scheduled.py --dry-run`. It captures for real (replacing that day's
   snapshot file) but never writes to Google. Compare with the hand capture; totals can differ a
   little because tasks keep changing.
4. Run `automation/schedule_task.ps1`, read the printed block, run it yourself to register the task.
5. Add each team's lead to **their own sheet only**; send `09_Documentation/LEAD_GUIDE.md`.
6. After the two staff links are fixed, refresh the data and republish so the two rows show real
   results and links.

## Blockers (owners as named in `11_Closure/BLOCKERS.md`, dated 2026-11-05, may be stale)

| Blocker | Owner | Stops |
|---|---|---|
| Read-only login to the task database (requested) | permissions / database owner | Unattended capture |
| 2 people with no staff-record link; all other links "derived, not signed off" | permissions owner | Blank links, "not linked" rows |
| Read-only role on the PH Dashboard database (not urgent) | DBA, via the permissions owner | Full daily engine only, not the sheets |
| Scoring policy not approved | management | Any scores (none shown by design) |

Resolved or changed today: the run goes on the user's own PC (on the company network or VPN) for
now, so an always-on machine is a later improvement, not a blocker. The user reports the My Work
sheets are now accessible (not verified by us).

## Not verified

- The capture script against the real database (queries are identical to ones run through the
  connector, but never run directly).
- Whether leads can open the My Work links.
- The scheduled task registered in Windows, and that the PC is on and on the VPN at 09:30 and 15:30.

## Done 2026-11-11 (uncommitted, 195 tests pass)

- `automation/capture_snapshot.py`: a database "permission denied" now gives its own plain reason.
- Same file: a capture saves nothing if anyone mapped in the previous earlier-dated snapshot (and
  still configured) is missing now. Not yet run against the real database.

## Possible improvements (not done)

- Alerts by email or chat, and an always-on server, when the run leaves the user's PC.

## How to refresh the data by hand (no database login needed)

Only possible in a Claude session with the read-only Postgres connector. Run the four queries in
`04_Build/collector/mcp_snapshot_queries.sql` for the work date and the 23 staff user ids in
`config/teams.json`; save the result as `03_Data/mcp_snapshot_<date>.json` (keys `meta`, `bridge`,
`groups`). Check that the group task counts add up to the independent total (query 3) before saving.
Then dry-run, then (with the user's go-ahead) `--live`. Morning captures show the previous working day.

## Gotchas

- The publisher refuses data older than 36 hours: a `--live` run then turns every sheet's banner red
  and leaves the rows alone. `--date YYYY-MM-DD` skips the age check on purpose.
- Until the credentials file is filled in, a run reports "The task database could not be reached."
  (it cannot tell a placeholder from a bad address).
- Every run rewrites the sheets; anything a lead types there is lost (told in the lead guide).
- Large quoted shell heredocs fail in this environment; create big files with the file tools.
- The older `claude/handoff-2026-11-10.md` and `claude/task-progress-tracker.md` are **superseded**
  by this folder and are out of date (they predate the new layout and scheduled run).
