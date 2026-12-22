"""What a publish COSTS Google, counted request by request.

The 2026-12-07 evening publish died on its first read because this project
spent twenty-one read requests a run on questions that two answer. These tests
pin the new bill, so a future convenience - one more `worksheet(tab)`, one more
metadata fetch inside a loop - fails here instead of in the 17:55 log.

`FakeBook` stands in for a gspread `Spreadsheet` and records every call. No
credential, no network.
"""
from __future__ import annotations

import pytest

from collector import sheets_quota as sq
from collector import sheets_writer as sw

#: Row 1-4 are title, banner, group bar and headers; data starts at row 5.
HEADER_ROW = 4


@pytest.fixture(autouse=True)
def _ledger_in_a_sandbox(tmp_path, monkeypatch):
    """Keep the suite out of the OPERATIONAL read ledger.

    `GspreadSheets` defaults to the real one under LOCALAPPDATA, so before
    this fixture existed a full test run spent ~60 reads in the live ledger and
    the next real publish dutifully held itself back for fifty seconds. A
    suite that writes operational state is the same class of mistake as a
    fixture BP Ref in a live log.
    """
    monkeypatch.setenv("EBAY_EOD_STATE_DIR", str(tmp_path))


def test_the_suite_never_writes_the_operational_ledger(tmp_path):
    """The fixture above, asserted rather than assumed."""
    import os
    assert os.environ.get("EBAY_EOD_STATE_DIR") == str(tmp_path)
    assert sq.default_ledger().parent == tmp_path
    assert sq.default_lock().parent == tmp_path


class FakeBook:
    """Records each request a run makes, the way the real client would receive it."""

    def __init__(self, grids=None, filters=None, fail_first=0):
        self.calls: list[str] = []
        self.grids = grids or {}
        self.filters = filters or {}
        self.updates: list[tuple[str, list[list]]] = []
        self.clears: list[str] = []
        self.fail_first = fail_first          # how many reads raise 429 first
        self.refusals = 0

    # -- reads ---------------------------------------------------------------
    def _maybe_refuse(self):
        if self.refusals < self.fail_first:
            self.refusals += 1
            raise Quota429()

    def fetch_sheet_metadata(self, params=None):
        self.calls.append("metadata")
        self._maybe_refuse()
        return {"sheets": [
            {"properties": {"title": tab, "sheetId": 100 + n},
             "basicFilter": self.filters.get(tab, {})}
            for n, tab in enumerate(sw.TABS)]}

    def values_batch_get(self, ranges, params=None):
        self.calls.append("batchGet(%d)" % len(ranges))
        self._maybe_refuse()
        return {"valueRanges": [{"values": self.grids.get(sw._tab_of(r), [])}
                                for r in ranges]}

    def values_get(self, a1_range, params=None):
        self.calls.append("get(%s)" % a1_range)
        self._maybe_refuse()
        return {"values": self.grids.get(sw._tab_of(a1_range), [])}

    # -- writes --------------------------------------------------------------
    def values_update(self, a1_range, params=None, body=None):
        self.calls.append("update(%s)" % a1_range)
        self.updates.append((a1_range, (body or {}).get("values")))
        return {"updatedRange": a1_range}

    def values_clear(self, a1_range):
        self.calls.append("clear(%s)" % a1_range)
        self.clears.append(a1_range)
        return {"clearedRange": a1_range}

    def batch_update(self, body):
        self.calls.append("batchUpdate")
        return {"replies": [{}]}


class Quota429(Exception):
    def __init__(self):
        self.response = type("R", (), {"status_code": 429, "headers": {}})()
        super().__init__("[429]: Quota exceeded for quota metric 'Read requests'")


class Client:
    def __init__(self, book):
        self.book = book

    def open_by_key(self, key):
        return self.book


def rows(tab, count, *, first=5):
    """A grid with `count` data rows under four rows of furniture."""
    width = sw.TABS[tab]
    furniture = [["title"] + [""] * (width - 1) for _ in range(first - 1)]
    return furniture + [["2026-12-07"] + ["x"] * (width - 1) for _ in range(count)]


def api(book, **kw):
    kw.setdefault("budget", None)
    kw.setdefault("sleep", lambda s: None)
    return sw.GspreadSheets(Client(book), "SHEET", **kw)


def reads(book) -> list[str]:
    return [c for c in book.calls
            if c.startswith(("metadata", "batchGet", "get("))]


# --- the bill ---------------------------------------------------------------------------------

def test_opening_the_spreadsheet_costs_nothing():
    """gspread 6 resolves a key lazily; a request here would be a free read spent."""
    book = FakeBook()
    api(book)
    assert book.calls == []


