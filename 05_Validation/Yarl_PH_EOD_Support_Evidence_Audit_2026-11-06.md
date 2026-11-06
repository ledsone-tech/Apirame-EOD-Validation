# Yarl PH EOD Validation — Support Evidence Audit

**Report:** `Yarl_PH_EOD_Support_Evidence_Audit_2026-11-06.md`
**Date:** 2026-11-06 · queries timestamped **14:46 SL** (Asia/Colombo)
**Project:** Yarl PH EOD Validation System · Pilot team: Utharsika (staff 136)
**QA validator:** Apirame (staff 312) — **READ-ONLY INVESTIGATION, no development**
**Database:** `order_management_copy` (PostgreSQL 18.6), reached read-only via the approved MCP route
**Session role:** `mcp_dbhub` (see §3 — this is *not* `apirame_ro`, and that distinction matters)
**Sanitised:** no credentials, DSNs, host addresses, feed keys or private Sheet URLs appear below

> **Method rule applied throughout:** nothing is marked VERIFIED because a notice,
> a handover document or an EOD Bot message asserts it. Every VERIFIED line below
> was re-executed live during this session. Where a claim could only be read and
> not executed, it is marked DOCUMENTED ONLY.

---

## 1. Files and folders inspected

All four named resources were located and inspected in place. No file was moved,
renamed, modified or executed.

