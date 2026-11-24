"""A mirrored bot task must be visible and unpublishable, in that order.

The danger this guards against is specific. A bot-assigned task already
exists in `person_board_post` with its own BP Ref. Putting a copy of it on
the Central Task Queue makes the lead's day readable - every task in one
place - but it also puts it one cell away from the publish path. If such a
row could ever reach `fn_task_submit`, the employee would get the same work
twice and the duplicate guard would not catch it: `source_ref` is
`TEAM18-QUEUE-<Task ID>`, and a Task ID invented for the mirror matches
nothing, so `existing_submission` would answer "never submitted".

So the tests below are mostly about what must NOT happen.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import run_queue_publisher as rqp                  # noqa: E402
from collector import dev_fixture as fx            # noqa: E402
from collector import queue_intake as qi           # noqa: E402
from collector import queue_reconcile as qrec      # noqa: E402
from collector import task_identity as ti          # noqa: E402
from collector import task_queue as tq             # noqa: E402


def cells(**over) -> dict:
    base = {
        "Task ID": "BOT-BP-312076",
        "BP Ref (Phase 2)": "BP-312076",
        "Assigned To": "Arudchelvi",
        "Publisher": "SYSTEM: PH stopped-selling triage",
        "Task Title": "2 listings have stock but show 0",
        "Instructions": "One quantity update fixes all of them.",
        "Deliverable": "Quantity corrected on both listings.",
        "Acceptance Criteria": "Both listings show the warehouse quantity.",
        "Priority": "🔴 URGENT",
        "Assignment Date": "2026-11-19",
        "Deadline": "2026-11-19",
        "Current Status": "",
        "Created At": "2026-11-19T06:23:01+05:30",
        "Sync Status": ti.SYNCED,
        "Objective": "SAVE_TIME",
        "Objective How": "Removes the manual stock check.",
        "Value £/week": "NOT_MEASURED",
    }
    base.update(over)
    return base


# ===========================================================================
# It is recognised, and it is quiet
# ===========================================================================

def test_an_imported_row_is_classified_imported():
    f = qi.classify(cells(), row_hint=9, publisher_allowed=False)
    assert f.state == qi.IMPORTED
    assert "already exists" in f.reason


def test_an_imported_row_never_needs_attention():
    """Otherwise the 08:30 pass exits 3 every morning, for every bot task."""
    f = qi.classify(cells(), row_hint=9, publisher_allowed=False)
    assert not f.needs_attention
    assert qi.IMPORTED not in qi.NEEDS_ATTENTION
    assert f.action is None


def test_imported_rows_do_not_appear_in_the_blockers_list():
    rows = [{"row_hint": 9, "cells": cells()},
            {"row_hint": 10, "cells": cells(**{
                "Task ID": "BOT-BP-312434",
                "BP Ref (Phase 2)": "BP-312434"})}]
    report = qi.review(rows)
    assert report.blockers() == {}
    assert report.attention() == []
    assert report.counts() == {qi.IMPORTED: 2}


def test_a_missing_field_on_an_imported_row_is_not_an_incomplete_task():
    """A bot task is not held to the queue's own entry requirements.

    It was never typed into this sheet, so `Deliverable` being absent is a
    fact about the source system, not a lead who forgot something.
    """
    f = qi.classify(cells(**{"Deliverable": "", "Acceptance Criteria": ""}),
                    row_hint=9, publisher_allowed=False)
    assert f.state == qi.IMPORTED


# ===========================================================================
# It can never be published - each guard on its own
# ===========================================================================

def test_the_task_id_is_not_a_temp_ref():
    assert not ti.is_temp_ref("BOT-BP-312076")
    assert qi.is_imported_ref("BOT-BP-312076")
    assert not qi.is_imported_ref("TMP-18-0004")


def test_eligible_rows_refuses_it_on_identity_alone():
    """Even with Sync Status forced to PENDING_SYNC and a real publisher."""
    cfg = fx.approved_config(tq.load_pilot_config())
    row = {"temp_ref": "BOT-BP-312076", "staff_id": fx.JATHISHA,
           "assignee_name": "Jathisha", "queue_status": "",
           "sync_status": ti.PENDING_SYNC,
           "publisher_staff_id": fx.UTHARSIKA}
    keep, skip = rqp.eligible_rows([row], cfg=cfg)
    assert keep == []
    assert "no usable Task ID" in skip[0]["_skip_reason"]


def test_flipping_sync_status_does_not_make_it_publishable():
    """The cell a human is most likely to change is not the guard."""
    cfg = fx.approved_config(tq.load_pilot_config())
    for status in (ti.PENDING_SYNC, "", ti.SYNC_FAILED):
        row = {"temp_ref": "BOT-BP-312076", "staff_id": fx.JATHISHA,
               "assignee_name": "Jathisha", "queue_status": "",
               "sync_status": status, "publisher_staff_id": fx.UTHARSIKA}
        keep, _ = rqp.eligible_rows([row], cfg=cfg)
        assert keep == [], f"became publishable with Sync Status {status!r}"


def test_a_real_temp_ref_row_is_still_publishable():
    """The guard must not have quietly blocked the normal path too."""
    cfg = fx.approved_config(tq.load_pilot_config())
    row = {"temp_ref": "TMP-18-0009", "staff_id": fx.JATHISHA,
           "assignee_name": "Jathisha", "queue_status": "",
           "sync_status": ti.PENDING_SYNC,
           "publisher_staff_id": fx.UTHARSIKA}
    keep, skip = rqp.eligible_rows([row], cfg=cfg)
    assert [r["temp_ref"] for r in keep] == ["TMP-18-0009"]


def test_the_source_ref_helper_refuses_an_imported_id():
    """`source_ref_for` must not mint a key that matches nothing.

    A key built from `BOT-BP-312076` would look like a valid idempotency
    token and find no post, which is precisely how a duplicate is created.
    """
    with pytest.raises(ti.TaskRefError):
        qrec.source_ref_for("BOT-BP-312076")
    # the normal path is untouched
    assert qrec.source_ref_for("TMP-18-0004") == "TEAM18-QUEUE-TMP-18-0004"


# ===========================================================================
# The vocabulary stays closed
# ===========================================================================

def test_imported_is_not_a_sync_status():
    """Sync Status is a closed vocabulary; IMPORTED is an intake state."""
    assert qi.IMPORTED not in ti.SYNC_STATES


def test_a_mirrored_row_carries_the_real_bp_ref():
    """The link back to the existing task is the BP Ref, not the Task ID."""
    f = qi.classify(cells(), row_hint=9, publisher_allowed=False)
    assert f.temp_ref == "BOT-BP-312076"
    assert "312076" in f.temp_ref, "the BP id is traceable from the Task ID"


def test_the_prefix_cannot_collide_with_a_temp_ref():
    assert not qi.IMPORTED_PREFIX.startswith("TMP")
    assert not ti.is_temp_ref(qi.IMPORTED_PREFIX + "BP-1")
