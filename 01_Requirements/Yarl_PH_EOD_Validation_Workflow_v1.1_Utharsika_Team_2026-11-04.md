# Yarl PH EOD Validation — Technical Workflow and Validation Document

**Version 1.1** · Scope: **Utharsika Team only** · Staff **136, 85, 122, 325, 356**
Evidence as of **2026-11-04 15:29:37 Asia/Colombo**
Technical investigation: Grok / Claude Code · Verification: Apirame · Supervision & acceptance: Suman

## Status of this document

v1.0 ("Yarl PH EOD Validation Technical Workflow Plan") **could not be located**. The handover that carries it, artifact `RXWZP3oWNA5AhAezU6F6H1`, returns **HTTP 404** and is not shared with the validator's account. v1.1 is therefore written from direct database evidence, and every section states what was actually observed. Where v1.0 wording matters, the item is marked **NOT VERIFIED**.

## Method and safety compliance

READ-ONLY throughout. `SELECT` only on `order_management_copy` with `transaction_read_only = on`; read-only MCP on `ledsone` and `ph_dashboard`; GitHub REST read. No listing, score, employee record, schedule or production database was modified. No job was executed. No Google Sheet was written. No password, DSN or token appears in this document, in the scripts used, or in any log produced.

---

## Section 1 — Implemented / Tested / Planned

### Implemented and proven running today

| Object | Evidence |
|---|---|
| `staging_ai.fn_job_leave_mirror()` | 18 runs today, 18 OK, 0 ERROR |
| `staging_ai.fn_eod_list_check(int,date)` | via `EOD_LIST_CHECK`, 10 runs, 10 OK; the 07:45 check is **run_id 26146 at 07:44:24 OK** |
| `staging_ai.person_board_post` / `_event` | the task and update store, actively written |
| `staging_ai.person_eod_daily` | per-person daily EOD rollup, written for all five |
| `staging_ai.eod_bot_audit_result` | L01–L05 verdicts, scope `LIST:136` |

### Implemented but NEVER executed (exists in the database; zero runs on any date)

| Object | Evidence |
|---|---|
| `staging_ai.fn_eod_subteam_check(int,date)` | 0 rows at scope `SUBTEAM:%` ever |
| `EOD_SUBTEAM_CHECK_1514` | enabled, `last_run_at` NULL, 0 runs |
| `EOD_SCORE_1540` → `fn_eod_score_report` | enabled, 0 runs; `eod_score_send_log` **empty, ever** |
| `MYWORK_SCORE_1605` | enabled, 0 runs |
| `EOD_SCORE_CHECK_1610` → `fn_eod_score_watch` | enabled, 0 runs |

### Planned / not built (no database object exists)

- Stage 1 enforcement: cut-off write-path, approval-before-sheet, value fill (L02/L04/L05)
- Narthanan Listing Tool integration
- Ramakrishnan CA Tool integration
- Any listing before/after or change-history store
- Any employee-attributed listing-action record

---

## Section 2 — Objective 1: roster and identity mapping

`staging_ai.sub_team_lead`: Utharsika Team, `lead_staff_id 136`, department Portfolio Holders, set 2026-10-27, source "registry.ownership Sub Leader + ph_dashboard team".
`staging_ai.sub_team_member`: 85, 122, 325, 356 — all `lead_staff_id 136`, source "ph_dashboard 19 Oct".

Roster matches the brief exactly. **VERDICT: PASS**

Identity bridge (`staging_ai.ph_holder_staff_map`), PH user id → EOD staff id:

| PH name | PH id | EOD staff id | Basis |
|---|---|---|---|
| Arudchelvi | 74 | 85 | NAME_EXACT |
| Abinaya | 94 | 122 | NAME_NEAR (Abinaya / Abinayaa) |
| Utharsika | 109 | 136 | NAME_EXACT |
| Jathisha | 230 | 325 | NAME_EXACT |
| Yathushan | 254 | 356 | DIRECTORY 356, EOD-UTHARSIKA-001 — staff_name "SATHIYASIVAM YATHUSHAN" |

**VERDICT: PARTIAL.** All five map, but `confirmed_by` is **NULL on every row** in both `sub_team_member` and `ph_holder_staff_map`. Two mappings are not exact (122 by near-name, 356 by directory lookup). No human has signed off the bridge. Required before acceptance.

