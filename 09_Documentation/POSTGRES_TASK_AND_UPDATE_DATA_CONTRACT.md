# PostgreSQL task-and-update data contract

Phase A deliverable. Database-first contract for the Yarl PH EOD Validation
System, verified read-only against `order_management_copy` on 2026-11-05.

**Headline:** the premise "employee daily assignments and updates are stored
in PostgreSQL" is **largely true** — assignments fully, updates partially —
and the long-standing B-01 blocker is now **substantially corrected** (see
§4). The pilot team's My Work sheets **are** read into Postgres via the
Supabase feed; the gap is that four of five members have entered no status
updates, which two independent systems confirm.

---

## 1. Task assignment records — `staging_ai.person_board_post`

The authoritative assignment table. One row per assigned task.

| Column | Type | Business meaning | Null handling |
|---|---|---|---|
| `post_id` | bigint | Task id. Sheet reference is `'BP-' || post_id` | PK, never null |
| `staff_id` | integer | Assignee (joins `ph_holder_staff_map.staff_id`) | never null |
| `priority` | text | URGENT / TASK / … | may be null |
| `text` | text | Task title | never null |
| `detail` | text | Full instruction, incl. enumerated listings + acceptance test | may be null |
| `due_on` | date | Deadline | may be null |
| `created_at` | timestamptz | Assignment time (day boundary via `AT TIME ZONE 'Asia/Colombo'`) | never null |
| `created_by` | text | Assigner; `LEAD_REVIEW_MIRROR for post <id>` flags mirrors | may be null |
| `owner_bot` | text | PH / Prime / EOD | may be null |
| `closed_at` | timestamptz | Close time — **NOT proof of employee completion** | null = open |
| `close_note` | text | Closure cause (classified by `rules.classify_closure`) | null when open |

**Join key rule:** `person_board_event.item_id = 'BP-' || person_board_post.post_id`.
The post's `source_ref` is **not** the sheet reference and must not be used.

**Update frequency:** continuous; bot/SQL-generated. **Verification:** 913
rows for the pilot team over 2026-10-24 → 2026-11-05.

---

## 2. Employee updates — three layers, decreasing completeness

Employee My Work updates reach Postgres through three distinct objects. **No
single table holds every Sheet field**, so the collector reads the task
system first and treats the Sheet only as a gap-filler.

### Layer 1 — `staging_ai.person_board_event` (change events: columns A/J/K)

| Column | Sheet mapping | Business meaning |
|---|---|---|
| `staff_id` | — | **actor** of the update (guard: must equal the task owner) |
| `item_id` | — | `'BP-' || post_id` |
| `progress` | **column A** | status: DONE / 50% / STARTED / BLOCKED / OK … |
| `note` | **column J** | employee note |
| `proof` | **column K** | proof link |
| `action` | — | bot classification (CLOSED_WITH_PROOF, DONE_NEEDS_PROOF, …) |
| `at` | — | **poller instant, not the employee edit time** (~31-min cadence) |

**This is the only queryable home of the A/J/K values.** It is a *change log*:
a row is written only when the poller sees a change in column A.

**Pilot-team coverage (verified):** rows exist for **staff_id 136 only** —
63 events, all with a column-J note, **none with a column-A status or a
column-K proof**. Members 85, 122, 325, 356 have **zero** event rows.

### Layer 2 — `staging_ai.v_mywork_day_record` (structured EOD submission)

Parsed EOD "problem card": `status, codes, problem, validation, how_behave,
llm_used, llm_output_ref, human_change, outcome, proof_ref, proof_kind,
how_work, roi_line, handoff_next, handoff_owner`, keyed by `day_sl, staff_id`.

**Pilot-team coverage (verified):** **0 rows** for all five members on both
2026-11-04 and 2026-11-05. For comparison, **19 other staff submitted a day
record on 2026-11-04**, so the view works — the pilot team simply did not
submit.

### Layer 3 — `staging_ai.person_eod_daily` / `eod_task_alignment_daily`

Pre-aggregated per-day per-staff counters (`items`, `updated`,
`done_with_proof`, `blocked`, `score`, `basis`; and the alignment counters).
Displayed for reconciliation only — **a bot's own figures, not approved
scoring**.

---

## 3. Sheet-sync infrastructure — the pipeline IS live for the pilot team

The `mywork_*` and `ph_sheet_link` tables show the Sheet→Postgres sync is
operating for all five members.

### `staging_ai.ph_sheet_link` — each member's individual sheet

Confirmed individual PERSON sheets for all five (IDs match those listed in
task BP-63089):

