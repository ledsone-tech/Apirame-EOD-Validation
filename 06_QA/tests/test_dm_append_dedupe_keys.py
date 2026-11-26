"""An append-only tab must dedupe on what identifies its rows.

The defect this file pins
-------------------------
`DmSheetWriter.append_rows` read ONE column to decide what was already on
the tab, and that column was always column A. Three of the four append-only
tabs carry their own id there, so column A was right for them:

    Escalation History           A = Escalation ID
    Daily Archive Index          A = Run Key
    Late Arrival Reconciliation  A = Arrival ID

`Source Health` does not. Its column A is the **work date**, which every
source row of that date shares. So the first run of a date put the date in
column A, and every later run of the same date found it there and appended
**nothing**:

* the 09:00 run writes its source states;
* the 15:00 run on the same date writes none, because 09:00 already claimed
  the date;
* a recovery run after a 429 writes none either.

The 15:00 source health is exactly the evidence that says whether the 15:00
reading can be trusted, and it was being discarded with no error and no
warning - `append_rows` returned 0 and the run carried on reporting OK.
That is the same shape as the 2026-11-18 incident: a write that Google
accepted, a number that looked like a reading, and no reading behind it.

It is also the thing the requirement's history rules ask for in so many
words - *prevent duplicate records on repeated runs*, and *prevent one
checkpoint from overwriting another checkpoint's results*. A suppressed
append is the second of those.

Nothing here touches Google. The worksheet is a fake.
"""

from __future__ import annotations


import pytest

from collector import dm_workbook as dw
from collector import dm_writer as dwr


# --------------------------------------------------------------------------
# the fake
# --------------------------------------------------------------------------

class FakeWs:
    """Enough of a gspread worksheet for `append_rows`.

    `get_values` honours the column span of the requested range, because
    that span is the whole point of the fix: a key over two columns has to
    read two columns.
    """

    def __init__(self, title: str, width: int):
        self.title = title
        self.width = width
        self.rows: list[list[str]] = []
        self.row_count = 500
        self.col_count = width

    # -- reads -----------------------------------------------------------

    def col_values(self, n: int) -> list[str]:
        return [r[n - 1] if len(r) >= n else "" for r in self.rows]

    def get_values(self, rng: str) -> list[list[str]]:
        end = rng.split(":")[1]
        letters = "".join(c for c in end if c.isalpha())
        span = 0
        for ch in letters:
            span = span * 26 + (ord(ch) - 64)
        return [[(r[i] if len(r) > i else "") for i in range(span)]
                for r in self.rows]

    # -- writes ----------------------------------------------------------

    def append_rows(self, rows, value_input_option=None):
        self.rows.extend([list(r) for r in rows])

    def update(self, *a, **k):                           # pragma: no cover
        raise AssertionError("append_rows must not call update")

    def batch_clear(self, *a, **k):                      # pragma: no cover
        raise AssertionError("an append-only tab must never be cleared")


class FakeBook:
    def __init__(self):
        self.id = "1-DM-BOOK-FOR-TESTS-000000000"
        self.sheets: dict[str, FakeWs] = {}

    def worksheet(self, title: str) -> FakeWs:
        if title not in self.sheets:
            self.sheets[title] = FakeWs(title, len(dw.spec(title).headers))
        return self.sheets[title]


@pytest.fixture
def writer(monkeypatch):
    """A live-mode writer with both production guards stubbed out.

    The guards are tested elsewhere; stubbing them here keeps these tests
    about the dedupe key and keeps them offline. Same shape as the fixture
    in `test_dm_history_preservation.py`.
    """
    from collector import team_profile as tp

    monkeypatch.setattr(dwr.wg, "assert_target", lambda b, p: "FAKE_TARGET")
    monkeypatch.setattr(dwr, "is_activated", lambda p: (True, ""))
    book = FakeBook()
    return dwr.DmSheetWriter(book=book, profile=tp.DM, dry_run=False), book


# --------------------------------------------------------------------------
# the key each tab is actually identified by
# --------------------------------------------------------------------------

