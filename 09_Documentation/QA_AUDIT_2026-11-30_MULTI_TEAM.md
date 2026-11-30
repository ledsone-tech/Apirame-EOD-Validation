# QA Audit — Multi-Team EOD Validation (Teams 18, 19, 22, 23)

**Date:** 2026-11-30 · **Scope:** Utharsika 18 (reference), Thuwaraga 19,
Jubista 22, Jasmini 23 · **Renuha 20 excluded** by the requester
**Type:** functional, integration, scheduler, Apps Script and production-readiness verification
**No credentials, spreadsheet ids or employee proof content appear in this file.**

---

> ## ADDENDUM — 2026-11-30, later the same day
>
> **The verdict below was superseded by the work it called for.** Both
> critical findings are closed, and the system is now operational for all
> four teams under one scheduler. What remains is approvals and identity,
> not code.
>
> | Then (this audit) | Now |
> |---|---|
> | 7 of 17 tabs reachable | **17 of 17** — four runners parameterised |
> | Live publishing BLOCKED | **DONE**, rc=0, read-back verified |
> | Scheduler NOT ACTIVE | **ONE 09:00 task, four teams, `LAST TASK RESULT 0`** |
> | Apps Script NOT VERIFIED | **NOT REQUIRED** — the master has none either |
> | BLOS unknown | **Exists, but has no config endpoint → D7 UNMET** |
>
> **Four further defects were found only by running live**, none of which
> this audit could have caught by inspection:
>
> 1. **Cross-team escalation recipients** — `load_pilot_config()` with no
>    path defaulted to Team 18's config, so **Jubista's Tier-1 escalations
>    named Utharsika, the Team 18 lead**. Fixed; new teams resolve 0 tiers;
>    stale rows cleared.
> 2. **Cross-team ledger leak** — `load_ledger(path=LEDGER)` bound Team
>    18's path at *definition* time, so three foreign run keys were written
>    into **Team 18's production ledger**. Fixed at call time; keys moved
>    to their owners; Team 18 lost none of its 15.
> 3. **Banner mislabelling** — six banners hard-coded "Yarl PH - Team 18",
>    so another team's report was headed Team 18. Fixed, rows rewritten.
> 4. **False `rc=1`** — the orchestrator appended to the same log the
>    `.cmd` redirects into; Windows denied it and turned a 4/4 PASS into a
>    scheduler failure. Separate file, and the write can no longer change
>    the outcome.
>
> **Still open, and owned by others:** the two bridge UPDATEs and
> Mathumathy's department question (Suman); **Neethira Bens, who has no
> `v_staff_directory` row at all**, which makes 6/6 Jasmini unreachable by
> any mapping decision (HR); management sign-off (Suman); D1/D2/D3
> (requester + developer); and BLOS's missing configuration capability
> (BLOS owner).
>
> **Coverage is still partial and is not a full-team PASS:** Thuwaraga
> reports 3 of 6 people and Jasmini 5 of 6, with the remainder shown as
> `NOT VERIFIED` / `alloc <id>` rather than dropped.
>
> Evidence: `CONTRACT.md` §1.9 and §1.10; tests
> `06_QA/tests/test_all_teams_0900.py` (31) and
> `test_multi_team_expansion.py`; suite **2712 passed, 5 skipped**.

## 1. Executive summary

**Verdict: BLOCKED — NOT OPERATIONALLY VERIFIED.**

The three new workbooks are structurally faithful copies and the
*three-source* half of the engine genuinely works for them — proven by a
controlled live write, not inferred from code. But **two defects and one
architectural gap mean no new team can run the full Utharsika workflow.**

Two findings dominate:

1. **CRITICAL, FIXED — cross-team data leak in dropdowns.** All three new
   workbooks offered Utharsika's employees (Arudchelvi, Abinaya, Utharsika,
   Jathisha, Yathushan) in `Central Task Queue` → `Assigned To`, and
   Utharsika/Sathees in `Publisher`. The clearing pass that created these
   books audited **cell values**; a dropdown is **data validation**, so it
   survived. A Jasmini lead would have been offered another team's staff to
   assign work to. Fixed and read back: each team now lists only its own
   live allocation, and `Publisher` lists only `SYSTEM` because no human
   publisher is approved. **The master was not touched.**

