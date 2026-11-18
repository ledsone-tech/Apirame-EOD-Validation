"""Tasks that arrived AFTER the 09:00 checkpoint, reconciled separately.

The 09:00 Assignment QA tab is a reading taken at 09:00. A task created at
09:27 was not missed by it - it did not exist yet. So the honest record is
not a corrected 09:00 report but a second, later one, and the first must
stay exactly as it was written.

That is the whole design rule here: **this module never produces a row for
the 09:00 tab.** It produces rows for an append-only reconciliation tab,
each one saying what was true at 09:00 and what became true afterwards.

What makes a row late is measured, not inferred: `created_at > cutoff` for
the work date, from the database. A post with no `created_at` is reported
`NOT_VERIFIABLE` and is not claimed to be late, because dating it from the
run clock would invent the one fact the row exists to state.

A held task is included. It arrived late and never reached the employee,
and a reconciliation that listed only the successful arrival would repeat
the failure it exists to catch.

Nothing here reads a sheet, a database or a clock: the caller passes what
it read once, so every row is derived from one observation.
"""

from __future__ import annotations

from datetime import datetime

from . import live_team18 as live

#: The tab these rows are appended to. Never the 09:00 tab.
TAB = "Late Arrival Reconciliation"

LATE_HEADERS = [
    "Arrival ID", "Work Date", "Detected At", "Employee", "Staff ID",
    "Queue Task ID", "BP Ref", "Task Title / Description", "Priority",
    "Assigned At", "Minutes After 09:00", "At 09:00 Checkpoint",
    "PostgreSQL Status", "Employee Sheet Visibility", "Sheet Row",
    "Reconciliation", "Note",
]

#: What the 09:00 reading could honestly have said about this task.
MISSING_AT_0900 = "MISSING_AT_0900"
PRESENT_AT_0900 = "PRESENT_AT_0900"
UNDATED = "NOT_VERIFIABLE"

#: Where it got to afterwards.
DELIVERED = "DELIVERED"
HELD = "HELD_BY_GATE_NOT_DELIVERED"
NOT_VISIBLE = "CREATED_NOT_YET_VISIBLE"
FEED_DOWN = "FEED_UNREADABLE"
CLOSED = "SYSTEM_CLOSED"


def arrival_id(work_date: str, ref: str) -> str:
    """The duplicate guard, and the only definition of it.

    One id per task per work date, so re-running the reconciliation any
    number of times appends nothing new. The tab itself carries these ids,
    which is why the tab - not a local ledger - is the guard.
    """
    return f"{work_date}:LATE:{ref}"


def minutes_after(created, cutoff: datetime) -> int | None:
    if not isinstance(created, datetime):
        return None
    if created.tzinfo is None or cutoff.tzinfo is None:
        return None
    return int(round((created - cutoff).total_seconds() / 60.0))


def is_late(row: dict, cutoff: datetime) -> bool:
    """Created after the checkpoint's cutoff. Undated is never 'late'."""
    created = row.get("created_at")
    if not isinstance(created, datetime):
        return False
    return created > cutoff


def reconciliation(row: dict, vis: str) -> str:
    """Where a late task actually got to, in the words already in use."""
    status = live.pg_status(row)
    if status == live.PG_HELD:
        return HELD
    if vis == live.VIS_UNKNOWN:
        return FEED_DOWN
    if vis == live.VIS_VISIBLE:
        return DELIVERED
    if status == live.PG_CLOSED:
        return CLOSED
    return NOT_VISIBLE


def sheet_row_of(ref: str, sheet) -> str:
    """The employee sheet's own row number for this task, or why not.

    The row number is evidence a reader can check by eye, so it is taken
    from the parsed sheet and never computed.
    """
    if sheet is None or not getattr(sheet, "usable", False):
        return live.NOT_VERIFIABLE
    item = sheet.by_ref().get(ref)
    if item is None:
        return ""
    # `mywork_sheet.MyWorkTask.row_number` - "for a human to find it; never
    # an id", which is exactly what this column is for.
    value = getattr(item, "row_number", None)
    if value:
        return str(value)
    if isinstance(item, dict) and item.get("row_number"):
        return str(item["row_number"])
    return live.NOT_VERIFIABLE


