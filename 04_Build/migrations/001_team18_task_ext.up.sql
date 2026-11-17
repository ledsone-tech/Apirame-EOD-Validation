-- ===========================================================================
-- 001_team18_task_ext  (UP)   Route A: additive extension, one new table
-- ===========================================================================
--
-- STATUS: NOT APPLIED ANYWHERE. Written 2026-11-16 for the Phase 1 design
-- gate. Apply only to an approved development database, never to
-- order_management_copy, and only after Suman answers Q1 (Route A or B).
--
-- Why this shape
-- --------------
-- `staging_ai.person_board_post` stays the single write authority: 16,407
-- rows, twenty-five producers, and the employees' own My Work sheets all
-- read it today. This migration adds the fields the requirements ask for
-- that have nowhere to live, keyed 1:1 on the existing post_id, and nothing
-- else. History reuses `person_board_event`; no second event table is
-- created, as the requirements' own section 4 asks ("NOT a second
-- uncoordinated editable task database").
--
-- What this does NOT do
-- ---------------------
--   * It does not alter person_board_post or person_board_event.
--   * It does not migrate or copy any existing row.
--   * It does not grant anything to a production role.
--   * It creates no trigger that writes back to a bot-owned table.
--
-- Rollback: 001_team18_task_ext.down.sql drops exactly what this creates.
-- Because nothing existing is altered, the rollback is total.
--
-- Pre-flight (run first, expect 0 rows):
--   SELECT 1 FROM information_schema.tables
--    WHERE table_schema='staging_ai' AND table_name='ph_team18_task_ext';
-- ===========================================================================

BEGIN;

-- --------------------------------------------------------------------------
-- Enumerated vocabularies. Created as CHECK constraints rather than PG enum
-- types: a CHECK can be changed in one statement when management approves a
-- different taxonomy, an enum type cannot be reordered.
-- --------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS staging_ai.ph_team18_task_ext (
    post_id              bigint      PRIMARY KEY
                                     REFERENCES staging_ai.person_board_post(post_id)
                                     ON DELETE CASCADE,

    -- Identity and ownership -------------------------------------------------
    team_id              integer     NOT NULL DEFAULT 18,
    assignee_staff_id    integer     NOT NULL,
    created_by_staff_id  integer     NOT NULL,

    -- Structured content (requirements section 6) ---------------------------
    task_title           text        NOT NULL,
    task_description     text        NOT NULL,
    deliverable          text        NOT NULL,
    acceptance_criteria  text        NOT NULL,

    -- Priority (requirements section 6; taxonomy pending approval) ----------
    priority_code        text        NOT NULL,
    priority_rank        smallint    NOT NULL,
    priority_justification text,

    -- Timing. Stored UTC-aware, displayed Asia/Colombo. due_at is a
    -- timestamptz, not a date: I-03 recorded that person_board_post.due_on
    -- is date-only, so a per-task 15:00 cutoff cannot be expressed there.
    due_at               timestamptz NOT NULL,
    assigned_at          timestamptz NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now(),

    -- Lifecycle -------------------------------------------------------------
    current_status       text        NOT NULL DEFAULT 'ASSIGNED',
    is_structured        boolean     NOT NULL DEFAULT true,
    structure_errors     text[]      NOT NULL DEFAULT '{}',
    active               boolean     NOT NULL DEFAULT true,
    version              integer     NOT NULL DEFAULT 1,

    CONSTRAINT ph_team18_task_ext_team_ck
        CHECK (team_id = 18),
    CONSTRAINT ph_team18_task_ext_priority_ck
        CHECK (priority_code IN ('P0','P1','P2','P3')),
    CONSTRAINT ph_team18_task_ext_rank_ck
        CHECK (priority_rank BETWEEN 0 AND 3),
    CONSTRAINT ph_team18_task_ext_status_ck
        CHECK (current_status IN (
            'ASSIGNED','ACKNOWLEDGED','IN_PROGRESS','PARTIAL','BLOCKED',
            'DONE_CLAIMED','NOT_DONE','VERIFIED_COMPLETED','REVIEW_REQUIRED',
            'CANCELLED','SYSTEM_CLOSED')),
    CONSTRAINT ph_team18_task_ext_due_ck
        CHECK (due_at >= assigned_at),
    CONSTRAINT ph_team18_task_ext_version_ck
        CHECK (version >= 1),
    -- A P0 must carry its justification (requirements section 6).
    CONSTRAINT ph_team18_task_ext_p0_justified_ck
        CHECK (priority_code <> 'P0'
               OR coalesce(btrim(priority_justification), '') <> ''),
    -- Non-empty structured text, so "   " cannot pass as an acceptance
    -- criterion.
    CONSTRAINT ph_team18_task_ext_text_ck
        CHECK (btrim(task_title) <> '' AND btrim(task_description) <> ''
               AND btrim(deliverable) <> ''
               AND btrim(acceptance_criteria) <> '')
);

COMMENT ON TABLE staging_ai.ph_team18_task_ext IS
    'Route A additive extension for the Team 18 pilot. 1:1 with '
    'person_board_post. Holds only fields with no existing home. '
    'person_board_post remains the write authority; history lives in '
    'person_board_event. Created by migration 001.';

COMMENT ON COLUMN staging_ai.ph_team18_task_ext.version IS
    'Optimistic concurrency. A writer sends the version it read; a mismatch '
    'is a lost-update conflict and the write is refused.';

