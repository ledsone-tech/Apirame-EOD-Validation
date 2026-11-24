"""
The live checkpoint: reading the real sources, and writing the tabs.

Nothing here touches Google or the database. The Google client and the
worksheets are stand-ins that record what was asked of them, which is how
the write path can be tested at all - and how "it cleared the whole width"
and "a retry adds no second row" become assertions rather than hopes.
"""

from __future__ import annotations

import sys
from datetime import datetime, time, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import escalation as esc            # noqa: E402
from collector import live_team18 as live          # noqa: E402
from collector import mywork_sheet as mw           # noqa: E402
from collector import sources as src               # noqa: E402
from collector import task_queue as tq             # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 17, 9, 2, 59, tzinfo=SL)
CUTOFF = datetime.combine(datetime(2026, 11, 17).date(), time(9, 0),
                          tzinfo=SL)

HEADER = ["✏️ MY UPDATE", "Updated", "Ref", "Colour", "No",
          "What to do", "\U0001f517 Details & data", "When", "Status",
          "✏️ MY NOTE", "\U0001f517 PROOF LINK", "TEAM LEADER",
          "SUB-TEAM LEADER", "MANAGEMENT", "WAS THIS TASK RIGHT?",
          "BLOCKED BY"]


def sheet_values(rows):
    """A My Work sheet as the Sheets API returns it: header on row 4."""
    return [[""] * 16, [""] * 16, [""] * 16, list(HEADER)] + rows


def task_row(ref, *, update="", colour="AMBER – DUE SOON",
             source="from the PH bot", what="do a thing",
             when="❗ TODAY", note="", proof=""):
    row = [""] * 16
    row[0], row[1], row[2], row[3] = update, "07:56 · 17 Nov", ref, colour
    row[4], row[5], row[7] = source, what, when
    row[9], row[10] = note, proof
    return row


class FakeWorksheet:
    """Records every call, and answers reads from its own grid."""

    def __init__(self, title, values=None, col_count=26, row_count=1000):
        self.title = title
        self.grid = [list(r) for r in (values or [])]
        self.col_count = col_count
        self.row_count = row_count
        self.cleared: list[str] = []
        self.updates: list[tuple] = []
        self.appended: list[list] = []
        self.reads: list[str] = []

    # -- reads
    def get_all_values(self):
        self.reads.append("get_all_values")
        return [list(r) for r in self.grid]

    def row_values(self, n):
        return list(self.grid[n - 1]) if n - 1 < len(self.grid) else []

    def col_values(self, n):
        """One column, trailing blanks trimmed - as the real API answers.

        The narrow read the writer now uses in place of `get_all_values`
        for every column-A duplicate guard. `self.reads` counts requests,
        because the 2026-11-19 quota failure was about the NUMBER of
        requests in a minute, so a test that cares about it must count.
        """
        self.reads.append(f"col_values({n})")
        out = [(row[n - 1] if n - 1 < len(row) else "")
               for row in self.grid]
        while out and not out[-1]:
            out.pop()
        return out

    def get_values(self, rng):
        a1, a2 = rng.split(":")
        c0, r0 = _parse_a1(a1)
        c1, r1 = _parse_a1(a2)
        out = []
        for i in range(r0 - 1, r1):
            row = self.grid[i] if i < len(self.grid) else []
            out.append([row[j] if j < len(row) else ""
                        for j in range(c0 - 1, c1)])
        while out and not any(c for c in out[-1]):
            out.pop()
        return out

    # -- writes
    def batch_clear(self, ranges):
        self.cleared.extend(ranges)
        for rng in ranges:
            a1, a2 = rng.split(":")
            c0, r0 = _parse_a1(a1)
            c1, r1 = _parse_a1(a2)
            for i in range(r0 - 1, min(r1, len(self.grid))):
                for j in range(c0 - 1, c1):
                    if j < len(self.grid[i]):
                        self.grid[i][j] = ""

    def update(self, values, rng="A1", value_input_option=None):
        self.updates.append((rng, values))
        c0, r0 = _parse_a1(rng.split(":")[0])
        for n, row in enumerate(values):
            i = r0 - 1 + n
            while len(self.grid) <= i:
                self.grid.append([])
            line = self.grid[i]
            for m, val in enumerate(row):
                j = c0 - 1 + m
                while len(line) <= j:
                    line.append("")
                line[j] = "" if val is None else str(val)

    def append_row(self, row, value_input_option=None, table_range=None):
        self.appended.append(list(row))
        self.grid.append([str(c) for c in row])

    def append_rows(self, rows, value_input_option=None, table_range=None):
        for r in rows:
            self.append_row(r)


def _parse_a1(ref):
    letters = "".join(c for c in ref if c.isalpha())
    digits = "".join(c for c in ref if c.isdigit())
    col = 0
    for ch in letters:
        col = col * 26 + (ord(ch.upper()) - 64)
    return col, int(digits or 1)


class FakeBook:
    def __init__(self, tabs=None):
        self.tabs = {t.title: t for t in (tabs or [])}
        self.added: list[str] = []

    def worksheet(self, title):
        import gspread
        if title not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(title)
        return self.tabs[title]

    def worksheets(self):
        return list(self.tabs.values())

    def add_worksheet(self, title, rows=100, cols=26):
        ws = FakeWorksheet(title, col_count=cols, row_count=rows)
        self.tabs[title] = ws
        self.added.append(title)
        return ws


