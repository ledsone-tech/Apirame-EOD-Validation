"""The DM history tabs must not lose a previous business date.

`09-00 Assignment QA` and `15-00 EOD Validation` are pinned to a
checkpoint's cutoff, so each day's block is a reading that cannot be
reproduced later. `write_block` cleared the data region before writing,
which meant every scheduled run destroyed the previous day's snapshot - the
reason the DM scheduler was not installed.

These four properties are the ones asked for:

1. yesterday's 09:00 records remain preserved
2. today's 09:00 records are written correctly
3. re-running the same date creates no duplicates
4. every write is verified by read-back

All fixtures are synthetic. `MEMBER_X` stands in for a person; no staff
name, sheet id or employee content appears here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_workbook as dw                    # noqa: E402
from collector import dm_writer as dwr                      # noqa: E402
from collector import history_block as hist                 # noqa: E402

QA = "09-00 Assignment QA"
EOD = "15-00 EOD Validation"
TODAY = "2026-11-26"
YESTERDAY = "2026-11-25"


# --------------------------------------------------------------------------
# a fake worksheet and book: no Google, no network
# --------------------------------------------------------------------------

class FakeWorksheet:
    """Enough of a gspread worksheet to exercise clear/update/read-back.

    It records every call so a test can assert what the writer did, and it
    stores values the way Google returns them - as text, with trailing
    empties trimmed - so a read-back that only passes against a tidier
    fake cannot pass here.
    """

    def __init__(self, title, width, rows=400):
        self.title = title
        self.width = width
        self.row_count = rows
        self.grid: dict[int, list] = {}
        self.calls: list[str] = []
        self.fail_read = False

    # -- helpers the tests use ------------------------------------------

    def seed(self, start_row, rows):
        for i, r in enumerate(rows):
            self.grid[start_row + i] = [str(c) for c in r]

    def data_rows(self, start_row=dw.R_DATA):
        out = []
        for n in sorted(self.grid):
            if n >= start_row:
                out.append(self.grid[n])
        while out and not any(str(c).strip() for c in out[-1]):
            out.pop()
        return out

    # -- the gspread surface --------------------------------------------

    @staticmethod
    def _bounds(rng):
        import re
        m = re.match(r"A(\d+):[A-Z]+(\d+)", rng)
        return int(m.group(1)), int(m.group(2))

    def get_values(self, rng):
        if self.fail_read:
            raise RuntimeError("Google said no")
        self.calls.append(f"get_values {rng}")
        lo, hi = self._bounds(rng)
        out = []
        for n in range(lo, hi + 1):
            row = list(self.grid.get(n, []))
            while row and str(row[-1]).strip() == "":
                row.pop()
            out.append(row)
        while out and not out[-1]:
            out.pop()
        return out

    def col_values(self, n):
        """One column, top to bottom - the cheap dedupe read."""
        if self.fail_read:
            raise RuntimeError("Google said no")
        self.calls.append(f"col_values {n}")
        if not self.grid:
            return []
        out = []
        for r in range(1, max(self.grid) + 1):
            row = self.grid.get(r, [])
            out.append(str(row[n - 1]) if len(row) >= n else "")
        return out

    def append_rows(self, rows, value_input_option=None):
        """Add rows after the last non-empty one, as gspread does."""
        self.calls.append(f"append_rows {len(rows)}")
        start = (max(self.grid) + 1) if self.grid else 1
        for i, r in enumerate(rows):
            self.grid[start + i] = ["" if c is None else str(c)
                                    for c in r]

    def batch_clear(self, ranges):
        self.calls.append(f"batch_clear {ranges}")
        for rng in ranges:
            lo, hi = self._bounds(rng)
            for n in range(lo, hi + 1):
                self.grid.pop(n, None)

    def update(self, rows, rng, value_input_option=None):
        self.calls.append(f"update {rng}")
        lo, _ = self._bounds(rng)
        for i, r in enumerate(rows):
            self.grid[lo + i] = ["" if c is None else str(c) for c in r]


class FakeBook:
    def __init__(self):
        self.id = "FAKE_BOOK_ID"
        self.title = "Yarl PH EOD Validation - Digital Marketing"
        self.sheets = {t: FakeWorksheet(t, len(dw.spec(t).headers))
                       for t in dw.TAB_TITLES}

    def worksheet(self, title):
        return self.sheets[title]


def writer(monkeypatch, book=None):
    """A live-mode writer with both production guards stubbed out.

    The guards are tested elsewhere; stubbing them here keeps these tests
    about history preservation and keeps them offline.
    """
    book = book or FakeBook()
    monkeypatch.setattr(dwr.wg, "assert_target", lambda b, p: "FAKE_TARGET")
    monkeypatch.setattr(dwr, "is_activated", lambda p: (True, ""))
    from collector import team_profile as tp

    w = dwr.DmSheetWriter(book=book, profile=tp.DM, dry_run=False)
    return w, book


def qa_row(work_date, staff_id, label="MEMBER_X", extra="OK"):
    width = len(dw.spec(QA).headers)
    row = [work_date, "09:00", f"{work_date}T09:00:00+05:30", label,
           str(staff_id)]
    return row + [extra] * (width - len(row))


# --------------------------------------------------------------------------
# 1. yesterday's records remain preserved
# --------------------------------------------------------------------------

def test_yesterdays_records_survive_todays_run(monkeypatch):
    """The property the scheduler was blocked on."""
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    ws.seed(dw.R_DATA, [qa_row(YESTERDAY, 51), qa_row(YESTERDAY, 24)])

    w.write_block(QA, [qa_row(TODAY, 51), qa_row(TODAY, 24)],
                  work_date=TODAY)

    dates = hist.dates_on(ws.data_rows())
    assert dates == [TODAY, YESTERDAY], dates
    assert hist.row_count(ws.data_rows()) == 4


def test_todays_block_is_on_top_and_older_dates_follow_newest_first(monkeypatch):
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    ws.seed(dw.R_DATA, [qa_row("2026-11-23", 51)]
            + [[]] + [qa_row(YESTERDAY, 51)])

    w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)

    assert hist.dates_on(ws.data_rows()) == [TODAY, YESTERDAY, "2026-11-23"]


def test_many_days_accumulate_rather_than_replace(monkeypatch):
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    for day in ("2026-11-23", "2026-11-24", YESTERDAY, TODAY):
        w.write_block(QA, [qa_row(day, 51)], work_date=day)
    assert hist.dates_on(ws.data_rows()) == [
        TODAY, YESTERDAY, "2026-11-24", "2026-11-23"]


# --------------------------------------------------------------------------
# 2. today's records are written correctly
# --------------------------------------------------------------------------

def test_todays_values_land_exactly_as_sent(monkeypatch):
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    ws.seed(dw.R_DATA, [qa_row(YESTERDAY, 51)])

    sent = qa_row(TODAY, 51, extra="7")
    w.write_block(QA, [sent], work_date=TODAY)

    top = ws.data_rows()[0]
    assert top[:5] == [TODAY, "09:00", f"{TODAY}T09:00:00+05:30",
                       "MEMBER_X", "51"]
    assert top == [str(c) for c in sent]


def test_the_eod_tab_accumulates_too(monkeypatch):
    """Both pinned tabs, not just the morning one."""
    w, book = writer(monkeypatch)
    ws = book.sheets[EOD]
    width = len(dw.spec(EOD).headers)
    old = [YESTERDAY] + [""] * (width - 1)
    new = [TODAY] + [""] * (width - 1)
    ws.seed(dw.R_DATA, [old])

    w.write_block(EOD, [new], work_date=TODAY)

    assert hist.dates_on(ws.data_rows()) == [TODAY, YESTERDAY]


def test_a_picture_of_now_tab_is_still_replaced(monkeypatch):
    """`Today's Assignments` says in its own column that it is a picture of
    now, so accumulating it would be wrong - and would also make it grow
    without limit."""
    w, book = writer(monkeypatch)
    title = "Today's Assignments"
    assert title not in dw.HISTORY_TABS
    ws = book.sheets[title]
    width = len(dw.spec(title).headers)
    ws.seed(dw.R_DATA, [[YESTERDAY] + [""] * (width - 1)])

    w.write_block(title, [[TODAY] + [""] * (width - 1)], work_date=TODAY)

    assert hist.dates_on(ws.data_rows()) == [TODAY]


# --------------------------------------------------------------------------
# 3. a re-run creates no duplicates
# --------------------------------------------------------------------------

def test_rerunning_the_same_date_replaces_rather_than_duplicates(monkeypatch):
    """A recovery run, a retry after a 429, a second pass - all produce the
    same date twice if the block were appended, with no way to tell which
    reading was real."""
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]

    w.write_block(QA, [qa_row(TODAY, 51), qa_row(TODAY, 24)],
                  work_date=TODAY)
    w.write_block(QA, [qa_row(TODAY, 51), qa_row(TODAY, 24)],
                  work_date=TODAY)

    assert hist.dates_on(ws.data_rows()) == [TODAY]
    assert hist.row_count(ws.data_rows()) == 2


def test_a_rerun_corrects_the_day_rather_than_showing_both_readings(monkeypatch):
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]

    w.write_block(QA, [qa_row(TODAY, 51, extra="3")], work_date=TODAY)
    w.write_block(QA, [qa_row(TODAY, 51, extra="9")], work_date=TODAY)

    rows = ws.data_rows()
    assert hist.row_count(rows) == 1
    assert rows[0][-1] == "9"


def test_a_rerun_does_not_disturb_other_dates(monkeypatch):
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    w.write_block(QA, [qa_row(YESTERDAY, 51)], work_date=YESTERDAY)
    w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)
    w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)

    assert hist.dates_on(ws.data_rows()) == [TODAY, YESTERDAY]
    assert hist.row_count(ws.data_rows()) == 2


def test_separators_do_not_multiply_across_runs(monkeypatch):
    """Blank rows are separators. If they were carried into the grouping
    the gaps would grow by one on every single run."""
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    for _ in range(4):
        w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)
        w.write_block(QA, [qa_row(YESTERDAY, 51)], work_date=YESTERDAY)

    rows = ws.data_rows()
    blanks = sum(1 for r in rows if not any(str(c).strip() for c in r))
    assert blanks == hist.SEPARATOR_ROWS
    assert hist.row_count(rows) == 2


# --------------------------------------------------------------------------
# 4. read-back verification
# --------------------------------------------------------------------------

def test_a_write_is_verified_by_read_back(monkeypatch):
    w, book = writer(monkeypatch)
    w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)
    assert w.read_back[QA] is True
    assert any(c.startswith("get_values") for c in book.sheets[QA].calls)


def test_a_read_back_mismatch_fails_the_run(monkeypatch):
    """Google accepting a request has never meant the values landed."""
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    real_update = ws.update

    def lying_update(rows, rng, value_input_option=None):
        real_update([[str(c) + "X" for c in r] for r in rows], rng,
                    value_input_option)

    ws.update = lying_update
    with pytest.raises(dwr.DmWriteError, match="read-back failed"):
        w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)


def test_a_tab_whose_history_cannot_be_read_is_not_overwritten(monkeypatch):
    """Writing today's block alone would silently delete the rest."""
    w, book = writer(monkeypatch)
    ws = book.sheets[QA]
    ws.seed(dw.R_DATA, [qa_row(YESTERDAY, 51)])
    ws.fail_read = True

    with pytest.raises(RuntimeError):
        w.write_block(QA, [qa_row(TODAY, 51)], work_date=TODAY)

    ws.fail_read = False
    assert hist.dates_on(ws.data_rows()) == [YESTERDAY]


