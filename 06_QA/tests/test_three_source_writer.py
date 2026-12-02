"""The writer refuses before it writes, and upserts instead of clearing.

The staging workbook is not reachable from this machine (403
PERMISSION_DENIED as at 2026-11-24), so these tests drive the writer
against a fake worksheet. That is not a workaround: the four refusals
are the reason this module exists and every one of them is testable
without a live sheet.

What a live sheet would add, and what is therefore NOT proven here: that
the five prepared tabs carry the headers this writer expects. The writer
is built to refuse a mismatch rather than adapt to one, so that gap is
closed by the refusal rather than by hope - but the refusal has not been
exercised against the real tabs.
"""

from __future__ import annotations

import pytest

from collector import escalation_source as es
from collector import source_reconcile as sr
from collector import three_source_report as tsr
from collector import three_source_writer as tsw

STAGING = "1UrsKgTkWsdr64-daFd7nE4pvfFMCovRhSezYq9Guq5g"
PRODUCTION = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"


class FakeWs:
    def __init__(self, headers, rows=None, *, row_count=500):
        self.headers = list(headers)
        self.rows = [list(r) for r in (rows or [])]
        self.row_count = row_count
        self.updates = []
        self.cleared = []

    def get_values(self, rng):
        if f"A{tsr.R_HEADER}:" in rng and rng.endswith(str(tsr.R_HEADER)):
            return [self.headers]
        return [list(r) for r in self.rows]

    def update(self, values, rng):
        self.updates.append((rng, [list(v) for v in values]))
        self.rows = [list(v) for v in values]

    def batch_clear(self, ranges):
        self.cleared.extend(ranges)


class FakeBook:
    def __init__(self, sheet_id, tabs):
        self.id = sheet_id
        self.tabs = tabs

    def worksheet(self, title):
        if title not in self.tabs:
            raise KeyError(f"WorksheetNotFound: {title}")
        return self.tabs[title]


def _book(sheet_id=STAGING, **overrides):
    tabs = {}
    for spec in tsr.TABS:
        tabs[spec.title] = overrides.get(
            spec.title, FakeWs(spec.headers))
    return FakeBook(sheet_id, tabs)


# ---------------------------------------------------------------------------
# Refusal 1: the wrong workbook
# ---------------------------------------------------------------------------

def test_the_production_workbook_is_refused():
    """Writing a staging report into production is one character away."""
    with pytest.raises(tsw.ThreeSourceWriteError, match="not the "
                       "configured three-source target"):
        tsw.ThreeSourceWriter(book=_book(PRODUCTION),
                              expected_spreadsheet_id=STAGING)


def test_a_workbook_that_cannot_identify_itself_is_refused():
    class Anon:
        pass
    with pytest.raises(tsw.ThreeSourceWriteError, match="identify itself"):
        tsw.ThreeSourceWriter(book=Anon(), expected_spreadsheet_id=STAGING)


def test_the_configured_target_is_accepted():
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    assert w.target == STAGING


# ---------------------------------------------------------------------------
# Refusal 2: headers
# ---------------------------------------------------------------------------

def test_matching_headers_validate():
    ok, detail = tsw.validate_headers(list(tsr.DETAIL.headers), tsr.DETAIL)
    assert ok and detail == ""


def test_trailing_blanks_are_not_a_difference():
    ok, _ = tsw.validate_headers(
        list(tsr.DETAIL.headers) + ["", "", ""], tsr.DETAIL)
    assert ok


def test_a_reordered_header_is_named_not_adapted_to():
    """Every value one column out, every row looking plausible. This is
    the failure the writer exists to refuse."""
    swapped = list(tsr.DETAIL.headers)
    swapped[1], swapped[2] = swapped[2], swapped[1]
    ok, detail = tsw.validate_headers(swapped, tsr.DETAIL)
    assert not ok
    assert "out of position" in detail


def test_a_missing_column_is_named():
    short = [h for h in tsr.DETAIL.headers if h != "BP Ref"]
    ok, detail = tsw.validate_headers(short, tsr.DETAIL)
    assert not ok and "BP Ref" in detail


def test_an_unexpected_column_is_named():
    extra = list(tsr.DETAIL.headers) + ["Something New"]
    ok, detail = tsw.validate_headers(extra, tsr.DETAIL)
    assert not ok and "Something New" in detail


