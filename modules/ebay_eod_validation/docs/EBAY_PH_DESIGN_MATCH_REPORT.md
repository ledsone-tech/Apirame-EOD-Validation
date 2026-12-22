# eBay Task Queue — PH Design Match Report

**Date** 2026-12-04 · **Destination** the existing eBay workbook
`1hpz1ZoQKy6JDmXh4pov9bz-PSadjkxkNMnh46Y9NHrw` (no other workbook was created
or touched) · **Reference** PH `1LBmCkHByjMDVHFTOO1zPKcHB3hu1O8GrqEYDsnDrkUk`

Every value applied was read from the live PH workbook with
`spreadsheets.get` and a full format field mask. Six widths were chosen rather
than read, all six for eBay-only columns PH has no counterpart for; each is
marked `CHOSEN` in `collector/sheet_design.py` with the PH column it borrows
from.

---

## 1. Source and destination tab comparison

| Property | PH Central Task Queue | eBay (now) | PH Publish Requests | eBay (now) | PH EOD Summary | eBay (now) | PH Escalation History | eBay (now) |
|---|---|---|---|---|---|---|---|---|
| Header row | 4 | **4** | 1 | **1** | 1 | **1** | 4 | **4** |
| Frozen rows | 4 | **4** | 1 | **1** | 1 | **1** | 4 | **4** |
| Frozen columns | 0 | **0** | 0 | **0** | 4 | **4** | 5 | **5** |
| Grid columns | 26 | **26** | 12 | **12** | 27 | **27** | 26 | **26** |
| Merges | 2 | **2** | 0 | **0** | 0 | **0** | 0 | **0** |
| Banded ranges | 1 | **1** | 0 | **0** | 0 | **0** | 1 | **1** |
| Basic filter | yes | **yes** | no | **no** | yes | **yes** | yes | **yes** |
| Header background | `#1E3A5F` | **`#1E3A5F`** | none | **none** | `#37474F` | **`#37474F`** | `#1E3A5F` | **`#1E3A5F`** |
| Conditional rules | 42 | **40** | 0 | **0** | 13 | **13** | 25 | **23** |
| Column widths | — | **24/24 match** | — | **10/10** | — | **25/25** | — | **22/22** |

Every structural property matches. The two conditional-rule differences are
deliberate and are itemised in §3.

**Columns.** The queue carries PH's 20 columns in PH's order, with eBay's four
(`Account`, `Marketplace`, `Listing ID`, `SKU`) appended at 21–24 so positions
1–20 are unchanged. The other three tabs carry PH's column lists verbatim:
10, 25 and 22 names respectively. No PH column was renamed, reordered or
dropped.

---

## 2. Exact properties copied

**Layout, per tab** — header row, frozen rows, frozen columns, grid width,
grid height, merges.

**The banner** (the two report tabs only) — row 1 `#1E3A5F` on `#FFFFFF`,
11 pt bold, CLIP; row 2 `#FFFFFF` with `#5B6B7C` note text, 9 pt; row 3 an
8 px spacer; row heights 34 / 30 / 8 / 46.

**Headers** — `#1E3A5F` (or `#37474F` on `EOD Summary`) on `#FFFFFF`, 10 pt
bold, centred, wrapped.

**Data cells** — `#1F2933`, 10 pt, middle-aligned, with PH's per-column
alignment and wrap: identifiers, dates and states centred and clipped; prose
left-aligned and wrapped; `Value £/week` right-aligned. PH leaves six columns
with no alignment at all (`Task Source`, and five on `EOD Summary`); those
were left unstyled too, which is recorded in `UNSTYLED_IN_PH` so the omission
reads as a copy rather than an oversight.

**Column widths** — all 81, by header name per tab. Per tab because the same
header is not the same width everywhere: `Work Date` is 95 px on `EOD Summary`
and 105 px on `Escalation History`.

**Alternating rows** — `#FFFFFF` / `#F5F8FC`, on the two tabs PH bands.

**Conditional formatting** — PH's nine-state palette (`#E6E8EB`, `#EFF1F3`,
`#FFE5CC`, `#FFF7B2`, `#FFF4CE`, `#FCE8E6`, `#E6F4EA`, `#1E8E3E`, `#0B5A26`),
in PH's own `=AND($X5<>"",OR(...))` form, on the four queue state columns and
the two escalation state columns; PH's separate, softer `EOD Summary` palette
(`#ECEFF1`, `#FFEBEE`, `#FFF8E1`, `#E8F5E9`) as plain `TEXT_EQ` /
`NUMBER_GREATER` rules; the overdue, duplicate-Task-ID and provenance-tint
rules on the queue; the source tints and review rules on `Escalation History`.

**Dropdowns** — the system vocabularies, per tab: `Priority` (8),
`Current Status` (12), `Sync Status` (4), `Objective` (3) on the queue;
`Tier` (5), `State` (7), `Employee Completion Review` (7),
`Proof Verified` (4) on `Escalation History`. Strict, with the arrow shown,
as PH has them.

