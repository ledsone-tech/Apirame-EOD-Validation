# Handover — Yarl PH EOD Validation System (Utharsika Team pilot)

**Date:** 2026-11-05, Asia/Colombo. **Built by:** Claude Code (developer).
**For:** Apirame (verification), Suman (permissions, roster, scoring rules).

---

## 1. How to run it

```bash
cd "C:\Users\LED 222\Yarl_PH_EOD_Validation"
python automation/run_pilot.py            # collect -> QA -> reconciliation

cd 04_Build/webapp
npm run build && npm run start -- -p 3977
```

Then open **http://localhost:3977**.

Full detail in `09_Documentation/SETUP_AND_DEPLOYMENT.md`. The app is local
only and is not deployed publicly.

---

## 2. What was delivered

| # | Deliverable | Where | State |
|---|---|---|---|
| 1 | Web EOD Validation Dashboard, 7 pages | `04_Build/webapp` | **Working**, builds clean, all 8 routes HTTP 200 |
| 2 | Verified data-source inventory | `02_Discovery/2026-11-05_phase1_discovery_findings.md` | Complete |
| 3 | Read-only integration documentation | `09_Documentation/DATA_CONTRACT.md` | Complete |
| 4 | Employee identity mapping report | Dashboard `/employees` + discovery §2 | Complete, with exceptions logged |
| 5 | Daily task validation engine | `04_Build/collector/rules.py`, `extract.py` | **Working** |
| 6 | Listing optimisation verification | `04_Build/collector/verify_listing.py`, `/listings` | **Working** (PARTIAL attribution) |
| 7 | Correction quality workflow | `/quality` | **Blocked** — renders `NOT VERIFIED` with the exact blocker |
| 8 | Employee-wise EOD report | `/reports`, `05_Validation/2026-11-05_reconciliation.md` | **Working**, CSV + PDF export |
| 9 | Evidence and error audit trail | `06_QA/qa_log.json`, `07_Evidence/` | Complete |
| 10 | Automated test results | 62 rules tests + 15 live checks, all passing | **PASS** |
| 11 | Setup and deployment instructions | `09_Documentation/SETUP_AND_DEPLOYMENT.md` | Complete |
| 12 | Unresolved permissions and blockers | `11_Closure/BLOCKERS.md` | 8 open blockers |

---

## 3. The result for 2026-11-05 — read this before reading the numbers

**Zero employee completions could be verified.** This is a source-access
finding, not a performance conclusion about the team.

Three facts produce it:

1. **Every pilot-team closure is a system closure.** Of 767 closed tasks
   across the period, essentially all were closed by `HELD_BY_PRIME_GATE`,
   `QUALITY_HOLD (MD-067)`, `WITHDRAWN_BY_PRIME` or `SUPERSEDED`. Only **2**
   carry an evidence-based note (`Listing Fix Pack: every fix seen in live
   data`). Jathisha alone had 447 of 458 tasks closed this way.
2. **The employee claim channel is unreadable for four of five members.**
   `person_board_event` has rows for staff_id 136 only. A DONE claim by
   Arudchelvi, Abinayaa, Jathisha or Yathushan would be invisible to every
   system we can reach.
3. **No DONE claim exists on record even for the lead.** Utharsika's 63 events
   are `PROGRESS`, `LEAD_VALIDATED` and `IDEAS_FILED`, with `progress` NULL
   throughout.

So the honest reading is: *the validation pipeline works and reconciles; the
evidence required to credit employees with completions does not currently
reach it.* Clearing **B-01** (Sheet access) is the single highest-value
action, because it determines whether this is "no work claimed" or "a broken
Sheet-to-database sync".

Today's figures: 8 assigned today (11 created, minus 3 lead-approval mirrors),
128 carried forward open, 7 closed today — all 7 system closures, one of them
(`BP-65728`) held within two hours of being issued.

---

## 4. For Apirame — how to verify without touching production

Everything you need is read-only and already on screen.

1. **Start at `/qa`.** Confirm `62 passed` and `15/15` live checks. Each live
   check names its test ID, expected vs actual, exact error, evidence path and
   severity.
2. **Reconcile on `/`.** The validation breakdown must sum to the own-task
   count, and "Breakdown reconciles" must read yes.
3. **Spot-check tasks on `/tasks`.** Click any row. You get the exact reason
   for the verdict, the **raw `close_note`**, the claim basis, whether proof
   was present, any third-party updates, and the full task text as issued.
   Cross-check a few against the source record by `post_id`.
4. **Check a closure exclusion.** Filter *Closure cause* to `SYSTEM_HELD` and
   confirm every such task shows `SYSTEM CLOSED` and is excluded from verified
   completions. This is acceptance criterion 3.
5. **Check the listing outcome logic on `/listings`.** `BP-65689` is the
   worked example: 8 listings checked, 2 met their target but are marked
   `PRE_EXISTING` because the listing feed refreshed at 02:01–03:01 while the
   task was created at 06:16. Confirm those 2 are **not** counted as work.
