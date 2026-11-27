# BP-589157 — correcting a Digital Marketing task filed under Team 18

**Status: ASSESSMENT ONLY. NOTHING HAS BEEN CHANGED IN PRODUCTION.**

Every figure below was read read-only from
`order_management_copy.staging_ai` on 2026-11-27 between 14:33 and 15:05 SL,
through `mcp_dbhub` and through the `ops_admin` DSN the 08:30 pass uses. No
`UPDATE`, `INSERT` or `DELETE` was issued, and none is proposed for execution
without written authorisation from the account owner **and** the DBA.

---

## 1. What the row says now

| Column | Value |
|---|---|
| `post_id` | 589157 |
| `staff_id` | 51 (Dilaksi, Digital Marketing) |
| `source_ref` | `TEAM18-QUEUE-TMP-DM-0001` — **wrong namespace** |
| `owner_bot` | `TEAM18_QUEUE` — **wrong bot** |
| `created_by` | `TEAM18_QUEUE via fn_task_submit` — **wrong door** |
| `priority` | `URGENT` |
| `text` | `Optimise Wire Connectors Collection Page` |
| `created_at` | 2026-11-27 13:48:08.182468+05:30 |
| `closed_at` | 2026-11-27 14:17:01.719106+05:30 |
| `close_note` | `REJECTED BY LEAD (staff 24): Reason OK` |

The three wrong values are the only thing wrong with it. The employee, the
content, the priority and the timestamps are all correct.

## 2. The task is already closed, and that changes the question

The lead rejected it 29 minutes after it was sent. `PERSON_SHEET_FEED`
(`fn_job_person_sheet_feed_v2`, every 5 minutes, ran at 14:31 SL) only
renders posts with `closed_at IS NULL`, so **BP-589157 is no longer on
Dilaksi's My Work sheet and will not return**, whatever is done to its
`source_ref`.

So correcting the row would not restore a delivery. It would correct a
**record**: who the system says sent the task. That is worth doing for the
audit trail and for every report that groups by team, and it is not urgent.

## 3. What else holds a copy of the wrong values

Four tables carry the identity forward, written by `AFTER INSERT` triggers or
by downstream jobs. An `UPDATE` to `person_board_post` alone would leave all
four disagreeing with it.

| Table | Rows for 589157 | Carries | Written by |
|---|---|---|---|
| `staging_ai.task_gate_log` | 1 | `bot`, `created_by`, `source_ref` — all three wrong values, `verdict = SENT` | `trg_task_gate_log`, AFTER INSERT |
| `staging_ai.task_gate_shadow` | 1 | `owner_bot` | `trg_task_gate_shadow`, AFTER INSERT |
| `registry.mywork_tasks` | 1 | `owner_bot`, `sent_by` | downstream copy |
| `staging_ai.person_sheet_position` | 1 | `item_id = BP-589157`, pos 16, first shown 13:59:01 | `fn_job_person_sheet_feed_v2` |
| `staging_ai.person_board_event` | 1 | `item_id = BP-589157` | the lead's rejection |

`registry.mywork_tasks` also reads `task_state = DONE_BY_PERSON`,
`close_reason = "done by the person"` for this row, which does **not** match
`person_board_post.close_note` (`REJECTED BY LEAD`). That disagreement
pre-dates any remediation and is a separate question for the DBA.

`staging_ai.mywork_expired_task` holds no row for it.

## 4. What the triggers would and would not do

Read from `pg_trigger` on `staging_ai.person_board_post`. Twelve triggers,
and the relevant fact is **which fire on UPDATE**:

- `trg_board_post_owner_bot` — **BEFORE INSERT only.** An `UPDATE` of
  `owner_bot` would not pass the trigger that normally decides it.
- `trg_board_post_content_gate` (MD-067), `trg_board_post_a_two_objectives`
  (MD-094), `trg_sri_lanka_only`, `trg_board_post_one_file` — **BEFORE
  INSERT only.** None would re-run, so **no quality gate would be
  re-applied** and the post could not be re-held by them.
- `trg_board_post_author` — `BEFORE INSERT OR UPDATE OF created_by,
  author_llm`. **This one does fire** if `created_by` is updated. Its body
  only fills `author_llm` when it is NULL, so with `author_llm` already set
  it is a no-op — but it is the one trigger an update of `created_by` would
  touch.
- `trg_board_post_rule_approval`, `trg_board_post_task_close` — `AFTER
  UPDATE OF closed_at`. Not fired by this change, and `closed_at` must not
  be touched.
- `trg_board_post_staff_guard` — `BEFORE INSERT OR UPDATE OF text, detail`.
  Not fired; `text` and `detail` must not be touched.

**Consequence:** updating `source_ref` and `owner_bot` would pass **no gate
and leave no audit event**. There is no trigger-written record that the
correction happened. Any remediation must therefore write its own record.

## 5. Against each thing the brief requires to be unaffected

| Must not change | Would it? |
|---|---|
| `post_id` | No. 589157 is the key and is not in the `SET` list |
| employee assignment | No. `staff_id` untouched |
| task status | No. `closed_at` and `close_note` untouched, and no `AFTER UPDATE OF closed_at` trigger fires |
| task history / audit events | `person_board_event` keys on `item_id = 'BP-589157'`, derived from `post_id`, so it is unaffected. But `task_gate_log` would then disagree with the post unless corrected in the same transaction |
| `person_sheet_position` | No. Keys on `item_id = 'BP-589157'`. Unaffected — and already irrelevant, since the post is closed |
| My Work Sheet delivery | No. Already ended by the rejection, not by this |
| idempotency / duplicate detection | **This is the one that needs care.** See §6 |