> **Warning for implementers — three id spaces.** `staff.users.id` (PH, e.g. 74), `employee_management.staff.id` (EOD, e.g. 85), and `ph_portfolio_item.ph_staff_id` — which uses the **EOD** space despite its name. An earlier draft of this analysis queried `ph_portfolio_item` with PH ids and got zero rows; the correct ids are the EOD ids.

---

## Section 3 — Objectives 2 & 3: task inventory, new work vs backlog

Source: `staging_ai.person_board_post`, Asia/Colombo day boundaries, as of 15:29 SL.

| Staff | Name | New today | Backlog open | Open total | Overdue | Closed today | Total ever |
|---|---|---|---|---|---|---|---|
| 85 | Arudchelvi | 2 | 35 | 37 | 17 | 2 | 177 |
| 122 | Abinayaa | 3 | 22 | 25 | 19 | 2 | 94 |
| 136 | Utharsika | 9 | 41 | 50 | 25 | 9 | 150 |
| 325 | Jathisha | 3 | 8 | 10 | 5 | 3 | 455 |
| 356 | Yathushan | 16 | 4 | 20 | 1 | 1 | 26 |
| **TOTAL** | | **33** | **110** | **142** | **67** | **17** | **902** |

"Open total" counts every priority. Counting only `TASK`/`URGENT` and excluding `EOD-MISS` — the filter `fn_eod_list_check` itself uses — gives **25 / 21 / 39 / 6 / 16**, which reconciles **exactly** with `person_eod_daily.items` for 2026-11-04. Both figures are correct for their definition; quote the second when comparing against EOD outputs. **VERDICT: PASS**

---

## Section 4 — Objective 4: staff completion vs administrative / system closure

All **17** tasks closed today for this team were closed by the system or by administration. **None was a staff completion.**

| Closure reason | Count |
|---|---|
| SUPERSEDED (replaced by a later check) | 9 |
| CLOSED: member task was already closed | 5 |
| CORRECTED: on leave that day | 2 |
| QUALITY_HOLD (MD-067) | 1 |
| **Staff completion with proof** | **0** |
| **Staff completion without proof** | **0** |

Staff-side activity today (`staging_ai.person_board_event`): **10 events, all `action = PROGRESS`**, on distinct items, **all logged by staff 136 (Utharsika)**, between 08:04:02 and 10:08:02. Staff 85, 122, 325 and 356 logged nothing. `person_eod_daily.done_with_proof = 0` for all five, today and yesterday.

**VERDICT: PASS** on the separation logic; the data itself shows **zero evidenced staff completions**. Any score that counts `closed_at` as achievement would credit this team with 17 completions it did not perform. **Do not use `closed_at` as a completion signal.**

---

## Section 5 — Objective 5: Narthanan Listing Tool

Searched `order_management_copy`, `ledsone` and `ph_dashboard` for tables, views, materialised views, foreign tables, columns and functions matching `narthan | listing_tool | before_after`. **Result: 0 objects in all three databases.**

**VERDICT: NOT FOUND in PostgreSQL.** This is not the same as "does not exist" — the tool may be a web application with its own store. It cannot be inspected from the authorised read-only access granted, and no interface, endpoint or credential was supplied.

**Consequence:** listing-optimization actions **cannot** currently be verified by SKU, listing ID, timestamp, before/after change and evidence, because no record carrying those five fields together exists in any reachable database.

The nearest available surface is `staging_ai.ph_portfolio_item`, and it is **not a substitute**:

- Build 2026-11-04: 2,605 items, 20 PH people, 172 marked `acted`, **0 carrying an evidence link**
- Team rows today: 85 Arudchelvi 121 items / 16 acted · 122 Abinayaa 45 / 7 · 325 Jathisha 50 / 2 · 136 Utharsika 9 / 2 · **356 Yathushan ABSENT — no portfolio row at all**
- `acted_how` holds system-inferred outcomes such as *"now live on B&Q"* or *"sold since 2026-10-21"*
- It records **no actor, no action timestamp, no before value, no after value, no evidence URL**

`acted` is an inference drawn from a catalogue state change. It is **not attribution to an employee**.

---

## Section 6 — Objective 6: Ramakrishnan CA Tool

