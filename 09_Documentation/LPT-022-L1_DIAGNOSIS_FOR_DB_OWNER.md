# LPT-022-L1 — pinned diagnosis and the one run that finishes it

For the owner of `staging_ai` (`dbhub_mcp` / Prime). Prepared 2026-12-04 by
read-only investigation only. **No production write was made.**

## Why this matters today

`KIND:GENERAL` has been `CLOSED` since **2026-12-04 05:43:18** because
`LPT-022-L1` failed in the 05:40 run. Measured consequence for today:

```
posts created today            147
held on arrival                132      (across 50 people)
  of which SEND_PERMIT CLOSED (KIND:GENERAL)   28
  of which SEND_PERMIT CLOSED (BOT:PRIME)      16   (closed since 25 Nov 05:22)
  of which SEND_PERMIT CLOSED (BOT:TECH)        5
```

`KIND:GENERAL` is listed in `engine_config.send_permit_own_tests_reopen_scopes`,
so **a full self-test PASS reopens it automatically**. No manual permit change
is needed, and none has been made.

## Step 1 — try this first, it costs nothing

**Re-run `TASK_DOOR_SELFTEST`.** `LPT-022-L1` is not a steady failure; it
flips with time of day:

| run | result |
|---|---|
| 2026-12-04 05:40 | FAIL |
| 2026-12-04 03:39 | FAIL |
| 2026-12-04 01:38 | FAIL |
| 2026-12-03 07:27 | **PASS** |
| 2026-12-02 13:09 | **PASS** |
| 2026-12-02 11:07 | **PASS** |
| 2026-12-02 07:01 | **PASS** |
| 2026-12-02 02:54 | FAIL |
| 2026-12-02 00:53 | FAIL |

Every failure is in the small hours; every daytime run passed. The suite has
**not run since 05:40** (normally ~2-hourly), so the door may be shut only
because nothing has re-tested it. A re-run now is the cheapest possible
recovery and needs no code change.

## The headline: this is a self-test artefact, NOT a production delivery fault

Two measurements, both read-only, settle it.

**1. The self-test's posts never persist.** `fn_lpt_case` INSERTs a real row,
but nothing it writes survives:

```
posts with the LPT-022-L1 test text ('Update the title for B0…on Amazon UK') : 0
posts by any promise/selftest/lpt creator                                    : 0
```

So the harness rolls each case back — correct design, it exercises the real
trigger without leaving test tasks on anyone's board. But it means `mirrors`
is counted inside a rolled-back transaction, which is a different context
from a real insert.

**2. The same reviewer mirror works in production, for the same person, the
same morning.** `LPT-022-L1` uses holder staff **79**, reviewer staff **139**.
One hour after the 05:40 run reported `mirrors=0`:

```
BP-712828   created 2026-12-04 06:43:01   to staff 139
            source_ref = LEADREV:712827   batched = 1
            created_by = LEAD_REVIEW_MIRROR for post 712827
```

`batched = 1` and a bare `LEADREV:<id>` source_ref mean this came from the
**new-row INSERT branch** — the very branch the failing runs exercise. It
produced a correct mirror for staff 79 under reviewer 139.

**Conclusion:** reviewer-mirror creation is healthy in production. The
`mirrors=0` result is an artefact of the self-test's own execution context,
not evidence that task delivery is broken. `KIND:GENERAL` — and with it **132
of today's 147 posts, across 50 people** — is being held shut by a test that
cannot observe the thing it asserts, on the branch it happens to take
overnight.

This also means **Step 1 is very likely sufficient today**: it is now past
06:43, so a re-run takes the batch-append path, which has passed every
daytime run on record.

Note: the run `reason` is **not** the discriminator — `DAILY_0530` appears in
both passing runs (12-02 07:01, 12-03 07:27) and the failing one
(12-04 05:40).

## Step 2 — the branch the failure correlates with

`fn_lpt_case` defines the metric:

```sql
SELECT count(*) INTO v_m FROM staging_ai.person_board_post m
 WHERE m.source_ref ~ ('^LEADREV:(.*,)?'||v_id||'(,|$)');
```

So `mirrors=0` means **no lead APPROVE row was created or appended**. The
returned `SENT` means `closed_at IS NULL`, i.e. `v_q IS NULL` — the post was
not held, so the `IF v_q IS NOT NULL … ELSIF …` fell through to the `ELSIF`.

In `fn_person_board_content_gate` the LEADREV path has two branches:

* **batch-append** — `UPDATE … SET source_ref = v_bt.source_ref||','||NEW.post_id`,
  chosen when the reviewer already has an open `APPROVE for <name>:%` row
  **created the same day** and under `lead_review_batch_max` (20);
* **new row** — `INSERT … source_ref = 'LEADREV:'||NEW.post_id`, chosen when
  that row does not exist yet.

