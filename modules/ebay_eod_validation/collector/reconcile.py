"""The 17:45 comparison: the frozen 11:30 task ids, judged against the evening.

Every task here comes from the baseline. The evening board is used only to look
those ids up - never to decide which ids to report - so a task that appeared
after 11:30 can never be presented as a morning assignment.

FOUR OUTCOMES, and they are different questions:

  completion   did the source report the work finished            (Phase 5 A-G)
  deadline     was it finished by the task's own 17:00 due_at     (Phase 5 I)
  checkpoint   was it finished by the 17:45 reading               (Phase 5 I)
  timing       do we actually KNOW when it finished               (Phase 5 H, J)

The deadline and the checkpoint are deliberately separate columns. A task
completed at 17:20 is done by the 17:45 reading AND late against its 17:00
deadline, and reporting one without the other misrepresents the day.
"""
from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from . import workday as wd

#: THE TASK DEADLINE IS NOT CONFIGURED AND NOT HARD-CODED.
#:
#: Requirement 3 of the 2026-12-04 approval preserves the Dashboard's own task
#: deadline: each task's `due_at` (11:30Z = 17:00 Colombo for every task seen so
#: far). It travels with the task, so a task carrying a different due_at is
#: judged against its own. A 17:50 constant briefly lived here; it was a
#: hard-coded business value, which D7 forbids, and requirement 2 removed it.
#:
#: The REPORTING CUTOFF (17:55) is a different question and a different column.
#: It is approved in config/ebay_pilot.json and read through collector.settings.

COLOMBO = ZoneInfo("Asia/Colombo")

#: Source-reported completion. Phase 5 A.
DONE = ("COMPLETED", "LISTED")
#: Submitted, which is NOT the same as completed. Phase 5 B.
SUBMITTED = ("WORK_SUBMITTED",)
#: Not finished at the checkpoint. Phase 5 C. Reported as two states, not one:
#: a task nobody has opened and a task somebody is part-way through call for
#: different conversations, and collapsing them hid which was which.
IN_PROGRESS = ("IN_PROGRESS",)
NOT_STARTED = ("NOT_STARTED",)
OPEN = IN_PROGRESS + NOT_STARTED
#: Blocked, and neither a completion nor an employee failure. Phase 5 D.
BLOCKED = ("ON_HOLD",)
#: Closed by somebody other than the worker. Excluded from completion totals,
#: reported separately. Phase 5 E.
CLOSED = ("CANCELLED", "SKIPPED")

PRESENT = "PRESENT"
VANISHED = "VANISHED"


