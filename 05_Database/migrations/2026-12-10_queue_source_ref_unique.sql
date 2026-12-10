-- Atomic duplicate guard for Central Task Queue publishing.
--
-- STATUS: NOT APPLIED. Needs a role this session does not hold.
--
-- WHY IT IS NEEDED
-- `task_delivery.existing_submission` looks up `source_ref` in
-- `person_board_post` before every submit, and in practice it has held:
-- 36 queue-published posts across TEAM18/20/22/23 on 2026-12-10, zero
-- duplicates. But a lookup-then-insert is not a lock. Two publishers
-- that both read "nothing exists" before either inserts would both
-- insert, and nothing in the database would stop them:
--
--   person_board_post_pkey                -- post_id, not source_ref
--   person_board_post_source_ref_idx      -- (staff_id, source_ref) NOT UNIQUE
--   person_board_post_gap_ledger_src_uk   -- UNIQUE but WHERE created_by
--                                         -- = 'Daily gap ledger', which
--                                         -- excludes every queue bot
--
-- WHY IT IS SCOPED THIS NARROWLY, AND NOT TABLE-WIDE
-- `source_ref` is NOT unique by convention on this table. Measured on
-- 2026-12-10 across all 27,752 rows: 54 groups and 80 excess rows share
-- a (source_ref, staff_id) under some other bot. 'Grok Bot t35u' has 15
-- posts on ONE source_ref; 'CapPool' repeats up to 6; 'Nelliyadi' up to
-- 4. Those are legitimate for those bots. A table-wide unique index
-- would be a false statement about the data and would fail to build.
--
-- The predicate therefore captures only bots whose name ends `_QUEUE`,
-- which is exactly the Central Task Queue publishers: TEAM18_QUEUE,
-- TEAM19_QUEUE, TEAM20_QUEUE, TEAM22_QUEUE, TEAM23_QUEUE, DM_QUEUE,
-- EBAY_QUEUE. Verified: those bots are strictly one post per
-- (source_ref, staff_id) today, and no row under the predicate has a
-- NULL source_ref. Note `eBay via fn_task_submit` is a DIFFERENT bot
-- (p_bot = 'eBay') and is deliberately not matched.
--
-- WHAT HAPPENS ON A RACE ONCE THIS EXISTS
-- `fn_task_submit` is a bare INSERT with no ON CONFLICT and no EXCEPTION
-- block, so the losing publisher gets a unique violation, which its
-- worker records as FAILED with the error. That is the correct outcome
-- and it self-heals: `existing_submission` finds the winner's post on
-- the next attempt and returns RECOVERED instead of inserting. One task,
-- one post, one BP reference, and the near-miss is visible rather than
-- silent.
--
-- WHO CAN APPLY IT
-- CREATE INDEX requires ownership of the table. `person_board_post` is
-- owned by `dbhub_mcp`. Roles with CREATE on the schema but no ownership
-- - including `mcp_dbhub`, which this session uses - cannot apply it.
-- It needs `dbhub_mcp`, or a superuser (`postgres`, `tharsika`), in a
-- read-write session. This session's MCP connection is read-only, so it
-- was prepared rather than applied.
--
-- COST AND RISK
-- 27,752 rows / 44 MB, and the predicate currently matches 36. The build
-- is milliseconds. It is additive: no existing row is read, changed or
-- removed, and nothing is deleted if it fails. Rollback is the DROP at
-- the foot of this file, after which `existing_submission` still runs
-- exactly as it does today - this index is a backstop under that check,
-- never a replacement for it.
--
-- APPLY
CREATE UNIQUE INDEX IF NOT EXISTS person_board_post_queue_src_uk
    ON staging_ai.person_board_post (source_ref, staff_id)
    WHERE created_by LIKE '%\_QUEUE via fn\_task\_submit';

COMMENT ON INDEX staging_ai.person_board_post_queue_src_uk IS
    'Atomic duplicate guard for Central Task Queue publishing, added '
    '2026-12-10. One post per (source_ref, staff_id) for any *_QUEUE bot '
    'going through fn_task_submit, so two concurrent publishers cannot '
    'both insert. Deliberately not table-wide: other bots legitimately '
    'reuse a source_ref per person. See '
    '05_Database/migrations/2026-12-10_queue_source_ref_unique.sql';

-- VERIFY
--   SELECT indexdef FROM pg_indexes
--    WHERE schemaname = 'staging_ai'
--      AND indexname = 'person_board_post_queue_src_uk';

-- ROLLBACK
--   DROP INDEX IF EXISTS staging_ai.person_board_post_queue_src_uk;
