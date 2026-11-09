# Phase 1 — Discovery findings

**Run:** 2026-11-05, Asia/Colombo. **Scope:** Utharsika Team (PH team id 18).
**Access:** read-only throughout. No production record was modified.

Every claim below is marked **VERIFIED** (observed directly in a source),
**PARTIAL** (observed but with a stated limitation) or **NOT VERIFIED**
(source unreachable, with its exact blocker).

---

## 1. Source register

| ID | System | Route | Status |
|---|---|---|---|
| SRC-A | PH Dashboard (`ph_dashboard`, Django, 81 tables) | read-only MCP | **PARTIAL** — reachable interactively, no DSN for automation (B-03) |
| SRC-B | `order_management_copy` (`staging_ai`) | direct DSN, `READ ONLY` | **VERIFIED** |
| SRC-C | Employee My Work Google Sheets | Google Drive | **NOT VERIFIED** — not shared (B-01) |
| SRC-D | Listing optimisation change log | part of SRC-A | **PARTIAL** — data real, attribution by owner (B-04) |
| SRC-E | Ramakrishnan CA Tool | `staging_ai.ca_result_push` | **NOT VERIFIED** — 0 rows, `SERVER_MISSING` (B-02) |
| SRC-F | Discord / EOD bot | — | **EXCLUDED** pending policy (B-06) |
| SRC-L | ledsone warehouse (`listings`, `inventory`) | direct DSN, `READ ONLY` | **VERIFIED** |

A direct `psycopg` connection using the ambient `DATABASE_URL` times out; the
working route is the DSN in the operator-supplied connection script. The
`ph_dashboard` database refuses `tech_user` at the host level
(`no pg_hba.conf entry`), confirming it is MCP-only.

---

## 2. Identity mapping — resolved, with a live collision (VERIFIED)

The roster bridges cleanly on **`staffUserId`**, and all five historical
handover IDs are correct:

| Employee | PH alloc id | `staffUserId` | `staff_id` | `match_basis` |
|---|---|---|---|---|
| Utharsika (lead) | 153 | 109 | **136** | `NAME_EXACT` |
| Arudchelvi | 151 | 74 | **85** | `NAME_EXACT` |
| Abinayaa | 150 | 94 | **122** | `NAME_NEAR (Abinaya/Abinayaa)` |
| Jathisha | 152 | 230 | **325** | `NAME_EXACT` |
| Yathushan | 166 | 254 | **356** | `DIRECTORY 356, EOD-UTHARSIKA-001` |

**Four distinct namespaces exist:** `ph_allocation_employee.id`,
`staffUserId`, `staff_id`, and `ph_holder_staff_map.ph_employee_id`.

**The collision is not hypothetical.** Yathushan's `ph_employee_id` is **114**;
`staff_id` **114** is a *different person*, a lead of another team. A
numeric-only join silently moves one person's work onto another. The collector
joins only `staffUserId -> staff_id`.

Two further structural notes:

- `sub_team_member` contains only the **4 members**; the lead (136) appears
  solely as `lead_staff_id`, so a naive member query returns 4, not 5.
- `confirmed_by` / `confirmed_at` are **NULL in every row** of both
  `sub_team_member` and `ph_holder_staff_map` — the roster is derived
  (`source = 'ph_dashboard 19 Oct'`), never signed off (B-07).

---

## 3. The central finding — no employee completion evidence exists (VERIFIED)

Across 2026-10-24 to 2026-11-05 the five members hold **913 tasks**, of which
**767 are closed**. Classified by `close_note`:

| Closure cause | Approx. count | Counts as achievement? |
|---|---|---|
| `HELD_BY_PRIME_GATE` / `HELD_BY_PRIME` | majority | No — system gate |
| `QUALITY_HOLD (MD-067)` | many | No — quality gate |
| `WITHDRAWN_BY_PRIME` / withdrawn automatically | many | No |
| `SUPERSEDED` | many | No |
| `CLOSED: already closed`, `CORRECTED: on leave` | few | No — administrative |
| `Listing Fix Pack: every fix seen in live data` | **2** | Yes — the only evidence-based closures |

Jathisha alone: **447 of 458** closed, 309 under a single
`HELD_BY_PRIME_GATE (trigger)` rule.

**The claim channel is effectively dead for this team.**
`staging_ai.person_board_event` holds rows for **only staff_id 136**
(63 events). Members 85, 122, 325 and 356 have **none, ever**. Even
Utharsika's 63 events are `PROGRESS` (43), `LEAD_VALIDATED` (19) and
`IDEAS_FILED` (1) — **zero `DONE_NEEDS_PROOF`, zero `CLOSED_WITH_PROOF`** —
and `progress` is NULL on every one.

`staging_ai.completion_review` — the existing proof-validation engine, 2,958
rows across 56 staff — contains **0 rows for any of the five**.

**Conclusion:** zero verified completions and zero DONE claims on record.
Whether that reflects no claimed work or a broken Sheet→DB sync cannot be
settled from the database alone; it needs SRC-C (B-01).

---

## 4. Reusable engine already present — not duplicated (VERIFIED)

