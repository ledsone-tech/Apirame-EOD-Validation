-- ===========================================================================
-- 001_team18_task_ext  (DOWN)   Full rollback of the Route A extension
-- ===========================================================================
--
-- Drops exactly what 001_team18_task_ext.up.sql created and nothing else.
--
-- This rollback is total because the UP migration is purely additive: it
-- altered no existing table, migrated no row and created no trigger on a
-- bot-owned object. After this runs, the schema is byte-for-byte what it was
-- before the migration, and `person_board_post` / `person_board_event` have
-- never been touched in either direction.
--
-- Order matters: ph_team18_escalation references ph_team18_checkpoint_run.
-- Dropped explicitly in dependency order rather than with CASCADE, so that
-- an unexpected dependent object raises an error instead of being silently
-- destroyed.
--
-- Data loss: yes, and only of data this migration's own tables hold -
-- checkpoint run keys, recorded escalations and the extension fields. Export
-- them first if a pilot has been running:
--   \copy (SELECT * FROM staging_ai.ph_team18_task_ext)        TO 'task_ext.csv'  CSV HEADER
--   \copy (SELECT * FROM staging_ai.ph_team18_checkpoint_run)  TO 'runs.csv'      CSV HEADER
--   \copy (SELECT * FROM staging_ai.ph_team18_escalation)      TO 'escalation.csv' CSV HEADER
-- ===========================================================================

BEGIN;

DROP INDEX IF EXISTS staging_ai.ph_team18_escalation_day_idx;
DROP TABLE IF EXISTS staging_ai.ph_team18_escalation;

DROP INDEX IF EXISTS staging_ai.ph_team18_checkpoint_run_date_idx;
DROP TABLE IF EXISTS staging_ai.ph_team18_checkpoint_run;

DROP INDEX IF EXISTS staging_ai.ph_team18_task_ext_status_idx;
DROP INDEX IF EXISTS staging_ai.ph_team18_task_ext_due_idx;
DROP INDEX IF EXISTS staging_ai.ph_team18_task_ext_queue_idx;
DROP TABLE IF EXISTS staging_ai.ph_team18_task_ext;

COMMIT;

-- ===========================================================================
-- Post-rollback verification (expect 0 rows)
--   SELECT table_name FROM information_schema.tables
--    WHERE table_schema = 'staging_ai' AND table_name LIKE 'ph_team18%';
--
-- And confirm the production tables are untouched (expect the counts you
-- recorded before the migration):
--   SELECT count(*) FROM staging_ai.person_board_post;
--   SELECT count(*) FROM staging_ai.person_board_event;
-- ===========================================================================
