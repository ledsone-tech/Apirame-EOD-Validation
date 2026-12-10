"""The manual hard refresh, and the bound that keeps it affordable.

A reload control that always re-reads Google is an unrestricted read on
every click. The Sheets quota counts **requests per minute per user** and
six publish workers already poll every 20 seconds, so the bound is the
feature, not a limitation of it.
"""
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from department_eod import ph_sheet                       # noqa: E402


class Fake:
    """Enough of a Reading for age_of."""

    def __init__(self, ok=True, read_at=1000.0):
        self.ok = ok
        self.read_at = read_at


# --- age_of ------------------------------------------------------------------

def test_the_age_of_a_reading_is_measured_from_when_it_was_read():
    assert ph_sheet.age_of(Fake(read_at=1000.0), now=lambda: 1090.0) == 90.0


def test_there_is_no_such_thing_as_a_negative_age():
    """A clock that disagrees must not read as "from the future"."""
    assert ph_sheet.age_of(Fake(read_at=1000.0), now=lambda: 900.0) == 0.0


@pytest.mark.parametrize("reading", [
    None,                        # nothing cached
    Fake(ok=False),              # a reading that failed
    Fake(read_at=None),          # no timestamp
])
def test_an_unusable_reading_has_no_age(reading):
    """None, not 0: 0 would read as "just now" and refuse the refresh."""
    assert ph_sheet.age_of(reading, now=lambda: 1090.0) is None


def test_the_default_clock_is_wall_time():
    old = ph_sheet.age_of(Fake(read_at=time.time() - 5))
    assert 4 <= old <= 7


# --- the bound ---------------------------------------------------------------

def test_the_bound_is_shorter_than_any_checkpoint_interval():
    """It has to be useful: a lead waiting on the 09:00 run cannot wait
    for the next checkpoint to see it."""
    from department_eod import views
    assert 0 < views.MIN_REFRESH_SECONDS <= 300


def test_nothing_cached_means_the_refresh_is_affordable():
    """There is no reading to protect, so re-reading costs nothing extra."""
    from department_eod import views
    age = ph_sheet.age_of(None)
    assert age is None
    allowed = age is None or age >= views.MIN_REFRESH_SECONDS
    assert allowed is True


@pytest.mark.parametrize("age, allowed", [
    (0, False), (89, False), (90, True), (3600, True),
])
def test_the_bound_admits_an_old_reading_and_refuses_a_new_one(age, allowed):
    from department_eod import views
    assert (age >= views.MIN_REFRESH_SECONDS) is allowed


# --- how the page spends it --------------------------------------------------

def test_a_refused_refresh_still_renders_the_figures():
    """Pinned as source: the refusal is a note, not an error page.

    The cached reading is still true; it is just not newer. Showing an
    error instead would hide figures that are fine.
    """
    body = (REPO / "04_Build" / "department_eod"
            / "views.py").read_text(encoding="utf-8")
    start = body.index("asked = bool(request.GET.get(\"refresh\"))")
    block = body[start:start + 1600]
    assert "notes.append(refusal)" in block
    assert "The figures below are unchanged." in block


def test_the_refresh_forces_a_reread_only_when_it_was_allowed():
    body = (REPO / "04_Build" / "department_eod"
            / "views.py").read_text(encoding="utf-8")
    assert "ttl=0 if refreshed else None" in body, (
        "ttl=0 is what bypasses the cache; None keeps the normal TTL")


def test_the_control_is_a_link_because_the_module_ships_no_javascript():
    page = (REPO / "04_Build" / "department_eod" / "templates"
            / "department_eod" / "ph_workspace.html").read_text(
                encoding="utf-8")
    assert "refresh=1" in page
    assert "<script" not in page.lower()
    assert "onclick" not in page.lower()


def test_the_refresh_link_keeps_the_team_and_tab():
    """Losing either would bounce the operator to Team 18's first tab."""
    page = (REPO / "04_Build" / "department_eod" / "templates"
            / "department_eod" / "ph_workspace.html").read_text(
                encoding="utf-8")
    link = page[page.index("refresh=1") - 120:page.index("refresh=1") + 12]
    assert "team={{ team.slug }}" in link
    assert "tab={{ tab.key }}" in link
