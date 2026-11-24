"""The Daily Archive Index must survive a Google quota answer.

The incident these tests exist for: on 2026-11-19 the 09:00 checkpoint wrote
all four reporting tabs, read them back, and then died with

    APIError: [429]: Quota exceeded for quota metric 'Read requests' and
    limit 'Read requests per minute per user'

inside `append_archive`, on a full read of a 1,000-row tab. Because the
ledger was only saved *after* that call, the exception left `main()` and the
run recorded nothing anywhere: `--status` showed no run, the archive showed
no row, and four tabs held a complete 09:00:01 reading that nothing in the
system claimed. Recovering it by re-running the checkpoint would have
re-read the sources at 10:17 and pulled BP-314501 - created 09:11 - into the
09:00 snapshot.

Nothing here touches Google. The worksheets are the stand-ins from
`test_live_team18`, extended with a stub response so a real
`gspread.exceptions.APIError` can be raised at a chosen call.
"""

from __future__ import annotations

import sys
from pathlib import Path

import gspread
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from test_live_team18 import FakeBook, FakeWorksheet      # noqa: E402

import run_live_checkpoint as runner                       # noqa: E402

RUNNER_SRC = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
    encoding="utf-8")

#: The real quota text, so a reader of a failure recognises it.
QUOTA = ("Quota exceeded for quota metric 'Read requests' and limit "
         "'Read requests per minute per user' of service "
         "'sheets.googleapis.com'")


class StubResponse:
    def __init__(self, status, *, retry_after=None, message=QUOTA):
        self.status_code = status
        self.text = message
        self.headers = ({} if retry_after is None
                        else {"Retry-After": str(retry_after)})

    def json(self):
        return {"error": {"code": self.status_code, "message": self.text,
                          "status": "RESOURCE_EXHAUSTED"}}


def api_error(status=429, **kw):
    return gspread.exceptions.APIError(StubResponse(status, **kw))


def archive_tab(rows=()):
    head = [["banner"], ["note"], [""], list(runner.ARCHIVE_HEADERS)]
    return FakeWorksheet(runner.TAB_ARCHIVE, head + [list(r) for r in rows])


ROW = ["2026-11-19:ASSIGNMENT_0900:T18", "2026-11-19", "ASSIGNMENT_0900",
       "2026-11-19T09:00:01+05:30", 13, 195, 5, "OK",
       "live=True; db=CONNECTED; late=False"]


# ---------------------------------------------------------------------------
# 1. Quota errors: what is transient, and how long we wait
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_quota_and_server_answers_are_transient(status):
    assert runner.is_transient_api_error(api_error(status)) is True


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_a_rejected_request_is_not_transient(status):
    """A 403 will be a 403 again in thirty seconds. Retrying it only burns
    the window the run has to meet its cutoff."""
    assert runner.is_transient_api_error(api_error(status)) is False


def test_a_non_api_exception_is_never_transient():
    assert runner.is_transient_api_error(ValueError("boom")) is False


def test_a_429_is_retried_and_then_succeeds():
    calls = {"n": 0}
    waits = []

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise api_error(429)
        return "the value"

    got = runner.retry(flaky, sleep=waits.append)
    assert got == "the value"
    assert calls["n"] == 3
    assert waits == [2.0, 4.0], "exponential backoff, base 2"


def test_the_backoff_is_bounded_and_does_not_sleep_after_the_last_try():
    """An unattended job must fail in a known number of seconds, and the
    wait after the final attempt is pure delay - nothing follows it."""
    waits = []

    def always():
        raise api_error(429)

    with pytest.raises(gspread.exceptions.APIError):
        runner.retry(always, attempts=4, sleep=waits.append)
    assert waits == [2.0, 4.0, 8.0], "3 waits for 4 attempts, not 4"


def test_a_retry_after_header_wins_over_the_computed_backoff():
    waits = []
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise api_error(429, retry_after=17)
        return "ok"

    assert runner.retry(flaky, sleep=waits.append) == "ok"
    assert waits == [17.0], "the server's own answer to 'how long'"


def test_each_wait_is_capped():
    waits = []
    with pytest.raises(gspread.exceptions.APIError):
        runner.retry(lambda: (_ for _ in ()).throw(api_error(429)),
                     attempts=8, cap=10.0, sleep=waits.append)
    assert max(waits) <= 10.0


def test_a_permanent_error_is_raised_without_waiting():
    waits = []
    with pytest.raises(gspread.exceptions.APIError):
        runner.retry(lambda: (_ for _ in ()).throw(api_error(403)),
                     sleep=waits.append)
    assert waits == []


# ---------------------------------------------------------------------------
# 2. The read that blew the budget: one column, not the whole grid
# ---------------------------------------------------------------------------