class FakeClient:
    """Opens fake books by key; can be told to fail for one key."""

    def __init__(self, books, failing=()):
        self.books = books
        self.failing = set(failing)
        self.opened: list[str] = []

    def open_by_key(self, key):
        self.opened.append(key)
        if key in self.failing:
            raise RuntimeError("permission denied")
        return self.books[key]


# ---------------------------------------------------------------------------
# Reading the employees' sheets live
# ---------------------------------------------------------------------------

def test_live_read_goes_through_the_same_parser_as_the_csv_path():
    book = FakeBook([FakeWorksheet("Untitled", sheet_values([
        task_row("BP-1"), task_row("BP-2")]))])
    client = FakeClient({"sid-1": book})
    sheets = live.read_mywork_live(
        client, [{"staff_id": 325, "employee": "J", "sheet_id": "sid-1"}])
    assert len(sheets) == 1
    assert sheets[0].read_state == mw.READ_OK
    assert [t.bp_ref for t in sheets[0].tasks] == ["BP-1", "BP-2"]


def test_a_sheet_that_cannot_be_opened_is_unusable_not_empty():
    client = FakeClient({"sid-1": FakeBook()}, failing={"sid-1"})
    sheets = live.read_mywork_live(
        client, [{"staff_id": 1, "employee": "A", "sheet_id": "sid-1"}])
    assert sheets[0].usable is False
    assert sheets[0].tasks == []
    assert "permission denied" in sheets[0].detail


def test_a_loading_feed_is_unusable():
    book = FakeBook([FakeWorksheet("Untitled", [["Loading..."]])])
    sheets = live.read_mywork_live(
        FakeClient({"s": book}),
        [{"staff_id": 1, "employee": "A", "sheet_id": "s"}])
    assert sheets[0].read_state == mw.READ_LOADING
    assert sheets[0].usable is False


def test_the_first_readable_tab_wins_over_an_unreadable_one():
    book = FakeBook([FakeWorksheet("Loading tab", [["Loading..."]]),
                     FakeWorksheet("Real", sheet_values([task_row("BP-7")]))])
    sheets = live.read_mywork_live(
        FakeClient({"s": book}),
        [{"staff_id": 1, "employee": "A", "sheet_id": "s"}])
    assert sheets[0].read_state == mw.READ_OK
    assert [t.bp_ref for t in sheets[0].tasks] == ["BP-7"]


def test_values_to_csv_keeps_commas_and_quotes_intact():
    text = live.values_to_csv([["a,b", 'say "hi"'], ["", None]])
    assert text.splitlines()[0] == '"a,b","say ""hi"""'


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

def test_a_gate_held_post_is_held_not_merely_closed():
    row = {"closed_at": NOW, "close_note": "QUALITY_HOLD (MD-094): Q20"}
    assert live.pg_status(row) == live.PG_HELD
    assert live.is_held(row) is True


def test_a_closed_post_without_a_hold_note_is_system_closed():
    assert live.pg_status({"closed_at": NOW, "close_note": "done"}) \
        == live.PG_CLOSED


def test_an_open_post_is_open():
    assert live.pg_status({"closed_at": None, "close_note": None}) \
        == live.PG_OPEN


def test_an_unreadable_feed_gives_unknown_visibility_never_not_visible():
    down = mw.MyWorkSheet(staff_id=1, employee="A", source_sheet_id="s",
                          read_state=mw.READ_LOADING, detail="loading")
    assert live.visibility("BP-1", down) == live.VIS_UNKNOWN
    assert live.visibility("BP-1", None) == live.VIS_UNKNOWN


def test_visibility_is_decided_by_the_sheet_not_by_a_position_row():
    ok = mw.parse_csv(live.values_to_csv(sheet_values([task_row("BP-5")])),
                      staff_id=1, employee="A", source_sheet_id="s")
    assert live.visibility("BP-5", ok) == live.VIS_VISIBLE
    assert live.visibility("BP-6", ok) == live.VIS_NOT_VISIBLE


@pytest.mark.parametrize("row,vis,expected", [
    ({"close_note": "QUALITY_HOLD x", "closed_at": NOW},
     live.VIS_NOT_VISIBLE, live.V_HELD),
    ({}, live.VIS_UNKNOWN, live.V_FEED_DOWN),
    ({}, live.VIS_VISIBLE, live.V_DELIVERED),
    ({"closed_at": NOW, "close_note": "done"}, live.VIS_NOT_VISIBLE,
     live.V_CLOSED),
    ({}, live.VIS_NOT_VISIBLE, live.V_NOT_VISIBLE),
])
def test_verification_result_matrix(row, vis, expected):
    assert live.verification_result(row, vis) == expected


def test_a_held_task_is_held_even_when_the_feed_is_down():
    # The gate's decision is knowable without the feed, so it is reported.
    row = {"close_note": "HELD_BY_PRIME_GATE", "closed_at": NOW}
    assert live.verification_result(row, live.VIS_UNKNOWN) == live.V_HELD


def test_evidence_is_never_reported_as_verified():
    assert live.evidence_state("") == live.E_NONE
    assert live.evidence_state("https://x/y") == live.E_PRESENT
    assert live.evidence_state("I did it") == live.E_NOT_A_LINK
    assert "VERIFIED" not in " ".join(
        [live.E_NONE, live.E_PRESENT, live.E_NOT_A_LINK])


