"""
How many tasks were really assigned today, from the database.

The My Work sheet cannot answer this. It carries no assignment date - and
column B is the feed refresh time, one value for the whole sheet, so using
it would be inventing a timestamp. The database can answer it, and this
module holds the verified query and the rules for reading it.

Verified against the live schema on 2026-11-16:

  staging_ai.person_board_post.created_at   timestamptz NOT NULL  <- the
      only record of when a task became this person's. There is **no**
      `assigned_at` column.
  staging_ai.person_board_post.staff_id     integer NOT NULL      <- owner
  staging_ai.person_board_event.action      has no ASSIGNED or REASSIGNED
      value (CLOSED_WITH_PROOF, DONE_NEEDS_PROOF, BLOCKED_TO_BOT,
      PROGRESS, NEEDS_VALIDATION, LEAD_VALIDATED, LEAD_REJECTED, ACCEPTED,
      CHALLENGED, ...). So **reassignment is not tracked anywhere** and must
      be reported NOT_VERIFIABLE rather than guessed.

Three counts are therefore distinguishable, and one is not:

  new_today         created in the Colombo calendar day   VERIFIED
  new_before_0900   created before the 09:00 cutoff       VERIFIED
  new_after_0900    created at or after the cutoff        VERIFIED
  reassigned_today  --                                    NOT_VERIFIABLE

What counts as an assignment to a person
----------------------------------------
A row in `person_board_post` is not automatically work the employee can
see. Three exclusions, each with a reason:

* **priority** must be TASK or URGENT. NOTICE and INFO are things to read.
* **not gate-held.** A task the Prime gate refused still has a post_id, but
  `closed_at` is set and `close_note` starts QUALITY_HOLD or
  HELD_BY_PRIME_GATE. It never reaches the person, so counting it as an
  assignment would credit the team with work nobody received.
* **not a lead mirror.** `created_by LIKE '%LEAD_REVIEW_MIRROR%'` rows are
  a lead's copy of somebody else's task.

`created_today_raw` keeps the unfiltered count so the gap between "created"
and "actually delivered" stays visible instead of being silently dropped.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

VERIFIED = "VERIFIED"
NOT_VERIFIABLE = "NOT_VERIFIABLE"

#: Read-only. Bind :work_date, :staff_ids, :cutoff_time and :tz. Returns one
#: row per person.
#:
#: The cutoff and the zone are BOUND PARAMETERS, not text substituted into
#: the statement: they come from `collector.checkpoints`, which validates
#: them, and they reach the server as values. `assignment_facts_live` is the
#: one caller and fills them from the configuration, so moving the
#: checkpoint in `config/team18_pilot.json` moves this split with it.
ASSIGNMENT_COUNTS_SQL = """
WITH b AS (
  SELECT (DATE %(work_date)s)::timestamp AT TIME ZONE %(tz)s
           AS day_start,
         ((DATE %(work_date)s) + 1)::timestamp AT TIME ZONE %(tz)s
           AS day_end,
         ((DATE %(work_date)s) + %(cutoff_time)s::time)::timestamp
           AT TIME ZONE %(tz)s AS cutoff
),
scoped AS (
  SELECT p.staff_id, p.post_id, p.priority, p.created_at, p.closed_at,
         p.close_note, p.created_by, b.day_start, b.day_end, b.cutoff,
         (p.priority IN ('TASK','URGENT'))                      AS is_task,
         (coalesce(p.close_note,'') LIKE 'QUALITY_HOLD%%'
          OR coalesce(p.close_note,'') LIKE 'HELD_BY_PRIME_GATE%%')
                                                                AS held,
         (coalesce(p.created_by,'') LIKE '%%LEAD_REVIEW_MIRROR%%')
                                                                AS mirror,
         -- The Central Task Queue stamps this on every post it creates
         -- (`queue_reconcile.source_ref_for`), so the board itself says
         -- which tasks the queue is responsible for. A queue DRAFT has
         -- no post at all, which is why "published" can be counted here
         -- and drafts are excluded by construction rather than by a
         -- filter somebody could forget.
         (coalesce(p.source_ref,'') LIKE 'TEAM18-QUEUE-%%')
                                                                AS from_queue
    FROM staging_ai.person_board_post p CROSS JOIN b
   WHERE p.staff_id = ANY(%(staff_ids)s)
)
SELECT staff_id,
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < day_end
       ) AS created_today_raw,
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < day_end
           AND is_task AND NOT held AND NOT mirror
       ) AS new_today,
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < cutoff
           AND is_task AND NOT held AND NOT mirror
       ) AS new_before_0900,
       count(*) FILTER (
         WHERE created_at >= cutoff AND created_at < day_end
           AND is_task AND NOT held AND NOT mirror
       ) AS new_after_0900,
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < day_end
           AND is_task AND held
       ) AS held_by_gate_today,
       count(*) FILTER (
         WHERE created_at < day_start AND closed_at IS NULL
       ) AS open_from_earlier_days,
       -- Queue tasks CONFIRMED PUBLISHED AND DELIVERED by the cutoff.
       -- `NOT held` is the same rule the other counts use: a post the
       -- Prime gate refused exists but never reached the person, so
       -- counting it as a delivered assignment is the BP-294275 error.
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < cutoff
           AND from_queue AND is_task AND NOT held AND NOT mirror
       ) AS queue_published_before_cutoff,
       -- Published but gate-refused. Carried separately so a zero in
       -- the column above can be explained as a DELIVERY fault rather
       -- than read as "the queue published nothing".
       count(*) FILTER (
         WHERE created_at >= day_start AND created_at < day_end
           AND from_queue AND is_task AND held
       ) AS queue_held_today
  FROM scoped
 GROUP BY staff_id
 ORDER BY staff_id
