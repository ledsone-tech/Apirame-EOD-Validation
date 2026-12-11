# D7 hardcoded-value audit — `feature/eod-dashboard-uiux`

**Audited** 2026-12-11 · **Window** `5e8c1f8..30b0bdc` (7 commits, 22 files)
· **Corrections** `4a5bb44` · **Standard** D7, quoted verbatim below.

> **D7 — All business values in BLOS.** Never hard-code business thresholds,
> limits, times, priorities, or switches in code, env, or config. Store every
> business value as a BLOS key read through the BLOS API and list `blos_keys`
> in `CONTRACT.md`. **Daily pass: 0 new hard-coded business values.**

There is no BLOS API in this repository. `CONTRACT.md` §1.5 records that, and
holds the `blos_keys` list under the names the keys would carry, with an
approved repository file or environment variable as the store until one
exists. This audit uses that arrangement, and says so rather than claiming
BLOS compliance the repository cannot have.

---

## Verdict

| | |
|---|---|
| **New hard-coded business values found** | **2** |
| **Both corrected** | `4a5bb44` |
| **D7 daily pass on the branch as it now stands** | **PASS** — 0 remaining |
| **D7 daily pass on the branch as submitted** | **FAIL** — the audit was not decoration |
| Pre-existing values outside the window, unresolved | **3** — listed, not fixed |
| Screenshot figures | **verified live data**, not synthetic — evidence below |

One of the two findings was a real navigation defect, not a naming
complaint: a department head scoped to one department was shown no link to
it.

---

## 1. Findings that failed

### 1.1 FAIL — a count threshold that hid a department

| | |
|---|---|
| **File and line** | `10_Deployment/render_standalone/dashboard/templates/dashboard/_nav.html:55` (as submitted) |
| **Value** | `{% if nav_departments|length > 1 %}` |
| **Classification** | **Unacceptable hardcoded business value** — a limit, named by D7 |
| **Actual data source** | `access.visible_departments(scope)` via `dashboard.nav.sidebar`, which is the same call the views authorise with |
| **Why it is not presentational** | The context processor offered the department; the template then declined to draw it. A head with exactly one department got **no department link at all**, and the chrome offers no other route to a department page. The threshold was load-bearing. |
| **Required correction** | Remove the threshold: draw every department the scope offers. |
| **Status** | **Corrected** — `_nav.html:61` is now `{% if nav_departments %}`, with the heading reading "Your department" in the singular. |

Measured, before and after, by rendering the deployed template with the real
context processor at three scope sizes:

| Departments the scope allows | Offered by the processor | Drawn by the template (before) | Drawn (after) |
|---|---|---|---|
| 1 | 1 | **0** | 1 |
| 2 | 2 | 2 | 2 |
| 4 | 4 | 4 | 4 |

### 1.2 FAIL — a business switch written into code

| | |
|---|---|
| **File and line** | `04_Build/department_eod/contracts.py:195` |
| **Value** | `visible=False` on `graphic-designing` |
| **Classification** | **Unacceptable hardcoded business value** — a switch, named by D7 |
| **Actual data source** | None. The decision "this team has not started yet" was a literal in a Python file. |
| **Required correction** | Read it from the store; list it as a `blos_keys` entry in `CONTRACT.md`. |
| **Status** | **Corrected** — `contracts.hidden_departments()` (`contracts.py:204`) reads `DEPARTMENT_EOD_HIDDEN_DEPARTMENTS`. The registry's `visible` flags are now its documented **default**, not the value. `access.visible_departments` (`access.py:434`) is the only consumer. `CONTRACT.md` §1.5 carries `department_eod.hidden_departments`, **PROPOSED, both approval fields blank.** |

Two deliberate properties:

- **Not approved, and recorded as not approved.** Nobody has signed off that
  Graphic Designing should be hidden — only that its team has not started.
  A `blos_keys` row with blank approval fields is the honest record; filling
  them in would have manufactured a sign-off.
- **An unknown slug raises rather than being skipped.** A typo in the name of
  a department someone meant to hide would otherwise leave that department on
  display, silently. That is the unsafe direction, so it fails loudly.

Production is unchanged until the variable is set: unset means the flags
apply, which is today's behaviour.

### 1.3 REVIEW — a deployment URL in the verification script

| | |
|---|---|
| **File and line** | `06_QA/verify_uiux_deploy.py:16` (as submitted) |
| **Value** | `SITE = "https://yarl-eod-validation-preview.vercel.app"` |
| **Classification** | Dev tooling, but an environment-specific endpoint |
| **Required correction** | Allow an override, so the script cannot report PASS against one deployment while someone believes it checked another. |
| **Status** | **Corrected** — `verify_uiux_deploy.py:21` reads `EOD_VERIFY_SITE` with that URL as the default. |