def test_the_two_assignment_paths_are_told_apart():
    assert live.path_label({"source_ref": "TEAM18-QUEUE-TMP-18-0001"}) \
        == "PATH_B_CENTRAL_QUEUE"
    assert live.path_label({"owner_bot": "TEAM18_QUEUE"}) \
        == "PATH_B_CENTRAL_QUEUE"
    assert live.path_label({"owner_bot": "PH", "created_by": "PG job"}) \
        == "PATH_A_EXISTING_SYSTEM"


def test_a_missing_timestamp_is_not_verifiable_not_a_date():
    assert live.iso(None) == live.NOT_VERIFIABLE
    assert live.iso(datetime(2026, 11, 17, 6, 22, tzinfo=SL)).startswith(
        "2026-11-17T06:22")


def test_a_utc_timestamp_is_reported_in_colombo():
    utc = datetime(2026, 11, 17, 1, 0, tzinfo=timezone.utc)
    assert live.iso(utc).startswith("2026-11-17T06:30")


# ---------------------------------------------------------------------------
# Today's Assignments
# ---------------------------------------------------------------------------

def _post(post_id, staff_id=325, **kw):
    row = {"post_id": post_id, "staff_id": staff_id, "priority": "TASK",
           "text": "t", "detail": "d", "due_on": None,
           "created_at": datetime(2026, 11, 17, 6, 22, tzinfo=SL),
           "created_by": "PH", "owner_bot": "PH", "source_ref": None,
           "closed_at": None, "close_note": None}
    row.update(kw)
    return row


def test_todays_assignments_dedupes_on_post_id():
    rows = live.todays_assignments(
        [_post(1), _post(1), _post(2)], [], work_date="2026-11-17",
        collected_at=NOW, roster={325: "Jathisha"})
    assert [r["BP Task ID"] for r in rows] == ["BP-1", "BP-2"]


def test_todays_assignments_reports_a_missing_deadline_as_not_verifiable():
    rows = live.todays_assignments([_post(1)], [], work_date="2026-11-17",
                                   collected_at=NOW, roster={})
    assert rows[0]["Deadline"] == live.NOT_VERIFIABLE