"""


@dataclass(frozen=True)
class AssignmentFacts:
    """One person's assignment counts for one work date."""

    staff_id: int
    created_today_raw: int = 0
    new_today: int = 0
    new_before_0900: int = 0
    new_after_0900: int = 0
    held_by_gate_today: int = 0
    open_from_earlier_days: int = 0
    #: Queue tasks confirmed published AND delivered by the cutoff.
    queue_published_before_cutoff: int = 0
    #: Published by the queue but refused by the gate, so never seen.
    queue_held_today: int = 0
    verification: str = VERIFIED

    @property
    def reassigned_today(self) -> str:
        """Always NOT_VERIFIABLE: no event records a reassignment."""
        return NOT_VERIFIABLE

    def as_dict(self) -> dict:
        return {**self.__dict__}


def unknown(staff_id: int) -> AssignmentFacts:
    """What to report when the database was not consulted.

    Every count is zero *and* the verification says so, which is what stops
    a caller printing a bare 0 as if it were a measured fact.
    """
    return AssignmentFacts(staff_id=staff_id, verification=NOT_VERIFIABLE)


def from_rows(rows: list[dict]) -> dict[int, AssignmentFacts]:
    out: dict[int, AssignmentFacts] = {}
    for r in rows or []:
        out[int(r["staff_id"])] = AssignmentFacts(
            staff_id=int(r["staff_id"]),
            created_today_raw=int(r.get("created_today_raw") or 0),
            new_today=int(r.get("new_today") or 0),
            new_before_0900=int(r.get("new_before_0900") or 0),
            new_after_0900=int(r.get("new_after_0900") or 0),
            held_by_gate_today=int(r.get("held_by_gate_today") or 0),
            queue_published_before_cutoff=int(
                r.get("queue_published_before_cutoff") or 0),
            queue_held_today=int(r.get("queue_held_today") or 0),
            open_from_earlier_days=int(
                r.get("open_from_earlier_days") or 0),
            verification=VERIFIED)
    return out


def load(path: Path | str | None) -> dict[int, AssignmentFacts]:
    """Read a saved result of ASSIGNMENT_COUNTS_SQL.

    The file is a JSON object: {"work_date": "...", "rows": [...]}. Saving
    the query result keeps the 09:00 report reproducible: a report rebuilt
    next week uses the counts as they were, not as they are now.
    """
    if path is None:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return from_rows(data.get("rows", []))


def facts_for(facts: dict[int, AssignmentFacts],
              staff_id: int) -> AssignmentFacts:
    return facts.get(staff_id) or unknown(staff_id)
