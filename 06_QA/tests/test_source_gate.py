"""A source that did not answer has no rows, and no rows is not zero rows.

The incident these exist for, in full, because the code they guard looks
harmless without it. On 2026-11-18:

* 09:00:02 - the checkpoint ran, the task database answered ("6 posts made
  on 2026-11-18, 164 still open"), and `Today's Assignments` was written
  with six verified assignments.
* 15:00:02 - the same checkpoint ran. The database refused the credential
  (`FATAL: password authentication failed for user "postgres"`). The run
  caught that, recorded `db=UNAVAILABLE`, and carried on with
  `posts_today = []` and `posts_open = []`.
* `write_block` clears the whole grid before writing, so the six rows were
  deleted and the tab was left with its headers. The tab's own work date
  still read 2026-11-18, so `archive_if_other_date` saw nothing to archive
  and no copy was kept anywhere.
* `15-00 EOD Validation` reconciled five employees against an empty set of
  open tasks and reported NO_UPDATE_FOUND for every one of them - a finding
  about five people manufactured out of a failed login.
* The run printed `status OK` and exited 0, because "OK" only ever meant
  "Google accepted what we sent", and it recorded a successful run key, so
  the recovery run would have been refused.

So the rules under test:

* an unread source is `DB_UNAVAILABLE` / `COLLECTION_FAILED`, never a row
  count, and nothing is derived from it;
* a tab whose source did not answer is **held**: not written empty, not
  cleared, with its note row saying why and row 1 left alone so the
  surviving rows keep their provenance;
* zero rows from a source that DID answer is a measurement, and is written;
* a feed failure for one person never withholds the rest;
* a rejected password is not retried, a refused socket is;
* a run that could not read its source does not spend its run key.

Nothing here touches Google, the database or the clock.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checks_1500 as c15             # noqa: E402
from collector import live_team18 as live            # noqa: E402
from collector import mywork_sheet as mw             # noqa: E402
from collector import source_gate as sg             # noqa: E402
from collector import task_queue as tq               # noqa: E402

import run_live_checkpoint as rl                      # noqa: E402

from test_live_team18 import (FakeBook, FakeClient,   # noqa: E402
                              FakeWorksheet, sheet_values, task_row)

SL = ZoneInfo("Asia/Colombo")
WORK_DATE = "2026-11-18"
CUTOFF = datetime(2026, 11, 18, 15, 0, tzinfo=SL)
READ_AT = datetime(2026, 11, 18, 15, 0, 2, tzinfo=SL)
STAMP = READ_AT.isoformat(timespec="seconds")

#: The real refusal, verbatim from the 15:00 log.
REFUSED = ('OperationalError: connection to server at "178.18.248.100", '
           'port 5435 failed: FATAL:  password authentication failed for '
           'user "postgres"')


# ---------------------------------------------------------------------------
# The states
# ---------------------------------------------------------------------------

def test_a_refused_connection_is_unavailable_not_empty():
    state = sg.task_source_state("UNAVAILABLE", REFUSED)
    assert state.state == sg.DB_UNAVAILABLE
    assert not state.usable
    assert "password authentication failed" in state.detail


def test_a_source_that_answered_is_usable():
    state = sg.task_source_state("CONNECTED", None)
    assert state.state == sg.COLLECTED
    assert state.usable


def test_a_query_that_failed_after_connecting_is_collection_failed():
    """The more dangerous case: a partial row set looks like a whole one."""
    state = sg.task_source_state("CONNECTED", None,
                                 query_error="OperationalError: EOF detected")
    assert state.state == sg.COLLECTION_FAILED
    assert not state.usable


def test_a_database_never_consulted_is_not_a_measurement_either():
    for status in (None, "NOT_CONNECTED", "CLOSED"):
        state = sg.task_source_state(status, None)
        assert state.state == sg.NOT_CONSULTED
        assert not state.usable


def test_every_unusable_state_is_listed_as_unusable():
    """`UNUSABLE` drives the exit code, so it must not fall behind."""
    for status, blocker in (("UNAVAILABLE", REFUSED), (None, None),
                            ("NOT_CONNECTED", None)):
        assert sg.task_source_state(status, blocker).state in sg.UNUSABLE
    assert sg.COLLECTED not in sg.UNUSABLE


def test_the_notice_names_the_state_the_tab_and_the_time():
    notice = sg.task_source_state("UNAVAILABLE", REFUSED).notice(
        tab="Today's Assignments", label="EOD_1500", stamp=STAMP)
    assert sg.DB_UNAVAILABLE in notice
    assert "Today's Assignments" in notice
    assert STAMP in notice
    assert "NOT updated" in notice and "NOT cleared" in notice
    # A reader of this one cell must not be able to read the rows below it
    # as a 15:00 figure.
    assert "last verified reading" in notice


# ---------------------------------------------------------------------------
# What may be written
# ---------------------------------------------------------------------------

DERIVED = rl.DB_DERIVED_TABS


def test_the_database_derived_tabs_are_not_written_when_it_is_silent():
    unavailable = sg.task_source_state("UNAVAILABLE", REFUSED)
    for tab in (rl.TAB_TODAY, rl.TAB_EOD, rl.TAB_LATE):
        assert not sg.may_write(tab, unavailable, db_derived=DERIVED)


def test_the_sheet_derived_tabs_are_written_anyway():
    """The employees' own sheets were read successfully. Withholding their
    updates because of a database fault would hide good evidence."""
    unavailable = sg.task_source_state("UNAVAILABLE", REFUSED)
    for tab in (rl.TAB_UPDATES, rl.TAB_QA, rl.TAB_ESC, rl.TAB_ARCHIVE):
        assert sg.may_write(tab, unavailable, db_derived=DERIVED)


def test_everything_is_written_when_the_source_answered():
    ok = sg.task_source_state("CONNECTED", None)
    for tab in (rl.TAB_TODAY, rl.TAB_EOD, rl.TAB_LATE, rl.TAB_UPDATES):
        assert sg.may_write(tab, ok, db_derived=DERIVED)


def test_the_three_tabs_at_risk_are_exactly_the_ones_declared():
    """Today's Assignments, the 15:00 tab and the late-arrival log are the
    tabs built from `person_board_post`. If a fourth is ever added, this
    fails until it is classified."""
    assert set(rl.DB_DERIVED_TABS) == {rl.TAB_TODAY, rl.TAB_EOD, rl.TAB_LATE}


# ---------------------------------------------------------------------------
# Retrying, and not retrying
# ---------------------------------------------------------------------------

def test_a_rejected_password_is_not_retried():
    assert not sg.is_transient(REFUSED)


def test_a_missing_pg_hba_entry_is_not_retried():
    assert not sg.is_transient(
        'OperationalError: no pg_hba.conf entry for host "123.231.100.18"')


@pytest.mark.parametrize("message", [
    "OperationalError: timeout expired",
    "OperationalError: could not connect to server: Connection refused",
    "OperationalError: server closed the connection unexpectedly",
    "OperationalError: the database system is starting up",
])
def test_a_network_failure_is_retried(message):
    assert sg.is_transient(message)


def test_an_unrecognised_failure_is_retried():
    """One extra attempt costs seconds; not retrying a transient fault
    costs the checkpoint."""
    assert sg.is_transient("OperationalError: something new")


def test_the_connect_path_stops_trying_on_a_permanent_refusal(monkeypatch):
    import psycopg2
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise psycopg2.OperationalError(
            'FATAL:  password authentication failed for user "postgres"')

    monkeypatch.setattr(psycopg2, "connect", boom)
    db = live.LiveDb(dsn="postgresql://u:p@h:5432/d")
    assert db.connect(attempts=3, sleep=lambda s: None) is False
    assert db.status == "UNAVAILABLE"
    assert len(calls) == 1, "a rejected password was tried more than once"


def test_the_connect_path_retries_a_refused_socket(monkeypatch):
    import psycopg2
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise psycopg2.OperationalError("could not connect to server: "
                                        "Connection refused")

    slept = []
    monkeypatch.setattr(psycopg2, "connect", boom)
    db = live.LiveDb(dsn="postgresql://u:p@h:5432/d")
    assert db.connect(attempts=3, sleep=slept.append) is False
    assert len(calls) == 3
    assert slept == [2.0, 4.0], "the backoff did not grow"


def test_a_failure_never_carries_the_dsn_into_the_message(monkeypatch):
    """A DSN holds a password. Only the exception's own text is kept."""
    import psycopg2
    secret = "postgresql://postgres:s3cr3t-pw@example.invalid:5435/db"

    def boom(*a, **k):
        raise psycopg2.OperationalError("FATAL:  password authentication "
                                        "failed for user \"postgres\"")

    monkeypatch.setattr(psycopg2, "connect", boom)
    db = live.LiveDb(dsn=secret)
    db.connect(attempts=1, sleep=lambda s: None)
    assert "s3cr3t-pw" not in (db.blocker or "")
    assert "example.invalid" not in (db.blocker or "")