def test_todays_assignments_names_the_employee_and_the_source():
    sheet = mw.parse_csv(
        live.values_to_csv(sheet_values([task_row("BP-9")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    rows = live.todays_assignments(
        [_post(9, owner_bot="TEAM18_QUEUE",
               created_by="TEAM18_QUEUE via fn_task_submit",
               source_ref="TEAM18-QUEUE-TMP-18-0001")],
        [sheet], work_date="2026-11-17", collected_at=NOW,
        roster={325: "Jathisha"})
    assert rows[0]["Employee"] == "Jathisha"
    assert rows[0]["Assignment Source"].startswith("PATH_B_CENTRAL_QUEUE")
    assert "fn_task_submit" in rows[0]["Publisher / Created By"]
    assert rows[0]["Employee Sheet Visibility"] == live.VIS_VISIBLE
    assert rows[0]["Verification Result"] == live.V_DELIVERED


def test_todays_assignments_rows_match_the_header_contract():
    rows = live.todays_assignments([_post(1)], [], work_date="2026-11-17",
                                   collected_at=NOW, roster={})
    assert list(rows[0]) == live.TODAYS_HEADERS
    assert len(live.TODAYS_HEADERS) == 16


def test_the_three_assignment_concepts_stay_separate():
    """Assigned To is the employee, Assignment Source is the system it came
    from, Assigned By is the actor. Mixing them is how an employee ends up
    credited with assigning their own work."""
    h = live.TODAYS_HEADERS
    assert h.index("Assignment Source") < h.index("Assigned By")
    assert h.index("Assigned By") < h.index("Publisher / Created By")
    rows = live.todays_assignments(
        [_post(1, staff_id=325, created_by="PG job CONTENT_DELIVERY v2",
               owner_bot="PH")],
        [], work_date="2026-11-17", collected_at=NOW,
        roster={325: "Jathisha"})
    r = rows[0]
    assert r["Employee"] == "Jathisha"
    assert r["Assignment Source"] == "PATH_A_EXISTING_SYSTEM | PH"
    assert r["Assigned By"] == "SYSTEM: PG job CONTENT_DELIVERY v2 (via PH)"
    assert r["Attribution"] == live.ATTRIB_SYSTEM
    assert "Jathisha" not in r["Assigned By"]


# ---------------------------------------------------------------------------
# Employee Task Updates
# ---------------------------------------------------------------------------

def test_employee_updates_carry_columns_a_j_and_k():
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="DONE", note="finished it",
                 proof="https://e/1")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    rows = live.employee_updates([sheet], work_date="2026-11-17",
                                 collected_at=NOW)
    assert rows[0]["Status (col A)"] == "DONE"
    assert rows[0]["Work Notes (col J)"] == "finished it"
    assert rows[0]["Proof Link (col K)"] == "https://e/1"
    assert rows[0]["Evidence State"] == live.E_PRESENT
    assert rows[0]["Update Time"] == "AS_OF_TIME_NOT_VERIFIABLE"


def test_an_unreadable_feed_still_appears_on_the_updates_tab():
    down = mw.MyWorkSheet(staff_id=1, employee="A", source_sheet_id="s",
                          read_state=mw.READ_LOADING, detail="still loading")
    rows = live.employee_updates([down], work_date="2026-11-17",
                                 collected_at=NOW)
    assert len(rows) == 1
    assert rows[0]["Status Read As"] == "SOURCE_UNAVAILABLE"
    assert "loading" in rows[0]["Feed Health"]


# ---------------------------------------------------------------------------
# The queries
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sql", [live.POSTS_CREATED_SQL,
                                 live.POSTS_OPEN_SQL])
def test_every_query_is_read_only(sql):
    src.assert_read_only(sql)


def test_the_open_scope_excludes_closed_posts():
    assert "closed_at IS NULL" in live.POSTS_OPEN_SQL


def test_the_today_scope_is_bounded_by_the_configured_day():
    """The day boundary is bound, not a literal - and it still means Colombo.

    The zone used to be `'Asia/Colombo'` typed into the statement. Asserting
    the literal is now the wrong test: it would pass a query that had been
    stranded on Colombo while the configuration said otherwise. So this
    asserts the two things that actually matter - the statement takes the
    zone as a parameter, and the parameter the one builder supplies is the
    approved zone.
    """
    assert "AT TIME ZONE %(tz)s" in live.POSTS_CREATED_SQL
    assert "Asia/Colombo" not in live.POSTS_CREATED_SQL, (
        "the zone is configuration; it must not be a literal in the SQL")
    assert "created_at >= b.day_start" in live.POSTS_CREATED_SQL
    assert "created_at <  b.day_end" in live.POSTS_CREATED_SQL

    params = live.query_params(staff_ids=[85], work_date="2026-11-20")
    assert params["tz"] == "Asia/Colombo"
    assert params["work_date"] == "2026-11-20"


# ---------------------------------------------------------------------------
# The runner's write path
# ---------------------------------------------------------------------------

import run_live_checkpoint as runner                    # noqa: E402


def test_the_0900_tab_keeps_exactly_the_seventeen_approved_columns():
    assert len(runner.QA_HEADERS) == 17
    assert runner.QA_HEADERS[:4] == ["Work Date", "Snapshot At", "Employee",
                                     "Staff ID"]
    assert runner.QA_HEADERS[-1] == "Snapshot Basis"
    assert runner.QA_HEADERS[-2] == "Assignment QA Result"
    # The two assignment sources, adjacent and in this order.
    i = runner.QA_HEADERS.index("My Work - Assigned by 09:00")
    assert runner.QA_HEADERS[i:i + 4] == [
        "My Work - Assigned by 09:00", "My Work Count",
        "Central Queue - Published by 09:00", "Central Queue Count"]


def test_the_qa_headers_match_what_the_check_emits():
    from collector import checks_0900_mywork as chk
    r = chk.EmployeeAssignmentResult(
        staff_id=1, employee="A", source_sheet_id="s", result=chk.ASSIGNED,
        reason="")
    assert list(r.as_row("2026-11-17", "x", "y")) == runner.QA_HEADERS


def test_a_write_clears_the_whole_old_width_not_just_the_new_one():
    """The defect this prevents: a 21-column report rewritten as 15 columns
    left columns P-U behind, and the tab read as if it still had them.

    Deliberately a SNAPSHOT tab. `09-00 Assignment QA` is in
    `runner.HISTORY_TABS` now, so its old rows are merged forward on
    purpose and a narrowing rewrite there is a different question -
    covered by test_a_history_tab_keeps_the_other_dates below.
    """
    old = [["banner"] + [""] * 20, ["note"] + [""] * 20, [""] * 21,
           [f"old{i}" for i in range(21)],
           [f"v{i}" for i in range(21)]]
    assert "Today's Assignments" not in runner.HISTORY_TABS
    ws = FakeWorksheet("Today's Assignments", old, col_count=21)
    book = FakeBook([ws])
    w = runner.SheetWriter(book, dry_run=False)
    ok = w.write_block("Today's Assignments", ["A", "B"],
                       [{"A": 1, "B": 2}], banner="b")
    assert ok is True
    assert ws.grid[3][:2] == ["A", "B"]
    assert all(c == "" for c in ws.grid[3][2:]), "old headers survived"
    assert all(c == "" for c in ws.grid[4][2:]), "old values survived"


def test_the_read_back_fails_when_the_grid_does_not_match():
    class Liar(FakeWorksheet):
        def get_values(self, rng):
            return [["not", "what", "was", "sent"]]

    ws = Liar("T", [])
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    assert w.write_block("T", ["A", "B"], [{"A": 1, "B": 2}],
                         banner="b") is False


def test_a_dry_run_writes_nothing():
    ws = FakeWorksheet("T", [])
    w = runner.SheetWriter(FakeBook([ws]), dry_run=True)
    w.write_block("T", ["A"], [{"A": 1}], banner="b")
    assert ws.updates == [] and ws.cleared == [] and ws.appended == []


def test_a_retry_of_the_same_run_key_adds_no_second_archive_row():
    head = [["banner"], ["note"], [""], list(runner.ARCHIVE_HEADERS)]
    ws = FakeWorksheet(runner.TAB_ARCHIVE, head)
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    row = ["2026-11-17:ASSIGNMENT_0900:T18", "2026-11-17", "ASSIGNMENT_0900",
           "t1", 1, 2, 3, "OK", "n"]
    assert w.append_archive(list(row)) is True
    again = list(row)
    again[3] = "t2"
    assert w.append_archive(again) is True
    keys = [r[0] for r in ws.grid[4:] if r and r[0]]
    assert keys == ["2026-11-17:ASSIGNMENT_0900:T18"]
    # ... and the row shows the LATEST execution of that key
    assert ws.grid[4][3] == "t2"


def test_the_archive_of_another_date_is_never_overwritten():
    existing = [["banner"], ["note"], [""], ["Work Date", "X"],
                ["2026-11-16", "old value"]]
    ws = FakeWorksheet("09-00 Assignment QA", existing)
    kept = FakeWorksheet("Archive 09-00 Assignment QA 2026-11-16",
                         [["already here"]])
    book = FakeBook([ws, kept])
    w = runner.SheetWriter(book, dry_run=False)
    name = w.archive_if_other_date("09-00 Assignment QA", "2026-11-17")
    assert name == "Archive 09-00 Assignment QA 2026-11-16"
    assert kept.grid == [["already here"]]
    assert book.added == []


def test_a_report_for_the_same_date_is_not_archived_again():
    existing = [["b"], ["n"], [""], ["Work Date"], ["2026-11-17"]]
    book = FakeBook([FakeWorksheet("09-00 Assignment QA", existing)])
    w = runner.SheetWriter(book, dry_run=False)
    assert w.archive_if_other_date("09-00 Assignment QA",
                                   "2026-11-17") is None


def test_escalation_ids_already_on_the_tab_are_the_duplicate_guard():
    rows = [["b"], ["n"], [""], list(runner.ESC_HEADERS),
            ["(tier reference)", "", "", ""],
            ["2026-11-17:CRITICAL_OVERDUE_P0:T1:abc", "2026-11-17"]]
    w = runner.SheetWriter(FakeBook([FakeWorksheet(runner.TAB_ESC, rows)]),
                           dry_run=False)
    keys = w.existing_escalation_keys()
    assert keys == {"2026-11-17:CRITICAL_OVERDUE_P0:T1:abc"}
    assert "(tier reference)" not in keys


def test_retry_backs_off_on_429_and_gives_up_on_400():
    import gspread

    class Resp:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {"error": {"message": "x", "code": self.status_code}}

    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise gspread.exceptions.APIError(Resp(429))
        return "done"

    assert runner.retry(flaky, base=0.0) == "done"
    assert calls["n"] == 3

    def bad():
        raise gspread.exceptions.APIError(Resp(400))

    with pytest.raises(gspread.exceptions.APIError):
        runner.retry(bad, base=0.0)


def test_column_letters():
    assert [runner._a1(n) for n in (1, 15, 21, 26, 27, 52)] == \
        ["A", "O", "U", "Z", "AA", "AZ"]


def test_a_weekend_is_not_a_working_day():
    assert runner.is_working_day("2026-11-17") is True      # Tuesday
    assert runner.is_working_day("2026-11-21") is False     # Saturday
    assert runner.is_working_day("2026-11-22") is False     # Sunday


def test_the_run_key_carries_nothing_about_this_run():
    a = runner.run_key("2026-11-17", "ASSIGNMENT_0900")
    b = runner.run_key("2026-11-17", "ASSIGNMENT_0900")
    assert a == b == "2026-11-17:ASSIGNMENT_0900:T18"


# ---------------------------------------------------------------------------
# The 15:00 unified task set
# ---------------------------------------------------------------------------

def _collected(posts, sheets):
    return {"posts_open": posts, "sheets": sheets}


def test_the_eod_scope_takes_both_paths_and_marks_what_is_on_the_sheet():
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="DONE", proof="https://e/1")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    posts = [_post(1), _post(2, owner_bot="TEAM18_QUEUE",
                             source_ref="TEAM18-QUEUE-TMP-18-0001")]
    tasks = runner.eod_tasks(_collected(posts, [sheet]), cutoff=CUTOFF)
    mine = tasks[325]
    assert {t["external_bp_ref"] for t in mine} == {"BP-1", "BP-2"}
    assert {t["source_path"] for t in mine} == {"PATH_A_EXISTING_SYSTEM",
                                                "PATH_B_CENTRAL_QUEUE"}
    on_sheet = {t["external_bp_ref"]: t["on_employee_sheet"] for t in mine}
    assert on_sheet == {"BP-1": True, "BP-2": False}


