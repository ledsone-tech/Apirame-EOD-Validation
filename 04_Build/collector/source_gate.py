"""What may be written when a required source could not be read.

The incident this exists for: on 2026-11-18 at 15:00:02 the task database
refused the checkpoint's credential. The run caught that, recorded
``db=UNAVAILABLE``, and then carried on with ``posts_today = []``. An empty
list is indistinguishable from "nobody was assigned anything today", so
`Today's Assignments` was rewritten from it - and `write_block` clears the
whole grid before writing, so the six assignments the 09:00 run had verified
were destroyed. The tab's own work date still read 2026-11-18, so the
archive step saw nothing to archive and kept no copy. The 15:00 tab then
reported zero tasks for all five people, and the run exited ``OK`` with
rc=0, because "OK" only ever meant "Google accepted what we sent".

Three separate faults, and this module answers all three:

* **An unread source has no rows, and no rows is not zero rows.** A source
  is `COLLECTED` or it is not; `DB_UNAVAILABLE` and `COLLECTION_FAILED` are
  not quantities and cannot be averaged, summed or written into a cell.
* **A block whose source was not collected must not be written at all.**
  Not written empty, not written with a warning row: not written. The last
  verified reading stays on the tab, and the note row says why it is the
  last one. `may_write` is that rule, and it is keyed by tab so the
  decision cannot be made differently in two places.
* **The run's status must carry the source state.** A checkpoint that could
  not read its source did not succeed, whatever Google said.

The project already answers this correctly everywhere a person is
concerned: an unreadable My Work feed yields one `SOURCE_UNAVAILABLE` row
per person (`live_team18.employee_updates`), and absent assignment counts
read `NOT_VERIFIABLE`, never 0 (`assignment_facts.unknown`). The task
database was the one source with no way to say "not known". It has one now.

Nothing here touches Google, the database or the clock.
"""

from __future__ import annotations

from dataclasses import dataclass

#: The source was read. Its rows may be written, even if there are none of
#: them: zero rows from a source that answered is a measurement.
COLLECTED = "COLLECTED"
#: The connection was refused, timed out or was never opened.
DB_UNAVAILABLE = "DB_UNAVAILABLE"
#: The connection opened and a query then failed, so the row set is partial
#: or absent. Treated exactly as unavailable: a partial answer to "what was
#: assigned today" is not an answer.
COLLECTION_FAILED = "COLLECTION_FAILED"
#: The source was deliberately not consulted (a dry run of a path that does
#: not need it). Also not a measurement.
NOT_CONSULTED = "NOT_CONSULTED"

#: Every state in which the task database's rows are unknown.
UNUSABLE = (DB_UNAVAILABLE, COLLECTION_FAILED, NOT_CONSULTED)


@dataclass(frozen=True)
class SourceState:
    """Whether a required source answered, and what to say if it did not."""

    state: str
    detail: str = ""

    @property
    def usable(self) -> bool:
        """True only when the rows in hand came from a source that answered."""
        return self.state == COLLECTED

    def notice(self, *, tab: str, label: str, stamp: str) -> str:
        """The line written into the note row of a tab that was preserved.

        It names the state, the checkpoint that could not be taken and the
        moment it was attempted, and it says plainly that the rows below are
        older than this run. A reader who sees only this cell must not be
        able to mistake the tab for a current reading.
        """
        return (f"{self.state} at {stamp}: the {label} reading of "
                f"{tab!r} could not be taken, so this tab was NOT updated "
                f"and NOT cleared. The rows below are the last verified "
                f"reading - row 1 says when it was taken. No count here is "
                f"a {label} figure. Cause: {self.detail or self.state}.")


def task_source_state(db_status: str | None, db_blocker: str | None = None,
                      *, query_error: str | None = None) -> SourceState:
    """Read the database handle's own account of itself into one state.

    `query_error` wins: a connection that opened and then failed mid-read
    has given us a partial row set, which is the more dangerous case,
    because it looks like a complete one.
    """
    if query_error:
        return SourceState(COLLECTION_FAILED, query_error)
    if db_status == "CONNECTED":
        return SourceState(COLLECTED, "the task database answered")
    if db_status in (None, "NOT_CONNECTED", "NOT_CONSULTED", "CLOSED"):
        return SourceState(NOT_CONSULTED,
                           db_blocker or "the task database was not consulted")
    return SourceState(DB_UNAVAILABLE, db_blocker or str(db_status))


def may_write(tab: str, source: SourceState, *,
              db_derived: tuple[str, ...] | frozenset[str]) -> bool:
    """May this tab's block be written from the rows in hand?

    A tab not derived from the source is unaffected: the employees' own
    sheets were read successfully and their rows are as true as ever.
    """
    if tab not in db_derived:
        return True
    return source.usable


def is_transient(message: str | None) -> bool:
    """Is this connection failure worth trying again in a few seconds?

    A rejected password, a missing `pg_hba.conf` entry and a missing role
    will be rejected identically five seconds later; retrying them only
    delays the run's own report of the problem, and a checkpoint has a
    cutoff to meet. A refused socket, a timeout or a server still starting
    up are worth a second look.

    Unrecognised failures are retried: the cost of one extra attempt is a
    few seconds, and the cost of not retrying a transient fault is a tab
    that does not get written.
    """
    text = (message or "").lower()
    permanent = (
        "password authentication failed",
        "no pg_hba.conf entry",
        "does not exist",
        "role ",
        "permission denied",
        "ssl is required",
        "too many connections for role",
    )
    return not any(p in text for p in permanent)
