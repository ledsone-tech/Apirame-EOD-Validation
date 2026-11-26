"""A Digital Marketing run cannot touch the Utharsika workbook.

This is the requirement the rest of the DM work is built around, so it is
tested as a property of the guard rather than as a property of one call
site: whatever supplies the target - the credential file, the environment
variable, or a `--sheet-id` typed by hand - a workbook that is not this
team's own is refused BEFORE anything is written.

The tests build their own delivery files in `tmp_path`. None of them reads
the real `~/.eod_secrets`, so the suite behaves the same on a machine that
has never been configured for either team.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from collector import dm_workbook as dw
from collector import team_profile as tp
from collector import workbook_guard as wg

TEAM18_BOOK = "1-UTHARSIKA-WORKBOOK-ID-0000000000000000000"
DM_BOOK = "1-DIGITAL-MARKETING-WORKBOOK-ID-00000000000"
STRANGER = "1-SOME-OTHER-SPREADSHEET-ENTIRELY-000000000"


@pytest.fixture
def teams(tmp_path, monkeypatch):
    """Both teams configured, each pointed at its own workbook."""
    t18 = tmp_path / "team18_delivery.json"
    dm = tmp_path / "dm_delivery.json"
    t18.write_text(json.dumps({"dsn": "postgresql://x",
                               "spreadsheet_id": TEAM18_BOOK}),
                   encoding="utf-8")
    dm.write_text(json.dumps({"dsn": "postgresql://x",
                              "spreadsheet_id": DM_BOOK}), encoding="utf-8")
    profiles = (replace(tp.TEAM18, delivery_file=t18),
                replace(tp.DM, delivery_file=dm))
    monkeypatch.setattr(tp, "_PROFILES", profiles)
    # The env overrides must not leak in from the developer's machine.
    monkeypatch.delenv(tp.TEAM18.delivery_env, raising=False)
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)
    return {p.key: p for p in profiles}


class _Book:
    """What gspread hands back from `open_by_key`."""

    def __init__(self, sheet_id):
        self.id = sheet_id


# ---------------------------------------------------------------------------
# The requirement, stated directly
# ---------------------------------------------------------------------------

def test_a_dm_run_cannot_write_the_utharsika_workbook(teams):
    with pytest.raises(wg.CrossTeamWriteError) as exc:
        wg.assert_target(_Book(TEAM18_BOOK), teams["dm"])
    message = str(exc.value)
    assert "Digital Marketing" in message
    assert "team18" in message
    assert "refusing to write" in message


def test_a_team18_run_cannot_write_the_dm_workbook(teams):
    """The isolation runs both ways, or it is not isolation."""
    with pytest.raises(wg.CrossTeamWriteError, match="'dm'"):
        wg.assert_target(_Book(DM_BOOK), teams["team18"])


def test_each_team_may_write_its_own_workbook(teams):
    assert wg.assert_target(_Book(DM_BOOK), teams["dm"]) == DM_BOOK
    assert (wg.assert_target(_Book(TEAM18_BOOK), teams["team18"])
            == TEAM18_BOOK)


def test_a_workbook_belonging_to_neither_team_is_refused(teams):
    """A typo in a --sheet-id must not reach a stranger's spreadsheet."""
    with pytest.raises(wg.CrossTeamWriteError, match="not the one"):
        wg.assert_target(_Book(STRANGER), teams["dm"])


@pytest.mark.parametrize("target", [TEAM18_BOOK, STRANGER])
def test_a_hand_typed_sheet_id_is_checked_the_same_way(teams, target):
    """`--sheet-id` is a string like any other and gets no exemption."""
    with pytest.raises(wg.CrossTeamWriteError):
        wg.assert_target(target, teams["dm"])


def test_an_environment_override_cannot_point_dm_at_team18(
        teams, tmp_path, monkeypatch):
    """Redirecting DM's credential file redirects WHICH workbook is its
    own - so the guard then refuses the DM workbook, not the Team 18 one.
    Either way the two teams never both write one book."""
    rogue = tmp_path / "rogue.json"
    rogue.write_text(json.dumps({"spreadsheet_id": TEAM18_BOOK}),
                     encoding="utf-8")
    monkeypatch.setenv(tp.DM.delivery_env, str(rogue))
    with pytest.raises(wg.CrossTeamWriteError):
        wg.assert_target(_Book(DM_BOOK), teams["dm"])
    # ... and the collision itself is caught, rather than silently allowed.
    with pytest.raises(wg.CrossTeamWriteError, match="both configured"):
        wg.assert_distinct_targets()


# ---------------------------------------------------------------------------
# Configuration that cannot be correct
# ---------------------------------------------------------------------------

def test_two_teams_sharing_one_credential_file_never_load(teams, tmp_path,
                                                          monkeypatch):
    """The first of two guards: a shared delivery file is refused by the
    registry itself, before anything reads a spreadsheet id out of it."""
    same = tmp_path / "same.json"
    same.write_text(json.dumps({"spreadsheet_id": TEAM18_BOOK}),
                    encoding="utf-8")
    monkeypatch.setattr(tp, "_PROFILES",
                        (replace(tp.TEAM18, delivery_file=same),
                         replace(tp.DM, delivery_file=same)))
    with pytest.raises(tp.TeamProfileError, match="delivery_file"):
        tp.load_profiles()