def test_the_eod_scope_excludes_notices_and_lead_mirrors():
    posts = [_post(1, priority="NOTICE"),
             _post(2, created_by="LEAD_REVIEW_MIRROR"),
             _post(3)]
    tasks = runner.eod_tasks(_collected(posts, []), cutoff=CUTOFF)
    assert [t["external_bp_ref"] for t in tasks[325]] == ["BP-3"]


def test_the_eod_scope_never_invents_an_update_time():
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="DONE")])),
        staff_id=325, employee="J", source_sheet_id="s")
    tasks = runner.eod_tasks(_collected([_post(1)], [sheet]), cutoff=CUTOFF)
    assert tasks[325][0]["last_update_at"] is None


def test_an_employee_claim_is_carried_but_never_credited():
    from collector import checks_1500 as c15
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="DONE")])),
        staff_id=325, employee="J", source_sheet_id="s")
    tasks = runner.eod_tasks(_collected([_post(1)], [sheet]), cutoff=CUTOFF)
    assert tasks[325][0]["current_status"] == c15.DONE_CLAIMED
    assert tasks[325][0]["evidence_url"] == ""


def test_a_blank_column_a_reaches_the_eod_tab_as_no_update():
    """Blank column A -> ASSIGNED -> NO_UPDATE -> NO_UPDATE_FOUND, counted
    both employee-wise and task-wise."""
    from collector import checks_1500 as c15
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update=""), task_row("BP-2", update="")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    assert all(t.employee_update == mw.A_NONE for t in sheet.tasks)
    tasks = runner.eod_tasks(_collected([_post(1), _post(2)], [sheet]),
                             cutoff=CUTOFF)
    assert {t["current_status"] for t in tasks[325]} == {tq.ASSIGNED}
    health = runner.feed_health_map([sheet], observed_at=NOW, cfg=None)
    report = c15.reconcile(tasks, _cfg(), work_date="2026-11-17",
                           cutoff=CUTOFF, health=health)
    r = [x for x in report.results if x.staff_id == 325][0]
    assert [o.category for o in r.outcomes] == [c15.NO_UPDATE] * 2
    rows = runner.eod_rows(report, work_date="2026-11-17", cutoff=CUTOFF,
                           collected_at=NOW, tasks_by_staff=tasks,
                           roster={325: "Jathisha"})
    mine = [row for row in rows if row["Staff ID"] == 325][0]
    assert mine["Decision"] == "NO_UPDATE_FOUND"
    assert mine["No update"] == 2
    assert mine["Tasks in scope"] == 2
    assert "not evidence that no work was done" not in mine["Reason"]