Searched all three databases for `ramakrish | ca_tool | ca_score | ca_verdict | correction_qual`. **Result: 0 objects in all three databases.**

**VERDICT: NOT FOUND in PostgreSQL.** No correction-quality verdict store exists, so verdicts cannot be matched to a listing or to an employee. The join chain required (verdict → listing id → SKU → employee → task) has no table to start from.

Related: `staging_ai.completion_review` holds **2,930 rows** and its `human_verdict` column is **NULL on every one**. There is no human quality verdict anywhere in the system today.

---

## Section 7 — Objective 7: sample end-to-end validation

**Representative task: BP-58679**

| Field | Value |
|---|---|
| Owner | staff 85, Arudchelvi |
| Created | 2026-11-04 06:14:02 SL, priority URGENT, due 2026-11-04, objective OBJ-2 |
| source_ref | `PH-STOP:2026-11-04:STOCK_HIDDEN:85` |
| Task | "3 listings have stock in the warehouse but show 0 — one quantity update fixes all" |
| Line 1 | eBay \| **314230495895** \| **PCBI300TP** \| 35 in the warehouse |
| Status | still open, **0 board events** — Arudchelvi has not logged anything |
| Approval | mirrored to the lead as BP-58680 (`LEADREV:58679`); lead logged PROGRESS at 10:08:02 |

Attempted verification against `ledsone.listings.ebay_listings`:

**Finding A — the task's identifiers do not agree with the catalogue.**
eBay item `314230495895` is a multi-variation listing with **11 variations**: `PCBI75TP`, `PCBI100TP`, `PCBI200TP`, `PCBI300TP2PK`, `PCBI500TP`, `PCBI600TP`, `PCBI25TP2PK`, `PCBIHN` and others. **`PCBI300TP` is not one of them.** SKU `PCBI300TP` actually sits on items `266188028966` (qty 31) and `266279896298` (qty 20). The employee is being told to fix a SKU on a listing that does not carry it.

**Finding B — `updated_at` cannot evidence an employee edit.**
168,720 listing rows carry an `updated_at` of today across only **1,753 distinct timestamps** — roughly 96 rows per stamp. This is a bulk feed sync stamp, not a per-edit stamp. Every variation of item `314230495895` shares the identical stamp `2026-11-04 09:00:57`.

**Finding C — there is no before/after anywhere.**
**Zero** listing history, snapshot, change, audit or version tables exist in `ledsone`. The catalogue holds current state only. A prior value cannot be recovered.

**Finding D — evidence links are effectively absent.**
Of 159 open-or-closed-today posts for the five, 22 mention an ASIN, 14 mention an eBay item number, and **only 2 carry any link at all**.

**VERDICT: NOT VERIFIED — end-to-end validation is not achievable with the present data model.** Of the five fields the brief requires, SKU and listing ID are present but mutually inconsistent; timestamp is a feed artefact; before/after does not exist; evidence is absent. **This is a build gap, not a staff failure.**

---

## Section 8 — Objective 8: employee-wise EOD report, 04 November 2026

**ARUDCHELVI (85)** — Open 25 (EOD basis) / 37 all priorities. Overdue 17. New today 2. Closed today 2, both system (1 SUPERSEDED, 1 CORRECTED "on leave that day"). Board events today: 0. Portfolio 121 items, 16 acted, 0 with evidence. `done_with_proof` 0.
*EOD status: no self-reported update. Completion **NOT VERIFIED**.*

**ABINAYAA (122)** — Open 21 / 25. Overdue 19. New today 3. Closed today 2, both system. Board events today: 0. Portfolio 45 items, 7 acted, 0 with evidence. `done_with_proof` 0.
*EOD status: no self-reported update. Completion **NOT VERIFIED**. Note: 19 of 21 open tasks overdue — highest ratio on the team.*

**UTHARSIKA (136) — team lead** — Open 39 / 50. Overdue 25. New today 9. Closed today 9, all system (5 "member task already closed", 4 SUPERSEDED). Board events today: **10 PROGRESS, 08:04–10:08 — the only member of the team who logged anything.** Portfolio 9 items, 2 acted, 0 with evidence. `done_with_proof` 0.
*EOD status: active on the sheet; no completion with proof. Completion **NOT VERIFIED**.*