def test_the_archive_duplicate_check_never_reads_the_whole_grid():
    """This is the line that raised 429. The guard only ever needed the Run
    Key, so it reads column A and nothing else."""
    ws = archive_tab()
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    assert w.append_archive(list(ROW)) is True
    assert "get_all_values" not in ws.reads, (
        "append_archive is reading the full tab again")
    assert all(r.startswith("col_values") for r in ws.reads)


def test_the_archive_append_costs_two_narrow_reads():
    """Two: find the key, then read it back. It used to be two FULL reads."""
    ws = archive_tab()
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    w.append_archive(list(ROW))
    assert ws.reads == ["col_values(1)", "col_values(1)"]


def test_a_write_block_no_longer_reads_the_tab_to_size_its_clear():
    """The old `before = ws.get_all_values()` was used only for the clear
    range, and the grid's own dimensions already bound it: a value cannot
    exist outside col_count/row_count."""
    ws = FakeWorksheet("T", [["old"] * 21], col_count=21, row_count=500)
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    w.write_block("T", ["A", "B"], [{"A": 1, "B": 2}], banner="b")
    assert "get_all_values" not in ws.reads
    assert ws.cleared, "the grid must still be cleared"
    assert ws.cleared[0] == "A1:U500", "the whole declared grid"


def test_the_clear_still_covers_a_wider_old_layout():
    """The read was dropped, not the guarantee it protected: a 21-column
    report rewritten as 2 columns must leave nothing behind."""
    old = [["banner"] + [""] * 20, ["note"] + [""] * 20, [""] * 21,
           [f"old{i}" for i in range(21)], [f"v{i}" for i in range(21)]]
    ws = FakeWorksheet("T", old, col_count=21)
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    assert w.write_block("T", ["A", "B"], [{"A": 1, "B": 2}],
                         banner="b") is True
    assert all(c == "" for c in ws.grid[3][2:]), "old headers survived"
    assert all(c == "" for c in ws.grid[4][2:]), "old values survived"


def test_a_written_block_is_kept_for_the_styling_pass():
    """Styling re-read every tab it styled - two requests each, in the same
    minute as the writes. The checkpoint already knows the values."""
    ws = FakeWorksheet("T", [])
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    w.write_block("T", ["A"], [{"A": 1}], banner="b")
    assert w.values["T"][runner.R_HEAD - 1] == ["A"]
    assert w.values["T"][runner.R_HEAD] == ["1"]


def test_the_archive_read_survives_a_429_and_still_finds_the_key():
    """The whole point: the call that killed the 09:00 run is now retried."""
    ws = archive_tab()
    real = ws.col_values
    state = {"n": 0}

    def flaky(n):
        state["n"] += 1
        if state["n"] == 1:
            raise api_error(429)
        return real(n)

    ws.col_values = flaky
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    assert w.append_archive(list(ROW), ) is True
    assert [r[0] for r in ws.grid[4:]] == [ROW[0]]


# ---------------------------------------------------------------------------
# 3. PARTIAL_WRITE: the report landed, its index row did not
# ---------------------------------------------------------------------------

def test_partial_write_is_its_own_status_and_not_ok_or_failed():
    assert runner.PARTIAL_WRITE not in (runner.OK, runner.FAILED)
    assert runner.PARTIAL_WRITE == "PARTIAL_WRITE"


def test_partial_write_counts_as_a_spent_run_key():
    """The tabs were written. A re-run would re-read the sources at the
    later hour and restamp them - which is how a 09:11 task would land in
    the 09:00 snapshot."""
    entry = {"status": runner.PARTIAL_WRITE, "executed_at": "09:00:01"}
    assert runner.key_is_spent(entry) is True


def test_a_failed_run_still_does_not_spend_its_key():
    for status in (runner.FAILED, "DB_UNAVAILABLE", "COLLECTION_FAILED"):
        assert runner.key_is_spent({"status": status}) is False, status


def test_force_still_overrides_a_spent_partial_write():
    entry = {"status": runner.PARTIAL_WRITE}
    assert runner.key_is_spent(entry, force=True) is False


def test_the_run_is_recorded_before_the_archive_row_is_attempted():
    """The ordering defect. The ledger write must come FIRST, or a raise in
    `append_archive` erases the fact that the checkpoint happened."""
    body = RUNNER_SRC[RUNNER_SRC.index("def main("):]
    first_save = body.index("save_ledger(ledger)")
    append = body.index("writer.append_archive(archive_row)")
    assert first_save < append, (
        "save_ledger must run before append_archive, or a 429 there loses "
        "the whole run again")


