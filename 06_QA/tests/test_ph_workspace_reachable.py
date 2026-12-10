"""The PH Workspace has to be reachable without typing its URL.

This is the whole of the 2026-12-10 rejection. The workspace itself was
built, deployed and working: five teams, five tabs, a real Add Task form.
Nothing linked to it. Signing in lands on the Department Overview, every
link there goes to a read-only report, and so the operational page the
brief asked for was invisible to the person who asked for it.

A feature nobody can reach has not shipped, so the links are pinned here
rather than left to be noticed. Each test names the page a reader starts
from, because that is what made the gap hard to see: every individual page
was correct.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HOST = REPO / "10_Deployment" / "render_standalone" / "dashboard"
NAV = HOST / "templates" / "dashboard" / "_nav.html"
CSS = HOST / "static" / "dashboard" / "app.css"
TEMPLATES = REPO / "04_Build" / "department_eod" / "templates" / "department_eod"

#: The URL name every entry point must resolve. Written once: a test that
#: hard-codes `/department-eod/ph/` would still pass after the route moved.
URL_NAME = "department_eod:ph_workspace"


def read(path):
    return path.read_text(encoding="utf-8")


# --- the entry points --------------------------------------------------------

def test_the_sidebar_offers_the_workspace():
    """The nav is on every page, so this is the link that cannot be missed."""
    assert URL_NAME in read(NAV), (
        "the host sidebar has no PH Workspace link; the workspace is then "
        "reachable only by typing its URL, which is how it went unnoticed")


def test_the_landing_page_offers_the_workspace():
    """Signing in lands on the overview. It must point somewhere useful."""
    assert URL_NAME in read(TEMPLATES / "overview.html")


def test_the_ph_report_offers_the_workspace():
    """The read-only PH page is where someone looking for PH ends up."""
    assert URL_NAME in read(TEMPLATES / "ph.html")


def test_the_overview_link_is_offered_only_to_a_scope_that_reaches_ph():
    """A link to a 404 is worse than no link."""
    body = read(TEMPLATES / "overview.html")
    assert "covers_ph" in body, (
        "the overview must gate its PH link on covers_ph, or a user with "
        "no PH access is offered a page that will 404 on them")


def test_the_view_supplies_what_the_overview_link_needs():
    views = read(REPO / "04_Build" / "department_eod" / "views.py")
    index = views.split("def index(", 1)[1].split("\ndef ", 1)[0]
    for name in ("covers_ph=", "ph_default_team="):
        assert name in index, f"index() does not pass {name}"


# --- the notes panel ---------------------------------------------------------

def test_notes_render_as_one_panel_not_one_banner_each():
    """Four full-width warning banners pushed the data below the fold.

    The notes are not dropped - every one still renders - but they are
    gathered into a single panel instead of stacking.
    """
    body = read(TEMPLATES / "_notes.html")
    assert "message-warning" not in body, (
        "the notes are back to one full-width warning banner each")
    assert 'class="dq"' in body
    assert "{% for note in notes %}" in body, "a note must not be dropped"


def test_the_notes_panel_starts_open():
    """Collapsed by default would hide 'the source did not answer'."""
    body = read(TEMPLATES / "_notes.html")
    assert re.search(r"<details[^>]*\bopen\b", body), (
        "the data-quality panel must render open: a reader who cannot see "
        "these notes takes incomplete figures at face value")


# --- the styling lives in the host, as the module contract requires ----------

@pytest.mark.parametrize("name", ["dq", "dq-list", "dq-count", "callout"])
def test_the_new_classes_are_styled_by_the_host(name):
    assert f".{name}" in read(CSS), (
        f".{name} is used by a template but the host stylesheet does not "
        f"style it")


@pytest.mark.parametrize("name", ["_notes.html", "overview.html", "ph.html"])
def test_the_module_still_ships_no_stylesheet(name):
    """A `<style>` block or a linked sheet, not the word in a comment.

    `ph.html` explains the contract in its own docstring comment and
    carries one inline `style=` attribute that predates this change;
    neither is a stylesheet, and failing on them would be a test that
    only ever reports on itself.
    """
    body = read(TEMPLATES / name).lower()
    assert "<style" not in body
    assert 'rel="stylesheet"' not in body and "rel='stylesheet'" not in body