| # | Resource | Full path | Type | Last modified | What it actually is |
|---|---|---|---|---|---|
| 1 | `skills_minimal_pack 2 (2) 2` | `C:\Users\LED 222\Downloads\skills_minimal_pack 2 (2) 2\skills\` | 18 × `.md` + 1 `.zip` | 2026-06-08 / 06-12 | Commercial-warehouse table/SQL reference pack |
| 2 | `skills` | `C:\Users\LED 222\Downloads\skills\` | 18 × `.md` | 2026-06-08 / 06-12 | **Byte-identical file set to #1** |
| 3 | `ledsone_postgresql_data_structure (1)` | `C:\Users\LED 222\Downloads\ledsone_postgresql_data_structure.xlsx` (+ `(1)`, `(2)` copies; also `Documents\`) | `.xlsx`, 3 sheets | — | `ledsone` warehouse data dictionary, 127 data rows, 17 subjects |
| 4 | `Yarl_PH_EOD_Validation` | `C:\Users\LED 222\Yarl_PH_EOD_Validation\` | Git repo, 11 phase folders + `automation/` | 2026-11-05 / 11-06 | **The only resource that documents the EOD evidence layer** |

### 1.1 Resources #1 and #2 — not EOD material

Contents: `SKILL_single_table.md`, `SKILL_multi_table.md`, `SKILL_ppc_stock_lookup.md`,
and `TABLE_*.md` for `ppc`, `order_transaction`, `traffic_data`, `inv_final_stock`,
`expense_amz_ebay_shopify`, `amazon_returns`, `ebay_returns`, `amz_msg`, `ebay_msg`,
`shopify_msg`, `msg_tag`, `message_app_logs`, `phrases`, `ph_segment`, `gate_Evalution`.

A recursive case-insensitive search of both directories for
`staging_ai`, `person_board`, `eod`, `day.mark`, `mywork`, `person_eod` returned
**zero matching files**.

**Verdict: these packs contain no EOD evidence-table documentation and no EOD SQL.**
They are commercial/PPC/returns/messaging references. They cannot support any
BP-94116 claim.

### 1.2 Resource #3 — documents a different database

Sheets: `Data Structure` (127 data rows), `Overview`, `Notes`. Subjects include
Sales/Orders (15), Product Listings (16), Advertising–Google (21), Suppliers &
Purchasing (15), HR/Staff (10), Staff Portfolios (3).

A full-text scan of the sheet XML for `staging_ai` and `staff_record` returned
**false for both**. Its nearest people-related objects are
`employee_management.staff` (311 rows), `employee_management.attendance`,
`employee_management.team`, `staff.ph_category_products`, `staff.users` — all in
the `ledsone` / `order_management` warehouse, which are **different objects** from
the `staging_ai` / `staff_record` EOD evidence layer.

**Verdict: resource #3 does not document any EOD evidence table.**

### 1.3 Resource #4 — the real support material

Relevant files read in full this session:

| Path | Purpose |
|---|---|
| `09_Documentation/POSTGRES_TASK_AND_UPDATE_DATA_CONTRACT.md` | Assignment + 3-layer update contract; identity bridge; limitations |
| `09_Documentation/TOOL_INTEGRATION_CONTRACTS.md` | Per-tool contracts 3A–3D with status classifications |
| `07_Evidence/2026-11-06_proof/BP-94116_notice_closure_assessment.md` | Prior same-day assessment of the BP-94116 claims |
| `05_Validation/2026-11-06_daymark_path_validation.json` | BP-63089 day-mark path result (verdict PASS) |
| `06_QA/verify_daymark_path.py` | The verifier behind that JSON — **its method is the subject of finding F-3** |
| `11_Closure/BLOCKERS.md` | Blocker register incl. B-12 (`apirame_ro` credential) |
| `10_Capability/CAPABILITY_NOTES.md`, `02_Discovery/*`, `06_QA/collect_proof_pack.py` | Supporting |

Note: `04_Build/webapp/node_modules` is large enough to stall a naive recursive
listing; it was excluded. `.secrets/` exists and was **not** opened.

---

## 2. Exact PostgreSQL evidence table inventory

### 2.1 Where "11" comes from

The figure is **not** from a privilege sweep. It is the explicit list in notice
**BP-75540** ("CLONE GUIDE (5 Nov Mani): copy these 11 evidence tables into YOUR own
database"), read in full from `staging_ai.person_board_post.detail`. Its header reads
*"SELECT LIVE (proof has_table_privilege=true, write=false) — clone these"*.

All eleven were re-verified live in this session. Row counts are live as at 14:46 SL.

| # | Schema.object | Kind | `apirame_ro` SELECT | Write (I/U/D) | Rows | Pilot rows | EOD validation purpose |
|---|---|---|---|---|---|---|---|
| 1 | `staging_ai.person_eod_daily` | table | ✅ | ❌ ❌ ❌ | 771 | 44 | **The Day-Mark record** — items, updated, done_with_proof, score, basis, sent_code |
| 2 | `staging_ai.mywork_sheet_day` | table | ✅ | ❌ ❌ ❌ | 327 | 15 | Did the member's sheet read OK that day |
| 3 | `staging_ai.mywork_sheet_state` | table | ✅ | ❌ ❌ ❌ | 109 | 5 | Registered sheet id, read state, key validity |
| 4 | `staging_ai.eod_task_alignment_daily` | table | ✅ | ❌ ❌ ❌ | 491 | 29 | Allocated / with-proof / progressed / blocked / not-updated counters |
| 5 | `staging_ai.capability_system` | table | ✅ | ❌ ❌ ❌ | 7 | n/a | System capability register (see §5) |
| 6 | `staging_ai.listing_fix_pack` | table | ✅ | ❌ ❌ ❌ | 29 | n/a | Listing correction packs |
| 7 | `staging_ai.listing_fix_action` | table | ✅ | ❌ ❌ ❌ | 69 | n/a | Per-action correction evidence |
| 8 | `staging_ai.listing_publish_result` | table | ✅ | ❌ ❌ ❌ | **0** | n/a | Listing publication results — **EMPTY** |
| 9 | `staging_ai.staff_eod` | table | ✅ | ❌ ❌ ❌ | 1156 | 50 | Per-staff EOD rows |
| 10 | `staging_ai.ph_action_lifecycle_v1` | table | ✅ | ❌ ❌ ❌ | **0** | n/a | Employee action lifecycle — **EMPTY** |
| 11 | `staging_ai.ph_action_evidence_v1` | table | ✅ | ❌ ❌ ❌ | **0** | n/a | Employee action evidence — **EMPTY** |

**11/11 exist, 11/11 are SELECT-able by `apirame_ro`, 0/11 carry any write privilege.**

> **Finding F-1 — three of the eleven are empty shells.** `listing_publish_result`,
> `ph_action_lifecycle_v1` and `ph_action_evidence_v1` have **0 rows**. They are
> real, granted objects, so "the tables exist" is true; but they carry no evidence,
> so the listing-publication and employee-action/audit legs of the EOD model have
> **no data at all**. A clone of these three would copy an empty table.

### 2.2 The seven "optional" objects in BP-75540 — also verified

`person_board_post` ✅, `sub_team_member` ✅, `staff_record.v_person_eod_day` ✅,
`eod_deadline_result` ✅, `eod_bot_audit_result` ✅ (344 rows),
`eod_day_mark_send_log` ✅ **but 0 rows** (see F-4), `job_registry` ✅.
All SELECT-only; no write privilege on any.

### 2.3 Naming trap confirmed

`staging_ai.v_person_eod_day` **does not exist** (`to_regclass` → NULL). The view is
`staff_record.v_person_eod_day`. The project documentation already flags this; it is
re-confirmed here.

### 2.4 The live privilege record is 36 objects, not 11

Enumerated from live ACLs (`aclexplode(pg_class.relacl)`) rather than from any list:
`apirame_ro` holds **direct SELECT on 36 objects** — 23 in `staging_ai`, 13 in
`staff_record`. Beyond the 18 above, these include `engine_config`,
`engine_handover_log`, `eod_bot_check_catalog`, `exception_queue`,
`leader_feedback_verification`, and the `staff_record` person/assessment/ability set
(`person`, `person_week`, `person_note`, `person_responsibility`, `ability_week`,
`assessment_week`, `assessment_challenge`, `rework_mark`, `team_movement`, `v_person`,
`v_ability`, `v_person_value_trend`).

So the task brief's instruction not to assume 11 is the complete set is correct:
**11 is the clone list, 36 is the grant set.**

---

## 3. Read-only permission verification

**Role facts, live:** `rolname = apirame_ro`, `rolcanlogin = true`, `rolsuper = false`,
`rolcreatedb = false`, `rolcreaterole = false`, `rolbypassrls = false`,
`rolreplication = false`.

**Role memberships:** the query against `pg_auth_members` returned **zero rows** —
`apirame_ro` inherits nothing from any group role. Its privileges are exactly the 36
direct grants, nothing more.

**Write check:** `has_table_privilege(..., 'INSERT'/'UPDATE'/'DELETE')` returned
**false on every object tested**, including all 11 and all 7 optional.
**No unauthorized write permission exists.** ✅

### 3.1 Two limits on this verification that must be stated

> **Finding F-2 — nobody has yet connected *as* `apirame_ro`.**
> This audit verified the *grants* by reading the catalogue as `mcp_dbhub`. The prior
> day-mark validation ran as role `postgres` (`db_role_used: "postgres"` in
> `2026-11-06_daymark_path_validation.json`). Blocker **B-12** records that the
> `apirame_ro` password has not been handed over (it is held on the WA box, owner
> WA/Rajiv). So:
> - "`apirame_ro` has SELECT and no write" → **VERIFIED**
> - "Apirame can log in as `apirame_ro` and run these queries" → **BLOCKED — ACCESS**, untested
>
> BP-75540's HOW step 1 is literally *"Connect as `apirame_ro` to Main PG
> order_management_copy"*. That step has never been executed by anyone.

> **Finding F-3 — the grant set is incomplete for the job it was issued for.**
> Four objects that independent employee-update verification actually needs are
> **not granted** to `apirame_ro` (all confirmed `SELECT = false`, and no group role
> to inherit from):
>
> | Object | Why it is needed | `apirame_ro` |
> |---|---|---|
> | `staging_ai.person_board_event` | **The only queryable home of sheet columns A / J / K** — status, note, proof. Without it the "updated task count" and "completed-with-proof" counts cannot be rebuilt from source. | ❌ |
> | `staging_ai.v_mywork_day_record` | The structured EOD problem-card submission | ❌ |
> | `staging_ai.ph_holder_staff_map` | **The identity bridge** `ph_staff_user_id → staff_id`. The data contract warns never to join on a bare number (`ph_employee_id` 114 = Yathushan, `staff_id` 114 = a different team's lead). | ❌ |
> | `staging_ai.ph_sheet_link` | The authoritative registry of each member's sheet id | ❌ |
>
> Also ungranted and relevant: `person_sheet_position` (see F-5),
> `mywork_sheet_sync_run`, `eod_sheet_escalation_log`, `mywork_sheet_fault`,
> `v_task_not_on_one_sheet`, `v_task_sheet_rule_breach`, `eod_roster_exclusion`,
> and the three mapping tables in §5.2.
>
> **Consequence:** an Apirame re-run restricted to the 11 cloned tables can verify
> the bot's *own aggregates* against each other, but **cannot independently
> re-derive them from the employee-update source**. It is a consistency check, not
> an independent audit.

---

## 4. Employee Day-Mark verification

### 4.1 All nine required fields exist and map to real columns

| # | Required field | Column(s) | Status |
|---|---|---|---|
| 1 | Employee identity | `person_eod_daily.staff_id`, `.name` | ✅ |
| 2 | Work date | `.day_sl` (date) | ✅ |
| 3 | Assigned / countable task count | `.items`; `eod_task_alignment_daily.tasks_allocated` | ✅ |
| 4 | Updated task count | `.updated`; `v_person_eod_day.board_updated` | ✅ |
| 5 | Completed-with-proof count | `.done_with_proof`; `alignment.completed_with_proof` | ✅ |
| 6 | Day-Mark status | `eod_deadline_result.status`; `v_person_eod_day.eod_status` | ✅ |
| 7 | Score | `.score` (numeric); `v_person_eod_day.board_day_score` | ✅ |
| 8 | Notice reference | `.sent_code` (`SHEET-<post_id>`); `eod_deadline_result.sheet_post_id` | ✅ |
| 9 | Generation / update timestamps | `alignment.snapshot_at`, `eod_deadline_result.checked_at` / `lead_told_at` | ⚠️ **partial** |

> ⚠️ **`person_eod_daily` has no timestamp column at all** (11 columns, none temporal
> beyond `day_sl`). The Day-Mark record itself cannot be dated to an instant; the
> generation time has to be borrowed from `alignment.snapshot_at` or
> `eod_deadline_result.checked_at`. Field 9 is therefore satisfied only indirectly.

### 4.2 Live records for the five pilot staff

`person_eod_daily` holds rows for **all five members on 2026-11-04, 11-05 and 11-06** —
15 rows, no gaps. Day-Mark evidence **exists**. ✅

| staff_id | Name in DB | 11-04 items/upd/proof · score | 11-05 | 11-06 | 11-06 notice |
|---|---|---|---|---|---|
| 136 | Utharsika | 39 / 7 / 0 · **0.6** | 40 / 0 / 0 · 0.0 | 42 / 0 / 0 · 0.0 | `SHEET-93897` |
| 122 | Abinayaa | 21 / 0 / 0 · 0.0 | 21 / 0 / 0 · 0.0 | 21 / 0 / 0 · 0.0 | `SHEET-93898` |
| 85 | Arudchelvi | 25 / 0 / 0 · 0.0 | 25 / 0 / 0 · 0.0 | 26 / 0 / 0 · 0.0 | `SHEET-93899` |
| 325 | Jathisha | 6 / 0 / 0 · 0.0 | 7 / 0 / 0 · 0.0 | 6 / 0 / 0 · 0.0 | `SHEET-93900` |
| 356 | SATHIYASIVAM YATHUSHAN | 16 / 0 / 0 · 0.0 | 16 / 0 / 0 · 0.0 | 16 / 0 / 0 · 0.0 | `SHEET-93901` |

Team notice for 11-06: `BP-93902`, "team avg 0.0/10 (5 members)".
`eod_deadline_result` for today returns `status = MISSING` for all five.

**Identity note:** staff 356 is `SATHIYASIVAM YATHUSHAN` in the database, not
"Yathushan". Use the DB spelling when writing marks.

### 4.3 Sheet → Database leg: VERIFIED

`mywork_sheet_state` at 14:35–14:40 SL today: all five sheets
`read_state = OK`, `last_read_status = "OK UPDATE@A REF@C"`, `key_ok = true`,
`down_since = NULL`. `mywork_sheet_day` for 2026-11-06: `had_ok_read = true`,
`was_broken = false` for all five, first OK read 05:55–06:00 SL. ✅

### 4.4 Day-Mark Notice → Employee Sheet leg: the method gap, and the fix

> **Finding F-4 — the prior PASS does not prove the notice reached the Sheet.**
> `06_QA/verify_daymark_path.py` builds its two sheet-side checks like this:
> - `checks["notice_row_on_member_sheet"] = mk is not None` — i.e. **a
>   `person_board_post` row exists in Postgres**. It is not a Sheet read.
> - `"sheet_displayed_result": (mk or {}).get("text")` — the **database** `text`
>   column, relabelled as what the sheet displays.
> - `checks["sheet_readable"] = read_state == 'OK' and key_ok` — this is the
>   **inbound** feed reading the sheet; it says nothing about anything being
>   **written** to it.
>
> So the BP-63089 `PASS` establishes *Sheet → DB → notice row in Postgres*. On its
> own evidence it does **not** establish *notice rendered in the employee's Google
> Sheet*. The verdict is sound for the path it measured; the label overstates it.

> **Finding F-5 — the render evidence does exist, and it confirms delivery.**
> `staging_ai.person_sheet_position (staff_id, week_start, item_id, pos,
> first_shown_at)` — 3,263 rows — records the row position at which each item was
> shown on a member's sheet. Tested against all eleven day-mark notices:
>
> | Day | Notice | staff | Rendered | Row pos | `first_shown_at` (SL) |
> |---|---|---|---|---|---|
> | 11-05 | BP-72630 | 136 | ✅ | 77 | 14:28:25.42 |
> | 11-05 | BP-72631 | 122 | ✅ | 33 | 14:28:25.69 |
> | 11-05 | BP-72632 | 85 | ✅ | 45 | 14:28:25.85 |
> | 11-05 | BP-72633 | 325 | ✅ | 19 | 14:28:25.81 |
> | 11-05 | BP-72634 | 356 | ✅ | 23 | 14:28:26.37 |
> | 11-06 | BP-93897 | 136 | ✅ | 84 | 11:51:57.22 |
> | 11-06 | BP-93898 | 122 | ✅ | 35 | 11:51:57.22 |
> | 11-06 | BP-93899 | 85 | ✅ | 48 | 11:51:57.22 |
> | 11-06 | BP-93900 | 325 | ✅ | 21 | **11:41:01.95** |
> | 11-06 | BP-93901 | 356 | ✅ | 24 | 11:51:57.22 |
> | 11-06 | BP-93902 (team) | 136 | ✅ | 85 | 11:51:57.22 |
>
> **11/11 rendered.** The full path *Sheet → DB → Day-Mark Notice → Employee Sheet*
> **is** independently verifiable from Postgres — just not by the objects the clone
> list names. `person_sheet_position` is **not in BP-75540's 11, not in its optional
> 7, and not granted to `apirame_ro`.**
>
> Two caveats: (a) BP-93900's `first_shown_at` of **11:41:01** *precedes* its
> `created_at` of **11:51:51**, so this column is a sync-run instant rather than a
> true per-item first-shown time — usable as presence proof, not as timing proof.
> (b) This is still the writer's own record, not a Google Sheets API read-back.
> Reading the five Sheets directly remains the only way to close that last inch,
> and the pilot sheet ids are held in `mywork_sheet_state` / BP-75540.

> **Finding F-6 — "Day-mark DMs CLOSED" means the DM sender never ran.**
> `staging_ai.eod_day_mark_send_log` holds **0 rows globally** — not merely none for
> the pilot team. `job_registry` explains it: `EOD_DAY_MARK_1510` is
> `enabled = true` but `last_run_at = NULL`, `last_status = PERMIT_CLOSED`. It has
> never executed. `EOD_SCORE_1540` is likewise `PERMIT_CLOSED`.
> This is consistent with BP-94116's "Day-mark DMs CLOSED" and with BP-63089's
> corrected scope, which states a CLOSED Discord permit is **not** a FAIL. Recorded
> as scope-excluded, not as a defect — but it does mean **there is no transport or
> delivery-receipt table backing any day-mark notice.** Delivery rests entirely on
> `person_board_post` + `person_sheet_position`.

### 4.5 An internal disagreement in the 2026-11-04 figures

> **Finding F-7 — `updated` for staff 136 on 2026-11-04 is 7 in two places and 6 in three.**
>
> | Source | Value |
> |---|---|
> | `person_eod_daily.updated` | **7** |
> | `v_person_eod_day.board_updated` | **7** |
> | `person_eod_daily.basis` (text) | "status PARTIAL; **6**/39 updated" |
> | `eod_deadline_result.updated` | **6** |
> | `eod_task_alignment_daily.progressed` | **6** |
>
> The score 0.6 is consistent with the documented weights (`w_upd 0.4`) under either
> reading, so the score is not obviously wrong — but the counter is not reconciled,
> and a Day-Mark that quotes "6 of 39" while its own `updated` column says 7 cannot
> be signed off as internally consistent. Day 11-04 only; 11-05 and 11-06 are 0
> everywhere and agree.

