"""Keep only TODAY's system-assigned rows on the Central Task Queue.

The queue is a worklist somebody types into. As at 2026-11-24 it holds
23 rows: 16 system rows ALL dated 2026-11-19, and 7 rows the lead
typed, dated 16, 18, 19 and 20 Nov. So the system half is five days
stale and the lead is reading yesterday's robot against today's work.

What a daily refresh must never do
----------------------------------
Lose a row somebody typed. A lead's row is the one thing here that
exists nowhere else: a system row can be rebuilt from
`person_board_post` at any time, and a typed row cannot be rebuilt
from anything.

So the classifier is deliberately lopsided. A row is retired ONLY when
it is positively identified as system AND its date is not today. Every
other row - manual, ambiguous, undated, half-typed, blank-sourced - is
kept. `classify()` has no branch that retires a row it is unsure
about, and the tests assert that an unrecognised row survives.

How a system row identifies itself
----------------------------------
Three independent marks, and two must agree:

* `Task ID` begins `BOT-`
* `Task Source` is `BOT_ASSIGNED`
* `Publisher` is `SYSTEM`

Requiring two means a lead who types `BOT-something` into the Task ID
by hand does not get their row deleted, and a system row whose
`Task Source` was blanked is still recognised. On the live tab all
three agree for all 16 system rows, so the quorum costs nothing today
and protects against the day somebody edits one cell.

The two formula columns are never written
-----------------------------------------
`Required Fields` and `Missing` (columns 15 and 16) are live formulas
built from `queue_validation.REQUIRED`. They are per-row, they already
exist for rows 5-204, and they recompute for whatever lands in the
row. Writing values over them would silently replace the 12-field
check with a frozen string - which is the shape of the bug that had
the tab reporting "3 missing" when six fields were empty. So the write
skips them: columns A:N and Q:T, never O:P.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: Columns 15 and 16, one-based. Live formulas. Never written.
FORMULA_COLUMNS = (15, 16)

SYSTEM_TASK_PREFIX = "BOT-"
SYSTEM_TASK_SOURCE = "BOT_ASSIGNED"
SYSTEM_PUBLISHER = "SYSTEM"
MANUAL_TASK_SOURCE = "MANUAL_QUEUE"

#: Row dispositions.
KEEP_MANUAL = "KEEP_MANUAL"
KEEP_SYSTEM_TODAY = "KEEP_SYSTEM_TODAY"
KEEP_UNRECOGNISED = "KEEP_UNRECOGNISED"
RETIRE_SYSTEM_STALE = "RETIRE_SYSTEM_STALE"

KEEP = {KEEP_MANUAL, KEEP_SYSTEM_TODAY, KEEP_UNRECOGNISED}


class RefreshError(RuntimeError):
    """The tab is not the shape this refresh was written for."""


@dataclass
class Row:
    index: int
    values: list
    disposition: str = ""
    why: str = ""

    @property
    def keeps(self) -> bool:
        return self.disposition in KEEP


def _get(header, values, name, default=""):
    """By HEADING. The queue has been reordered before, and a
    positional read is how the dropdowns ended up on the wrong
    columns."""
    try:
        i = header.index(name)
    except ValueError:
        return default
    return str(values[i]).strip() if i < len(values) else default


def system_marks(header, values) -> tuple:
    """`(count, marks)` - how many of the three agree."""
    task_id = _get(header, values, "Task ID")
    source = _get(header, values, "Task Source")
    publisher = _get(header, values, "Publisher")
    marks = {
        "task_id_prefix": task_id.upper().startswith(SYSTEM_TASK_PREFIX),
        "task_source": source.upper() == SYSTEM_TASK_SOURCE,
        "publisher": publisher.upper() == SYSTEM_PUBLISHER,
    }
    return sum(marks.values()), marks


def classify(header, values, *, today: str, quorum: int = 2) -> tuple:
    """`(disposition, why)` for one row. Never guesses towards deletion."""
    if not any(str(c).strip() for c in values):
        return KEEP_UNRECOGNISED, "blank row"

    source = _get(header, values, "Task Source").upper()
    if source == MANUAL_TASK_SOURCE:
        return KEEP_MANUAL, "Task Source says MANUAL_QUEUE"

    n, marks = system_marks(header, values)
    if n < quorum:
        agreed = [k for k, v in marks.items() if v]
        return KEEP_UNRECOGNISED, (
            f"only {n} of 3 system marks "
            f"({agreed or 'none'}); kept, because a row this refresh "
            f"cannot positively identify as system may be one somebody "
            f"typed, and a typed row exists nowhere else")

    date = _get(header, values, "Assignment Date")
    if not date:
        return KEEP_UNRECOGNISED, (
            "looks like a system row but carries no Assignment Date, so "
            "'not today' cannot be established")
    if date == today:
        return KEEP_SYSTEM_TODAY, f"system row for today ({date})"
    return RETIRE_SYSTEM_STALE, (
        f"system row dated {date}, not today ({today})")


@dataclass
class Plan:
    today: str
    header: list
    kept: list = field(default_factory=list)
    retired: list = field(default_factory=list)
    new_rows: list = field(default_factory=list)

    @property
    def final_values(self) -> list:
        """Kept rows in their original order, then today's new ones."""
        return [r.values for r in self.kept] + list(self.new_rows)

    @property
    def counts(self) -> dict:
        out = {"kept": len(self.kept), "retired": len(self.retired),
               "new": len(self.new_rows),
               "final": len(self.final_values)}
        for d in (KEEP_MANUAL, KEEP_SYSTEM_TODAY, KEEP_UNRECOGNISED):
            out[d] = sum(1 for r in self.kept if r.disposition == d)
        return out


