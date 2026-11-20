-- ===========================================================================
-- Task-grain snapshot queries for the Team 18 central task queue pilot.
-- READ ONLY. Every statement is a SELECT; they go through
-- collector.sources.assert_read_only like the rest of the tool.
--
-- Why these exist alongside mcp_snapshot_queries.sql
-- --------------------------------------------------
-- The existing query 2 groups tasks by the fields the rules engine reads and
-- keeps only `count(*)` per group. That is efficient and it is fine for a
-- per-person verdict, but it throws away `post_id`. Once the identity is
-- gone, a status, a note and a proof link can only be tied back to a task by
-- the position of their row - which is finding F-12.
--
-- These queries keep one row per task, carrying `BP-<post_id>`, so identity
-- survives collection, aggregation and reporting. The grouped queries are
-- left exactly as they are: the team-sheet pipeline still uses them, and
-- nothing about this file changes that behaviour.
--
-- Replace before running. The caller's two values are the staff list and
-- the work date; the other three are CONFIGURED and must come from
-- `collector.checkpoints.fill_windows`, which validates each one, rather
-- than being typed in - that is the whole point of their being placeholders
-- and not the literals they used to be.
--   <STAFF_IDS>       staff_id list for the pilot roster, e.g. 85,122,136
--   <WORK_DATE>       the work date, YYYY-MM-DD, in <TZ>
--   <CUTOFF>          the checkpoint time, HH:MM  (config assignment_checkpoint
--                     / eod_checkpoint)
--   <TZ>              the IANA zone              (config timezone)
--   <LOOKBACK_DAYS>   task-history window, days  (config
--                     windows.task_history_lookback_days)
--
--     python -c "import sys; sys.path.insert(0,'04_Build'); --       from collector import checkpoints as c; --       print(c.fill_windows(open('04_Build/collector/task_grain_queries.sql').read()))"
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- 1. Tasks in scope, one row each, identity preserved.
--    Scope matches the grouped query: created on the work date, closed on it,
--    or carried forward open. The LATERAL join is bounded to the checkpoint,
--    the F-02/F-11 fix, so a report for a past date is reproducible.
-- ---------------------------------------------------------------------------
SELECT p.post_id,
       'BP-' || p.post_id                             AS bp_ref,
       p.staff_id,
       coalesce(p.close_note, '')                     AS close_note,
       (coalesce(p.close_note,'') ~* 'https?://')     AS has_link,
       (coalesce(p.close_note,'') ~* 'WITHDRAWN')     AS withdrawn,
       (coalesce(p.close_note,'') ~* 'REJECTED BY LEAD|LEAD_DECIDED REJECTED')
                                                      AS lead_rejected,
       (coalesce(p.close_note,'') ~* 'LEAD_DECIDED APPROVED')
                                                      AS lead_approved,
       (p.closed_at IS NOT NULL)                      AS closed,
       ((p.closed_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>')
                                                      AS closed_today,
       (coalesce(p.created_by,'') LIKE '%LEAD_REVIEW_MIRROR%')
                                                      AS lead_mirror,
       ((p.created_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>')
                                                      AS assigned_today,
       coalesce(p.created_by, '')                     AS created_by,
       (l.event_id IS NOT NULL)                       AS has_own_event,
       coalesce(l.progress, '')                       AS progress,
       (coalesce(l.proof,'') <> '')                   AS has_proof,
       coalesce(l.proof, '')                          AS proof,
       coalesce(l.note, '')                           AS note,
       l.at                                           AS event_at,
       (p.created_at AT TIME ZONE '<TZ>')     AS assigned_at
  FROM staging_ai.person_board_post p
  LEFT JOIN LATERAL (
       SELECT e.event_id, e.progress, e.proof, e.note, e.at
         FROM staging_ai.person_board_event e
        WHERE e.item_id = 'BP-' || p.post_id
          AND e.staff_id = p.staff_id
          AND e.at < (DATE '<WORK_DATE>' + TIME '<CUTOFF>')
                     AT TIME ZONE '<TZ>'
        ORDER BY e.at DESC
        LIMIT 1) l ON true
 WHERE p.staff_id = ANY('{<STAFF_IDS>}'::int[])
   AND ((p.created_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR (p.closed_at  AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR ((p.created_at AT TIME ZONE '<TZ>')::date < DATE '<WORK_DATE>'
         AND p.closed_at IS NULL))
 ORDER BY p.staff_id, p.post_id;

-- ---------------------------------------------------------------------------
-- 2. Feed health, for F-10. Classified by collector/feed_health.py; this
--    query must stay identical to FEED_HEALTH_SQL in that module (a test
--    asserts it).
-- ---------------------------------------------------------------------------
SELECT m.staff_id,
       m.read_state,
       m.last_read_status,
       m.last_read_at,
       m.last_ok_at,
       m.down_since,
       m.key_ok
  FROM staging_ai.mywork_sheet_state m
 WHERE m.staff_id = ANY('{<STAFF_IDS>}'::int[])
 ORDER BY m.staff_id;

-- ---------------------------------------------------------------------------
-- 3. Every employee update in scope, for the alignment check. Not just the
--    latest one per task: F-12 asks whether an update is attached to the
--    wrong task, which can only be seen by looking at all of them.
-- ---------------------------------------------------------------------------
SELECT e.event_id, e.item_id, e.staff_id, e.at, e.progress,
       (coalesce(e.proof,'') <> '') AS has_proof
  FROM staging_ai.person_board_event e
 WHERE e.staff_id = ANY('{<STAFF_IDS>}'::int[])
   AND e.at < (DATE '<WORK_DATE>' + TIME '<CUTOFF>')
              AT TIME ZONE '<TZ>'
   AND e.at >= (DATE '<WORK_DATE>' - INTERVAL '<LOOKBACK_DAYS> days')
 ORDER BY e.staff_id, e.at DESC;

-- ---------------------------------------------------------------------------
-- 4. Independent task count, to prove query 1 returned everything.
--    Must equal the row count of query 1.
-- ---------------------------------------------------------------------------
SELECT count(*) AS tasks_in_scope
  FROM staging_ai.person_board_post p
 WHERE p.staff_id = ANY('{<STAFF_IDS>}'::int[])
   AND ((p.created_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR (p.closed_at  AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR ((p.created_at AT TIME ZONE '<TZ>')::date < DATE '<WORK_DATE>'
         AND p.closed_at IS NULL));

-- ---------------------------------------------------------------------------
-- 5. The Route A extension, when migration 001 has been applied to a
--    development database. Left as a LEFT JOIN so the pipeline works
--    unchanged before the table exists.
--
--    SELECT x.post_id, x.task_title, x.deliverable, x.acceptance_criteria,
--           x.priority_code, x.priority_rank, x.due_at, x.assigned_at,
--           x.created_by_staff_id, x.current_status, x.version
--      FROM staging_ai.ph_team18_task_ext x
--     WHERE x.assignee_staff_id = ANY('{<STAFF_IDS>}'::int[])
--       AND x.active;
-- ---------------------------------------------------------------------------