### 4.6 Supporting context (already established by the project, re-confirmed)

The pilot team's near-zero `updated` figures are a genuine submission finding, not an
access artefact: all five sheets read OK, `v_mywork_day_record` holds 0 structured EOD
submissions for the team while 19 other staff submitted on 11-04, and the EOD-bot dry
run agrees. The sheets themselves were read row-level on 2026-11-05 and column A / K
were blank for all five.

`v_person_eod_day` adds two limits of its own: `eod_status = "NOT ASKED"` and
`board_eod_delivered = false` for all five on all three days, and `team` is **NULL for
four of the five** (only Utharsika carries "Sales team A") — so team-level aggregation
cannot be driven off that view for this pilot.

---

## 5. Task-to-tool mapping findings

### 5.1 BP-94116 asserts it; BP-94116 does not contain it

BP-94116's full `detail`, read from the database, is four lines. The operative one is:

> `Task-to-tool + RO queries live. Scores already on pilots BP-93897..93901; team BP-93902; Rajiv BP-93903. Day-mark DMs CLOSED.`

It carries **no mapping inline and links none**. BP-75540, the notice it defers to,
is a clone guide — a table list and a procedure, with no task-type dimension.
BP-72419 is validation instructions. **No approved or draft task-to-tool mapping
document was found in any notice, in any of the four resources, or anywhere in the
project repository.**