6. **Confirm the blocked pages are honest.** `/quality` must show
   `NOT VERIFIED` with the `SERVER_MISSING` evidence, never a zero score.
7. **Export and record.** Use the buttons on `/reports`
   (`employees`, `tasks`, `listing-outcomes`, `blockers`, full JSON). Record
   PASS / FAIL / REVIEW and the evidence path in **your own My Work Sheet**,
   column K for proof. Send exact FAILs to Suman via
   `#eod-handover-apirame`, which is for blockers and questions and does not
   replace the Sheet update.

Use the handover format from the approved plan: *Test ID | date and employee |
source task Ref | expected | actual | exact error text | evidence link |
severity | owner | retest status.* Where access or proof is missing, record
**NOT VERIFIED** rather than guessing PASS or FAIL.

---

## 5. For Suman — decisions that unblock the pilot

In order of value:

| # | Decision needed | Unblocks | Blocker |
|---|---|---|---|
| 1 | Share the five members' My Work Sheets with the operating account (Viewer) | the entire employee claim channel; turns 4 of 5 employees from `NOT VERIFIED` into measurable | B-01 |
| 2 | Confirm whether the missing `person_board_event` rows for staff 85/122/325/356 are expected, or a broken Sheet-to-DB sync | tells us if this is "no claims" or "claims not landing" | B-01 |
| 3 | Sign off the roster and identity bridges (populate `confirmed_by`/`confirmed_at`) | pilot acceptance criterion 1 | B-07 |
| 4 | Approve the scoring policy: denominator, weights, thresholds, exclusions, weekend rule | every employee score | B-05 |
| 5 | Name the authoritative EOD channel in writing (Sheet only, or Sheet + Discord) | a defensible lateness verdict | B-06 |
| 6 | Obtain the `ca_dashboard` host/port/database from Ramakrishnan, plus the approved correction categories and thresholds | all correction-quality validation | B-02 |
| 7 | Request a read-only `ph_dashboard` DSN with a `pg_hba.conf` entry for this host | automated daily runs; removes the manual slice | B-03 |
| 8 | Rule on whether portfolio ownership is accepted as attribution for listing work | promotes listing optimisation from `PARTIAL` | B-04 |

Two of these are cheap and change the picture immediately: **1** and **2**.

---

## 6. Defects found and fixed during the build

Both were genuine cross-attribution faults, caught by live checks against real
data and now covered by regression tests.

- **D-01** — events were joined by task reference alone, so the lead's updates
  on a member's task were read as that **member's** own claim. Three employees
  wrongly showed a readable claim channel and `ON_TIME`. Fixed: a claim
  requires `event.staff_id == task.staff_id`. Third-party updates are kept and
  shown as context. Regression test **L13**.
- **D-02** — timeliness used the latest update on any date, so a 2026-11-04
  16:20 update was measured against the 2026-11-05 deadline and reported
  `ON_TIME`. Fixed: only updates on the work date count. Regression test
  **L14**.

---

## 7. Known limitations to state when presenting this

- **Listing attribution is by portfolio owner, not actor** (B-04). The figures
  are activity on a person's portfolio, not proof they performed it.
- **The listing diff is a nightly batch** at 01:30 UTC with one timestamp per
  day, so it cannot be timed within a day or compared with the 15:00 deadline,
  and only 2 days are retained.
- **Event timestamps are poll instants**, ~31-minute granularity. Updates near
  15:00 are reported `AMBIGUOUS_NEAR_BOUNDARY`, not late.
- **The PH Dashboard slice is a manual capture** and does not refresh on a run.
- **Outcome checks cover only the listings a task enumerates**, and task
  details often list just the largest items; verified-of-claimed is always
  shown.
- **No report before 15:00 is final.** Timeliness is `PENDING` until the
  submission window closes, so a second run after 15:00 is required for a
  final verdict for any date.
- **101 orphan event rows** exist upstream (`item_id` with no matching task).
- The existing `completion_review` 0–5 scale is a bot's own scheme, is not
  documented as approved, and covers **0** of these five people.

---

## 7b. Second working session — 2026-11-05 (UI repair, overdue tasks, integrations)

### UI repaired and visually verified

The Listing Optimisation page rendered as unstyled HTML. **Tailwind was never
broken.** A stale `next start` held port 3977 and kept serving a build
manifest whose CSS a later rebuild had deleted, so every stylesheet request
returned **HTTP 400**; the restart failed silently with `EADDRINUSE`. Fixed,
and `npm run serve` now frees the port first so it cannot recur.

A second, real defect was found by checking the compiled CSS instead of
assuming: classes were built as `text-${align}`, which Tailwind's scanner
cannot see, so `.text-right`/`.text-left` were never generated and every
right-aligned number silently rendered left. Fixed with a static lookup.

All 7 pages plus the drill-down verified in real Chrome; responsiveness
measured at a true 390px inside a fixed-width iframe (`overflowBy: 0`).
Evidence: `07_Evidence/ui_screenshots/` and
`05_Validation/2026-11-05_phase1_ui_repair.md`.

