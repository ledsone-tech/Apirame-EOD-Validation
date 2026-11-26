"""The workbook creator: it creates, it never opens, and it writes no data.

Creating a spreadsheet is not undoable by this tool, so the guards around
it are tested rather than trusted: the idempotency refusal, the absence of
any path that could touch an existing workbook, and the fact that the
payload it would send carries headers and nothing else.

`_a1_sheet` gets its own tests because its absence already cost one false
alarm: `Today's Assignments` holds an apostrophe, A1 notation doubles it,
and the first read-back reported a mismatch against a tab that was
perfectly correct.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

import automation.create_dm_workbook as cw
from collector import dm_queue as dq
from collector import dm_workbook as dw
from collector import team_profile as tp


@pytest.fixture
def dm_profile(tmp_path, monkeypatch):
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    cfg_path = tmp_path / "dm_pilot.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    profile = replace(tp.DM, config_file=cfg_path,
                      delivery_file=tmp_path / "dm_delivery.json")
    monkeypatch.setattr(tp, "_PROFILES", (tp.TEAM18, profile))
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)
    return profile


# ---------------------------------------------------------------------------
# It never opens an existing workbook
# ---------------------------------------------------------------------------

def _called_attributes(module) -> set[str]:
    """Every `x.name(...)` actually called in a module's CODE.

    Parsed rather than grepped, so that a docstring explaining which
    calls are absent does not read as one of them being present - which
    is exactly what a plain text scan got wrong here first time.
    """
    import ast
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    return {node.func.attr for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)}


def test_the_creator_never_opens_an_existing_spreadsheet():
    """No call here can reach a workbook that already exists, so there is
    no path - typo-reachable or otherwise - to the Utharsika workbook."""
    called = _called_attributes(cw)
    for verb in ("open_by_key", "open_by_url", "open", "copy", "del_spreadsheet"):
        assert verb not in called, (
            f"{verb}() would let the creator reach an existing workbook")


def test_the_creator_uses_the_sheets_api_not_drive():
    """The project's token is `auth/spreadsheets` and nothing wider.
    `gspread.Client.create` posts to Drive and gets a 403."""
    assert cw.SHEETS_API.startswith("https://sheets.googleapis.com/")
    src = Path(cw.__file__).read_text(encoding="utf-8")
    assert "googleapis.com/drive" not in src
    assert "client.create(" not in src


# ---------------------------------------------------------------------------
# It writes structure, not data
# ---------------------------------------------------------------------------

def test_the_plan_writes_no_data_row(dm_profile):
    for row in cw.plan(dm_profile):
        assert row["data_rows_written"] == 0


def test_the_plan_covers_every_declared_tab(dm_profile):
    assert [r["tab"] for r in cw.plan(dm_profile)] == list(dw.TAB_TITLES)
    assert len(dw.TAB_TITLES) == 13


def test_the_banner_is_four_rows_with_the_header_last(dm_profile):
    """Team 18's banner: title, note, BLANK, header. The blank row is
    what the styler's HEADER_ROW = 4 assumes."""
    for tab in dw.TABS:
        rows = cw.banner(dm_profile, tab)
        # `Publish Requests` has NO banner: its header row is an
        # interface two programs read, and a title above it would be
        # read as the columns.
        assert len(rows) == tab.header_row, tab.title
        assert rows[tab.header_row - 1] == list(tab.headers), tab.title
        if not tab.has_banner:
            assert len(rows) == 1, tab.title
            continue
        spacer = rows[dw.R_SPACER - 1]
        if tab.title == dq.TAB_TITLE:
            # The queue puts its band strip here: YOU FILL IN / AUTOMATIC
            # / SYSTEM over the runs of columns they describe, because
            # the Team 18 column order interleaves them.
            assert any(c.strip() for c in spacer), tab.title
            assert set(c for c in spacer if c.strip()) <= {
                dq.BAND_INPUT, dq.BAND_AUTO, dq.BAND_SYSTEM}
        else:
            assert not any(c.strip() for c in spacer), (
                f"{tab.title}: row {dw.R_SPACER} must be blank")


def test_the_banner_is_the_full_width_of_the_tab(dm_profile):
    """A short row leaves stale cells to the right of a rewrite."""
    for tab in dw.TABS:
        for row in cw.banner(dm_profile, tab):
            assert len(row) == len(tab.headers), tab.title