Classification against the brief's options: **not a complete approved mapping, not a
draft mapping — a database capability list plus a set of SQL examples.**

### 5.2 What does exist, and why it still falls short

**(a) `staging_ai.capability_system` — 7 rows, granted, system-level only.**
Columns: `system_id, name, owner_staff_id, owner_name, does, data_lives_in,
linked_to_main_pg, link_status, notes, co_owners, updated_at`.
**There is no task-type or task-id column.** It maps *systems to owners and link
states*, never *task types to systems*. Per the brief, it must not be treated as a
verified task-to-tool mapping, and it is not.

| `system_id` | Name | `link_status` |
|---|---|---|
| `MAIN_PG_ENGINE` | Main PG engine (Prime pipelines) | **LIVE** |
| `LOCAL_AI_WRITER` | Company local-AI listing writer | **LIVE** |
| `HELIUM10` | Helium10 | **LIVE** |
| `PH_DASHBOARD_ZSAR` | PH Dashboard ZSAR drafts | PARTIAL |
| `ERP_LISTINGS` | ERP listings data (ledsone) | PARTIAL: LOGIN_MISSING |
| `CA_DASHBOARD` | CA (Competitor Analysis) Dashboard | LINKING: SERVER_MISSING |
| `CONFIGURATOR` | Listing Management Tool (Product Configurator) | **NOT_LINKED: db SERVER_MISSING** |

