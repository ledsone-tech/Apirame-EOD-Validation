# Digital Marketing: source investigation and architecture

Read-only investigation carried out 2026-11-23 against the live systems.
Every claim below is marked **VERIFIED**, **PROPOSED** or **NOT VERIFIED**,
and a VERIFIED claim names the query or probe that produced it.

No staff name and no spreadsheet id appears in this file. The roster's
names and sheet ids live in `config/dm_mywork_sources.json`, which is
git-ignored, as CLAUDE.md requires.

---

## 1. The supplied "Digital Marketing Summary endpoint" is not one

**VERIFIED — and this changes the design.**

The brief supplies an Apps Script `/exec` URL described as the "existing
Digital Marketing Summary endpoint", said to include access parameters.

What it actually is:

| Question asked in the brief | Answer, with evidence |
|---|---|
| What generates this summary? | Nothing. It is the **My Work task-detail web app** — the page column G ("Details & data") of *any* My Work sheet links to. Its `<title>` is `My Work`. |
| Does it represent all 16 DM employees? | **No.** It is keyed per person. The URL takes `?k=<32-hex key>&p=BP-<post id>`; `k` identifies one employee's sheet, `p` one task. |
| Does it expose sheet links or aggregated information? | Neither. It renders **one task's instructions**. |
| Is it DM-specific? | **No.** It is company-wide and already used by Team 18. |
| Is it backed by Sheets, Apps Script, PostgreSQL? | Apps Script HTML service, rendering client-side. |
| Does it carry an employee identifier matchable to PostgreSQL? | Only indirectly, through `k`, which is a secret, not an identifier. |
| Authorization restrictions? | Yes. Fetched with no `k`, it answers `This link is not valid. Open it again from your My Work sheet.` |

The URL as supplied carries **no query parameters at all**, so it returns
that error. The access parameters the brief refers to are absent.

**This project already knew about this endpoint.** `07_Evidence/fetch_task_details.py`
targets the same deployment, calls `k` "a per-sheet access key", reads it
from a git-ignored file and never writes it into saved evidence. That
file's key is **not present on this machine**, so rendering a task-detail
page is not currently possible for any team, DM included.

**Consequences for the build**

* The endpoint is a **navigation/detail page**, not a primary source and
  not a reporting source. It is not used by the DM adapter.
* **Phase F step 5 ("inspect proof content using authorized access") cannot
  be done today.** It needs a per-sheet key per employee, and holding
  sixteen employees' personal keys is a separate authorisation question
  that nobody has been asked. Evidence is therefore reported as
  `LINK_PRESENT_NOT_INSPECTED`, exactly as for Team 18.
* The deployment id and any `k` value are treated as secrets: they are not
  in this repository, in any commit, in any test fixture or in any log.

---

## 2. Digital Marketing is a department, not a PH team

**VERIFIED.**

* `ph_dashboard.ph_allocation_team` holds **five** teams: 18, 19, 20, 22,
  23. **None is Digital Marketing.** DM therefore has **no PH team id**,
  and `config/dm_pilot.json` sets `team_id: null` rather than inventing
  one. The brief's warning not to assume team 18 was well placed: the
  assumption is not merely wrong, there is no team id to assume.
* `staging_ai.ph_holder_staff_map` has **no row for any of the sixteen**,
  so the `staffUserId` bridge Team 18 resolves identities through does not
  reach DM at all.
* `staging_ai.sub_team_member` has no Digital Marketing department either;
  its nearest entry is `Centralized PPC / Google PPC`.

The authoritative roster source is **`staging_ai.v_staff_directory`**,
department `Digital Marketing`, which returned **exactly 16 rows** — the
headcount the brief states.

---

## 3. The 16 employees

**VERIFIED 2026-11-23.** Sixteen staff ids, carried in
`config/dm_pilot.json`. Sub-teams, from the directory's own `team` column:

| Sub-team | People |
|---|---|
| GOOGLE SHOPPING | 9 |
| SEO | 5 |
| TEC | 2 |

Levels: 11 Senior, 1 Junior, 4 Probationer. Joining dates range from 2019
to October 2026.

Per-employee verification, all sixteen:

| Check | Result |
|---|---|
| In `v_staff_directory`, DM department | 16 / 16 |
| Has tasks in `staging_ai.person_board_post` | 16 / 16, all active in the last 30 days |
| Has rows in `staging_ai.person_sheet_position` | 16 / 16 |
| Has a My Work sheet URL in `staging_ai.v_person_links` | 16 / 16, **16 distinct spreadsheets** |
| My Work spreadsheet opens read-only with the project credential | **16 / 16** |
| Has employee updates in `staging_ai.person_board_event` | **14 / 16** |
| PH Dashboard mapping (`ph_holder_staff_map`) | **0 / 16 — absent by design; DM is not a PH team** |
| Human-confirmed mapping | **0 / 16** |