def build_plan(header, rows, *, today: str, new_rows=None,
               quorum: int = 2) -> Plan:
    """`rows` is `[(row_index, values)]` as read from the tab."""
    for required in ("Task ID", "Assignment Date", "Task Source",
                     "Publisher"):
        if required not in header:
            raise RefreshError(
                f"the queue has no {required!r} column, which this "
                f"refresh needs to tell a system row from one somebody "
                f"typed. Refusing to retire anything without it.")

    plan = Plan(today=today, header=list(header))
    for index, values in rows:
        disposition, why = classify(header, values, today=today,
                                    quorum=quorum)
        row = Row(index=index, values=list(values),
                  disposition=disposition, why=why)
        (plan.kept if row.keeps else plan.retired).append(row)

    # A new row must not duplicate a system row already kept for today.
    have = {_get(header, r.values, "Task ID").upper()
            for r in plan.kept}
    for values in (new_rows or []):
        tid = _get(header, values, "Task ID").upper()
        if tid and tid in have:
            continue
        plan.new_rows.append(list(values))
        have.add(tid)
    return plan


def write_ranges(header, first_row: int, values: list) -> list:
    """`[(a1_range, block)]`, split so the formula columns are skipped.

    Returns the left block (before the formulas) and the right block
    (after them) as separate ranges. The formula cells are in neither.
    """
    width = len(header)
    left_end = min(FORMULA_COLUMNS) - 1          # 14
    right_start = max(FORMULA_COLUMNS) + 1       # 17
    out = []
    if not values:
        return out
    left = [row[:left_end] + [""] * max(0, left_end - len(row))
            for row in values]
    out.append((_a1_block(first_row, 1, left_end, len(values)), left))
    if width >= right_start:
        right = [(row[right_start - 1:width]
                  + [""] * max(0, width - right_start + 1
                               - len(row[right_start - 1:width])))
                 for row in values]
        out.append((_a1_block(first_row, right_start, width,
                              len(values)), right))
    return out


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _a1_block(first_row, start_col, end_col, n_rows) -> str:
    return (f"{_col(start_col)}{first_row}:"
            f"{_col(end_col)}{first_row + n_rows - 1}")


def clear_ranges(header, first_row: int, last_row: int) -> list:
    """The tail left over when the refresh shortens the list.

    Clears value columns only. The formulas stay, so an emptied row
    goes back to reading blank rather than losing its check.
    """
    if last_row < first_row:
        return []
    width = len(header)
    left_end = min(FORMULA_COLUMNS) - 1
    right_start = max(FORMULA_COLUMNS) + 1
    out = [_a1_block(first_row, 1, left_end, last_row - first_row + 1)]
    if width >= right_start:
        out.append(_a1_block(first_row, right_start, width,
                             last_row - first_row + 1))
    return out


def system_row(header, *, post_id, bp_ref, assigned_to, title,
               instructions, priority, work_date, deadline,
               status, created_at) -> list:
    """One of today's system rows, in this tab's column order.

    Built by heading, so a reordered tab cannot shift the values. The
    formula columns are emitted as empty strings and then excluded from
    the write by `write_ranges`.
    """
    by_name = {
        "Task ID": f"BOT-BP-{post_id}",
        "BP Ref (Phase 2)": bp_ref or f"BP-{post_id}",
        "Assigned To": assigned_to,
        "Publisher": SYSTEM_PUBLISHER,
        "Task Title": title,
        "Instructions": instructions,
        "Deliverable": "",
        "Acceptance Criteria": "",
        "Priority": priority,
        "Assignment Date": work_date,
        "Deadline": deadline or work_date,
        "Current Status": status,
        "Created At": created_at,
        "Sync Status": "SYNCED",
        "Objective": "",
        "Objective How": "",
        "Value £/week": "",
        "Task Source": SYSTEM_TASK_SOURCE,
    }
    return [by_name.get(h, "") for h in header]