**(b) `staging_ai.routine_task_catalog` — 178 rows, the nearest real mapping, not granted.**
Not named in any notice or project document. It has exactly the columns a mapping
needs: `task`, `platform`, `current_system`, `bot`, `bot_bundle`, `data_source_url`,
`how_to_url`, `owner_staff_id`, `lead_staff_id`, `team`, `classification`, `stage`.

It nonetheless cannot serve the pilot:

- `current_system` is populated on only **21 of 178** rows; `data_source_url` on 23.
- Of 178 rows across 29 teams, exactly **1** is owned by a pilot member (staff 85) —
  and on that row `platform` and `current_system` are both **NULL**.
- `apirame_ro` has **no SELECT** on it.

It is a catalogue of *routine automatable jobs*, not of the pilot team's day-to-day
board tasks. Sibling tables `task_objective_map` (30 rows) and `task_kind_rule`
(5 rows) are regex-to-objective and regex-to-kind rules — also ungranted, and neither
names a tool.

### 5.3 Mapping table, filled only where documented or confirmed

| Task Type | System / Tool | Employee attribution | Task/SKU mapping | Evidence source | Integration status |
|---|---|---|---|---|---|
| *(none documented)* | — | — | — | — | — |
| Listing create/edit + publish by API | Configurator (Narthanan) | `routine_task_catalog.owner_staff_id`, unpopulated for pilot | none to board tasks | `capability_system`; tool contract 3B | **NOT_LINKED: db SERVER_MISSING** |
| Competitor / keyword analysis | CA Dashboard (Ramakrishnan) | n/a | SKU × marketplace, job-level | `capability_system`; contract 3D | LINKING: SERVER_MISSING |
| Amazon draft generation | PH Dashboard ZSAR | `ph_allocation_employee.staffUserId` | `zsar_zsardraft` | `capability_system`; contract 3A | PARTIAL (DB via MCP; web app blocked) |
| Task assignment + results of record | Main PG engine | `person_board_post.staff_id` | `item_id = 'BP-'‖post_id` | `person_board_post` (live) | LIVE |

Every row above is a *system* contract. **The "Task Type" column cannot be
populated from any documented relationship** — that is the gap, and it is why the
table is otherwise empty.

### 5.4 Configurator / Vintage Interior audit integration — NOT_LINKED confirmed

Live: `capability_system.link_status = 'NOT_LINKED: db SERVER_MISSING'` for
`CONFIGURATOR`, with `linked_to_main_pg = 'Pending: read-only link to its own
database (task CFG-LINK-01)'`. The project's own tool contract 3B independently
records the change-history route `GET /api/ai-listing-pipeline/listing-queue/updates`
returning **403 `rbac.forbidden`**, and contract 3C records no actor/history route on
the Vintage Interior tool (blocker B-04 not cleared).

**Confirmed: the listing-tool audit integration remains NOT_LINKED.** ✅
Per BP-75540, BP-72419 and BP-63089 this is explicitly out of scope; no
Configurator or Vintage Interior investigation was performed in this audit.

---

## 6. Available SQL queries — all four executed

The only ready-made query set found is the four in **BP-63290** (`person_board_post.detail`).
All four were executed read-only this session at **14:46 SL**.

| # | Purpose | Tables | Perms needed | Executed | Result |
|---|---|---|---|---|---|
| 1 | Are the fixes live? | `to_regproc` on 3 functions | catalogue only | ✅ | **PASS** — all three resolve: `fn_job_leave_mirror`, `fn_eod_subteam_check`, `fn_eod_list_check` |
| 2 | Did EOD jobs run without failure today? | `staging_ai.job_run_log` | SELECT ✅ | ✅ | **PASS** — 23 runs today, every `status = OK`, every `error` empty |
| 3 | Team results today | `staging_ai.eod_deadline_result` | SELECT ✅ | ✅ | **RUNS; PROVISIONAL** — 5/5 rows, all `MISSING`, `lead_told_at = NULL`. Executed at 14:46, before the 15:05 deadline the notice specifies. Not a final figure. |
| 4 | Team checks | `staging_ai.eod_bot_audit_result` | SELECT ✅ | ✅ | **PARTIAL** — `LIST:136` returns 5 checks (L01 PASS, **L02 FAIL** 94, L03 PASS, **L04 FAIL** 2, **L05 FAIL** 9). `SUBTEAM:136` returns **0 rows** — `EOD_SUBTEAM_CHECK_1514` has not run yet today. |

Notes: BP-63290 states L02 / L04 / L05 are known unfinished-build gaps, *"do not
escalate"* — so those FAILs are expected, not new defects. Queries 3 and 4 are
timing-gated by design (the notice says run 3 after 15:05 and 4 after 15:20); both
are **incomplete until after 15:20 SL today**, which is why BP-63290 must stay open.

Additional executable query sets found in the repository, not in any notice:
`06_QA/collect_proof_pack.py` (the 10-check day-mark pack),
`06_QA/verify_daymark_path.py`, `verify_task_outcomes.py`, `verify_today_assigned.py`,
`verify_rowlevel_mywork.py`, `validate_overdue_tasks.py`.