The two employees with no update events are both October-2026 interns.
They have tasks and sheet positions but have never posted an update. That
is a finding about the data, reported as such — **not** an error, and not
a reason to drop them from the roster.

**Team lead: NOT VERIFIED.** `staging_ai.sub_team_lead` holds five rows,
all Portfolio Holders teams; there is no DM row. One staff id is a
*candidate* (lead of `Centralized PPC / Google PPC` in `sub_team_member`,
and role `LEAD` in the now-retired `website_staff_sheet` registry). The
project rule is never to match on a neighbouring system's role alone, so
`lead.state` is `NOT_VERIFIED` and there is no confirmed recipient for a
DM report.

---

## 4. Data sources, and how much of the engine they let us reuse

### PostgreSQL — `staging_ai` in `order_management_copy`

**VERIFIED.** The sixteen write into **the same tables Team 18 does**.
Every table the brief asked about was checked:

| Table | DM rows | Current to |
|---|---|---|
| `person_board_post` | all 16 active | 2026-11-23 |
| `person_board_event` | 14 of 16 | 2026-11-23 |
| `person_sheet_position` | all 16 | 2026-11-23 |
| `person_eod_daily` | 253 | 2026-11-23 |
| `eod_task_alignment_daily` | 202 | 2026-11-20 |
| `completion_review` | 755 | 2026-11-23 |
| `ph_holder_staff_map` | **0** | — |
| `sub_team_member` | **0** | — |
| `ph_portfolio_item` | not applicable (PH portfolio grain) | — |

This is the largest reuse win in the project: **no schema change and no
new query are needed.** `collector.live_team18`'s SQL is already bound by
`staff_ids`, so it runs for DM unchanged.

`completion_review` already carries verdicts, `proof_present`,
`proof_is_link`, `proof_reachable` and a `score` for DM. That `score` is a
**source field from another engine** and may be reported as such; this
project still issues no score of its own, because no scoring policy has
been approved.

### The sixteen My Work sheets

**VERIFIED by opening all sixteen read-only on 2026-11-23.** Nothing was
written.

The layout is **identical to Team 18's**: header on row 4, columns A–P in
the same order. One difference mattered:

> **Twelve sheets head column J `MY NOTE`; three head it simply `Note` or
> `note`.** Column K is variously `PROOF LINK`, `Proof link` or `Proof`.
> The positions are identical on all sixteen.

Before `collector.mywork_sheet` was widened, those three returned
`LAYOUT_CHANGED` — i.e. **three employees would have been reported as
unreadable every working day over a caption**. The pattern now accepts a
heading whose whole text is the word `Note`, and still refuses
`Lead note`, `Notes & actions` and the like, because guessing which column
is which is what that map exists to prevent. Tests:
`06_QA/tests/test_mywork_header_variants.py`.

Two of the sixteen were mid-refresh when probed (`Loading...` in row 4).
The existing reader already calls that `READ_LOADING` — a source fault,
held, never a finding about the employee. No change was needed.

### Listing / quality tools

**NOT APPLICABLE — verified, not assumed.** DM's actual work (§5) is
Google Ads, PMax, content publishing and SEO. The Narthanan Listing Tool
and the Ramakrishnan CA Tool verify eBay/Amazon listings. Forcing listing
verification onto DM tasks would, as the brief warns, check the wrong
thing. No listing rule is applied to DM.

---

## 5. What Digital Marketing actually does — and the trap in it

**VERIFIED** from `person_board_post` over the 21 days to 2026-11-23.

Real work categories:

* **Google Ads / Performance Max** — "Performance Max today — `<account>`:
  N new winners, N new wasters, N campaigns to review"; pausing ads on
  out-of-stock products.
* **Content publishing** — "Publish ready content: `<SKU>` on Shopify /
  Facebook / Shopify Feed".
* **SEO / organic** — approval of generated tasks for the organic sites.
* **Website content** — copy and traffic-splitting issues.

### The trap

**A large share of what lands on a DM board is a notice about the process,
not work.** In those 21 days:

| `created_by` | Posts | What it says |
|---|---|---|
| `EOD sheet deadline (MD-064)` | **102** (URGENT) | "EOD not delivered by 15:00 today (0 of 3 items updated)…" |
| `Sheet redirect (MD 28 Oct) from Prime Bot` | **62** | "your sheet has an error since 11:50…" |

