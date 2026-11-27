"""`DM EOD Summary` reads newest work date first, and still deduplicates.

The defect this file pins
-------------------------
`DM EOD Summary` is an APPEND-ONLY tab: its rows carry a `Summary Key`
(`<work date>:<staff id>`), new rows are appended and a key already on the
tab is skipped. Appending grows the tab downwards, so the oldest day sits
at the top and the lead opens the tab on the day they care about least.

`dm_dashboard` does not have this problem because it is a HISTORY tab and
`history_block` lays the whole thing out by date on every write. This tab
is never re-laid, so the ordering has to happen as the rows are written.

What must NOT break
-------------------
Re-ordering means reading the tab and writing it back, which is the shape
of operation that deletes history when it goes wrong. So these tests
assert the things that matter more than the order: no row is lost, no row
is duplicated, the key-based skip still works, and a row we cannot date
is kept rather than dropped.

Offline. The fake book, worksheet and writer come from
`test_dm_history_preservation`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_workbook as dw                # noqa: E402
from test_dm_history_preservation import (             # noqa: E402
    FakeBook, writer as _writer)

TAB = "DM EOD Summary"
WIDTH = len(dw.spec(TAB).headers)
DATE_COL = dw.NEWEST_FIRST_TABS[TAB]          # 1-based
FIRST = dw.spec(TAB).header_row + 1


def row(work_date: str, staff_id: int) -> list:
    """One summary row: `Summary Key`, `Work Date`, `Employee`, id."""
    r = [""] * WIDTH
    r[0] = f"{work_date}:{staff_id}"
    r[1] = work_date
    r[2] = "MEMBER_X"
    r[3] = str(staff_id)
    return r


@pytest.fixture
def wr(monkeypatch):
    return _writer(monkeypatch, FakeBook())


def _rows(book):
    ws = book.worksheet(TAB)
    out = [ws.grid[n] for n in sorted(ws.grid) if n >= FIRST]
    return [r for r in out if any(str(c).strip() for c in r)]


def _dates(book):
    seen, out = set(), []
    for r in _rows(book):
        d = str(r[DATE_COL - 1]).strip()
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


# --------------------------------------------------------------------------
# the defect
# --------------------------------------------------------------------------

def test_the_newest_work_date_is_at_the_top(wr):
    w, book = wr
    w.append_rows(TAB, [row("2026-11-24", 51)])
    w.append_rows(TAB, [row("2026-11-26", 51)])
    w.append_rows(TAB, [row("2026-11-25", 51)])
    assert _dates(book) == ["2026-11-26", "2026-11-25", "2026-11-24"]


def test_a_day_added_later_does_not_sit_at_the_bottom(wr):
    """The whole complaint: yesterday must not be below last week."""
    w, book = wr
    for d in ("2026-11-20", "2026-11-21", "2026-11-22"):
        w.append_rows(TAB, [row(d, 51)])
    w.append_rows(TAB, [row("2026-11-26", 51)])
    assert _dates(book)[0] == "2026-11-26"


# --------------------------------------------------------------------------
# what re-ordering must not break
# --------------------------------------------------------------------------

def test_no_row_is_lost_when_the_tab_is_re_laid(wr):
    w, book = wr
    for d in ("2026-11-24", "2026-11-25", "2026-11-26"):
        w.append_rows(TAB, [row(d, 51), row(d, 24)])
    assert len(_rows(book)) == 6
    keys = {r[0] for r in _rows(book)}
    assert len(keys) == 6


def test_a_key_already_on_the_tab_is_still_skipped(wr):
    """The dedupe guard is the reason this tab is append-only."""
    w, book = wr
    assert w.append_rows(TAB, [row("2026-11-25", 51)]) == 1
    assert w.append_rows(TAB, [row("2026-11-25", 51)]) == 0
    assert len(_rows(book)) == 1


def test_a_rerun_mixing_old_and_new_keys_adds_only_the_new(wr):
    w, book = wr
    w.append_rows(TAB, [row("2026-11-25", 51)])
    added = w.append_rows(TAB, [row("2026-11-25", 51),
                                row("2026-11-26", 51)])
    assert added == 1
    assert len(_rows(book)) == 2
    assert _dates(book) == ["2026-11-26", "2026-11-25"]


def test_an_undated_row_is_kept_at_the_bottom_not_dropped(wr):
    """A row we cannot date is still somebody's data."""
    w, book = wr
    odd = row("", 99)
    odd[0] = "NO-DATE:99"
    w.append_rows(TAB, [odd])
    w.append_rows(TAB, [row("2026-11-26", 51)])
    rows = _rows(book)
    assert len(rows) == 2
    assert str(rows[-1][DATE_COL - 1]).strip() == ""
    assert rows[0][DATE_COL - 1] == "2026-11-26"


def test_rows_keep_their_full_width(wr):
    w, book = wr
    w.append_rows(TAB, [row("2026-11-26", 51)])
    assert all(len(r) == WIDTH for r in _rows(book))


def test_other_append_only_tabs_keep_the_cheap_append(wr):
    """Re-ordering costs a full read and rewrite; only this tab pays."""
    assert "Escalation History" not in dw.NEWEST_FIRST_TABS
    assert "Source Health" not in dw.NEWEST_FIRST_TABS
    assert dw.newest_first_column("Escalation History") is None
    assert dw.newest_first_column(TAB) == DATE_COL


def test_the_ordered_column_really_is_the_work_date(wr):
    """Not the Summary Key, which merely starts with the same date."""
    assert dw.spec(TAB).headers[DATE_COL - 1] == "Work Date"