## 6. Idempotency is the real risk, and it cuts both ways

The duplicate guard is now `queue_reconcile.sibling_source_refs`: before
every submission the code asks for the row's own `source_ref` **and** the
same task id under every other configured namespace. Verified live:

```
DM-QUEUE-TMP-DM-0001      -> 0 rows
TEAM18-QUEUE-TMP-DM-0001  -> post 589157, closed, staff 51
```

- **If the row is corrected to `DM-QUEUE-TMP-DM-0001`:** the guard finds it
  under the first key instead of the second. Still exactly one row, still
  `ALREADY_SUBMITTED`, still no second task. **Safe.**
- **If the row is corrected and a `TEAM18-QUEUE-TMP-DM-0001` row is also
  left or recreated:** the guard finds two and returns `ALREADY_DUPLICATED`
  — refuses to submit and asks for a human. Safe, but it would block the
  queue row until someone intervened.
- **If the fix had been shipped without the sibling lookup:** the guard
  would have found nothing under `DM-QUEUE-TMP-DM-0001`, read
  `NOT_SUBMITTED`, and **given Dilaksi the same task a second time.** That
  is the failure mode the brief flagged, and it is closed by code, not by
  the remediation.

So the remediation is *not* needed to prevent a duplicate. Duplicate
protection holds whether or not the row is ever corrected. Tests 7, 7a, 7b
and 7c in `06_QA/tests/test_cross_team_publish_identity.py` pin this.

## 7. The options

### Option A — leave it, and record why (RECOMMENDED)

Do nothing to the row. BP-589157 stands as the historical record of a
defect, with this document and `CONTRACT.md` §1.8 explaining it. The code
cannot repeat it, the duplicate guard recognises it, and the 08:30
reconciliation reports it correctly.

- **Cost:** one post in the `TEAM18-QUEUE-` namespace carries a `TMP-DM-`
  id forever. Any report grouping by `source_ref` prefix counts one DM task
  as Team 18's. There is exactly one such post, and its id names the team it
  really belongs to, so the error is self-documenting.
- **Risk:** none. No write.
- **Why recommended:** the task is closed and rejected, so the correction
  buys an audit-trail improvement and nothing operational, while an
  `UPDATE` on `person_board_post` crosses the system's hardest line
  (`CONTRACT.md` §3.1, read-only against every database — enforced by
  `collector.sources.assert_read_only`) and would pass no gate and leave no
  trigger-written audit record.

### Option B — correct the three columns in one authorised transaction

Not for the agent to run. For a DBA, with the account owner's written
instruction, in a single transaction, with `task_gate_log` corrected
alongside so the two cannot disagree:

```sql
-- NOT RUN. Requires written authorisation from the account owner AND a DBA.
-- Run inside one transaction. Expect exactly 1 and 1.
BEGIN;

UPDATE staging_ai.person_board_post
   SET source_ref = 'DM-QUEUE-TMP-DM-0001',
       owner_bot  = 'DM_QUEUE',
       created_by = 'DM_QUEUE via fn_task_submit'
 WHERE post_id    = 589157
   AND source_ref = 'TEAM18-QUEUE-TMP-DM-0001'   -- refuse if already moved
   AND staff_id   = 51;

UPDATE staging_ai.task_gate_log
   SET source_ref = 'DM-QUEUE-TMP-DM-0001',
       bot        = 'DM_QUEUE',
       created_by = 'DM_QUEUE via fn_task_submit'
 WHERE post_id    = 589157;

-- read back BEFORE committing
SELECT post_id, source_ref, owner_bot, created_by, staff_id,
       closed_at, close_note
  FROM staging_ai.person_board_post WHERE post_id = 589157;

COMMIT;   -- or ROLLBACK if either count is not 1
```

`registry.mywork_tasks.owner_bot` / `sent_by` and
`staging_ai.task_gate_shadow.owner_bot` would still read `TEAM18_QUEUE`.
Whether those are corrected too is the DBA's call — they are derived copies,
and one of them (`mywork_tasks.task_state`) already disagrees with the post
for an unrelated reason (§3).

- **Cost:** a production write, in a schema this project is contractually
  read-only against; three derived tables left to decide about.
- **Risk:** low mechanically — guarded `WHERE`, one transaction, read back
  before commit. The real risk is precedent: it establishes that
  `person_board_post` rows get edited, and the next edit may not be this
  careful.

### Option C — withdraw and resubmit

**Rejected, and recorded so nobody proposes it later.** Closing 589157 and
publishing a fresh `DM-QUEUE-` post would create a second
`person_board_post` row for work the lead has already rejected, send Dilaksi
a task that was turned down, and spend a new Task ID. A held or closed post
has no release path and its `source_ref` is spent; the correct response to a
lead rejection is a business decision about the work, not a republish.

## 8. What was actually done, and what was not

| | |
|---|---|
| **Done** | The code defects are fixed and tested (36 cases). The duplicate guard recognises BP-589157 under its legacy reference — verified against production, read-only. The 08:30 reconciliation now reports it as `NEEDS_HUMAN`, "the task was closed before it could be delivered" |
| **Not done** | No row in any database was changed. No new DM task was published. No Google cell was written |
| **Needs a decision** | Option A or B (§7). And separately: whether the rejected work should be re-raised at all, which is the DM lead's call |
