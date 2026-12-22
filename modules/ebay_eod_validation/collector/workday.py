"""THE WORKDAY SCOPE IS THE WHOLE BOARD, NOT JUST NEW WORK.

`GET /lod/admin/tasks?workday=<date>` is the endpoint behind the Dashboard's own
Today view, and what it returns IS today's workday: 38 tasks on 2026-12-03, of
which 28 were carried over from earlier days. An employee opening the Dashboard
sees all of theirs - Sharmilan sees 13, twelve of them carried.

An earlier version of this module treated only `carry_count == 0 and
original_workday == today` as today's work and reported 9 tasks out of 38. That
answered "what was created today", which is a different question, and it made
twelve of Sharmilan's thirteen tasks vanish from the report. Carried-over work
is still today's work: it is assigned, it is open, and it is due.

So nothing here filters the board. `split` CLASSIFIES every task - NEW_TODAY,
CARRIED, or UNKNOWN when the two signals disagree - and the caller keeps them
all. The distinction is reported in its own column, never by omission.
HOW EACH TASK IS CLASSIFIED once it is in scope.

THE SOURCE HAS NO ASSIGNMENT TIMESTAMP. Checked against 37 live records on
2026-12-03: `assigned_at`, `selected_at` and `created_at` are in none of them,
on the list serializer or the detail one. `lod_task.created_at` exists in the
database but is serialized by neither.

What the source does carry, at DAY grain, is two fields that answer the question
independently:

    carry_count == 0          the task has never been carried to another day
    original_workday == today the day the task first appeared on a board

On 2026-12-03 both named the SAME 9 of 37 tasks, with no disagreement. That
agreement is the whole basis for trusting the answer, so it is checked on every
run rather than assumed: a task the two disagree about is `UNKNOWN`, never
quietly placed on one side. A quiet guess here would put a colleague's carried
task into today's "newly assigned" count.

WHAT THIS CANNOT DO. It answers "was this assigned TODAY", not "was this
assigned BEFORE 11:30". Nothing in the payload records the time of day a task
arrived, so a task added at 14:00 is indistinguishable from one present at
08:00. The only honest answer to "what was on the board at 11:30" is "what the
11:30 run saw" - see collector/baseline.py, which freezes exactly that. A missed
11:30 run therefore cannot be reconstructed afterwards; it is reported missing.

`due_at` is NOT evidence of assignment. On 2026-12-03 all 37 tasks carried the
same `due_at`, carried-over ones included, so a due date of today says only that
today is the deadline.
"""
from __future__ import annotations

NEW_TODAY = "NEW_TODAY"
CARRIED = "CARRIED"
UNKNOWN = "UNKNOWN"
#: In today's workday scope at 17:45 but absent from the 11:30 baseline, so it
#: arrived after the morning checkpoint. Reported, and kept out of the morning
#: baseline's own totals.
LATE_ADDED = "LATE_ADDED"


def _carry(task: dict) -> int | None:
    """`carry_count` as an int, or None when the field is absent or unreadable.

    Absent is not zero. A missing field means the question is unanswered, and
    treating it as 0 would silently promote the task into today's baseline.
    """
    raw = task.get("carry_count")
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def assignment_state(task: dict, workday: str) -> tuple[str, str]:
    """(state, reason). The reason is written into the sheet, so it names fields."""
    carry = _carry(task)
    original = task.get("original_workday") or None

    if carry is None and original is None:
        return UNKNOWN, "neither carry_count nor original_workday is present on this task"
    if carry is None:
        # One witness only. It is a real field, but nothing corroborates it.
        if original == workday:
            return UNKNOWN, (
                "original_workday is %s but carry_count is absent, so 'new today' "
                "has only one witness" % original)
        return CARRIED, "original_workday %s is earlier than %s" % (original, workday)
    if original is None:
        if carry == 0:
            return UNKNOWN, (
                "carry_count is 0 but original_workday is absent, so 'new today' "
                "has only one witness")
        return CARRIED, "carry_count %d, and original_workday is absent" % carry

    by_carry = carry == 0
    by_workday = original == workday
    if by_carry and by_workday:
        return NEW_TODAY, "carry_count 0 and original_workday %s" % original
    if not by_carry and not by_workday:
        return CARRIED, "carried %d day(s); first assigned %s" % (carry, original)
    return UNKNOWN, (
        "carry_count %d and original_workday %s disagree about whether this was "
        "assigned on %s" % (carry, original, workday))


def split(tasks: list[dict], workday: str) -> dict:
    """Group a task list by assignment state, keeping each task's reason.

    Returns ids as lists in the source's own order, so a snapshot of this is
    stable and diffable between the two checkpoints.
    """
    out: dict = {NEW_TODAY: [], CARRIED: [], UNKNOWN: [], "reasons": {}}
    for task in tasks:
        state, reason = assignment_state(task, workday)
        out[state].append(task["id"])
        out["reasons"][str(task["id"])] = {"state": state, "reason": reason}
    return out


def new_today(tasks: list[dict], workday: str) -> list[dict]:
    """Only the tasks both fields agree were assigned or selected today.

    UNKNOWN is deliberately excluded from the baseline AND reported separately by
    `split`, rather than being dropped silently: the brief asks that evidence not
    be discarded when the assignment date cannot be established.
    """
    return [t for t in tasks if assignment_state(t, workday)[0] == NEW_TODAY]