### The four overdue tasks (due 04 Nov) are validated

Full instructions were read from each **Details & data** page — they render
client-side inside a sandboxed Apps Script iframe, so each was rendered in
headless Chrome and captured to `07_Evidence/task_details/`.

| Task | Verdict | Substance |
|---|---|---|
| BP-59559 | **PASS** | All four jobs that were unverifiable on 04 Nov now proven to have run, 0 failures. List check live; SUBTEAM:136 S01–S13 all PASS. |
| BP-60417 | **PASS** | All three part 1–3 functions present; jobs enabled with successful runs. The 404 handover artifact was not needed. |
| BP-59557 | **PASS ×4, REVIEW ×2** | Commits, proof commit, source table and 47/47 all confirmed; **"92/92" contradicted** by the repo's own 90/90 report. |
| BP-63089 | **REVIEW** | Dry run valid, but the live path is **not live** — see B-09. |

Proposed Column A/J/K text is in `MY_WORK_UPDATE_RECOMMENDATIONS.md`. **Nothing
was written to any sheet** — the sheet is also read-only to this account.

### Rules now verified from source configuration

Previously documented, now proven: `engine_config.eod_deadline_sl = 15:00`
(MD-064) and `eod_pilot_lead_staff_id = 136`, which matches the roster lead.
No pilot member appears on `eod_roster_exclusion`. These are checked every run
by live checks **L16–L18**.

### Dashboard additions

- **Source coverage warnings banner** on Overview, above the numbers, naming
  every unavailable source, the point-in-time slice and its age, and any EOD
  job that is not producing evidence.
- **EOD job pipeline health** and **bot audit results** on the QA page.
- Two new exports: **listing validation matrix** (the exact Phase 5 columns)
  and **EOD job health**.

### Tool integrations — credentials supplied, two systems unblocked

See `09_Documentation/TOOL_INTEGRATION_CONTRACTS.md` and
`07_Evidence/2026-11-05_tool_probe.json`.

**The single most important outcome: "CA" means Competitor Analysis.** The
approved workflow plan listed *"what does CA mean officially?"* as an open
question. It is now answered from the tool itself, and it changes the nature
of the correction-quality blocker.

| System | Before | Now |
|---|---|---|
| 3B Configurator | BLOCKED | **PARTIAL** — authenticated as user 23 "Apirame", role `Listings` |
| 3D CA Dashboard | NOT VERIFIED | **VERIFIED reachable** — web + MCP |
| 3C Vintage Interior | BLOCKED | unchanged — credentials still not supplied |

**Configurator.** Laravel; `POST /api/auth/login`. Routes were taken from the
app bundle, not guessed. `GET /api/local-products/export` returns 4.3 MB of
CSV (`ID, Product Name, SKU, Parent SKU, Product Type, Price, Currency,
Quantity, Status, Image URL, Updated At`). But the actor-linked change
history — `/api/ai-listing-pipeline/listing-queue/updates` — returns **403
`rbac.forbidden`**, because the account has no `ai_listing_pipeline`
permission. **Blocker B-04 is therefore not cleared**: the export can date a
change but never attribute one. Note the account holds write permissions;
only `GET` was issued and nothing was written back.

**CA Dashboard.** Authenticated two ways: the Django web app (`/api/me`
returns user `apirame`, tabs competitor-analysis / jobs / notifications /
tasks) and the read-only CA MCP already wired into the session. It holds
**57 jobs and 36 work batches** — keyword and competitor analysis per SKU per
marketplace. It holds **no correction category, rule version, quality score or
PASS threshold**, and **not one job or batch was created by any pilot-team
member** (the three `Ph`-tagged batches belong to Jubista Team).

So page 5 still reads `NOT VERIFIED`, but the reason is restated: **not a
missing server — no system in scope measures correction quality, and the
grading rules have never been defined.** Management must name the producing
system and approve the categories and thresholds before this can ever report
PASS/FAIL.

**Secret handling.** Both credential sets live only in `.secrets/tools.json`
(gitignored, chmod 600). A repository-wide scan of 65 artefacts confirms
**zero occurrences of any password or key**.

### QA totals

**62 rules-engine tests + 21 live invariants = 83 checks, all passing.**

---

## 8. Next steps for the developer, once unblocked

1. On B-01: add a Google Sheets reader as SRC-C, read columns A/J/K plus the
   revision history, and reconcile it against `person_board_event`. The
   validation engine needs no change — `claim_channel_readable` and the claim
   normaliser already handle a second channel.
2. On B-03: move the slice query into `extract.py`, drop `check_slice_age`,
   and register the scheduled task.
3. On B-02: populate `ca_result_push`, agree the attribution rule, then
   implement `PASS`/`FAIL`/`REVIEW` on `/quality` against the approved
   thresholds.
4. On B-05: implement the approved policy in `rules.employee_score` and flip
   `SCORING_POLICY_APPROVED`. Live check **L03** will then verify scores are
   emitted only when the flag is on.
5. Extend to a second PH team only after Suman accepts the pilot.