# ---------------------------------------------------------------------------
# Collection: what comes back when the database is silent
# ---------------------------------------------------------------------------

class FakeDb:
    """A task database that answers, refuses, or breaks mid-read."""

    def __init__(self, *, status="CONNECTED", blocker=None, rows=None,
                 fail_on_query=False):
        self.status = status
        self.blocker = blocker
        self.rows = rows if rows is not None else []
        self.fail_on_query = fail_on_query
        self.attempts = 1
        self.queries: list[str] = []

    def query(self, sql, params=None):
        self.queries.append(sql[:40])
        if self.fail_on_query:
            raise RuntimeError("server closed the connection unexpectedly")
        return list(self.rows)

    def close(self):
        pass


def post(post_id=901, *, staff_id=325, hour=9, minute=27, text="Review"):
    return {"post_id": post_id, "staff_id": staff_id, "priority": "URGENT",
            "text": text, "detail": "", "due_on": None,
            "created_at": datetime(2026, 11, 18, hour, minute, tzinfo=SL),
            "created_by": "SYSTEM", "owner_bot": None, "author_llm": None,
            "source_ref": "", "closed_at": None, "close_note": None,
            "gate_verdict": "PASS", "gate_rule": None, "gate_reason": None,
            "gate_decided_at": None, "first_shown_at": None,
            "sheet_pos": None}