**JATHISHA (325)** — Open 6 / 10. Overdue 5. New today 3. Closed today 3, all system (2 SUPERSEDED, 1 QUALITY_HOLD MD-067 for Q3 copy-paste). Board events today: 0. Portfolio 50 items, 2 acted, 0 with evidence. `done_with_proof` 0.
*EOD status: no self-reported update. Completion **NOT VERIFIED**. Note: 455 tasks ever — the largest history on the team, now down to 6 open.*

**YATHUSHAN (356)** — Open 16 / 20. Overdue 1. **New today 16 — the entire open load was created today.** Closed today 1 (SUPERSEDED). Board events today: 0; **none on any date**. Portfolio: **no row at all** in today's build. `done_with_proof` 0.
*EOD status: no self-reported update, ever. Completion **NOT VERIFIED**. Note: has no portfolio, so he cannot be measured on listing actions by any existing mechanism.*

**TEAM TOTAL:** 33 new today · 142 open · 67 overdue · 17 closed today (**17 system / 0 staff**) · 10 staff events (all by the lead) · **0 completions with proof** · **0 evidence links**.

---

## Section 9 — Objective 9: scoring

The only implemented 0–100 mark is `staging_ai.v_mywork_day_score`. Today it returns exactly **19 rows for 19 people** — the "automation 19" on the MYWORK ladder, which includes Apirame (312).

`fn_eod_ladder_owner` returns **GENERAL** for all five Utharsika Team members and **MYWORK** for 312. The GENERAL ladder is scored by `fn_eod_score_report` via `EOD_SCORE_1540`, which has **never executed** and whose output table `eod_score_send_log` is empty on every date.

**VERDICT: NOT VERIFIED.** No management-approved score exists for any of the five. In line with objective 9, all five scores are left as NOT VERIFIED. Do not substitute task counts, closure counts or portfolio `acted` counts for a score — none is an approved rule, and all three would be wrong here for the reasons in sections 4, 5 and 7.

---

## Section 10 — Test register

| # | Test | Verdict |
|---|---|---|
| T01 | Roster matches 136 + 85, 122, 325, 356 | **PASS** |
| T02 | Identity bridge resolves all five | **PASS** |
| T03 | Identity bridge is human-confirmed | **FAIL** — `confirmed_by` NULL on all |
| T04 | Task inventory retrievable per employee | **PASS** |
| T05 | New-today separable from backlog | **PASS** |
| T06 | Inventory reconciles with `person_eod_daily` | **PASS** — 25/21/39/6/16 |
| T07 | Staff completion separable from system closure | **PASS** |
| T08 | Any staff completion recorded today | **FAIL** — 0 of 17; all system |
| T09 | Narthanan Listing Tool inspectable | **NOT VERIFIED** — 0 objects |
| T10 | Ramakrishnan CA Tool inspectable | **NOT VERIFIED** — 0 objects |
| T11 | Listing action attributable to an employee | **FAIL** — no actor field anywhere |
| T12 | Before/after recoverable for a listing | **FAIL** — no history table |
| T13 | Listing edit timestamp attributable | **FAIL** — bulk feed stamp |
| T14 | Task identifiers agree with the catalogue | **FAIL** — BP-58679 SKU/item mismatch |
| T15 | Evidence link present on tasks | **FAIL** — 2 of 159 |
| T16 | Human quality verdict available | **FAIL** — `human_verdict` NULL, 2,930 rows |
| T17 | `fn_job_leave_mirror` exists and runs | **PASS** — 18/18 OK |
| T18 | `fn_eod_list_check` exists and runs | **PASS** — 10/10 OK, run_id 26146 |
| T19 | `fn_eod_subteam_check` exists | **PASS** |
| T20 | `fn_eod_subteam_check` has ever run | **FAIL** — 0 rows, any date |
| T21 | Afternoon jobs enabled | **PASS** |
| T22 | Afternoon jobs executed | **NOT VERIFIED** — windows not reached |
| T23 | Approved score available for the five | **NOT VERIFIED** — GENERAL ladder unscored |
| T24 | v1.0 workflow plan available for comparison | **NOT VERIFIED** — artifact 404 |

**Totals: PASS 10 · FAIL 9 · NOT VERIFIED 5**

---

## Section 11 — Implementation runbook (read-only reproduction)

