"""
The 09:00 assignment check.

Covers requirements acceptance test T05, and the rule that "no new task
today" must never be reported as "no work to do".
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checks_0900 as c09         # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import feed_health as fh          # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
AT = datetime(2026, 11, 16, 9, 0, tzinfo=SL)


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


def ok_feed(staff_id=fx.ARUDCHELVI):
    return fh.FeedHealth(staff_id, fh.OK, "OK UPDATE@A REF@C")


def bad_feed(staff_id=fx.ABINAYA):
    return fh.FeedHealth(staff_id, fh.SOURCE_UNAVAILABLE,
                         "LOADING 1/3 (retried)")


def check(tasks, cfg, *, feed=None, policy=None, declarations=None,
          staff_id=fx.ARUDCHELVI):
    return c09.check_person(
        staff_id, tasks, cfg, at=AT, health=feed or ok_feed(staff_id),
        policy=policy or c09.AssignmentPolicy(), declarations=declarations)


# --- check 1: is there an assignment --------------------------------------

def test_a_member_with_an_open_task_is_assigned(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI)], cfg)
    assert r.result == c09.ASSIGNED_OK
    assert r.open_actionable == 1


def test_a_member_with_nothing_is_recorded_but_not_accused(cfg):
    """The compliance rule is unapproved, so nothing is raised."""
    r = check([], cfg)
    assert r.result == c09.MISSING_ASSIGNMENT
    assert "not approved" in r.reason
    assert r.findings == []


def test_with_the_rule_approved_a_missing_assignment_is_a_finding(cfg):
    r = check([], cfg, policy=c09.AssignmentPolicy(
        require_assignment_by_check_time=True, approved_by="Suman"))
    assert r.result == c09.MISSING_ASSIGNMENT
    assert c09.C_NO_ASSIGNMENT in [f["code"] for f in r.findings]


def test_no_new_task_today_is_not_no_work_to_do(cfg):
    """A person carrying yesterday's open work is working."""
    carried = fx.task(1, fx.ARUDCHELVI, day="2026-11-12",
                      status=tq.IN_PROGRESS)
    r = check([carried], cfg)
    assert r.result == c09.ASSIGNED_OK
    assert r.new_today == 0
    assert r.open_actionable == 1


def test_new_and_carried_tasks_are_counted_separately(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI),
               fx.task(2, fx.ARUDCHELVI, day="2026-11-12")], cfg)
    assert r.new_today == 1
    assert r.open_actionable == 2


# --- check 2 and 3: structure and priority --------------------------------

def test_a_task_missing_required_fields_is_unstructured(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, deliverable="", acceptance="")], cfg)
    assert r.result == c09.UNSTRUCTURED
    assert c09.C_UNSTRUCTURED in [f["code"] for f in r.findings]
    assert r.unstructured == 1


def test_the_finding_names_what_is_missing(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, deliverable="")], cfg)
    detail = [f["detail"] for f in r.findings
              if f["code"] == c09.C_UNSTRUCTURED][0]
    assert "deliverable" in detail


def test_a_missing_priority_raises_its_own_finding(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, priority=None)], cfg)
    assert c09.C_NO_PRIORITY in [f["code"] for f in r.findings]


def test_an_unapproved_priority_code_is_a_finding(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, priority="URGENT")], cfg)
    assert c09.C_NO_PRIORITY in [f["code"] for f in r.findings]


# --- check 4: deadlines ---------------------------------------------------

def test_an_unreadable_deadline_is_a_finding(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, due_at="whenever")], cfg)
    assert c09.C_BAD_DEADLINE in [f["code"] for f in r.findings]


def test_a_deadline_before_the_assignment_is_a_finding(cfg):
    t = fx.task(1, fx.ARUDCHELVI, due="07:00", assigned="09:00")
    r = check([t], cfg)
    assert c09.C_BAD_DEADLINE in [f["code"] for f in r.findings]


# --- check 5: ownership ---------------------------------------------------

def test_a_task_belonging_to_somebody_else_is_flagged_and_excluded(cfg):
    r = check([fx.task(1, fx.JATHISHA)], cfg, staff_id=fx.ARUDCHELVI)
    assert c09.C_WRONG_OWNER in [f["code"] for f in r.findings]
    assert r.open_actionable == 0


# --- check 6: actionable --------------------------------------------------

@pytest.mark.parametrize("status", [tq.SYSTEM_CLOSED, tq.CANCELLED,
                                    tq.VERIFIED_COMPLETED])
def test_a_finished_task_is_not_actionable(cfg, status):
    r = check([fx.task(1, fx.ARUDCHELVI, status=status)], cfg)
    assert r.open_actionable == 0
    assert c09.C_NOT_ACTIONABLE in [f["code"] for f in r.findings]


# --- check 7: overdue -----------------------------------------------------

def test_an_overdue_open_task_is_reported(cfg):
    t = fx.task(1, fx.ARUDCHELVI, day="2026-11-12", due="17:00",
                status=tq.IN_PROGRESS)
    r = check([t], cfg)
    assert r.open_overdue == 1
    assert c09.C_OVERDUE in [f["code"] for f in r.findings]


def test_a_task_due_later_today_is_not_overdue(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, due="17:00")], cfg)
    assert r.open_overdue == 0


# --- check 8: duplicates --------------------------------------------------

def test_the_same_reference_twice_is_reported(cfg):
    r = check([fx.task(9020, fx.ARUDCHELVI), fx.task(9020, fx.ARUDCHELVI)],
              cfg)
    assert c09.C_DUPLICATE in [f["code"] for f in r.findings]