def test_a_header_mismatch_writes_nothing():
    bad = FakeWs(["wrong", "headers", "entirely"])
    book = _book(**{tsr.DETAIL.title: bad})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=False)
    result = w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert result.state == tsw.REFUSED_HEADERS
    assert bad.updates == [], "nothing may be written on a mismatch"


# ---------------------------------------------------------------------------
# Refusal 3: a missing tab
# ---------------------------------------------------------------------------

def test_a_missing_tab_is_refused_not_created():
    """The five tabs were prepared by hand. Creating one here would
    guess at a layout somebody has already decided."""
    book = FakeBook(STAGING, {})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=False)
    result = w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert result.state == tsw.REFUSED_MISSING_TAB
    assert "not created here" in result.detail


# ---------------------------------------------------------------------------
# Refusal 4: unreadable existing data
# ---------------------------------------------------------------------------

def test_an_unreadable_tab_is_refused_not_restarted():
    with pytest.raises(tsw.ThreeSourceWriteError, match="a second time"):
        tsw.merge_rows(None, [_detail_row("BP-1")], 0)


def test_a_row_with_no_key_is_refused():
    row = _detail_row("BP-1")
    row[0] = ""
    with pytest.raises(tsw.ThreeSourceWriteError, match="key column"):
        tsw.merge_rows([], [row], 0)


# ---------------------------------------------------------------------------
# Upsert, not clear-and-write
# ---------------------------------------------------------------------------

def _detail_row(key, note="first"):
    row = [""] * len(tsr.DETAIL.headers)
    row[0] = f"2026-11-23:{key}"
    row[tsr.DETAIL.headers.index("Source")] = sr.MY_WORK
    row[tsr.DETAIL.headers.index("Note")] = note
    return row


def test_a_new_row_is_appended():
    merged, appended, updated = tsw.merge_rows(
        [], [_detail_row("BP-1")], 0)
    assert (appended, updated) == (1, 0)
    assert len(merged) == 1


def test_a_rerun_of_the_same_row_changes_nothing():
    first = [_detail_row("BP-1")]
    merged, a1, u1 = tsw.merge_rows([], first, 0)
    merged2, a2, u2 = tsw.merge_rows(merged, first, 0)
    assert (a2, u2) == (0, 0)
    assert len(merged2) == 1, "a rerun must not duplicate"


def test_a_changed_row_updates_in_place():
    merged, _, _ = tsw.merge_rows([], [_detail_row("BP-1", "first")], 0)
    merged2, appended, updated = tsw.merge_rows(
        merged, [_detail_row("BP-1", "second")], 0)
    assert (appended, updated) == (0, 1)
    assert len(merged2) == 1
    assert merged2[0][tsr.DETAIL.headers.index("Note")] == "second"


def test_a_new_work_date_appends_and_keeps_the_old():
    day1 = [_detail_row("BP-1")]
    merged, _, _ = tsw.merge_rows([], day1, 0)
    row2 = _detail_row("BP-2")
    row2[1] = "2026-11-24"
    merged2, appended, _ = tsw.merge_rows(merged, [row2], 0)
    assert appended == 1
    assert len(merged2) == 2, "history is never cleared"


def test_the_writer_never_clears_a_tab():
    ws = FakeWs(tsr.DETAIL.headers)
    book = _book(**{tsr.DETAIL.title: ws})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=False)
    w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert ws.cleared == [], (
        "a 429 between a clear and a write left the Team 18 tab empty "
        "once; these tabs are never cleared")


def test_nothing_to_do_reports_unchanged():
    ws = FakeWs(tsr.DETAIL.headers, [_detail_row("BP-1")])
    book = _book(**{tsr.DETAIL.title: ws})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=False)
    result = w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert result.state == tsw.UNCHANGED
    assert ws.updates == []


# ---------------------------------------------------------------------------
# Read-back
# ---------------------------------------------------------------------------

def test_a_read_back_mismatch_is_a_partial_write():
    ws = FakeWs(tsr.DETAIL.headers)

    def lying_get(rng):
        if rng.endswith(str(tsr.R_HEADER)):
            return [ws.headers]
        return [["something", "else"]]

    book = _book(**{tsr.DETAIL.title: ws})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=False)
    ws.get_values = lying_get
    result = w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert result.state == tsw.PARTIAL
    assert result.read_back_ok is False
    assert "has never meant the values landed" in result.detail