---

## 2. File-by-file

Classification key: **A** acceptable static UI label or design constant ·
**B** approved configurable business rule · **C** synthetic test fixture ·
**D** unacceptable hardcoded production or business data.

### Production module — `04_Build/department_eod/`

| File:line | Value | Class | Actual source | Correction | Verdict |
|---|---|---|---|---|---|
| `contracts.py:95` | `label="PH"` | A | registry label, shown as-is | none | PASS |
| `contracts.py:97` | `source_staff_ids=(85, 122, 136, 325, 356)` | **D** | `ph_dashboard.ph_allocation_team`, captured 2026-11-09 | move out of code | **REVIEW** — pre-existing, §4 |
| `contracts.py:161` | `sheet_group="dm"` | A | names a `sheet_registry` group; the id it resolves to is in git-ignored config | none — wiring, same class as `source_department` | PASS |
| `contracts.py:125,145` | `sheet_group=""` on Amazon AH / eBay | A | deliberate absence, with the reason in the comment | none | PASS |
| `contracts.py:195` | `visible=False` | **D** | — | §1.2 | **FAIL → corrected** |
| `contracts.py:204-237` | `HIDDEN_ENV`, `hidden_departments()` | B | `DEPARTMENT_EOD_HIDDEN_DEPARTMENTS` | — | PASS (new) |
| `access.py:413-436` | `visible_departments` | — | `contracts.hidden_departments()` + `scope.may_open` | none | PASS |
| `views.py:294-334` | `_department_sheet` | — | `dept.sheet_group` → `sheet_registry` → `ph_sheet.cached`; paging and columns from `request.GET` | none — no literal figure anywhere | PASS |
| `views.py:586` | `current_team_key=team.key` | — | derived from the resolved team | none | PASS |
| `views.py:511` | `MIN_REFRESH_SECONDS = 90` | **D** | — | list as a `blos_keys` entry | **REVIEW** — pre-existing, §4 |
| `views.py:273` | `"NOT VERIFIED"` in a note | A | the absence marker CLAUDE.md requires instead of zero | none | PASS |
| `_department_sheet.html` (all) | every figure is a template variable | — | `panel.*`, computed per request | none | PASS |
| `_department_sheet.html:58` | two-line `{# ... #}` | **D** (defect, not a value) | — | `{# #}` closes only on its own line, so it was rendering as text inside a `<tr>` | **FAIL → corrected** `3517b73` |
| `_ph_kpis.html` | 26 lines removed | — | — | none | PASS |
| `department.html:106,117,127` | `NOT VERIFIED` pills | A | no approved threshold exists, so no verdict is issued | none | PASS |

### Host shell — `10_Deployment/render_standalone/`

| File:line | Value | Class | Actual source | Correction | Verdict |
|---|---|---|---|---|---|
| `dashboard/nav.py:27-31` | `SECTIONS` — two route names and labels | A | the host's own URL names | none | PASS |
| `dashboard/nav.py:35-41` | `ROLE_LABELS` | A | display vocabulary only; the role→scope mapping is `access.ROLE_SCOPE` and is untouched | none — guarded by `test_every_scope_kind_has_a_label` | PASS |
| `dashboard/nav.py:46-66` | permission decisions | — | `access.load_config`, `resolve_scope`, `visible_departments`, `visible_teams` | none — no second access list exists | PASS |
| `_nav.html:55` | `|length > 1` | **D** | — | §1.1 | **FAIL → corrected** |
| `_nav.html:21-26` | `{% empty %}` fallback repeating the two host links | A | duplicates `SECTIONS`; drift risk only, no business value | none | PASS |
| `_nav.html:37,63` | `== 1` singular/plural | A | pluralisation | none | PASS |
| `app.css` (116 lines) | colour tokens, radii, sizes | A | design constants. The 4.5 figure appears only in comments and is WCAG's threshold, not a business value | none | PASS |
| `ph_host/settings.py:159` | `"dashboard.nav.sidebar"` | — | — | none | PASS |
| `ph_host/settings.py:76,80` | two `SECRET_KEY` literals | A | reachable only under `DEBUG` or during a build; otherwise a `RuntimeError` refuses to start | none | PASS |
| `ph_host/settings.py:238` | `DEPARTMENT_EOD_SOURCE` default `synthetic` | B | env var; the safe default is at the deployment that needs it | none | PASS — and see §3 |