# --------------------------------------------------------------------------
# the guards around the merge key
# --------------------------------------------------------------------------

def test_a_history_tab_without_a_work_date_is_refused(monkeypatch):
    """Merging against '' would treat the whole tab as one undated block
    and then replace it - losing everything."""
    w, _ = writer(monkeypatch)
    with pytest.raises(dwr.DmWriteError, match="without a work date"):
        w.write_block(QA, [qa_row(TODAY, 51)], work_date="")


def test_every_history_tab_has_the_work_date_in_column_a():
    """The merge groups on column A. A tab added to HISTORY_TABS whose
    first column is something else would group on the wrong value."""
    for title in dw.HISTORY_TABS:
        assert dw.spec(title).headers[0] == "Work Date", title


def test_the_history_tabs_are_these_four():
    """Listed so adding a fifth has to be a decision, not a drift.

    `DM EOD Summary` is NOT one: it is append-only and keyed, as Team
    18's own EOD Summary is. Its column A is the summary key and this
    merge groups on column A, so including it would group per
    employee-date rather than per date.
    """
    assert dw.HISTORY_TABS == (QA, EOD, dw.REPORT_TAB, dw.DASHBOARD_TAB)
    assert dw.EOD_SUMMARY_TAB not in dw.HISTORY_TABS
    assert dw.spec(dw.EOD_SUMMARY_TAB).append_only


