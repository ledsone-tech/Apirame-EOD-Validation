# LPT-022-L1 — addendum: what is PROVEN not to be the cause

Written 2026-12-04, read-only, as an addendum to
`LPT-022-L1_DIAGNOSIS_FOR_DB_OWNER.md`. Nothing here has been applied.
No production write, no gate forced, no permit bypassed, no change to
the `mirrors=1` assertion, and no suggestion to remove the recursion
guard.

**This file's purpose is subtractive.** Every mechanism anyone has
proposed so far — including my own earlier `v_exempt` theory — is
disproved below, with the query evidence. What remains is one short list
of values that only a live run can show, so the owner spends that run
once and on the right thing.

---

## 1. `v_exempt` — DISPROVED

I proposed this and it is wrong. The gate's exemption is not reached by
holding a token alone. At the top of the `INSERT` path:

```sql
v_tok := nullif(current_setting('staging_ai.gate_caller', true), '');
IF v_tok IS NOT NULL AND COALESCE(NEW.created_by,'') ~* ('^'||v_tok) THEN
  GET DIAGNOSTICS ...           -- then the gate_internal_routines loop
```

So `v_exempt` requires **`created_by` to begin with the token**, on top
of the token being set and the call stack matching. The tokens are the
three in `gate_internal_routines`: `LEAD_REVIEW`,
`BOARD_MESSAGE_ROUTE`, `EOD`.

`fn_lpt_case` is invoked by this test with
`p_created_by := 'Prime promise-test'`. That string begins with none of
the three. **`v_exempt` is therefore false for `LPT-022-L1` whatever
`gate_caller` contains**, which also disposes of the leak question.

Independent confirmation from the same bank run: `LPT-022-N1` and
`LPT-022-V1` execute immediately after `LPT-022-L1` (the loop is
`ORDER BY test_id`) at the same `last_run_at` of 05:40:04, and both
returned `HELD` with `QUALITY_HOLD (MD-067): Q14 not your allocation`.
A gate that was exempting inserts could not have produced those notes.

## 2. "The new-row INSERT branch is broken" — DISPROVED

The existing diagnosis concludes the failing runs take the new-row
`INSERT` branch and that it is "the branch to look at". A mirror whose
`source_ref` holds a **single** id *is* that branch, and it succeeds
repeatedly — including for reviewer **139**, the reviewer in this case:

| mirror | reviewer | `source_ref` | created |
|---|---|---|---|
| `BP-710442` | 110 | `LEADREV:710441` | 2026-12-03 06:11:02 |
| `BP-710560` | 93 | `LEADREV:710559` | 2026-12-03 06:39:01 |
| `BP-710570` | 136 | `LEADREV:710569` | 2026-12-03 06:39:01 |
| `BP-711099` | 24 | `LEADREV:711055` | 2026-12-03 09:16:02 |
| `BP-712828` | **139** | `LEADREV:712827` | 2026-12-04 06:43:01 |

## 3. "The batch-UPDATE path forgets `source_ref`" — DISPROVED

It does not. Read in full, the batch branch appends the id:

```sql
UPDATE staging_ai.person_board_post
   SET source_ref = v_bt.source_ref||','||NEW.post_id,
       text       = 'APPROVE for '||v_person.name||': '||v_bn||' tasks today (all listed below)',
       detail     = detail||chr(10)||chr(10)||v_bn||'. '||left(NEW.text,200)||chr(10)||'Why: '||v_why
 WHERE post_id = v_bt.post_id;
```

and `fn_lpt_case`'s counter,
`source_ref ~ ('^LEADREV:(.*,)?'||v_id||'(,|$)')`, matches an appended
id correctly. **Both branches satisfy the assertion.** Multi-id refs in
production (`LEADREV:710393,710432,710463,711046`) confirm the append
runs.

## 4. Other candidates, each checked