def test_no_task_in_scope_is_not_reported_as_a_missing_update():
    """`decide_person` returns NO_UPDATE_FOUND for an empty scope too. The
    tab must not show a person with no work as a person who did not report
    - the Apps Script separates them and so does this."""
    from collector import checks_1500 as c15
    report = c15.reconcile({}, _cfg(), work_date="2026-11-17",
                           cutoff=CUTOFF, health={
                               s: __import__("collector.feed_health",
                                             fromlist=["x"]).FeedHealth(
                                   staff_id=s, state="OK", detail="ok")
                               for s in _cfg().roster})
    rows = runner.eod_rows(report, work_date="2026-11-17", cutoff=CUTOFF,
                           collected_at=NOW, tasks_by_staff={}, roster={})
    assert {r["Decision"] for r in rows} == {"NO_TASK_IN_SCOPE"}
    assert all(r["Tasks in scope"] == 0 for r in rows)
    # the engine's own contract is untouched
    assert all(x.decision == c15.D_NO_UPDATE for x in report.results)


def test_a_task_not_on_the_sheet_is_called_a_delivery_gap_in_the_reason():
    from collector import checks_1500 as c15
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    # BP-2 is open in the database but absent from the sheet.
    tasks = runner.eod_tasks(_collected([_post(1), _post(2)], [sheet]),
                             cutoff=CUTOFF)
    health = runner.feed_health_map([sheet], observed_at=NOW, cfg=None)
    report = c15.reconcile(tasks, _cfg(), work_date="2026-11-17",
                           cutoff=CUTOFF, health=health)
    rows = runner.eod_rows(report, work_date="2026-11-17", cutoff=CUTOFF,
                           collected_at=NOW, tasks_by_staff=tasks,
                           roster={325: "Jathisha"})
    mine = [row for row in rows if row["Staff ID"] == 325][0]
    assert mine["On Employee Sheet"] == 1
    assert mine["Not On Sheet"] == 1
    assert "delivery gap, not a finding about the employee" in mine["Reason"]


def test_an_employee_ok_is_a_claim_and_never_a_verification():
    from collector import checks_1500 as c15
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", update="OK")])),
        staff_id=325, employee="J", source_sheet_id="s")
    tasks = runner.eod_tasks(_collected([_post(1)], [sheet]), cutoff=CUTOFF)
    assert tasks[325][0]["current_status"] == tq.DONE_CLAIMED
    assert tasks[325][0]["current_status"] != tq.VERIFIED_COMPLETED


def test_the_status_map_uses_task_queue_statuses_not_eod_categories():
    """classify_task compares current_status against tq.*. The two sets
    share their strings today, so the wrong one would work by coincidence
    until somebody renamed either - and a DONE claim would silently become
    NO_UPDATE."""
    source = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
        encoding="utf-8")
    body = source.split("def eod_tasks(")[1].split("\ndef ")[0]
    assert "tq.DONE_CLAIMED" in body
    assert "c15.DONE_CLAIMED" not in body


def test_feed_health_marks_an_unreadable_feed_unavailable():
    from collector import feed_health as fh
    down = mw.MyWorkSheet(staff_id=1, employee="A", source_sheet_id="s",
                          read_state=mw.READ_LOADING, detail="loading")
    ok = mw.parse_csv(live.values_to_csv(sheet_values([task_row("BP-1")])),
                      staff_id=2, employee="B", source_sheet_id="s")
    health = runner.feed_health_map([down, ok], observed_at=NOW, cfg=None)
    assert health[1].state == fh.SOURCE_UNAVAILABLE
    assert health[1].blocks_green() is True
    assert health[2].state == fh.OK