SOURCES = [{"staff_id": 325, "employee": "Member One", "sheet_id": "s325"},
           {"staff_id": 136, "employee": "Member Two", "sheet_id": "s136"}]


def mywork_book(refs=("BP-294281",)):
    rows = [task_row(ref, update="✅ DONE", source="from the PH bot",
                     what="Review three pages", note="done",
                     proof="https://example.test/p") for ref in refs]
    return FakeBook([FakeWorksheet("Sheet1", sheet_values(rows))])


def collected(db, *, failing=()):
    client = FakeClient({"s325": mywork_book(), "s136": mywork_book()},
                        failing=failing)
    return rl.collect(work_date=WORK_DATE, cutoff=CUTOFF, read_at=READ_AT,
                      client=client, sources=SOURCES, db=db,
                      cfg=tq.load_pilot_config(), publishers={})


def test_a_silent_database_yields_no_assignment_rows_at_all():
    out = collected(FakeDb(status="UNAVAILABLE", blocker=REFUSED))
    assert out["task_source"].state == sg.DB_UNAVAILABLE
    assert out["today_rows"] == []
    assert out["late_rows"] == []
    # And nothing was asked of a database that was not connected.
    assert out["posts_today"] == []


def test_a_database_that_answered_with_nothing_is_a_real_zero():
    """A quiet day is a measurement. The tab is written, and written empty:
    "nobody was assigned anything today" is a true and useful answer when a
    source actually said it."""
    out = collected(FakeDb(status="CONNECTED", rows=[]))
    assert out["task_source"].state == sg.COLLECTED
    assert out["task_source"].usable
    assert out["today_rows"] == []
    assert sg.may_write(rl.TAB_TODAY, out["task_source"], db_derived=DERIVED)


def test_a_database_that_answered_is_used():
    out = collected(FakeDb(status="CONNECTED", rows=[post(294281)]))
    assert out["task_source"].usable
    assert len(out["today_rows"]) == 1
    assert out["today_rows"][0]["BP Task ID"] == "BP-294281"


def test_a_query_that_breaks_mid_read_discards_the_partial_answer():
    out = collected(FakeDb(status="CONNECTED", rows=[post()],
                           fail_on_query=True))
    assert out["task_source"].state == sg.COLLECTION_FAILED
    assert out["today_rows"] == []
    assert out["facts"] == {}