def test_a_dry_run_sends_nothing():
    ws = FakeWs(tsr.DETAIL.headers)
    book = _book(**{tsr.DETAIL.title: ws})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=True)
    result = w.write_tab(tsr.DETAIL, [_detail_row("BP-1")])
    assert result.state == tsw.WRITTEN
    assert "DRY RUN" in result.detail
    assert ws.updates == []


def test_write_all_reports_per_tab_and_one_refusal_stops_nothing():
    bad = FakeWs(["wrong"])
    book = _book(**{tsr.ESCALATIONS.title: bad})
    w = tsw.ThreeSourceWriter(book=book,
                              expected_spreadsheet_id=STAGING,
                              dry_run=True)
    report = w.write_all({
        tsr.DETAIL.title: [_detail_row("BP-1")],
        tsr.ESCALATIONS.title: [[""] * len(es.HEADERS)],
    })
    states = {r.title: r.state for r in report.results}
    assert states[tsr.DETAIL.title] == tsw.WRITTEN
    assert states[tsr.ESCALATIONS.title] == tsw.REFUSED_HEADERS
    assert not report.ok


# ---------------------------------------------------------------------------
# Retry
# ---------------------------------------------------------------------------

def test_a_permanent_error_is_not_retried():
    calls = []

    def boom():
        calls.append(1)
        raise RuntimeError("403 PERMISSION_DENIED")

    with pytest.raises(RuntimeError):
        tsw.retry(boom, attempts=4, sleep=lambda s: None)
    assert len(calls) == 1


def test_a_transient_error_is_retried():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("429 rate limit")
        return "ok"

    assert tsw.retry(flaky, attempts=4, sleep=lambda s: None) == "ok"
    assert len(calls) == 3


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------

def test_full_row_colours_cover_every_column():
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    rows = [_detail_row("BP-1")]
    reqs = w.colour_requests(tsr.DETAIL, rows, sheet_id=7)
    assert len(reqs) == 1
    rng = reqs[0]["repeatCell"]["range"]
    assert rng["startColumnIndex"] == 0
    assert rng["endColumnIndex"] == len(tsr.DETAIL.headers), (
        "the brief asks for the FULL row, not one cell")
    assert rng["startRowIndex"] == tsr.R_DATA - 1


def test_the_header_row_is_never_recoloured():
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    reqs = w.colour_requests(tsr.DETAIL, [_detail_row("BP-1")],
                             sheet_id=7)
    assert all(r["repeatCell"]["range"]["startRowIndex"] >= tsr.R_DATA - 1
               for r in reqs)


@pytest.mark.parametrize("source, hex_colour", [
    (sr.MY_WORK, "#FCE4EC"),
    (sr.PH_DAILY_REGISTER, "#EDE7F6"),
    (sr.CENTRAL_TASK_QUEUE, "#E3F2FD"),
])
def test_each_source_gets_its_specified_colour(source, hex_colour):
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    row = _detail_row("BP-1")
    row[tsr.DETAIL.headers.index("Source")] = source
    reqs = w.colour_requests(tsr.DETAIL, [row], sheet_id=7)
    got = reqs[0]["repeatCell"]["cell"]["userEnteredFormat"][
        "backgroundColor"]
    assert got == tsw._rgb(hex_colour)


def test_a_merged_row_takes_the_my_work_colour():
    """A queue task delivered to My Work is a My Work task the queue
    happened to create; pink is the tab a lead goes to when it has not
    been updated."""
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    row = _detail_row("BP-1")
    row[tsr.DETAIL.headers.index("Source")] = \
        "MY_WORK+CENTRAL_TASK_QUEUE"
    reqs = w.colour_requests(tsr.DETAIL, [row], sheet_id=7)
    assert reqs[0]["repeatCell"]["cell"]["userEnteredFormat"][
        "backgroundColor"] == tsw._rgb("#FCE4EC")


def test_an_uncoloured_tab_gets_no_requests():
    w = tsw.ThreeSourceWriter(book=_book(),
                              expected_spreadsheet_id=STAGING)
    assert w.colour_requests(tsr.QA_0900, [[""] * 25], sheet_id=7) == []


# ---------------------------------------------------------------------------
# Newest work date first (EOD Summary)
# ---------------------------------------------------------------------------
#
# The lead opens `EOD Summary` to read YESTERDAY. Appended in arrival order
# the tab put 2026-11-25 on row 2 and 2026-11-26 below it, so the day it
# exists to report was the one you had to scroll for. Observed on the live
# Team 18 workbook on 2026-11-27.