def test_two_separate_files_naming_one_workbook_is_refused_up_front(
        teams, tmp_path, monkeypatch):
    """The second guard, and the one that catches the realistic mistake:
    two perfectly separate credential files that happen to carry the same
    `spreadsheet_id`, because somebody copied one to make the other."""
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    for path in (a, b):
        path.write_text(json.dumps({"spreadsheet_id": TEAM18_BOOK}),
                        encoding="utf-8")
    monkeypatch.setattr(tp, "_PROFILES",
                        (replace(tp.TEAM18, delivery_file=a),
                         replace(tp.DM, delivery_file=b)))
    with pytest.raises(wg.CrossTeamWriteError, match="both configured"):
        wg.assert_distinct_targets()


def test_distinct_targets_passes_when_each_team_has_its_own(teams):
    assert wg.assert_distinct_targets() == {"team18": TEAM18_BOOK,
                                            "dm": DM_BOOK}


def test_a_team_not_configured_on_this_machine_is_not_an_error(
        teams, tmp_path, monkeypatch):
    """A PC that only runs Team 18 must not fail the isolation check
    because Digital Marketing has no credential file on it."""
    monkeypatch.setattr(tp, "_PROFILES",
                        (teams["team18"],
                         replace(tp.DM, delivery_file=tmp_path / "absent")))
    assert wg.assert_distinct_targets() == {"team18": TEAM18_BOOK}


def test_a_team_with_no_declared_workbook_cannot_write_anywhere(
        teams, tmp_path, monkeypatch):
    """Unknown identity is never read as "anything goes"."""
    monkeypatch.setenv(tp.DM.delivery_env, str(tmp_path / "absent.json"))
    with pytest.raises(wg.CrossTeamWriteError, match="no delivery file"):
        wg.assert_target(_Book(DM_BOOK), teams["dm"])


def test_a_workbook_that_cannot_identify_itself_is_refused(teams):
    class _Anonymous:
        pass

    with pytest.raises(wg.CrossTeamWriteError, match="identify itself"):
        wg.assert_target(_Anonymous(), teams["dm"])


def test_the_error_message_does_not_print_a_whole_spreadsheet_id(teams):
    """Messages reach log files; CLAUDE.md forbids committing sheet ids."""
    with pytest.raises(wg.CrossTeamWriteError) as exc:
        wg.assert_target(_Book(TEAM18_BOOK), teams["dm"])
    assert TEAM18_BOOK not in str(exc.value)
    assert DM_BOOK not in str(exc.value)


# ---------------------------------------------------------------------------
# No DM staff record can appear in a Team 18 reading, or the reverse
# ---------------------------------------------------------------------------

def test_the_two_rosters_share_nobody():
    """Requirement 6, as a fact about the shipped configuration."""
    import json as _json
    dm_ids = {m["staff_id"] for m in _json.loads(
        tp.DM.config_file.read_text(encoding="utf-8")
    )["roster"]["members"]}
    t18 = _json.loads(tp.TEAM18.config_file.read_text(encoding="utf-8"))
    t18_ids = {m["staff_id"] for m in t18["roster"]["members"]}
    assert dm_ids & t18_ids == set(), (
        "a staff id on both rosters would be counted twice and reported "
        "to two leads")
    assert len(dm_ids) == 16


def test_the_two_teams_keep_separate_run_ledgers():
    assert tp.DM.ledger_file != tp.TEAM18.ledger_file
    assert tp.DM.ledger_file.name == "dm_live_runs.json"


def test_the_two_teams_have_separate_scheduler_jobs():
    assert tp.DM.assignment_task_name == "DM_Assignment_QA_0900"
    assert tp.DM.eod_task_name == "DM_EOD_Validation_1500"
    assert {tp.DM.assignment_task_name, tp.DM.eod_task_name} & {
        tp.TEAM18.assignment_task_name, tp.TEAM18.eod_task_name} == set()


# ---------------------------------------------------------------------------
# The workbook the DM run is allowed to write
# ---------------------------------------------------------------------------

def test_the_dm_workbook_has_the_eight_required_reporting_tabs():
    required = {
        "09-00 Assignment QA", "Today's Assignments",
        "Employee Task Updates", "15-00 EOD Validation",
        "Late Arrival Reconciliation", "Escalation History",
        "Daily Archive Index", "Source Health",
    }
    assert required <= set(dw.WRITABLE_TABS)
    # ... plus the links tab, which Team 18 also has.
    assert set(dw.WRITABLE_TABS) - required == {
        "DM EOD Summary",
        "DM Sheet Links", "DM Task vs EOD Validation Report",
        "dm_dashboard"}
    assert "Publish Requests" not in dw.WRITABLE_TABS


def test_the_queue_tab_comes_first_as_it_does_for_team18():
    """A lead opening the workbook lands on the one tab she types into,
    not on a report she only reads."""
    assert len(dw.TABS) == 14
    assert dw.TAB_TITLES[0] == "Central Task Queue"
    # Both INPUT tabs are written by a human or by the publish worker,
    # never by a checkpoint.
    assert dw.INPUT_TABS == ("Central Task Queue", "Publish Requests")