def test_one_dead_feed_never_withholds_the_other_four_people():
    """A partial feed failure is a different fault, already handled: the
    person whose sheet could not be read gets one SOURCE_UNAVAILABLE row,
    so they are never silently absent, and everybody else is unaffected."""
    out = collected(FakeDb(status="CONNECTED", rows=[post()]),
                    failing=("s136",))
    assert out["task_source"].usable
    states = {s.staff_id: s.read_state for s in out["sheets"]}
    assert states[325] == mw.READ_OK
    assert states[136] != mw.READ_OK
    said = [r for r in out["update_rows"]
            if r["Staff ID"] == 136 and r["Status Read As"]
            == "SOURCE_UNAVAILABLE"]
    assert len(said) == 1
    assert any(r["Staff ID"] == 325 and r["BP Task ID"]
               for r in out["update_rows"])


def test_an_empty_open_task_set_would_manufacture_a_finding_per_person():
    """Why the 15:00 tab is held rather than written.

    This is what the 15:00 run published on 2026-11-18: five employees, no
    tasks, NO_UPDATE_FOUND each. The gate is what stops it reaching the
    workbook; the arithmetic itself is innocent and still does this, so the
    gate is the only thing standing between a failed login and a finding
    about a person.
    """
    source = sg.task_source_state("UNAVAILABLE", REFUSED)
    out = collected(FakeDb(status="UNAVAILABLE", blocker=REFUSED))
    tasks = rl.eod_tasks(out, cutoff=CUTOFF)
    health = rl.feed_health_map(out["sheets"], observed_at=READ_AT,
                                cfg=tq.load_pilot_config())
    report = c15.reconcile(tasks, tq.load_pilot_config(),
                           work_date=WORK_DATE, cutoff=CUTOFF, health=health)
    counts = report.counts()
    # Everyone whose feed WAS readable is reported as having done nothing,
    # which is the manufactured finding. Nobody is reported as verified.
    readable = [s.staff_id for s in out["sheets"]
                if s.read_state == mw.READ_OK]
    assert counts.get("NO_UPDATE_FOUND") == len(readable)
    assert "VERIFIED_COMPLETED" not in counts
    assert not sg.may_write(rl.TAB_EOD, source, db_derived=DERIVED)


# ---------------------------------------------------------------------------
# Holding a tab: what `preserve` does and does not touch
# ---------------------------------------------------------------------------

def tab_with_six_rows(title="Today's Assignments"):
    """A tab as the 09:00 run left it."""
    head = list(live.TODAYS_HEADERS)
    grid = [["banner: work date 2026-11-18 | cutoff 09:00 | read 09:00:02"]
            + [""] * (len(head) - 1),
            ["NOT VERIFIED ..."] + [""] * (len(head) - 1),
            [""] * len(head),
            head]
    for i in range(6):
        row = [WORK_DATE, "2026-11-18T08:4%d:00+05:30" % i, "", "Member One",
               "325", f"BP-29428{i}", "Review three pages", "URGENT", "",
               "SYSTEM", "SYSTEM", "SYSTEM", "", "OPEN", "ON_SHEET",
               "VERIFIED"]
        grid.append(row[:len(head)])
    return FakeWorksheet(title, grid)


def held(ws, *, dry_run=False):
    book = FakeBook([ws])
    writer = rl.SheetWriter(book, dry_run=dry_run)
    notice = sg.task_source_state("UNAVAILABLE", REFUSED).notice(
        tab=ws.title, label="EOD_1500", stamp=STAMP)
    ok = writer.preserve(ws.title, notice=notice,
                         headers=live.TODAYS_HEADERS)
    return writer, ok, notice


def test_holding_a_tab_clears_nothing():
    ws = tab_with_six_rows()
    before = ws.get_all_values()
    writer, ok, _ = held(ws)
    assert ok
    assert ws.cleared == [], "a held tab must never be cleared"
    assert ws.get_all_values()[3:] == before[3:]


def test_holding_a_tab_keeps_all_six_verified_rows():
    ws = tab_with_six_rows()
    held(ws)
    refs = [r[5] for r in ws.get_all_values()[4:] if len(r) > 5 and r[5]]
    assert len(refs) == 6
    assert "BP-294281" in refs


def test_holding_a_tab_leaves_row_one_alone():
    """Row 1 dates the rows that are still there. Overwriting it would take
    away the one thing that makes them readable."""
    ws = tab_with_six_rows()
    before = ws.get_all_values()[0]
    held(ws)
    assert ws.get_all_values()[0] == before
    assert "09:00:02" in ws.get_all_values()[0][0]