2. **CRITICAL, OPEN — only 7 of 17 operational tabs can be populated for a
   new team.** `automation/run_live_checkpoint.py` has **no `--team`
   argument and no `team_profile` import**, and the same is true of
   `write_eod_to_1500_tab.py`, `build_sheet_links_tab.py` and
   `refresh_central_queue.py`. Ten tabs — including `09-00 Assignment QA`,
   `15-00 EOD Validation`, `Late Arrival Reconciliation` and
   `Daily Archive Index` — are reachable for Team 18 only. The expansion
   parameterised the three-source path and left the checkpoint path behind.

A third, non-blocking finding: **no Apps Script is installed on any of the
four workbooks, including the master.** That is *parity*, not a regression,
and is confirmed by evidence rather than by the repo's own claim.

---

## 2. Master workbook inventory

`fetch_sheet_metadata` on the master, 2026-11-30: **39 tabs**.

| Group | Count | Notes |
|---|---|---|
| Operational tabs | **17** | the audited surface |
| `Archive <tab> <date>` tabs | **22** | Team 18 run history, 2026-11-17 → 11-27 |

Spreadsheet properties: time zone `Asia/Colombo`, locale `en_US`,
**0 named ranges**, **0 protected ranges**.

Frozen rows are the structural tell: **4** on the nine banner tabs
(`team18_migration.HEADER_ROW = 4`, data from row 5) and **1** on the eight
header-row-1 tabs (`three_source_report.R_DATA = 2`).

`Source Health` **does not exist** in this workbook. The task brief listed
it; it belongs to the Digital Marketing workbook. Inspection governs.

---

## 3. Three-team workbook comparison

Each new book: **17 tabs, 0 archive tabs, 0 data rows.**

| Check | Thuwaraga 19 | Jubista 22 | Jasmini 23 |
|---|---|---|---|
| Operational tabs present | 17/17 | 17/17 | 17/17 |
| Missing / unexpected tabs | none | none | none |
| Column headers identical | PASS | PASS | PASS |
| Column count / widths | PASS | PASS | PASS |
| Frozen rows + columns | PASS | PASS | PASS |
| Conditional-format rule counts | PASS | PASS | PASS |
| Merged cells, basic filters | PASS | PASS | PASS |
| Data validation present (35 cells, cols C,D,I,L,N) | PASS | PASS | PASS |
| Data validation **values team-correct** | PASS *(after fix)* | PASS *(after fix)* | PASS *(after fix)* |
| Time zone / locale | PASS | PASS | PASS |
| Named / protected ranges match master (0/0) | PASS | PASS | PASS |
| Team 18 names in cell values | **0** | **0** | **0** |
| `BP-` references in cell values | **0** | **0** | **0** |

Two deliberate, documented deviations:

* **22 archive tabs deleted.** They are Team 18 history keyed to a past
  date. Tab indices renumber as a result; **relative order is preserved**.
* **`Team 18 Sheet Links` renamed** to `<Team> Sheet Links`, and the nine
  banner tabs restamped `TEMPLATE - NOT OPERATIONAL`.

One further defect found and fixed: `Publish Requests!L1` carried the
master's live worker heartbeat reading **`LIVE`** — a false operational
claim in an empty book. Replaced with a `NO WORKER` notice.

**Archive capability for the new teams: BLOCKED.** `archive_if_other_date`
lives in `run_live_checkpoint.py` (line ~700), which has no `--team`, so a
new team cannot create or preserve its own archives yet. The workbooks are
writable, so the capability is blocked by the runner, not by permissions.

---

## 4. Apps Script audit

| Item | Finding |
|---|---|
| Apps Script API access | **NOT AVAILABLE.** The stored OAuth token carries one scope, `auth/spreadsheets`. Triggers and project contents cannot be enumerated |
| `.gs` files in the repo | **12**, under `09_Documentation/` (`team18_*.gs`, `dm_*.gs`) |
| Installed on the master? | **No** — evidenced, not assumed |
| Installed on the new books? | **No** |
| Container-bound projects | **NOT VERIFIED** (no API scope) |
| Standalone projects in Drive | 5 found, **none** named for EOD/Team 18; owners `technicaldigitweb`, `mevindigitweblanka` |
| Custom menus / onOpen / onEdit | **NOT VERIFIED** |
| Installable + time-driven triggers | **NOT VERIFIED** |

