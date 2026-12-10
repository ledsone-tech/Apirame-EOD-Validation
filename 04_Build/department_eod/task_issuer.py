"""Issue the Task ID for ONE named queue row, through the approved issuer.

WHY THIS MODULE EXISTS

A task saved from the dashboard reaches the queue with its `Task ID` cell
**blank**, because `sheet_writer.PROTECTED_COLUMNS` holds that column shut:
a form must not write the one value the publisher keys its idempotency on.
Something else has to issue it, and until now that something was a
scheduled job running every ten minutes. So a task created at 09:01
waited until 09:10 to be given an id, and only then could a publish
request be written.

That ten-minute wait is the whole gap between "saved" and "published".
The publisher itself is quick - the live worker polls every twenty
seconds - so closing the gap means issuing the id in the same request
that saved the row, not building anything new.

WHAT THIS DOES NOT DO

It does not issue a Task ID itself, and it holds no prefix, no sequence
and no namespace rule. Every one of those lives in
`automation/issue_task_ids.py`, which is the approved issuer, and this
module is a seam to it - the same shape as `google_client`, for the same
reason: the helper sits in `automation/`, outside this package, and a
copy here would drift from the issuer the scheduled job uses.

It writes nothing to PostgreSQL. It does not publish. Publication stays
with the authorised worker, which is the only thing holding a write
credential.

THE ONE SAFETY PROPERTY THAT MATTERS

**It issues an id for one named row and for no other row.**

`issue_task_ids.plan` reads the whole tab and returns a decision for
every row owed an id - which, on the live Team 18 queue, includes rows
left over from weeks ago. Writing all of those would be the
`TMP-18-0005` mistake in a new place: an URGENT row from 20 November,
never promoted, suddenly given an id and queued for publication by
somebody who only meant to add today's task.

So the caller names the row (`row_number`, as `sheet_writer.WriteResult`
reports it) and every decision for any other row is dropped before a
cell is written. Historical rows stay unreachable by construction, not
by a filter that could be widened later.

A MANUAL_ONLY namespace is refused twice: the planner returns no
writable decision, and `apply_to_sheet` raises when handed the namespace
anyway. Both guards are kept - this module passes `ns` precisely so the
second one is live.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

#: Where the approved issuer lives, relative to a repository root.
HELPER_DIR = "automation"
HELPER_FILE = "issue_task_ids.py"


class NotAvailable(RuntimeError):
    """The approved issuer is not importable in this deployment."""


#: An id was issued and read back from its cell.
ID_ISSUED = "ID_ISSUED"
#: The row already carried an id; nothing was written.
ALREADY_HAS_ID = "ALREADY_HAS_ID"
#: The planner judged this row not owed an id (incomplete, closed, ...).
NOT_OWED = "NOT_OWED"
#: The team types its own ids. No cell is written, ever.
MANUAL_ONLY = "MANUAL_ONLY"
#: What would be issued, with nothing written.
DRY_RUN = "DRY_RUN"
#: The issuer could not be imported here.
NOT_AVAILABLE = "NOT_AVAILABLE"
#: It was attempted and did not complete.
FAILED = "FAILED"


@dataclass(frozen=True)
class Issued:
    """What happened, and the id if there is one."""

    state: str
    temp_ref: str = ""
    reason: str = ""

    @property
    def ok(self) -> bool:
        """Whether a usable id now sits in the row's cell."""
        return self.state in (ID_ISSUED, ALREADY_HAS_ID)

    @property
    def pill(self) -> str:
        return {ID_ISSUED: "pill-ok",
                ALREADY_HAS_ID: "pill-ok",
                DRY_RUN: "pill-info",
                NOT_OWED: "pill-warn",
                MANUAL_ONLY: "pill-muted"}.get(self.state, "pill-bad")


def helper_dir() -> Path | None:
    """The `automation` directory above this package, if there is one."""
    for parent in Path(__file__).resolve().parents:
        if (parent / HELPER_DIR / HELPER_FILE).exists():
            return parent / HELPER_DIR
    return None


def _import_issuer():
    """The approved issuer module, or raise `NotAvailable`."""
    found = helper_dir()
    if found is None:
        raise NotAvailable(
            f"{HELPER_DIR}/{HELPER_FILE} is not in any parent of this "
            f"package, so no Task ID can be issued. Nothing was written.")
    if str(found) not in sys.path:
        sys.path.insert(0, str(found))
    try:
        import issue_task_ids as iti              # noqa: PLC0415
    except Exception as exc:                      # noqa: BLE001
        raise NotAvailable(
            f"{HELPER_FILE} is present at {found} and would not import: "
            f"{type(exc).__name__}") from exc
    return iti