### QA tooling and configuration

| File:line | Value | Class | Correction | Verdict |
|---|---|---|---|---|
| `audit_accessibility.py:48` | `TAB_STOPS = 45` | C | none — a walk bound in a dev tool | PASS |
| `audit_accessibility.py:99` | `outlineWidth >= 1` | C | none — a focus-ring probe | PASS |
| `audit_accessibility.py`, `probe_contrast.py` | `timeout=300`, `127.0.0.1:{port}` | C | none — local dev server | PASS |
| `verify_uiux_deploy.py:16` | `SITE` | — | §1.3 | **REVIEW → corrected** |
| `verify_uiux_deploy.py:20-36` | credential handling | A | reads `~/.eod_secrets/…`, outside the repo; prints no password | PASS |
| `test_ph_task_write.py:62-63,220` | `"2026-12-09"`, `"2026-12-11"` | C | none — fixture rows | PASS |
| `test_ph_task_write.py:27,183,190` | `TEAM = 18`, `team_id=19/99` | C | none — fixture ids, 99 deliberately absent | PASS |
| `test_department_eod_views.py:248` | `source_staff_ids=(85, 122, …)` | C | none — fixture copy of the registry | PASS |
| `test_department_eod_views.py:33` | `SECRET_KEY="…not-a-real-key"` | C | none | PASS |
| `.gitignore`, `.vercelignore` | `node_modules/`, `07_Evidence/` | A | none — these **exclude** credentials and ids | PASS |

---

## 3. Are the figures on screen real?

**Verified live data. Not synthetic.** This mattered: the host defaults
`DEPARTMENT_EOD_SOURCE` to `synthetic` (`settings.py:238`), and
`04_Build/department_eod/synthetic.py` can produce a complete, plausible set
of invented submission records.

The production variable is **Secret type and cannot be read**, so the mode was
established from the running site instead, which is better evidence:

| Check | PH validation tab | DM department panel |
|---|---|---|
| `synthetic.BANNER` on the page | absent | absent |
| Distinct work dates rendered | **17**, 2026-11-17 → 2026-12-10 | 4, to 2026-12-11 |
| `synthetic.WORK_DATES` | `2026-12-07`, `2026-12-04`, `2026-12-03` — three only | same |
| Dates confined to the synthetic set | **no** | **no** |
| Verdict | **LIVE** | **LIVE** |

The synthetic module cannot produce 17 work dates or a 2026-11-17 row, and it
stamps an unsuppressable banner on every reading. Neither is present.

DM reports **145 rows across 10 dates**, source `FRESH`, read from the
department's own workbook — not 129, which was yesterday's figure. The sheet
grew by a day's work.

---

## 4. Pre-existing values this audit did not clear

Outside the audit window, so they do not affect the branch's daily pass.
Recorded because an audit that reports only what is convenient is not an
audit.

| File:line | Value | Why it fails D7 | Status |
|---|---|---|---|
| `04_Build/department_eod/views.py:511` | `MIN_REFRESH_SECONDS = 90` | An operational limit in code, not in `CONTRACT.md`'s `blos_keys`. The reasoning is documented in the comment above it; the value is still a literal. Landed in `07ae9b0`, 2026-12-10 | **REVIEW** |
| `04_Build/department_eod/contracts.py:97` | `source_staff_ids=(85, 122, 136, 325, 356)` | Five real staff ids in committed code | **REVIEW** |
| 12 tracked files, incl. `ph_sheet.py:50` | real spreadsheet ids, e.g. Team 18's `SHEET_ID` | CLAUDE.md: "Never commit … spreadsheet ids" | **REVIEW** |

**The branch under audit added none of these.** Searched every known
spreadsheet id against the full `5e8c1f8..HEAD` patch text: **0 occurrences.**
Each needs a decision rather than a quiet refactor — moving a pinned sheet id
changes what the code reads, and that is not an audit's call to make.

---

## 5. KPI trace

Every card on every tab, to its source column and its arithmetic. No KPI
result is a literal anywhere in the module.

### `15-00 EOD Validation` — `ph_kpis.validation_kpis`

| Card | Source column | Calculation |
|---|---|---|
| Employees | `Employee` | count of distinct non-blank values |
| Validation records | — | `len(rows)` in view |
| Assigned tasks | `Tasks in scope` | `total_of` — sum, blanks counted apart |
| Claimed done | `Claimed done` | `total_of` |
| Verified completed | `Verified completed` | `total_of`; warns when claimed > 0 and verified = 0 |
| Evidence provided | `Evidence provided` | `total_of` |
| Evidence checked | `Evidence checked` | `total_of` |
| Overdue | `Overdue` | `total_of` |