def note_for(row: dict, verdict: str, mins: int | None) -> str:
    """One line a lead can act on, or nothing."""
    if verdict == HELD:
        note = (row.get("close_note") or "").strip()
        return (f"Never reached the employee. {note[:180]}" if note
                else "Held by the quality gate; never reached the employee.")
    if verdict == NOT_VISIBLE:
        return ("Created and open, not yet on the employee's sheet. The "
                "sheet feed carries it on its next run.")
    if verdict == FEED_DOWN:
        return ("The employee's feed could not be read, so delivery is "
                "unknown. A source fault, not a finding about the employee.")
    if verdict == DELIVERED:
        return (f"Arrived {mins} min after the 09:00 reading, so the 09:00 "
                f"tab could not have counted it." if mins is not None
                else "Arrived after the 09:00 reading.")
    return ""


def late_rows(posts: list[dict], sheets: list, *, work_date: str,
              cutoff: datetime, detected_at: datetime, roster: dict,
              include_notices: bool = False) -> list[dict]:
    """One reconciliation row per task created after the cutoff.

    `posts` is the day's posts as `live.POSTS_CREATED_SQL` returns them.
    Deduplicated on `post_id`, the authoritative identity, so a task seen
    twice is one row.
    """
    by_staff = live.sheets_by_staff(sheets)
    seen: set = set()
    out: list[dict] = []
    for row in posts:
        pid = row.get("post_id")
        if pid in seen:
            continue
        if not include_notices and not live.is_task_row(row):
            continue
        if not is_late(row, cutoff):
            continue
        seen.add(pid)

        ref = live.bp_ref(row)
        sheet = by_staff.get(row.get("staff_id"))
        vis = live.visibility(ref, sheet)
        verdict = reconciliation(row, vis)
        mins = minutes_after(row.get("created_at"), cutoff)
        title = (row.get("text") or "").strip() or (
            row.get("detail") or "").strip()
        out.append({
            "Arrival ID": arrival_id(work_date, ref),
            "Work Date": work_date,
            "Detected At": detected_at.isoformat(timespec="seconds"),
            "Employee": roster.get(row.get("staff_id"),
                                   f"staff {row.get('staff_id')}"),
            "Staff ID": row.get("staff_id"),
            "Queue Task ID": live.queue_task_id(row) or "",
            "BP Ref": ref,
            "Task Title / Description": title[:400],
            "Priority": (row.get("priority") or "").upper(),
            "Assigned At": live.iso(row.get("created_at")),
            "Minutes After 09:00": "" if mins is None else mins,
            "At 09:00 Checkpoint": MISSING_AT_0900,
            "PostgreSQL Status": live.pg_status(row),
            "Employee Sheet Visibility": vis,
            "Sheet Row": sheet_row_of(ref, sheet),
            "Reconciliation": verdict,
            "Note": note_for(row, verdict, mins),
        })
    out.sort(key=lambda r: (str(r["Assigned At"]), r["BP Ref"]))
    return out


def previous_workday(iso_date: str) -> str:
    """The working day before this one. Monday steps back to Friday.

    The 15:00 run is the last of the day, so a task created at 16:00 falls
    outside every run: tomorrow's passes ask about tomorrow's date. The
    09:00 run therefore also reconciles the previous working day, which is
    the only way a late evening arrival is ever reported at all.
    """
    from datetime import date, timedelta
    d = date.fromisoformat(iso_date) - timedelta(days=1)
    while d.weekday() >= 5:                      # Sat/Sun
        d -= timedelta(days=1)
    return d.isoformat()


def new_rows(rows: list[dict], existing_ids) -> list[dict]:
    """The rows whose Arrival ID is not already on the tab."""
    have = {str(i).strip() for i in existing_ids}
    return [r for r in rows if r["Arrival ID"] not in have]


def summary(rows: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        out[r["Reconciliation"]] = out.get(r["Reconciliation"], 0) + 1
    return out