def test_a_whole_run_of_questions_costs_two_reads():
    book = FakeBook(grids={t: rows(t, 9) for t in sw.TABS})
    client = api(book)
    client.prefetch()

    # Everything a publish asks, after the prefetch:
    for tab in sw.TABS:
        assert client.last_row(tab) == 13            # 4 furniture + 9 data
    for tab, row, col, old, _new in sw.HEADER_FIXES:
        client.read_cell(tab, row, col)
    for tab in sw.TABS:
        client.filter_criteria(tab)

    assert reads(book) == ["metadata", "batchGet(6)"]
    assert client.reads == 2


def test_the_old_shape_would_have_cost_twenty_one_and_that_is_why_this_exists():
    """Arithmetic, recorded: 1 open + 6x(metadata+grid) + 6 metadata + 4 cells + 1 cell."""
    per_tab_metadata_and_grid = 2 * len(sw.TABS)
    filter_metadata = len(sw.TABS)
    header_cells = len(sw.HEADER_FIXES)
    rules_cell = 1
    old = 1 + per_tab_metadata_and_grid + filter_metadata + header_cells + rules_cell
    assert old == 24                       # and 21 of them on the five written tabs
    assert old > 10 * 2                    # the new bill is an order of magnitude less


def test_a_publish_plus_its_read_back_stays_inside_three_reads():
    """Two before the writes, one after. The whole run's read budget."""
    book = FakeBook(grids={t: rows(t, 9) for t in sw.TABS})
    client = api(book)
    client.prefetch()
    client.values_update("'Daily Overview'!A5:P13", [["x"] * 16] * 9)
    book.grids["Daily Overview"] = rows("Daily Overview", 9)
    assert client.verify({"Daily Overview": 9}) == []
    assert client.reads == 3


def test_the_prefetch_reports_what_it_found():
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 3)})
    client = api(book)
    got = client.prefetch(["Daily Overview"])
    assert got["rows"] == {"Daily Overview": 7}
    assert got["reads"] == 2


def test_a_tab_nobody_prefetched_is_read_once_not_in_a_second_batch():
    book = FakeBook(grids={t: rows(t, 2) for t in sw.TABS})
    client = api(book)
    client.prefetch(["Daily Overview"])
    assert client.last_row("Rules & Access") == 6
    assert reads(book)[-1].startswith("get(")
    assert client.reads == 3


def test_an_unknown_tab_is_never_asked_for():
    book = FakeBook()
    client = api(book)
    client.prefetch(["Daily Overview", "READ ME FIRST"])
    assert book.calls[-1] == "batchGet(1)"


# --- the cache is honest ----------------------------------------------------------------------

def test_a_written_tab_is_not_served_from_the_cache_that_predates_the_write():
    """A stale read here is how a shorter write leaves yesterday's rows behind."""
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 9)})
    client = api(book)
    client.prefetch(["Daily Overview"])
    assert client.last_row("Daily Overview") == 13
    client.values_update("'Daily Overview'!A5:P9", [["x"] * 16] * 5)
    book.grids["Daily Overview"] = rows("Daily Overview", 5)
    assert client.last_row("Daily Overview") == 9        # re-read, not remembered
    assert reads(book)[-1].startswith("get(")


def test_a_clear_also_invalidates_the_tab():
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 9)})
    client = api(book)
    client.prefetch(["Daily Overview"])
    client.last_row("Daily Overview")
    client.values_clear("'Daily Overview'!A10:P13")
    assert "Daily Overview" in client.stale


def test_header_cells_come_from_the_same_batch_as_the_row_counts():
    """Row 1 of the range, not row 5: one block answers both questions."""
    grid = rows("Assigned Tasks", 2)
    grid[HEADER_ROW - 1][10] = "Task State at 09:00"
    book = FakeBook(grids={"Assigned Tasks": grid})
    client = api(book)
    client.prefetch(["Assigned Tasks"])
    assert client.read_cell("Assigned Tasks", 4, 11) == "Task State at 09:00"
    assert client.read_cell("Assigned Tasks", 4, 12) == ""       # empty, not an error
    assert client.read_cell("Assigned Tasks", 999, 1) == ""      # past the data
    assert client.reads == 2


def test_the_four_approved_header_renames_still_need_no_extra_read():
    grid = rows("Assigned Tasks", 1)
    grid[HEADER_ROW - 1][10] = "Task State at 09:00"
    grid[HEADER_ROW - 1][11] = "09:00 Snapshot At"
    recon = rows("Task Reconciliation", 1)
    recon[HEADER_ROW - 1][6] = "09:00 Assigned?"
    recon[HEADER_ROW - 1][9] = "Submitted by 17:45?"
    book = FakeBook(grids={"Assigned Tasks": grid, "Task Reconciliation": recon})
    client = api(book)
    client.prefetch(["Assigned Tasks", "Task Reconciliation"])
    report = sw.fix_headers(client)
    assert client.reads == 2
    assert len([line for line in report if "->" in line]) == 4


# --- the read-back ----------------------------------------------------------------------------

