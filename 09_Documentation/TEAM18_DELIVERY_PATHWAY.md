# How a Team 18 task reaches an employee's My Work sheet

Traced read-only against the live `order_management_copy` database and the
five live My Work sheets on **2026-11-16**. Nothing in this document was
written, enabled or submitted.

> Spreadsheet ids are redacted as placeholders: CLAUDE.md forbids committing them.
> The live ids are in the git-ignored `config/team18_mywork_sources.json` and in the Apps Script's Script Properties.

---

## 1. The pathway

```
  Central Task Queue (Google Sheet)
      │  a publisher composes a structured task
      ▼
  staging_ai.fn_task_submit(                          ← THE ONLY DOOR
      p_staff_id, p_text, p_detail, p_priority,
      p_due_on, p_value_gbp_week, p_bot,
      p_author_llm, p_source_ref,
      p_objective, p_objective_how) RETURNS jsonb
      │
      │  "MDI-20261031-16 (MD 31 Oct 2026): ALL staff tasks come through
      │   Prime. This is the door."   — the function's own comment
      │
      │  SECURITY DEFINER. Refuses a staff_id absent from
      │  staging_ai.v_person_canonical, then INSERTs ONE row into
      │  person_board_post with created_by = '<p_bot> via fn_task_submit'
      ▼
  staging_ai.person_board_post            ← the single authoritative queue
      │                                     16,419 rows, 25 live producers
      │  12 BEFORE INSERT triggers, all enabled:
      │    trg_board_post_a_two_objectives  MD-094 Q19, MD-095 Q20
      │    trg_board_post_content_gate      MD-067 Q1–Q4 + content holds
      │    trg_board_post_staff_guard, _author, _owner_bot,
      │    _rule_approval, _one_file, _task_close,
      │    trg_sri_lanka_only, trg_task_gate_log, trg_task_gate_shadow,
      │    trg_board_quality_observe
      │
      │  ⚠ A REFUSED TASK IS STILL INSERTED. The gate sets closed_at = now()
      │    and close_note = 'QUALITY_HOLD%' or 'HELD_BY_PRIME_GATE%'. It has
      │    a post_id, so it looks saved, and it never reaches the person.
      ▼
  staging_ai.task_gate_log (post_id, verdict, rule, reason)
      ▼
  staging_ai.fn_job_person_sheet_feed_v2(p_only, p_dry)
      │  job PERSON_SHEET_FEED — 457 runs, all OK today
      │  cadence observed 2026-11-16: 06:02, 06:41, 07:22, 08:04, 08:46,
      │  09:37  →  roughly every 40 minutes
      │  builds one CSV per person, header:
      │    Updated,Ref,Colour,No,What to do,🔗 Details & data,When,Status
      │  maintains staging_ai.ph_sheet_link(kind='PERSON', ph_staff_id,
      │    ph_name, feed_key, sheet_id)
      │  colour bands from value percentiles (MDI-20261027-19), each band
      │    capped at 10 items (sheet_band_cap_red / _light_red / _amber)
      ▼
  Supabase edge function
    https://<SUPABASE_PROJECT_REF>.supabase.co/functions/v1/ph-sheet-feed
      ?k=<ph_sheet_link.feed_key>
      ▼
  IMPORTDATA in the employee's own My Work sheet
      │  header on row 4; A = MY UPDATE, C = Ref, J = MY NOTE, K = PROOF
      ▼
  the employee sees the task
```

**Feed ownership.** The feed is generated in PostgreSQL by
`fn_job_person_sheet_feed_v2`, served by a Supabase edge function, and
pulled into each sheet by IMPORTDATA. The sheet side is **read-only by
construction** — an IMPORTDATA range cannot be written to, which is why
there is no way to "push" a task into a sheet directly, and why nothing in
this project edits an IMPORTDATA range.

---

## 2. Identity — independently verified

All five sheet references supplied in the brief match
`staging_ai.v_person_canonical.sheet_url` **exactly**, and match
`staging_ai.ph_sheet_link.sheet_id`. Three independent sources agree.

| Staff | Canonical name | Sub-team | Sheet id matches brief | `feed_key` |
|---:|---|---|:---:|:---:|
| 85 | Arudchelvi | Utharsika Team | yes | yes |
| 122 | Abinayaa | Utharsika Team | yes | yes |
| 136 | Utharsika | (is the sub-team lead) | yes | yes |
| 325 | Jathisha | Utharsika Team | yes | yes |
| 356 | SATHIYASIVAM YATHUSHAN | Utharsika Team | yes | yes |

`v_person_canonical` also resolves identities that were previously
unmatched. **This is new information and it changes the escalation chain:**