| Table | What it already does | Pilot coverage |
|---|---|---|
| `eod_task_alignment_daily` | exactly the per-employee counters needed (`tasks_allocated`, `completed_with_proof`, `done_no_proof`, `progressed`, `blocked`, `not_updated`, `due_today_not_updated`) | 24 rows |
| `person_eod_daily` | per-day score + basis + sent_code | 34 rows |
| `completion_review` | `proof_present`, `proof_is_link`, `proof_matches_task`, `note_explains`, `on_time`, `proof_reachable`, 0–5 score, `verdict`, unused `human_verdict` | **0 rows** |

These are surfaced in the dashboard as **source data explicitly labelled
"existing engine output — not management-approved"**, for reconciliation. The
pilot does not rebuild them and does not treat their scores as approved
(B-05). `human_verdict` is the natural slot for Apirame's grading.

---

## 5. Two timestamp semantics that break naive validation (VERIFIED)

**`person_board_event.at` is a poll instant, not an edit time.** 4,982 events
shared only **398 distinct timestamps** at capture (09:00 SL; the system is
live, so these totals grow) on a roughly 31-minute cadence. It is
an **upper bound** on the employee's edit. Usable for the 15:00 check, but an
update observed within one interval of the deadline is genuinely unresolvable
and is reported `AMBIGUOUS_NEAR_BOUNDARY` (QA TC10c).

**`analytics_listingchange.detectedAt` is a nightly batch.** Every row for a
day carries one identical value (2026-11-04 = `01:30:02.906Z`, 2026-11-05 =
`01:30:03.143Z`). It cannot order work within a day or be compared with the
deadline. Only 2 days are retained.

---

## 6. Listing evidence — real, but ownership-attributed (PARTIAL)

`analytics_listingchange` carries `oldValue`/`newValue` (both `jsonb`),
`beforeContent`/`afterContent`, `sku`, `listingRef`, `marketplace`,
`accountName` and `phUserId`. Utharsika Team: **956 changes / 516 SKUs**.

Field mix matters: **665 of 956 are `Listing status` flips** (stock-driven),
and 107 are price changes. Only **291 are content-field changes** (Title 46,
Main image 42, Description 25, Specifications 22, Other images 15, Bullets 12,
Keywords 10, Item specifics 6, Category 6 — plus the 2026-11-05 batch).
Counting status flips as optimisations would overstate the result roughly 4x,
so only content fields are counted.

Real examples captured as evidence include a keyword-stuffed title shortened
to a clean one, specifications populated from empty, and — flagged as a
**regression** — a DE listing whose populated bullet points were replaced with
empty strings and whose keywords were cleared.

The only actor-linked records are `zsar_zsardraftedit` (`editedByName`) and
`zsar_zsarsectionreview` (`reviewedByName`); for this team they cover the lead
alone (7 edits, 13 reviews).

---

## 7. An independent outcome check is possible (VERIFIED)

PH tasks state their own acceptance test, e.g.

> *HOW WE WILL KNOW IT WORKED: column K has the upload confirmation link, and
> tomorrow morning's stock scan no longer shows them as hiding stock.*

and enumerate their listings:

```
1. eBay | 314230495895 | PCBI300TP | 35 in the warehouse | listing shows 20
```

So the system parses those lines and evaluates the business's own rule against
live `listings.ebay_listings` / `listings.amazon_listings` in ledsone. No
quality rule is invented.

Two guards keep it honest:

- **Temporal guard.** On `BP-65689` (created 06:16 today) two listings already
  met their target, but the listing feed's `updated_at` was 02:01–03:01,
  *before* the task existed. Those are `PRE_EXISTING`, never a pass.
- **Coverage.** Task details often list only the largest items ("showing the 8
  biggest — 4 more listings are in the same state"), so verified-of-claimed is
  always reported.

---

## 8. Today's assigned work (VERIFIED)

11 tasks created 06:16 SL by `PH stopped-selling triage`, all due today. One
(`BP-65728`) was **system-closed within two hours** under
`QUALITY_HOLD (MD-067): Q3 copy-paste`.

Arudchelvi 1 · Abinayaa 1 · Jathisha 3 · Utharsika 6 · Yathushan 0 ·
carried-forward open 128.

**Double-count hazard:** 3 of Utharsika's 6 are `LEAD_REVIEW_MIRROR`
"APPROVE for X" rows mirroring members' tasks. They are flagged
`is_lead_mirror` and excluded from team and own counts, giving **8** assigned
today rather than 11.

---

## 9. Other data-integrity observations

- **101 orphan event rows** reference an `item_id` with no matching task.
- **`person_board_event.progress` had 66-67 distinct values at capture** — not a controlled
  vocabulary (B-08). Variants include `donr`, `BlOCK`, `IN pr`, `0.5`, plus
  pasted email addresses and URLs.
- `person_board_event.item_id` is `'BP-' || post_id`. The post's own
  `source_ref` is **not** the Sheet reference and must not be used for the
  join (4,881 of 4,982 events match on the `BP-` form; 0 on `source_ref`).
- `oldValue`/`newValue` in `analytics_listingchange` are `jsonb`, so
  `coalesce(col,'')` raises `invalid input syntax for type json`; cast with
  `col::text` first.
