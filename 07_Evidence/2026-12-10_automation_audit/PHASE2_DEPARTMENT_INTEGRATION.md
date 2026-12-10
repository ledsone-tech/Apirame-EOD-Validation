# Phase 2 — authorized teams and departments

Captured 2026-12-10. Every state below was read from the running code
or from the authoritative record, not from a config file's own claim.

---

## 1. The five PH teams — all five are sources

| Team | Lead | Roster | Workbook configured | Reads | Cross-team leakage |
|---|---|---|---|---|---|
| 18 | Utharsika | 5 | yes (pinned in code **and** prod env) | yes | none |
| 19 | Thuwaraga | 6 | yes (prod env) | yes | none |
| 20 | Renuha | 4 | yes (prod env) | yes | none |
| 22 | Jubista | 3 | yes (prod env) | yes | none |
| 23 | Jasmini | **6** (was 5) | yes (prod env) | yes | none |

Configuration lives in the Vercel env var
**`DEPARTMENT_EOD_SHEETS_JSON`**, not `config/sheets.json`. That is
deliberate: `automation/publish_to_sheets.py` reads
`config/sheets.json`, and the dashboard must not be able to change what
the publisher writes. Two concerns, two files.

Locally only team18 resolves (pinned in `ph_sheet.SHEET_ID`); the other
four read `NOT_CONFIGURED` off this PC. That is expected and is not a
production defect — 119/119 authenticated production checks passed
against all five teams on the deployed commit.

Leakage was tested, not assumed: each team's page was matched against
the other four leads' names with the team-selector chips removed from
the DOM first (`DATA_REGION_JS`). Caches are namespaced per team
(`cache_store.namespaced_key`), so one team's reading cannot be served
under another's name.

### 1a. Jasmini five-versus-six — RESOLVED

**Six is correct.** `ph_dashboard.ph_allocation_employee` holds six
rows for team 23:

| alloc_emp_id | Name | staffUserId | joinedOn |
|---|---|---|---|
| 161 | Jasmini (lead) | 84 | 2024-03-14 |
| 162 | Dilani | 77 | 2024-02-19 |
| 163 | Prasath | 163 | 2024-12-17 |
| 164 | Saranya | 213 | 2026-02-26 |
| 165 | Theepana | 71 | 2023-09-11 |
| **169** | **Neethira Bens** | **273** | **NULL** |

`config/teams.json` held five. Neethira Bens was missing, so she was
invisible on her own team's page. She has been added from the table
that file already names as its source. Five teams now total **24**
people, not 23 — four snapshot-pinned assertions were moved with the
evidence recorded beside them.

Note for the project's own docs: **CLAUDE.md still says "23 people"**.
That number is now wrong. I have not edited CLAUDE.md, since it is the
project's instruction file; it needs the owner's one-line change.

### 1b. Canonical staff ids for teams 19/20/22/23 — STILL BLOCKED, now with the reason

The bridge is `staging_ai.ph_holder_staff_map`
(`ph_staff_user_id → staff_id`). It resolves Team 18's five exactly as
`ph_report.ROSTER` pins them (85, 122, 136, 325, 356), which confirms
it is the right table. But it **cannot** be promoted to the other four
teams' `expected_staff_ids`, for three measured reasons:

1. **Unconfirmed.** `confirmed_by` and `confirmed_at` are **NULL for
   every row**. Several `match_basis` values are fuzzy —
   `NAME_NEAR (Abinaya/Abinayaa)`, `NAME_NEAR (Illakiya/Ilakkiya)`,
   `NAME_EXACT_FIRST`. An unconfirmed fuzzy name match is not an
   approval, and supplying that approval is not mine to do.
2. **Stale.** Two team-19 members appear under a *different*
   `ph_staff_user_id` than the live dashboard now holds:

   | Name | bridge | live `ph_allocation_employee` |
   |---|---|---|
   | Thuwaraga | **122** | **229** |
   | Paul Roshan | **49** | **123** |
   | Saranya | **66** | **213** |

   `config/teams.json` matches the **bridge**, not the live table — the
   drift is in the PH Dashboard since the 2026-11-09 capture. Note
   Thuwaraga's bridge id, 122, is *Abinayaa's canonical staff_id*:
   joining on the wrong column here mixes identities between teams.
   **The values in `config/teams.json` were therefore deliberately not
   "corrected"** — changing them while the bridge holds the old ones
   would break identity resolution rather than fix it.