**Number and date formats** — PH sets none anywhere on these four tabs, so
none were set.

**Protected ranges** — PH has none on any of the four, so none were added.
`Rules & Access` keeps the protection it already had, untouched.

---

## 3. Differences that could not or should not be matched

| # | Difference | Why |
|---|---|---|
| 1 | **`Assigned To` and `Publisher` have no dropdown.** PH's are lists of PH staff names. | Copying them would put PH people in the eBay workbook, which the brief forbids. They cannot be replaced with eBay names yet either: the employee identity mapping is UNRESOLVED and no eBay publisher is authorised. A name one character wrong sends a task to nobody — a recorded failure mode — so the columns are free text until the mapping is confirmed in writing. |
| 2 | **2 of PH's 42 queue rules not copied** (40 applied). | They read `=OR($D5="<name>",$D5="<name>",$D5="<name>")` — three PH employees by name. They would never match an eBay row, and copying them would carry staff names across. |
| 3 | **2 of PH's 25 escalation rules not copied** (23 applied). | PH holds rules 21 and 22 twice, as 23 and 24 — an accidental double-add. Applied once. A duplicate changes nothing visually and only makes the next reader ask which is authoritative. |
| 4 | **No banded range on `EOD Summary`.** | PH has none either. Its row tints (`#C9DAF8`, `#FCE8B2`) are per-cell backgrounds applied by a script that bands the tab **by work date**. There is nothing to band on a tab with no rows, and a static band would both differ from PH and fight that colouring later — on the one tab people type into. |
| 5 | **No merges on `Escalation History`.** | PH has none, because Google refuses a merge spanning the freeze boundary and that tab freezes five columns. So this is PH's rule, not a workaround: the banner is merged only on the tab with no frozen columns. |
| 6 | **Banding covers the full data block; PH's stops early.** | PH's own banded range ends at row 10 on the queue and row 25 on `Escalation History` — set once and never extended. The colours are PH's; the range is the whole data block, which is what "extend the same PH formatting consistently" asks for. |
| 7 | **Six widths chosen, not read.** | PH has no `Account`, `Marketplace`, `Listing ID` or `SKU` column. Each takes the width PH gives its nearest equivalent (`Publisher` 130 for the two labels, `Task ID` 115 for the two identifiers), recorded in `EBAY_WIDTHS` with that reason. |
| 8 | **`Escalation History`'s banner text is clipped.** | Matching PH exactly. PH's own banner on that tab sits in unmerged A1/A2 with CLIP, so it is truncated at 150 px there too. Not changed, because the instruction was to match PH and not to guess an improvement. Worth raising separately if the banner needs to be readable. |

---

## 4. Dropdown and validation verification

Read back live after applying:

```
Central Task Queue   4 dropdowns, all matching PH  (Priority 8, Current Status 12,
                     Sync Status 4, Objective 3)
                     Assigned To / Publisher: no dropdown — confirmed
Publish Requests     none — matches PH
EOD Summary          none — matches PH
Escalation History   4 dropdowns, all matching PH  (Tier 5, State 7,
                     Employee Completion Review 7, Proof Verified 4)
```

**One divergence copied on purpose.** PH's `Priority` dropdown offers
`URGENT`, `TASK`, `NOTICE`, `INFO` alongside the four coloured bands.
`collector.queue_rules.PRIORITY_VALUES` — the pre-flight the publisher
actually runs — allows the four bands plus `P0`–`P3`, and does **not** allow
`NOTICE` or `INFO`. So a row can be typed with a priority the sheet offers
and the validator rejects. The dropdown is PH's, verbatim, because the brief
says to match PH and not to change queue business rules here. Which side
should move is a decision for the project owner.

---

## 5. Protected range verification

PH has no protected ranges on any of the four tabs; none were added. The eBay
workbook's existing protection is unchanged — see §6.

---

## 6. Read-back and regression results

A full backup was taken before any write
(`snapshots/2026-12-04/sheet_backup/workbook_04143209`) capturing, for all ten
tabs, values, grid properties, cell formats, borders, merges, banding,
conditional formats, data validations, protected ranges, filters **and
formulas as entered**. `automation/backup_workbook.py` was extended to capture
formats and formulas for this purpose; the earlier backup held values and grid
only.

**The six reporting tabs — compared cell by cell against that backup:**

```
Daily Overview           UNCHANGED   (10 rows, 26 cols)
Assigned Tasks           UNCHANGED   (64 rows, 26 cols)
Activity & EOD           UNCHANGED   (52 rows, 26 cols)
Task Reconciliation      UNCHANGED   (45 rows, 26 cols)
Rules & Access           UNCHANGED   (33 rows, 26 cols)
Task Evidence Details    UNCHANGED   (45 rows, 45 cols)

ALL SIX UNCHANGED across values, grid, formatting, validations and formulas
```

