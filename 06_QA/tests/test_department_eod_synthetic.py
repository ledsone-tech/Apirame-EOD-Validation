"""Synthetic data: shaped like the real thing, and impossible to mistake for it.

The standalone Render host runs on this so that no real submission record
leaves the estate. These tests assert the two properties that makes
worthwhile: it exercises the same code paths, and it announces itself.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_report, ph_sheet, synthetic          # noqa: E402


@pytest.fixture
def reading():
    return synthetic.reading()


def test_it_announces_itself_on_every_reading(reading):
    assert "SYNTHETIC DATA" in reading.error
    assert "invented" in reading.error
    assert "SYNTHETIC" in reading.title


def test_the_banner_reaches_the_page_notes(reading):
    report = ph_report.build(reading)
    assert any("SYNTHETIC DATA" in n for n in report.notes)


def test_it_carries_all_five_approved_tabs(reading):
    for tab in ph_sheet.TABS:
        assert reading.rows(tab), tab


def test_every_tab_it_offers_is_on_the_allow_list(reading):
    for tab in reading.tabs:
        assert ph_sheet.is_approved_tab(tab), tab


def test_it_builds_a_usable_report(reading):
    report = ph_report.build(reading)

    assert report.is_available
    assert report.kpis is not None
    assert len(report.rows) == 5


def test_the_roster_is_the_real_one(reading):
    """Already tracked in this repository, so repeating it discloses nothing."""
    report = ph_report.build(reading)
    assert {r.staff_id for r in report.rows} == {
        str(i) for i in ph_report.ROSTER_IDS}


def test_the_kpis_reconcile_with_the_rows(reading):
    report = ph_report.build(reading)
    submitted = sum(1 for r in report.rows if r.submitted)

    assert report.kpis.submitted == submitted


def test_it_exercises_both_submission_states(reading):
    report = ph_report.build(reading)
    states = {r.submission_status for r in report.rows}

    assert states == {"SUBMITTED", "NOT SUBMITTED"}


def test_it_exercises_both_timeliness_verdicts(reading):
    report = ph_report.build(reading)
    assert {"ON TIME", "LATE"} <= {r.timeliness for r in report.rows}


def test_it_keeps_claimed_apart_from_verified(reading):
    report = ph_report.build(reading)
    row = next(r for r in report.rows if r.staff_id == "136")

    assert row.claimed_done == 4
    assert row.evidence_provided == 2
    assert row.evidence_checked == 1
    assert row.verified_completed == 0


def test_it_states_the_cutoff_the_sheet_would(reading):
    assert str(ph_report.build(reading).cutoff_at).endswith("T17:15:00+05:30")


def test_it_exercises_the_absent_roster_member_path():
    """The page must name an absent person, not render a row of zeros."""
    report = ph_report.build(synthetic.reading(), "2026-12-03")

    assert len(report.rows) == 4
    assert report.roster_absent == ((356, "Yathushan"),)


def test_it_offers_archive_tabs_for_older_days(reading):
    for day in synthetic.WORK_DATES[1:]:
        assert reading.rows(f"Archive Today's Assignments {day}")
        assert reading.rows(f"Archive Employee Task Updates {day}")


def test_an_older_day_still_has_task_detail():
    report = ph_report.build(synthetic.reading(), "2026-12-04")
    assert any(r.tasks for r in report.rows)


def test_no_proof_link_points_at_a_real_place(reading):
    report = ph_report.build(reading)
    for row in report.rows:
        for task in row.tasks:
            if task.proof_link:
                assert task.proof_link.startswith("https://example.invalid/")


def test_it_honours_a_tab_subset(reading):
    out = synthetic.reading(tabs=("EOD Summary",))
    assert set(out.tabs) == {"EOD Summary"}


def test_it_is_signature_compatible_with_the_live_reader():
    """It has to drop into the same seam, so the page code stays the one path."""
    import inspect

    live = set(inspect.signature(ph_sheet.read_live).parameters)
    fake = inspect.signature(synthetic.reading).parameters

    assert "tabs" in fake
    assert any(p.kind is inspect.Parameter.VAR_KEYWORD for p in fake.values())
    assert "tabs" in live
