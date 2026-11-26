"""The two DM reporting tabs must match the Utharsika (Team 18) ones.

The project owner's instruction of 2026-11-26: copy the approved Team 18
layout exactly, do not design another. `15-00 EOD Validation` had nine
DM Dashboard columns appended to Team 18's twenty-three, and the summary
tab had a banner where Team 18's has none.

The reference below was READ FROM THE LIVE TEAM 18 WORKBOOK on
2026-11-26, not reconstructed from this repository's constants. That
matters: the repository could drift from the deployed sheet and these
tests would then pin the drift. The values are copied here so the suite
needs no network and no credential, and
`test_the_reference_still_matches_the_live_team18_sheet` is the manual
check that re-reads the real thing.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_workbook as dw                 # noqa: E402

#: Team 18 `15-00 EOD Validation`, live on 2026-11-26.
T18_EOD_VALIDATION = (
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
)

#: Team 18 `EOD Summary`, live on 2026-11-26.
T18_EOD_SUMMARY = (
    "Summary Key", "Work Date", "Employee", "Staff ID",
    "Assigned Actionable", "Delivered", "EOD Activities", "EOD Submitted",
    "Submitted At", "EOD Cutoff At", "Timeliness", "Assigned Tasks",
    "EOD Listings Reported", "Assigned vs Reported", "Match State",
    "Match Result", "EOD Reported Work", "Claimed Done", "Verified Done",
    "Pending / Blocked", "Missing Proof", "Excluded Not Employee Fault",
    "Source Health", "Validated At", "Snapshot Basis", "Result", "Reason",
)

#: tab -> (header row, frozen rows, frozen cols), live on 2026-11-26.
T18_LAYOUT = {
    "15-00 EOD Validation": (4, 4, 5),
    "EOD Summary": (1, 1, 4),
}


# --------------------------------------------------------------------------
# exact header equality
# --------------------------------------------------------------------------

def test_the_15_00_tab_has_team18s_headers_exactly():
    """Not a superset. Nine DM Dashboard columns used to be appended on
    the right, and a lead who knew the Team 18 sheet met a different
    one here."""
    assert dw.spec("15-00 EOD Validation").headers == T18_EOD_VALIDATION


def test_the_summary_tab_has_team18s_headers_exactly():
    assert dw.spec(dw.EOD_SUMMARY_TAB).headers == T18_EOD_SUMMARY


def test_neither_tab_carries_an_extra_column():
    """Stated separately from the equality above, because this is the
    instruction in the owner's own words: only the columns that are in
    the Utharsika sheet, nothing additional."""
    for tab, want in (("15-00 EOD Validation", T18_EOD_VALIDATION),
                      (dw.EOD_SUMMARY_TAB, T18_EOD_SUMMARY)):
        have = dw.spec(tab).headers
        assert set(have) - set(want) == set(), tab
        assert len(have) == len(want), tab


def test_the_header_order_matches_cell_by_cell():
    for tab, want in (("15-00 EOD Validation", T18_EOD_VALIDATION),
                      (dw.EOD_SUMMARY_TAB, T18_EOD_SUMMARY)):
        for i, (got, expected) in enumerate(zip(dw.spec(tab).headers, want)):
            assert got == expected, "%s column %d: %r != %r" % (
                tab, i + 1, got, expected)


def test_the_counts_are_twenty_three_and_twenty_seven():
    assert len(dw.spec("15-00 EOD Validation").headers) == 23
    assert len(dw.spec(dw.EOD_SUMMARY_TAB).headers) == 27


# --------------------------------------------------------------------------
# layout parity
# --------------------------------------------------------------------------

def test_the_header_rows_match_team18():
    """Team 18's `EOD Summary` puts its header on ROW 1 and carries no
    banner. Ours did the opposite, which is why the live tab showed a
    single cell where the headers should be."""
    assert dw.spec("15-00 EOD Validation").header_row == \
        T18_LAYOUT["15-00 EOD Validation"][0]
    assert dw.spec(dw.EOD_SUMMARY_TAB).header_row == \
        T18_LAYOUT["EOD Summary"][0]


def test_the_summary_tab_has_no_banner():
    assert dw.spec(dw.EOD_SUMMARY_TAB).has_banner is False
    assert dw.spec("15-00 EOD Validation").has_banner is True


def test_the_frozen_columns_match_team18():
    assert dw.spec("15-00 EOD Validation").frozen_columns == \
        T18_LAYOUT["15-00 EOD Validation"][2]
    assert dw.spec(dw.EOD_SUMMARY_TAB).frozen_columns == \
        T18_LAYOUT["EOD Summary"][2]


def test_the_sync_freezes_at_each_tabs_own_header_row():
    """It froze four rows on every tab. On a header-row-1 tab that hides
    the first three data rows and paints the band on a data row."""
    src = (ROOT / "automation" / "sync_dm_workbook.py").read_text(
        encoding="utf-8")
    assert '"frozenRowCount": spec.header_row' in src
    assert '"frozenRowCount": dw.R_HEADER,\n                    ' not in src


def test_banding_is_only_added_where_there_is_none():
    """`addBanding` is REFUSED on a range that already alternates, and
    one refusal fails the whole batch - which is how the sync broke
    while this was being fitted."""
    src = (ROOT / "automation" / "sync_dm_workbook.py").read_text(
        encoding="utf-8")
    assert "banded_already" in src
    assert "if title not in banded_already:" in src


# --------------------------------------------------------------------------
# the DM side keeps its own data rules
# --------------------------------------------------------------------------

def test_the_summary_tab_is_append_only_and_keyed():
    """One row per employee per work date. A re-run of a date corrects
    those rows instead of adding a twin - Team 18's own behaviour for
    this tab."""
    assert dw.spec(dw.EOD_SUMMARY_TAB).append_only is True
    assert dw.spec(dw.EOD_SUMMARY_TAB).headers[0] == "Summary Key"
    assert dw.EOD_SUMMARY_TAB not in dw.HISTORY_TABS


def test_the_dashboard_tab_is_one_row_per_employee_per_date():
    h = dw.spec(dw.DASHBOARD_TAB).headers
    assert h[:3] == ("Work Date", "Employee", "Staff ID")
    assert "EOD Submitted" in h and "Reason" in h
    # never the three mixed record kinds again
    assert "Record Type" not in h
    assert "Assigned Task ID" not in h


def test_team18s_own_workbook_is_not_written_by_any_dm_module():
    """The DM code may READ the Team 18 sheet id; it must never write
    it. Team 18 stays untouched."""
    for name in ("sync_dm_workbook.py", "run_dm_task_report.py",
                 "run_dm_checkpoint.py"):
        src = (ROOT / "automation" / name).read_text(encoding="utf-8")
        assert "team18_delivery" not in src, name
        assert "1n8M2v3muDI" not in src, name


# --------------------------------------------------------------------------
# the manual re-read
# --------------------------------------------------------------------------

def test_the_reference_still_matches_the_live_team18_sheet():
    """Skipped unless a credential is present.

    The constants above are a COPY of the live Team 18 layout taken on
    2026-11-26. If Team 18's tabs change, this is what notices; without
    it the suite would happily pin a stale reference for ever.
    """
    import pytest

    try:
        import google_credentials as gc
        from collector import sources as _s           # noqa: F401
        client = gc.authorize()
    except Exception as exc:                          # noqa: BLE001
        pytest.skip("no Google credential here: %s" % type(exc).__name__)

    import json
    cred = Path.home() / ".eod_secrets" / "team18_delivery.json"
    if not cred.exists():
        pytest.skip("no Team 18 workbook pointer on this machine")
    book = client.open_by_key(
        json.loads(cred.read_text(encoding="utf-8"))["spreadsheet_id"])

    for tab, want in (("15-00 EOD Validation", T18_EOD_VALIDATION),
                      ("EOD Summary", T18_EOD_SUMMARY)):
        row = T18_LAYOUT[tab][0]
        live = [h for h in book.worksheet(tab).row_values(row) if h.strip()]
        assert tuple(live) == want, (
            "Team 18's %r has changed; update the reference in this file "
            "and re-check the DM tabs against it" % tab)
