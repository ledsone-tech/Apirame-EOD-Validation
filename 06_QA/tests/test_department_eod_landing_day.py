"""Landing on a day that has something to read.

The overview defaulted to today, and today's snapshot lands at about 15:10
Asia/Colombo. So from midnight until mid-afternoon - more than fifteen hours
of every working day - the landing page showed every department with no
figures at all, under five caveat banners. It was telling the exact truth
and was useless.

The fix substitutes the most recent day the source actually holds, and these
tests are mostly about the two substitutions it must REFUSE, because a page
that quietly shows a different day's figures as though they were the ones
asked for is a worse failure than an empty table.
"""

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import service  # noqa: E402

TODAY = date(2026, 12, 9)
YESTERDAY = date(2026, 12, 8)
OLDER = date(2026, 12, 5)


@dataclass
class FakeReport:
    """Only the two fields `landing_day` reads."""
    rows: tuple = ()
    source_max_day: object = None


def test_an_empty_today_lands_on_the_newest_day_held():
    day, note = service.landing_day(
        [FakeReport(source_max_day=YESTERDAY),
         FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert day == YESTERDAY
    assert note


def test_the_substitution_is_stated_not_silent():
    """A reader must never take a different day's figures for today's."""
    _, note = service.landing_day(
        [FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert "2026-12-08" in note
    assert "2026-12-09" in note
    assert "not today's" in note


def test_the_note_points_at_the_date_picker():
    _, note = service.landing_day(
        [FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert "date picker" in note


def test_the_note_explains_when_todays_figures_arrive():
    _, note = service.landing_day(
        [FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert "15:10" in note


def test_the_newest_day_wins_when_departments_disagree():
    day, _ = service.landing_day(
        [FakeReport(source_max_day=OLDER),
         FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert day == YESTERDAY


# --- the two refusals -------------------------------------------------------

def test_it_never_moves_off_a_day_that_has_any_rows():
    """A partial reading is a real reading. Jumping off it would hide the
    departments that did report."""
    day, note = service.landing_day(
        [FakeReport(rows=({"a": 1},), source_max_day=TODAY),
         FakeReport(source_max_day=YESTERDAY)], TODAY)
    assert day == TODAY
    assert note == ""


def test_it_stays_put_when_nothing_newer_is_held():
    day, note = service.landing_day(
        [FakeReport(source_max_day=None), FakeReport()], TODAY)
    assert day == TODAY
    assert note == ""


def test_it_stays_put_when_the_held_day_is_the_requested_one():
    """Empty but current: the source has that day and it holds nothing.
    Substituting the same day would emit a note that explains nothing."""
    day, note = service.landing_day(
        [FakeReport(source_max_day=TODAY)], TODAY)
    assert day == TODAY
    assert note == ""


def test_no_visible_department_is_not_a_substitution():
    day, note = service.landing_day([], TODAY)
    assert day == TODAY
    assert note == ""


# --- the view only substitutes when nothing was asked for -------------------

def test_the_view_substitutes_only_when_no_day_was_requested():
    """`parse_day` promises a requested day is never silently swapped, so
    the substitution has to be gated on the query string being absent."""
    text = (Path(service.__file__).parent / "views.py").read_text(
        encoding="utf-8")
    block = text[text.index("def index"):text.index("def index") + 1800]
    assert 'if not request.GET.get("day")' in block
    assert "service.landing_day" in block


def test_the_helper_takes_the_requested_day_not_the_clock():
    """Reading the clock here would make the behaviour untestable and would
    also decide a question that belongs to the view."""
    import inspect
    names = inspect.signature(service.landing_day).parameters
    assert "requested_day" in names
    assert "now" not in names


def test_an_explicit_future_day_is_left_alone():
    """Asking for a day the source has not reached is a real question with a
    real answer: nothing yet."""
    future = date(2026, 12, 31)
    day, note = service.landing_day(
        [FakeReport(source_max_day=YESTERDAY)], future)
    assert day == YESTERDAY, "it still offers the newest held day"
    assert "2026-12-31" in note
