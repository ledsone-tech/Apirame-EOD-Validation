"""Tasks that arrive after the 09:00 reading, reconciled without rewriting it.

The case these exist for: on 2026-11-18 an URGENT task for Jathisha was
created at 09:27 and delivered; the 09:00 Assignment QA tab, written at
09:00, could not possibly have counted it. The wrong fix is to re-run the
09:00 report and overwrite the snapshot, which destroys the record of what
was true at 09:00. The right one is a second, append-only reconciliation.

So the rules under test:

* late is **measured** (`created_at > cutoff`), never inferred, and an
  undated post is never called late;
* a **held** late task is reported too - it arrived and never reached the
  person, which is the failure a reconciliation exists to catch;
* the Arrival ID is one id per task per work date, so re-running appends
  nothing;
* nothing here produces a row for the 09:00 tab.

Nothing here touches Google or the database.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import late_arrivals as la        # noqa: E402
from collector import live_team18 as live        # noqa: E402
from collector import mywork_sheet as mw         # noqa: E402

SL = ZoneInfo("Asia/Colombo")
WORK_DATE = "2026-11-18"
CUTOFF = datetime(2026, 11, 18, 9, 0, tzinfo=SL)
DETECTED = datetime(2026, 11, 18, 10, 23, tzinfo=SL)
ROSTER = {325: "Jathisha", 122: "Abinayaa"}


def post(post_id, *, staff_id=325, minutes=27, text="Review three pages",
         close_note="", closed=False, priority="URGENT", source_ref=None,
         created=True):
    created_at = CUTOFF + timedelta(minutes=minutes) if created else None
    return {
        "post_id": post_id, "staff_id": staff_id, "text": text,
        "detail": "why this matters, at length " * 5,
        "priority": priority, "created_at": created_at,
        "closed_at": created_at if closed else None,
        "close_note": close_note, "due_on": None,
        "source_ref": source_ref or f"TEAM18-QUEUE-TMP-18-000{post_id % 10}",
        "owner_bot": "TEAM18_QUEUE", "created_by": "TEAM18_QUEUE",
    }


def sheet(staff_id=325, refs=(), *, state=mw.READ_OK, first_row=23):
    tasks = [
        mw.MyWorkTask(bp_ref=ref, staff_id=staff_id,
                      employee=ROSTER.get(staff_id, "?"),
                      source_sheet_id="SHEET",
                      row_number=first_row + n, description="x")
        for n, ref in enumerate(refs)
    ]
    return mw.MyWorkSheet(staff_id=staff_id, employee=ROSTER.get(staff_id, "?"),
                          source_sheet_id="SHEET", read_state=state,
                          detail="", tasks=tasks)


def rows(posts, sheets=None):
    return la.late_rows(posts, sheets if sheets is not None else [],
                        work_date=WORK_DATE, cutoff=CUTOFF,
                        detected_at=DETECTED, roster=ROSTER)


# ===========================================================================
# What counts as late
# ===========================================================================

def test_a_task_created_after_the_cutoff_is_late():
    out = rows([post(294281, minutes=27)], [sheet(refs=("BP-294281",))])
    assert len(out) == 1
    assert out[0]["BP Ref"] == "BP-294281"
    assert out[0]["Minutes After 09:00"] == 27
    assert out[0]["At 09:00 Checkpoint"] == la.MISSING_AT_0900


def test_a_task_created_before_the_cutoff_is_not_late():
    assert rows([post(292075, minutes=-137)]) == []


def test_a_task_created_exactly_at_the_cutoff_is_not_late():
    """The 09:00 reading includes 09:00:00."""
    assert rows([post(1, minutes=0)]) == []


def test_an_undated_post_is_never_called_late():
    """Dating it from the run clock would invent the fact the row states."""
    assert rows([post(2, created=False)]) == []


def test_notices_are_not_assignments():
    assert rows([post(3, priority="NOTICE")]) == []


def test_the_day_is_deduplicated_on_post_id():
    p = post(294281)
    assert len(rows([p, dict(p)])) == 1


# ===========================================================================
# Where the late task actually got to
# ===========================================================================

def test_a_delivered_late_task_reads_delivered_with_its_sheet_row():
    out = rows([post(294281)], [sheet(refs=("BP-294281",), first_row=23)])
    assert out[0]["Reconciliation"] == la.DELIVERED
    assert out[0]["Employee Sheet Visibility"] == live.VIS_VISIBLE
    assert out[0]["Sheet Row"] == "23"
    assert "27 min after" in out[0]["Note"]


def test_a_held_late_task_is_reported_not_dropped():
    """It arrived late AND never reached the person. Both are the point."""
    out = rows([post(294275, minutes=15, closed=True,
                     close_note="QUALITY_HOLD (MD-094): Q19 no objective. "
                                "Not sent to the person.")],
               [sheet(refs=())])
    assert len(out) == 1
    assert out[0]["Reconciliation"] == la.HELD
    assert out[0]["PostgreSQL Status"] == live.PG_HELD
    assert out[0]["Sheet Row"] == ""
    assert "Never reached the employee" in out[0]["Note"]


def test_an_open_task_not_yet_on_the_sheet_is_awaiting_the_feed():
    out = rows([post(294281)], [sheet(refs=())])
    assert out[0]["Reconciliation"] == la.NOT_VISIBLE
    assert "next run" in out[0]["Note"]


def test_an_unreadable_feed_is_a_source_fault_not_a_delivery_failure():
    out = rows([post(294281)],
               [sheet(refs=(), state=mw.READ_LOADING)])
    assert out[0]["Reconciliation"] == la.FEED_DOWN
    assert out[0]["Employee Sheet Visibility"] == live.VIS_UNKNOWN
    assert out[0]["Sheet Row"] == live.NOT_VERIFIABLE
    assert "not a finding about the employee" in out[0]["Note"]


def test_both_of_the_days_real_late_tasks_are_reported():
    """18 Nov: one held at +15, one delivered at +27."""
    out = rows([
        post(294275, minutes=15, closed=True,
             close_note="QUALITY_HOLD (MD-094): Q19 no objective",
             source_ref="TEAM18-QUEUE-TMP-18-0002"),
        post(294281, minutes=27, source_ref="TEAM18-QUEUE-TMP-18-0003"),
    ], [sheet(refs=("BP-294281",))])
    assert [r["BP Ref"] for r in out] == ["BP-294275", "BP-294281"]
    assert [r["Queue Task ID"] for r in out] == ["TMP-18-0002", "TMP-18-0003"]
    assert la.summary(out) == {la.HELD: 1, la.DELIVERED: 1}


# ===========================================================================
# The duplicate guard
# ===========================================================================

def test_the_arrival_id_is_one_per_task_per_work_date():
    assert la.arrival_id(WORK_DATE, "BP-294281") == \
        "2026-11-18:LATE:BP-294281"


def test_re_running_appends_nothing():
    out = rows([post(294281)], [sheet(refs=("BP-294281",))])
    assert la.new_rows(out, [r["Arrival ID"] for r in out]) == []


def test_a_new_late_task_is_still_appended_alongside_an_old_one():
    out = rows([
        post(294275, minutes=15, source_ref="TEAM18-QUEUE-TMP-18-0002"),
        post(294281, minutes=27, source_ref="TEAM18-QUEUE-TMP-18-0003"),
    ], [sheet(refs=("BP-294281",))])
    already = ["2026-11-18:LATE:BP-294275"]
    fresh = la.new_rows(out, already)
    assert [r["BP Ref"] for r in fresh] == ["BP-294281"]


def test_the_same_task_on_another_work_date_is_a_different_arrival():
    assert la.arrival_id("2026-11-19", "BP-294281") != \
        la.arrival_id(WORK_DATE, "BP-294281")


# ===========================================================================
# An evening arrival, which no run of its own day would ever see
# ===========================================================================

def test_the_previous_working_day_steps_back_over_the_weekend():
    assert la.previous_workday("2026-11-18") == "2026-11-17"   # Wed -> Tue
    assert la.previous_workday("2026-11-16") == "2026-11-13"   # Mon -> Fri
    assert la.previous_workday("2026-11-17") == "2026-11-16"


def test_a_task_created_after_1500_is_still_late_for_its_own_day():
    """The 15:00 run cannot see it; the next 09:00 sweep must."""
    out = rows([post(9, minutes=420)])           # 16:00
    assert len(out) == 1
    assert out[0]["Minutes After 09:00"] == 420
    assert out[0]["At 09:00 Checkpoint"] == la.MISSING_AT_0900


def test_the_0900_run_sweeps_the_previous_working_day():
    src = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
        encoding="utf-8")
    assert "la.previous_workday(work_date)" in src
    assert 'if args.checkpoint == "0900" and collected["db_state"]' in src


# ===========================================================================
# The 09:00 snapshot is never touched
# ===========================================================================

def test_this_module_produces_no_09_00_columns():
    """A late-arrival row must not be mistakable for a 09:00 QA row."""
    import run_live_checkpoint as rl
    out = rows([post(294281)], [sheet(refs=("BP-294281",))])
    assert set(out[0]) == set(la.LATE_HEADERS)
    assert not set(out[0]) & set(rl.QA_HEADERS) - {"Work Date", "Employee",
                                                   "Staff ID", "Priority"}


def test_the_runner_writes_the_late_tab_by_appending_only():
    """write_block clears a tab; this log must only ever grow."""
    src = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
        encoding="utf-8")
    assert "def append_late_arrivals" in src
    assert "writer.append_late_arrivals(late_new)" in src
    assert f'write_block(\n            TAB_LATE' not in src
    assert "TAB_LATE, la.LATE_HEADERS" not in src


def test_the_late_pass_never_writes_the_09_00_tab():
    """The 09:00 tab is written only by the 09:00 checkpoint."""
    src = (ROOT / "automation" / "run_live_checkpoint.py").read_text(
        encoding="utf-8")
    qa_writes = [ln for ln in src.splitlines() if "TAB_QA," in ln]
    assert qa_writes, "expected the 09:00 tab to be written somewhere"
    guard = 'if args.checkpoint == "0900" and wanted(TAB_QA):'
    assert guard in src