# --------------------------------------------------------------------------
# a reading taken after the cutoff says so
# --------------------------------------------------------------------------

def test_the_grace_window_is_short_and_stated():
    """The trigger fires at HH:MM:30 and collection takes a minute or two,
    so a punctual run finishes a few minutes past the hour. The window
    must stay small enough that a genuinely late reading is still caught."""
    import run_dm_checkpoint as rc

    assert 1 <= rc.GRACE_MINUTES <= 15


def test_lateness_and_who_ran_it_are_separate_facts():
    """A hand-run at 09:02 is punctual but is NOT the scheduled trigger,
    and a scheduled run that fired at 11:00 after the PC woke is automated
    but is NOT a 09:00 snapshot. Merging the two would hide one of them.

    Asserted on the note text the archive row carries, because that is
    what a lead actually reads.
    """
    import run_dm_checkpoint as rc

    src = Path(rc.__file__).read_text(encoding="utf-8")
    # the lateness label is derived from the clock, never from a flag
    assert "out[\"snapshot_kind\"] = \"AT_CUTOFF\"" in src
    assert "GRACE_MINUTES" in src
    # and the manual label is additive, not a replacement
    assert "MANUAL RUN, not the scheduled trigger. \" + kind_note" in src


def test_the_scheduled_jobs_publish_and_the_flag_only_asks():
    """Registered LIVE on 2026-11-26: the project owner asked for the tabs
    to be populated by the schedule.

    `--live` only ASKS. Live writing is permitted by
    `live_reporting_enabled` in the credential file outside the repository,
    so a job carrying the flag on a machine where that is false still runs
    dry. That is the property worth pinning - the flag is not the
    permission."""
    installer = ROOT / "automation" / "install_dm_checkpoint_tasks.ps1"
    text = installer.read_text(encoding="utf-8", errors="replace")
    # Assert on the ACTION arguments, not on the whole file: the comments
    # discuss `--live` at length, and a prose mention is not a flag.
    actions = [ln for ln in text.splitlines()
               if "--checkpoint" in ln and "$Runner" in ln]
    assert actions, "no scheduled action line found in the installer"
    for line in actions:
        assert "$mode" in line, line          # mode chosen per job
    assert "if ($job.Live) { '--live' } else { '--preview' }" in text
    # and the permission still lives outside the repo, not in the flag
    writer = (ROOT / "04_Build" / "collector" / "dm_writer.py").read_text(
        encoding="utf-8")
    assert "_assert_live_allowed" in writer
    assert "is_activated" in writer


