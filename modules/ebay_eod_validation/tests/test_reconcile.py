"""The 17:45 comparison against the frozen 11:30 ids.

Covers the completion rules of Phase 5 and the baseline rules of Phase 4,
including the cases that only ever appear on a bad day: a task that vanishes
from the API, a completion with no timestamp, and a state the API has not shown
us before.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from collector import reconcile as rc

COLOMBO = ZoneInfo("Asia/Colombo")
CHECKPOINT = datetime(2026, 12, 3, 17, 55, tzinfo=COLOMBO)
#: The task's OWN deadline, preserved per requirement 3 of the 2026-12-04
#: approval: tasks are judged against this, not against a configured value.
DUE = "2026-12-03T11:30:00Z"          # 17:00 Colombo
#: The APPROVED REPORTING CUTOFF (config/ebay_pilot.json, 17:55). A separate
#: question from the deadline, reported in a separate column.
CUTOFF = datetime(2026, 12, 3, 17, 55, tzinfo=COLOMBO)


def task(tid, state, **extra):
    row = {"id": tid, "state": state, "due_at": DUE}
    row.update(extra)
    return row


def frozen(ids, states=None, carried=(), unknown=(), classification=None):
    states = states or {}
    return {
        "excluded": {"carried": list(carried), "unknown": list(unknown)},
        "classification": classification or {str(i): "NEW_TODAY" for i in ids},
        "workday": "2026-12-03",
        "frozen_at_colombo": "2026-12-03T11:30:02+05:30",
        "captured_at_colombo": "2026-12-03T11:30:02+05:30",
        "task_ids": list(ids),
        "morning_state": {str(i): {"state": states.get(i, "NOT_STARTED")} for i in ids},
    }


def judge(state, **extra):
    return rc.judge(task(1, state, **extra), checkpoint_at=CHECKPOINT)


# --- Phase 5 completion rules -----------------------------------------------------------------

def test_completed_before_the_deadline_is_on_time():
    """Scenario 5."""
    out = judge("COMPLETED", completed_at="2026-12-03T10:00:00Z")   # 15:30 Colombo
    assert out["completion"] == "COMPLETED"
    assert out["completed_by_deadline"] == "ON_TIME"
    assert out["completed_by_checkpoint"] == "YES"


def test_completed_between_the_deadline_and_the_cutoff_is_both_late_and_reported():
    """Scenario 6, and Phase 5 rule I: two independent questions.

    17:20 is PAST the task's own 17:00 deadline but WELL INSIDE the 17:55
    reporting cutoff. Requirement 4 of the approval is exactly this: the two
    must not be collapsed into one verdict.
    """
    out = judge("COMPLETED", completed_at="2026-12-03T11:50:00Z")   # 17:20 Colombo
    assert out["completed_by_deadline"] == "LATE"
    assert out["completed_by_checkpoint"] == "YES"
    assert out["deadline_colombo"] == "17:00"
    assert out["reporting_cutoff_colombo"] == "17:55"
    assert "LATE: finished 17:20, deadline 17:00" in out["timing_basis"]


def test_finished_after_the_reporting_cutoff_misses_both():
    out = judge("COMPLETED", completed_at="2026-12-03T12:30:00Z")   # 18:00 Colombo
    assert out["completed_by_deadline"] == "LATE"
    assert out["completed_by_checkpoint"] == "NO"


def test_the_deadline_comes_from_the_task_not_from_the_configuration():
    """A task carrying its own due_at is judged against that, whatever the
    approved reporting cutoff says."""
    out = rc.judge({"id": 1, "state": "COMPLETED",
                    "due_at": "2026-12-03T09:00:00Z",          # 14:30 Colombo
                    "completed_at": "2026-12-03T10:00:00Z"},   # 15:30 Colombo
                   checkpoint_at=CUTOFF)
    assert out["deadline_colombo"] == "14:30"
    assert out["completed_by_deadline"] == "LATE"
    assert out["completed_by_checkpoint"] == "YES"


def test_with_no_due_at_there_is_no_deadline_to_judge_against():
    out = rc.judge({"id": 1, "state": "COMPLETED",
                    "completed_at": "2026-12-03T10:00:00Z"},
                   checkpoint_at=CHECKPOINT)
    assert out["completed_by_deadline"] == "NO_DEADLINE_RECORDED"
    assert out["deadline_colombo"] == ""


def test_work_submitted_is_not_a_completion():
    """Phase 5 rule B."""
    out = judge("WORK_SUBMITTED", work_submitted_at="2026-12-03T10:00:00Z")
    assert out["completion"] == "SUBMITTED"
    assert out["counts_as_employee_completion"] is False


def test_in_progress_and_not_started_are_reported_separately():
    """Scenarios 7 and 8.

    Both are unfinished, but they are no longer the same bucket: a task nobody
    has opened and a task somebody is part-way through need different follow-up.
    """
    for state in ("IN_PROGRESS", "NOT_STARTED"):
        out = judge(state)
        assert out["completion"] == state
        assert out["completed_by_checkpoint"] == "NO"


def test_on_hold_is_blocked_and_not_a_failure():
    """Scenario 9, Phase 5 rule D."""
    out = judge("ON_HOLD")
    assert out["completion"] == "ON_HOLD"
    assert out["counts_as_employee_completion"] is False


def test_cancelled_is_kept_out_of_employee_completion_totals():
    """Phase 5 rule E."""
    out = judge("CANCELLED")
    assert out["completion"] == "CLOSED_NOT_BY_EMPLOYEE"
    assert out["counts_as_employee_completion"] is False


def test_a_completion_with_no_timestamp_reports_unknown_timing():
    """Scenario 23, Phase 5 rule J. The run time is never substituted."""
    out = judge("COMPLETED")
    assert out["completed_by_deadline"] == "UNKNOWN_TIMING"
    assert out["completed_by_checkpoint"] == "UNKNOWN_TIMING"
    assert out["finished_at"] == ""
    assert "no completed_at" in out["timing_basis"]


def test_the_checkpoint_time_is_never_used_as_a_completion_time():
    out = judge("COMPLETED")
    assert CHECKPOINT.isoformat() not in str(out)


def test_an_unknown_state_is_surfaced_not_bucketed():
    out = judge("ESCALATED_TO_LEAD")
    assert out["completion"] == "UNRECOGNISED_STATE:ESCALATED_TO_LEAD"
    assert out["counts_as_employee_completion"] is False


# --- Phase 4 baseline rules -------------------------------------------------------------------

def test_late_arrivals_are_reported_in_scope_but_kept_out_of_baseline_totals():
    """Scenario 13, corrected.

    A post-11:30 task is part of today's workday - it shows in the Dashboard's
    Today view - so omitting it would make the sheet disagree with the source.
    It is reported as LATE_ADDED and excluded from the morning baseline totals,
    so the evening board still cannot redefine the morning.
    """
    result = rc.compare(
        frozen([1, 2]),
        [task(1, "COMPLETED", completed_at="2026-12-03T10:00:00Z"),
         task(2, "NOT_STARTED"), task(99, "COMPLETED")],
        checkpoint_at=CHECKPOINT)
    assert [r["task_id"] for r in result["rows"]] == [1, 2, 99]
    assert result["late_additions"] == [99]
    assert result["totals"]["baseline_tasks"] == 2            # morning only
    assert result["totals_workday_scope"]["baseline_tasks"] == 3
    late = [r for r in result["rows"] if r["task_id"] == 99][0]
    assert late["classification"] == "LATE_ADDED"
    assert late["in_morning_baseline"] is False
    assert "kept out of the morning baseline" in late["note"]


def test_a_task_missing_from_the_evening_api_is_a_source_error():
    """Scenario 15. Absent is not incomplete."""
    result = rc.compare(frozen([1, 2]), [task(1, "COMPLETED",
                                              completed_at="2026-12-03T10:00:00Z")],
                        checkpoint_at=CHECKPOINT)
    gone = [r for r in result["rows"] if r["task_id"] == 2][0]
    assert gone["presence"] == rc.VANISHED
    assert gone["completion"] == "SOURCE_ERROR"
    assert gone["counts_as_employee_completion"] is False
    assert result["vanished"] == [2]
    assert result["totals"]["not_completed"] == 0


def test_a_duplicate_task_id_in_the_evening_payload_is_collapsed_once():
    """Scenario 16."""
    result = rc.compare(frozen([1]),
                        [task(1, "NOT_STARTED"), task(1, "COMPLETED",
                                                      completed_at="2026-12-03T10:00:00Z")],
                        checkpoint_at=CHECKPOINT)
    assert len(result["rows"]) == 1


def test_a_reassigned_task_is_still_judged_against_its_morning_state():
    """Scenario 14. The id is the identity; the assignee moving is recorded."""
    result = rc.compare(frozen([1], {1: "NOT_STARTED"}),
                        [task(1, "IN_PROGRESS", assignee="99")],
                        checkpoint_at=CHECKPOINT)
    row = result["rows"][0]
    assert row["morning_state"] == "NOT_STARTED"
    assert row["evening_state"] == "IN_PROGRESS"
    assert row["moved"] is True


def test_a_task_that_never_moved_says_so():
    result = rc.compare(frozen([1], {1: "NOT_STARTED"}), [task(1, "NOT_STARTED")],
                        checkpoint_at=CHECKPOINT)
    assert result["rows"][0]["moved"] is False
    assert "unchanged" in result["rows"][0]["note"]


def test_totals_separate_every_bucket():
    result = rc.compare(
        frozen([1, 2, 3, 4, 5]),
        [task(1, "COMPLETED", completed_at="2026-12-03T10:00:00Z"),
         task(2, "COMPLETED", completed_at="2026-12-03T11:50:00Z"),  # 17:20, late vs 17:00
         task(3, "WORK_SUBMITTED", work_submitted_at="2026-12-03T10:00:00Z"),
         task(4, "ON_HOLD"),
         task(5, "CANCELLED")],
        checkpoint_at=CHECKPOINT)
    t = result["totals"]
    assert (t["completed"], t["completed_on_time"], t["completed_late"]) == (2, 1, 1)
    assert t["submitted_not_completed"] == 1
    assert t["on_hold"] == 1
    assert t["closed_not_by_employee"] == 1


def test_a_carried_task_is_scored_and_not_called_a_late_addition():
    """Carried-over work is today's work: assigned, open and due.

    The bug this replaces: carried tasks were excluded from the baseline, so 28
    of 38 tasks went unscored and twelve of Sharmilan's thirteen vanished.
    """
    result = rc.compare(
        frozen([1, 50, 51], classification={"1": "NEW_TODAY", "50": "CARRIED",
                                            "51": "CARRIED"}),
        [task(1, "NOT_STARTED"), task(50, "IN_PROGRESS"),
         task(51, "COMPLETED", completed_at="2026-12-03T10:00:00Z"),
         task(77, "NOT_STARTED")],
        checkpoint_at=CHECKPOINT)
    assert result["late_additions"] == [77], "only the task the morning never saw"
    assert [r["task_id"] for r in result["rows"]] == [1, 50, 51, 77]
    assert result["totals"]["baseline_tasks"] == 3
    assert result["scope"]["carried_over"] == 2
    assert result["scope"]["new_today"] == 1
    assert result["scope"]["late_added"] == 1
    # the carried tasks are judged, not merely listed
    by_id = {r["task_id"]: r for r in result["rows"]}
    assert by_id[50]["completion"] == "IN_PROGRESS"
    assert by_id[51]["completion"] == "COMPLETED"


def test_an_unknown_assignment_task_is_scored_and_labelled_unknown():
    """The two assignment signals disagreed, so the label says so.

    It is still in scope and still judged: refusing to score it would hide a
    real task from the day's report.
    """
    result = rc.compare(frozen([1, 60], classification={"1": "NEW_TODAY",
                                                        "60": "UNKNOWN"}),
                        [task(1, "NOT_STARTED"), task(60, "NOT_STARTED")],
                        checkpoint_at=CHECKPOINT)
    assert result["late_additions"] == []
    assert result["scope"]["unknown_assignment"] == 1
    by_id = {r["task_id"]: r for r in result["rows"]}
    assert by_id[60]["classification"] == "UNKNOWN"
    assert by_id[60]["completion"] == "NOT_STARTED"