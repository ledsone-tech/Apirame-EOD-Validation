"""The issuer wired to the high-water store, through the real planner.

`test_task_id_sequence.py` tests the store on its own. This file tests
the join: `issue_task_ids.plan()` -> `sequence_allocator` ->
`task_identity.plan_id_issue(allocator=...)`, which is what decides the
id that actually reaches a cell.

Every test runs against a temporary store (`EOD_TASK_ID_STORE`) and a
namespace forced to `MANUAL_OR_AUTOMATIC`. No team is in that mode in
the committed configuration - teams 19/22/23 are `MANUAL_ONLY` with
`management_signoff: PENDING` - so these tests are how the dual mode is
exercised before anyone approves it.

Nothing here opens a workbook or a database.
"""

from __future__ import annotations

import dataclasses

import pytest

import automation.issue_task_ids as iti
from collector import task_id_namespace as tin
from collector import task_id_sequence as seq
from collector import task_identity as ti

#: The live Central Task Queue layout, as `plan()` expects to be handed it.
HEADERS = [
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields", "Missing",
    "Objective", "Objective How", "Value £/week",
]
FIRST_ROW = 5


def _row(task_id: str = "", *, content: bool = True) -> list[str]:
    r = [""] * len(HEADERS)
    r[0] = task_id
    if content:
        r[2] = "Member One"
        r[4] = "A task title"
        r[5] = "Instructions long enough to count as content."
        r[6] = "A deliverable"
    return r


@pytest.fixture()
def dual(tmp_path, monkeypatch):
    """team19 in MANUAL_OR_AUTOMATIC, with a seeded temporary store."""
    store = tmp_path / "hw.json"
    monkeypatch.setenv(seq.STORE_ENV, str(store))
    seq.seed("team19", sheet_max=0, db_max=0, evidence="integration test")

    real = tin.namespace("team19", reload=True)
    forced = dataclasses.replace(real, issuing=tin.MANUAL_OR_AUTOMATIC)
    monkeypatch.setattr(iti, "namespace", lambda team=None: forced)
    return forced


def _plan(rows):
    return iti.plan(HEADERS, rows, FIRST_ROW, team="team19")


def _issued(decisions):
    return [d.temp_ref for d in decisions if d.outcome == ti.ID_ISSUED]


def _outcomes(decisions):
    return [d.outcome for d in decisions]


# ---------------------------------------------------------------------------
# Automatic, through the real planner
# ---------------------------------------------------------------------------

def test_a_blank_row_gets_the_first_id(dual):
    _, decisions, findings = _plan([_row()])
    assert _issued(decisions) == ["TMP-19-0001"]
    assert findings == []


def test_several_blank_rows_get_consecutive_ids(dual):
    _, decisions, _ = _plan([_row(), _row(), _row()])
    assert _issued(decisions) == ["TMP-19-0001", "TMP-19-0002", "TMP-19-0003"]


def test_the_reason_names_the_store_not_the_tab(dual):
    """The detail a lead reads must not claim the id came from the tab,
    because that is the thing that was wrong."""
    _, decisions, _ = _plan([_row()])
    detail = [d.detail for d in decisions if d.outcome == ti.ID_ISSUED][0]
    assert "high-water" in detail
    assert "highest already on the tab" not in detail


def test_an_empty_row_is_left_alone_and_spends_no_id(dual):
    _, decisions, _ = _plan([_row(content=False), _row()])
    assert _outcomes(decisions) == [ti.ID_SKIPPED_EMPTY, ti.ID_ISSUED]
    # The blank row must not have consumed 0001.
    assert _issued(decisions) == ["TMP-19-0001"]


# ---------------------------------------------------------------------------
# Manual and automatic as ONE sequence
# ---------------------------------------------------------------------------

def test_a_manual_id_is_kept_and_never_rewritten(dual):
    _, decisions, findings = _plan([_row("TMP-19-0001")])
    assert _outcomes(decisions) == [ti.ID_KEPT]
    assert decisions[0].temp_ref == "TMP-19-0001"
    assert findings == []


def test_a_manual_id_pushes_the_next_automatic_past_it(dual):
    """The Phase 2.C case. A lead typed 0010; the next blank row must be
    0011, not 0002."""
    _, decisions, _ = _plan([_row("TMP-19-0010"), _row()])
    assert _outcomes(decisions) == [ti.ID_KEPT, ti.ID_ISSUED]
    assert _issued(decisions) == ["TMP-19-0011"]


def test_the_mark_survives_the_manual_row_being_deleted(dual):
    """Observe is durable: once 0010 has been seen, deleting that row
    does not let 0010 be issued again."""
    _plan([_row("TMP-19-0010"), _row()])          # mark now 11
    _, decisions, _ = _plan([_row()])             # the 0010 row is gone
    assert _issued(decisions) == ["TMP-19-0012"]


def test_manual_and_automatic_interleaved(dual):
    _, d1, _ = _plan([_row("TMP-19-0001"), _row()])
    assert _issued(d1) == ["TMP-19-0002"]
    _, d2, _ = _plan([_row("TMP-19-0001"), _row("TMP-19-0002"),
                      _row("TMP-19-0010"), _row()])
    assert _issued(d2) == ["TMP-19-0011"]


# ---------------------------------------------------------------------------
# Never reused - the defect, end to end
# ---------------------------------------------------------------------------