def test_a_transient_archive_failure_is_caught_and_a_permanent_one_is_not():
    body = RUNNER_SRC[RUNNER_SRC.index("def main("):]
    block = body[body.index("results[TAB_ARCHIVE] = writer.append_archive"):]
    block = block[:block.index("if not all(results.values())")]
    assert "is_transient_api_error" in block
    assert "raise" in block, "a 403 here must still surface"
    assert "PARTIAL_WRITE" in block


def test_partial_write_exits_five():
    """0 ok, 1 failed, 3 skipped, 4 source unavailable, 5 index row owed:
    the scheduler's own history has to tell them apart."""
    tail = RUNNER_SRC[RUNNER_SRC.index("    db.close()"):]
    assert "if status == PARTIAL_WRITE:" in tail
    assert "return 5" in tail


# ---------------------------------------------------------------------------
# 4. Recovery: the owed row, with the original time on it
# ---------------------------------------------------------------------------

def test_a_recovered_row_keeps_the_checkpoints_own_time():
    """Requirement in one assertion: `Generated At` is when the sources were
    read, never when the index row was finally appended."""
    out = runner.recovered_archive_row(
        ROW, recovered_at="2026-11-19T11:05:00+05:30")
    assert out[runner.ARCH_GENERATED_AT] == "2026-11-19T09:00:01+05:30"
    assert "2026-11-19T11:05:00+05:30" in out[runner.ARCH_NOTES]
    assert "2026-11-19T09:00:01+05:30" in out[runner.ARCH_NOTES], (
        "the row must state the original time in words too, not only in a "
        "column a reader might skim past")


def test_a_recovered_row_says_so_in_its_status():
    out = runner.recovered_archive_row(ROW, recovered_at="t")
    assert runner.RECOVERED_MARK in out[runner.ARCH_STATUS]
    assert out[runner.ARCH_STATUS].startswith("OK")


def test_a_recovered_row_records_why_it_was_late():
    out = runner.recovered_archive_row(ROW, recovered_at="t",
                                       reason="HTTP 429: " + QUOTA)
    assert "429" in out[runner.ARCH_NOTES]


def test_annotating_twice_does_not_double_the_annotation():
    """A recovery that is run again must not grow the cell."""
    once = runner.recovered_archive_row(ROW, recovered_at="t1")
    twice = runner.recovered_archive_row(once, recovered_at="t2")
    assert twice[runner.ARCH_NOTES] == once[runner.ARCH_NOTES]
    assert twice[runner.ARCH_STATUS] == once[runner.ARCH_STATUS]


def test_a_short_row_is_padded_not_misaligned():
    out = runner.recovered_archive_row(["k", "d", "c", "t"], recovered_at="x")
    assert len(out) == len(runner.ARCHIVE_HEADERS)
    assert out[runner.ARCH_GENERATED_AT] == "t"


def test_pending_archive_finds_an_owed_row():
    led = {"runs": {"k": {"archive_pending": True, "archive_row": ROW}}}
    assert runner.pending_archive(led, "k")["archive_row"] == ROW


@pytest.mark.parametrize("entry", [
    {},
    {"archive_pending": False, "archive_row": ROW},
    {"archive_pending": True},                     # flag but no row
])
def test_pending_archive_is_none_when_nothing_is_owed(entry):
    assert runner.pending_archive({"runs": {"k": entry}}, "k") is None


# ---------------------------------------------------------------------------
# 5. Reconstruction: only what the surviving tab can evidence
# ---------------------------------------------------------------------------

def qa_tab(work_date="2026-11-19", stamp="2026-11-19T09:00:01+05:30",
           people=5):
    head = [["banner"], ["note"], [""], list(runner.QA_HEADERS)]
    rows = [[work_date, stamp, f"Employee {i}", 100 + i]
            for i in range(people)]
    return FakeWorksheet(runner.TAB_QA, head + rows)


def test_the_reconstruction_takes_its_time_from_the_published_tab():
    qa = qa_tab()
    row, gen = runner.reconstructed_archive_row(
        FakeBook([qa]), key="K", work_date="2026-11-19",
        label="ASSIGNMENT_0900")
    assert gen == "2026-11-19T09:00:01+05:30"
    assert row[runner.ARCH_GENERATED_AT] == "2026-11-19T09:00:01+05:30"
    assert row[6] == 5, "People is the tab's own row count"


def test_counts_that_cannot_be_evidenced_are_not_invented():
    """`Tasks` and `Updates` came from two tabs that a later refresh
    overwrote. NOT_RECOVERED is the honest cell; a number would be a guess
    that reads exactly like a measurement."""
    row, _ = runner.reconstructed_archive_row(
        FakeBook([qa_tab()]), key="K", work_date="2026-11-19",
        label="ASSIGNMENT_0900")
    assert row[4] == "NOT_RECOVERED"
    assert row[5] == "NOT_RECOVERED"
    assert "0" != row[4] and 0 != row[4]


