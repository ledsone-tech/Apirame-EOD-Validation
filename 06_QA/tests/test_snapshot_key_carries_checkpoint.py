"""Two checkpoints on one day must not share a snapshot key.

`Three-Source 09-00 QA` merges on its `Snapshot Key` column, and
`qa_0900_row` used to hardcode `0900` into that key. So the 09:00 and the
17:45 readings of the same employee on the same work date produced the
SAME key, and the later run silently replaced the earlier snapshot.

That broke two stated rules with one literal: "do not overwrite existing
09:00 snapshots with 17:45 data", and "avoid duplicate snapshots". Found
2026-11-25 while reading back the first live 17:45 write, which showed
`2026-11-25:0900:356` on a 1745 run.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "04_Build") not in sys.path:
    sys.path.insert(0, str(ROOT / "04_Build"))

from collector import three_source_report as tsr      # noqa: E402


class _Identity:
    staff_id = 356
    alloc_employee_id = 166
    staff_user_id = 254
    state = "RESOLVED"
    is_resolved = True


class _Side:
    count = 0
    detail = ""
    state = "NONE"
    health = "OK"

    def __getattr__(self, name):                       # tolerant stub
        return 0


def _row(checkpoint):
    return tsr.qa_0900_row(
        work_date="2026-11-25", snapshot_at="2026-11-25T12:34:00+05:30",
        cutoff_at="2026-11-25T17:45:00+05:30", employee="staff 356",
        identity=_Identity(), my_work=_Side(), queue=_Side(),
        register=_Side(), expected=[], missing=[],
        health={"MY_WORK": "OK", "CENTRAL_TASK_QUEUE": "OK",
                "PH_DAILY_REGISTER": "OK"},
        basis="RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT",
        checkpoint=checkpoint)


def test_the_key_carries_the_checkpoint():
    assert _row("1745")[0] == "2026-11-25:1745:356"


def test_two_checkpoints_do_not_collide():
    """The regression. Before the fix both were 2026-11-25:0900:356."""
    assert _row("0900")[0] != _row("1745")[0]


def test_the_default_is_unchanged_for_existing_callers():
    """Any caller that predates the parameter keeps its old key exactly."""
    assert _row("0900")[0] == "2026-11-25:0900:356"


def test_the_key_column_is_still_the_merge_key():
    """If this stops being the merge key the collision stops mattering -
    and so does this test, which should then be revisited deliberately."""
    spec = next(t for t in tsr.TABS if t.title == "Three-Source 09-00 QA")
    assert spec.key_column == "Snapshot Key"
    assert spec.headers[0] == "Snapshot Key"