| Role | Resolved | How |
|---|---|---|
| Tier 1 Utharsika | **136** | `sub_team_lead_staff_id` = 136 for all four members |
| Tier 2 Bietrick | **29** | exact name, and `team_lead_staff_id` = 29 for all five — corroborated twice |
| Tier 3 Arun | 131 "Arunraj", Management | name match only |
| Tier 4 Suman | 277 "suman", Management | name match only |
| Tier 5 Rajiv | 88 "Rajiv", Management | name match only |
| Publisher Sathees | 153 "Satheesvaran", **Operations Manager** | name match plus a fitting role |
| Publisher MD | **still none** | no staff row carries it |
| Tier 3 HR | **still none** | no HR department among the 17 |

Tier 2 is effectively settled: `Bietrick` is the recorded team lead of all
five members, so it is no longer a bare name match. The rest remain name
matches and still need Suman's word.

**Reading a sheet is not the same as attributing work.** These mappings are
good enough to read a feed. They do not authorise a write, a notification,
or an acknowledgement against a named person, and `ph_holder_staff_map`
still has `confirmed_at IS NULL` on all 24 rows (B-07).

---

## 3. What a task must contain

The gate is far more specific than the Phase 1 queue assumed. Read from
`fn_person_board_content_gate`, `fn_board_post_two_objectives` and
`engine_config` on 2026-11-16.

Applies to a new open task with `priority IN ('TASK','URGENT')`:

| Rule | Requirement | Threshold |
|---|---|---|
| **Q1 WHY** | `detail` explains what was found, what it costs or unlocks, and why this person | ≥ **80** characters (`quality_min_why_chars`) |
| **Q2 VALUE** | `value_gbp_week > 0`, **or** minutes/hours saved stated, **or** an honest `NOT_MEASURED` | — |
| **Q3 NO COPY-PASTE** | the same `text` must not already have gone to too many people today | ≥ **3** people (`quality_max_same_text_people`) |
| **Q4 FEW** | a cap on new tasks per person per day | **100000** — effectively off today |
| **Q19 OBJECTIVE** | `objective IN ('OBJ-1','OBJ-2','BOTH')` and `objective_how` ≥ 20 chars | `two_objectives_gate = 'HOLD'`, so active |
| **Q20 HELD SENDER** | the sender must not be held in `task_objective_map` | 4 senders held now |
| content | listing content must be PASS-reviewed in `channel_listing_content`; local-LLM output is blocked | — |
| language | no internal identifiers or table names in staff-facing text | `quality_system_language_regex` |

The priority vocabulary is **URGENT / TASK / NOTICE / INFO** — a kind, not a
ladder. **P0–P3 does not exist in production** and remains unapproved.

`p_due_on` is a `date`, which is finding I-03: a per-task 15:00 cutoff
cannot be expressed on the production row.

---

## 4. What was built

| File | What it does |
|---|---|
| `04_Build/collector/task_delivery.py` | pre-flight mirroring the gate, the submission contract, and the five delivery states |
| `automation/deliver_task.py` | `--template`, `--preflight`, `--matrix`, and a `--submit` that refuses with the approval checklist |
| `06_QA/tests/test_task_delivery.py` | 55 tests |

### The five states

| State | Means | How it is established |
|---|---|---|
| `CREATED` | composed and pre-flighted | the queue's own validation plus `preflight()` |
| `SAVED` | `fn_task_submit` returned a `post_id` | `read_submit_result()` |
| `FEED_PUBLISHED` | saved, open, not held, routed correctly | `verify_saved()` against `VERIFY_SAVED_SQL` |
| `SHEET_VISIBLE` | the BP ref is readable **in the intended employee's own sheet** | `verify_sheet_visible()` |
| `FAILED` | refused id, guard refusal, `QUALITY_HOLD`, or wrong employee | any check above |

**Only `SHEET_VISIBLE` may be acknowledged as delivered.**
`DeliveryMatrix.acknowledged()` returns nothing else, and a test asserts it.

### Pre-flight proven on the real contract

A well-formed task — the one in §6 — returns **no blocking finding**, and
the two rules that need the database were then checked read-only:

* **Q3**: 0 people already have that task text today (limit is 3) → passes.
* **Q20**: the four currently held senders are `CONTENT_DELIVERY`,
  `Prime router`, `^PHP` and `^PH-STOP`. `TEAM18_QUEUE` is not among them
  → passes.

A deliberately bad draft was blocked on `ROUTING` (staff 999),
`PRIORITY` (`P0` is not a production priority) and `SYSTEM_LANGUAGE`
(`staging_ai.person_board_post` in staff-facing text), and warned on
`ACTION`.

### Verification proven against real sheets

Run against the four readable live sheets:

| Case | Result |
|---|---|
| `BP-14892`, which really is on Jathisha's sheet | **SHEET_VISIBLE** — "row 18, kind TASK, due OVERDUE (07 Nov)" |
| `BP-99999999`, absent | `FEED_PUBLISHED` with a re-check note, **not** FAILED |
| the same ref checked on Arudchelvi's sheet | `FAILED` — `WRONG_SHEET` |
| Abinayaa, whose feed reads `Loading...` | `FEED_PUBLISHED` — "a source fault, not a failed delivery" |

---

## 5. The delivery matrix, as it stands

```
  Staff  Employee                 CREATED  SAVED  FEED_PUBLISHED  SHEET_VISIBLE  FAILED
  85     Arudchelvi               yes      -      -               -              -
  122    Abinayaa                 yes      -      -               -              -
  136    Utharsika                yes      -      -               -              -
  325    Jathisha                 yes      -      -               -              -
  356    SATHIYASIVAM YATHUSHAN   yes      -      -               -              -

  acknowledged as delivered: none
```

**This feature is not proven to work.** Every row stops at `CREATED`,
because reaching `SAVED` means calling `fn_task_submit`, which writes to
production `person_board_post` and would put a task on a real employee's
sheet within about 40 minutes.

---

## 6. To prove it end to end

Approvals needed first:

1. **Suman confirms a publisher identity** and the approval is recorded in
   `config/team18_pilot.json` (`approved_by`, `approved_at`). All three are
   currently refused.
2. **Suman approves writing to `person_board_post` through
   `fn_task_submit`** from the Team 18 queue, with an agreed `p_bot` value
   so the rows are attributable. `TEAM18_QUEUE` is proposed.
3. **One named employee agrees to receive the test task.** Jathisha (325)
   is suggested: her feed is healthy and she has the fewest open items (8).
   **Not Abinayaa (122)** — her feed is unreadable, so delivery could not be
   confirmed.

Then, in order:

```
python automation/deliver_task.py --preflight task.json     # no blockers
# run the Q3 and Q20 live checks (SELECT only)
# submit once, with approval, recording the returned post_id
# verify_saved(): open, not held, right staff_id
# wait for the next PERSON_SHEET_FEED run (~40 min)
# re-read the employee's sheet and verify_sheet_visible()
# only then record the acknowledgement
```

The proposed test task, which pre-flights clean:

```json
{"staff_id": 325,
 "text": "Check the five flagged SKU titles and correct any wrong ones",
 "detail": "Five SKUs in your portfolio have titles that do not match the
            current product data, so shoppers see the wrong wattage.
            Fixing them should recover the clicks those listings lose.
            You hold these SKUs.",
 "priority": "TASK", "due_on": "2026-11-17", "value_gbp_week": 45,
 "objective": "OBJ-2",
 "objective_how": "Correct titles raise conversion on traffic we already
                   pay for",
 "bot": "TEAM18_QUEUE", "source_ref": "TEAM18-QUEUE-TEST-001"}
```

---

## 7. Employee updates flowing back

Already covered and unchanged by this work. An employee types into column A
(status), J (note) and K (proof) of their own sheet. Those land in
`staging_ai.person_board_event` keyed on `item_id = 'BP-' || post_id`, which
is what `checks_1500.py` reconciles for the 15:00 EOD report, and what
`checks_0900_mywork.py` reads at 09:00.

Two limits already recorded and still true:

* the sheet carries **no per-task update timestamp** — column B is the feed
  refresh time, one value for the whole sheet — so no update can be proven
  to predate a cutoff (`AS_OF_TIME_NOT_VERIFIABLE`);
* column I is the **system's** status, not the employee's claim. Only column
  A is the employee speaking.

---

## 8. Risks found while tracing

| Risk | Detail |
|---|---|
| **A held task looks delivered** | `QUALITY_HOLD` rows have a `post_id`. Anything that treats "got an id" as success will report false deliveries. `verify_saved()` exists for this. |
| **Colour bands are capped at 10** | `sheet_band_cap_red/_light_red/_amber` = 10 each. A task can be saved, open and correctly routed yet still not appear, if its band is full. Treat absence as "not yet", never as failure, and re-check. |
| **Abinayaa's feed is down** | Reading `Loading...` at 09:22 and again at 10:16. Delivery to her cannot be confirmed at all until it recovers. Not her fault, and not a delivery failure. |
| **Yathushan's `link_sent_at` is NULL** | Every other member's sheet link was recorded as sent on 2026-10-26. His was not. He may never have been formally given the link. |
| **£ amounts are scrubbed** | `fn_staff_text_money_scrub` rewrites `text` and `detail` when they contain `£`. A task quoting money will not reach the employee verbatim. |
| **Q20 can hold our sender later** | A sender whose tasks staff do not finish gets held automatically. If Team 18 tasks go unfinished, `TEAM18_QUEUE` will be held and deliveries will silently stop. Watch `task_objective_map`. |