def open_reader(sheet_id: str, *, cred_file: str | None = None):
    """A queue reader for `sheet_id`, or raise `NotAvailable`.

    The one place this package constructs one, so a test substitutes a
    reader instead of replacing `GoogleQueueReader` itself - other
    modules read column names off that class, and swapping the class out
    breaks them for reasons unrelated to the test. Mirrors
    `run_team18_autopublish.open_reader`, deliberately: two ways of
    opening the same tab is how the issuer and the dashboard would drift.

    `sync_queue_to_board` has no module-level database import - psycopg
    is reached only inside the connect path - so importing it here costs
    nothing and reaches no database.
    """
    found = helper_dir()
    if found is None:
        raise NotAvailable(
            f"{HELPER_DIR}/ is not in any parent of this package, so no "
            f"queue tab can be opened.")
    if str(found) not in sys.path:
        sys.path.insert(0, str(found))
    try:
        import sync_queue_to_board as sync        # noqa: PLC0415
    except Exception as exc:                      # noqa: BLE001
        raise NotAvailable(
            f"sync_queue_to_board would not import: "
            f"{type(exc).__name__}") from exc
    if cred_file is None:
        from . import google_client               # noqa: PLC0415
        cred_file = google_client.credential_path()
    try:
        return sync.GoogleQueueReader(sheet_id, cred_file)
    except Exception as exc:                      # noqa: BLE001
        raise NotAvailable(
            f"the queue tab could not be opened: "
            f"{type(exc).__name__}") from exc


def issue_for_row(reader, *, team: str, row_number: object,
                  commit: bool = False, issuer=None) -> Issued:
    """Issue the id owed to row `row_number`, and to nothing else.

    `reader` is a `sync.GoogleQueueReader` already open on the team's
    queue tab. `issuer` is the seam the tests use; left out, the approved
    module is imported.
    """
    try:
        row = int(row_number)
    except (TypeError, ValueError):
        return Issued(
            FAILED, reason=f"no row number to issue against "
                           f"({row_number!r}), so nothing was written.")

    try:
        iti = issuer if issuer is not None else _import_issuer()
    except NotAvailable as exc:
        return Issued(NOT_AVAILABLE, reason=str(exc))

    try:
        ns = iti.namespace(team)
    except Exception as exc:                      # noqa: BLE001
        return Issued(
            FAILED, reason=f"the team's Task ID namespace could not be "
                           f"resolved: {type(exc).__name__}")

    if not ns.issues_automatically:
        # Not a failure. On these queues a human types the id, and this
        # is the first of the two guards that keep it that way.
        return Issued(
            MANUAL_ONLY,
            reason=f"{team} is {ns.issuing}: every Task ID on that queue "
                   f"is typed by a human, so none was written here "
                   f"(CONTRACT.md 1.7).")

    try:
        headers, data, first_row = reader._grid()
        _rows, decisions, _findings = iti.plan(
            headers, data, first_row, team=team)
    except Exception as exc:                      # noqa: BLE001
        return Issued(
            FAILED, reason=f"the queue could not be planned: "
                           f"{type(exc).__name__}")

    # THE line this module exists for: every other row is dropped here,
    # before any cell is written.
    mine = [d for d in decisions
            if getattr(d, "writes", False) and d.row_hint == row]

    if not mine:
        already = _id_in_row(reader, headers, data, first_row, row)
        if already:
            return Issued(
                ALREADY_HAS_ID, temp_ref=already,
                reason=f"row {row} already reads {already!r}, so no id "
                       f"was issued.")
        return Issued(
            NOT_OWED,
            reason=f"the issuer judged row {row} not owed an id, so "
                   f"none was written. A row is owed one once its "
                   f"required fields are complete.")

    wanted = mine[0].temp_ref

    if not commit:
        return Issued(
            DRY_RUN, temp_ref=wanted,
            reason=f"row {row} would be issued {wanted}. Nothing was "
                   f"written.")

    try:
        written = iti.apply_to_sheet(reader, mine, ns=ns)
    except Exception as exc:                      # noqa: BLE001
        return Issued(
            FAILED, reason=f"the id could not be written: "
                           f"{type(exc).__name__}")

    outcomes = [str(w.get("result", "")) for w in written]
    if not any(o == "WRITTEN" for o in outcomes):
        return Issued(
            FAILED, temp_ref=wanted,
            reason=f"the issuer wrote no cell for row {row}: "
                   f"{'; '.join(outcomes) or 'no result reported'}.")

    # Read back, because an id nobody can see is not an id. The publish
    # request is keyed on this value, so a request written against an
    # unconfirmed id would ask the worker to publish a row that does not
    # carry it.
    try:
        headers, data, first_row = reader._grid()
    except Exception as exc:                      # noqa: BLE001
        return Issued(
            FAILED, temp_ref=wanted,
            reason=f"{wanted} was written and could not be read back: "
                   f"{type(exc).__name__}. No publish request was made.")

    seen = _id_in_row(reader, headers, data, first_row, row)
    if seen != wanted:
        return Issued(
            FAILED, temp_ref=wanted,
            reason=f"{wanted} was written to row {row} and the cell now "
                   f"reads {seen!r}. No publish request was made.")

    return Issued(ID_ISSUED, temp_ref=wanted,
                  reason=f"issued {wanted} to row {row} and read it back.")


def _id_in_row(reader, headers, data, first_row, row: int) -> str:
    """Whatever the Task ID cell of `row` holds now, or ''."""
    index = row - first_row
    if index < 0 or index >= len(data):
        return ""
    try:
        column = _task_id_column(reader)
        return str(reader._cell(data[index], headers, column) or "").strip()
    except Exception:                             # noqa: BLE001
        return ""


def _task_id_column(reader) -> str:
    """The reader's own name for the Task ID column.

    Read off the instance, never a module constant, so a reader the tests
    substitute is honoured and the issuer and this seam cannot drift.
    """
    return getattr(reader, "COL_TASK_ID", None) or type(reader).COL_TASK_ID