#: The staff id column, by whichever name the live spec gives it. The tab
#: became employee-wise on 2026-12-02 and renamed `Staff ID` to
#: `Canonical Staff ID`; what these tests pin is the ORDERING, so they
#: follow the spec rather than naming a column that can be renamed again.
_STAFF_COL = ("Canonical Staff ID"
              if "Canonical Staff ID" in tsr.EOD_SUMMARY.headers
              else "Staff ID")


def _eod_row(work_date: str, staff_id: int) -> list:
    row = [""] * len(tsr.EOD_SUMMARY.headers)
    row[tsr.EOD_SUMMARY.key_index] = f"{work_date}:{staff_id}"
    row[tsr.EOD_SUMMARY.headers.index("Work Date")] = work_date
    row[tsr.EOD_SUMMARY.headers.index(_STAFF_COL)] = str(staff_id)
    return row


def test_the_eod_summary_tab_is_ordered_newest_work_date_first():
    assert tsr.EOD_SUMMARY.newest_first_column == "Work Date"
    rows = [_eod_row("2026-11-25", 122), _eod_row("2026-11-25", 85),
            _eod_row("2026-11-26", 122), _eod_row("2026-11-26", 85)]
    merged, _, _ = tsw.merge_rows(
        [], rows, tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    dates = [r[tsr.EOD_SUMMARY.headers.index("Work Date")] for r in merged]
    assert dates == ["2026-11-26", "2026-11-26",
                     "2026-11-25", "2026-11-25"], dates


def test_the_order_within_one_work_date_is_not_shuffled():
    """A stable sort: the employee order a reader is used to holds."""
    rows = [_eod_row("2026-11-26", 122), _eod_row("2026-11-26", 85),
            _eod_row("2026-11-26", 325)]
    merged, _, _ = tsw.merge_rows(
        [], rows, tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    ids = [r[tsr.EOD_SUMMARY.headers.index(_STAFF_COL)] for r in merged]
    assert ids == ["122", "85", "325"], ids


def test_a_row_with_no_work_date_sorts_last_not_first():
    """An undated row must never displace the day the tab is opened for."""
    rows = [_eod_row("", 9), _eod_row("2026-11-26", 122)]
    merged, _, _ = tsw.merge_rows(
        [], rows, tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert merged[0][tsr.EOD_SUMMARY.headers.index("Work Date")] \
        == "2026-11-26"


def test_yesterday_leads_even_when_it_arrives_after_the_older_day():
    """The real shape: 11-25 written first, 11-26 appended the next day."""
    day1, _, _ = tsw.merge_rows(
        [], [_eod_row("2026-11-25", 122)], tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    both, appended, _ = tsw.merge_rows(
        day1, [_eod_row("2026-11-26", 122)], tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert appended == 1, "history is never cleared"
    assert both[0][tsr.EOD_SUMMARY.headers.index("Work Date")] \
        == "2026-11-26"


def test_an_unordered_tab_keeps_arrival_order():
    """Only tabs that ask for it are reordered. DETAIL must not move."""
    assert tsr.DETAIL.newest_first_index is None
    merged, _, _ = tsw.merge_rows(
        [], [_detail_row("BP-2"), _detail_row("BP-1")], 0)
    assert [r[0] for r in merged] == ["2026-11-23:BP-2", "2026-11-23:BP-1"]


def test_a_reorder_alone_is_written_not_reported_unchanged():
    """Otherwise the tab stays in the old order until a row changes."""
    out_of_order = [_eod_row("2026-11-25", 122), _eod_row("2026-11-26", 122)]
    book = _book(**{tsr.EOD_SUMMARY.title: FakeWs(
        tsr.EOD_SUMMARY.headers, out_of_order)})
    w = tsw.ThreeSourceWriter(book=book, expected_spreadsheet_id=STAGING,
                              dry_run=False)
    result = w.write_tab(tsr.EOD_SUMMARY, list(out_of_order))
    assert result.state == tsw.WRITTEN, result.detail
    assert (result.rows_appended, result.rows_updated) == (0, 0),         "no row changed: the write happened purely to fix the order"
    written = book.worksheet(tsr.EOD_SUMMARY.title).rows
    assert written[0][tsr.EOD_SUMMARY.headers.index("Work Date")]         == "2026-11-26"


# -- date banding on EOD Summary -----------------------------------------
#
# The lead's question on a 27-column, append-only tab is "where does
# yesterday end". These are unit tests on the request builder: it is a
# pure function of the rows, so no sheet is needed to pin its behaviour.

def _summary_rows(*pairs):
    """Minimal EOD Summary rows: (row key, work date) per row."""
    idx_key = tsr.EOD_SUMMARY.key_index
    idx_day = tsr.EOD_SUMMARY.headers.index("Work Date")
    rows = []
    for key, day in pairs:
        r = [""] * len(tsr.EOD_SUMMARY.headers)
        r[idx_key], r[idx_day] = key, day
        rows.append(r)
    return rows


def _ranges(reqs):
    return [(r["repeatCell"]["range"]["startRowIndex"],
             r["repeatCell"]["range"]["endRowIndex"]) for r in reqs]


def _colours(reqs):
    return [r["repeatCell"]["cell"]["userEnteredFormat"]["backgroundColor"]
            for r in reqs]


def test_one_band_per_date_not_per_row():
    """Contiguous rows of a date become ONE request. The tab grows a row
    per employee per day, so per-row requests would be hundreds of them
    for a handful of blocks."""
    rows = _summary_rows(("a", "2026-11-30"), ("b", "2026-11-30"),
                         ("c", "2026-11-30"), ("d", "2026-11-27"),
                         ("e", "2026-11-27"))
    reqs = tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 99)
    assert len(reqs) == 2, _ranges(reqs)
    # R_DATA is 1-based and the API is 0-based: the first block starts at
    # R_DATA - 1 and the header row is never touched.
    assert _ranges(reqs) == [(tsr.R_DATA - 1, tsr.R_DATA + 2),
                             (tsr.R_DATA + 2, tsr.R_DATA + 4)]
    assert all(r["repeatCell"]["range"]["sheetId"] == 99 for r in reqs)


def test_adjacent_dates_never_share_a_colour():
    """The whole point: a boundary a lead can see."""
    rows = _summary_rows(*[(str(i), "2026-11-%02d" % (30 - i))
                           for i in range(len(tsr.DATE_BAND_COLOURS))])
    cols = _colours(tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 1))
    for a, b in zip(cols, cols[1:]):
        assert a != b, cols


def test_the_whole_row_is_tinted_not_one_cell():
    rows = _summary_rows(("a", "2026-11-30"))
    rng = tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 1)[0]["repeatCell"]
    assert rng["range"]["startColumnIndex"] == 0
    assert rng["range"]["endColumnIndex"] == len(tsr.EOD_SUMMARY.headers)


def test_a_date_keeps_its_colour_wherever_it_appears():
    """Colour follows the DATE, not the block's position, so a date split
    across two blocks reads as one date rather than two."""
    rows = _summary_rows(("a", "2026-11-30"), ("b", "2026-11-27"),
                         ("c", "2026-11-30"))
    cols = _colours(tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 1))
    assert len(cols) == 3
    assert cols[0] == cols[2] != cols[1]


def test_a_row_with_no_date_is_left_alone():
    """Tinting it would imply it belongs to a date it does not."""
    rows = _summary_rows(("a", "2026-11-30"), ("b", ""), ("c", "2026-11-27"))
    reqs = tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 1)
    assert _ranges(reqs) == [(tsr.R_DATA - 1, tsr.R_DATA),
                             (tsr.R_DATA + 1, tsr.R_DATA + 2)]