def test_the_note_row_states_the_cutoff_and_its_approval_state(dm_profile):
    """Whatever the state is, the tab prints it. A reader must never
    have to guess whether the 09:00 on the tab was approved."""
    import json as _json
    cfg = _json.loads(dm_profile.config_file.read_text(encoding="utf-8"))
    state = cfg["_checkpoint_verification"]["assignment_checkpoint"]["state"]
    reporting = [t for t in dw.TABS if not t.is_input][0]
    note = cw.banner(dm_profile, reporting)[dw.R_NOTE - 1][0]
    assert state in note
    # Read from the config, not pinned: the approved cutoff moved from
    # 09:00 to 06:00 on 2026-11-26 and the tab must print whatever the
    # approved value IS, which is the property worth testing.
    assert cfg["assignment_checkpoint"] in note
    assert "No score, PASS or FAIL is issued" in note


def test_the_payload_sent_to_google_carries_only_the_banner(dm_profile):
    for i, tab in enumerate(dw.TABS):
        payload = cw._sheet_payload(dm_profile, i, tab)
        assert (len(payload["data"][0]["rowData"])
                == tab.header_row), tab.title
        assert payload["properties"]["title"] == tab.title
        grid = payload["properties"]["gridProperties"]
        assert grid["frozenRowCount"] == tab.header_row
        assert grid["columnCount"] >= len(tab.headers)


def test_every_sheet_in_the_payload_gets_a_distinct_id(dm_profile):
    ids = [cw._sheet_payload(dm_profile, i, t)["properties"]["sheetId"]
           for i, t in enumerate(dw.TABS)]
    assert len(set(ids)) == len(ids)


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

def test_it_refuses_when_a_dm_workbook_is_already_configured(dm_profile,
                                                             capsys):
    dm_profile.delivery_file.write_text(
        json.dumps({"spreadsheet_id": "1-ALREADY-THERE-000000"}),
        encoding="utf-8")
    assert cw.already_configured(dm_profile) == "1-ALREADY-THERE-000000"


def test_nothing_is_configured_before_the_first_run(dm_profile):
    assert cw.already_configured(dm_profile) is None


# ---------------------------------------------------------------------------
# A1 quoting - the bug that cried wolf
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title, expected", [
    ("Today's Assignments", "'Today''s Assignments'"),
    ("09-00 Assignment QA", "'09-00 Assignment QA'"),
    ("Source Health", "'Source Health'"),
])
def test_a1_quoting_doubles_an_apostrophe(title, expected):
    assert cw._a1_sheet(title) == expected


def test_every_real_tab_title_survives_a1_quoting():
    for tab in dw.TABS:
        quoted = cw._a1_sheet(tab.title)
        assert quoted.startswith("'") and quoted.endswith("'")
        # Unquoting the A1 form must give the title back exactly.
        assert quoted[1:-1].replace("''", "'") == tab.title


@pytest.mark.parametrize("n, letter", [
    (1, "A"), (7, "G"), (9, "I"), (10, "J"), (13, "M"), (15, "O"),
    (23, "W"), (26, "Z"), (27, "AA"),
])
def test_column_letters(n, letter):
    assert cw._col(n) == letter


def test_the_widest_tab_is_inside_a_two_letter_column():
    """The widest tab is now `15-00 EOD Validation` at 32 columns -> AF.

    It used to be 23 -> W, and this test pinned that single letter as "the
    assumption the ranges are built on". The nine DM Dashboard columns took
    it past Z, so the assumption is now asserted instead of assumed: both
    places that build an A1 range have their own `_col`, and
    `test_both_column_helpers_agree_past_z` below checks they agree. A
    silently wrong letter would read back the wrong range and report a
    header mismatch that is not there.
    """
    widest = max(len(t.headers) for t in dw.TABS)
    assert widest == 32
    assert cw._col(widest) == "AF"


def test_both_column_helpers_agree_past_z():
    """Two copies of `_col` exist - one per module that builds a range.

    They must not disagree. `create_dm_workbook` reads every tab's header
    row by range and `dm_writer` writes blocks by range; one of them
    off-by-one past Z would compare a header against the wrong column.
    """
    from collector.dm_writer import _col as writer_col

    for n in (1, 23, 26, 27, 32, 52, 53, 702, 703):
        assert cw._col(n) == writer_col(n), n