`total_of` (`ph_kpis.py:158-175`) sums one named column and counts `blank` and
`unreadable` separately. A column not stated on every row reports
**NOT STATED**, never `0` — the rule CLAUDE.md sets. Claimed and verified are
separate columns and are never equal by assumption; provided and checked
likewise.

### The other five tabs — `ph_kpis.SPECS`

Each `TabSpec` names only columns the worksheet really has:

| Tab | Totals, each from the column named | Distributions |
|---|---|---|
| `Today's Assignments` | none — one row per task, so no totals are claimed | `Verification Result`, `Employee Sheet Visibility`, `PostgreSQL Status` |
| `09-00 Assignment QA` | `Total Tasks in Scope`, `New Assignments Today`, `Open Actionable Tasks`, `Overdue Tasks` | `Assignment QA Result`, `Feed Health` |
| `Escalation History` | none | `State`, `Tier`, `Trigger` |
| `EOD Summary` | `Assigned Task Count`, `Claimed Done`, `In Progress`, `Blocked`, `Proof Provided Count`, `Missing Proof Count`, `Total Reported Hours` | `Timeliness`, `EOD Submission Status`, `Validation Result`, `Evidence Verification` |

Scope is computed **after** `access.narrow`, so a reader's totals describe only
the rows that reader may see. Every card names its own span ("on this date" /
"across N dates"), because a total summed over several work dates is not
today's total.

**No `PASS`, `FAIL` or `REVIEW` is issued anywhere.** Asserted by
`test_the_overview_issues_no_pass_and_no_score` and
`test_no_pass_fail_or_review_is_invented`.

---

## 6. Regression tests added

11, in `06_QA/tests/test_sidebar_navigation.py`.

| Test | Pins |
|---|---|
| `test_every_department_offered_is_actually_drawn[1,2,4]` | renders the **deployed** `_nav.html`; every offered department is drawn |
| `test_the_departments_heading_is_drawn_for_a_single_department` | the list keeps its heading, so its items belong to something |
| `test_the_hidden_list_defaults_to_the_registry_flags` | unset store = today's behaviour |
| `test_the_store_overrides_the_registry_flag` | an operator can reveal or hide without a deploy |
| `test_an_empty_store_value_hides_nothing` | explicitly empty is a decision, not a missing setting |
| `test_an_unknown_slug_raises_rather_than_being_skipped` | a typo cannot silently leave a department on display |
| `test_the_navigation_honours_the_store_not_the_flag` | the switch reaches the sidebar from the store |
| `test_no_host_template_carries_a_multiline_django_comment` | the `{# #}` trap, now guarded in the host templates too |

**The two render-level tests were poison-tested.** With `|length > 1` put
back they fail, and fail **only** for the single-department case — so they
test the defect and not the template's existence.

---

## 7. Suite

```
7762 passed, 49 skipped, 2 failed    (06_QA/tests, 2m06s)
```

The 2 failures are the pre-existing live-Google checks, unchanged by this
work and failing before it:

- `test_dm_matches_utharsika_tabs.py::test_the_reference_still_matches_the_live_team18_sheet`
- `test_live_team18.py::test_every_url_comes_from_the_registry_and_none_is_composed_by_hand`

`06_QA/test_ah_automation.py` and `test_ah_dual_scheduler.py` cannot be
collected at all without `ah_sheets.json`, which is git-ignored. Pre-existing
and unrelated; stated so the suite figure is not read as the whole repository.

---

## 8. Scope and limits of this audit

- **Read-only against every source.** No production data was modified. No
  database was written. No Google workbook was written.
- **Window is `5e8c1f8..HEAD`.** `ph_kpis.py`, `ph_tabs.py`, `ph_present.py`
  and `access.py`'s scope engine were **read** to trace the KPIs (§5) but are
  outside the window; findings in them are reported in §4 and not counted
  against the branch's daily pass.
- **BLOS itself is not verified, because there is nothing to verify against.**
  No module in this repository opens an HTTP client against a BLOS endpoint.
  `CONTRACT.md` §1.5 states this; this audit does not weaken it. **A listed
  key is a naming contract and a store, not BLOS compliance.**
- The D7 daily pass claimed here is **0 new hard-coded business values after
  `4a5bb44`**, evidenced by the line-numbered table in §2 — not by assertion.