def test_only_a_date_banded_tab_is_banded():
    """Three-Source Task Detail is not keyed by date and must be left to
    its source colours."""
    assert tsr.EOD_SUMMARY.date_banded
    rows = _summary_rows(("a", "2026-11-30"))
    for spec in tsr.TABS:
        if not spec.date_banded:
            assert tsw.date_band_requests(spec, rows, 1) == [], spec.title


def test_no_sheet_id_means_no_request():
    """A worksheet that cannot identify itself is not guessed at."""
    rows = _summary_rows(("a", "2026-11-30"))
    assert tsw.date_band_requests(tsr.EOD_SUMMARY, rows, None) == []


# -- the SCHEDULED path actually applies the bands -----------------------
#
# The builder being correct proves nothing about the 09:00 job: what
# matters is that write_tab issues the requests when it writes. The shared
# FakeWs has no `id`, so banding is inert in every other test here - these
# two give it one on purpose.

class _BandWs(FakeWs):
    id = 4242


class _RecordingBook(FakeBook):
    def __init__(self, *a, boom=False, **kw):
        super().__init__(*a, **kw)
        self.batches = []
        self.boom = boom

    def batch_update(self, body):
        self.batches.append(body)
        if self.boom:
            raise RuntimeError("APIError: [500]: backend error")
        return {}