| candidate | evidence | verdict |
|---|---|---|
| `lpt_running` suppressing the mirror | the string occurs **once** in the whole 36 KB function, inside PART F only | not involved |
| `v_today` wrong at 05:40 | `v_today date := (now() AT TIME ZONE 'Asia/Colombo')::date` → 2026-12-04 | correct |
| a different `v_person` source than the test's | the gate loads `SELECT * INTO v_person FROM staging_ai.v_person_canonical` — the **same** view the test selects on | no mismatch |
| `v_rev_id` reassignment via `fn_followup_rungs` | only when `v_rev_lvl = 'IS_LEAD'`; staff 79 is `STL` | not entered |
| `v_direct` | staff 79 is `Portfolio Holders`; `direct_assign_departments` is `Development Team\|Workflow Automation Team\|Technical Team` | false, as required |
| `v_leadtask_ok` | needs `source_ref ~ '^LEADTASK:MSG:[0-9]+$'`; the test passes `NULL` | false, as required |
| `self_approve_staff` | `110,135,136,139`; the recipient is **79** | not excluded |
| reviewer level | 79 → 139 `STL`, chain 139 → 29 `TL` | satisfied |
| `quality_lead_review` | `on` | satisfied |
| a swallowed error | the function contains **no `EXCEPTION` block** — an error would abort the statement, not return `SENT` | impossible |
| the batch cap | `lead_review_batch_max = 20`; no reviewer's same-day line was at the cap | not hit |

## 5. Requirement 3 — the PART F asymmetry, answered

It is real:

```sql
AND NOT (sp.reason LIKE 'SELFTEST FAIL%'
         AND current_setting('staging_ai.lpt_running', true) = 'on'
         AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\(')
```

Only `fn_leader_promise_run` is named. `fn_lpt_run_scope`, whose own
comment says it runs the tests "exactly as `fn_leader_promise_run`
does", cannot match that regex, so a bank run launched through the scope
runner will **not** skip a closure the self-test itself caused. Worth
fixing on its own merits.

**It is not this failure.** `last_got` carries an empty note, so `v_q`
was null and no closed permit was applied on that run. Fixing PART F
will not make `LPT-022-L1` pass.

## 6. Requirement 5 — why production succeeds and the self-test does not

Honest answer: **nothing in the code distinguishes them.** Both reach
the same `ELSIF`, with the same five preconditions true, the same two
working branches, the same `v_today`, and the same `v_person` view. The
difference must therefore lie in runtime state that no `pg_get_functiondef`
or `SELECT` can recover after the fact — which is precisely why one
instrumented run is needed and why guessing a patch for a trigger that
routes work for ~50 people would be irresponsible.

## 7. The one run, and the four values to print

To be run by the owner, in their own transaction, rolled back by them.
It writes nothing permanent.

```sql
BEGIN;
  SELECT set_config('staging_ai.acting_bot','Prime',true);
  SELECT set_config('staging_ai.lpt_running','on',true);

  WITH a AS (
    SELECT al.ref_id, hm.staff_id holder
      FROM staging_ai.ph_id_allocation al
      JOIN staging_ai.ph_holder_staff_map hm ON hm.ph_staff_user_id = al.staff_user_id
      JOIN staging_ai.v_person_canonical c   ON c.staff_id = hm.staff_id
     WHERE al.ref_id ~ '^B0[A-Z0-9]{8}$' AND upper(al.platform)='AMAZON'
       AND al.market='UK' AND c.review_staff_id IS NOT NULL
       AND c.review_level IN ('TL','STL')
     ORDER BY al.ref_id LIMIT 1)
  SELECT staging_ai.fn_lpt_case(
           (SELECT holder FROM a), 'TASK',
           'Update the title for '||(SELECT ref_id FROM a)||' on Amazon UK',
           'Found in this week''s check: this item is blocking work until it is '
           ||'fixed, and it sits in your area of work so you are the right '
           ||'person. NOT_MEASURED.',
           NULL, 'Prime promise-test', 'PH', NULL) AS got;
ROLLBACK;
```

