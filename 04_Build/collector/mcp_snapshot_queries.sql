-- Read-only queries that produce a snapshot for collector/mcp_summary.py.
-- Run them through the read-only Postgres MCP server for `staging_ai`
-- (the order_management_copy data). They only SELECT.
--
-- Replace before running:
--   <STAFF_USER_IDS>  the staff_user_id of every person in config/teams.json,
--                     e.g. 94,74,230,...  (one comma list, no spaces)
--   <WORK_DATE>       the work date, YYYY-MM-DD (Asia/Colombo)
--
-- Save the results as 03_Data/mcp_snapshot_<WORK_DATE>.json (git-ignored):
--   "meta"   : {work_date, captured_at_sl, captured_by, scope, group_fields, limits}
--   "bridge" : one object per row of query 1  {uid, staff_id, staff_name,
--              match_basis, confirmed, event_rows}
--   "groups" : the `g` column of query 2, one string per row, unchanged
-- A staff_user_id missing from query 1 has no staff_id bridge: the report
-- shows that person as UNMAPPED (never as zero).

-- ---------------------------------------------------------------------------
-- 1. Bridge: PH Dashboard staffUserId -> staff_id (the only sanctioned join),
--    plus how many sheet-update rows exist for each person.
-- ---------------------------------------------------------------------------
WITH m AS (
  SELECT ph_staff_user_id AS uid, staff_id, staff_name, match_basis,
         confirmed_at IS NOT NULL AS confirmed
    FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])),
e AS (
  SELECT staff_id, count(*) AS ev
    FROM staging_ai.person_board_event
   WHERE staff_id IN (SELECT staff_id FROM m)
   GROUP BY staff_id)
SELECT m.uid, m.staff_id, m.staff_name, m.match_basis, m.confirmed,
       coalesce(e.ev, 0) AS event_rows
  FROM m LEFT JOIN e USING (staff_id)
 ORDER BY m.uid;

-- ---------------------------------------------------------------------------
-- 2. Task groups: every task in scope (created on the work date, closed on
--    it, or carried forward open), grouped by what the rules engine reads.
--    Field order in `g`:
--    staff_id | close_note[:40] | has_link | withdrawn | lead_rejected |
--    lead_approved | closed | closed_today | lead_mirror | assigned_today |
--    has_own_event | latest_own_progress[:60] | has_proof | n_tasks
--    (`closed_today` is NULL, so dropped by concat_ws, for an open task; the
--    loader restores it as 0 and refuses any other 13-field line.)
-- ---------------------------------------------------------------------------
WITH s AS (
  SELECT staff_id FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])),
sc AS (
  SELECT p.post_id, p.staff_id, p.close_note, p.closed_at, p.created_by,
         (p.created_at AT TIME ZONE 'Asia/Colombo')::date AS cd,
         (p.closed_at  AT TIME ZONE 'Asia/Colombo')::date AS xd
    FROM staging_ai.person_board_post p
   WHERE p.staff_id IN (SELECT staff_id FROM s)
     AND ((p.created_at AT TIME ZONE 'Asia/Colombo')::date = DATE '<WORK_DATE>'
       OR (p.closed_at  AT TIME ZONE 'Asia/Colombo')::date = DATE '<WORK_DATE>'
       OR ((p.created_at AT TIME ZONE 'Asia/Colombo')::date < DATE '<WORK_DATE>'
           AND p.closed_at IS NULL))),
ev AS (
  SELECT sc.*, l.event_id, l.progress, l.proof
    FROM sc LEFT JOIN LATERAL (
      SELECT e.event_id, e.progress, e.proof
        FROM staging_ai.person_board_event e
       WHERE e.item_id = 'BP-' || sc.post_id AND e.staff_id = sc.staff_id
         -- F-02/F-11: bound the lookup to the work date's 15:00 cutoff. Without
         -- this the join took the person's latest event of all time, so a
         -- report for a past date absorbed events created after it and was not
         -- reproducible. "At or before the cutoff" rather than "on the work
         -- date" so that a claim carried forward from an earlier day survives.
         AND e.at < (DATE '<WORK_DATE>' + TIME '15:00') AT TIME ZONE 'Asia/Colombo'
       ORDER BY e.at DESC LIMIT 1) l ON true),
g AS (
  SELECT staff_id,
         regexp_replace(left(coalesce(close_note,''),40), '[|\r\n]', ' ', 'g') AS np,
         (coalesce(close_note,'') ~* 'https?://')::int AS lk,
         (coalesce(close_note,'') ~* 'WITHDRAWN')::int AS wd,
         (coalesce(close_note,'') ~* 'REJECTED BY LEAD|LEAD_DECIDED REJECTED')::int AS rj,
         (coalesce(close_note,'') ~* 'LEAD_DECIDED APPROVED')::int AS ap,
         (closed_at IS NOT NULL)::int AS cl,
         (xd = DATE '<WORK_DATE>')::int AS ct,
         (coalesce(created_by,'') LIKE '%LEAD_REVIEW_MIRROR%')::int AS mi,
         (cd = DATE '<WORK_DATE>')::int AS asg,
         (event_id IS NOT NULL)::int AS he,
         regexp_replace(left(coalesce(progress,''),60), '[|\r\n]', ' ', 'g') AS pr,
         (coalesce(proof,'') <> '')::int AS hp,
         count(*) AS n
    FROM ev GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13)
SELECT concat_ws('|', staff_id, np, lk, wd, rj, ap, cl, ct, mi, asg, he, pr, hp, n) AS g
  FROM g ORDER BY staff_id, n DESC;

-- ---------------------------------------------------------------------------
-- 3. Independent total (used by automation/capture_snapshot.py to prove the
--    group counts of query 2 add up; sum of n_tasks must equal this).
-- ---------------------------------------------------------------------------
WITH s AS (SELECT staff_id FROM staging_ai.ph_holder_staff_map WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[]))
SELECT count(*) AS tasks_in_scope FROM staging_ai.person_board_post p
 WHERE p.staff_id IN (SELECT staff_id FROM s)
   AND ((p.created_at AT TIME ZONE 'Asia/Colombo')::date = DATE '<WORK_DATE>'
     OR (p.closed_at AT TIME ZONE 'Asia/Colombo')::date = DATE '<WORK_DATE>'
     OR ((p.created_at AT TIME ZONE 'Asia/Colombo')::date < DATE '<WORK_DATE>' AND p.closed_at IS NULL));

-- ---------------------------------------------------------------------------
-- 4. Each person's own My Work sheet id (-> 03_Data/mywork_links.json).
-- ---------------------------------------------------------------------------
SELECT m.ph_staff_user_id AS uid, l.sheet_id
  FROM staging_ai.ph_holder_staff_map m
  JOIN staging_ai.ph_sheet_link l ON l.kind = 'PERSON' AND l.ph_staff_id = m.staff_id
 WHERE m.ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])
   AND coalesce(l.sheet_id, '') <> ''
 ORDER BY 1;