def test_a_checkpoint_may_never_write_the_queue_tab():
    """It would overwrite whatever the lead typed between checkpoints."""
    assert "Central Task Queue" not in dw.WRITABLE_TABS
    assert set(dw.WRITABLE_TABS) | set(dw.INPUT_TABS) == set(dw.TAB_TITLES)


def test_every_tab_has_headers_and_a_purpose():
    for tab in dw.TABS:
        assert tab.headers, tab.title
        assert len(set(tab.headers)) == len(tab.headers), (
            f"{tab.title} repeats a column heading")
        assert tab.purpose.endswith("."), tab.title


def test_dm_keeps_its_own_fifteen_and_team18_has_moved_to_seventeen():
    """The two tabs DIVERGED on 2026-11-24, deliberately.

    Team 18's 09:00 tab went to seventeen columns. The instruction for
    that change was explicit that Digital Marketing reporting must not
    be touched, so DM still carries its original fifteen plus its two.

    This test used to assert the two were identical. It now pins the
    divergence instead, because the danger has inverted: the tempting
    "fix" is to sync DM to Team 18, which would silently rewrite a live
    workbook nobody asked to change. DM moves when DM is asked to move.
    """
    import automation.run_live_checkpoint as rlc  # noqa: F401

    # 14: Team 18's fifteen minus `Updates Verified by 09:00`,
    # removed on 2026-11-26 and declared in
    # QA_REMOVED_FROM_TEAM18 with the measurement behind it.
    assert len(dw.QA_HEADERS_APPROVED) == 14
    assert dw.QA_REMOVED_FROM_TEAM18 == (
        "Updates Verified by 09:00",)
    assert len(rlc.QA_HEADERS) == 17
    assert list(dw.QA_HEADERS_APPROVED) != rlc.QA_HEADERS

    # DM's own fifteen, pinned so they cannot drift by accident either.
    assert list(dw.QA_HEADERS_APPROVED) == [
        "Work Date", "Snapshot At", "Employee", "Staff ID",
        "Total Tasks in Scope", "New Assignments Today",
        "Open Actionable Tasks", "Overdue Tasks", "Completed Rows",
        "Escalated To Them", "Highest Priority",
        "Work on First Task ID",
        "Feed Health", "Assignment QA Result"]
    assert list(dw.QA_HEADERS[:14]) == list(dw.QA_HEADERS_APPROVED)
    # `Held / Never Delivered` added 2026-11-26, DM-only and deliberately
    # not pushed onto Team 18: changing that team's published tab is not
    # this work's to make. DM needed it because gate-held posts were being
    # counted as assignments and as completions on the DM tab.
    assert dw.QA_EXTRA_HEADERS == ("Held / Never Delivered", "Due Today",
                                   "Due Later")
    assert "Held / Never Delivered" not in rlc.QA_HEADERS

    # What the two still share: the first eight, which is where a reader
    # who knows one tab starts on the other.
    assert list(dw.QA_HEADERS_APPROVED[:8]) == rlc.QA_HEADERS[:8]


def test_the_db_derived_tabs_are_the_ones_a_db_failure_must_hold():
    # The readable report is db_derived too: its assigned-task side comes
    # from staging_ai, so a database failure must HOLD it rather than
    # publish a report with the assignment half missing.
    assert set(dw.DB_DERIVED_TABS) == {
        "09-00 Assignment QA", "Today's Assignments",
        "15-00 EOD Validation", "Late Arrival Reconciliation",
        "DM Task vs EOD Validation Report", "dm_dashboard",
        # Written from the same 17:55 database reading as dm_dashboard,
        # so a database failure must hold it in exactly the same way.
        "DM EOD Summary"}


def test_the_append_only_tabs_are_never_cleared():
    # `DM EOD Summary` is append-only and keyed on `<work date>:<staff
    # id>`, exactly as Team 18's own EOD Summary is: a re-run of a date
    # CORRECTS those rows instead of adding a twin.
    # `DM EOD Summary` is append-only and keyed on `<work date>:<staff
    # id>`, exactly as Team 18's own EOD Summary is: a re-run of a date
    # CORRECTS those rows instead of adding a twin.
    assert set(dw.APPEND_ONLY_TABS) == {
        "DM EOD Summary",
        "DM EOD Summary",
        "Late Arrival Reconciliation", "Escalation History",
        "Daily Archive Index", "Source Health"}


def test_todays_assignments_shows_why_a_row_was_not_counted():
    assert "Post Class" in dw.TODAY_HEADERS
    assert "Class Decided By" in dw.TODAY_HEADERS


def test_the_note_row_states_whether_the_cutoff_is_approved():
    note = dw.note_row("09:00", "PROPOSED")
    assert "PROPOSED" in note
    assert "No score, PASS or FAIL is issued" in note


def test_an_unknown_tab_name_is_an_error_not_an_empty_spec():
    with pytest.raises(KeyError, match="not a Digital Marketing"):
        dw.spec("Weekly Summary")