def test_the_three_id_keyed_tabs_still_dedupe_on_column_a():
    """Snapshot-pinned against the headers, not retyped from memory."""
    for title, heading in (("Escalation History", "Escalation ID"),
                           ("Daily Archive Index", "Run Key"),
                           ("Late Arrival Reconciliation", "Arrival ID")):
        assert dw.spec(title).headers[0] == heading, title
        assert dw.dedupe_key(title) == (1,), title


def test_source_health_is_keyed_on_all_four_identifying_columns():
    """Column A alone is the work date, which every row of a date shares.

    `Source` alone is not enough either: one run writes sixteen rows
    reading `My Work sheet`, told apart only by `Scope`. And `Checked At`
    is what tells the 09:00 reading from the 15:00 one.
    """
    headers = dw.spec("Source Health").headers
    assert headers[0] == "Work Date"
    assert headers[1] == "Checked At"
    assert headers[2] == "Source"
    assert headers[3] == "Scope"
    assert dw.dedupe_key("Source Health") == (1, 2, 3, 4)


def test_every_append_only_tab_has_a_key_and_the_key_fits_the_tab():
    for title in dw.APPEND_ONLY_TABS:
        cols = dw.dedupe_key(title)
        assert cols, title
        assert max(cols) <= len(dw.spec(title).headers), title


# --------------------------------------------------------------------------
# the behaviour the key exists for
# --------------------------------------------------------------------------

#: The shape `run_dm_checkpoint` actually appends: `Scope` is what tells
#: the sixteen `My Work sheet` rows of one run apart, and `Checked At` is
#: what tells the 09:00 run from the 15:00 one.
AT_0900 = "2026-11-26T09:00:30+05:30"
AT_1500 = "2026-11-26T15:00:30+05:30"


def _health(work_date: str, checked_at: str, source: str, scope: str,
            state: str = "OK") -> list[str]:
    return [work_date, checked_at, source, scope, state,
            "2026-11-26T08:59:00+05:30", ""]


def _morning_block(work_date: str, checked_at: str) -> list[list[str]]:
    """One run's rows, in the runner's own shape: one per sheet, then the
    database reads."""
    rows = [_health(work_date, checked_at, "My Work sheet", f"staff {n}")
            for n in (51, 52, 53)]
    rows.append(_health(work_date, checked_at, "staging_ai",
                        "person_board_post"))
    return rows


def test_one_runs_sixteen_sheet_rows_are_all_appended(writer):
    """`Source` is the same on every one of them. A key that stopped at
    `Source` would have kept one sheet and dropped the rest."""
    w, book = writer
    rows = [_health("2026-11-26", AT_0900, "My Work sheet", f"staff {n}")
            for n in range(51, 67)]
    assert len(rows) == 16
    assert w.append_rows("Source Health", rows) == 16
    assert w.append_rows("Source Health", rows) == 0
    assert len(book.sheets["Source Health"].rows) == 16


def test_the_1500_run_still_records_source_health_after_the_0900_run(writer):
    """The defect. Both checkpoints report on the same work date."""
    w, book = writer
    assert w.append_rows(
        "Source Health", _morning_block("2026-11-26", AT_0900)) == 4

    afternoon = _morning_block("2026-11-26", AT_1500)
    afternoon.append(_health("2026-11-26", AT_1500,
                             "DM Dashboard eod.daily_reports", "16 members"))
    assert w.append_rows("Source Health", afternoon) == 5, (
        "the 15:00 run's source states were dropped because the 09:00 run "
        "had already put this work date in column A")
    assert len(book.sheets["Source Health"].rows) == 9


