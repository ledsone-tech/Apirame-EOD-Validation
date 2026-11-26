"""Mirroring today's assigned tasks onto the DM Central Task Queue.

The lead asked to see the whole day in one place, including the tasks the
bots assigned. Those tasks ALREADY exist in `person_board_post` and are
already on each employee's My Work sheet, so what goes on the queue is a
READ-ONLY MIRROR. The danger this file guards is a mirror becoming a second
task: `source_ref` is `<TEAM>-QUEUE-<Task ID>`, which for an invented id
matches nothing in the database, so `existing_submission` would answer
NOT_SUBMITTED and the employee would receive a duplicate of work the bot
already gave them.

Fixtures are synthetic. `MEMBER_X` stands in for a person.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_sources as ds                      # noqa: E402
from collector import queue_intake as qi                     # noqa: E402
from collector import task_identity as ti                    # noqa: E402

import import_assigned_tasks_to_queue as iat                 # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))
HEADER = ["Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher",
          "Task Title", "Instructions", "Deliverable", "Acceptance Criteria",
          "Priority", "Assignment Date", "Deadline", "Current Status",
          "Created At", "Sync Status", "Required Fields", "Missing",
          "Objective", "Objective How", "Value £/week", "Task Source",
          "Authority Ref"]
IDX = {h: n for n, h in enumerate(HEADER)}


def post(post_id=30360, **kw):
    base = dict(post_id=post_id, staff_id=51, priority="TASK",
                text="Publish ABC12345 on Shopify", detail="do the thing",
                due_on=None, created_at=datetime(2026, 11, 26, 7, 0, tzinfo=SL),
                created_by="SEO Bot", closed_at=None, close_note=None,
                source_ref=None, owner_bot="SEO Bot", author_llm=None,
                first_shown_at=datetime(2026, 11, 26, 7, 5, tzinfo=SL))
    base.update(kw)
    return base


# --------------------------------------------------------------------------
# the three guards that stop a mirror becoming a second task
# --------------------------------------------------------------------------

def test_a_mirrored_row_carries_a_bot_task_id():
    row = iat.mirror_row(post(), HEADER, "MEMBER_X")
    assert row[IDX["Task ID"]] == "BOT-BP-30360"
    assert ti.is_imported_ref(row[IDX["Task ID"]])
    # and it must NOT look like a temp ref, which is what the publish path
    # tests for
    assert not ti.is_temp_ref(row[IDX["Task ID"]])


def test_a_mirrored_row_is_already_synced_so_the_publish_gate_refuses_it():
    row = iat.mirror_row(post(), HEADER, "MEMBER_X")
    assert row[IDX["Sync Status"]] == ti.SYNCED
    assert row[IDX["Sync Status"]] != ti.PENDING_SYNC


def test_minting_an_idempotency_key_from_a_bot_id_is_refused():
    """The third guard, independent of the other two: even a direct call
    cannot produce a key that would read as 'never submitted'."""
    from collector import queue_reconcile as qrec

    with pytest.raises(Exception):
        qrec.source_ref_for("BOT-BP-30360")


def test_queue_intake_classifies_a_mirrored_row_as_imported():
    cells = {h: v for h, v in zip(HEADER,
                                  iat.mirror_row(post(), HEADER, "MEMBER_X"))}
    verdict = qi.classify(cells, row_hint=5, publisher_allowed=True)
    assert verdict.state == qi.IMPORTED
    assert "never published from this queue" in verdict.reason


def test_imported_is_not_reported_as_owed_an_action():
    """Otherwise the morning pass would exit 3 every day for every bot
    task on the board - a signal nobody could act on."""
    assert qi.IMPORTED not in qi.NEEDS_ATTENTION


# --------------------------------------------------------------------------
# a task nobody received is not mirrored
# --------------------------------------------------------------------------

def test_a_gate_held_post_is_not_mirrored():
    """On 2026-11-26 all 78 posts created for the DM roster were held and
    none ever rendered. Mirroring them would put 78 tasks on the queue
    that no employee received."""
    held = post(close_note="QUALITY_HOLD (MD-094): Q20 staff do not finish",
                closed_at=datetime(2026, 11, 26, 7, 0, tzinfo=SL),
                first_shown_at=None)
    assert ds.is_held_or_undelivered(held) is True


def test_a_delivered_post_is_mirrored():
    assert ds.is_held_or_undelivered(post()) is False


def test_the_exclusion_uses_the_one_shared_rule():
    """Not a second opinion: the same function the 09:00 QA rows, the
    15:00 rows and the task-wise report use."""
    import inspect

    src = inspect.getsource(iat)
    assert "ds.is_held_or_undelivered(p)" in src


# --------------------------------------------------------------------------
# the team option, and Team 18 left alone
# --------------------------------------------------------------------------

def test_the_team_defaults_to_team18_so_nothing_changes_for_them():
    parser_src = __import__("inspect").getsource(iat.main)
    assert '"--team", default="team18"' in parser_src


def test_a_manual_queue_row_is_never_mirrored_over():
    """A row the queue itself published already exists on the tab."""
    assert iat.task_source({"source_ref": "TEAM18-QUEUE-TMP-18-0009"}) \
        == iat.SRC_MANUAL


def test_a_bot_authored_post_is_classified_bot_assigned():
    assert iat.task_source({"created_by": "SEO Bot"}) == iat.SRC_BOT


def test_an_unplaceable_post_stays_unknown_rather_than_guessed():
    assert iat.task_source({}) == iat.SRC_UNKNOWN
