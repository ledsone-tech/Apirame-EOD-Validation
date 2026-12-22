"""The workday scope: the Dashboard's Today view, not just newly created work.

THE BUG THESE GUARD. The scope was `carry_count == 0 AND original_workday ==
today`, which answers "what was created today". The Dashboard's Today view -
`GET /lod/admin/tasks?workday=<date>` - also returns carried-over work, so on
2026-12-03 the report showed 9 of 38 tasks and Sharmilan's 13-task day appeared
as a single task.

Sharmilan's real board is the worked example throughout: 14 tasks, of which 1 was
assigned today, 12 were carried over from October and November, and 1 arrived
after the morning checkpoint.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from collector import baseline as bl
from collector import publish as pub
from collector import reconcile as rc
from collector import workday as wd

COLOMBO = ZoneInfo("Asia/Colombo")
CHECKPOINT = datetime(2026, 12, 3, 17, 45, tzinfo=COLOMBO)
WORKDAY = "2026-12-03"

#: Sharmilan's board as the Dashboard returned it on 2026-12-03: twelve carried
#: tasks with their real carry counts and original workdays, one assigned today,
#: and one that arrived after the 12:40 morning capture.
SHARMILAN_CARRIED = [
    (382, 33, "2026-10-19", "NOT_STARTED"), (383, 33, "2026-10-19", "ON_HOLD"),
    (441, 32, "2026-10-20", "NOT_STARTED"), (504, 30, "2026-10-22", "NOT_STARTED"),
    (506, 30, "2026-10-22", "NOT_STARTED"), (507, 30, "2026-10-22", "ON_HOLD"),
    (569, 29, "2026-10-23", "NOT_STARTED"), (609, 28, "2026-10-26", "ON_HOLD"),
    (662, 26, "2026-10-28", "ON_HOLD"), (1105, 9, "2026-11-20", "NOT_STARTED"),
    (1248, 4, "2026-11-27", "NOT_STARTED"), (1319, 1, "2026-12-02", "NOT_STARTED"),
]
SHARMILAN_NEW = (1351, 0, WORKDAY, "COMPLETED")
SHARMILAN_LATE = (1370, 0, WORKDAY, "NOT_STARTED")


def task(tid, carry, original, state, who="Sharmilan"):
    return {"id": tid, "carry_count": carry, "original_workday": original,
            "state": state, "assignee_name": who, "assignee": 3,
            "work_type": "OPTIMIZE", "account": "LEDSone",
            "marketplace_name": "UK", "due_at": "2026-12-03T11:30:00Z",
            "completed_at": "2026-12-03T04:00:00Z" if state == "COMPLETED" else None}


def morning_board():
    return [task(*SHARMILAN_NEW)] + [task(*c) for c in SHARMILAN_CARRIED]


def snapshot(tasks):
    return {"workday": WORKDAY, "checkpoint": "1130",
            "captured_at_colombo": "2026-12-03T11:30:00+05:30", "tasks": tasks}


# --- classification ---------------------------------------------------------------------------

def test_a_carried_task_is_labelled_carried_not_dropped():
    for tid, carry, original, _state in SHARMILAN_CARRIED:
        state, reason = wd.assignment_state(task(tid, carry, original, "NOT_STARTED"),
                                            WORKDAY)
        assert state == wd.CARRIED
        assert "carried" in reason


def test_todays_own_task_is_labelled_new_today():
    assert wd.assignment_state(task(*SHARMILAN_NEW), WORKDAY)[0] == wd.NEW_TODAY


# --- the baseline covers the whole board ------------------------------------------------------

def test_the_baseline_pins_all_thirteen_of_sharmilans_morning_tasks(tmp_path):
    record = bl.freeze(tmp_path, snapshot(morning_board()))
    assert len(record["task_ids"]) == 13
    labels = record["classification"]
    assert sum(1 for v in labels.values() if v == wd.NEW_TODAY) == 1
    assert sum(1 for v in labels.values() if v == wd.CARRIED) == 12


def test_a_correction_never_touches_the_original_baseline(tmp_path):
    """The original 11:30 record is immutable; a correction sits beside it."""
    bl.freeze(tmp_path, snapshot([task(*SHARMILAN_NEW)]))
    original = bl.path(tmp_path).read_text(encoding="utf-8")

    rec = bl.rebuild(tmp_path, snapshot(morning_board()), reason="scope too narrow")

    assert bl.path(tmp_path).read_text(encoding="utf-8") == original
    assert rec["corrects"] == "baseline_1130.json"
    assert rec["superseded_task_ids"] == [1351]
    assert rec["correction_reason"] == "scope too narrow"
    assert len(rec["task_ids"]) == 13
    # the newest correction is what a run uses
    assert bl.active_path(tmp_path).name == "baseline_1130.corrected-1.json"
    assert len(bl.load(tmp_path)["task_ids"]) == 13


def test_a_second_correction_supersedes_the_first(tmp_path):
    bl.freeze(tmp_path, snapshot([task(*SHARMILAN_NEW)]))
    bl.rebuild(tmp_path, snapshot(morning_board()), reason="first")
    bl.rebuild(tmp_path, snapshot(morning_board()[:3]), reason="second")
    assert bl.active_path(tmp_path).name == "baseline_1130.corrected-2.json"
    assert len(bl.load(tmp_path)["task_ids"]) == 3
    assert len(bl.corrected_paths(tmp_path)) == 2, "both corrections are kept"


def test_a_correction_without_an_original_is_refused(tmp_path):
    with pytest.raises(bl.MissingBaseline, match="never frozen"):
        bl.rebuild(tmp_path, snapshot(morning_board()), reason="no original")


# --- the evening reconciles the whole scope ---------------------------------------------------

def evening():
    board = morning_board() + [task(*SHARMILAN_LATE)]
    frozen = bl._build(snapshot(morning_board()))
    return frozen, rc.compare(frozen, board, checkpoint_at=CHECKPOINT)


def test_all_fourteen_of_sharmilans_tasks_are_reported():
    _frozen, result = evening()
    assert len(result["rows"]) == 14
    assert result["scope"] == {
        "workday_tasks": 14, "morning_baseline": 13, "late_added": 1,
        "new_today": 1, "carried_over": 12, "unknown_assignment": 0}


def test_the_late_arrival_is_distinguishable_from_the_morning_board():
    _frozen, result = evening()
    by_id = {r["task_id"]: r for r in result["rows"]}
    assert by_id[1370]["classification"] == wd.LATE_ADDED
    assert by_id[1370]["in_morning_baseline"] is False
    assert result["late_additions"] == [1370]
    # the morning totals stay 13; the workday scope is 14
    assert result["totals"]["baseline_tasks"] == 13
    assert result["totals_workday_scope"]["baseline_tasks"] == 14


def test_carried_tasks_are_judged_not_merely_listed():
    _frozen, result = evening()
    by_id = {r["task_id"]: r for r in result["rows"]}
    assert by_id[383]["completion"] == "ON_HOLD"
    assert by_id[382]["completion"] == "NOT_STARTED"
    assert by_id[1351]["completion"] == "COMPLETED"


def test_the_six_source_states_are_counted_separately():
    """Requirement: completed, not started, in progress, on hold, submitted and
    system-closed must each be visible, not folded into one bucket."""
    board = [task(1, 0, WORKDAY, "COMPLETED"), task(2, 0, WORKDAY, "NOT_STARTED"),
             task(3, 0, WORKDAY, "IN_PROGRESS"), task(4, 0, WORKDAY, "ON_HOLD"),
             task(5, 0, WORKDAY, "WORK_SUBMITTED"), task(6, 0, WORKDAY, "CANCELLED")]
    frozen = bl._build(snapshot(board))
    totals = rc.compare(frozen, board, checkpoint_at=CHECKPOINT)["totals"]
    assert totals["completed"] == 1
    assert totals["not_started"] == 1
    assert totals["in_progress"] == 1
    assert totals["on_hold"] == 1
    assert totals["submitted_not_completed"] == 1
    assert totals["closed_not_by_employee"] == 1
    assert totals["not_completed"] == 2, "in progress + not started, for continuity"


# --- the sheet rows carry the whole scope -----------------------------------------------------

def test_the_assigned_tasks_rows_cover_all_fourteen_and_label_each():
    frozen, result = evening()
    scope = pub.workday_scope(frozen, result)
    board = {t["id"]: t for t in morning_board() + [task(*SHARMILAN_LATE)]}
    rows = pub.assigned_rows(frozen, board, scope)
    assert len(rows) == 14
    labels = [r[14] for r in rows]
    assert labels.count("NEW TODAY") == 1
    assert labels.count("CARRIED OVER") == 12
    assert labels.count("LATE ADDED") == 1


def test_a_carried_task_is_never_labelled_new_today():
    frozen, result = evening()
    scope = pub.workday_scope(frozen, result)
    board = {t["id"]: t for t in morning_board() + [task(*SHARMILAN_LATE)]}
    rows = {str(r[1]): r[14] for r in pub.assigned_rows(frozen, board, scope)}
    for tid, _c, _o, _s in SHARMILAN_CARRIED:
        assert rows[str(tid)] == "CARRIED OVER"


def test_the_overview_shows_sharmilans_whole_day_with_the_breakdown():
    frozen, result = evening()
    scope = pub.workday_scope(frozen, result)
    board = {t["id"]: t for t in morning_board() + [task(*SHARMILAN_LATE)]}
    row = pub.overview_rows(frozen, result, board, {}, scope)[0]
    assert row[1] == "Sharmilan"
    assert row[4] == 14
    assert "1 new today" in row[3]
    assert "12 carried over" in row[3]
    assert "1 late added" in row[3]


def test_every_dashboard_task_id_reaches_the_sheet_rows():
    """Requirement 15, as a test: no id may be dropped between the two."""
    frozen, result = evening()
    scope = pub.workday_scope(frozen, result)
    board_tasks = morning_board() + [task(*SHARMILAN_LATE)]
    board = {t["id"]: t for t in board_tasks}
    dashboard = {str(t["id"]) for t in board_tasks}
    for rows in (pub.assigned_rows(frozen, board, scope),
                 pub.evidence_rows(frozen, {}, {}, WORKDAY, "now", scope)):
        assert {str(r[1]) for r in rows} == dashboard


# --- other employees --------------------------------------------------------------------------

#: The rest of the board on 2026-12-03, as (employee, new, carried, late).
OTHERS = [("Sivajitha", 0, 9, 0), ("Kobiga", 1, 3, 1), ("Jarsini", 2, 1, 0),
          ("Thasanan", 1, 2, 0), ("Powsteena", 2, 1, 0), ("Jeevithan", 2, 0, 1)]


@pytest.mark.parametrize("who,new,carried,late", OTHERS)
def test_each_employees_whole_day_is_reported(who, new, carried, late):
    tid = 2000
    morning, extra = [], []
    for _ in range(new):
        tid += 1
        morning.append(task(tid, 0, WORKDAY, "NOT_STARTED", who))
    for _ in range(carried):
        tid += 1
        morning.append(task(tid, 5, "2026-11-01", "NOT_STARTED", who))
    for _ in range(late):
        tid += 1
        extra.append(task(tid, 0, WORKDAY, "NOT_STARTED", who))

    frozen = bl._build(snapshot(morning))
    result = rc.compare(frozen, morning + extra, checkpoint_at=CHECKPOINT)
    assert result["scope"]["new_today"] == new
    assert result["scope"]["carried_over"] == carried
    assert result["scope"]["late_added"] == late
    assert result["scope"]["workday_tasks"] == new + carried + late

    scope = pub.workday_scope(frozen, result)
    board = {t["id"]: t for t in morning + extra}
    row = pub.overview_rows(frozen, result, board, {}, scope)[0]
    assert row[1] == who
    assert row[4] == new + carried + late


# --- row order: today's work must be on the first screen --------------------------------------

def test_todays_tasks_come_before_the_carried_over_backlog():
    """The bug: ids sorted numerically put October's backlog first.

    A task carried since October has a much lower id than one assigned this
    morning, so on 2026-12-04 the 24 tasks assigned that day landed on rows
    35-58 - below thirty rows of older work - and the tab opened on the backlog.
    """
    frozen, result = evening()
    ids, classification = pub.workday_scope(frozen, result)
    labels = [classification[t] for t in ids]
    assert labels[0] == wd.NEW_TODAY
    # every new-today id precedes every carried one
    last_new = max(i for i, l in enumerate(labels) if l == wd.NEW_TODAY)
    first_carried = min(i for i, l in enumerate(labels) if l == wd.CARRIED)
    assert last_new < first_carried


def test_late_additions_sit_between_todays_work_and_the_backlog():
    frozen, result = evening()
    ids, classification = pub.workday_scope(frozen, result)
    labels = [classification[t] for t in ids]
    assert labels.index(wd.LATE_ADDED) > max(
        i for i, l in enumerate(labels) if l == wd.NEW_TODAY)
    assert labels.index(wd.LATE_ADDED) < labels.index(wd.CARRIED)


def test_id_order_is_kept_inside_each_group():
    """A row's position must not jump around between runs."""
    frozen, result = evening()
    ids, classification = pub.workday_scope(frozen, result)
    carried = [int(t) for t in ids if classification[t] == wd.CARRIED]
    assert carried == sorted(carried)
