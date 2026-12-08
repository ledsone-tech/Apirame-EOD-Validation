"""The department tab must not manufacture a finding out of a missing source.

These tests exist because the three cheapest mistakes in this module are all
silent:

* reading `tasks_allocated` as "assigned today" and reporting that nobody was
  given any work;
* reading an empty result set as "nobody did anything" when the real answer
  is that the source never answered;
* reading `completed_with_proof` as verified evidence when nothing has opened
  the link.

Every assertion below is about one of those.
"""

from datetime import date, datetime

import pytest

from department_eod import alignment, contracts

AMAZON = contracts.department("amazon-ah")
PH = contracts.department("ph-utharsika")

#: No shipped tab is UNMAPPED any more - PH gained a roster on 2026-12-08 -
#: but the UNMAPPED path is still reachable the moment a tab is added before
#: its source is found, so it keeps its own fixture rather than its coverage.
NO_SOURCE = contracts.Department(
    slug="fixture-unmapped", label="Fixture Unmapped",
    source_department=None, mapping_status=contracts.UNMAPPED,
    mapping_note="no source corresponds to this fixture tab.",
    mapping_owed="a source")

DAY = date(2026, 12, 7)
SNAP = datetime(2026, 12, 7, 15, 10, 1)


def row(staff_id="S1", name="Fixture One", allocated=10, with_proof=2,
        no_proof=3, progressed=1, blocked=0, not_updated=4, overdue=2):
    """One source row. Names here are fictional on purpose."""
    return {
        "day_sl": DAY,
        "staff_id": staff_id,
        "name": name,
        "department": "Amazon",
        "tasks_allocated": allocated,
        "completed_with_proof": with_proof,
        "done_no_proof": no_proof,
        "progressed": progressed,
        "blocked": blocked,
        "not_updated": not_updated,
        "due_today_not_updated": overdue,
        "snapshot_at": SNAP,
    }


# --- the source did not answer ---------------------------------------------

@pytest.mark.parametrize("state", alignment.UNUSABLE_STATES)
def test_an_unusable_source_yields_no_rows_and_says_why(state):
    report = alignment.build_report(
        AMAZON, day=DAY, rows=[row()], source_state=state,
        source_error="password authentication failed")

    assert report.rows == ()
    assert not report.is_available
    assert state in report.unavailable_reason
    assert "no rows is not zero rows" in report.unavailable_reason


def test_an_unusable_source_is_not_rescued_by_rows_being_passed():
    """A caller that already defaulted to [] must still get UNAVAILABLE.

    This is the 2026-11-18 15:00 shape: the collection failed, the caller
    carried on with an empty list, and the empty list was published as a
    finding about five people.
    """
    report = alignment.build_report(
        AMAZON, day=DAY, rows=[], source_state="DB_UNAVAILABLE")

    assert not report.is_available
    assert report.rows == ()


def test_an_empty_answer_is_distinguished_from_a_failed_one():
    report = alignment.build_report(AMAZON, day=DAY, rows=[])

    assert not report.is_available
    assert "holds no row" in report.unavailable_reason
    assert "not the same as nobody having worked" in report.unavailable_reason


def test_an_unmapped_department_renders_no_numbers():
    report = alignment.build_report(NO_SOURCE, day=DAY, rows=[row()])

    assert report.rows == ()
    assert not report.is_available
    assert "No source maps to this tab" in report.unavailable_reason
    # It must say what would resolve it, not merely that it is broken.
    assert NO_SOURCE.mapping_owed in report.unavailable_reason


# --- the seven states stay apart -------------------------------------------

def test_assigned_tasks_is_never_a_number():
    rec = alignment.employee_day(row(allocated=17))

    assert str(rec.assigned_tasks) == alignment.NOT_VERIFIED
    assert not isinstance(rec.assigned_tasks, int)
    assert "open backlog, not what was" in rec.assigned_tasks.reason
    # ... and the backlog is still reported, as itself.
    assert rec.open_backlog == 17


def test_claimed_completion_is_kept_apart_from_recorded_proof():
    rec = alignment.employee_day(row(with_proof=2, no_proof=3))

    assert rec.proof_recorded == 2
    assert rec.claimed_without_proof == 3
    assert rec.claimed_complete == 5


def test_recorded_proof_is_never_reported_as_verified_evidence():
    rec = alignment.employee_day(row(with_proof=9))

    assert rec.proof_recorded == 9
    assert str(rec.evidence_verified) == alignment.NOT_INSPECTED
    assert "not evidence until it is inspected" in rec.evidence_verified.reason


def test_eod_submission_status_is_not_invented_from_board_activity():
    """A person who updated every task has still not been seen to file an EOD."""
    rec = alignment.employee_day(row(allocated=5, not_updated=0))

    assert rec.backlog_items_updated == 5
    assert str(rec.eod_submission_status) == alignment.NOT_VERIFIED
    assert "cannot tell a missing filing" in rec.eod_submission_status.reason


