# Prompt record — master implementation prompt

**Received:** 2026-11-05, in session, from the project operator.
**Executed by:** Claude Code. **Mode:** read-only discovery then build.

The verbatim prompt was supplied in chat. Its governing directives are
recorded here so any output can be traced to the instruction that produced it.
The two reference documents it cites are stored verbatim in `01_Requirements/`.

---

## Role and objective

Act as senior full-stack engineer, PostgreSQL analyst, systems integration
engineer and QA automation architect. Investigate the existing Yarl PH
systems, implement approved read-only integrations, and build a web EOD
Validation Dashboard validating Utharsika Team work for 2026-11-05
(Asia/Colombo).

**Explicit constraint:** do not start coding immediately. Read the supplied
technical workflow document, investigate the actual systems, identify access
gaps, and confirm integration contracts first.

## Execution order mandated

| Phase | Requirement |
|---|---|
| 1 Discovery | Inspect docs, project, schemas, dashboards, interfaces. Report VERIFIED / PROPOSED / NOT VERIFIED. |
| 2 Data contract | Confirm employee mapping, task identifiers, closure reasons, listing keys, CA keys, scoring requirements. Stop for approval on unresolved security or business-rule dependencies. |
| 3 Implementation | After approval, build the read-only integration and dashboard. |
| 4 Validation | Execute the documented tests and reconcile real source records. |
| 5 Today's report | Produce the actual Utharsika Team report when source data and timing allow. |
| 6 Handover | Provide URL or launch command, test evidence, employee reports, exact blockers, instructions for Apirame. |

## Systems to investigate

A PH Dashboard · B PostgreSQL `order_management_copy` (`staging_ai`:
`person_board_post`, `person_board_event`, `person_eod_daily`,
`eod_task_alignment_daily`, `completion_review`, `ph_portfolio_item`,
`sub_team_member`, `ph_holder_staff_map`) · C Employee My Work Sheets
(column A status, J note, K proof) · D Narthanan Listing Optimization Tool ·
E Ramakrishnan CA Tool · F EOD submission records (15:00 Asia/Colombo).

## Non-negotiable rules carried into the build

1. `closed_at` does not prove employee completion. System-held, withdrawn,
   rejected, superseded and administrative closures must not count toward
   employee achievement.
2. Do not mark a task completed solely because its status says DONE.
3. Do not fabricate employee performance, task counts, listing quality, CA
   scores, evidence, API availability or successful integration.
4. Do not convert missing quality data into a zero score.
5. Any inaccessible tool must show `NOT VERIFIED` with its exact blocker.
6. Scores only after management-approved denominators, weights and
   thresholds; otherwise display
   `Score: NOT AVAILABLE — Scoring policy not approved`.
7. Never double-count carried-forward tasks as newly assigned.
8. Do not assume all tables share one employee ID namespace.
9. PostgreSQL access read-only; credentials in environment/files, never
   exposed to the browser; do not bypass Sheet permissions; do not scrape
   private Discord; do not write to production business tables; do not deploy
   publicly without authorisation.
10. Use existing architecture where possible; do not create duplicate business
    systems.
11. Prioritise correctness, traceability and evidence over presentation, and
    deliver a functional web application rather than a design or document.
12. Never present synthetic test records as actual employee EOD results.

## Supported task classifications required

`VERIFIED_COMPLETED`, `COMPLETED_PROOF_UNVERIFIED`, `COMPLETED_NO_EVIDENCE`,
`IN_PROGRESS`, `BLOCKED`, `SYSTEM_CLOSED`, `WITHDRAWN_OR_SUPERSEDED`,
`AMBIGUOUS`, `NOT_VERIFIED`. Listing/quality results: `PASS`, `FAIL`,
`REVIEW`, `NOT VERIFIED`.

## Dashboard pages required

1 Overview · 2 Employee Performance (clickable to individual tasks) ·
3 Task Validation (filters, source links, exact failure reason) ·
4 Listing Optimization Validation · 5 Correction Quality ·
6 EOD Reports (PDF and CSV export preserving evidence references) ·
7 QA and Error Log. Apirame must be able to inspect and validate without
modifying production source data.

## 12 QA scenarios required

TC01 task reference matching · TC02 DONE with verified evidence · TC03 DONE
without proof · TC04 system-held or superseded closure · TC05 50% or BLOCKED ·
TC06 same SKU attributed to different employees · TC07 missing employee
identity mapping · TC08 unconfirmed Discord reporting policy · TC09 missing CA
assessment · TC10 15:00 Asia/Colombo boundary · TC11 reconciliation of task
totals · TC12 developer fix followed by QA retest. Synthetic fixtures are
permitted where real access is unavailable.

## Roles

Claude Code: investigate, implement, build, test, fix, document.
Apirame: inspect, cross-check, record PASS/FAIL/REVIEW, report exact faults,
retest, update her My Work Sheet. Suman: confirm permissions, approve roster
and scoring rules, resolve blockers, review pilot results.
Do not post task updates to Discord; `#eod-handover-apirame` is for questions
and blockers only.

---

## Follow-up instructions received in the same session

1. *"`temp_user new-Server.py` — use this for postgres connection."* The
   collector now parses that script's `DB_CONFIG` literal defaults
   (SRC-B) and ignores the ambient `DATABASE_URL`, which times out.
2. *"`credintials.txt` — use this credential also and do remaining work."*
   Added as SRC-L (ledsone warehouse), which enabled the independent live
   outcome check.
3. *"Do the work according to the Mini-AIOS Master Instruction and Skill Guide
   folder structure."* The project was restructured to the numbered Mini-AIOS
   layout (`01_Requirements` … `11_Closure`, plus `automation/`).

## Where each directive is implemented

| Directive | Implementation |
|---|---|
| Rules 1, 2 | `04_Build/collector/rules.py` — `classify_closure`, `classify_task`; a system class overrides any claim |
| Rule 3 | every blocked output renders `NOT VERIFIED`; QA live checks L02, L04, L08, L11 |
| Rule 4 | `rules.employee_score` gate; QA live check L03 |
| Rule 5 | `sources.UNAVAILABLE_SOURCES`, dashboard source table |
| Rule 7 | `assigned_today` excludes carry-in; QA live check L05 |
| Rule 8 | `staffUserId -> staff_id` bridge only; evidence E03 |
| Rule 9 | `sources.assert_read_only`, session `READ ONLY`, localhost-only app |
| Rule 10 | existing engine output surfaced for reconciliation, not rebuilt |
| TC01-TC12 | `06_QA/tests/test_qa_matrix.py` (62 tests) |
| Reconciliation | `06_QA/run_qa.py` live checks L01-L15 |