**The evidence for "not installed" is `06_QA/verify_sheet_structure.py`**, a
purpose-built read-only checker for the things `setupTeam18Sheet` is
responsible for and a copy cannot carry. Run on both books it returns the
**identical** verdict:

> `RESULT: time zone correct but NO protected ranges. Either the setup
> script has not run, or it ran with EDITORS empty in warning-only mode.`

Corroborating: 0 protected ranges and 0 named ranges in all four books.

So the new teams are at **parity with the master**: the master has no
installed script either, and the repo states this in three places
(`CLAUDE.md`, `SKILL.md` ×2). Per the brief, trigger state is reported
**NOT VERIFIED**, not PASS. **No trigger was installed and no scope was
authorised during this audit.**

**Hard-coded Team 18 identifiers that could cause a cross-team leak** — the
`.gs` files carry Team 18 tab names and roster assumptions. They are not
installed anywhere, so they are a latent risk only; installing any of them
on a new team's workbook without parameterising it first would leak.

---

## 5. Windows Task Scheduler audit

All jobs are `Interactive` / `Limited` (`LeastPrivilege`) with
`MultipleInstances = IgnoreNew`.

| Task | State | Trigger | Days | Last | RC | Next |
|---|---|---|---|---|---|---|
| `Team18_Daily_0900_Validation` | **Ready** | 09:00+05:30 | Mon–Fri (62) | 11-30 10:03 | **0** | 12-01 09:00 |
| `Team18_Assignment_QA_0900` | Disabled | 09:00 | Mon–Fri | 11-30 09:00 | 0 | — |
| `Team18_EOD_Validation_1500` | Disabled | 15:00 | Mon–Fri | 11-24 15:00 | 0 | — |
| `Team18_EOD_Reconciliation` | Disabled | 17:55 | Mon–Fri | never | 267011 | — |
| `Team18_Central_Queue_Publisher_0830` | Ready | 08:30 | Mon–Fri | 11-30 08:35 | 3 | 12-01 08:30 |
| `Team18_Central_Queue_Publisher_1745` | Ready | 17:45 | Mon–Thu (30) | 11-27 17:25 | 4 | — |
| `Team18_Publish_Request_Worker` | Running | — | — | 11-27 17:31 | 267009 | — |
| `DM_Assignment_QA_0600` | Ready | 06:00 | Mon–Fri | 11-30 08:35 | 0 | 12-01 06:00 |
| `DM_EOD_Validation_1500` | Ready | 15:00 | Mon–Fri | 11-27 15:00 | **1** | 11-30 15:00 |
| `DM_Dashboard_EOD_1755` | Ready | 17:55 | Mon–Thu | 11-27 17:25 | **5** | 11-30 17:55 |

**Teams 19, 22, 23: ZERO registered tasks.** Explicitly probed and absent:

```
Team19_Assignment_QA_0900 … NOT REGISTERED      Team22_* … NOT REGISTERED
Team19_EOD_Validation_1500 … NOT REGISTERED     Team23_* … NOT REGISTERED
Team19_Daily_0900_Validation … NOT REGISTERED
```

The job names in `collector.team_profile` are **declarations so an
installer can name them**. A declared name is not an installed scheduler.

**Duplicate-writer check: PASS.** Exactly **one** enabled task triggers at
09:00 (`Team18_Daily_0900_Validation`). `Team18_Assignment_QA_0900` **is**
its operation B and was retired into it; the installer refuses to register
while that job is enabled.

**Open conflict, pre-existing:** `DM_Dashboard_EOD_1755` and
`Team18_EOD_Reconciliation` both trigger at **17:55**. Harmless today only
because the latter is Disabled. Both times are approved config, so moving
one is not an engineering decision. **Enabling the 17:55 job before one
time moves walks into Sheets per-minute quota contention.**

**Two non-zero exit codes on DM, unexamined** (out of scope, flagged):
`DM_EOD_Validation_1500` rc=**1** (failed) and `DM_Dashboard_EOD_1755`
rc=**5** (`PARTIAL_WRITE`), both 11-27.

**Interactive-login dependency:** every job runs only while `LED 222` is
logged on. S4U and Highest are unavailable on this host.

---

## 6. Previous-working-day date matrix