# ---------------------------------------------------------------------------
# Escalation from the live 09:00 snapshot
# ---------------------------------------------------------------------------

def _cfg():
    return tq.load_pilot_config()


def test_the_09_00_snapshot_raises_for_a_feed_that_could_not_be_read():
    from collector import checks_0900_mywork as chk
    down = mw.MyWorkSheet(staff_id=325, employee="Jathisha",
                          source_sheet_id="s", read_state=mw.READ_LOADING,
                          detail="still loading")
    snap = chk.run([down], work_date="2026-11-17", snapshot_at=CUTOFF)
    engine = esc.EscalationEngine(_cfg(), work_date="2026-11-17", now=NOW)
    raised = esc.route_mywork_snapshot(snap, engine)
    assert [r.trigger_code for r in raised] == [esc.T_SOURCE_FAILURE]
    # Unapproved chain: recorded, never transmitted.
    assert raised[0].state == esc.SUPPRESSED_UNAPPROVED


def test_the_same_cause_is_never_escalated_twice_in_a_work_date():
    from collector import checks_0900_mywork as chk
    sheet = mw.parse_csv(live.values_to_csv(sheet_values([
        task_row("BP-1", when="⚠️ OVERDUE (30 Oct)")])),
        staff_id=325, employee="Jathisha", source_sheet_id="s")
    snap = chk.run([sheet], work_date="2026-11-17", snapshot_at=CUTOFF)
    cfg = _cfg()
    first = esc.EscalationEngine(cfg, work_date="2026-11-17", now=NOW)
    a = esc.route_mywork_snapshot(snap, first)
    assert len(a) == 1
    second = esc.EscalationEngine(cfg, work_date="2026-11-17", now=NOW,
                                  existing_keys={a[0].dedupe_key})
    assert esc.route_mywork_snapshot(snap, second) == []
    assert second.summary()["suppressed_duplicates"] == 1


def test_the_live_reader_calls_no_gspread_write_method():
    """Static guard: `live_team18` reads employees' sheets and must never
    gain a write. Mirrors test_verify_google_access.py's guard."""
    import ast

    source = (ROOT / "04_Build" / "collector" / "live_team18.py").read_text(
        encoding="utf-8")
    forbidden = {
        "update", "update_cell", "update_cells", "update_acell",
        "append_row", "append_rows", "insert_row", "insert_rows",
        "batch_update", "batch_clear", "clear", "add_worksheet",
        "del_worksheet", "update_title", "update_index", "resize",
        "delete_rows", "delete_columns", "format", "share",
    }
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func,
                                                     ast.Attribute):
            if node.func.attr in forbidden:
                found.add(node.func.attr)
    assert not found, f"live_team18 calls a write method: {sorted(found)}"


def test_the_live_reader_opens_sheets_read_only_by_value():
    source = (ROOT / "04_Build" / "collector" / "live_team18.py").read_text(
        encoding="utf-8")
    assert "get_all_values" in source
    assert "open_by_key" in source


def test_no_escalation_is_raised_for_having_no_task_at_09_00():
    from collector import checks_0900_mywork as chk
    empty = mw.MyWorkSheet(staff_id=325, employee="J", source_sheet_id="s",
                           read_state=mw.READ_OK, detail="0 rows", tasks=[])
    snap = chk.run([empty], work_date="2026-11-17", snapshot_at=CUTOFF)
    engine = esc.EscalationEngine(_cfg(), work_date="2026-11-17", now=NOW)
    assert esc.route_mywork_snapshot(snap, engine) == []


# ---------------------------------------------------------------------------
# Assigned By
# ---------------------------------------------------------------------------

PUBS = {"TMP-18-0001": "Utharsika"}


def test_a_queue_submission_is_attributed_to_the_recorded_publisher():
    row = _post(254178, source_ref="TEAM18-QUEUE-TMP-18-0001",
                created_by="TEAM18_QUEUE via fn_task_submit",
                owner_bot="TEAM18_QUEUE")
    text, kind = live.assigned_by(row, PUBS)
    assert kind == live.ATTRIB_HUMAN
    assert text.startswith("Utharsika (publisher recorded on")
    assert "TMP-18-0001" in text


def test_a_bot_task_is_attributed_to_the_bot_not_to_a_person():
    text, kind = live.assigned_by(
        _post(1, created_by="PH Bot daily portfolio (PH_DAILY_TO_BOARD)",
              owner_bot="PH"), PUBS)
    assert kind == live.ATTRIB_SYSTEM
    assert text.startswith("SYSTEM: PH Bot daily portfolio")


def test_a_queue_ref_with_no_publisher_row_falls_back_to_the_system():
    """Never invent a manager: an unmatched queue ref reports the door it
    came through, not a guess at who opened it."""
    row = _post(2, source_ref="TEAM18-QUEUE-TMP-18-0099",
                created_by="TEAM18_QUEUE via fn_task_submit",
                owner_bot="TEAM18_QUEUE")
    text, kind = live.assigned_by(row, PUBS)
    assert kind == live.ATTRIB_SYSTEM
    assert text == "SYSTEM: TEAM18_QUEUE via fn_task_submit"