If an EOD checker counts the EOD alarm as an assignment, then every
employee who was late gains an extra task **for being late**, closing the
alarm reads as completing work, and the team's numbers improve the worse
the day went. The second family is a **source fault** notice, which this
project already holds must never become a finding about a person.

So DM posts are **classified before they are counted**, by `created_by` —
a source field — never by reading a task's wording. The list lives in
`config/dm_pilot.json` → `task_classification`, is marked **PROPOSED**,
and anything not named is **WORK**. That default is deliberate: an
unknown creator producing visible over-counting is recoverable; an unknown
creator silently becoming a "notice" removes real assignments and reports
a person as having nothing to do.

Nothing is dropped. Every classified post is shown on `Today's
Assignments` with its `Post Class` and the `Class Decided By` that
decided it, so each call can be checked and overturned.

Three creators were **deliberately left as WORK** and are recorded in the
config with the reasoning: the "please approve this task" bots (an
approval is a real decision), the "N tasks waiting for your decision"
router, and `Tech` (which creates ordinary work under the same
`created_by`, so classifying the creator would drop real tasks).

---

## 6. Timing: one checkpoint is verified, the other is not

### 15:00 EOD deadline — **VERIFIED**

`MD-064`, quoted verbatim by a live bot in `person_board_post.detail`:

> every item on your sheet needs an update by 15:00 SL each working day —
> DONE with a proof link, a progress note, or why you are stuck.

The enforcing job raises its URGENT post against staff in **several
departments**, Digital Marketing among them. The 15:00 deadline is a
**company rule**, not a Team 18 setting, and transfers to DM on evidence.

*Caveat:* the enforcing job runs at **15:55**, not 15:00. 15:00 is the
deadline; 15:55 is when the breach is posted. A DM EOD checkpoint timed
later than 15:55 would also read the breach notice — which is exactly why
that notice is classified (§5).

### 09:00 assignment cutoff — **PROPOSED, and the evidence is against it**

No management rule for a DM morning cutoff was found in any source. DM
task creation over the 21 days to 2026-11-23, by hour (Asia/Colombo):

```
04  ██                 26      12  █                16
05  ████               51      13  ██████████      134
06  █████              62      14  █                16
07  ███████████████   295      15  █████████       123   <- all 16 people
08  ██                 29      16  ██                26
09  ·                   1      17  █                 22
10  █                  12      18  █                 11
11  ████████          109      19  ████████         112
```

**A 09:00 cutoff would classify the majority of DM tasks as late
arrivals**, and the 15:00 burst touches all sixteen people — i.e. work is
assigned *at the EOD deadline*. Team 18's 09:00 is not transferable.

`config/dm_pilot.json` therefore carries 09:00 as a **starting value for
the conversation with management**, marked PROPOSED, with the contrary
evidence recorded beside it. Every DM tab's note row prints the cutoff it
used **and whether that cutoff is approved**.

---

## 7. Phase J — do not build a DM task publisher

**VERIFIED.** DM already receives tasks from existing bots and database
jobs: `PG job CONTENT_DELIVERY v2`, `Website daily work
(WEBSITE_ITEMS_TO_BOARD)`, `Organic Bot`, `PPC Bot (PMAX daily)`, `Prime
router (COM-023)`, `Tech`, `SEO`, `PMAX-ENGINE`, the `EOD Bot` and others —
all writing into `person_board_post` for these sixteen people.

There is **no DM equivalent of the Team 18 Central Task Queue**, and
building one would be a second publishing pipeline into a board that is
already being written to — the duplicate the brief warns against.

`config/dm_pilot.json` → `publishers.entries` is therefore **empty**, so
`collector.task_queue.resolve_publisher` authorises nobody for DM. The
Team 18 publisher and its two queue schedules are untouched.

---

## 8. Architecture: what was added, and what was not

### Reused unchanged

`live_team18` (SQL, `LiveDb`, `read_mywork_live`), `mywork_sheet`,
`checks_0900_mywork`, `checks_1500`, `assignment_facts`, `late_arrivals`,
`escalation`, `feed_health`, `source_gate`, `history_block`,
`sheets_team18` and the whole rules engine. **The DM path copies none of
it.**

### Added