If `got` is `SENT mirrors=1` here but `FAIL` persists in the scheduled
run, the cause is in `fn_lpt_run_scope`'s context, not the gate.

If `got` is `SENT mirrors=0`, add exactly these four `RAISE NOTICE`
lines immediately above the mirror `ELSIF` and run it once more — they
are the only unknowns left:

```sql
RAISE NOTICE 'exempt=% tok=% rev_id=% rev_lvl=% bt=% today=%',
  v_exempt, nullif(current_setting('staging_ai.gate_caller',true),''),
  v_rev_id, v_rev_lvl, v_bt.post_id, v_today;
```

## 8. Fix candidates, for the owner, none applied

Deliberately held back until the run above names the line. Only one is
offered unconditionally, because it stands on its own evidence:

**B (independent of this failure).** Widen the PART F stack test so the
scope runner is recognised:

```sql
AND v_stack ~ 'function (staging_ai\.)?fn_(leader_promise_run|lpt_run_scope)\('
```

Any fix to the mirror itself should wait for §7's output. I am not
proposing a change to the recursion guard: §1 shows it is not implicated,
and loosening it would weaken a real protection.

## 9. Requirement 7 — regression coverage for both paths

Two new `leader_promise_test` rows, both asserting `mirrors=1`, so
neither path can regress unnoticed again:

* **`LPT-022-L2` — fresh reviewer row.** Same case, run with **no** open
  same-day `APPROVE for <name>:%` row for the reviewer, forcing the
  new-row `INSERT` branch. `expect_rx ^(SENT|LEAD_REVIEW) mirrors=1`.
* **`LPT-022-L3` — existing reviewer batch.** `setup_sql` creates one
  open `APPROVE for <name>:%` row dated today for that reviewer first,
  forcing the batch **UPDATE** branch. Same `expect_rx`.

`L3` matters most: today the append path is only ever exercised by
accident of what time the bank happens to run.

## 10. Requirement 10 — confirming reopen without forcing it

`KIND:GENERAL` is listed in
`engine_config.send_permit_own_tests_reopen_scopes`, so it reopens by
its own-tests rule once its own tests pass. 70 tests guard it; 69 pass
today.

```sql
SELECT staging_ai.fn_lpt_run_scope('KIND:GENERAL', 'RECHECK_AFTER_FIX');
SELECT scope, state, reason FROM staging_ai.send_permit WHERE scope = 'KIND:GENERAL';
```

No `UPDATE` on `send_permit` is required, and none should be made.

---

# 11. The gate's decision logic is EXONERATED (2026-12-04, later)

Every term of the mirror `ELSIF` has now been measured against live
config and the live person view for staff 79. The complete condition is:

```sql
ELSIF NOT v_direct
      AND (v_cfg->>'quality_lead_review') = 'on'
      AND v_rev_id IS NOT NULL AND v_rev_lvl IN ('TL','STL')
      AND (NOT v_leadtask_ok OR v_lockdown)
      AND NOT (NEW.staff_id::text = ANY (string_to_array(
                 <self_approve_staff>, ','))) THEN
```

| term | value for staff 79 | source |
|---|---|---|
| `NOT v_direct` | **true** — dept `Portfolio Holders`; `direct_assign_departments` is `Development Team\|Workflow Automation Team\|Technical Team` | `v_person_canonical` + `engine_config` |
| `quality_lead_review = 'on'` | **true** | `engine_config` |
| `v_rev_id IS NOT NULL` | **true** — 139 | `v_person_canonical` |
| `v_rev_lvl IN ('TL','STL')` | **true** — `STL` | `v_person_canonical` |
| `NOT v_leadtask_ok` | **true** — the test passes `p_source_ref := NULL`, so it cannot match `^LEADTASK:MSG:[0-9]+$` | `fn_lpt_case` args |
| not a self-approver | **true** — `self_approve_staff` is `110,135,136,139`; the holder is **79** | `engine_config` |

