-- =====================================================================
-- LPT-022-L1 / KIND:GENERAL morning auto-closure - PERMANENT FIX
--
-- Run as dbhub_mcp (the owner of both target functions). Nothing below
-- can be run by ops_admin, apirame_ro or mcp_dbhub: mcp_dbhub is
-- read-only and is NOT a member of dbhub_mcp, so it cannot act as owner.
--
-- Both statements go through staging_ai.fn_mywork_patch_function, which
-- is the established deployment path here (46 patches recorded in
-- staging_ai.mywork_ladder_patch). It is safe to re-run: it returns
-- ALREADY if the change is present, and it REFUSES with
-- MYWORK_PATCH_DRIFT unless its anchor appears exactly once, so a live
-- function that has moved on since today cannot be silently mangled.
--
-- Verified on 2026-12-04 against the live database: both anchors appear
-- exactly once.
-- =====================================================================


-- ---------------------------------------------------------------------
-- PATCH 1 - the one that stops the morning failure.
--
-- ROOT CAUSE. fn_lpt_case inserts the member task, then counts the
-- reviewer mirror the gate should have made. fn_person_board_content_gate
-- makes that mirror two ways: it UPDATEs today's open
-- "APPROVE for <member>:" batch row for that reviewer, or - when none
-- exists, which is the case for the FIRST task of the day - it INSERTs a
-- fresh LEADREV:<post id> row.
--
-- That fresh row is a new OPEN TASK row belonging to the REVIEWER, so it
-- meets trg_board_post_staff_guard. BEFORE INSERT triggers fire in
-- alphabetical order and trg_board_post_staff_guard sorts AFTER
-- trg_board_post_content_gate, so it runs on the mirror the gate just
-- made. When the reviewer already holds board_open_task_cap open
-- TASK/URGENT items, that guard moves the row into person_board_hold and
-- RETURNS NULL - its own comment says "the insert reports 0 rows".
--
-- So the mirror is swallowed, fn_lpt_case counts 0, LPT-022-L1 fails its
-- ^(SENT|LEAD_REVIEW) mirrors=1, and KIND:GENERAL closes - which stops
-- task delivery for every GENERAL team until someone runs the whole
-- 281-test bank. Later the same day a batch row exists, the UPDATE path
-- is taken, an UPDATE never meets a BEFORE INSERT trigger, and the very
-- same test passes. That is the whole 05:40-fails / 12:28-passes pattern.
--
-- Measured 2026-12-04: cap 25, Jasmini 25 open -> at cap.
--
-- THIS IS NOT ONLY A TEST PROBLEM. person_board_hold already held 23
-- real LEADREV rows, so 23 supervisor approval lines were silently
-- swallowed in production:
--     Utharsika (136)  17   2026-11-25 .. 2026-12-04   29 open >= cap 25
--     Muguntha  (24)    5   2026-12-03                 25 open >= cap 25
--     Jasmini   (139)   1   2026-12-03                 25 open >= cap 25
--
-- WHY EXEMPTING LEADREV IS RIGHT, not a weakening. The cap exists to
-- stop flooding a person with WORK. A LEADREV row is an approval line,
-- and it is already bounded by design: at most one per reviewer, member
-- and day, because every later task UPDATEs that same row
-- (lead_review_batch_max 20 caps how many tasks one line carries). The
-- UPDATE path ALREADY ignores the cap entirely, so the two paths simply
-- disagree with each other - and that disagreement is the bug. After
-- this patch the cap still applies to every real member task, unchanged.
-- ---------------------------------------------------------------------
SELECT staging_ai.fn_mywork_patch_function(
  'LPT-022-L1-MIRROR-CAP-EXEMPT',
  'staging_ai.trg_board_post_staff_guard()',
  -- anchor (exactly 1 occurrence, verified 2026-12-04)
  'IF TG_OP = ''INSERT'' AND NEW.closed_at IS NULL AND NEW.priority IN (''TASK'',''URGENT'') AND v_cap IS NOT NULL',
  -- replacement: one extra conjunct
  'IF TG_OP = ''INSERT'' AND NEW.closed_at IS NULL AND NEW.priority IN (''TASK'',''URGENT'') AND v_cap IS NOT NULL
     AND COALESCE(NEW.source_ref,'''') NOT LIKE ''LEADREV:%''')
  AS patch_1_mirror_cap_exempt;


-- ---------------------------------------------------------------------
-- PATCH 2 - PART F, the scoped runner. SECONDARY, defence in depth.
--
-- PART F of the gate lets a SELFTEST FAIL send_permit row be ignored
-- while a self-test is running, but it names ONE function:
--
--   AND v_stack ~ 'function (staging_ai\.)?fn_leader_promise_run\('
--
-- fn_lpt_run_scope - the function that re-runs ONE scope's SQL tests -
-- is not named, so a scoped re-run of KIND:GENERAL is itself held by the
-- closure it is trying to clear. That is the latch: the only way out is
-- the full 281-test bank, which also truncates
-- staging_ai.listing_sku_index and takes minutes under an ACCESS
-- EXCLUSIVE lock.
--
-- With patch 1 applied the scope should stop closing for this reason at
-- all, so this is not the fix - it is what makes a GENUINE failure
-- recoverable cheaply afterwards:
--     SELECT staging_ai.fn_lpt_run_scope('KIND:GENERAL','RECHECK');
--     SELECT staging_ai.fn_job_send_permit_own_tests_reopen();
--
-- It does not weaken the gate: the exemption still requires
-- staging_ai.lpt_running = 'on' AND the permit reason to be
-- 'SELFTEST FAIL%'. It only adds a second legitimate caller. A genuine
-- failure still closes the scope, because fn_lpt_run_scope never opens
-- one itself and the reopener demands every non-manual test of the scope
-- at PASS on the latest run.
--
-- NOTE: fn_lpt_run_scope is NOT SECURITY DEFINER, so it runs as the
-- caller. Run it as a role that can read the scope's tables.
-- ---------------------------------------------------------------------
SELECT staging_ai.fn_mywork_patch_function(
  'LPT-PARTF-SCOPED-RUNNER',
  'staging_ai.fn_person_board_content_gate()',
  'function (staging_ai\.)?fn_leader_promise_run\(',
  'function (staging_ai\.)?fn_(leader_promise_run|lpt_run_scope)\(')
  AS patch_2_partf_scoped_runner;


-- =====================================================================
-- VERIFY (run as any role that can read staging_ai)
-- =====================================================================
-- 1. Both patches recorded and not undone:
--
--      SELECT patch_key, fn, applied_at, undone_at
--        FROM staging_ai.mywork_ladder_patch
--       WHERE patch_key IN ('LPT-022-L1-MIRROR-CAP-EXEMPT',
--                           'LPT-PARTF-SCOPED-RUNNER');
--
-- 2. Both mirror paths, from the repo, rolled back, no DDL:
--
--      python 06_QA/verify_leadrev_mirror_paths.py
--
--    Before patch 1: the fresh INSERT case FAILS with mirrors=0, exit 1.
--    After  patch 1: both cases PASS with mirrors=1, exit 0.
--
-- 3. The test itself, and the scope:
--
--      SELECT staging_ai.fn_lpt_run_scope('KIND:GENERAL','POST_PATCH');
--      SELECT staging_ai.fn_job_send_permit_own_tests_reopen();
--      SELECT test_id, last_result, last_got, last_run_at
--        FROM staging_ai.leader_promise_test WHERE test_id = 'LPT-022-L1';
--
-- 4. The swallowed approval lines are still in person_board_hold and are
--    NOT released by either patch. Releasing them is a business decision
--    about 23 real approval lines, 17 of them Utharsika's, and belongs to
--    whoever owns those boards:
--
--      SELECT h.staff_id, d.name, count(*)
--        FROM staging_ai.person_board_hold h
--        JOIN staging_ai.v_staff_directory d ON d.staff_id = h.staff_id
--       WHERE h.released_at IS NULL
--         AND h.row_data->>'source_ref' LIKE 'LEADREV:%'
--       GROUP BY h.staff_id, d.name;
--
-- =====================================================================
-- UNDO (either patch, independently)
-- =====================================================================
-- Patch 1:
--      SELECT staging_ai.fn_mywork_patch_function(
--        'LPT-022-L1-MIRROR-CAP-EXEMPT-UNDO',
--        'staging_ai.trg_board_post_staff_guard()',
--        'IF TG_OP = ''INSERT'' AND NEW.closed_at IS NULL AND NEW.priority IN (''TASK'',''URGENT'') AND v_cap IS NOT NULL
--      AND COALESCE(NEW.source_ref,'''') NOT LIKE ''LEADREV:%''',
--        'IF TG_OP = ''INSERT'' AND NEW.closed_at IS NULL AND NEW.priority IN (''TASK'',''URGENT'') AND v_cap IS NOT NULL');
--
-- Patch 2: the same call with the two regex strings swapped.
--
-- Then mark them undone:
--      UPDATE staging_ai.mywork_ladder_patch SET undone_at = now()
--       WHERE patch_key IN ('LPT-022-L1-MIRROR-CAP-EXEMPT',
--                           'LPT-PARTF-SCOPED-RUNNER');
-- =====================================================================