Not by assertion: `automation/apply_queue_design.py` builds every request
against the four target tabs' own `sheetId`, and never names the other six.

**The four new tabs** — read back after applying: all structural properties
match PH (§1), all 81 column widths match, all 8 dropdowns match, and the
conditional-rule forms match (`EOD Summary` 12 `TEXT_EQ` + 1
`NUMBER_GREATER`; the queue 40 `CUSTOM_FORMULA`).

**Tests:** 309 passed. 42 are new, pinning the layouts, the palette, the rule
formulas, the per-tab widths and dropdowns, and the three defects in §7.

---

## 7. Four defects found and fixed while doing this

Recorded because each would have shipped silently and each is pinned by a test.

1. **`Publish Requests` would have refused every row.** It is an interface
   between two programs, not a report. Its Apps Script reads the header from
   `getRange(1, 1, 1, lastCol)` and appends from row 2, and the Python worker
   writes its heartbeat to **L1**. Built with a four-row banner, the script
   reads the title row as headers, finds no `Request ID`, and refuses —
   *"refusing to write a row by guessing column positions"* — and L1 lands in
   the workbook title. A 10-column grid also puts L1 out of bounds. Fixed:
   header row 1, frozen 1, 12 columns, no banner, no formatting. The DM
   project hit this exact bug first and wrote it down, which is how it was
   found here.
2. **`EOD Summary` had the wrong palette and three times too many rules.**
   Assuming the queue's design carried over put 36 nine-state
   `CUSTOM_FORMULA` rules on a tab PH gives 13 plain `TEXT_EQ` rules, in a
   different and softer palette. Fixed to PH's actual 13.
3. **The publish ledger got the wrong dropdown.** `State` is a column on both
   `Escalation History` and `Publish Requests`. Keyed by header name alone,
   the escalation vocabulary (`RECORDED_NOT_SENT`, `SENT`, `RESOLVED`, …)
   landed on the publish ledger, whose real states are `PUBLISH_REQUESTED`,
   `PROCESSING`, `SUBMITTED`, `FAILED`, `REJECTED`. Every row the worker wrote
   would have been flagged invalid, on a tab PH constrains not at all. Fixed:
   dropdowns are per tab, and the apply clears stale rules before setting the
   ones that belong.
4. **`Work Date` would have been given the wrong width.** It is 95 px on
   `EOD Summary` and 105 px on `Escalation History`. A single flat width table
   would have silently given one of them the other's. Fixed: widths are per
   tab, and an unrecorded header raises instead of taking a default.

---

## 8. Still outstanding — not design work

Unchanged by this task, and none of it was worked around:

* **Nothing has been published and nothing can be.** The `TMP-EBAY-` Task ID
  namespace is PROPOSED, so `collector.task_id_namespace` refuses to issue an
  id; no eBay publisher is authorised; the employee identity mapping is
  UNRESOLVED. Each of the three is stated in row 2 of both report tabs, so no
  reader can mistake a dressed tab for a working one.
* **No database write, no scheduler change, no gate bypass.** `KIND:GENERAL`
  remains CLOSED and was not touched.
* **The Apps Script is not installed.** Installing it is a human act.
  §6 of the brief asks for functional verification of Add Task, Edit Task,
  publish-request generation and the rest; none of it can be verified until
  the script is installed and a publisher is authorised, and **PH's own
  `Central Task Queue` says "TEMPLATE - NOT OPERATIONAL" in row 1**, so there
  is no working PH behaviour to compare against for most of it. `Publish
  Requests` is the one that is live in PH (worker heartbeat observed
  2026-12-04T12:49:13+05:30).
* **Four decisions are owed by the project owner:** written approval of
  `TMP-EBAY-` / `MANUAL_ONLY`; the authorised eBay publisher(s) — the
  nominated lead is on record but not yet authorised; per-employee written
  confirmation of Dashboard assignee id → canonical staff id; and 09:00
  versus the built 11:30 morning baseline.
* **One business-rule question raised by §4:** PH's `Priority` dropdown and
  `queue_rules.PRIORITY_VALUES` disagree.

---

## 9. What changed on disk

| File | |
|---|---|
| `collector/sheet_design.py` | new — the PH design as data, with each value's source and each omission's reason |
| `collector/queue_tabs.py` | per-tab `TabSpec`: header row, frozen rows/columns, grid size, header colour, banding, input flag |
| `automation/apply_queue_design.py` | new — dry run by default; refuses a tab with any populated row below its current header row; idempotent |
| `automation/backup_workbook.py` | now captures formats, validations, merges, banding, conditional rules and formulas |
| `tests/test_sheet_design.py` | new — 32 tests |
| `tests/test_queue_tabs.py` | +10 tests for the layouts and the banding/input rules |
| `docs/EBAY_PH_DESIGN_MATCH_REPORT.md` | this report |