**No ready-made SQL was found in resources #1, #2 or #3 for any EOD object.**

---

## 7. BP-94116 claim-versus-evidence matrix

| EOD Bot claim | Found in files? | Verified live? | Evidence location | Verdict |
|---|---|---|---|---|
| PostgreSQL evidence tables exist | Yes — BP-75540 names 11; project `POSTGRES_TASK_AND_UPDATE_DATA_CONTRACT.md` documents them | Yes — 11/11 exist; 36-object grant set enumerated from live ACLs | `pg_class`/`aclexplode`; §2 | **VERIFIED** (with F-1: 3 of the 11 hold 0 rows) |
| `apirame_ro` SELECT granted | Yes — BP-75540 header | Yes — SELECT true on 11/11 + 7/7 optional; INSERT/UPDATE/DELETE false everywhere; no group-role inheritance | `pg_roles`, `has_table_privilege`; §3 | **VERIFIED** for the grants · **BLOCKED — ACCESS** for actually connecting (F-2, blocker B-12) |
| Employee Day-Mark records exist | Yes | Yes — 15 rows, 5/5 members × 3 days; all 9 required fields map | `person_eod_daily`, `eod_deadline_result`, `v_person_eod_day`; §4.1–4.2 | **VERIFIED** (F-7: 11-04 `updated` 7 vs 6 unreconciled; no timestamp column on the Day-Mark record) |
| Sheet/DB reconciliation works | Yes — BP-63089 pack, verdict PASS | Inbound yes; outbound yes but only via an object nobody used | Sheet→DB: `mywork_sheet_state`/`_day` ✅ · render: `person_sheet_position` 11/11 ✅ | **PARTIALLY VERIFIED** — path proven end-to-end in this audit, but the prior PASS proved only DB-side presence (F-4), the proving object is ungranted (F-5), and no Google Sheets read-back was performed |
| Draft task-to-tool mapping exists | **No** — asserted by BP-94116, absent from it and from all four resources | No | BP-94116 `detail`; `capability_system` (system-level, no task column); `routine_task_catalog` (1 pilot row, NULLs, ungranted) | **NOT FOUND** |
| Ready SQL queries exist | Yes — four in BP-63290 | Yes — all four executed | §6 | **VERIFIED** for existence/executability · Q3 provisional, Q4 partial until 15:20 SL |
| Listing-tool audit is NOT_LINKED | Yes | Yes | `capability_system.link_status = 'NOT_LINKED: db SERVER_MISSING'`; 403 on the Configurator updates route | **VERIFIED** |

### 7.1 Discrepancies explained

1. **"11 evidence tables"** — a clone list from BP-75540, not a privilege sweep. The
   live grant set is 36. Both statements are true; the notice's framing invites the
   wrong inference.
2. **"apirame_ro SELECT granted" vs "nobody has used it"** — grants are real and
   correct; the credential is undelivered (B-12). Prior work ran as `postgres`, this
   audit as `mcp_dbhub`.
3. **"Task-to-tool + RO queries live"** — conflates two unequal halves. The RO
   queries are live and were executed. The task-to-tool half does not exist.
4. **"Sheet reconciliation PASS"** — the verifier's `notice_row_on_member_sheet` is a
   Postgres row-existence test and `sheet_displayed_result` is a DB column. The
   conclusion happens to hold (F-5 proves 11/11 rendered), but it was not proven by
   the evidence cited.
5. **Empty day-mark send log** — not a fault: `EOD_DAY_MARK_1510` is `PERMIT_CLOSED`
   and has never run, and the corrected BP-63089 scope excludes the Discord leg.
6. **Three empty evidence tables** — `listing_publish_result`,
   `ph_action_lifecycle_v1`, `ph_action_evidence_v1` are granted but hold no rows, so
   listing-publication and employee-action evidence is structurally present and
   substantively absent.
7. **BP-94126 closed on a false premise** — re-confirmed live at 14:46 SL:
   `person_board_post.post_id = 59559` still has **`closed_at = NULL`**, while
   BP-94126's `close_note` reads *"SUPERSEDED … BP-59559 already DONE PASS (Apirame
   QA)"* and BP-94126 is closed (`closed_at = 2026-11-06 12:46:44`). The only notice
   chasing BP-59559 is retired while BP-59559 remains open. The project's prior
   finding stands, independently.

---

## 8. Missing documentation or access

| ID | Gap | Impact | Owner |
|---|---|---|---|
| G-1 | `apirame_ro` password not handed over (B-12) | BP-75540's own procedure cannot be run by Apirame; no clone possible | WA / Rajiv |
| G-2 | No SELECT on `person_board_event`, `v_mywork_day_record`, `ph_holder_staff_map`, `ph_sheet_link` | The `updated` / `done_with_proof` counts cannot be re-derived from source; identity bridge unavailable | EOD Bot / Suman |
| G-3 | No SELECT on `person_sheet_position` | The one object that proves notice delivery is unreadable by the audit role | EOD Bot / Suman |
| G-4 | Task-to-tool mapping does not exist in any form | Future listing-quality validation cannot attribute a task type to a system | Suman / Mani |
| G-5 | `listing_publish_result`, `ph_action_lifecycle_v1`, `ph_action_evidence_v1` empty | No publication or employee-action evidence exists to validate | Prime / EOD Bot |
| G-6 | `person_eod_daily` has no generation timestamp | Day-Mark records cannot be dated to an instant | EOD Bot |
| G-7 | Correction-quality measurement undefined (blocker B-02) | CA Dashboard is reachable but holds no correction-quality data; the business rules were never defined | Suman / Ramakrishnan |
| G-8 | No Google Sheets read-back in the verification chain | Rendering is proven only by the writer's own record | EOD Bot / QA |
| G-9 | Sheet status vocabulary conflict | Notices instruct `PASS`/`FAIL` in column A; the Sheet's vocabulary is `DONE`/`50%`/`STARTED`/`BLOCKED`/`OK`/`VALIDATED`/`CHALLENGE` | EOD Bot |
| G-10 | `v_person_eod_day.team` NULL for 4 of 5 pilot members | Team-level aggregation cannot be driven from that view | EOD Bot |

