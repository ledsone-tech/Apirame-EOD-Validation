# Capability notes — reusable beyond this subfolder

Flagged as **parent-AIOS candidates**. Per the Mini-AIOS guide a local
subfolder asset is not parent truth until the assigned validator approves it,
so these are proposals, not promotions.

---

## C-01 — `staff_id` is not the only employee namespace (HIGH value)

Four employee ID namespaces coexist in the PH estate and **their ranges
overlap**, so a numeric-only join silently misattributes work.

| Namespace | Lives in | Example (Yathushan) |
|---|---|---|
| `ph_allocation_employee.id` | `ph_dashboard` | 166 |
| `staffUserId` / `ph_staff_user_id` | both | 254 |
| `staff_id` | `staging_ai` | 356 |
| `ph_holder_staff_map.ph_employee_id` | `staging_ai` | 114 |

**Proven collision:** `ph_employee_id` 114 is Yathushan, but `staff_id` 114 is
**Renuha**, a different team's lead (evidence `E03_id_collision`).

**Rule to adopt estate-wide:** bridge PH Dashboard to `staging_ai` only via
`ph_allocation_employee.staffUserId = ph_holder_staff_map.ph_staff_user_id`,
then take `.staff_id`. Never join on `ph_employee_id` or on a bare number.

Reusable: any report joining PH Dashboard allocation data to `staging_ai`
work records.

---

## C-02 — A closure is not a completion (HIGH value)

`person_board_post.closed_at` is dominated by **system** closures. Across the
whole board the close-note vocabulary is led by `HELD_BY_PRIME_GATE`,
`HELD_BY_PRIME`, `QUALITY_HOLD (MD-***)`, `SUPERSEDED` and
`WITHDRAWN_BY_PRIME`. A staff close instead usually has a **URL in the close
note** (451 such rows at capture).

`classify_closure` in `04_Build/collector/rules.py` is a reusable classifier
over that vocabulary, returning a class, a reason, a
`counts_for_employee` flag and a confidence level, with unknown notes landing
in `AMBIGUOUS_CLOSURE` rather than being guessed.

Reusable: any productivity, EOD or performance report built on
`person_board_post`.

---

## C-03 — Two timestamp traps in the PH estate (HIGH value)

**`person_board_event.at` is a poller instant, not an edit time.** Thousands
of rows share only a few hundred distinct timestamps on a ~31-minute cadence.
Treat it as an **upper bound** on the employee action, and report a verdict as
ambiguous when the poll interval straddles the threshold you are testing.

**`analytics_listingchange.detectedAt` is a nightly batch.** Every row for a
day carries one identical value (01:30 UTC). It cannot order work within a
day, cannot be compared with a time-of-day deadline, and only ~2 days are
retained.

Reusable: any deadline, SLA or "when did this happen" analysis over these
tables.

---

## C-04 — Attribution by portfolio ownership is not attribution by actor (HIGH value)

`analytics_listingchange.phUserId` is the listing's portfolio owner. There is
no actor column. Reports that count these rows per person are measuring
**activity on a portfolio**, not individual action.

The only actor-linked listing records found are `zsar_zsardraftedit`
(`editedByName`, `editedBy_id`) and `zsar_zsarsectionreview`
(`reviewedByName`, `reviewedBy_id`).

Also: in that change log, **roughly 70% of rows are `Listing status` flips**,
which are stock-driven rather than content work. Counting them as
"optimisations" overstates content work by about 4x. Separate content fields
(Title, Description, Bullet points, Keywords, Main image, Other images,
Specifications, Item specifics, Category) from `Listing status` and `Price`.

Reusable: any listing-optimisation or content-quality KPI.

---

## C-05 — PH tasks carry their own machine-checkable acceptance test (HIGH value)

PH-generated task details include a `HOW WE WILL KNOW IT WORKED:` clause and
enumerate their targets in a fixed pipe-delimited shape:

```
1. eBay | 314230495895 | PCBI300TP | 35 in the warehouse | listing shows 20 | ...
(showing the 8 biggest - 4 more listings are in the same state)
```

This makes outcome verification possible **without inventing a quality rule**:
parse the lines, evaluate the business's own stated target against live state.

`04_Build/collector/verify_listing.py` implements the parser and the check,
with two guards that generalise to any outcome verification:

- **Temporal guard** — if the source-of-truth row was refreshed *before* the
  task was created, the state predates the task and is `PRE_EXISTING`, never a
  pass. (Observed live: the listing feed refreshes ~02:00–03:30 SL while PH
  tasks are issued ~06:16 SL, so naive checks would credit work not done.)
- **Coverage reporting** — details often enumerate only the largest items, so
  always report verified-of-claimed.

Reusable: any "did the fix actually land" verification against a feed.

---

## C-06 — Free-text status columns need a normaliser with an explicit unknown (MEDIUM value)

`person_board_event.progress` (My Work column A) is uncontrolled free text:
66–67 distinct values at capture, including `donr`, `BlOCK`, `IN pr`, `0.5`,
whole EOD paragraphs, pasted email addresses and pasted URLs.

`rules.normalise_claim` maps spelling variants, percentages and
keyword-led notes onto a canonical claim, records the **basis** for every
decision, and routes anything it cannot read to `UNPARSEABLE` so a human
resolves it. The pattern — normalise, record the basis, never guess — is the
reusable part.

---

## C-07 — Existing `staging_ai` engines to reuse rather than rebuild (MEDIUM value)

Before building any EOD or productivity metric, check these first:

| Table | Already provides |
|---|---|
| `eod_task_alignment_daily` | per-day per-staff `tasks_allocated`, `completed_with_proof`, `done_no_proof`, `progressed`, `blocked`, `not_updated`, `due_today_not_updated` |
| `person_eod_daily` | per-day score, basis, sent_code |
| `completion_review` | `proof_present`, `proof_is_link`, `proof_matches_task`, `note_explains`, `on_time`, `proof_reachable`, 0–5 score, verdict, and an **unused `human_verdict`** slot for human grading |

Caveat found in this pilot: coverage is uneven. `completion_review` held 2,958
rows across 56 staff but **zero** for the five pilot members, so presence of
the engine does not imply presence of data for your cohort. Always check
cohort coverage before depending on it.

---

## C-08 — Query gotchas worth publishing (LOW value, high friction saved)

- `person_board_event.item_id` is `'BP-' || post_id`. The post's own
  `source_ref` is **not** the Sheet reference and matches nothing.
- `analytics_listingchange.oldValue` / `newValue` are **jsonb**, so
  `coalesce(col,'')` raises `invalid input syntax for type json`. Cast with
  `col::text` before any string function.
- In `listings.*`, exclude `wrong_sku <> 0` rows; they are bad mappings.
- The ledsone warehouse `updated_at` columns are not UTC.
- A read-only guard must match mutating keywords on **word boundaries**:
  a naive substring check rejects `created_at`, `updated_at` and `close_note`.
