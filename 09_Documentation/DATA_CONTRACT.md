# Data contract

The contract the collector reads and the dataset it emits. Field availability
below is **verified against the live sources**, not proposed.

---

## 1. Join keys — the only safe ones

| From | To | Key | Note |
|---|---|---|---|
| `person_board_event` | `person_board_post` | `event.item_id = 'BP-' || post.post_id` | 4,881/4,982 match. `post.source_ref` is **not** the Sheet ref and matches 0. |
| PH Dashboard employee | `staging_ai` staff | `ph_allocation_employee.staffUserId = ph_holder_staff_map.ph_staff_user_id` → `.staff_id` | The only sanctioned bridge. |
| Task | employee claim | `event.staff_id = post.staff_id` | **Required.** Without it, a lead's update on a member's task is read as that member's claim (defect D-01). |
| Task | live listing | parsed `marketplace` + `ident` + `sku` → `listings.{ebay,amazon}_listings` with `wrong_sku = 0` | `wrong_sku <> 0` rows are bad mappings and are excluded. |

**Forbidden:** any join on a bare employee number.
`ph_holder_staff_map.ph_employee_id` overlaps the `staff_id` range — e.g.
Yathushan's `ph_employee_id` 114 collides with a different person's `staff_id`
114.

---

## 2. Day boundaries

All day arithmetic is `AT TIME ZONE 'Asia/Colombo'`:

```sql
(created_at AT TIME ZONE 'Asia/Colombo')::date = :work_date
```

- **Assigned today** — `created_day_sl = work_date` and not a lead mirror.
- **Carried forward open** — `created_day_sl < work_date` and `closed_at IS NULL`.
  Never counted as assigned today (QA check L05).
- **Closed today** — any close event on the date, regardless of cause. This is
  a workflow metric, **not** a completion KPI.
- **EOD deadline** — 15:00 Asia/Colombo on the work date.

---

## 3. Input fields consumed

### `staging_ai.person_board_post` (task record of truth)
`post_id`, `staff_id`, `priority`, `text`, `detail`, `due_on`, `created_at`,
`created_by`, `owner_bot`, `closed_at`, `close_note`, `objective`,
`value_kind`.

`created_by` carries `LEAD_REVIEW_MIRROR for post <id>`, which identifies
lead-approval mirror rows and the task they mirror.

### `staging_ai.person_board_event` (My Work Sheet write-back)
`event_id`, `staff_id`, `item_id`, `progress` (column A), `note` (column J),
`proof` (column K), `lead_comment`, `stl_comment`, `action`, `at`.

**`at` is a poller timestamp, not an edit time** — at capture, 4,982 rows shared 398
distinct values on a ~31-minute cadence. Treated as an upper bound.

`action` is pre-classified by the bot: `CLOSED_WITH_PROOF`,
`DONE_NEEDS_PROOF`, `PROGRESS`, `BLOCKED_TO_BOT`, `NEEDS_VALIDATION`,
`LEAD_VALIDATED`, `LEAD_REJECTED`, `CHALLENGED`, `ACCEPTED`, `IDEAS_FILED`,
`CHASE`, `LEAD_COMMENT`, `CHALLENGE_NEEDS_REASON`,
`MYWORK_PROBLEM_CARD_MISSING`, `MYWORK_NOT_REVIEWED_BEFORE_REAL_DATA`.

### `staging_ai.ph_holder_staff_map` / `sub_team_member` (identity)
`ph_employee_id`, `ph_employee_name`, `ph_staff_user_id`, `staff_id`,
`staff_name`, `phase_id`, `match_basis`, `confirmed_by`, `confirmed_at`;
`sub_team`, `lead_staff_id`, `source`, `set_at`.

### `ph_dashboard.analytics_listingchange` (listing diff, via slice)
`listingRef`, `marketplace`, `platform`, `accountName`, `sku`, `phUserId`,
`phName`, `teamId`, `teamName`, `field`, `detail`, `oldValue` (**jsonb**),
`newValue` (**jsonb**), `beforeContent`, `afterContent`, `detectedOn`,
`detectedAt`.

Cast jsonb before string functions — `coalesce("oldValue",'')` raises
`invalid input syntax for type json`; use `"oldValue"::text`.

### `ledsone listings.{ebay,amazon}_listings` (live outcome check)
eBay: `item_id`, `sku`, `quantity`, `status`, `updated_at`, `wrong_sku`.
Amazon: `asin`, `sku`, `quantity`, `status`, `updated_at`, `wrong_sku`.

`updated_at` is feed-refresh time and is **not** UTC. Compared against the
task's `created_at` to apply the temporal guard.

---

## 4. Claim normalisation (column A)

`progress` is free text with **66-67 observed distinct values** at capture. `normalise_claim`
maps it to one canonical claim and always records its `basis`:

| Claim | Accepts |
|---|---|
| `DONE` | `DONE`, `Done`, `done`, `donr`, `DONE.`, `Complete`, `Completed`, `Status: DONE`, `DONE Already`, `Already closed`, `RESOLVED`, `100%`, numbered all-DONE checklists, notes opening with `DONE` |
| `IN_PROGRESS` | `IN PROGRESS`, `Inprogress`, `IN PROCESS`, `IN pr`, `STARTED`, `25%`, `50%`, `0.5` |
| `BLOCKED` | `BLOCKED`, `Blocked`, `blocked`, `BlOCK`, `Block`, notes opening with `BLOCKED` |
| `ACKNOWLEDGED` | `OK`, `VALIDATED`, `APPROVE`, `CORRECT`, `READ`, `NO-ACTION` |
| `DISPUTED` | `NOT MY TASK`, `NOT MINE`, notes opening `NOT` / `SUPERSEDED` |
| `CHALLENGED` | `CHALLENGE`, `CHASE`, `change the task` |
| `ON_HOLD` | `ON HOLD`, `Can wait`, `PENDING CLARIFICATION`, `PENDING HANDOVER` |
| `NO_CLAIM` | null or blank |
| `UNPARSEABLE` | pasted email addresses, pasted URLs, narrative text over 40 chars with no leading status keyword |

`UNPARSEABLE` makes the task `AMBIGUOUS` for a human. It is never guessed.

---

## 5. Closure classification

| Class | Matched by | Counts toward achievement |
|---|---|---|
| `SYSTEM_HELD` | `HELD_BY_PRIME*`, `QUALITY_HOLD` | **No** |
| `WITHDRAWN_OR_SUPERSEDED` | `WITHDRAWN`, `SUPERSEDED`, `MERGED*`, `REPLACED BY`, `DUPLICATE OF`, `VOID`, `REMOVED` | **No** |
| `LEAD_REJECTED` | `REJECTED BY LEAD`, `LEAD_DECIDED REJECTED`, `CHALLENGED` | **No** |
| `ADMIN_CLOSED` | `CORRECTED`, `CLEARED`, `REASSIGNED`, `EMAIL FILED`, `CLOSED:` | **No** |
| `LEAD_APPROVED` | `LEAD_DECIDED APPROVED` | Not on its own |
| `STAFF_CLOSE_WITH_LINK` | close note contains a URL | Yes (candidate) |
| `STAFF_CLOSE_NOTE_ONLY` | `LISTING FIX PACK`, `PROOF`, `RESOLVED` | Yes (candidate, medium confidence) |
| `AMBIGUOUS_CLOSURE` | closed with no note, or an unrecognised note | **No**, confidence `none` |
| `OPEN` | `closed_at IS NULL` | n/a |

A system lifecycle class **overrides any DONE claim** (QA TC04b).

---

## 6. Output classes

### Task validation
`VERIFIED_COMPLETED`, `COMPLETED_PROOF_UNVERIFIED`, `COMPLETED_NO_EVIDENCE`,
`IN_PROGRESS`, `BLOCKED`, `SYSTEM_CLOSED`, `WITHDRAWN_OR_SUPERSEDED`,
`AMBIGUOUS`, `NOT_VERIFIED`.

Only `VERIFIED_COMPLETED` sets `counts_as_verified_completion = true`, and it
requires either an independent outcome check that passed, or a staff closure
carrying evidence.

### Outcome check
`OUTCOME_VERIFIED`, `OUTCOME_NOT_MET`, `OUTCOME_PRE_EXISTING`,
`OUTCOME_UNAVAILABLE`. Per listing: `FIXED`, `PARTIAL`, `STILL_HIDING`,
`PRE_EXISTING`, `NO_LISTING_ROW`.

### Timeliness
`ON_TIME`, `LATE`, `AMBIGUOUS_NEAR_BOUNDARY`, `NO_SUBMISSION`, `PENDING`,
`NOT_VERIFIED`.

### Quality
`PASS`, `FAIL`, `REVIEW`, `NOT VERIFIED`. Currently `NOT VERIFIED` for all,
because SRC-E is unreachable. Missing data is never converted to zero.

### Score
`{score: null, display: "NOT AVAILABLE — Scoring policy not approved"}` while
`rules.SCORING_POLICY_APPROVED` is `False`. QA check **L03** fails the run if
a number ever appears while the flag is off.

---

## 7. Retained evidence fields

Per the approved plan's data contract, each task row keeps: `post_id`,
`source_ref`, `staff_id`, `employee`, `created_at`, `created_day_sl`,
`due_on`, `created_by`, `owner_bot`, `is_carry_in`, `is_lead_mirror`,
`mirrors_ref`, `claim{claim,percent,raw,basis}`, `claim_note`, `proof_url`,
`event_count`, `events[]`, `third_party_event_count`, `third_party_events[]`,
`last_event_at`, `closed_at`, `close_note`,
`closure{closure_class,reason,confidence}`, `outcome_check{...}`,
`listing_scope{...}`, `validation`, `validation_reason`,
`counts_as_verified_completion`, `evidence_sources[]`.
