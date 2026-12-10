"""Five configured PH teams must read five different workbooks.

The leak this pins shut
-----------------------
`ph_workspace` used to call `ph_sheet.cached(store=store)` with no sheet
id. `cached` defaults to `ph_sheet.SHEET_ID`, which is **Team 18's**
workbook, and `cache_store.active_store()` handed back one cache shared
by everybody. While Team 18 was the only configured team that was
invisibly correct, because `team.can_open` was false for the other four
and the branch never ran.

Configure a second team and the same code serves Team 18's assignments,
EOD summary and 15:00 validation under that team's name, with the right
roster beside it and nothing failing. It is the exact "Do not show
Utharsika's data for another team" failure, and it cannot be found by
looking at the page - which is why it is asserted here.

Three things have to hold:
  * the workspace reads the id the registry gives for THAT team;
  * each team's reading is cached under its own key, so team A's rows
    cannot be served to team B from the cache; and
  * no two teams share an id, and no team ever falls back to another's.
"""

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from department_eod import (cache_store, ph_sheet, ph_teams,          # noqa: E402
                            sheet_registry)

#: Shaped like Google ids, belonging to nothing.
FAKE = {f"team{n}": (chr(65 + i) * 20 + "bcdefghij0123456789_-xy")
        for i, n in enumerate((18, 19, 20, 22, 23))}


@pytest.fixture(autouse=True)
def _clear():
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


def configure_all(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", json.dumps({
        "groups": {key: {"spreadsheet_id": value}
                   for key, value in FAKE.items()}}))
    ph_teams.all_teams.cache_clear()


# --- every team can be opened once it is configured -------------------------

def test_all_five_teams_open_when_all_five_are_configured(monkeypatch):
    configure_all(monkeypatch)
    opened = [t.team_id for t in ph_teams.all_teams() if t.can_open]
    assert opened == [18, 19, 20, 22, 23], opened


def test_each_team_resolves_to_its_own_id(monkeypatch):
    configure_all(monkeypatch)
    for key, expected in FAKE.items():
        assert sheet_registry.for_group(key).sheet_id == expected, key


def test_no_two_teams_share_an_id(monkeypatch):
    configure_all(monkeypatch)
    ids = [sheet_registry.for_group(k).sheet_id for k in FAKE]
    assert len(set(ids)) == len(ids), ids


# --- the reader is handed that id, not Team 18's ----------------------------

def test_cached_reads_the_sheet_id_it_is_given(monkeypatch):
    """`cached` must pass `sheet_id` down to the reader."""
    seen = {}

    def fake_reader(*, client=None, tabs=(), sheet_id=""):
        seen["sheet_id"] = sheet_id
        return ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="not read")

    monkeypatch.setattr(ph_sheet, "active_reader", lambda: fake_reader)
    store = ph_sheet.FileStore(path=Path("nonexistent-cache.json"))
    ph_sheet.cached(store=store, sheet_id=FAKE["team20"])
    assert seen["sheet_id"] == FAKE["team20"]


def test_cached_without_a_sheet_id_still_reads_team_eighteen(monkeypatch):
    """The default is kept for the single-team callers that rely on it."""
    seen = {}

    def fake_reader(*, client=None, tabs=(), sheet_id=""):
        seen["sheet_id"] = sheet_id
        return ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="not read")

    monkeypatch.setattr(ph_sheet, "active_reader", lambda: fake_reader)
    store = ph_sheet.FileStore(path=Path("nonexistent-cache.json"))
    ph_sheet.cached(store=store)
    assert seen["sheet_id"] == ph_sheet.SHEET_ID


# --- one cache per team -----------------------------------------------------

def test_each_team_gets_its_own_cache_file():
    paths = {key: ph_sheet.cache_file(key) for key in FAKE}
    assert len(set(paths.values())) == len(paths), paths


def test_the_unnamespaced_cache_file_is_unchanged():
    assert ph_sheet.cache_file().name == "ph_eod_sheet.json"


def test_each_team_gets_its_own_shared_cache_key():
    keys = {key: cache_store.namespaced_key(key) for key in FAKE}
    assert len(set(keys.values())) == len(keys), keys
    assert cache_store.namespaced_key() == cache_store.DEFAULT_KEY


@pytest.mark.parametrize("nasty", ["../../escape", "a/b", "..", "a b"])
def test_a_namespace_cannot_climb_out_of_the_cache_directory(nasty):
    path = ph_sheet.cache_file(nasty)
    assert path.parent == ph_sheet.cache_dir(), path
    assert ".." not in path.name and "/" not in path.name


def test_the_file_store_honours_the_namespace():
    store = ph_sheet.FileStore(namespace="team22")
    assert store.path == ph_sheet.cache_file("team22")


# --- the view wires it up ---------------------------------------------------

def test_the_workspace_view_passes_both_the_id_and_the_namespace():
    """Pinned as source, because the leak is invisible on the page."""
    body = (REPO / "04_Build" / "department_eod" / "views.py").read_text(
        encoding="utf-8")
    start = body.index("def ph_workspace(")
    end = body.index("def ph_add_task(")
    block = body[start:end]
    assert "sheet_registry.for_group(team.key)" in block
    assert "sheet_id=entry.sheet_id" in block
    assert "namespace=team.key" in block
    assert "cached(store=store)" not in block, (
        "a bare cached(store=store) reads Team 18 whatever team is shown")


def test_the_writer_also_resolves_the_team_rather_than_defaulting():
    body = (REPO / "04_Build" / "department_eod" / "sheet_writer.py").read_text(
        encoding="utf-8")
    assert "entry.sheet_id" in body
    assert "SHEET_ID" not in body.replace("entry.sheet_id", ""), (
        "the writer must take the id from the registry, never a constant")


def test_the_workspace_surfaces_the_reports_own_notes():
    """`ph_report`'s statements must reach the data-quality panel.

    `ph.html` includes `_notes.html` with `notes=report.notes`.
    `ph_workspace.html` includes the same panel with only the
    workspace's notes, so every note `ph_report` produced was computed
    and dropped: the unverified cutoff, who is absent from the Sheet,
    and - once the other four teams were configured - whether the rows
    had been checked against an approved roster at all.
    """
    body = (REPO / "04_Build" / "department_eod" / "views.py").read_text(
        encoding="utf-8")
    start = body.index("def ph_workspace(")
    end = body.index("def ph_add_task(")
    block = body[start:end]
    assert "report.notes" in block, (
        "the workspace must merge the report's notes into the page's")
    assert "notes.append(note)" in block


def test_the_roster_note_reaches_a_page_for_an_unconfigured_roster():
    """End to end through ph_report, which is what fills the panel."""
    from department_eod import ph_report, ph_sheet
    header = ["Employee Key", "Canonical Staff ID", "Employee Name",
              "Work Date"]
    reading = ph_sheet.Reading(
        ph_sheet.FRESH,
        tabs={"EOD Summary": [header,
                              ["2026-12-09:401", "401", "Renuha",
                               "2026-12-09"]]},
        read_at=0.0, title="Renuha Team")
    notes = ph_report.build(reading, roster=()).notes
    assert any("not established" in n for n in notes), notes