# --- check 9: the no-task declaration (T05) -------------------------------

def test_an_authorised_no_task_declaration_is_accepted(cfg):
    approved = fx.approved_config(cfg)
    r = c09.check_person(
        fx.JATHISHA, [], approved, at=AT, health=ok_feed(fx.JATHISHA),
        policy=c09.AssignmentPolicy(require_assignment_by_check_time=True,
                                    approved_by="Suman"),
        declarations={fx.JATHISHA: fx.no_task_declaration()})
    assert r.result == c09.NO_TASK_DECLARED
    assert "approved leave" in r.reason


def test_an_unauthorised_declaration_does_not_excuse_a_gap(cfg):
    r = c09.check_person(
        fx.JATHISHA, [], cfg, at=AT, health=ok_feed(fx.JATHISHA),
        policy=c09.AssignmentPolicy(require_assignment_by_check_time=True,
                                    approved_by="Suman"),
        declarations={fx.JATHISHA: fx.no_task_declaration(by=999)})
    assert r.result == c09.MISSING_ASSIGNMENT
    assert any("not authorised" in f["detail"] for f in r.findings)


def test_a_declaration_is_ignored_when_the_person_has_work(cfg):
    approved = fx.approved_config(cfg)
    r = c09.check_person(
        fx.ARUDCHELVI, [fx.task(1, fx.ARUDCHELVI)], approved, at=AT,
        health=ok_feed(), policy=c09.AssignmentPolicy(),
        declarations={fx.ARUDCHELVI: fx.no_task_declaration()})
    assert r.result == c09.ASSIGNED_OK


# --- the feed overrides everything (F-10) ---------------------------------

def test_a_broken_feed_is_never_a_missing_assignment(cfg):
    r = check([], cfg, feed=bad_feed(fx.ARUDCHELVI))
    assert r.result == c09.SOURCE_UNAVAILABLE
    assert "not a finding about this person" in r.reason


def test_a_broken_feed_wins_even_when_tasks_are_visible(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI)], cfg, feed=bad_feed(fx.ARUDCHELVI))
    assert r.result == c09.SOURCE_UNAVAILABLE


def test_an_unknown_feed_also_blocks_a_verdict(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI)], cfg,
              feed=fh.unknown(fx.ARUDCHELVI))
    assert r.result == c09.SOURCE_UNAVAILABLE


# --- the whole team -------------------------------------------------------

def test_every_member_appears_in_the_report(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    assert len(report.results) == len(cfg.roster)
    assert sorted(r.staff_id for r in report.results) == sorted(cfg.roster)


def test_the_fixture_produces_the_expected_shape(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    counts = report.counts()
    assert counts[c09.SOURCE_UNAVAILABLE] == 2   # Abinaya, Yathushan
    assert counts[c09.UNSTRUCTURED] == 1         # Jathisha's bare task
    assert counts[c09.ASSIGNED_OK] == 2


def test_broken_feeds_are_listed_as_incidents_not_person_findings(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    assert len(report.incidents) == 2
    assert all(i["code"] == "F-10" for i in report.incidents)


def test_totals_separate_new_from_open(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    t = report.totals()
    assert set(t) == {"new_today", "open_actionable", "open_overdue",
                      "missing_assignments", "structure_errors"}


def test_rows_carry_the_work_first_task(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    row = next(r for r in report.rows() if r["Employee"] == "Utharsika")
    assert row["Work on first"].startswith("BP-")


def test_findings_carry_the_person_and_the_checkpoint(cfg):
    report = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", at=AT,
        health=fx.health(cfg, at=AT))
    for f in report.findings():
        assert f["checkpoint"] == "09:00"
        assert "person" in f


# ---------------------------------------------------------------------------
# Phase C regression: a missing assignment timestamp is not "assigned today"
# ---------------------------------------------------------------------------

def test_a_task_with_no_assignment_time_is_not_counted_as_new_today(cfg):
    """`(_parse_dt(...) or at)` substituted the run time for a missing
    assignment time, and that always matches today, so every undated task
    counted as assigned today. Missing data is never a measurement."""
    r = check([fx.task(1, fx.ARUDCHELVI, assigned=None)], cfg)
    assert r.new_today == 0


def test_tasks_with_no_assignment_time_are_reported_not_hidden(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, assigned=None),
               fx.task(2, fx.ARUDCHELVI, assigned=None)], cfg)
    assert r.assigned_at_unknown == 2
    assert "no readable assignment time" in r.reason
    assert r.as_row()["Assignment time unknown"] == 2


def test_an_assignment_dated_today_still_counts(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI)], cfg)
    assert r.new_today == 1
    assert r.assigned_at_unknown == 0


def test_an_assignment_dated_earlier_is_not_new_today(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, day="2026-11-12")], cfg)
    assert r.new_today == 0
    assert r.assigned_at_unknown == 0


def test_an_unparseable_assignment_time_is_unknown_not_today(cfg):
    r = check([fx.task(1, fx.ARUDCHELVI, assigned_at="not a date")], cfg)
    assert r.new_today == 0
    assert r.assigned_at_unknown == 1


def test_a_clean_run_says_nothing_about_unknown_timestamps(cfg):
    """The note must appear only when there is something to report."""
    r = check([fx.task(1, fx.ARUDCHELVI)], cfg)
    assert "assignment time" not in r.reason
