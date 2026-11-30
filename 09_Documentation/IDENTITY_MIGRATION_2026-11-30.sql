-- ===========================================================================
--  Yarl PH EOD Validation - approved identity corrections
--  Prepared 2026-11-30. NOT EXECUTED.
--
--  WHAT THIS DOES
--    1. Thuwaraga    ph_staff_user_id 122 -> 229   (staff_id 135 unchanged)
--    2. Paul Roshan  ph_staff_user_id  49 -> 123   (staff_id 134 unchanged)
--    3. Mathumathy   INSERT ph_staff_user_id 271 -> staff_id 364
--
--  WHAT IT DELIBERATELY DOES NOT DO
--    * Neethira Bens: NOTHING. No v_staff_directory row exists for that
--      person, so there is no staff_id to map to. The report shows `NO ID`
--      and keeps the identity unresolved. No record is invented or borrowed.
--    * It changes NO staff_id. The canonical key of every employee is
--      untouched; only the PH-side reference moves.
--
--  AUTHORISATION STATE - READ THIS BEFORE RUNNING
--    Requester (Apirame) approved all three changes in writing 2026-11-30.
--    Database-owner / Suman authorisation for a PRODUCTION WRITE to
--    staging_ai.ph_holder_staff_map: *** NOT RECORDED ANYWHERE ***
--    (checked ~/.eod_secrets on 2026-11-30: no identity/bridge write
--    authorisation exists).
--
--    The connecting role `ops_admin` DOES hold UPDATE/INSERT/DELETE on this
--    table, so the write is technically possible. That is precisely why it
--    must not happen without the named approval.
--
--    DO NOT RUN until the database owner has authorised it in writing and
--    that authorisation is recorded.
--
--  HOW TO RUN, WHEN AUTHORISED
--    psql "<dsn>" -v ON_ERROR_STOP=1 -f IDENTITY_MIGRATION_2026-11-30.sql
--    Everything is inside ONE transaction and ends in ROLLBACK by default.
--    Read the output, confirm every assertion passed, then change the final
--    ROLLBACK to COMMIT and run it again.
-- ===========================================================================

\timing on
\set ON_ERROR_STOP on

BEGIN;

-- --------------------------------------------------------------------------
-- 0. BACKUP. A timestamped copy of the whole table, inside the same
--    transaction, so a rollback removes the backup too and a commit keeps
--    it. 24 rows - the cost is nil and the alternative is no way back.
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staging_ai.ph_holder_staff_map_bak_20261130 AS
SELECT * FROM staging_ai.ph_holder_staff_map;

\echo '--- backup row count (must equal the live table) ---'
SELECT (SELECT count(*) FROM staging_ai.ph_holder_staff_map_bak_20261130)
         AS backup_rows,
       (SELECT count(*) FROM staging_ai.ph_holder_staff_map) AS live_rows;

-- --------------------------------------------------------------------------
-- 1. PRE-CHANGE ASSERTIONS. Each one refuses rather than guessing.
-- --------------------------------------------------------------------------
\echo '--- pre-change state of the three rows ---'
SELECT ph_staff_user_id, staff_id, staff_name, match_basis, confirmed_by
  FROM staging_ai.ph_holder_staff_map
 WHERE ph_staff_user_id IN (122, 49, 271, 229, 123)
 ORDER BY ph_staff_user_id;