| Module | What it does |
|---|---|
| `collector/team_profile.py` | The team registry. Every Team-18 literal that was spread across eight files — config path, sources path, ledger, run-key prefix, credential pointer, log name, scheduled-job names — moves here as a profile. Team 18's values are reproduced **exactly**, and a test fails if they drift. |
| `collector/dm_roster.py` | The sixteen, reconciled across the tracked config (ids) and the git-ignored sources file (names, sheet ids). An employee with no sheet is **reported, never skipped**. |
| `collector/dm_sources.py` | The roster→reader bridge, DM's own database pointer, and the post classifier of §5. |
| `collector/dm_workbook.py` | The eight-tab structure of the DM workbook. A description; it writes nothing. |
| `collector/workbook_guard.py` | **One team, one workbook, checked before anything is written.** |
| `automation/run_dm_checkpoint.py` | `--status` and `--preview`. **No `--live` flag exists in this file.** |

### Changed

| File | Change | Effect on Team 18 |
|---|---|---|
| `collector/checkpoints.py` | `settings()` gained an optional `team=`, and the cache is keyed by team. | **None.** `settings()` with no argument still reads `config/team18_pilot.json`. Tested. |
| `collector/mywork_sheet.py` | Column-J pattern accepts a heading whose whole text is `Note`. | **None.** Team 18's `MY NOTE` matches as before. |
| `.gitignore` | Added the DM sources, ledger and delivery paths. | None. |

### Cross-team isolation

Two guards, at two levels:

1. **`team_profile.load_profiles()`** refuses a registry in which two teams
   share a config file, sources file, ledger, run-key prefix, credential
   pointer, log name or scheduled-job name. Checked at load, not at the
   first collision.
2. **`workbook_guard.assert_target()`** refuses any write aimed at a
   workbook that is not this team's own, *before the writer exists*. Where
   the target is another configured team's workbook it says so in those
   words. Error messages carry a truncated id, never a whole one.

Run keys are prefixed per team — `DM:ASSIGNMENT_0900:2026-11-23` versus
`TEAM18:ASSIGNMENT_0900:2026-11-23` — so one team's run can never mark the
other's checkpoint as taken.

25 tests in `06_QA/tests/test_cross_team_isolation.py` cover this,
including both directions, a hand-typed `--sheet-id`, an environment
override, two teams on one workbook, and the fact that the two rosters
share nobody.

---

## 9. Status today

**Verified working, read-only, nothing written:**

* `run_dm_checkpoint.py --status` — roster 16/16 resolved, isolation OK,
  and it names its own blockers.
* `run_dm_checkpoint.py --preview --checkpoint 0900` — read all sixteen
  sheets live and the task database, and rendered the eight tabs locally.
  First run, before the DM database pointer existed: 56 employee updates,
  and the four database-derived tabs correctly **HELD** rather than
  written empty. Second run, pointer in place: **101 real DM posts** and
  **62 employee updates**. `wrote_to_google: false` on both.

### The DM workbook — created 2026-11-23, structure only

Created on the account owner's go-ahead by
`automation/create_dm_workbook.py --create`. **Eight tabs, a title row, a
note row and a header row each. Zero employee data rows.**

The creator uses the **Sheets API's own `spreadsheets.create`**, not
`gspread.Client.create`, which posts to Drive and returns 403 against this
project's token — its scope is `auth/spreadsheets` and nothing wider. The
whole workbook goes up in one request, so there is no half-built
intermediate state, and there is no `open_by_key` anywhere in the file, so
no code path reaches an existing spreadsheet. A test parses the module
(rather than grepping it) and fails if one appears.

Verified read-only after creation: 8/8 tabs present, every header row
exactly as specified, 3 frozen rows each, 500 rows reserved, **0 employee
data rows**, locale `en_GB`, timezone `Asia/Colombo`.

The id is in `~/.eod_secrets/dm_delivery.json`, outside the repo, beside
the same read-only `dsn` the Team 18 checkpoints already use on this
machine. That pointer is copied, not newly granted, and `LiveDb` opens the
session READ ONLY. DM gets its own file rather than sharing Team 18's
because that file also carries a workbook id, and one shared file is how
one team's report lands in the other team's book. `enabled` is `false`.

**Cross-team isolation, proven against the two real workbooks:**

```
distinct targets OK: {'team18': '...sM_jwk', 'dm': '...f6-HCg'}
dm     -> team18 book : REFUSED  "refusing to write the Digital Marketing
                                  report into the workbook configured for
                                  team 'team18'"
dm     -> dm book     : accepted
team18 -> dm book     : REFUSED  "refusing to write the Utharsika Team
                                  (PH team 18) report into the workbook
                                  configured for team 'dm'"
team18 -> team18 book : accepted
```

**Blockers remaining before a DM checkpoint can be scheduled** (printed by
`--status`) — both are management decisions, not engineering:

1. The morning assignment cutoff is **PROPOSED**, and the arrival evidence
   is against 09:00 (§6).