def _band_writer(on_tab=(), *, boom=False):
    ws = _BandWs(tsr.EOD_SUMMARY.headers, on_tab)
    book = _RecordingBook(STAGING, {tsr.EOD_SUMMARY.title: ws}, boom=boom)
    return tsw.ThreeSourceWriter(book=book,
                                 expected_spreadsheet_id=STAGING,
                                 dry_run=False), book


def test_a_live_write_applies_the_date_bands():
    """What the scheduled 09:00 run does every morning: new rows land and
    the bands are re-sent in the same write."""
    w, book = _band_writer()
    rows = _summary_rows(("2026-12-01:1", "2026-12-01"),
                         ("2026-12-01:2", "2026-12-01"),
                         ("2026-11-30:1", "2026-11-30"))
    result = w.write_tab(tsr.EOD_SUMMARY, rows)
    assert result.state == tsw.WRITTEN, result.detail
    assert len(book.batches) == 1, "the bands were never sent"
    reqs = book.batches[0]["requests"]
    assert len(reqs) == 2, _ranges(reqs)
    assert "2 date band(s)" in result.detail, result.detail


def test_a_dry_run_sends_no_colour():
    """A dry run must stay readable as 'nothing reached Google'."""
    ws = _BandWs(tsr.EOD_SUMMARY.headers, [])
    book = _RecordingBook(STAGING, {tsr.EOD_SUMMARY.title: ws})
    w = tsw.ThreeSourceWriter(book=book, expected_spreadsheet_id=STAGING,
                              dry_run=True)
    w.write_tab(tsr.EOD_SUMMARY, _summary_rows(("a", "2026-12-01")))
    assert book.batches == []


def test_a_colour_failure_does_not_fail_the_write(monkeypatch):
    """The values are written and read back before the colouring runs. A
    tint is how the tab reads, not what it says, so losing it must not
    turn a good write into a failed one - but it must be SAID."""
    monkeypatch.setattr(tsw, "retry",
                        lambda fn, **kw: fn())      # no backoff in a test
    w, book = _band_writer(boom=True)
    result = w.write_tab(tsr.EOD_SUMMARY,
                         _summary_rows(("2026-12-01:1", "2026-12-01")))
    assert result.state == tsw.WRITTEN, result.detail
    assert result.read_back_ok
    assert "DATE BANDING NOT APPLIED" in result.detail, result.detail
    assert "RuntimeError" in result.detail, result.detail


# -- date_bands: the shared core, used by the 15-00 tab too --------------

def test_date_bands_honours_another_tabs_geometry():
    """`15-00 EOD Validation` has its own width and its own first data
    row and is not one of tsr.TABS. It shares the builder rather than
    growing a second implementation of the same idea."""
    rows = [["2026-12-01", "x"], ["2026-11-30", "y"]]
    reqs = tsw.date_bands(rows, sheet_id=7, date_index=0, width=23,
                          first_row=5)
    rng = [r["repeatCell"]["range"] for r in reqs]
    assert [(r["startRowIndex"], r["endRowIndex"]) for r in rng] == [
        (4, 5), (5, 6)]
    assert all(r["endColumnIndex"] == 23 for r in rng)
    assert all(r["sheetId"] == 7 for r in rng)


def test_reset_rows_clears_stale_tints_first():
    """That writer PADS its range with blank rows to blank a longer
    previous block. Without the reset those rows keep the tint of the
    date that used to be there and read as an empty date block."""
    rows = [["2026-12-01"], [""], [""]]
    reqs = tsw.date_bands(rows, sheet_id=1, date_index=0, width=23,
                          first_row=5, reset_rows=3)
    first = reqs[0]["repeatCell"]
    assert (first["range"]["startRowIndex"],
            first["range"]["endRowIndex"]) == (4, 7), "reset covers the pad"
    assert first["cell"]["userEnteredFormat"]["backgroundColor"] == {
        "red": 1.0, "green": 1.0, "blue": 1.0}
    # and the real date is tinted on top of the cleared range
    assert len(reqs) == 2
    assert (reqs[1]["repeatCell"]["range"]["startRowIndex"],
            reqs[1]["repeatCell"]["range"]["endRowIndex"]) == (4, 5)