The failure window is exactly the window in which **no same-day APPROVE row
exists yet** (before the 05:30 daily jobs have produced one for that person),
so the failing runs are the ones that take the **new-row `INSERT` branch**,
and the passing runs take the batch-append branch. That is the branch to look
at.

## What is NOT the cause — verified against live data, please skip these

For the test's own case (`B01B1J1YL2` → holder staff **79**, reviewer staff
**139**), all five `ELSIF` preconditions are TRUE:

| condition | measured value | result |
|---|---|---|
| `NOT v_direct` | staff 79 department `Portfolio Holders`; `direct_assign_departments` = `Development Team\|Workflow Automation Team\|Technical Team` | true |
| `quality_lead_review = 'on'` | `'on'` | true |
| `v_rev_id IS NOT NULL AND v_rev_lvl IN ('TL','STL')` | `v_rev_id := v_person.review_staff_id` = 139; `v_rev_lvl := v_person.review_level` = `STL` | true |
| `NOT v_leadtask_ok OR v_lockdown` | the test passes `p_source_ref := NULL`, so `v_leadtask_ok` is false | true |
| recipient not in `self_approve_staff` | list `110,135,136,139`; recipient is 79 | true |

Also checked and ruled out:

* the reviewer chain is intact — 79 → 139 (STL) → 29 (TL);
* **there is no `EXCEPTION` block anywhere in the function** (0 occurrences),
  so a raised error in the mirror INSERT could not be silently swallowed — it
  would have aborted the statement instead of returning `SENT mirrors=0`;
* `lead_review_batch_max` = 20, and 44 lead-review lines are currently open
  and unworked, but no single reviewer's same-day line was at the cap.

**This is the contradiction that read-only access cannot resolve:** every
documented precondition holds and nothing swallows an error, yet neither
branch produced a row. One instrumented run settles it; guessing a patch from
outside would be irresponsible in a trigger that routes tasks for ~50 people.

## Step 3 — the one run that names the line

Additive only: no behaviour change, no data change. Wrap the existing `ELSIF`
body so it reports what it saw, run `LPT-022-L1` alone, read the notices,
then revert.

```sql
-- inside fn_person_board_content_gate, immediately before the ELSIF body:
RAISE NOTICE 'LEADREV probe post=% staff=% v_q=% v_direct=% qlr=% rev_id=% rev_lvl=% leadtask_ok=% lockdown=% self_approve=%',
  NEW.post_id, NEW.staff_id, v_q, v_direct,
  (v_cfg->>'quality_lead_review'), v_rev_id, v_rev_lvl,
  v_leadtask_ok, v_lockdown,
  (NEW.staff_id::text = ANY (string_to_array(coalesce((SELECT config_value
     FROM staging_ai.engine_config WHERE config_key='self_approve_staff'),''), ',')));

-- and immediately after the batch lookup:
RAISE NOTICE 'LEADREV branch batch_row=% -> %', v_bt.post_id,
  CASE WHEN v_bt.post_id IS NOT NULL THEN 'APPEND' ELSE 'INSERT' END;

-- and after the mirror is written:
RAISE NOTICE 'LEADREV wrote mirror=% source_ref=%', v_mirror, 'LEADREV:'||NEW.post_id;
```

Then:

```sql
SET staging_ai.lpt_running = 'on';
-- run LPT-022-L1 on its own and capture the NOTICEs
```

The first notice that does not match the table above is the defect. Note the
function already carries a **"PART F fix"** that skips a SELFTEST-closed scope
while `staging_ai.lpt_running = 'on'` and the call stack matches
`fn_leader_promise_run(` — so the harness's path differs from an ordinary
insert, and that is where I would look first if the five conditions all report
true.

## Step 4 — after the fix

1. Run the full suite; confirm `LPT-022-L1` PASS.
2. Confirm `KIND:GENERAL` reopens by itself (own-tests rule) — **do not set it
   by hand**.
3. Also still closed and owed a look: `BOT:PRIME` (since 25 Nov 05:22) and
   `BOT:TECH` (since 04 Dec 03:39).

## What the requesting side has already done

* `TMP-23-0004` / `TMP-23-0005` produced `BP-712902` / `BP-712903`, both
  **held on arrival** by `HELD_BY_PRIME_GATE` / `MDI-20261025-03` (a
  queue-origin post labelled `[Listing content]` is refused by the content
  pipeline). Both left closed as the audit record; `mirrors=0` on both.
* Those two queue rows are marked `SUPERSEDED`, so neither can be
  re-published into a false `SYNCED` against a held post.
* Replacements `TMP-23-0006` (staff 96) and `TMP-23-0007` (staff 79) are
  typed, validated and `ready to publish`, with the original unprefixed
  title. They are waiting on this gate and nothing else.