`collector.eod_previous_day`, Asia/Colombo.

| Run day | → EOD work date | Expected | Result |
|---|---|---|---|
| Mon 2026-11-30 | Fri 2026-11-27 | Friday | **PASS** |
| Tue 2026-12-01 | Mon 2026-11-30 | Monday | **PASS** |
| Wed 2026-12-02 | Tue 2026-12-01 | Tuesday | **PASS** |
| Thu 2026-12-03 | Wed 2026-12-02 | Wednesday | **PASS** |
| Fri 2026-12-04 | Thu 2026-12-03 | Thursday | **PASS** |
| Mon 2026-12-07 | Fri 2026-12-04 | Friday | **PASS** |
| Sat 2026-12-05 | — | no run | **PASS** (`is_working_day` false) |
| Sun 2026-12-06 | — | no run | **PASS** |

Saturday and Sunday are never read as a previous working day: Monday steps
back to Friday by construction, and the runner exits 3 on a non-working day.

**Holiday calendar: NOT VERIFIED.** `HOLIDAYS` is an empty frozenset and no
approved calendar exists anywhere in the system, so **a public holiday is
treated as a working day**. Recorded as a missing business rule, not
invented.

**Early-completion guard: PASS.** `cutoff_for` is anchored to the work date,
not to `now`, and the 1745 gate refuses before its approved time.

**Team 18's 17:45/17:55 were NOT silently transferred.** They are recorded
in each new config as `value_state: INHERITED_FROM_TEAM18_NOT_INDEPENDENTLY_VERIFIED`
with the reason, because no submission-time study was taken for any new team.

---

## 7. PostgreSQL / PH Dashboard integration

Read-only throughout. Five source health checks returned **OK** for all
three teams on live dry runs: `ph_dashboard`, `order_management_copy`,
`MY_WORK`, `PH_DAILY_REGISTER`, `CENTRAL_TASK_QUEUE`.

| Check | Result |
|---|---|
| Team allocation source | `ph_allocation_employee` in **`ph_dashboard`** (column `"staffUserId"`, camelCase, quoted). **Not** in `order_management_copy` |
| `staff_user_id` vs `staff_id` isolation | **PASS, and it caught a real collision** — Prasath's `staff_user_id` is 163, which is also Tharsika (Jaf)'s `staff_id`. The bridge resolves him to **216** |
| Id bridge | `staging_ai.ph_holder_staff_map`, joined on `ph_staff_user_id` **alone** (`identity_bridge.MAP_SQL`). No name fallback |
| Team filter correctness | PASS — per-team `team_id` from each registry; dry runs returned team-distinct row counts |
| Delivered vs system-held | PASS — held/undelivered excluded and counted separately, never as employee failure |
| PostgreSQL writes | **ZERO.** Every session opened `readonly=True` |

### `config/teams.json` is STALE and must not be used for these teams

Captured 2026-11-09. Verified against the live allocation:

| Person | `teams.json` | **live** | Consequence |
|---|---|---|---|
| Thuwaraga | 122 | **229** | 122 is a **Team 18 `staff_id`** — following it crosses teams |
| Paul Roshan | 49 | **123** | wrong person or none |
| Saranya | 66 | **213** | bridge holds 213 |
| Neethira Bens | *absent* | **273** | a whole team-23 member missing |

The registries were rebuilt from `ph_allocation_employee` instead.

---

## 8. Employee identity and coverage audit