def test_no_reset_is_requested_when_none_is_asked_for():
    """EOD Summary is append-only and never pads, so its behaviour is
    unchanged: the first request is a real band, not a wipe."""
    reqs = tsw.date_bands([["2026-12-01"]], sheet_id=1, date_index=0,
                          width=5, first_row=5)
    assert len(reqs) == 1
    assert reqs[0]["repeatCell"]["cell"]["userEnteredFormat"][
        "backgroundColor"] != {"red": 1.0, "green": 1.0, "blue": 1.0}


def test_both_tabs_use_the_same_palette():
    """A different colour per tab for the same date would be worse than
    no colour: the lead would read it as a difference in the data."""
    rows = _summary_rows(("a", "2026-12-01"), ("b", "2026-11-30"))
    summary = _colours(tsw.date_band_requests(tsr.EOD_SUMMARY, rows, 1))
    fifteen = _colours(tsw.date_bands(
        [["2026-12-01"], ["2026-11-30"]], sheet_id=1, date_index=0,
        width=23, first_row=5))
    assert summary == fifteen


# -- the write path removes a superseded placeholder --------------------
#
# The `:NONE` placeholder belongs to the PER-CARD tab, and since
# 2026-12-02 that tab is `EOD Card Detail`: `EOD Summary` is employee-wise
# and an employee's key is the same whether they filed nothing or twenty,
# so it has no placeholder to supersede. These tests follow the behaviour
# to the spec that owns it; the assertions are unchanged.

CARD_TAB = tsr.EOD_CARD_DETAIL


def _card_rows(*keys):
    rows = []
    for k in keys:
        r = [""] * len(CARD_TAB.headers)
        r[0] = k
        r[CARD_TAB.headers.index("Work Date")] = k.split(":")[0]
        rows.append(r)
    return rows


def _card_writer(on_tab=()):
    ws = _BandWs(CARD_TAB.headers, on_tab)
    book = _RecordingBook(STAGING, {CARD_TAB.title: ws})
    return tsw.ThreeSourceWriter(book=book,
                                 expected_spreadsheet_id=STAGING,
                                 dry_run=False), book, ws


def test_a_write_removes_a_placeholder_a_card_has_superseded():
    on_tab = _card_rows("2026-11-30:96:NONE")
    w, book, _ws = _card_writer(on_tab)
    result = w.write_tab(CARD_TAB, _card_rows("2026-11-30:96:5144"))
    assert result.state == tsw.WRITTEN, result.detail
    keys = [r[0] for r in book.tabs[CARD_TAB.title].rows]
    assert keys == ["2026-11-30:96:5144"], keys
    assert "1 superseded placeholder(s) removed" in result.detail


def test_the_stranded_tail_is_cleared_when_the_block_shrinks():
    """`ws.update` writes only the range it is given. Without clearing the
    tail the removed row would still be sitting below the new block and
    read as a duplicate - the exact contradiction being fixed."""
    #: The tab already holds the contradiction - placeholder AND card -
    #: so dropping the placeholder leaves fewer rows than were there.
    on_tab = _card_rows("2026-11-30:96:NONE", "2026-11-30:96:5144",
                        "2026-11-30:79:5135")
    w, _book, ws = _card_writer(on_tab)
    w.write_tab(CARD_TAB, _card_rows("2026-11-30:96:5144"))
    assert ws.cleared, "a shrinking block cleared nothing"
    assert len(ws.rows) == 2, [r[0] for r in ws.rows]


def test_a_run_that_adds_nothing_still_does_the_cleanup():
    """The cleanup is owed even when no row was added or changed. An
    UNCHANGED return would leave both answers on the tab."""
    on_tab = _card_rows("2026-11-30:96:NONE", "2026-11-30:96:5144")
    w, _book, _ws = _card_writer(on_tab)
    result = w.write_tab(CARD_TAB, _card_rows("2026-11-30:96:5144"))
    assert result.state == tsw.WRITTEN, result.detail
    assert "superseded placeholder" in result.detail