3. **Incomplete.** Mathumathy (271) and Neethira Bens (273) have no
   bridge row at all — both recent joiners.

Per-team completeness against the bridge:

| Team | Resolved | Complete? |
|---|---|---|
| 18 | 5 / 5 | yes |
| 19 | 3 / 6 | **no** — Thuwaraga, Paul Roshan, Mathumathy |
| 20 | 4 / 4 | yes, but unconfirmed |
| 22 | 3 / 3 | yes, but unconfirmed |
| 23 | 5 / 6 | **no** — Neethira Bens |

So the current behaviour is correct and stays: a team with no
established staff ids **filters nothing** and the page says the ids are
not established. A partial roster would silently hide three of team
19's six people.

**To unblock:** refresh `ph_holder_staff_map` against current
`ph_allocation_employee.staffUserId`, add the two missing people, and
set `confirmed_by`/`confirmed_at`. That is a write to `staging_ai`,
which this project may not perform.

---

## 2. The other departments — and why Sheets is not the common answer

The brief's caution is correct and measurable here. Three departments,
three different authoritative sources:

| Department | Authoritative source | Evidence | Dashboard state |
|---|---|---|---|
| **Digital Marketing** | **PostgreSQL** schema `eod` | `dm_dashboard_eod.py` queries `eod.daily_reports`, `eod.report_versions` via `READONLY_DB_URL` | `NOT_CONFIGURED` |
| **eBay** | **Google Sheets only** | no `psycopg` anywhere in `ebay_eod_validation`; config is `ebay_pilot.json` | `NOT_CONFIGURED` |
| **Amazon AH** | **Sheet + PostgreSQL** (hybrid) | `sheet_pg_source.py`: "Sheet + PostgreSQL source adapter", SELECT-only on a READ ONLY session | `NOT_CONFIGURED` |

The registry already reserves keys for all three
(`sheet_registry.GROUP_KEYS` includes `dm`, `ebay`, `ah`), and each
reports `NOT_CONFIGURED` with its reason rather than showing anything.

### Why I have not wired them in

Three blockers, each specific:

1. **DM's authoritative source is not a workbook.** Pointing the PH
   Workspace at a DM *sheet* would show a copy, not the record. The
   PH Workspace renders `ph_report`, which is built from PH tab
   layouts. For DM it would need a Postgres reader against
   `READONLY_DB_URL` and its own panel — not a sheet id.
2. **The access model has no per-department granularity here.**
   `PH_DEPARTMENT_SLUG = "ph-utharsika"` covers all five PH teams, and
   the code says so in its own docstring: a DEPARTMENT-scoped lead who
   can see PH can write to any of the five. Adding DM, eBay and AH
   under the same workspace would extend that to three more
   departments' data. That is an authorization decision, not a
   configuration one.
3. **Tab layouts differ per department.** eBay's four tabs carry PH's
   design but its EOD Summary is the staff submission surface, and
   header rows differ per tab (row 1 vs row 4). The writer now finds
   its header row (`_find_header`), but the *panels* are PH-shaped.

**Honest status: unconfigured, and not falsely marked otherwise.** No
department was pointed at another's workbook, and no staff id was
invented.

### What each would need

| Department | To integrate |
|---|---|
| DM | a Postgres reader for `eod.daily_reports` + its own panel; `READONLY_DB_URL` as a dashboard secret; an access scope of its own |
| eBay | its verified workbook id in `DEPARTMENT_EOD_SHEETS_JSON`; a per-tab header map; an access scope of its own |
| AH | both of the above, plus the `ah_pg_exception.json` gate honoured |

---

## 3. Read scope versus write scope — verified separately

| | Read | Write |
|---|---|---|
| Who | any signed-in user whose scope lists the department | `WRITE_SCOPES = (ALL, DEPARTMENT)` **and** `task_form.rules_available()` |
| Enforced where | `access.visible_departments(scope)` | server-side in the view, before the form renders |
| Granularity | per department | per department — **not per team** |
| Databases | READ ONLY at the server (`apirame_ro`) | **none** — the dashboard can write to no database |
| Sheets | per-team namespaced cache | one tab, 12 form columns only; `PROTECTED_COLUMNS` refused |

The per-team gap is stated on the page rather than papered over with a
check that does not exist.