def test_deleting_the_highest_row_does_not_reissue_its_id(dual):
    """THE regression, through the real planner.

    Before the store, `plan_id_issue` took the next id from the highest
    on the tab, so this sequence gave 0002 twice.
    """
    _, first, _ = _plan([_row(), _row()])
    assert _issued(first) == ["TMP-19-0001", "TMP-19-0002"]
    # The lead deletes the TMP-19-0002 row and adds a new task.
    _, second, _ = _plan([_row("TMP-19-0001"), _row()])
    assert _issued(second) == ["TMP-19-0003"]


def test_a_crash_before_the_write_spends_the_id(dual):
    """Recovery. `plan()` reserves durably; a run that dies before
    `apply_to_sheet` loses the number rather than reusing it. A gap is
    the truth - that id was handed out once."""
    _, planned, _ = _plan([_row()])
    assert _issued(planned) == ["TMP-19-0001"]
    # Nothing was written to the tab. The next run sees an empty tab.
    _, after, _ = _plan([_row()])
    assert _issued(after) == ["TMP-19-0002"]


# ---------------------------------------------------------------------------
# Cross-team isolation
# ---------------------------------------------------------------------------

def test_another_teams_id_is_reported_and_moves_nothing(dual):
    _, decisions, findings = _plan([_row("TMP-18-0007"), _row()])
    assert [f.code for f in findings] == [ti.FOREIGN_TEAM_REF]
    # It did not raise team 19's sequence, and it did not keep its row
    # out of trouble either.
    assert _issued(decisions) == ["TMP-19-0001"]


def test_a_duplicate_on_the_tab_stops_issuing(dual):
    """Issuing into an ambiguous tab could attach a second task to a
    reference that already means another one."""
    _, decisions, findings = _plan(
        [_row("TMP-19-0001"), _row("TMP-19-0001"), _row()])
    assert ti.DUPLICATE_BP_REF in [f.code for f in findings]
    assert _issued(decisions) == []
    assert ti.ID_REFUSED_AMBIGUOUS in _outcomes(decisions)


def test_a_malformed_id_is_reported_never_overwritten(dual):
    _, decisions, findings = _plan([_row("TMP-19-1")])
    assert ti.MISSING_BP_REF in [f.code for f in findings]
    assert _outcomes(decisions) == [ti.ID_KEPT]
    assert decisions[0].temp_ref == "TMP-19-1"


# ---------------------------------------------------------------------------
# The allocator guard
# ---------------------------------------------------------------------------

def test_an_allocator_returning_another_teams_id_is_refused():
    """No cell is written on a bad allocation. Raising loses the number,
    which is safe; writing the wrong id is not."""
    rows = [{"row_hint": 5, "temp_ref": "", "assignee": "Member One",
             "title": "t", "text": "x", "detail": "d"}]
    with pytest.raises(ti.TaskRefError, match="not a TMP-19-NNNN"):
        ti.plan_id_issue(rows, team="19", allocator=lambda: "TMP-18-0001")
    with pytest.raises(ti.TaskRefError, match="not a TMP-19-NNNN"):
        ti.plan_id_issue(rows, team="19", allocator=lambda: "nonsense")


def test_an_allocator_returning_an_id_already_on_the_tab_is_refused():
    """The mark is behind the sheet - re-seed before issuing anything."""
    rows = [
        {"row_hint": 5, "temp_ref": "TMP-19-0001", "assignee": "Member One",
         "title": "t", "text": "x", "detail": "d"},
        {"row_hint": 6, "temp_ref": "", "assignee": "Member One",
         "title": "t", "text": "x", "detail": "d"},
    ]
    with pytest.raises(ti.TaskRefError, match="already on"):
        ti.plan_id_issue(rows, team="19", allocator=lambda: "TMP-19-0001")


# ---------------------------------------------------------------------------
# Team 18 is untouched
# ---------------------------------------------------------------------------

def test_team18_gets_no_allocator_and_keeps_the_tab_behaviour():
    """The guarantee, as a test. Team 18 is not in STORE_TEAMS, so
    `sequence_allocator` returns None and the planner uses the highest
    id on the tab exactly as it always has - including reissuing a
    deleted highest id, which is its documented behaviour and not this
    change's to alter."""
    ns = tin.namespace("team18", reload=True)
    assert ns.issues_automatically
    assert not ns.uses_sequence_store
    assert iti.sequence_allocator(ns, []) is None

    rows = [{"row_hint": 5, "temp_ref": "TMP-18-0001",
             "assignee": "Member One", "title": "t", "text": "x",
             "detail": "d"},
            {"row_hint": 6, "temp_ref": "", "assignee": "Member One",
             "title": "t", "text": "x", "detail": "d"}]
    decisions, _ = ti.plan_id_issue(rows, team=18, allocator=None)
    issued = [d.temp_ref for d in decisions if d.outcome == ti.ID_ISSUED]
    assert issued == ["TMP-18-0002"]


def test_a_manual_only_team_still_writes_nothing(tmp_path, monkeypatch):
    """The committed state of teams 19/22/23. The planner returns no
    writable decision and the allocator is never built, so the store is
    not even touched."""
    monkeypatch.setenv(seq.STORE_ENV, str(tmp_path / "hw.json"))
    ns = tin.namespace("team19", reload=True)
    assert ns.issuing == tin.MANUAL_ONLY
    assert not ns.issues_automatically
    _, decisions, _ = iti.plan(HEADERS, [_row()], FIRST_ROW, team="team19")
    assert _outcomes(decisions) == [ti.ID_MANUAL_REQUIRED]
    assert not (tmp_path / "hw.json").exists(), (
        "a MANUAL_ONLY team must not even seed the store")
