"""The one write path: what it writes, and what it refuses.

The expensive failure this guards is recorded in CLAUDE.md. A row can have
all twelve fields filled, read a confident OK on the tab, reach
`fn_task_submit`, trip MD-094 Q19, and be accepted and closed in the same
instant with QUALITY_HOLD. The employee never sees the task and nothing
fails loudly. That is how BP-294275 was lost, so this form runs the VALUE
rules, not only a presence check - and runs them again on the server at the
moment of writing, not only when rendering a preview.

Google is never contacted here. A fake worksheet stands in, so the readback,
the column mapping and the idempotency key are all exercised without a live
write. The live write needs the user's go-ahead (CLAUDE.md), and that is a
separate, deliberate act.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_teams, sheet_writer, task_form  # noqa: E402

TEAM = 18


@pytest.fixture(autouse=True)
def _audit_to_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_WRITE_AUDIT",
                       str(tmp_path / "writes.jsonl"))
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


@pytest.fixture
def roster():
    return [m.name for m in ph_teams.team(TEAM).members]


@pytest.fixture
def good(roster):
    row = task_form.blank_row()
    row.update({
        "Assigned To": roster[0],
        "Publisher": roster[-1],
        "Task Title": "Update the lifestyle images for SKU 1234",
        "Instructions": ("Replace the four lifestyle images on SKU 1234 "
                         "with the new studio set, keeping the main image "
                         "unchanged, and check each renders on mobile."),
        "Deliverable": ("Four replaced lifestyle images live on the "
                        "listing with the main image untouched."),
        "Acceptance Criteria": ("All four show the new studio set, no "
                                "stretched crops, screenshot attached."),
        "Priority": task_form.priority_choices()[0],
        "Objective": "OBJ-1",
        "Objective How": "Better images lift conversion on this ASIN.",
        "Value \u00a3/week": "120",
        "Assignment Date": "2026-12-09",
        "Deadline": "2026-12-11",
    })
    return row


class FakeSheet:
    """A worksheet that records what it was told to append."""

    def __init__(self, headers=None, corrupt=False):
        self.headers = headers if headers is not None else (
            ["Task ID", "BP Ref"] +
            [f.column for f in task_form.fields()] +
            ["Sync Status", "Current Status"])
        self.rows = [self.headers]
        self.corrupt = corrupt

    def get_values(self, _range):
        """The writer scans for the header row instead of assuming row 1.

        The live Team 18 queue carries a banner on rows 1-3, so the
        header is found, not taken on trust. This fake has no banner, so
        the scan should settle on row 1.
        """
        return [list(r) for r in self.rows[:sheet_writer.HEADER_SCAN_ROWS]]

    def row_values(self, number):
        if number > len(self.rows):
            return []
        row = list(self.rows[number - 1])
        if self.corrupt and number > 1:
            row[2] = "something else entirely"
        return row

    def col_values(self, _index):
        return [r[0] if r else "" for r in self.rows]

    def append_row(self, values, value_input_option=None, table_range=None):
        self.rows.append(list(values))
        # Sheets reports where the row landed; the writer reads the row
        # number from here rather than counting a column the publisher
        # leaves blank.
        landed = len(self.rows)
        return {"updates": {"updatedRange": f"'Queue'!A{landed}:Z{landed}"}}


class FakeClient:
    def __init__(self, sheet):
        self.sheet = sheet

    def open_by_key(self, _key):
        return self

    def worksheet(self, _tab):
        return self.sheet


def write(row, sheet=None, **kw):
    sheet = sheet or FakeSheet()
    kw.setdefault("commit", True)
    kw.setdefault("team_id", TEAM)
    kw.setdefault("client", FakeClient(sheet))
    return sheet, sheet_writer.append_task(row, **kw)


# --- the happy path, and it is still checked ---------------------------------

def test_a_valid_task_is_written_and_read_back(good, roster):
    sheet, out = write(good, assignees=roster)
    assert out.state == sheet_writer.SAVED
    assert out.readback_ok
    assert out.row_number == 2


def test_the_values_land_under_their_own_headers(good, roster):
    """Writing by position instead of by header is how a value lands in the
    wrong column."""
    sheet, out = write(good, assignees=roster)
    written = dict(zip(sheet.headers, sheet.rows[1]))
    for item in task_form.fields():
        assert written[item.column] == good[item.column]


def test_a_readback_mismatch_is_not_reported_as_saved(good, roster):
    """An HTTP 200 is not evidence that the row is there and correct."""
    sheet, out = write(good, sheet=FakeSheet(corrupt=True), assignees=roster)
    assert out.state == sheet_writer.FAILED
    assert not out.readback_ok
    assert "reading it back" in out.reason


# --- what it will not write --------------------------------------------------

@pytest.fixture
def no_workbooks_configured(monkeypatch, tmp_path):
    """Pin "no group has a workbook" for the tests that are ABOUT that.

    These used to rely on the machine happening to have no
    config/sheets.json, which made them pass for the wrong reason: on a
    developer machine with a real config they failed, and on a bare CI
    box they passed without the registry ever being asked. It also meant
    the suite read whatever real workbook ids were lying around.

    `ph_teams.all_teams` is lru_cached and reads the registry once, so
    the cache is cleared on the way in and on the way out - otherwise
    this fixture would leak its empty registry into every later test.
    """
    from department_eod import ph_teams
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_FILE",
                       str(tmp_path / "absent.json"))
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", "")
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


def test_a_team_with_no_workbook_is_refused_not_redirected(
        good, roster, no_workbooks_configured):
    """There is no fallback. The only id to fall back on is another team's,
    and appending one team's task to another team's queue is a cross-team
    write no reader would catch."""
    _, out = write(good, team_id=19, assignees=roster)
    assert out.state == sheet_writer.REFUSED
    assert "no configured workbook" in out.reason
    assert "another team's" in out.reason


def test_an_unknown_team_is_refused(good):
    _, out = write(good, team_id=99)
    assert out.state == sheet_writer.REFUSED


def test_a_row_the_publisher_would_reject_is_never_written(good, roster):
    """The gate that was skipped when BP-294275 was lost."""
    bad = dict(good)
    bad["Priority"] = "HIGH"
    sheet, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED
    assert len(sheet.rows) == 1, "a rejected row still reached the sheet"


def test_an_unknown_priority_is_refused_because_it_would_publish_as_task(
        good, roster):
    bad = dict(good)
    bad["Priority"] = "P9"
    _, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED


def test_an_assignee_outside_the_roster_is_refused(good, roster):
    bad = dict(good)
    bad["Assigned To"] = "Someone Not On This Team"
    _, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED


def test_a_deadline_before_the_assignment_date_is_refused(good, roster):
    bad = dict(good)
    bad["Deadline"] = "2026-12-01"
    _, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED


def test_a_missing_field_is_refused(good, roster):
    bad = dict(good)
    bad["Deliverable"] = ""
    _, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED


@pytest.mark.parametrize("column", ["Task ID", "BP Ref", "Sync Status",
                                    "Current Status"])
def test_a_publisher_owned_column_is_never_written(good, roster, column):
    """Task IDs and BP references are issued by the publisher. Writing one
    here would fake a publishing state."""
    bad = dict(good)
    bad[column] = "TMP-18-9999"
    _, out = write(bad, assignees=roster)
    assert out.state == sheet_writer.REFUSED
    assert column in out.reason


def test_a_sheet_missing_a_contract_column_is_refused(good, roster):
    """Writing by position into a sheet whose columns differ would put
    values under the wrong headers."""
    short = FakeSheet(headers=["Task ID", "Assigned To", "Task Title"])
    _, out = write(good, sheet=short, assignees=roster)
    assert out.state == sheet_writer.REFUSED
    assert "missing the column" in out.reason


def test_a_sheet_with_no_header_row_is_refused(good, roster):
    _, out = write(good, sheet=FakeSheet(headers=[]), assignees=roster)
    assert out.state == sheet_writer.REFUSED


# --- dry run is the default --------------------------------------------------

def test_nothing_is_written_without_commit(good, roster):
    sheet = FakeSheet()
    out = sheet_writer.append_task(good, team_id=TEAM,
                                   client=FakeClient(sheet),
                                   assignees=roster)
    assert out.state == sheet_writer.DRY_RUN
    assert len(sheet.rows) == 1


def test_a_dry_run_still_names_the_target(good, roster):
    out = sheet_writer.append_task(good, team_id=TEAM, assignees=roster)
    assert "Utharsika" in out.reason


# --- duplicates --------------------------------------------------------------

def test_the_same_key_twice_does_not_append_twice(good, roster):
    """A double click, a refresh and a retry all resubmit the same key."""
    sheet = FakeSheet()
    client = FakeClient(sheet)
    first = sheet_writer.append_task(good, team_id=TEAM, commit=True,
                                     client=client, assignees=roster,
                                     idempotency_key="k-1")
    second = sheet_writer.append_task(good, team_id=TEAM, commit=True,
                                      client=client, assignees=roster,
                                      idempotency_key="k-1")
    assert first.state == sheet_writer.SAVED
    assert second.state == sheet_writer.DUPLICATE
    assert len(sheet.rows) == 2, "the second submit appended another row"


def test_a_duplicate_reports_the_original_row(good, roster):
    sheet = FakeSheet()
    client = FakeClient(sheet)
    sheet_writer.append_task(good, team_id=TEAM, commit=True, client=client,
                             assignees=roster, idempotency_key="k-2")
    again = sheet_writer.append_task(good, team_id=TEAM, commit=True,
                                     client=client, assignees=roster,
                                     idempotency_key="k-2")
    assert again.row_number == 2
    assert "already saved" in again.reason


def test_two_different_keys_do_append_twice(good, roster):
    """Idempotency must not swallow a genuine second task.

    "Genuine" now means a *different* task. The row is also matched
    against the Sheet on title + person + assignment date, because the
    audit log the key is checked against does not survive a request on
    the serverless host, so the key alone would stop nothing there. Two
    keys for two real tasks must still both land - that is what this
    asserts; the identical case is asserted below.
    """
    sheet = FakeSheet()
    client = FakeClient(sheet)
    for key, title in (("a", "Reshoot SKU 1234's gallery images"),
                       ("b", "Reshoot SKU 5678's gallery images")):
        row = dict(good)
        row["Task Title"] = title
        sheet_writer.append_task(row, team_id=TEAM, commit=True,
                                 client=client, assignees=roster,
                                 idempotency_key=key)
    assert len(sheet.rows) == 3, [r[4] for r in sheet.rows[1:]]


def test_two_different_keys_cannot_append_the_same_task_twice(good, roster):
    """The durable half of the guard: the Sheet is asked, not just the log.

    A retry that reaches a fresh serverless instance arrives with a new
    key and an empty audit log. Without this the second attempt appends
    a second identical row to the lead's queue.
    """
    sheet = FakeSheet()
    client = FakeClient(sheet)
    states = []
    for key in ("a", "b"):
        out = sheet_writer.append_task(good, team_id=TEAM, commit=True,
                                       client=client, assignees=roster,
                                       idempotency_key=key)
        states.append(out.state)
    assert states == [sheet_writer.SAVED, sheet_writer.DUPLICATE], states
    assert len(sheet.rows) == 2, "a second identical row was written"


# --- audit -------------------------------------------------------------------

def test_every_attempt_is_audited(good, roster, tmp_path):
    write(good, assignees=roster)
    lines = (tmp_path / "writes.jsonl").read_text(encoding="utf-8")
    entry = json.loads(lines.splitlines()[-1])
    assert entry["state"] == sheet_writer.SAVED
    assert entry["team"] == str(TEAM)


def test_a_refusal_is_audited_too(good, roster, tmp_path,
                                  no_workbooks_configured):
    write(good, team_id=19, assignees=roster)
    entry = json.loads((tmp_path / "writes.jsonl")
                       .read_text(encoding="utf-8").splitlines()[-1])
    assert entry["state"] == sheet_writer.REFUSED


def test_the_audit_records_who_attempted_it(good, roster, tmp_path):
    write(good, assignees=roster, actor="a-user")
    entry = json.loads((tmp_path / "writes.jsonl")
                       .read_text(encoding="utf-8").splitlines()[-1])
    assert entry["actor"] == "a-user"


def test_the_audit_never_stores_a_spreadsheet_id(good, roster, tmp_path):
    write(good, assignees=roster)
    assert "docs.google" not in (tmp_path / "writes.jsonl").read_text(
        encoding="utf-8")


# --- the module does not reach past its boundary -----------------------------

def test_it_never_writes_to_postgresql():
    """The board belongs to the publisher. A direct write would bypass the
    idempotency key, the gates and the audit trail at once."""
    text = Path(sheet_writer.__file__).read_text(encoding="utf-8")
    for forbidden in ("psycopg", "INSERT INTO", "fn_task_submit", "cursor("):
        assert forbidden not in text


def test_it_issues_no_task_id_or_bp_reference():
    text = Path(sheet_writer.__file__).read_text(encoding="utf-8")
    assert "TMP-" not in text
    assert "BOT-BP" not in text
