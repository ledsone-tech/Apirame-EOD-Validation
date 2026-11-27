"""A DM history tab ends up newest-date-first, whatever order it was written.

The defect this file pins
-------------------------
`history_block.merge` puts the block it was handed on TOP. That is right
for the scheduled run, which reads one date - today - and wants it first.

It is wrong when dates are written one after another, which is what a
backfill does. Writing 2026-11-26 and then 2026-11-25 left **25 Nov at
the top of the tab**, so the lead opened `dm_dashboard` on the older day
and had to scroll to reach yesterday.

`history_block.rebuild` already existed for exactly this - its own
docstring names the case - but nothing on the DM path called it. Running
it after `merge` makes the finished tab independent of the order the
dates happened to be written in.

Nothing here opens a sheet: `FakeWs` records what would have been sent.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_writer as dwr                 # noqa: E402
from collector import dm_workbook as dw                # noqa: E402
from collector import history_block as hist            # noqa: E402
from collector import team_profile as tp               # noqa: E402

TAB = dw.DASHBOARD_TAB
WIDTH = len(dw.spec(TAB).headers)


def _row(work_date: str, who: str) -> list:
    r = [""] * WIDTH
    r[0], r[1] = work_date, who
    return r


# The fake worksheet, book and writer already exist and are already
# trusted by `test_dm_history_preservation.py`. Reusing them keeps this
# file about ORDER and means a change to the writer's contract breaks one
# fixture rather than two that have quietly drifted apart.
from test_dm_history_preservation import FakeBook, writer as _writer  # noqa: E402


@pytest.fixture
def wr(monkeypatch):
    return _writer(monkeypatch, FakeBook())


def _write(w, work_date, rows):
    w.write_block(TAB, rows, work_date=work_date)


def _dates(book):
    ws = book.worksheet(TAB)
    rows = [ws.grid[n] for n in sorted(ws.grid) if n >= dw.R_DATA]
    return hist.dates_on([r for r in rows if any(str(c).strip() for c in r)])


def _count(book):
    ws = book.worksheet(TAB)
    rows = [ws.grid[n] for n in sorted(ws.grid) if n >= dw.R_DATA]
    return hist.row_count(rows)


# --------------------------------------------------------------------------
# the defect
# --------------------------------------------------------------------------

def test_the_newest_date_is_first_even_when_written_last(wr):
    """26th written first, 25th written second - 26th must still be on top."""
    w, book = wr
    _write(w, "2026-11-26", [_row("2026-11-26", "A")])
    _write(w, "2026-11-25", [_row("2026-11-25", "A")])
    assert _dates(book) == ["2026-11-26", "2026-11-25"], (
        "the tab opens on the older day")


def test_the_newest_date_is_first_when_written_in_order(wr):
    """The other order must give the same tab."""
    w, book = wr
    _write(w, "2026-11-25", [_row("2026-11-25", "A")])
    _write(w, "2026-11-26", [_row("2026-11-26", "A")])
    assert _dates(book) == ["2026-11-26", "2026-11-25"]


def test_three_dates_land_newest_first_from_any_write_order(wr):
    w, book = wr
    for d in ("2026-11-25", "2026-11-27", "2026-11-26"):
        _write(w, d, [_row(d, "A")])
    assert _dates(book) == ["2026-11-27", "2026-11-26", "2026-11-25"]


def test_the_scheduled_single_date_run_is_unchanged(wr):
    """Today's checkpoint reads one date; it was already correct."""
    w, book = wr
    _write(w, "2026-11-26", [_row("2026-11-26", "A"),
                             _row("2026-11-26", "B")])
    assert _dates(book) == ["2026-11-26"]
    assert _count(book) == 2


def test_rewriting_a_date_replaces_it_and_keeps_the_order(wr):
    """A re-run corrects a date rather than duplicating it."""
    w, book = wr
    _write(w, "2026-11-25", [_row("2026-11-25", "A")])
    _write(w, "2026-11-26", [_row("2026-11-26", "A")])
    _write(w, "2026-11-25", [_row("2026-11-25", "A"),
                             _row("2026-11-25", "B")])
    assert _dates(book) == ["2026-11-26", "2026-11-25"], (
        "re-running an OLD date must not drag it back to the top")
    assert _count(book) == 3


def test_no_work_date_is_lost_by_the_reordering(wr):
    w, book = wr
    for d in ("2026-11-20", "2026-11-26", "2026-11-23"):
        _write(w, d, [_row(d, "A"), _row(d, "B")])
    assert _dates(book) == ["2026-11-26", "2026-11-23",
                           "2026-11-20"]
    assert _count(book) == 6