# --------------------------------------------------------------------------
# a checkpoint writes only the tabs it owns
# --------------------------------------------------------------------------

def test_each_pinned_tab_is_owned_by_exactly_one_checkpoint():
    import run_dm_checkpoint as rc

    # Every tab a CHECKPOINT pins has exactly one owner. The readable
    # report accumulates by date too, but no checkpoint writes it - it has
    # its own runner, because it must be buildable for a past date - so it
    # is in HISTORY_TABS and deliberately NOT in the owner map.
    assert rc.SNAPSHOT_TAB_OWNER[QA] == "0900"
    assert rc.SNAPSHOT_TAB_OWNER[EOD] == "1500"
    assert set(rc.SNAPSHOT_TAB_OWNER) == {QA, EOD, dw.DASHBOARD_TAB,
                                          dw.EOD_SUMMARY_TAB}
    assert rc.SNAPSHOT_TAB_OWNER[dw.DASHBOARD_TAB] == "1755"
    # Both evening tabs are owned by the 17:55 sweep, and the entry is
    # what stops every OTHER checkpoint writing them. Leaving the
    # summary tab out let the 15:00 run write it with zero rows on
    # 2026-11-26 and destroy the 24 November block.
    assert rc.SNAPSHOT_TAB_OWNER[dw.EOD_SUMMARY_TAB] == "1755"
    # The any-date report is the one accumulating tab NO checkpoint owns:
    # it has its own runner so a PAST business date can be rebuilt.
    assert set(dw.HISTORY_TABS) - set(rc.SNAPSHOT_TAB_OWNER) == {
        dw.REPORT_TAB}


def test_the_morning_run_does_not_write_the_afternoon_tab():
    """The latent bug this closes.

    The 09:00 run used to call write_block on `15-00 EOD Validation` with
    ZERO rows, and write_block clears the data region first - so every
    morning run wiped the previous afternoon's EOD validation. The history
    merge alone does not fix it: merging an empty block still removes that
    work date's rows. The morning checkpoint has no business writing the
    afternoon's tab at all.
    """
    import run_dm_checkpoint as rc

    owner = rc.SNAPSHOT_TAB_OWNER.get(EOD)
    assert owner == "1500"
    assert owner != "0900"


def test_merging_an_empty_block_would_have_removed_that_date():
    """Why ownership is the fix and the merge is not enough on its own."""
    existing = [[TODAY, "a"], [YESTERDAY, "b"]]
    merged = hist.merge(existing, [], TODAY)
    assert hist.dates_on(merged) == [YESTERDAY]