def test_the_read_back_is_a_FRESH_read_not_the_cache():
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 9)})
    client = api(book)
    client.prefetch(["Daily Overview"])
    before = len(reads(book))
    client.verify({"Daily Overview": 9})
    assert len(reads(book)) == before + 1
    assert reads(book)[-1].startswith("batchGet")


def test_the_read_back_catches_a_sheet_that_does_not_hold_what_was_sent():
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 4)})
    client = api(book)
    problems = client.verify({"Daily Overview": 9})
    assert problems == ["Daily Overview holds 4 data row(s), 9 were written"]


def test_the_read_back_of_nothing_asks_nothing():
    book = FakeBook()
    assert api(book).verify({}) == []
    assert book.calls == []


# --- the 429, at the client ---------------------------------------------------------------------

def test_a_429_on_the_prefetch_is_retried_and_the_run_continues():
    """2026-12-07: the FIRST read was refused and the whole report was lost."""
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 3)},
                    fail_first=2)
    lines = []
    client = api(book, sleep=lambda s: None, log=lines.append)
    got = client.prefetch(["Daily Overview"])
    assert got["rows"] == {"Daily Overview": 7}
    assert book.refusals == 2
    assert any("refused" in line for line in lines)


def test_a_refusal_that_never_clears_raises_QuotaExhausted_and_writes_nothing():
    book = FakeBook(fail_first=99)
    client = api(book, attempts=3, sleep=lambda s: None)
    with pytest.raises(sq.QuotaExhausted, match="NOT written"):
        client.prefetch(["Daily Overview"])
    assert book.updates == [] and book.clears == []


def test_a_non_quota_failure_is_not_retried_at_the_client_either():
    class Forbidden(Exception):
        def __init__(self):
            self.response = type("R", (), {"status_code": 403, "headers": {}})()
            super().__init__("[403]: The caller does not have permission")

    class Rude(FakeBook):
        def fetch_sheet_metadata(self, params=None):
            self.calls.append("metadata")
            raise Forbidden()

    book = Rude()
    with pytest.raises(Forbidden):
        api(book, sleep=lambda s: None).prefetch(["Daily Overview"])
    assert book.calls == ["metadata"]


def test_reads_are_paced_through_the_shared_ledger(tmp_path):
    """The ledger is what stops this project being the burst that tips the bucket."""
    waits = []
    ledger = sq.ReadBudget(tmp_path / "ledger.json", limit=1, window=60.0,
                           max_wait=3.0, now=lambda: 1000.0)
    book = FakeBook(grids={"Daily Overview": rows("Daily Overview", 1)})
    client = api(book, budget=ledger, sleep=waits.append)
    client.prefetch(["Daily Overview"])
    assert waits == [3.0]              # the second of the two reads had to wait


# --- the range parsing the cache correction depends on ----------------------------------------

def test_a_column_letter_round_trips():
    for index in (1, 16, 18, 26, 27, 45, 52, 702, 703):
        assert sw.column_index(sw.column_letter(index)) == index


def test_a_single_cell_range_is_recognised_on_a_tab_whose_name_has_an_ampersand():
    assert sw.single_cell("'Activity & EOD'!R4") == (4, 18)
    assert sw.single_cell("'Assigned Tasks'!K4") == (4, 11)
    assert sw.single_cell("B7") == (7, 2)


def test_a_BLOCK_range_is_never_mistaken_for_one_cell():
    """Patching a cached cell when a whole block was written would leave
    `last_row` answering from a grid the sheet no longer has - which is how
    yesterday's rows survive under today's."""
    for block in ("'Assigned Tasks'!A5:P72", "'Daily Overview'!A5:P11",
                  "A1:A", "'Rules & Access'!A5:D33"):
        assert sw.single_cell(block) is None


def test_a_range_that_is_not_a_cell_reference_is_not_treated_as_one():
    for odd in ("'Assigned Tasks'!", "'Assigned Tasks'!4", "'Assigned Tasks'!K",
                "'Assigned Tasks'!K4K", ""):
        assert sw.single_cell(odd) is None


def test_a_tab_name_containing_an_ampersand_survives_the_round_trip():
    assert sw._tab_of(sw.grid_range("Activity & EOD")) == "Activity & EOD"
    assert sw._tab_of(sw.a1("Activity & EOD", 5, 10, 18)) == "Activity & EOD"


def test_writes_are_counted_but_not_paced_against_the_read_budget(tmp_path):
    """Writes spend a different per-user quota; pacing them would slow a run for nothing."""
    ledger = sq.ReadBudget(tmp_path / "ledger.json", limit=1, now=lambda: 1000.0)
    book = FakeBook()
    client = api(book, budget=ledger, sleep=lambda s: None)
    for n in range(5):
        client.values_update("'Daily Overview'!A%d:P%d" % (n + 5, n + 5), [["x"]])
    assert client.writes == 5 and client.reads == 0
