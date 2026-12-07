# PROPOSAL (not applied): raise `board_open_task_cap` as a temporary mitigation

**Status: PROPOSED. Needs explicit management approval. Nothing changed.**
**Raised:** 2026-12-04 · **Current value:** `25` ·
**Config key:** `staging_ai.engine_config.board_open_task_cap`

This is the *fallback* if the owner patches in
`LPT-022-L1_ESCALATION.md` cannot be deployed before the next 05:40
self-test. **Patch 1 is strictly better** and this proposal should be
withdrawn once it ships. Staff are identified by `staff_id`, per
`CLAUDE.md`.

## Why a cap change would help at all

`trg_board_post_staff_guard` diverts a new open TASK/URGENT row to
`person_board_hold` and returns NULL when
`open_items >= board_open_task_cap`. The first supervisor approval mirror
of each day is such a row, so when the reviewer is at the cap the mirror
is swallowed, `LPT-022-L1` counts `mirrors=0`, and `KIND:GENERAL` closes.
Raising the cap gives the mirror room to land.

It treats the symptom. It does not fix the mirror path, and it does not
release the 23 approval lines already swallowed.

## 1. Current distribution of open TASK/URGENT items per reviewer

Reviewers are `v_person_canonical.review_staff_id` where
`review_level IN ('TL','STL')`. Measured 2026-12-04.

| reviewer staff_id | open TASK/URGENT | of which LEADREV lines | members reviewed | mirrors already swallowed | headroom to 25 |
|---|---|---|---|---|---|
| 139 | **25** | 6 | 4 | 1 | **0** |
| 136 | **25** | 6 | 4 | 17 | **0** |
| 24 | **25** | 3 | 15 | 5 | **0** |
| 110 | 22 | 7 | 2 | 0 | 3 |
| 153 | 20 | 9 | 7 | 0 | 5 |
| 135 | 15 | 5 | 2 | 0 | 10 |
| 114 | 14 | 3 | 3 | 0 | 11 |
| 160 | 9 | 0 | 1 | 0 | 16 |
| 29 | 5 | 0 | 7 | 0 | 20 |
| 59 | 4 | 0 | 3 | 0 | 21 |
| 93 | 3 | 1 | 4 | 0 | 22 |
| 75 | 2 | 0 | 3 | 0 | 23 |
| 64 | 0 | 0 | 1 | 0 | 25 |
| 115 | 0 | 0 | 4 | 0 | 25 |

**Three of fourteen reviewers sit at exactly 25** - the cap holding them
there - and two more are within five of it. Note `staff_id` 136 shows 25
open with 17 already swallowed, and its recorded reason says
`29 open ... >= cap 25`: it was above the cap and has come back down to
sit on it.

## 2. Proposed minimum safe cap

The guard fires on `open >= cap`, so a reviewer at N open items needs
`cap >= N + 1` for the mirror to land.

| option | value | what it buys | what it misses |
|---|---|---|---|
| minimum to unblock | **26** | every reviewer at 25 gains room for one mirror | a reviewer reaching 26 breaks again the next morning; 110 and 153 are close |
| **recommended** | **40** | 25 (current worst) + 15 (largest review load) - no reviewer can be pushed to the cap by approval lines even if every member of the largest team gets a task the same day | widest exposure, see risk 1 |
| do nothing | 25 | - | `KIND:GENERAL` closes at 05:40 |

**Recommendation: 26 for one night, not 40,** if this is used at all.
26 is the smallest change that unblocks tomorrow, and the exposure in
risk 1 scales with the number. 40 is the right number only if this
mitigation is expected to stand for weeks, which it should not.

## 3. Risks

1. **The cap is global, not per-role.** `board_open_task_cap` is read for
   every `person_board_post` insert, for all 23 people. Raising it to 40
   lets any *employee* accumulate 40 open tasks before the flood
   protection engages - that protection is the reason the cap exists, and
   this weakens it for everyone to fix a problem that affects reviewers'
   approval lines only. Patch 1 has none of this exposure: it exempts
   `LEADREV:` rows and leaves the cap at 25 for real work.
2. **It is not a fix.** The next reviewer to reach whatever the new cap
   is reintroduces the failure, silently, on a morning nobody is
   watching.
3. **It does not release the 23 swallowed approval lines**, which stay in
   `person_board_hold` either way.
4. **It changes what leads see.** A higher cap means more open rows land
   on a lead's My Work sheet at once.
5. **It is a business rule.** The value was presumably chosen
   deliberately; no approval for changing it exists on file.

## 4. Rollback

```sql
-- forward (NOT APPLIED - needs approval)
UPDATE staging_ai.engine_config SET config_value = '26'
 WHERE config_key = 'board_open_task_cap';

-- rollback
UPDATE staging_ai.engine_config SET config_value = '25'
 WHERE config_key = 'board_open_task_cap';
```

`trg_board_post_staff_guard` reads the value in its own `DECLARE` on
**every** invocation, so both directions take effect on the next insert
with no DDL, no function replacement and no restart. Rows already
diverted to `person_board_hold` are unaffected by either direction.

Record the before value (`25`) when applying, and verify with:

```sql
SELECT config_value FROM staging_ai.engine_config
 WHERE config_key = 'board_open_task_cap';
```

```
python 06_QA/verify_leadrev_mirror_paths.py   # fresh INSERT case should PASS
```

## 5. Who can apply it

This is an `UPDATE` on `engine_config`, not DDL, so it does **not** need
the `dbhub_mcp` owner - unlike the real fix. Approval, not access, is the
blocker.