def test_no_actor_at_all_is_not_verifiable():
    text, kind = live.assigned_by(
        {"created_by": None, "owner_bot": None, "source_ref": None}, PUBS)
    assert (text, kind) == (live.ATTRIB_NONE, live.ATTRIB_NONE)
    assert kind == "NOT_VERIFIABLE"


def test_the_assignee_is_never_used_as_the_assigner():
    row = _post(3, staff_id=325, created_by=None, owner_bot=None)
    text, _ = live.assigned_by(row, PUBS)
    assert "325" not in text and text == live.ATTRIB_NONE


def test_the_queue_task_id_is_read_off_the_source_ref():
    assert live.queue_task_id(
        {"source_ref": "TEAM18-QUEUE-TMP-18-0001"}) == "TMP-18-0001"
    assert live.queue_task_id({"source_ref": "PHP:12379"}) is None
    assert live.queue_task_id({"source_ref": None}) is None
    assert live.queue_task_id({"source_ref": "TEAM18-QUEUE-"}) is None


def test_the_publisher_map_is_optional():
    text, kind = live.assigned_by(
        _post(4, source_ref="TEAM18-QUEUE-TMP-18-0001",
              created_by="TEAM18_QUEUE via fn_task_submit",
              owner_bot="TEAM18_QUEUE"), None)
    assert kind == live.ATTRIB_SYSTEM


# ---------------------------------------------------------------------------
# The links tab
# ---------------------------------------------------------------------------

import build_sheet_links_tab as links                   # noqa: E402


def test_the_links_tab_is_not_a_name_the_checkpoint_writes():
    """If it were, every 09:00 run would erase it - which is the whole
    reason the links are not a sixteenth column on the QA tab."""
    reserved = {runner.TAB_QA, runner.TAB_TODAY, runner.TAB_UPDATES,
                runner.TAB_EOD, runner.TAB_ESC, runner.TAB_ARCHIVE,
                runner.TAB_QUEUE}
    assert links.TAB not in reserved


def test_the_links_tab_has_the_six_asked_for_columns():
    assert links.HEADERS == [
        "Employee Name", "Staff ID", "Team", "My Work Sheet Link",
        "Access / Verification Status", "Last Verified At"]


def test_every_url_comes_from_the_registry_and_none_is_composed_by_hand():
    sources = links.load_sources()
    assert len(sources) == 5
    assert {s["staff_id"] for s in sources} == {85, 122, 136, 325, 356}
    rows = links.build_rows(None, sources, when=NOW, probe_access=False)
    for row, src in zip(rows, sorted(sources, key=lambda s: s["staff_id"])):
        assert src["sheet_id"] in row[3], "the link must carry its registry id"
        assert row[3].startswith('=HYPERLINK("')


def test_the_status_never_claims_the_employee_can_reach_their_sheet():
    for value in (links.OK_READ, links.OK_NO_TABLE,
                  links.CANNOT_OPEN.format(reason="x")):
        assert "employee access NOT tested" in value or "CANNOT OPEN" in value
    assert "NOT the employee's access" in links.NOTE


def test_a_sheet_that_cannot_be_opened_says_so_rather_than_passing():
    class Boom:
        def open_by_key(self, key):
            raise RuntimeError("permission denied")

    status = links.probe(Boom(), {"sheet_id": "x", "staff_id": 1,
                                  "employee": "A"})
    assert status.startswith("AUTOMATION CANNOT OPEN")
    assert "permission denied" in status


def test_a_history_tab_keeps_the_other_dates_through_a_write():
    """The whole point of HISTORY_TABS: yesterday survives today's run.

    Before this, `write_block` cleared the grid and `archive_if_other_date`
    copied the doomed block to its own tab. The lead had to open a tab per
    day to compare days.
    """
    hdrs = ["Work Date", "Employee"]
    old = [["banner", ""], ["note", ""], ["", ""], hdrs,
           ["2026-11-18", "Example"],
           ["2026-11-17", "Example"]]
    assert "09-00 Assignment QA" in runner.HISTORY_TABS
    ws = FakeWorksheet("09-00 Assignment QA", old, col_count=2)
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    ok = w.write_block("09-00 Assignment QA", hdrs,
                       [{"Work Date": "2026-11-19", "Employee": "Example"}],
                       banner="b", work_date="2026-11-19")
    assert ok is True
    body = [r for r in ws.grid[4:] if any(str(c).strip() for c in r)]
    assert [r[0] for r in body] == ["2026-11-19", "2026-11-18", "2026-11-17"]


def test_a_history_tab_rerun_replaces_that_date_and_keeps_the_rest():
    hdrs = ["Work Date", "Employee"]
    old = [["banner", ""], ["note", ""], ["", ""], hdrs,
           ["2026-11-19", "STALE"],
           ["2026-11-18", "Example"]]
    ws = FakeWorksheet("09-00 Assignment QA", old, col_count=2)
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    w.write_block("09-00 Assignment QA", hdrs,
                  [{"Work Date": "2026-11-19", "Employee": "FRESH"}],
                  banner="b", work_date="2026-11-19")
    body = [r for r in ws.grid[4:] if any(str(c).strip() for c in r)]
    assert body == [["2026-11-19", "FRESH"], ["2026-11-18", "Example"]]
