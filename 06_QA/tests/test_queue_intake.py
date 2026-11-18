"""Every row on the queue tab gets a verdict. P1, P3, P7.

The failure these tests exist for: an URGENT task for a named employee sat
on the live tab for a day and no schedule mentioned it. Not refused -
never looked at, because `GoogleQueueReader.rows()` drops a row with no
Task ID, which is exactly the shape of a row a lead has just typed.

The three things that must stay true:

* a row with content and no Task ID is an **action**, never a filter;
* a blank Sync Status is **blank**, not PENDING_SYNC - `rows()` coerces it
  (`sync_status or ti.PENDING_SYNC`), which is how an untouched row
  presented itself to the publisher as ready;
* only a row with **every** required field present may be promoted to
  PENDING_SYNC, and a row the sheet already marks PENDING_SYNC while
  incomplete is reported, not trusted.

Nothing here touches Google, the database or an employee sheet.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_intake as qi          # noqa: E402
from collector import queue_validation as qv      # noqa: E402
from collector import task_identity as ti         # noqa: E402

APPROVED = lambda label: (True, "approved")        # noqa: E731
UNAPPROVED = lambda label: (False, "B-07: no approved publisher")  # noqa: E731


def complete(**over):
    row = {
        "Task ID": "TMP-18-0007", "Assigned To": "Jathisha",
        "Publisher": "Utharsika", "Task Title": "Optimise three pages",
        "Instructions": "The three ids need review and competitor work.",
        "Deliverable": "All seven fields updated on each id.",
        "Acceptance Criteria": "Each id shows the seven fields updated.",
        # The band exactly as the dropdown writes it. A bare "URGENT" is
        # not a label `GoogleQueueReader.PRIORITY_MAP` knows, so a task
        # carrying one goes out as an ordinary TASK - which is why
        # `queue_rules` now refuses it, and why this fixture was wrong.
        "Priority": "\U0001f534 URGENT", "Objective": "OBJ-2",
        "Objective How": "Better copy converts traffic already paid for",
        "Value £/week": "40", "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-19", "Current Status": "ASSIGNED",
        "Sync Status": "",
    }
    row.update(over)
    return row


def one(cells, *, row_hint=6, publisher=UNAPPROVED):
    allowed, reason = publisher(str(cells.get("Publisher", "")))
    return qi.classify(cells, row_hint=row_hint, publisher_allowed=allowed,
                       publisher_reason=reason)


# ===========================================================================
# P1 / P7 - a new row is an action, not a skip
# ===========================================================================

def test_a_typed_row_with_no_task_id_is_an_action():
    f = one(complete(**{"Task ID": ""}))
    assert f.state == qi.NEEDS_TASK_ID
    assert f.action == qi.ISSUE_TASK_ID
    assert f.needs_attention


def test_the_real_row_six_is_reported_not_skipped():
    """No Task ID *and* six empty fields: the live row on 18 Nov."""
    f = one({
        "Task ID": "", "Assigned To": "Jathisha", "Publisher": "Utharsika",
        "Instructions": "6960952311974,5440230949030,6056944369830 ...",
        "Priority": "🔴 URGENT", "Assignment Date": "2026-11-18",
        "Deadline": "2026-11-18",
    })
    assert f.state == qi.NEEDS_TASK_ID
    assert f.action == qi.ISSUE_TASK_ID
    # The missing fields travel with the finding, so one pass reports both
    # problems instead of hiding the second behind the first.
    assert len(f.missing) == 6
    assert "title" in f.missing and "value £/week" in f.missing


def test_an_unusable_task_id_is_reported_and_not_overwritten():
    f = one(complete(**{"Task ID": "task 6"}))
    assert f.state == qi.NEEDS_TASK_ID
    assert f.action is None                 # nothing is rewritten


def test_a_truly_blank_row_is_not_an_action():
    f = one({h: "" for h in qv.REQUIRED_HEADERS})
    assert f.state == qi.BLANK
    assert not f.needs_attention
    assert f.action is None


# ===========================================================================
# P3 - Sync Status
# ===========================================================================

def test_a_complete_row_with_a_blank_sync_status_is_promoted():
    f = one(complete(), publisher=APPROVED)
    assert f.state == qi.READY_FOR_SYNC
    assert f.action == qi.SET_PENDING_SYNC


def test_an_incomplete_row_is_never_promoted():
    f = one(complete(**{"Objective": "", "Value £/week": ""}))
    assert f.state == qi.INCOMPLETE
    assert f.action is None
    assert f.missing == ["objective (OBJ-1/OBJ-2/BOTH)", "value £/week"]


def test_a_row_marked_ready_while_incomplete_is_reported():
    """The sheet asserting PENDING_SYNC does not make a task publishable."""
    f = one(complete(**{"Task Title": "", "Sync Status": ti.PENDING_SYNC}))
    assert f.state == qi.INCOMPLETE
    assert f.wrongly_pending
    assert f.needs_attention


def test_a_blank_sync_status_is_not_read_as_pending():
    """`rows()` coerces it; this must not."""
    f = one(complete(**{"Task Title": ""}))
    assert f.sync_status == ""
    assert f.state == qi.INCOMPLETE
    assert not f.wrongly_pending


def test_a_sync_status_outside_the_vocabulary_is_reported():
    f = one(complete(**{"Sync Status": "sent?"}), publisher=APPROVED)
    assert f.state == qi.BAD_SYNC_STATUS
    assert f.needs_attention


def test_every_vocabulary_value_is_accepted():
    for value in ti.SYNC_STATES:
        f = one(complete(**{"Sync Status": value}), publisher=APPROVED)
        assert f.state != qi.BAD_SYNC_STATUS, value


# ===========================================================================
# Approval, and the states that are already settled
# ===========================================================================

def test_a_validated_row_waits_for_an_approved_publisher():
    f = one(complete(**{"Sync Status": ti.PENDING_SYNC}))
    assert f.state == qi.AWAITING_APPROVAL
    assert "B-07" in f.reason
    assert f.needs_attention


def test_a_validated_approved_row_is_ready_to_publish():
    f = one(complete(**{"Sync Status": ti.PENDING_SYNC}), publisher=APPROVED)
    assert f.state == qi.PENDING_SYNC
    assert not f.needs_attention


def test_an_unasked_publisher_question_counts_as_unapproved():
    report = qi.review([{"row_hint": 6,
                         "cells": complete(**{"Sync Status":
                                              ti.PENDING_SYNC})}])
    assert report.rows()[0].state == qi.AWAITING_APPROVAL


def test_an_already_submitted_row_needs_nothing():
    f = one(complete(**{"Sync Status": ti.SYNCED}), publisher=APPROVED)
    assert f.state == qi.SYNCED
    assert not f.needs_attention


def test_a_failed_submission_needs_a_human():
    f = one(complete(**{"Sync Status": ti.SYNC_FAILED}), publisher=APPROVED)
    assert f.state == qi.SYNC_FAILED
    assert f.needs_attention


def test_a_closed_row_is_left_alone():
    for status in qi.CLOSED_STATUSES:
        f = one(complete(**{"Task Title": "", "Current Status": status}))
        assert f.state == qi.CLOSED, status
        assert not f.needs_attention


def test_a_superseded_row_is_left_alone():
    f = one(complete(**{"Sync Status": ti.SUPERSEDED}))
    assert f.state == qi.SUPERSEDED
    assert not f.needs_attention


# ===========================================================================
# The report
# ===========================================================================

def test_the_report_counts_rows_and_ignores_blanks():
    report = qi.review([
        {"row_hint": 5, "cells": complete(**{"Task ID": "TMP-18-0001",
                                             "Sync Status": ti.SYNCED})},
        {"row_hint": 6, "cells": complete(**{"Task ID": "",
                                             "Task Title": ""})},
        {"row_hint": 7, "cells": {h: "" for h in qv.REQUIRED_HEADERS}},
    ], publisher_allowed=APPROVED)
    assert len(report.rows()) == 2
    assert report.counts() == {qi.SYNCED: 1, qi.NEEDS_TASK_ID: 1}
    assert [f.row_hint for f in report.needing(qi.ISSUE_TASK_ID)] == [6]
    assert not report.clean
    assert len(report.attention()) == 1


def test_a_settled_tab_is_clean():
    report = qi.review([
        {"row_hint": 5, "cells": complete(**{"Sync Status": ti.SYNCED})},
        {"row_hint": 6, "cells": complete(**{"Current Status": "CANCELLED"})},
    ], publisher_allowed=APPROVED)
    assert report.clean
    assert report.attention() == []


def test_the_closed_statuses_are_the_reconcilers_own():
    """One definition: the morning pass and the intake must agree."""
    from collector import queue_reconcile as qr
    assert qi.CLOSED_STATUSES is qr.CLOSED_STATUSES


# ===========================================================================
# A filled-in field holding something nothing can act on
# ===========================================================================

def test_a_bad_objective_is_invalid_not_ready():
    """The failure the presence formula cannot see.

    Every required field is filled, so the tab reads a confident `OK`.
    The task reaches `fn_task_submit`, trips MD-094 Q19, and is accepted
    into `person_board_post` and closed the same instant with
    QUALITY_HOLD. The employee never sees it and nothing fails loudly -
    the BP-294275 delivery. So the intake refuses it here instead.
    """
    f = one(complete(Objective="OBJ-9"), publisher=APPROVED)
    assert f.state == qi.INVALID
    assert f.invalid == ["objective (OBJ-1/OBJ-2/BOTH)"]
    assert f.missing == []
    assert f.action is None          # nothing is promoted
    assert f.needs_attention
    assert "never reach the employee" in f.reason


def test_a_deadline_before_the_assignment_is_invalid():
    f = one(complete(**{"Assignment Date": "2026-11-18",
                        "Deadline": "2026-11-17"}), publisher=APPROVED)
    assert f.state == qi.INVALID
    assert f.invalid == ["deadline before assignment"]


def test_an_unmappable_priority_is_invalid():
    """A label `PRIORITY_MAP` does not know publishes URGENT as TASK."""
    f = one(complete(Priority="VERY URGENT"), publisher=APPROVED)
    assert f.state == qi.INVALID
    assert f.invalid == ["priority"]


def test_an_empty_field_is_incomplete_and_not_also_invalid():
    """One defect, named once. The value of an empty cell is not judged."""
    f = one(complete(Objective=""), publisher=APPROVED)
    assert f.state == qi.INCOMPLETE
    assert f.invalid == []
    assert "objective (OBJ-1/OBJ-2/BOTH)" in f.missing


def test_missing_is_reported_before_invalid():
    """A lead fills the empty fields first; the order says so."""
    f = one(complete(**{"Task Title": "", "Objective": "OBJ-9"}),
            publisher=APPROVED)
    assert f.state == qi.INCOMPLETE
    assert f.missing == ["title"]
    assert f.invalid == ["objective (OBJ-1/OBJ-2/BOTH)"]
    assert f.blockers == ["title", "objective (OBJ-1/OBJ-2/BOTH)"]


def test_an_invalid_row_marked_pending_is_reported_as_wrongly_pending():
    """The sheet asserting PENDING_SYNC does not make a task publishable."""
    f = one(complete(Objective="OBJ-9", **{"Sync Status": ti.PENDING_SYNC}),
            publisher=APPROVED)
    assert f.state == qi.INVALID
    assert f.wrongly_pending


def test_blockers_feed_the_preflight_for_both_kinds_of_defect():
    """One function answers it, so the three passes cannot disagree."""
    report = qi.review([
        {"row_hint": 5, "cells": complete(**{"Task ID": "TMP-18-0001"})},
        {"row_hint": 6, "cells": complete(**{"Task ID": "TMP-18-0002",
                                             "Task Title": ""})},
        {"row_hint": 7, "cells": complete(**{"Task ID": "TMP-18-0003",
                                             "Objective": "OBJ-9"})},
    ], publisher_allowed=APPROVED)
    assert report.blockers() == {
        "TMP-18-0002": ["title"],
        "TMP-18-0003": ["objective (OBJ-1/OBJ-2/BOTH)"],
    }


def test_blockers_leaves_a_sent_row_to_be_skipped_for_a_better_reason():
    """A SYNCED row with an empty field is out of reach already.

    The live TMP-18-0001 is exactly this: submitted, and still missing
    `Value GBP/week`. Naming the field would bury the real reason, which
    is that it has already been sent.
    """
    report = qi.review([
        {"row_hint": 5, "cells": complete(**{"Task ID": "TMP-18-0001",
                                             "Sync Status": ti.SYNCED,
                                             "Value \u00a3/week": ""})},
    ], publisher_allowed=APPROVED)
    assert report.blockers() == {}
    assert report.rows()[0].state == qi.SYNCED
    assert report.rows()[0].missing == ["value \u00a3/week"]


def test_the_invalid_state_needs_attention():
    assert qi.INVALID in qi.NEEDS_ATTENTION
