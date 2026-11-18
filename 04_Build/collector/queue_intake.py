"""Every row on the Central Task Queue tab, judged. P1, P3, P7.

Why this exists: an urgent task sat on the live tab for a whole day and no
schedule mentioned it. Not because a check failed - because nothing looked.
`GoogleQueueReader.rows()` begins

    temp_ref = self._cell(row, headers, self.COL_TASK_ID)
    if not temp_ref:
        continue

so a row a lead has just typed, which by design has no Task ID yet, is
invisible to both queue passes. It is skipped before any rule can refuse
it, and a skip nobody prints is indistinguishable from a tab with nothing
on it.

This module takes the **whole** tab - id or no id, complete or not - and
gives every content row a state and, where one is owed, an action. It is
pure: no sheet, no database, no credential, no clock. The runner does the
reading and the writing; this decides.

Three defects it is built to make impossible:

* **A new row is silently skipped** (P1, P7). A row with content and no
  Task ID is `NEEDS_TASK_ID`, which is an action, not a filter.
* **A blank Sync Status is read as PENDING_SYNC** (P3). `rows()` coerces
  it: `"sync_status": sync_status or ti.PENDING_SYNC`. So an untouched row
  presented itself to the publisher as ready. Here a blank Sync Status is
  blank, and only a row whose required fields are *all* present earns
  `PENDING_SYNC` - which is also why nothing promotes a row this module
  calls `INCOMPLETE`.
* **A row is marked ready while still incomplete** (P3). That is
  `wrongly_pending`, reported on its own, because the sheet asserting
  PENDING_SYNC does not make a task publishable.

Completeness is `collector.queue_validation` - the same list of required
fields the sheet formula is built from, checked here in Python so a
schedule never has to trust a cell formula it did not write.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import queue_reconcile as qr
from . import queue_validation as qv
from . import task_identity as ti

#: Queue statuses that close a row: nothing is owed on it any more. Taken
#: from the reconciliation rather than restated, so the morning pass and
#: this module cannot come to disagree about what "closed" means.
CLOSED_STATUSES = qr.CLOSED_STATUSES

# --- states -----------------------------------------------------------------
BLANK = "BLANK"                       #: no required field filled; not a row
CLOSED = "CLOSED"                     #: the queue row is finished
NEEDS_TASK_ID = "NEEDS_TASK_ID"       #: content, no Task ID -> issue one
INCOMPLETE = "INCOMPLETE"             #: required fields missing
READY_FOR_SYNC = "READY_FOR_SYNC"     #: complete, Sync Status blank
AWAITING_APPROVAL = "AWAITING_APPROVAL"   #: ready, publisher not approved
PENDING_SYNC = "PENDING_SYNC"         #: ready and approved; 17:45 will send
SYNCED = "SYNCED"                     #: already submitted
SYNC_FAILED = "SYNC_FAILED"           #: submission failed; needs a human
SUPERSEDED = "SUPERSEDED"             #: replaced by another row
BAD_SYNC_STATUS = "BAD_SYNC_STATUS"   #: a value the vocabulary has no word for

#: States that must be reported loudly: something or somebody is owed an
#: action. Everything else is either finished or already in flight.
NEEDS_ATTENTION = (NEEDS_TASK_ID, INCOMPLETE, READY_FOR_SYNC,
                   AWAITING_APPROVAL, SYNC_FAILED, BAD_SYNC_STATUS)

# --- actions ----------------------------------------------------------------
ISSUE_TASK_ID = "ISSUE_TASK_ID"
SET_PENDING_SYNC = "SET_PENDING_SYNC"


@dataclass
class Finding:
    """One queue row, judged."""

    row_hint: int
    temp_ref: str
    assignee: str
    state: str
    reason: str
    missing: list[str] = field(default_factory=list)
    action: str | None = None
    wrongly_pending: bool = False
    priority: str = ""
    sync_status: str = ""

    @property
    def needs_attention(self) -> bool:
        return self.state in NEEDS_ATTENTION or self.wrongly_pending

    def as_row(self) -> dict:
        return {
            "Row": self.row_hint,
            "Task ID": self.temp_ref or "(none)",
            "Employee": self.assignee or "(nobody)",
            "State": self.state,
            "Action": self.action or "-",
            "Missing": ", ".join(self.missing),
            "Reason": self.reason,
        }


def classify(cells: dict, *, row_hint: int, publisher_allowed: bool | None,
             publisher_reason: str = "") -> Finding:
    """Judge one row.

    `cells` maps sheet header -> cell value, exactly as read. `cells` is
    never mutated and nothing is inferred from a blank: a blank Sync Status
    means nobody has set one, not that the row is ready.

    `publisher_allowed` is None when the question was not asked (no roster
    to resolve the publisher against), which is reported as unapproved -
    an unknown answer is never read as "approved".
    """
    def val(header: str) -> str:
        return str(cells.get(header, "") or "").strip()

    temp_ref = val("Task ID")
    assignee = val("Assigned To")
    priority = val("Priority")
    sync_status = val("Sync Status")
    queue_status = val("Current Status").upper()
    missing = qv.missing_labels(cells)

    def found(state, reason, action=None, wrongly_pending=False):
        return Finding(row_hint=row_hint, temp_ref=temp_ref,
                       assignee=assignee, state=state, reason=reason,
                       missing=list(missing), action=action,
                       wrongly_pending=wrongly_pending, priority=priority,
                       sync_status=sync_status)

    if not qv.has_content(cells) and not temp_ref:
        return found(BLANK, "no required field is filled; not a task row")

    if queue_status in CLOSED_STATUSES:
        return found(CLOSED, f"the row reads {queue_status}")

    if sync_status and sync_status not in ti.SYNC_STATES:
        return found(
            BAD_SYNC_STATUS,
            f"Sync Status reads {sync_status!r}, which is not one of "
            f"{', '.join(ti.SYNC_STATES)}. Nothing can act on it.")

    if sync_status == ti.SUPERSEDED:
        return found(SUPERSEDED, "the row has been superseded")

    # A row marked ready while required fields are missing is reported on
    # its own: the sheet saying PENDING_SYNC does not make a task
    # publishable, and silently demoting a lead's own entry would hide it.
    wrongly_pending = bool(missing) and sync_status == ti.PENDING_SYNC

    if not temp_ref:
        return found(
            NEEDS_TASK_ID,
            "a task was typed in with no Task ID, so nothing could tie a "
            "submission back to it and both queue passes skipped the row",
            action=ISSUE_TASK_ID, wrongly_pending=wrongly_pending)

    if not ti.is_temp_ref(temp_ref):
        return found(
            NEEDS_TASK_ID,
            f"{temp_ref!r} is not a usable Task ID, so no submission could "
            f"be tied back to this row",
            wrongly_pending=wrongly_pending)

    if sync_status == ti.SYNCED:
        return found(SYNCED, "already submitted")

    if sync_status == ti.SYNC_FAILED:
        return found(SYNC_FAILED,
                     "the last submission failed; a human has to decide "
                     "whether to retry it")

    if missing:
        return found(
            INCOMPLETE,
            f"{len(missing)} required field(s) empty: "
            f"{', '.join(missing)}. The task cannot be published and the "
            f"lead who entered it has to fill them in.",
            wrongly_pending=wrongly_pending)

    if not sync_status:
        return found(
            READY_FOR_SYNC,
            "every required field is present and Sync Status is blank, so "
            "the row is ready to enter PENDING_SYNC",
            action=SET_PENDING_SYNC)

    # PENDING_SYNC and complete: the only remaining question is whether
    # anyone may publish it.
    if not publisher_allowed:
        return found(
            AWAITING_APPROVAL,
            publisher_reason or "no approved publisher, so nothing may be "
                                "submitted for this row")
    return found(PENDING_SYNC,
                 "validated and approved; the 17:45 pass will submit it")


@dataclass
class IntakeReport:
    findings: list[Finding]

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            if f.state == BLANK:
                continue
            out[f.state] = out.get(f.state, 0) + 1
        return out

    def rows(self) -> list[Finding]:
        """Every content row - blanks are not rows."""
        return [f for f in self.findings if f.state != BLANK]

    def needing(self, action: str) -> list[Finding]:
        return [f for f in self.findings if f.action == action]

    def attention(self) -> list[Finding]:
        return [f for f in self.rows() if f.needs_attention]

    def wrongly_pending(self) -> list[Finding]:
        return [f for f in self.rows() if f.wrongly_pending]

    @property
    def clean(self) -> bool:
        """True when no row is owed an action by anybody."""
        return not self.attention()


def review(rows: list[dict], *, publisher_allowed=None) -> IntakeReport:
    """Judge the whole tab.

    `rows` is one dict per sheet row: `row_hint` plus `cells`.
    `publisher_allowed` is called with the row's publisher label and
    returns (allowed, reason); omitted, every publisher is unapproved,
    which is the safe answer when nobody has been asked.
    """
    findings = []
    for row in rows:
        cells = row.get("cells") or {}
        label = str(cells.get("Publisher", "") or "").strip()
        if publisher_allowed is None:
            allowed, reason = False, ("publisher approval was not checked, "
                                      "so it counts as unapproved")
        else:
            allowed, reason = publisher_allowed(label)
        findings.append(classify(cells, row_hint=int(row["row_hint"]),
                                 publisher_allowed=allowed,
                                 publisher_reason=reason))
    return IntakeReport(findings)