18 candidates checked. **14 resolve on three independent sources**
(bridge on `staff_user_id` + directory + the My Work sheet's own title).
**Zero are management-confirmed** — every `ph_holder_staff_map` row in this
database has `confirmed_by NULL`, and `mapping_confirmed` is `false` on
every registry row, enforced by a test.

| Team | Members (live) | Resolved | Unresolved |
|---|---|---|---|
| Thuwaraga 19 | 6 | **3** | 3 |
| Jubista 22 | 3 | **3** | 0 |
| Jasmini 23 | 6 | **5** | 1 |

### The four unresolved identities

| Team | Employee | `staff_user_id` | Exact source of failure | Required approver |
|---|---|---|---|---|
| 19 | **Thuwaraga (team LEAD)** | 229 | no `staging_ai.ph_holder_staff_map` row for 229 | Suman / PH data owner |
| 19 | Paul Roshan | 123 | no row for 123 | Suman / PH data owner |
| 19 | Mathumathy | 271 | no row for 271; directory puts staff 364 in **Merchandising**, joined 2026-10-12 | Suman / PH data owner |
| 23 | Neethira Bens | 273 | no row for 273; absent from `teams.json` entirely | Suman / PH data owner |

A name match exists for three of them, and was **deliberately not used**:
one EOD in this project has already been attributed to the wrong person
that way. They are excluded from reports and recorded in each registry's
`unresolved_members` with the reason.

### NAME_NEAR mappings — REVIEW, not PASS

| Team | Employee | Bridge | Corroboration |
|---|---|---|---|
| 19 | Tharsika (Jaf) → staff 163 | `NAME_NEAR (Jaffna/Jaf)` | sheet title "My Work - Tharsika (Jaf)" agrees |
| 22 | Illakiya → **Ilakkiya** staff 198 | `NAME_NEAR` (spelling) | sheet title "My Work - Ilakkiya" agrees |

**No production staff mapping was repaired.** Read-only throughout.

---

## 9. My Work sheet integration

All 14 resolved employees' sheets were opened read-only. **14/14 opened,
and 14/14 carry a title naming the sheet's own owner** — the check a bad
lookup cannot fake. Layout verified as the documented contract: tab
`Untitled`, header row 4, `Ref` in column C, `MY UPDATE` in A, `MY NOTE` in
J, `PROOF LINK` in K.

| Check | Result |
|---|---|
| Employee ownership | **PASS** (14/14 by sheet title) |
| Correct URL + worksheet | PASS — from `staging_ai.v_person_links` |
| Column A / J / K readable | PASS |
| Duplicate task ids | none observed in dry runs |
| **Proof-link contents inspected** | **NOT TESTED.** No proof URL was fetched. A link is reported as *provided*, never as *checked* |
| Non-URL evidence | collected by the engine; not separately audited here |

Jubista and three Renuha-team sheets carry extra tabs beside `Untitled`
(`NLED Listings to validate`, `BACKUP v4 21 Nov`); Tharsika (Jaf)'s carries
`Task 1`, `Task 2`. Harmless — readers bind to `Untitled` — but worth
knowing before any programmatic write.

**No My Work sheet was modified.**

---

## 10. EOD validation workflow test results

### What each of the 17 tabs is populated by — the architectural gap

| Tab | Populating runner | `--team`? | New teams |
|---|---|---|---|
| Three-Source 09-00 QA | `run_three_source_checkpoint.py` | **yes** | **PASS** |
| Three-Source 15-00 QA | same | **yes** | REVIEW (not exercised at 1745) |
| Three-Source Task Detail | same | **yes** | **PASS** |
| PH Daily Register Validation | same | **yes** | **PASS** |
| Three-Source Escalations | same | **yes** | **PASS** |
| EOD Summary | same | **yes** | **PASS** |
| Publish Requests | `publish_request_worker.py` | yes | BLOCKED (no approved publisher) |
| **09-00 Assignment QA** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **Today's Assignments** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **Employee Task Updates** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **15-00 EOD Validation** | `run_live_checkpoint.py` + `write_eod_to_1500_tab.py` | **NO** (both) | **BLOCKED** |
| **Escalation History** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **Daily Archive Index** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **Late Arrival Reconciliation** | `run_live_checkpoint.py` | **NO** | **BLOCKED** |
| **Queue Archive** | `refresh_central_queue.py` | **NO** | **BLOCKED** |
| **`<Team>` Sheet Links** | `build_sheet_links_tab.py` | **NO** | **BLOCKED** |
| Central Task Queue | human input + `refresh_central_queue.py` | **NO** | REVIEW (typing works; refresh does not) |

**7 of 17 populatable; 10 blocked on a runner that was never
parameterised.** `run_live_checkpoint.py` carries 8 `team18` bindings and
imports no `team_profile`.

### Stage D — dry runs, per team

| | Thuwaraga 19 | Jubista 22 | Jasmini 23 |
|---|---|---|---|
| Sources OK | 5/5 | 5/5 | 5/5 |
| Identities | 3/6 | 3/3 | 5/6 |
| Three-Source 09-00 QA rows | 6 | 3 | 6 |
| Task Detail rows | 216 | 128 | 243 |
| PH Register rows | 18 | 2 | 10 |
| Escalation rows | 116 | 85 | 169 |
| EOD Summary rows | 6 | 3 | 6 |
| Wrote to Google | **no** | **no** | **no** |

Classifications come from the existing approved schema. **No score, PASS,
FAIL or threshold was invented.**

### Stage E — controlled live write, on a disposable workbook

Target: the out-of-scope Renuha book, via the documented
`staging_spreadsheet_id` override. Team 22's credential file was backed up,
patched, and **restored in a `finally` block**.

| | Run 1 | Run 2 (same date) |
|---|---|---|
| Three-Source 09-00 QA | **+3** | **+0** (~3 rewritten) |
| Three-Source Task Detail | **+72** | **+0** (~128) |
| PH Daily Register Validation | **+2** | **+0** (~2) |
| Three-Source Escalations | **+85** | **+0** (~85) |
| EOD Summary | **+3** | **+0** (~3) |
| Every tab | `written and read back` | `written and read back` |
| Exit code | 0 | 0 |

**Row counts identical after the rerun → duplicate prevention PASS.**
Credential file verified restored (`three_source_enabled=False`,
`staging_spreadsheet_id=None`). **Team 22's own workbook read afterwards
and confirmed still completely empty** — the override did not leak to
production. Test residue was then cleared from the disposable book.

This is the evidence that write, read-back, dedupe and preservation work
for a new team. It does **not** make any team operational.

---

## 11. Historical preservation tests

| Test | Result |
|---|---|
| Master unchanged by the whole expansion | **PASS** — 39 tabs, 22 archives intact, `Team 18 Sheet Links` still named that, 7 tracked tabs byte-identical |
| Master dropdowns unchanged by the leak fix | **PASS** — still list Team 18's own staff |
| Team 18 `15-00 EOD Validation` history | **PASS** — 8 work dates preserved, `PRESERVATION OK` |
| Team 18 idempotent rerun | **PASS** — `+0` rows on 5 tabs; only `Validated At` moved |
| Same-date rerun on a new team | **PASS** (Stage E, `+0` on all five tabs) |
| Historical rows lost anywhere | **ZERO** |

> **Comparison-method caveat worth recording.** An earlier "master changed"
> alarm was a false positive from my own tooling: `get_all_values()` pads
> rows to the grid width while `values_batch_get` trims trailing blanks.
> Normalising both sides showed the master untouched. Compare normalised.

---

## 12. Negative and failure test results

11 cases executed live. **0 FAIL.**

| Case | Result | Evidence |
|---|---|---|
| Unknown team | **PASS** | refused: `unknown team 'team99'; configured: [...]` |
| Team 20 addressable | **PASS** | refused — out of scope, no profile |
| Missing approved BLOS cutoff | **PASS** | `cutoff_for('1755')` refuses rather than assuming |
| Live writes gated per team | **PASS** | all three refuse; dry run only |
| Cross-team workbook destination | **PASS** | 4 distinct workbook ids across 4 teams |
| Env override leaking across teams | **PASS** | team23 ignored the team18 `EOD_THREE_SOURCE_CONFIG` |
| Weekend / Monday→Friday | **PASS** | Sat/Sun not working days |
| Holiday calendar | **NOT VERIFIED** | `HOLIDAYS` empty; no approved calendar |
| PostgreSQL unavailable | **PASS** | reported `OperationalError`, no fabricated result |
| Missing worksheet | **PASS** | `REFUSED_MISSING_TAB` (+ `REFUSED_HEADERS`, `REFUSED_SCHEMA`, `REFUSED_UNREADABLE`) |
| Source gate on db-derived tabs | **PASS** | `DB_DERIVED_TABS` in `run_live_checkpoint.py:136` guards 3 tabs |

Observed live during this work, not simulated:

* **Spreadsheet 403** — the fresh copies were owner-only; `files.copy`
  carries **no permissions**. gspread failed closed with `PermissionError`.
* **HTTP 429 throttling** — a 17-tab × 4-book audit exceeded the
  60-reads/minute/user ceiling and raised `APIError [429]`. Re-run batched
  (`values_batch_get`), which is the documented remedy.
* **Partial write** — `DM_Dashboard_EOD_1755` carries rc=**5**
  (`PARTIAL_WRITE`) from 11-27: the documented exit code exists in the wild.
* **Scheduler disabled** — three Team 18 jobs are Disabled and report so.

---

## 13. Google API permissions and security findings

| Finding | Severity | Detail |
|---|---|---|
| **DM workbook is `anyoneWithLink: writer`** | **HIGH** | Anyone holding the link can **edit** employee EOD data. Pre-existing; **not changed** by this audit |
| Master is `anyoneWithLink: reader` | MEDIUM | Any link holder can read Team 18 employee EOD data |
| New workbooks | **GOOD** | No link sharing. Owner + the automation account only |
| Automation identity ≠ Drive identity | INFO | Drive connector acts as the owner; gspread runs as a different account. A copy inherits neither |
| OAuth scope | GOOD | `auth/spreadsheets` only — narrower than `drive`. Also why Apps Script state is NOT VERIFIABLE |
| Privileged DB role | MEDIUM | `ph_dashboard` is read as `ph_pgsql`, which holds write grants. Session opened read-only; authorisation on record. **Replace with a dedicated read-only role** |
| Secrets in the repository | GOOD | All credentials outside the repo; three new registries added to `.gitignore` **before** being written |

---

## 14. Git and regression evidence

| Item | Value |
|---|---|
| Branch | `feature/team18-three-source-eod` |
| Commits | `18f87cc` (09:00 scheduler status), `d20656b` (multi-team expansion) |
| Remote | `ledsone-tech/Apirame-EOD-Validation` — pushed |
| Full suite | **2669 passed, 5 skipped** |
| New tests | `06_QA/tests/test_multi_team_expansion.py` — 15 |
| **Defect detection proven** | mutation check: re-adding team 20 failed 2 tests, then reverted. The suite also caught a real regression I introduced (`test_no_two_teams_share_a_namespace`) |

---

## 15. D1–D7 / S1–S7 compliance

| Rule | State | Note |
|---|---|---|
| D1 | **NOT SATISFIED** | Requester-authored binary rule with a number and a date, plus named sign-off, is owed on the Developer Dashboard. **Not drafted here** — a generated D1 is a false compliance record |
| D2 | **NOT SATISFIED** | Must be the developer's own words, **no LLM**. Deliberately not drafted. Facts it must name: one engine + `--team`; 7 of 17 tabs reachable; 4 unresolved identities; zero live writes |
| D3 | **NOT RECORDED** | No plan time was logged by 08:30 SL. Record as late; **do not backdate** |
| D4 | **PASS** | Pushed to `ledsone-tech` well before 15:00 SL |
| D5 | **PASS** | No local-only essential code; no secrets committed |
| D7 | **PARTIAL** | No new hard-coded value: the 09:00 trigger reads approved config, and new values are `blos_keys` entries in `CONTRACT.md` §1.9. **But there is no BLOS API** (§1.1) — the store is a committed file, so "retrieved through BLOS" is **NOT SATISFIED** and cannot be, system-wide |
| S2 | **PASS** | Shared engine reused; no runner duplicated |
| S3 | **PASS** | 6 files, ~317 code lines |
| S4 | **PASS** | Mutation-verified |
| S6 | **PASS** | `CONTRACT.md` → 1.7.0 §1.9; `SKILL.md` → §7c |
| S7 | **PASS** | No operational impact claimed. This report's verdict is BLOCKED |

---

## 16. Outstanding blockers and next actions

| # | Blocker | Owner | Needed to clear |
|---|---|---|---|
| 1 | **10 of 17 tabs unreachable** — `run_live_checkpoint.py`, `write_eod_to_1500_tab.py`, `build_sheet_links_tab.py`, `refresh_central_queue.py` have no `--team` | developer | Parameterise them the way `run_three_source_checkpoint.py` now is. **Largest remaining work item** |
| 2 | **4 unresolved identities**, incl. Thuwaraga the team-19 lead | Suman / PH data owner | Create or confirm `ph_holder_staff_map` rows for `staff_user_id` 229, 123, 271, 273. **Never by name match** |
| 3 | 2 `NAME_NEAR` mappings (Tharsika (Jaf), Ilakkiya) | Suman | Human confirmation → `confirmed_by` |
| 4 | **Zero management-confirmed mappings** anywhere | Suman | `confirmed_by` is NULL on every row in the database |
| 5 | Live writes disabled for new teams | requester | Set `three_source_enabled: true` per team; update §1.9 with the record |
| 6 | No scheduler for new teams | requester + developer | Decide shared vs per-team job, then install. **Do not reuse the 09:00 minute** — Sheets quota is per-minute-per-user |
| 7 | 17:55 collision (`DM_Dashboard_EOD_1755` vs `Team18_EOD_Reconciliation`) | approver of the times | Move one approved time before enabling the 17:55 job |
| 8 | `17:45/17:55` inherited unverified for new teams | requester | Measure actual submission times per team |
| 9 | **No holiday calendar** | management | Approve one; until then a public holiday is a working day |
| 10 | `config/teams.json` stale | developer | Rebuild from `ph_allocation_employee` |
| 11 | **DM workbook `anyoneWithLink: writer`** | workbook owner | Restrict to named writers |
| 12 | `ph_pgsql` privileged role for reads | DBA | Provide a dedicated read-only role |
| 13 | D1, D2, D3 records | requester + developer | Author them; not draftable here |
| 14 | DM jobs failing (rc=1, rc=5) | developer | Out of this scope; investigate separately |

### Next actions before production activation

1. Parameterise the four Team-18-only runners (**blocker 1**) — until then
   a new team's workbook cannot show an Assignment QA, a 15:00 EOD, a late
   arrival or an archive.
2. Get the four bridge rows created and the two NAME_NEAR mappings
   confirmed (**2, 3**).
3. Then, per team: enable live writes → one supervised live run → read-back
   → only then consider a scheduled job.
4. Resolve the 17:55 collision before enabling any 17:55 job.

---

## 17. Final status matrix

`PASS` = demonstrated with evidence · `FAIL` = tested failure ·
`REVIEW` = unresolved · `NOT TESTED` · `BLOCKED` = missing permission,
approval or dependency

| Component | Utharsika 18 | Thuwaraga 19 | Jubista 22 | Jasmini 23 |
|---|---|---|---|---|
| Workbook design | PASS | PASS | PASS | PASS |
| Formulas / formatting | PASS | PASS | PASS | PASS |
| Apps Script functions | NOT VERIFIED | NOT VERIFIED | NOT VERIFIED | NOT VERIFIED |
| Apps Script triggers | NOT VERIFIED | NOT VERIFIED | NOT VERIFIED | NOT VERIFIED |
| PostgreSQL integration | PASS | PASS | PASS | PASS |
| Employee mapping | PASS | **REVIEW** (3/6) | PASS (3/3) | **REVIEW** (5/6) |
| My Work integration | PASS | PASS (3 resolved) | PASS (3/3) | PASS (5 resolved) |
| EOD validation logic | PASS | PASS (dry run) | PASS (dry run) | PASS (dry run) |
| Previous-day EOD | PASS | PASS (dry run) | PASS (dry run) | PASS (dry run) |
| Report publishing | PASS | **BLOCKED** | **BLOCKED** | **BLOCKED** |
| Historical preservation | PASS | PASS (Stage E) | PASS (Stage E) | PASS (Stage E) |
| Scheduler registered | PASS | **BLOCKED** | **BLOCKED** | **BLOCKED** |
| Scheduler executed | PASS (rc=0) | **BLOCKED** | **BLOCKED** | **BLOCKED** |
| Full 17-tab workflow | PASS | **BLOCKED** (7/17) | **BLOCKED** (7/17) | **BLOCKED** (7/17) |
| **Overall readiness** | **PASS** | **BLOCKED** | **BLOCKED** | **BLOCKED** |

*Report publishing is BLOCKED rather than FAIL: the write path is proven
(Stage E) and only the per-team enable switch and approval are missing.*

---

## 18. Acceptance

**BLOCKED — NOT OPERATIONALLY VERIFIED.**

Met: zero cross-team data leakage (after the dropdown fix), zero historical
data loss, zero unauthorised database writes, Team 18 regression green.

Not met: the three new teams cannot run the full Utharsika workflow — 10 of
17 tabs have no team-aware runner; four identities including a team lead are
unresolved; no live write or scheduler approval exists.

No production scheduler was activated, no production record modified, and
no employee PASS/FAIL score issued by this audit.