DO $$
DECLARE n int;
BEGIN
  -- the two rows to change must exist exactly once and carry the expected
  -- canonical staff_id
  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = 122 AND staff_id = 135;
  IF n <> 1 THEN RAISE EXCEPTION
    'expected exactly 1 row ph=122/staff=135 (Thuwaraga), found %', n; END IF;

  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = 49 AND staff_id = 134;
  IF n <> 1 THEN RAISE EXCEPTION
    'expected exactly 1 row ph=49/staff=134 (Paul Roshan), found %', n; END IF;

  -- the target PH ids must be free, or one person's row would overwrite
  -- another's identity
  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id IN (229, 123);
  IF n <> 0 THEN RAISE EXCEPTION
    'target ph id 229 or 123 is already mapped (% row(s)) - refusing', n; END IF;

  -- Mathumathy: neither the PH id nor the staff_id may already be mapped
  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = 271 OR staff_id = 364;
  IF n <> 0 THEN RAISE EXCEPTION
    'ph 271 or staff 364 (Mathumathy) is already mapped (% row(s))', n; END IF;

  -- staff 364 must be a real directory person, verified not assumed
  SELECT count(*) INTO n FROM staging_ai.v_staff_directory
   WHERE staff_id = 364 AND name ILIKE '%athumath%';
  IF n <> 1 THEN RAISE EXCEPTION
    'staff_id 364 is not a unique directory row named Mathumathy (found %)', n;
  END IF;
  RAISE NOTICE 'all pre-change assertions passed';
END $$;

-- --------------------------------------------------------------------------
-- 2. THE TWO PH-ID CORRECTIONS.
--    staff_id is NOT in the SET list: the canonical key must not move.
--    Each statement is scoped by BOTH ids so it cannot touch another row.
-- --------------------------------------------------------------------------
UPDATE staging_ai.ph_holder_staff_map
   SET ph_staff_user_id = 229,
       match_basis = coalesce(match_basis, '')
                     || ' | PH ID CORRECTED 122->229 on 2026-11-30,'
                     || ' approved by Apirame (requester); staff_id unchanged',
       confirmed_by = 'Apirame (requester) 2026-11-30; DB-owner approval'
                      || ' recorded separately',
       confirmed_at = now()
 WHERE ph_staff_user_id = 122 AND staff_id = 135;

UPDATE staging_ai.ph_holder_staff_map
   SET ph_staff_user_id = 123,
       match_basis = coalesce(match_basis, '')
                     || ' | PH ID CORRECTED 49->123 on 2026-11-30,'
                     || ' approved by Apirame (requester); staff_id unchanged',
       confirmed_by = 'Apirame (requester) 2026-11-30; DB-owner approval'
                      || ' recorded separately',
       confirmed_at = now()
 WHERE ph_staff_user_id = 49 AND staff_id = 134;

-- --------------------------------------------------------------------------
-- 3. MATHUMATHY. An INSERT, because she has no row at all.
--    Identity is evidenced by THREE authoritative sources: the unique
--    directory row 364, her v_person_links row, and her own My Work sheet
--    titled "My Work - Mathumathy Velupillai". NOT by a name match.
--    Team membership (PH team 19) is confirmed separately by the requester
--    and by ph_allocation_employee - it is NOT implied by this mapping.
-- --------------------------------------------------------------------------
INSERT INTO staging_ai.ph_holder_staff_map
       (ph_employee_id, ph_employee_name, ph_staff_user_id,
        staff_id, staff_name, match_basis, confirmed_by, confirmed_at,
        created_by)
SELECT 168, 'Mathumathy', 271, 364, d.name,
       'DIRECTORY 364 unique name match + v_person_links + own My Work'
       || ' sheet title; NOT a fuzzy name match. Department is'
       || ' Merchandising and PH team is 19 - membership confirmed by the'
       || ' requester 2026-11-30, separately from identity',
       'Apirame (requester) 2026-11-30; DB-owner approval recorded separately',
       now(), 'identity migration 2026-11-30'
  FROM staging_ai.v_staff_directory d
 WHERE d.staff_id = 364;