def test_no_pass_is_ever_issued_and_the_reason_is_always_present():
    rec = alignment.employee_day(row())

    assert str(rec.validation_result) == alignment.NOT_VERIFIED
    assert "proposed" in rec.validation_result.reason
    assert rec.validation_reason.strip()
    assert "PASS" not in str(rec.validation_result)


def test_not_updated_is_reported_with_its_overdue_subset():
    rec = alignment.employee_day(row(allocated=10, not_updated=4, overdue=2))

    assert rec.not_updated == 4
    assert rec.overdue_not_updated == 2
    assert rec.backlog_items_updated == 6


def test_a_null_count_is_a_contract_break_not_a_zero():
    broken = row()
    broken["tasks_allocated"] = None

    with pytest.raises(KeyError):
        alignment.employee_day(broken)


# --- whole-department observations -----------------------------------------

def test_a_department_with_no_proof_anywhere_is_flagged():
    """Design team's shape: tasks allocated, zero proof events recorded.

    Worth flagging explicitly, because it is a statement about board usage
    and will otherwise be read as a statement about the work done.
    """
    report = alignment.build_report(
        AMAZON, day=DAY,
        rows=[row(staff_id="S1", with_proof=0),
              row(staff_id="S2", with_proof=0)])

    assert report.is_available
    assert report.no_proof_anywhere is True


def test_proof_somewhere_clears_the_flag():
    report = alignment.build_report(
        AMAZON, day=DAY,
        rows=[row(staff_id="S1", with_proof=0),
              row(staff_id="S2", with_proof=1)])

    assert report.no_proof_anywhere is False


def test_a_provisional_mapping_is_carried_onto_the_report():
    report = alignment.build_report(AMAZON, day=DAY, rows=[row()])

    assert report.mapping_status == contracts.PROVISIONAL
    assert report.mapping_note
    assert report.mapping_owed


def test_no_department_mapping_is_confirmed_without_a_human():
    """Nothing here may ship as CONFIRMED: confirming is an approval."""
    assert all(d.mapping_status != contracts.CONFIRMED
               for d in contracts.DEPARTMENTS)


def test_every_department_that_is_unmapped_says_what_is_owed():
    for dept in contracts.DEPARTMENTS:
        if dept.mapping_status != contracts.CONFIRMED:
            assert dept.mapping_owed, f"{dept.slug} owes no stated action"


# --- freshness --------------------------------------------------------------

def test_staleness_is_reported_in_days():
    assert alignment.staleness_days(date(2026, 12, 8), date(2026, 12, 7)) == 1


def test_staleness_is_unknown_when_the_source_did_not_say():
    out = alignment.staleness_days(date(2026, 12, 8), None)

    assert str(out) == alignment.NOT_VERIFIED


# --- a roster tab whose roster and reading disagree ------------------------

PH_ROSTER = contracts.department("ph-utharsika")


def ph_row(staff_id, **kw):
    base = row(staff_id=staff_id, **kw)
    base["department"] = "Portfolio Holders"
    return base


def test_a_roster_member_with_no_row_is_named_as_absent():
    """The real 2026-12-07 shape: 4 of Utharsika's 5 had a row, 356 did not.

    Without this the page lists four people and the reader concludes four is
    the team.
    """
    rows = [ph_row(i) for i in (85, 122, 136, 325)]
    report = alignment.build_report(PH_ROSTER, day=DAY, rows=rows)

    assert report.is_available
    assert len(report.rows) == 4
    assert report.roster_absent == (356,)


def test_a_fully_present_roster_reports_nobody_absent():
    rows = [ph_row(i) for i in (85, 122, 136, 325, 356)]
    report = alignment.build_report(PH_ROSTER, day=DAY, rows=rows)

    assert report.roster_absent == ()


def test_absence_is_reported_by_staff_id_in_roster_order():
    rows = [ph_row(136)]
    report = alignment.build_report(PH_ROSTER, day=DAY, rows=rows)

    assert report.roster_absent == (85, 122, 325, 356)


def test_a_whole_department_tab_never_reports_anyone_absent():
    """It has no roster to be absent from."""
    report = alignment.build_report(AMAZON, day=DAY, rows=[row()])

    assert report.roster_absent == ()


def test_an_absent_roster_member_is_never_rendered_as_a_zero_row():
    """Absent means no row, not a row of zeros."""
    rows = [ph_row(i) for i in (85, 122, 136, 325)]
    report = alignment.build_report(PH_ROSTER, day=DAY, rows=rows)

    assert all(str(r.staff_id) != "356" for r in report.rows)
    assert report.totals.people == 4
