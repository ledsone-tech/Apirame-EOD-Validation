"""Today-only filtering and the immutable 11:30 baseline.

Offline. Every fixture is shaped like a real task row, and the live-data cases
are checked against the captured 2026-12-03 snapshot where one exists.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from collector import baseline as bl
from collector import workday as wd

ROOT = Path(__file__).resolve().parent.parent
TODAY = "2026-12-03"


def task(tid=1, *, carry=0, original=TODAY, state="NOT_STARTED", **extra):
    row = {"id": tid, "carry_count": carry, "original_workday": original,
           "state": state, "due_at": "2026-12-03T11:30:00Z",
           "assignee": "12", "assignee_name": "x", "assignment_source": "USER_REQUEST"}
    row.update(extra)
    return row


# --- scenarios 1-4: what counts as assigned today ---------------------------------------------

def test_a_task_first_seen_today_is_new():
    assert wd.assignment_state(task(carry=0, original=TODAY), TODAY)[0] == wd.NEW_TODAY


def test_a_carried_task_is_not_new_even_though_it_is_on_todays_board():
    state, reason = wd.assignment_state(task(carry=36, original="2026-10-14"), TODAY)
    assert state == wd.CARRIED
    assert "36" in reason and "2026-10-14" in reason


def test_a_due_date_of_today_does_not_make_a_carried_task_new():
    """Scenario 4. Every task on 2026-12-03 shared one due_at, carried ones included."""
    carried = task(carry=5, original="2026-11-20", due_at="2026-12-03T11:30:00Z")
    assert wd.assignment_state(carried, TODAY)[0] == wd.CARRIED


def test_the_two_fields_disagreeing_is_unknown_not_a_guess():
    state, reason = wd.assignment_state(task(carry=0, original="2026-11-01"), TODAY)
    assert state == wd.UNKNOWN
    assert "disagree" in reason

    state, reason = wd.assignment_state(task(carry=4, original=TODAY), TODAY)
    assert state == wd.UNKNOWN


def test_a_missing_carry_count_is_not_read_as_zero():
    """Absent is unanswered. Reading it as 0 would promote the task into today."""
    row = task(original=TODAY)
    row.pop("carry_count")
    state, reason = wd.assignment_state(row, TODAY)
    assert state == wd.UNKNOWN
    assert "one witness" in reason


def test_unknown_tasks_are_excluded_from_the_baseline_but_still_reported():
    tasks = [task(1), task(2, carry=9, original="2026-11-01"),
             task(3, carry=0, original="2026-11-01")]
    groups = wd.split(tasks, TODAY)
    assert groups[wd.NEW_TODAY] == [1]
    assert groups[wd.CARRIED] == [2]
    assert groups[wd.UNKNOWN] == [3]
    assert [t["id"] for t in wd.new_today(tasks, TODAY)] == [1]
    assert groups["reasons"]["3"]["state"] == wd.UNKNOWN


def test_the_live_snapshot_splits_9_new_and_28_carried():
    """The real capture. Both fields agreed on every one of the 37 rows."""
    snap = ROOT / "snapshots" / TODAY / "0900.json"
    if not snap.is_file():
        pytest.skip("no captured snapshot in this checkout")
    tasks = json.loads(snap.read_text(encoding="utf-8"))["tasks"]
    groups = wd.split(tasks, TODAY)
    assert len(groups[wd.NEW_TODAY]) == 9
    assert len(groups[wd.CARRIED]) == 28
    assert groups[wd.UNKNOWN] == [], "the two fields disagreed on live data"


# --- the baseline is written once -------------------------------------------------------------

def snapshot(tasks, day=TODAY):
    return {"workday": day, "captured_at_colombo": "%sT11:30:02+05:30" % day,
            "tasks": tasks}


def test_freeze_pins_the_whole_workday_board_and_records_how_each_got_there(tmp_path):
    """The scope is the Dashboard's Today view, which includes carried work.

    Freezing only the new tasks pinned 9 of 38 ids and made every carried-over
    task invisible to the evening pass and to the sheet.
    """
    record = bl.freeze(tmp_path, snapshot(
        [task(1), task(2, carry=7, original="2026-11-02")]))
    assert record["task_ids"] == [1, 2]
    assert record["classification"] == {"1": wd.NEW_TODAY, "2": wd.CARRIED}
    assert record["groups"]["new_today"] == [1]
    assert record["groups"]["carried"] == [2]
    assert record["excluded"] == {"carried": [], "unknown": []}
    assert record["assignment_reasons"]["2"]["state"] == wd.CARRIED
    # morning state is kept for every id in scope, carried ones included
    assert record["morning_state"]["1"]["state"] == "NOT_STARTED"
    assert "2" in record["morning_state"]


def test_a_second_morning_run_never_rewrites_the_baseline(tmp_path):
    """Scenario 21. The baseline is the only record of the morning board."""
    bl.freeze(tmp_path, snapshot([task(1)]))
    with pytest.raises(FileExistsError, match="never overwritten"):
        bl.freeze(tmp_path, snapshot([task(1), task(2)]))
    assert bl.load(tmp_path)["task_ids"] == [1]


def test_a_missing_baseline_raises_and_blames_the_scheduler(tmp_path):
    """Scenarios 20 and 22. The evening must stop, and must not blame anybody."""
    with pytest.raises(bl.MissingBaseline) as exc:
        bl.load(tmp_path)
    message = str(exc.value)
    assert "not evidence about any employee" in message
    assert "SCHEDULER" in message


def test_the_baseline_records_the_real_capture_time_not_the_label(tmp_path):
    """A run that fired late says so; the filename never becomes the claim."""
    snap = snapshot([task(1)])
    snap["captured_at_colombo"] = "2026-12-03T12:40:35.590769+05:30"
    record = bl.freeze(tmp_path, snap)
    assert record["captured_at_colombo"].startswith("2026-12-03T12:40:35")
    assert record["checkpoint"] == "1130"