def test_a_source_that_answered_at_0900_and_failed_at_1500_is_visible(writer):
    """The reason `Checked At` is in the key at all.

    A key that collapsed the two readings would keep the 09:00 OK and
    silently drop the 15:00 failure - the one row a lead needs to see.
    """
    w, book = writer
    w.append_rows("Source Health",
                  [_health("2026-11-26", AT_0900, "staging_ai",
                           "person_board_post", "OK")])
    assert w.append_rows("Source Health",
                         [_health("2026-11-26", AT_1500, "staging_ai",
                                  "person_board_post",
                                  "DB_UNAVAILABLE")]) == 1
    states = [r[4] for r in book.sheets["Source Health"].rows]
    assert states == ["OK", "DB_UNAVAILABLE"]


def test_rerunning_the_same_checkpoint_does_not_duplicate_a_source(writer):
    """Idempotency is still the other half of the contract.

    `Checked At` is the runner's wall clock, so this holds for a retry
    inside the same second and for any re-run that reuses the stamp. A
    re-run minutes later carries a different stamp and appends a second
    distinctly timestamped set - duplication, which is recorded as an
    open item in `CONTRACT.md` §6.1 and is the lesser fault against
    dropping a failed read.
    """
    w, book = writer
    rows = _morning_block("2026-11-26", AT_0900)
    assert w.append_rows("Source Health", rows) == 4
    assert w.append_rows("Source Health", rows) == 0
    assert len(book.sheets["Source Health"].rows) == 4


def test_a_rerun_at_the_same_stamp_does_not_append_a_second_reading(writer):
    """Two readings of one source at one stamp, with no way to tell which
    was real, is what the key prevents."""
    w, book = writer
    assert w.append_rows(
        "Source Health", [_health("2026-11-26", AT_0900, "proof_urls",
                                  "15 links", "SOURCE_THROTTLED")]) == 1
    assert w.append_rows(
        "Source Health", [_health("2026-11-26", AT_0900, "proof_urls",
                                  "15 links", "OK")]) == 0
    ws = book.sheets["Source Health"]
    assert len(ws.rows) == 1
    assert ws.rows[0][4] == "SOURCE_THROTTLED"


def test_the_next_days_rows_are_appended_and_the_previous_day_stays(writer):
    """History: a new date never displaces an old one."""
    w, book = writer
    assert w.append_rows(
        "Source Health", [_health("2026-11-25", "2026-11-25T09:00:30+05:30",
                                  "staging_ai", "person_board_post")]) == 1
    assert w.append_rows(
        "Source Health", [_health("2026-11-26", AT_0900, "staging_ai",
                                  "person_board_post")]) == 1
    ws = book.sheets["Source Health"]
    assert [r[0] for r in ws.rows] == ["2026-11-25", "2026-11-26"]


def test_an_escalation_id_is_still_the_guard_on_escalation_history(writer):
    """The tabs that were already right must stay right."""
    w, book = writer
    width = len(dw.spec("Escalation History").headers)

    def esc(eid: str, work_date: str) -> list[str]:
        return [eid, work_date] + [""] * (width - 2)

    assert w.append_rows("Escalation History",
                         [esc("DM:2026-11-26:1", "2026-11-26"),
                          esc("DM:2026-11-26:2", "2026-11-26")]) == 2
    assert w.append_rows("Escalation History",
                         [esc("DM:2026-11-26:1", "2026-11-26"),
                          esc("DM:2026-11-26:3", "2026-11-26")]) == 1
    assert len(book.sheets["Escalation History"].rows) == 3


def test_a_whitespace_difference_is_not_a_new_row(writer):
    """Google hands back what a human left behind. A trailing space in a
    key must not defeat the duplicate guard."""
    w, book = writer
    assert w.append_rows("Daily Archive Index",
                         [["DM:EOD_1500:2026-11-26", "2026-11-26"]]) == 1
    assert w.append_rows("Daily Archive Index",
                         [["DM:EOD_1500:2026-11-26 ", "2026-11-26"]]) == 0
    assert len(book.sheets["Daily Archive Index"].rows) == 1


def test_an_append_only_tab_is_never_cleared(writer):
    """`FakeWs.batch_clear` raises. This asserts the path never calls it."""
    w, _ = writer
    w.append_rows("Source Health", [_health("2026-11-26", AT_0900, "s", "x")])