2. The Digital Marketing lead is **NOT VERIFIED**, so there is no confirmed
   recipient for the report.

**Not done, deliberately:** no report row written to the DM workbook, no
scheduled job installed, no task published, no `--live` flag in the DM
runner. Each needs an approval that has not been given.

---

## 9b. The workbook is the Team 18 workbook, for a different team

The project owner asked for the two workbooks to match. They did not, and
the mismatch was not cosmetic.

### The banner is four rows

Team 18 reads **row 1 title, row 2 the NOT VERIFIED note, row 3 BLANK,
row 4 the header, row 5 data.** `automation/style_team18_workbook.py` has
`HEADER_ROW = 4` hard-coded and keys every rule on the text it reads
there.

The DM tabs had a three-row banner. So the styler was reading the header
row as data, and every DM tab fell one row short of every width, wrap,
freeze and conditional-format rule the styler owns. That is why the DM
workbook looked nothing like the Utharsika one despite having the same
tab names: **not a missing stylesheet — an off-by-one.**

### The columns are the Team 18 columns

Each tab's headers were read from the live Utharsika workbook on
2026-11-23 and are reproduced in the same order with the same spelling.
That includes `BP Ref (Phase 2)`, whose caption names a Team 18 project
milestone and which a tidier mind would rename — the styler keys on that
text, and a shared styler is worth more than a tidier caption.

The queue changed most. It had been designed in three clean bands;
Team 18's real order **interleaves** them — `Task ID` is generated, the
next is system-written, then eight a human types. The Team 18 order wins,
and `band_spans()` now returns several runs per band instead of three
blocks. That is the honest picture: colouring `Task ID` as if a lead
should fill it in would have been the lie, not the extra band.

**Every DM addition is appended, never inserted**, so the first N columns
of a DM tab are byte-for-byte the Team 18 tab:

| Tab | Team 18 cols | DM appends |
|---|---|---|
| Central Task Queue | 20 | `Authority Ref` |
| 09-00 Assignment QA | 15 | `Expected By 09:00`, `Missing At 09:00` |
| Today's Assignments | 16 | `Post Class`, `Class Decided By`, `Arrival`, `Minutes After Cutoff`, `Employee Concern` |
| Employee Task Updates | 14 | — |
| 15-00 EOD Validation | 23 | — |
| Late Arrival Reconciliation | 17 | `Employee Concern` |
| Escalation History | 18 | — |
| Daily Archive Index | 9 | — |
| DM Sheet Links | 6 | — |
| Source Health | *(no counterpart)* | 7 |

`Authority Ref` began life beside `Publisher`, where it belongs
semantically, and moved to the end because sitting it there shifted
sixteen Team 18 columns.

`DM Sheet Links` is the counterpart of `Team 18 Sheet Links` — same six
columns, renamed only because the team is. Its link is a `HYPERLINK`
formula, so the spreadsheet id is never text a reader can copy out of
the cell. Team 18 does it the same way.

### One banner definition

The creator and the structure sync had each grown their own `banner()`,
and only the second one got fixed. Both now call `dm_workbook.banner`.
Two copies of a four-row banner is precisely the drift that caused the
problem above.

### Verified

The **Team 18 styler runs against the DM workbook unchanged**, through
`--sheet-id`. It finds all ten tabs and plans 626 formatting requests.
Applied tab by tab — the Sheets read quota counts *requests per minute*
and ten tabs in one pass trips 429, which it did — the tabs come back
with the Team 18 geometry:

| Tab | DM frozen | DM conditional formats | Team 18 |
|---|---|---|---|
| 09-00 Assignment QA | r4 / c4 | 27 | 27 |
| Today's Assignments | r4 / c6 | 45 | 47 |
| Employee Task Updates | r4 / c5 | 36 | 36 |
| 15-00 EOD Validation | r4 / c5 | 18 | 18 |
| Late Arrival Reconciliation | r4 / c0 | 27 | 27 |

`06_QA/tests/test_dm_matches_team18_layout.py` pins the parity as facts
rather than a feeling. The Team 18 column lists are **duplicated into the
test on purpose**: a test that imported them from the module it checks
would pass whatever either said.

## 10. Regression

| Run | Result |
|---|---|
| Baseline, before any DM work | 1550 passed, 5 skipped |
| After the DM work | **1777 passed, 5 skipped** (227 new tests, no regressions) |

The four Team 18 scheduled jobs were untouched and
`Team18_Assignment_QA_0900` completed normally at 09:00:30 on 2026-11-23
(last result 0) while this work was in progress.
