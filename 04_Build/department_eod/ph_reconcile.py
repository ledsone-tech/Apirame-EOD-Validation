"""Sheet against board: reconciliation, never replacement.

The written instruction is explicit - the Google Sheet is the authority for
EOD submission records, and the PostgreSQL task-alignment snapshot is "for
additional reconciliation, not as a replacement". So nothing here can change
a submission fact. It compares two independent readings and reports where
they disagree, which is the only thing a second source is good for.

They are measured differently and will not match, so the differences are
labelled rather than flagged as errors:

* the Sheet's `Assigned Task Count` is what the employee's own sheet showed
  at the 09:00 collection; the board's `tasks_allocated` is what was still
  open and countable at the ~15:10 snapshot. A gap between them is normal.
* the Sheet's `Claimed done` comes from the employee's EOD work cards; the
  board's `completed_with_proof` + `done_no_proof` come from board events. An
  employee who files an EOD without touching the board shows claimed work on
  one side and nothing on the other - which is the single most common shape
  in this data, not an anomaly.

So a row is `AGREES`, `DIFFERS` or `NOT VERIFIED`, and `DIFFERS` carries both
numbers and which source said what. No verdict is issued about the employee.
"""

from __future__ import annotations

from dataclasses import dataclass

from .alignment import NOT_VERIFIED, Unknown

AGREES = "AGREES"
DIFFERS = "DIFFERS"


@dataclass(frozen=True)
class Line:
    """One employee, both sources."""

    staff_id: str
    name: str
    sheet_assigned: object
    board_backlog: object
    sheet_claimed: object
    board_claimed: object
    board_not_updated: object
    assigned_state: str
    claimed_state: str
    note: str


@dataclass(frozen=True)
class Reconciliation:
    lines: tuple = ()
    unavailable_reason: str = ""
    #: Which board reading this was built from, for provenance.
    board_source: str = ""

    @property
    def is_available(self) -> bool:
        return not self.unavailable_reason

    @property
    def differing(self) -> tuple:
        return tuple(l for l in self.lines
                     if DIFFERS in (l.assigned_state, l.claimed_state))


def _compare(a, b) -> str:
    if isinstance(a, Unknown) or isinstance(b, Unknown):
        return NOT_VERIFIED
    return AGREES if int(a) == int(b) else DIFFERS


def build(sheet_rows, board_rows, *, board_state="COLLECTED",
          board_error="", board_source="") -> Reconciliation:
    """Compare the Sheet's employees against the board snapshot.

    `board_rows` is whatever `staging_ai.eod_task_alignment_daily` returned.
    A board that did not answer yields an unavailable reconciliation - the
    Sheet's own figures are untouched and still render, because the Sheet is
    the authority and the board is the cross-check.
    """
    if board_state != "COLLECTED":
        return Reconciliation(unavailable_reason=(
            f"The board snapshot could not be read ({board_state}"
            + (f": {board_error}" if board_error else "")
            + "), so no reconciliation is shown. The Sheet figures above are "
              "unaffected: the Sheet is the authority for EOD submission and "
              "the board is only a cross-check."),
            board_source=board_source)

    by_id = {str(r["staff_id"]): r for r in board_rows}

    lines = []
    for row in sheet_rows:
        board = by_id.get(str(row.staff_id))
        if board is None:
            lines.append(Line(
                staff_id=row.staff_id, name=row.name,
                sheet_assigned=row.assigned_tasks,
                board_backlog=Unknown(
                    "the board snapshot holds no row for this person on this "
                    "date"),
                sheet_claimed=row.claimed_done,
                board_claimed=Unknown(
                    "the board snapshot holds no row for this person"),
                board_not_updated=Unknown("no board row"),
                assigned_state=NOT_VERIFIED, claimed_state=NOT_VERIFIED,
                note=("Absent from the board snapshot. That is not a claim "
                      "about the work: it means no countable board item "
                      "existed for them at the snapshot.")))
            continue

        board_claimed = (int(board["completed_with_proof"])
                         + int(board["done_no_proof"]))
        backlog = int(board["tasks_allocated"])
        lines.append(Line(
            staff_id=row.staff_id, name=row.name,
            sheet_assigned=row.assigned_tasks,
            board_backlog=backlog,
            sheet_claimed=row.claimed_done,
            board_claimed=board_claimed,
            board_not_updated=int(board["not_updated"]),
            assigned_state=_compare(row.assigned_tasks, backlog),
            claimed_state=_compare(row.claimed_done, board_claimed),
            note=_note(row, backlog, board_claimed)))

    return Reconciliation(lines=tuple(lines), board_source=board_source)


def _note(row, backlog, board_claimed) -> str:
    claimed = row.claimed_done
    if isinstance(claimed, Unknown):
        return ("The Sheet states no claimed-done count, so the two cannot "
                "be compared.")
    if claimed > 0 and board_claimed == 0:
        return (f"The Sheet records {claimed} claimed done; the board records "
                f"none. The EOD was filed without the board being updated. "
                f"Neither source is wrong - they measure different acts.")
    if claimed == 0 and board_claimed > 0:
        return (f"The board records {board_claimed} done; the Sheet records "
                f"no claimed work. The board was updated without an EOD "
                f"work card.")
    if claimed == board_claimed:
        return "Both sources agree on the claimed count."
    return (f"Sheet {claimed} claimed vs board {board_claimed}. Expected to "
            f"differ: EOD work cards and board events are different records.")