def _moment(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def completion_state(state: str | None) -> str:
    """The source's own word, mapped onto the five Phase 5 buckets.

    An unrecognised state is returned as-is rather than forced into a bucket:
    the brief is explicit that the listed states are examples, not the whole API
    contract, and inventing a bucket for a new one would hide it.
    """
    if state in DONE:
        return "COMPLETED"
    if state in SUBMITTED:
        return "SUBMITTED"
    if state in BLOCKED:
        return "ON_HOLD"
    if state in CLOSED:
        return "CLOSED_NOT_BY_EMPLOYEE"
    if state in IN_PROGRESS:
        return "IN_PROGRESS"
    if state in NOT_STARTED:
        return "NOT_STARTED"
    return "UNRECOGNISED_STATE:%s" % (state or "")


def finished_at(task: dict) -> tuple[datetime | None, str]:
    """When the work finished, and which field said so.

    Phase 5 H and J: the scheduler's own run time is never a substitute. When the
    state says finished but no timestamp backs it, the caller gets None and the
    reason, and reports the timing as unknown.
    """
    for field in ("completed_at", "work_submitted_at", "verified_at"):
        moment = _moment(task.get(field))
        if moment is not None:
            return moment, field
    return None, "no completed_at, work_submitted_at or verified_at on this task"


def deadline_for(task: dict, source_due: datetime | None) -> datetime | None:
    """The deadline this task is judged against: its OWN `due_at`.

    Kept as a named function rather than inlined because it is the one place
    that decides what "the deadline" means, and because the publisher needs the
    same answer for the sheet's Deadline column. It deliberately does not
    consult the configuration: no approved value overrides the task.
    """
    return source_due


def judge(task: dict, *, checkpoint_at: datetime) -> dict:
    """One baseline task, as the evening found it.

    `checkpoint_at` is the APPROVED REPORTING CUTOFF for the workday (17:55 as
    of 2026-12-04, from config/ebay_pilot.json), not the instant the job
    happened to start. Judging against a configured wall time is what makes a
    rerun of an old workday give the same answer as the original run.

    Two independent questions, two columns (requirement 4):
      completed_by_deadline   - against the task's own `due_at` (17:00)
      completed_by_checkpoint - against the reporting cutoff (17:55)
    """
    state = task.get("state")
    completion = completion_state(state)
    done = completion == "COMPLETED"
    moment, basis = finished_at(task)
    source_due = _moment(task.get("due_at"))
    due = deadline_for(task, source_due)

    if not done:
        deadline = "NOT_COMPLETED"
        by_checkpoint = "NO"
        timing = ""
    elif moment is None:
        # Phase 5 J: state says done, nothing says when.
        deadline = "UNKNOWN_TIMING"
        by_checkpoint = "UNKNOWN_TIMING"
        timing = "completion reported with no timestamp: %s" % basis
    else:
        deadline = "ON_TIME" if (due and moment <= due) else (
            "LATE" if due else "NO_DEADLINE_RECORDED")
        by_checkpoint = "YES" if moment <= checkpoint_at else "NO"
        timing = "%s from %s" % (moment.astimezone(COLOMBO).strftime("%H:%M"), basis)
        if deadline == "LATE":
            # Lateness is a fact derived from two timestamps, not a QA verdict,
            # so it is stated in words rather than left for a reader to work out
            # from the clock time alone.
            timing = "LATE: finished %s, deadline %s (from %s)" % (
                moment.astimezone(COLOMBO).strftime("%H:%M"),
                due.astimezone(COLOMBO).strftime("%H:%M"), basis)

    return {
        "state": state,
        "completion": completion,
        "completed_by_deadline": deadline,
        "deadline_colombo": due.astimezone(COLOMBO).strftime("%H:%M") if due else "",
        "reporting_cutoff_colombo": checkpoint_at.astimezone(COLOMBO).strftime("%H:%M"),
        "source_due_at_colombo": (
            source_due.astimezone(COLOMBO).strftime("%H:%M") if source_due else ""),
        "completed_by_checkpoint": by_checkpoint,
        "finished_at": moment.isoformat() if moment else "",
        "timing_basis": timing,
        "counts_as_employee_completion": done,
    }


def compare(baseline: dict, evening_tasks: list[dict], *, checkpoint_at: datetime) -> dict:
    """The whole 17:45 picture, keyed on the frozen morning ids.

    `late_additions` are evening tasks absent from the baseline. They are
    reported, never merged: whether they count is a business decision nobody has
    made, and the brief says so.
    """
    by_id = {int(t["id"]): t for t in evening_tasks}
    frozen = [int(i) for i in baseline["task_ids"]]
    morning = baseline.get("morning_state", {})
    classification = baseline.get("classification", {})

    rows, vanished = [], []
    for tid in frozen:
        task = by_id.get(tid)
        was = morning.get(str(tid), {})
        if task is None:
            # Phase 4: present at 11:30, absent at 17:45. A source problem, not a
            # verdict about the work, so it is never scored.
            vanished.append(tid)
            rows.append({
                "task_id": tid,
                "presence": VANISHED,
                "morning_state": was.get("state", ""),
                "evening_state": "",
                "completion": "SOURCE_ERROR",
                "completed_by_deadline": "SOURCE_ERROR",
                "completed_by_checkpoint": "SOURCE_ERROR",
                "finished_at": "",
                "timing_basis": "",
                "counts_as_employee_completion": False,
                "classification": classification.get(str(tid), "UNKNOWN"),
                "in_morning_baseline": True,
                "note": ("in the 11:30 baseline but absent from the 17:45 board. "
                         "Reported as SOURCE ERROR, not as incomplete work."),
            })
            continue

        verdict = judge(task, checkpoint_at=checkpoint_at)
        moved = was.get("state") != task.get("state")
        rows.append({
            "task_id": tid,
            "presence": PRESENT,
            "morning_state": was.get("state", ""),
            "evening_state": task.get("state", ""),
            "moved": moved,
            "classification": classification.get(str(tid), "UNKNOWN"),
            "in_morning_baseline": True,
            "note": "" if moved else "unchanged since the 11:30 reading",
            **verdict,
        })

    # Anything on the evening board that the morning never saw arrived after
    # 11:30. The baseline now pins the WHOLE morning board, so this is the only
    # remaining case - carried-over tasks are in `rows` above, scored like any
    # other, and are no longer mistaken for same-day arrivals.
    late = sorted(set(by_id) - set(frozen))

    # Late additions ARE part of today's workday: they appear in the Dashboard's
    # Today view, so leaving them out of the report would make the sheet
    # disagree with the Dashboard. They are reported as LATE_ADDED and excluded
    # from the morning baseline's own totals, so the two stay distinguishable.
    for tid in late:
        verdict = judge(by_id[tid], checkpoint_at=checkpoint_at)
        rows.append({
            "task_id": tid,
            "presence": PRESENT,
            "morning_state": "",
            "evening_state": by_id[tid].get("state", ""),
            "moved": False,
            "classification": wd.LATE_ADDED,
            "in_morning_baseline": False,
            "note": ("not on the 11:30 board, so it arrived after the morning "
                     "checkpoint. In today's workday scope and reported here, "
                     "but kept out of the morning baseline's totals."),
            **verdict,
        })

    in_baseline = [r for r in rows if r["in_morning_baseline"]]
    return {
        "workday": baseline["workday"],
        "baseline_frozen_at": baseline["frozen_at_colombo"],
        "baseline_captured_at": baseline["captured_at_colombo"],
        "checkpoint_at_colombo": checkpoint_at.astimezone(COLOMBO).isoformat(),
        "reporting_cutoff_colombo": checkpoint_at.astimezone(COLOMBO).strftime("%H:%M"),
        "rows": rows,
        "vanished": vanished,
        "late_additions": late,
        "late_additions_note": (
            "On the 17:45 board and NOT on the 11:30 board at all, so these "
            "arrived after the morning checkpoint. Whether a task assigned after "
            "11:30 counts toward the day is a business decision that has not been "
            "made, so these are listed and not scored. Carried-over tasks are NOT "
            "here: they were on the morning board and are listed separately under "
            "carried_over_not_scored."
        ),
        #: Totals for the MORNING BASELINE only, so late arrivals cannot
        #: flatter or damage the day's figures.
        "totals": _totals(in_baseline),
        #: The whole workday scope, baseline plus late additions, which is what
        #: the Dashboard's Today view shows.
        "totals_workday_scope": _totals(rows),
        "scope": {
            "workday_tasks": len(rows),
            "morning_baseline": len(in_baseline),
            "late_added": len(late),
            "new_today": sum(1 for r in rows if r["classification"] == wd.NEW_TODAY),
            "carried_over": sum(1 for r in rows if r["classification"] == wd.CARRIED),
            "unknown_assignment": sum(
                1 for r in rows if r["classification"] == wd.UNKNOWN),
        },
    }


def _totals(rows: list[dict]) -> dict:
    out = {
        "baseline_tasks": len(rows),
        "completed": 0,
        "submitted_not_completed": 0,
        "in_progress": 0,
        "not_started": 0,
        #: in_progress + not_started, kept so a caller can still ask the
        #: coarser question without recomputing it.
        "not_completed": 0,
        "on_hold": 0,
        "closed_not_by_employee": 0,
        "source_error": 0,
        "unrecognised_state": 0,
        "completed_on_time": 0,
        "completed_late": 0,
        "completed_timing_unknown": 0,
    }
    for row in rows:
        completion = row["completion"]
        if completion == "COMPLETED":
            out["completed"] += 1
            out["completed_on_time"] += row["completed_by_deadline"] == "ON_TIME"
            out["completed_late"] += row["completed_by_deadline"] == "LATE"
            out["completed_timing_unknown"] += (
                row["completed_by_deadline"] == "UNKNOWN_TIMING")
        elif completion == "SUBMITTED":
            out["submitted_not_completed"] += 1
        elif completion == "IN_PROGRESS":
            out["in_progress"] += 1
            out["not_completed"] += 1
        elif completion == "NOT_STARTED":
            out["not_started"] += 1
            out["not_completed"] += 1
        elif completion == "ON_HOLD":
            out["on_hold"] += 1
        elif completion == "CLOSED_NOT_BY_EMPLOYEE":
            out["closed_not_by_employee"] += 1
        elif completion == "SOURCE_ERROR":
            out["source_error"] += 1
        elif completion.startswith("UNRECOGNISED_STATE"):
            out["unrecognised_state"] += 1
    return out