def test_the_reconstruction_reads_only_the_qa_tab():
    """Requirement 8, as a test: BP-314501 was created at 09:11 and is on
    `Today's Assignments` after the 10:17 refresh. If the reconstruction
    read that tab, a 09:11 task would be counted into a 09:00 row. It must
    not open it at all."""
    qa = qa_tab()
    today = FakeWorksheet(runner.TAB_TODAY, [
        ["banner"], ["note"], [""], ["Work Date", "Assigned At", "BP Task ID"],
        ["2026-11-19", "2026-11-19T09:11:38+05:30", "BP-314501"]])
    runner.reconstructed_archive_row(
        FakeBook([qa, today]), key="K", work_date="2026-11-19",
        label="ASSIGNMENT_0900")
    assert today.reads == [], "the 10:17 tab was read into a 09:00 row"


def test_the_reconstruction_refuses_a_tab_for_another_date():
    """If the QA tab has moved on to the next work date it is no longer
    this checkpoint's report and cannot date it."""
    with pytest.raises(runner.RunError) as exc:
        runner.reconstructed_archive_row(
            FakeBook([qa_tab(work_date="2026-11-20")]), key="K",
            work_date="2026-11-19", label="ASSIGNMENT_0900")
    assert "2026-11-20" in str(exc.value)


def test_the_reconstruction_refuses_an_empty_tab():
    empty = FakeWorksheet(runner.TAB_QA, [["banner"], ["note"], [""],
                                          list(runner.QA_HEADERS)])
    with pytest.raises(runner.RunError):
        runner.reconstructed_archive_row(
            FakeBook([empty]), key="K", work_date="2026-11-19",
            label="ASSIGNMENT_0900")


# ---------------------------------------------------------------------------
# 6. Duplicate prevention, which is what makes a recovery safe to repeat
# ---------------------------------------------------------------------------

def test_replaying_a_recovery_updates_in_place_and_adds_no_second_row():
    ws = archive_tab()
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    first = runner.recovered_archive_row(ROW, recovered_at="t1")
    assert w.append_archive(list(first)) is True
    assert w.append_archive(list(first)) is True
    keys = [r[0] for r in ws.grid[runner.R_DATA - 1:] if r and r[0]]
    assert keys == [ROW[0]], f"duplicated: {keys}"


def test_a_recovery_does_not_disturb_another_days_row():
    other = ["2026-11-18:EOD_1500:T18", "2026-11-18", "EOD_1500",
             "2026-11-18T15:52:38+05:30", 12, 196, 5, "OK", "n"]
    ws = archive_tab([other])
    w = runner.SheetWriter(FakeBook([ws]), dry_run=False)
    w.append_archive(runner.recovered_archive_row(ROW, recovered_at="t"))
    keys = [r[0] for r in ws.grid[runner.R_DATA - 1:] if r and r[0]]
    assert keys == [other[0], ROW[0]]
    assert ws.grid[runner.R_DATA - 1][:4] == [str(c) for c in other[:4]]


def test_the_recovery_path_writes_no_tab_but_the_archive():
    """`--recover-archive` exists so that a complete 09:00 report is never
    rewritten in order to fix its index row."""
    body = RUNNER_SRC[RUNNER_SRC.index("def _recover_archive("):]
    body = body[:body.index("def _status(")]
    for forbidden in ("write_block", "append_escalations",
                      "append_late_arrivals", "collect(", "LiveDb"):
        assert forbidden not in body, (
            f"the archive recovery must not call {forbidden}")
    assert "append_archive" in body


def test_the_recovery_is_a_dry_run_unless_live_is_passed():
    body = RUNNER_SRC[RUNNER_SRC.index("def _recover_archive("):]
    body = body[:body.index("def _status(")]
    assert "dry_run=not args.live" in body


def test_the_recovery_refuses_when_nothing_is_owed():
    body = RUNNER_SRC[RUNNER_SRC.index("def _recover_archive("):]
    body = body[:body.index("def _status(")]
    assert "REFUSED" in body and "--reconstruct" in body


def test_a_recovery_marks_the_key_spent_with_the_original_time():
    """Otherwise the key stays unspent after the index row is fixed, and a
    later full re-run is still free to restamp the 09:00 tabs."""
    body = RUNNER_SRC[RUNNER_SRC.index("def _recover_archive("):]
    body = body[:body.index("def _status(")]
    tail = body[body.index('print(f"OK: one row appended') - 1500:]
    assert '"executed_at": row[ARCH_GENERATED_AT]' in body, (
        "the ledger must record the checkpoint's own time, not now")
    assert '"status": OK' in body
    assert "save_ledger(ledger)" in tail
    # and it must not be conditional on there having been a ledger entry
    assert "if entry:\n        entry2" not in body