| staff_id | name | sheet id (head) |
|---|---|---|
| 136 | Utharsika | `1idfoltMGNWVFcHg…` |
| 85 | Arudchelvi | `1UMIF_25hv_Cf_ch…` |
| 122 | Abinayaa | `1A7lOUxmVohBEMFb…` |
| 325 | Jathisha | `1mrRQluoZA2sbXJH…` |
| 356 | Yathushan | `1byo7xDtp2BW8y-5…` |

The old shared "PH" sheets are tagged `RETIRED 2 Nov 2026 - one sheet per
person (MDI-20261102-01)`.

### `staging_ai.mywork_sheet_state` — read health (verified 2026-11-05 11:20)

| staff_id | read_state | last_read_status | last_read / last_ok |
|---|---|---|---|
| 85, 122, 136, 325, 356 | **OK** | `OK UPDATE@A REF@C` | 11-05 11:20 (all) |

**All five sheets read successfully.** `down_since` is NULL for every one.
`mywork_sheet_day` confirms `had_ok_read = true, was_broken = false` for all
five today.

---

## 4. Correction to blocker B-01

**Earlier statement:** the employee claim channel is "unreadable" for four of
five members; we "cannot tell whether work was claimed".

**Corrected, evidence-based statement:**

1. The sheets **are** read into Postgres by the Supabase feed — `read_state =
   OK` for all five at 11:20 on 2026-11-05. The feed has its own access; the
   fact that the *operating Google account* lacks Drive viewer access does
   **not** stop the data reaching the database.
2. The absence of `person_board_event` rows for four members is therefore
   **not** an unread-sheet problem. It means those members entered no
   column-A status change for the poller to capture.
3. `v_mywork_day_record` independently confirms **0 structured EOD submissions**
   for all five on 04–05 Nov, while 19 other staff submitted on 04 Nov.
4. Task BP-63089's EOD-bot dry run independently reports the same: 136 PARTIAL
   (6/39 updated, 0 with proof); 122/85/325/356 MISSING (0 updated, 0 proof).

**Net:** three independent systems agree the pilot team has **near-zero column-A
updates and zero proof** for 04–05 Nov. This is now a positively-evidenced
finding about employee submission, not merely an access gap.

**Update — B-01 is now FULLY RESOLVED for verification.** The actual sheets
*can* be read directly by `sheet_id` through the authorized Drive connector,
even though they do not appear in a Drive search. On 2026-11-05 all five were
read this way. The authoritative row-level finding:

| Member | column A status | column K proof | EOD-bot count on sheet |
|---|---|---|---|
| Utharsika | blank (2 routing notes in J) | blank | 6 of 39 updated |
| Arudchelvi | blank | blank | 0 of 25 updated |
| Abinayaa | blank | blank | 0 of 21 updated |
| Jathisha | blank | blank | 0 of 6 updated |
| Yathushan | blank | blank | 0 of 16 updated |

So the database does **not** hold a current row-level A/J/K snapshot (only
change events), but the authoritative source — the sheet itself — is directly
readable and confirms **no member entered any status or proof today**. See
`05_Validation/2026-11-05_employee_rowlevel_verification.md`.

---

## 5. Identity mapping (Phase A3) — verified, collision-guarded

| Employee | `staff_id` | `staffUserId`/`ph_staff_user_id` | `ph_employee_id` | PH alloc id |
|---|---|---|---|---|
| Utharsika (lead) | 136 | 109 | 77 | 153 |
| Arudchelvi | 85 | 74 | 86 | 151 |
| Abinayaa | 122 | 94 | 87 | 150 |
| Jathisha | 325 | 230 | 101 | 152 |
| Yathushan | 356 | 254 | 114 | 166 |

**Bridge rule:** `ph_allocation_employee.staffUserId =
ph_holder_staff_map.ph_staff_user_id → .staff_id`. **Never** join on a bare
number: `ph_employee_id` 114 is Yathushan, but `staff_id` 114 is Renuha (a
different team's lead). **Actor rule:** a `person_board_event` evidences a
claim only when `event.staff_id = post.staff_id` (defect D-01).

Config confirms scope: `engine_config.eod_pilot_lead_staff_id = 136`
(matches roster lead); no pilot member on `eod_roster_exclusion`.

---

## 6. Known limitations

- **No reliable employee edit timestamp.** `person_board_event.at` is a
  poller instant (~31-min cadence) — an upper bound. Near-15:00 edits are
  reported `AMBIGUOUS_NEAR_BOUNDARY`, never conclusively late.
- **Column A is free text** (66–67 distinct values at capture) — normalised
  by `rules.normalise_claim`, with an explicit `UNPARSEABLE` for anything not
  confidently mapped.
- **101 orphan `person_board_event` rows** reference an `item_id` with no
  matching post.
- The A/J/K values survive only as *change events*; there is no queryable
  current-state table of column A/J/K per row.