---

## 9. Exact questions for EOD Bot / Suman

1. **G-1:** When will the `apirame_ro` credential be delivered via the stated channel
   (WA box, not Discord)? Until then BP-75540 step 1 cannot be performed.
2. **G-2:** Will `SELECT` be granted on `person_board_event`, `v_mywork_day_record`,
   `ph_holder_staff_map` and `ph_sheet_link`? Without them Apirame can only check the
   bot's aggregates against each other, not against the employee-update source. Is
   that reduced scope accepted?
3. **G-3:** Is `person_sheet_position` the approved evidence for notice delivery? If
   so, please grant SELECT and add it to the evidence list; if not, what is?
4. **F-7:** Which is correct for staff 136 on 2026-11-04 — `updated = 7`
   (`person_eod_daily`, `v_person_eod_day`) or `6` (`eod_deadline_result`,
   `alignment.progressed`, and the `basis` text)? Does the 0.6 score need restating?
5. **G-4:** BP-94116 states "Task-to-tool … live". Where is that mapping? It is not in
   BP-94116, BP-75540 or BP-72419, nor in the three reference resources. Is
   `routine_task_catalog` intended to be it — and if so, who populates `platform` /
   `current_system` for the pilot team's tasks?
6. **G-5:** Are `listing_publish_result`, `ph_action_lifecycle_v1` and
   `ph_action_evidence_v1` expected to be empty at this stage, or is a loader failing?
7. **F-6:** `EOD_DAY_MARK_1510` has `last_run_at = NULL` / `PERMIT_CLOSED` and
   `eod_day_mark_send_log` is empty globally. Confirm the Discord day-mark leg is
   permanently out of scope rather than pending.
8. **§7.1(7):** BP-94126 was closed as "superseded" while BP-59559 is still
   `closed_at = NULL` behind a `NEEDS_VALIDATION` gate. Will BP-94126 be reopened, or
   will BP-59559's published PASS evidence be accepted and the gate cleared?
9. **G-9:** Should column A carry `PASS`/`FAIL` as the notices instruct, or an allowed
   Sheet status with the verdict in free-text column J (the approach that has applied
   cleanly so far)?
10. **G-6:** Can a generation timestamp be added to `person_eod_daily`?

---

## 10. Next QA actions for Apirame

**Today, before 15:20 SL — all read-only:**

1. Re-run BP-63290 queries 3 and 4 **after 15:05 and 15:20 SL** respectively. Today's
   results are provisional (Q3) and partial (Q4, `SUBTEAM:136` empty). BP-63290 must
   stay open until both complete.
2. Re-check `eod_task_alignment_daily` for `day_sl = 2026-11-06` after
   `EOD_ALIGN_SNAPSHOT_1510` runs (next due 15:16 SL). Today's row is absent only
   because the window has not opened — **not a defect**; do not report it as one.
3. Re-check `eod_deadline_result` 11-06 `sheet_post_id` / `lead_told_at` after 15:05;
   both are currently NULL for the same timing reason.

**Recording (respecting the live write gates):**