Connection: `order_management_copy`, read-only role, `transaction_read_only = on`, `statement_timeout` 60s. Credentials are read from the operator's local credential file inside the script and are never printed. Day boundaries always `(ts AT TIME ZONE 'Asia/Colombo')::date`.

| Step | Query |
|---|---|
| R1 Roster | `SELECT * FROM staging_ai.sub_team_lead;` and `SELECT staff_id, sub_team, lead_staff_id, confirmed_by FROM staging_ai.sub_team_member WHERE lead_staff_id = 136;` |
| R2 Identity | `SELECT * FROM staging_ai.ph_holder_staff_map WHERE staff_id IN (136,85,122,325,356);` |
| R3 Inventory | `staging_ai.person_board_post` filtered on `staff_id`, split by created-date vs earlier, `closed_at IS NULL` for open, `due_on < today` for overdue |
| R4 EOD basis | add `priority IN ('TASK','URGENT') AND source_ref NOT LIKE 'EOD-MISS:%'` to reconcile with `person_eod_daily` |
| R5 Closure split | `close_note` of rows closed today — classify SUPERSEDED / CLOSED / CORRECTED / QUALITY_HOLD as system |
| R6 Staff action | `staging_ai.person_board_event`, `item_id = 'BP-' || post_id::text`, column `action` |
| R7 Job proof | `job_registry` (enabled, `last_run_at`) joined to `job_run_log` (status). A job is EXECUTED only with a `job_run_log` row **and** output in its target table |
| R8 List checks | `staging_ai.eod_bot_audit_result WHERE scope = 'LIST:136'` |
| R9 Ladder | `SELECT staging_ai.fn_eod_ladder_owner(<staff_id>);` |
| R10 Listings | `ledsone.listings.ebay_listings` by `item_id` or `sku`. Treat `updated_at` as a feed stamp, never an edit time |

---

## Section 12 — Outstanding issues before pilot acceptance

### Blockers — acceptance is not possible until resolved

| # | Issue | Owner |
|---|---|---|
| B1 | Narthanan Listing Tool: no interface, endpoint, schema or credential supplied. Objective 5 cannot be met. | Suman (access) |
| B2 | Ramakrishnan CA Tool: same. Objective 6 cannot be met. | Suman (access) |
| B3 | No listing change-history store exists, so before/after can never be evidenced. Build item, not access. | Grok / Claude Code, on authorisation |
| B4 | No employee attribution on any listing action. `ph_portfolio_item.acted` is inference only. | Grok / Claude Code, on authorisation |
| B5 | v1.0 workflow plan unavailable — artifact `RXWZP3oWNA5AhAezU6F6H1` returns HTTP 404. | Build owner |

### Data defects — fix before the pilot is judged on these numbers

| # | Defect |
|---|---|
| D1 | BP-58679 instructs a quantity fix for SKU `PCBI300TP` on eBay item `314230495895`, which does not carry that SKU. Review the PH-STOP generator's SKU-to-item resolution across all such tasks. |
| D2 | `fn_eod_list_check` runs `DELETE` on the day's rows before `INSERT`, so the 07:44 morning verdicts were overwritten by the 10:45 re-run. The morning verdict survives only in `job_run_log`. |
| D3 | `confirmed_by` is NULL on every row of `sub_team_member` and `ph_holder_staff_map`. |
| D4 | Yathushan (356) has no portfolio row, so he is invisible to portfolio-based measurement. |

### Process issues

| # | Issue |
|---|---|
| P1 | Four of the five members have **never logged a single update**. All 10 staff events today were entered by the lead. Until members use their own sheets, "open" cannot be distinguished from "no update recorded", and no EOD measure of the team is meaningful. |
| P2 | The 15:00 EOD deadline falls before the 15:14 / 15:40 / 16:10 job windows, so same-day proof of those jobs is impossible by the deadline. |
| P3 | No management-approved score exists for the GENERAL ladder because `EOD_SCORE_1540` has never run. All five scores remain NOT VERIFIED. |

### Recommended acceptance position

**Do not accept the pilot yet.** The EOD spine — roster, inventory, closure separation, list check, leave mirror — is sound and evidenced; **accept that part**. The listing-verification half (objectives 5, 6 and 7) is not merely unproven, it is **not yet buildable from existing data**. Recommend **partial acceptance of the EOD spine**, with objectives 5–7 moved to a separate build phase with its own acceptance criteria.