COMMENT ON COLUMN staging_ai.ph_team18_task_ext.current_status IS
    'Derived only from authorised staff updates or designated system '
    'actions. DONE_CLAIMED never becomes VERIFIED_COMPLETED automatically.';

-- --------------------------------------------------------------------------
-- Indexes. The queue is read per assignee in priority order, and the two
-- checkpoints read it per day.
-- --------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS ph_team18_task_ext_queue_idx
    ON staging_ai.ph_team18_task_ext
       (assignee_staff_id, priority_rank, due_at, assigned_at, post_id)
    WHERE active;

CREATE INDEX IF NOT EXISTS ph_team18_task_ext_due_idx
    ON staging_ai.ph_team18_task_ext (due_at)
    WHERE active;

CREATE INDEX IF NOT EXISTS ph_team18_task_ext_status_idx
    ON staging_ai.ph_team18_task_ext (current_status)
    WHERE active;

-- --------------------------------------------------------------------------
-- Idempotent scheduler run keys (gap G6). A checkpoint run is identified by
-- (work date, checkpoint, team). A second run on the same key is a repeat
-- and must not produce a second set of escalations - test T10.
--
-- This is deliberately a separate small table rather than rows in
-- person_board_event: requirements section 5 warns against conflating a
-- scheduler run log with task history, and an event row per run would show
-- up in employees' own task history.
-- --------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS staging_ai.ph_team18_checkpoint_run (
    run_key        text        PRIMARY KEY,
    work_date      date        NOT NULL,
    checkpoint     text        NOT NULL,
    team_id        integer     NOT NULL DEFAULT 18,
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    status         text        NOT NULL DEFAULT 'RUNNING',
    attempt        integer     NOT NULL DEFAULT 1,
    snapshot_id    text,
    people_checked integer,
    tasks_checked  integer,
    error          text,

    CONSTRAINT ph_team18_checkpoint_run_cp_ck
        CHECK (checkpoint IN ('ASSIGNMENT_0900','EOD_1500')),
    CONSTRAINT ph_team18_checkpoint_run_status_ck
        CHECK (status IN ('RUNNING','OK','FAILED','SKIPPED_NOT_WORKDAY',
                          'SKIPPED_DUPLICATE'))
);

COMMENT ON TABLE staging_ai.ph_team18_checkpoint_run IS
    'One row per checkpoint run key (work date, checkpoint, team). Makes a '
    'repeated run detectable so it cannot escalate twice. Created by '
    'migration 001.';

CREATE INDEX IF NOT EXISTS ph_team18_checkpoint_run_date_idx
    ON staging_ai.ph_team18_checkpoint_run (work_date, checkpoint);

-- --------------------------------------------------------------------------
-- Escalation state (gap G8). The existing eod_escalation_log is the
-- transport's own log and uses TEAM_LEAD / MANAGEMENT tiers; the pilot needs
-- the five named tiers and an acknowledgement trail. This table records what
-- the engine decided; it does not send anything.
-- --------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS staging_ai.ph_team18_escalation (
    escalation_id   bigserial   PRIMARY KEY,
    run_key         text        NOT NULL
                                REFERENCES staging_ai.ph_team18_checkpoint_run(run_key)
                                ON DELETE CASCADE,
    dedupe_key      text        NOT NULL,
    work_date       date        NOT NULL,
    trigger_code    text        NOT NULL,
    task_ref        text,
    subject_staff_id integer,
    tier            smallint    NOT NULL,
    recipient_label text        NOT NULL,
    recipient_staff_id integer,
    reason          text        NOT NULL,
    state           text        NOT NULL DEFAULT 'RECORDED_NOT_SENT',
    attempts        integer     NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    sent_at         timestamptz,
    acknowledged_at timestamptz,
    acknowledged_by integer,
    resolved_at     timestamptz,
    resolution      text,

    CONSTRAINT ph_team18_escalation_tier_ck  CHECK (tier BETWEEN 1 AND 5),
    CONSTRAINT ph_team18_escalation_state_ck
        CHECK (state IN ('RECORDED_NOT_SENT','SUPPRESSED_UNAPPROVED',
                         'SENT','FAILED','ACKNOWLEDGED','RESOLVED')),
    -- One escalation per cause per day per tier, whatever the retry count.
    CONSTRAINT ph_team18_escalation_dedupe_uq UNIQUE (dedupe_key)
);

COMMENT ON TABLE staging_ai.ph_team18_escalation IS
    'Escalation decisions for the Team 18 pilot on the five named tiers. '
    'Default state RECORDED_NOT_SENT: nothing is transmitted until '
    'recipients, channels and SLAs are approved. Created by migration 001.';

CREATE INDEX IF NOT EXISTS ph_team18_escalation_day_idx
    ON staging_ai.ph_team18_escalation (work_date, tier);

COMMIT;

-- ===========================================================================
-- Post-apply verification (expect 3 rows)
--   SELECT table_name FROM information_schema.tables
--    WHERE table_schema = 'staging_ai'
--      AND table_name LIKE 'ph_team18%' ORDER BY 1;
--
-- Grants are deliberately omitted. The pilot's application role must be
-- named and approved before anything is granted; granting here would be
-- inventing an authorisation.
-- ===========================================================================