4. BP-72419 and BP-89467 are ready to close on their own terms ("DONE when guide used").
5. BP-75540 can close on its documented alternative ("note Main PG SELECT live — clone
   optional"); the clone was not performed, and with G-1 unresolved it cannot be.
6. BP-94117's team verdict is ready but the write is blocked by `NEEDS_VALIDATION`.
   Do not retry blind — clear the gate first (`OK` in column A, or a lead `VALIDATE`).
7. BP-94116 may be acknowledged as read. **The acknowledgement must not state that a
   task-to-tool mapping was supplied** — it was not (§5) — nor that any integration is
   complete.
8. Use the DB spelling `SATHIYASIVAM YATHUSHAN` for staff 356 in any written mark.

**Deferred, pending answers:**

9. On receipt of `apirame_ro` (G-1), re-run §3 as that role to convert F-2 from
   catalogue-verified to connection-verified.
10. On receipt of G-3, fold `person_sheet_position` into `verify_daymark_path.py` so
    `notice_row_on_member_sheet` becomes a render test rather than a row-existence
    test. **Development belongs to Grok / Claude Code, not QA** — raise it, do not
    implement it.
11. Do not open any Configurator or Vintage Interior investigation: NOT_LINKED is
    confirmed and explicitly out of scope.

---

## A–D · Concise summary

### A. Do we already have the required PostgreSQL evidence tables and SELECT access?

**Yes for the tables and the grants; no for the credential; and the grant set is too
narrow for a truly independent audit.**

All **11** evidence tables named in BP-75540 exist and are SELECT-able by
`apirame_ro`, with **no** INSERT/UPDATE/DELETE anywhere and no group-role
inheritance. The live grant set is in fact **36 objects** (23 `staging_ai`,
13 `staff_record`) — 11 is the clone list, not the privilege record.

Three qualifications: **(i)** three of the eleven — `listing_publish_result`,
`ph_action_lifecycle_v1`, `ph_action_evidence_v1` — hold **0 rows**, so
listing-publication and employee-action evidence is structurally present but
substantively absent. **(ii)** Nobody has ever connected *as* `apirame_ro`; the
password is undelivered (B-12), this audit ran as `mcp_dbhub` and the prior
validation as `postgres`. **(iii)** Four objects that independent verification needs —
`person_board_event` (the only home of sheet columns A/J/K), `v_mywork_day_record`,
`ph_holder_staff_map` (the identity bridge) and `ph_sheet_link` — are **not granted**,
so an Apirame re-run can cross-check the bot's own aggregates but cannot re-derive
them from source.

### B. Can we independently verify Utharsika Team employee Day-Mark results using Google Sheets and PostgreSQL?

**Yes — and this audit did, further than before — but one inch short of the Sheet itself.**

Day-Mark records exist for **all five** members on 11-04, 11-05 and 11-06, and all
**nine** required comparison fields map to real columns. Inbound *Sheet → DB* is
healthy: all five sheets `read_state = OK`, `key_ok = true`, `had_ok_read = true` today.

The outbound leg is where the record needed correcting. The existing BP-63089 `PASS`
tests `notice_row_on_member_sheet` as *"a `person_board_post` row exists"* and labels
the DB `text` column as `sheet_displayed_result` — it proves *Sheet → DB → notice row
in Postgres*, not *notice rendered in the Sheet*. This audit closed that leg using
`staging_ai.person_sheet_position`, which carries each item's row position and
first-shown stamp: **all 11 day-mark notices (BP-72630–72634, BP-93897–93902) are
confirmed rendered on the correct member's sheet.** That object is in neither
BP-75540 list and is ungranted to `apirame_ro`.

Remaining limits: no Google Sheets API read-back was performed, so delivery is proven
by the writer's own record; `eod_day_mark_send_log` is empty globally because
`EOD_DAY_MARK_1510` has never run (`PERMIT_CLOSED`) — scope-excluded, not a fault;
`person_eod_daily` carries no generation timestamp; and staff 136's 2026-11-04
`updated` is **7** in two sources and **6** in three, unreconciled.

### C. Is the actual task-to-tool mapping document available, and can it support future listing-quality validation?

**No. It does not exist in any form — and on today's evidence it cannot support
listing-quality validation.**

BP-94116 asserts *"Task-to-tool + RO queries live"*, but its full text carries no
mapping and links none; the notices it defers to are a clone guide (BP-75540) and
validation instructions (BP-72419). Nothing in the three reference resources or the
project repository supplies one.

What exists is weaker than claimed. `capability_system` (7 rows) is a **database
capability list only** — it has no task-type or task-id column and, per the brief,
must not be read as a mapping. `routine_task_catalog` (178 rows) is the nearest
genuine candidate and is named in no notice, but `current_system` is populated on
only **21 of 178** rows, exactly **1** row belongs to a pilot member — with `platform`
and `current_system` both NULL on it — and `apirame_ro` cannot read it.

The Configurator / Vintage Interior audit integration **remains NOT_LINKED**
(`link_status = 'NOT_LINKED: db SERVER_MISSING'`, corroborated by a 403
`rbac.forbidden` on the listing-queue updates route) — **VERIFIED**, and explicitly
out of scope.

Separately, correction quality is not merely unlinked: the CA Dashboard is reachable
and **holds no correction-quality data at all**, and the business rules for it have
never been defined (B-02, G-7). Until a task-type dimension and a defined quality
measure both exist, listing-quality validation cannot be attributed or scored.

### D. Which remaining gaps must Grok / Claude Code resolve?

**Access and data gaps — not QA's to fix, and most not Claude Code's either:**

- **G-1** Deliver the `apirame_ro` credential — *WA / Rajiv*, blocks BP-75540 entirely.
- **G-2** Grant SELECT on `person_board_event`, `v_mywork_day_record`,
  `ph_holder_staff_map`, `ph_sheet_link` — *DB owner*; without these no independent
  re-derivation is possible.
- **G-3** Grant and formally adopt `person_sheet_position` as delivery evidence — *DB owner*.
- **G-5** Explain or load the three empty evidence tables — *Prime / EOD Bot*.
- **G-7** Define the correction-quality measure and its thresholds — *Suman / Ramakrishnan*; no system in scope produces it today.

**Build gaps genuinely for Grok / Claude Code:**

- Rework `06_QA/verify_daymark_path.py` so `notice_row_on_member_sheet` is a render
  test against `person_sheet_position` (and, once authorised, a Google Sheets
  read-back), instead of a Postgres row-existence test (**F-4**, **G-8**).
- Reconcile the `updated` counter across `person_eod_daily`, `v_person_eod_day`,
  `eod_deadline_result`, `alignment.progressed` and the `basis` text (**F-7**).
- Add a generation timestamp to the Day-Mark record (**G-6**).
- Resolve the column-A vocabulary conflict between the notices and the Sheet (**G-9**).
- Populate `v_person_eod_day.team` for the pilot members (**G-10**).
- Complete the EOD-L02 / L04 / L05 build that BP-63290 flags as known gaps.

**Not to be built:** no task-to-tool integration should be invented to fill G-4. The
mapping must be supplied or approved by Suman / Mani first — inventing one would
manufacture exactly the unverified mapping this audit was asked to guard against.

---

## 11. Safety and scope compliance

- **No production data modified.** Every statement issued was a `SELECT` or a
  catalogue read.
- **No database permission changed**; `apirame_ro`'s grants were read, never altered.
- **No new integration created**; no clone performed (and with G-1 open, none possible).
- **No employee Sheet edited**, and none opened in this session — sheet state was
  assessed only through `mywork_sheet_state` / `mywork_sheet_day`.
- **No credential, DSN, host address, feed key or private Sheet URL** is reproduced
  in this report. `.secrets/` was not opened.
- **No invented table names, SQL results or evidence.** Every row count, privilege
  flag, timestamp and verdict above came from a query run during this session; items
  that could not be executed are marked DOCUMENTED ONLY or BLOCKED — ACCESS.
- **No support requirement marked VERIFIED on an EOD Bot message alone** — the two
  BP-94116 assertions that lack evidence are recorded **NOT FOUND** (task-to-tool
  mapping) and **PARTIALLY VERIFIED** (Sheet/DB reconciliation).
- **No listing-tool, Configurator or Vintage Interior investigation performed**; no
  employee listing completion marked PASS.
- **QA only.** Fixes are itemised for Grok / Claude Code in §D and were not applied.