-- --------------------------------------------------------------------------
-- 4. POST-CHANGE ASSERTIONS. Exactly 3 rows affected; nothing else moved.
-- --------------------------------------------------------------------------
DO $$
DECLARE n int; total_before int; total_after int;
BEGIN
  SELECT count(*) INTO total_before
    FROM staging_ai.ph_holder_staff_map_bak_20261130;
  SELECT count(*) INTO total_after FROM staging_ai.ph_holder_staff_map;
  IF total_after <> total_before + 1 THEN RAISE EXCEPTION
    'row count moved from % to %; expected exactly one INSERT',
    total_before, total_after; END IF;

  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE (ph_staff_user_id, staff_id) IN ((229,135),(123,134),(271,364));
  IF n <> 3 THEN RAISE EXCEPTION
    'expected the 3 corrected rows, found %', n; END IF;

  -- the old PH ids must be gone
  SELECT count(*) INTO n FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id IN (122, 49);
  IF n <> 0 THEN RAISE EXCEPTION
    'old ph id 122 or 49 still present (% row(s))', n; END IF;

  -- still 1:1 - no fan-in, no fan-out
  SELECT count(*) INTO n FROM (
    SELECT staff_id FROM staging_ai.ph_holder_staff_map
     WHERE staff_id IS NOT NULL GROUP BY staff_id HAVING count(*) > 1) x;
  IF n <> 0 THEN RAISE EXCEPTION 'fan-in: % staff_id now mapped twice', n; END IF;
  SELECT count(*) INTO n FROM (
    SELECT ph_staff_user_id FROM staging_ai.ph_holder_staff_map
     GROUP BY ph_staff_user_id HAVING count(*) > 1) x;
  IF n <> 0 THEN RAISE EXCEPTION 'fan-out: % ph id now maps twice', n; END IF;

  -- NOTHING else changed: every other row must be byte-identical
  SELECT count(*) INTO n FROM (
    SELECT ph_staff_user_id, staff_id FROM staging_ai.ph_holder_staff_map
     WHERE ph_staff_user_id NOT IN (229,123,271)
    EXCEPT
    SELECT ph_staff_user_id, staff_id
      FROM staging_ai.ph_holder_staff_map_bak_20261130
     WHERE ph_staff_user_id NOT IN (122,49)) x;
  IF n <> 0 THEN RAISE EXCEPTION
    'an unrelated row changed (% difference(s))', n; END IF;

  RAISE NOTICE 'all post-change assertions passed';
END $$;

\echo '--- post-change state (read back) ---'
SELECT ph_staff_user_id, staff_id, staff_name, confirmed_by
  FROM staging_ai.ph_holder_staff_map
 WHERE staff_id IN (135, 134, 364) ORDER BY staff_id;

-- ===========================================================================
--  DEFAULT IS ROLLBACK. Nothing is persisted by running this as shipped.
--  Review the output above, then change this to COMMIT and re-run.
-- ===========================================================================
ROLLBACK;
-- COMMIT;

-- ===========================================================================
--  ROLLBACK AFTER A COMMIT
--    The backup table survives a commit. To restore:
--
--      BEGIN;
--      DELETE FROM staging_ai.ph_holder_staff_map;
--      INSERT INTO staging_ai.ph_holder_staff_map
--        SELECT * FROM staging_ai.ph_holder_staff_map_bak_20261130;
--      -- verify 24 rows and the old ph ids 122 / 49 are back:
--      SELECT count(*) FROM staging_ai.ph_holder_staff_map;
--      SELECT ph_staff_user_id, staff_id FROM staging_ai.ph_holder_staff_map
--       WHERE ph_staff_user_id IN (122, 49);
--      COMMIT;
--
--  AFTER A COMMIT, ON THIS MACHINE
--    Rebuild the three team registries so they agree with the bridge:
--      python <scratch>/regen_sources.py --apply      (read-only on the DB)
--    Then confirm coverage moves to 5/6 (team19) and 5/6 (team23):
--      python automation/run_three_source_checkpoint.py --eod-previous-day \
--             --team team19
--    Thuwaraga, Paul Roshan and Mathumathy should leave unresolved_members.
--    Neethira Bens stays, with display_staff_id "NO ID".
-- ===========================================================================