**All six pass, so the gate should create the mirror.** The defect is
therefore *not* in the trigger's decision logic. That matters for the
original requirement 5 ("the smallest correction in the responsible code
or self-test harness"): the evidence now points at the **harness**, where
a correction is far safer than one inside a `BEFORE INSERT` trigger that
routes work for ~50 people.

The test's holder was also confirmed by running its own selection CTE:
`ref_id B01B1J1YL2`, holder **79 (Theepana)**, reviewer **139 STL** —
matching the brief exactly, and *not* one of the four self-approvers.

## 11.1 The one asymmetry visible in the harness

`fn_lpt_case` inserts nine columns:

```sql
INSERT INTO staging_ai.person_board_post
  (staff_id, priority, text, detail, due_on, created_by, author_llm, owner_bot, source_ref)
VALUES (p_staff, p_priority, p_text, p_detail, p_due, p_created_by, 'CLAUDE', p_owner_bot, p_source_ref)
RETURNING post_id, closed_at, close_note INTO v_id, v_closed, v_note;
```

It does **not** set `value_gbp_week` or `value_kind` — yet the gate's
mirror INSERT propagates exactly those two columns
(`..., NEW.value_gbp_week, NEW.value_kind`). A real `fn_task_submit`
post carries them (they are the MD-094 Prime-gate value fields); this
test post leaves both NULL. That is the **only** input difference between
the two paths that is visible in source.

It is offered as the first thing to test, not as a diagnosis: a NULL
there should not suppress the mirror on any reading of the condition
above, so if it does, that is itself the bug.

## 11.2 What the owner runs — three statements, nothing permanent

```sql
-- (1) does the case pass outside the LPT runner's context?
BEGIN;
  SELECT staging_ai.fn_lpt_case(
    79, 'TASK', 'Update the title for B01B1J1YL2 on Amazon UK',
    'Found in this week''s check: this item is blocking work until it is '
    'fixed, and it sits in your area of work so you are the right person. '
    'NOT_MEASURED.', NULL, 'Prime promise-test', 'PH', NULL) AS got;
ROLLBACK;
```

* `SENT mirrors=1` → the gate and harness are both fine in a plain
  session, and the cause is in `fn_lpt_run_scope`'s context. Go to (2).
* `SENT mirrors=0` → reproduced outside the runner. Go to (3).

```sql
-- (2) same case, with the runner's two session settings applied
BEGIN;
  SELECT set_config('staging_ai.acting_bot','Prime',true);
  SELECT set_config('staging_ai.lpt_running','on',true);
  SELECT staging_ai.fn_lpt_case( ... same arguments ... ) AS got;
ROLLBACK;
```

Whichever of the two settings flips the result names the cause outright.

```sql
-- (3) one RAISE NOTICE immediately above the mirror ELSIF, then re-run (1)
RAISE NOTICE 'q=% direct=% rev=%/% leadtask=% exempt=% bt=% value=%/%',
  v_q, v_direct, v_rev_id, v_rev_lvl, v_leadtask_ok, v_exempt,
  v_bt.post_id, NEW.value_gbp_week, NEW.value_kind;
```

Everything else is already eliminated, so these three steps are expected
to end the investigation rather than narrow it again.

## 11.3 The access blocker, stated precisely

I hold **read-only** credentials on `staging_ai`
(`order_management_copy`, 178.18.248.100:5435). Step (1) alone needs
`INSERT` on `staging_ai.person_board_post` — even though it is rolled
back, the statement must be permitted — and step (3) needs
`CREATE OR REPLACE FUNCTION` on
`staging_ai.fn_person_board_content_gate`.

**I also have no channel of any kind to the `dbhub_mcp` / Prime owner**:
no mail, chat or ticket tool reaches them from this session, and the only
approved path is the user relaying this file. Authorisation from the user
does not substitute, because the user is not the database owner.