def test_holding_a_tab_writes_the_reason_into_the_note_row():
    ws = tab_with_six_rows()
    _, _, notice = held(ws)
    assert ws.get_all_values()[1][0] == notice
    assert [rng for rng, _ in ws.updates] == ["A2"]


def test_holding_records_the_tab_as_held_not_written():
    ws = tab_with_six_rows()
    writer, _, _ = held(ws)
    assert writer.preserved == [ws.title]
    assert writer.written == []


def test_a_dry_run_holds_without_touching_the_tab():
    ws = tab_with_six_rows()
    writer, ok, _ = held(ws, dry_run=True)
    assert ok and writer.preserved == [ws.title]
    assert ws.updates == [] and ws.cleared == []


def test_a_tab_that_does_not_exist_yet_is_created_with_its_headers():
    """Nothing can be lost, and an absent tab would be its own puzzle."""
    book = FakeBook([])
    writer = rl.SheetWriter(book, dry_run=False)
    notice = sg.task_source_state("UNAVAILABLE", REFUSED).notice(
        tab=rl.TAB_EOD, label="EOD_1500", stamp=STAMP)
    assert writer.preserve(rl.TAB_EOD, notice=notice,
                           headers=rl.EOD_HEADERS)
    grid = book.tabs[rl.TAB_EOD].get_all_values()
    assert grid[0][0] == notice
    assert grid[3] == list(rl.EOD_HEADERS)
    assert len(grid) == 4, "a held tab is created with no body rows"


def test_writing_a_block_is_what_destroys_the_rows():
    """The counterpart, kept deliberately: `write_block` clears the whole
    grid first, so handing it an empty row list deletes the tab's contents.
    That is correct behaviour for a reading that happened, and catastrophic
    for one that did not - which is why the gate is upstream of it and not
    inside it."""
    ws = tab_with_six_rows()
    writer = rl.SheetWriter(FakeBook([ws]), dry_run=False)
    writer.write_block(ws.title, live.TODAYS_HEADERS, [], banner="b")
    assert ws.cleared, "write_block is expected to clear"
    body = [r for r in ws.get_all_values()[4:] if any(c for c in r)]
    assert body == []


# ---------------------------------------------------------------------------
# Re-running after recovery
# ---------------------------------------------------------------------------

def test_a_successful_run_spends_its_key():
    assert rl.key_is_spent({"status": "OK", "executed_at": STAMP})


def test_a_run_that_lost_its_source_does_not_spend_its_key():
    for status in sg.UNUSABLE:
        assert not rl.key_is_spent({"status": status, "executed_at": STAMP})


def test_a_failed_run_does_not_spend_its_key():
    assert not rl.key_is_spent({"status": "FAILED", "executed_at": STAMP})


def test_a_first_run_has_no_key_to_spend():
    assert not rl.key_is_spent(None)


def test_force_and_partial_runs_ignore_the_key():
    spent = {"status": "OK", "executed_at": STAMP}
    assert not rl.key_is_spent(spent, force=True)
    assert not rl.key_is_spent(spent, only=["Today's Assignments"])


# ---------------------------------------------------------------------------
# The wiring, asserted on the runner's own source
# ---------------------------------------------------------------------------

RUNNER = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
    encoding="utf-8")


def test_the_runner_gates_every_database_derived_write():
    """Each of the three tabs is written behind `may_write` and held in the
    other branch. A grep, because the alternative is a live Google write."""
    for tab in ("TAB_TODAY", "TAB_EOD", "TAB_LATE"):
        assert f"may_write({tab})" in RUNNER
        assert f"hold({tab}" in RUNNER


def test_the_runner_never_prints_a_row_count_it_did_not_collect():
    assert "Today's Assignments rows NOT COLLECTED" in RUNNER


def test_the_runner_reports_the_source_state_as_the_run_status():
    assert "status = task_source.state" in RUNNER


def test_the_runner_exits_non_zero_when_a_source_was_missing():
    assert "return 4 if status in sg.UNUSABLE else 1" in RUNNER


def test_the_fifteen_hundred_report_is_not_built_without_its_source():
    """`eod_report` stays None, so `route_eod_report` cannot raise an
    escalation about a person out of an empty task set either."""
    gated = RUNNER.split("eod_report = None")[1]
    assert "hold(TAB_EOD, EOD_HEADERS)" in gated.split("elif")[0]
