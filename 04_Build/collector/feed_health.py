"""
F-10: task-feed health, so a source failure is never read as employee silence.

`staging_ai.mywork_sheet_state` is the upstream monitor for each person's My
Work sheet. It records a read state, the last successful read, and how long a
sheet has been down. Until now nothing in the publishing pipeline read it:
`04_Build/collector/extract.py` selects it, but the snapshot path that
actually feeds the team sheets (`mcp_snapshot_queries.sql` ->
`automation/capture_snapshot.py` -> `mcp_summary` -> `sheet_rows`) never did.
So a person whose sheet could not be read looked exactly like a person who
wrote nothing.

This module turns the monitor rows into one verdict per person:

    OK                   the feed was read successfully and recently
    SOURCE_UNAVAILABLE   the feed could not be read (LOADING, ERROR, DOWN) or
                         its last good read is older than the stale threshold
    SOURCE_UNKNOWN       no monitor row exists for this person at all

Rules that must not be broken, in code rather than in prose:

* A person whose feed is not OK can never be given a green verdict. The
  caller asks `blocks_green()` and must honour it.
* The exact upstream message is preserved verbatim in `detail`, because
  "LOADING 1/3 (retried)" is the evidence that this was a source fault.
* Recovery does not erase history. `observed_at` and `down_since` are carried
  into the snapshot, so a report rebuilt later still shows that the feed was
  unavailable at the moment the report was taken.

Nothing here writes. The query is a SELECT and goes through
`collector.sources.assert_read_only` like every other statement in the tool.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import checkpoints

#: The one configured zone (config/team18_pilot.json), never a
#: second opinion about where this team works.
SL = checkpoints.settings().tz

OK = "OK"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
SOURCE_UNKNOWN = "SOURCE_UNKNOWN"

#: Upstream read_state values that mean the sheet could not be read. The
#: monitor writes LOADING while a sheet renders nothing but its own
#: placeholder, which is exactly the F-10 symptom.
_NOT_READABLE = frozenset({"LOADING", "ERROR", "DOWN", "DENIED", "FAILED"})

#: The query that feeds this module. Kept here, next to the parser, so the
#: two cannot drift; `task_grain_queries.sql` holds the documented copy and a
#: test asserts they match.
FEED_HEALTH_SQL = r"""
SELECT m.staff_id,
       m.read_state,
       m.last_read_status,
       m.last_read_at,
       m.last_ok_at,
       m.down_since,
       m.key_ok
  FROM staging_ai.mywork_sheet_state m
 WHERE m.staff_id = ANY('{<STAFF_IDS>}'::int[])
 ORDER BY m.staff_id
"""


@dataclass(frozen=True)
class FeedHealth:
    """One person's feed verdict at the moment the snapshot was taken."""

    staff_id: int
    state: str
    detail: str
    last_ok_at: str | None = None
    down_since: str | None = None
    observed_at: str | None = None
    stale_minutes: int | None = None

    def blocks_green(self) -> bool:
        """True when no green verdict may be issued for this person."""
        return self.state != OK

    def as_dict(self) -> dict:
        return {
            "staff_id": self.staff_id,
            "state": self.state,
            "detail": self.detail,
            "last_ok_at": self.last_ok_at,
            "down_since": self.down_since,
            "observed_at": self.observed_at,
            "stale_minutes": self.stale_minutes,
        }


def _iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return value.isoformat()


def _parse(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def classify_row(row: dict, *, now: datetime, stale_minutes: int,
                 treat_loading_as_unavailable: bool = True) -> FeedHealth:
    """Turn one `mywork_sheet_state` row into a verdict.

    `row` uses the column names of FEED_HEALTH_SQL. `now` must be timezone
    aware; the caller passes the snapshot's capture time so that rebuilding a
    historical report gives the same answer it gave on the day.
    """
    staff_id = int(row["staff_id"])
    state_in = (row.get("read_state") or "").strip().upper()
    detail = (row.get("last_read_status") or "").strip() or "(no message)"
    last_ok = _parse(row.get("last_ok_at"))
    down_since = _parse(row.get("down_since"))

    stale = None
    if last_ok is not None:
        stale = int((now - last_ok).total_seconds() // 60)

    common = {
        "staff_id": staff_id,
        "last_ok_at": _iso(row.get("last_ok_at")),
        "down_since": _iso(row.get("down_since")),
        "observed_at": _iso(now),
        "stale_minutes": stale,
    }

    if row.get("key_ok") is False:
        return FeedHealth(state=SOURCE_UNAVAILABLE,
                          detail=f"feed key rejected upstream: {detail}",
                          **common)

    unreadable = state_in in _NOT_READABLE
    tolerated_loading = (state_in == "LOADING"
                         and not treat_loading_as_unavailable)
    if tolerated_loading:
        # Explicitly configured to accept a rendering sheet as readable. It
        # then follows the OK path, including the staleness check, rather
        # than falling through to "unrecognised state".
        unreadable = False
        state_in = OK

    if unreadable:
        extra = ""
        if down_since is not None:
            extra = f", down since {_iso(row.get('down_since'))}"
        return FeedHealth(state=SOURCE_UNAVAILABLE,
                          detail=f"{state_in}: {detail}{extra}", **common)

    if state_in != OK:
        return FeedHealth(state=SOURCE_UNKNOWN,
                          detail=f"unrecognised read_state {state_in!r}: "
                                 f"{detail}", **common)

    if last_ok is None:
        return FeedHealth(state=SOURCE_UNKNOWN,
                          detail=f"read_state OK but no successful read is "
                                 f"recorded: {detail}", **common)

    if stale is not None and stale > stale_minutes:
        return FeedHealth(
            state=SOURCE_UNAVAILABLE,
            detail=f"last good read {stale} minutes ago, over the "
                   f"{stale_minutes} minute threshold: {detail}", **common)

    return FeedHealth(state=OK, detail=detail, **common)


def classify_all(rows: list[dict], staff_ids: list[int], *, now: datetime,
                 stale_minutes: int,
                 treat_loading_as_unavailable: bool = True
                 ) -> dict[int, FeedHealth]:
    """Verdicts for every expected person, including those with no row.

    A person the monitor has never seen is SOURCE_UNKNOWN, not OK. Silence
    from the monitor is not evidence of a healthy feed.
    """
    by_staff = {int(r["staff_id"]): r for r in rows}
    out: dict[int, FeedHealth] = {}
    for staff_id in staff_ids:
        row = by_staff.get(staff_id)
        if row is None:
            out[staff_id] = FeedHealth(
                staff_id=staff_id, state=SOURCE_UNKNOWN,
                detail="no row in staging_ai.mywork_sheet_state; the feed "
                       "has never been seen by the monitor",
                observed_at=_iso(now))
            continue
        out[staff_id] = classify_row(
            row, now=now, stale_minutes=stale_minutes,
            treat_loading_as_unavailable=treat_loading_as_unavailable)
    return out


def snapshot_section(health: dict[int, FeedHealth]) -> list[dict]:
    """The `feed_health` block saved into a snapshot file, ordered by staff."""
    return [health[k].as_dict() for k in sorted(health)]


def load_section(section: list[dict] | None) -> dict[int, FeedHealth]:
    """Read a `feed_health` block back out of a snapshot.

    A snapshot taken before this module existed has no block. That is
    SOURCE_UNKNOWN for everyone it is asked about, never OK: an old snapshot
    cannot retrospectively certify that a feed was healthy.
    """
    out: dict[int, FeedHealth] = {}
    for item in section or []:
        out[int(item["staff_id"])] = FeedHealth(
            staff_id=int(item["staff_id"]),
            state=item.get("state", SOURCE_UNKNOWN),
            detail=item.get("detail", ""),
            last_ok_at=item.get("last_ok_at"),
            down_since=item.get("down_since"),
            observed_at=item.get("observed_at"),
            stale_minutes=item.get("stale_minutes"),
        )
    return out


def unknown(staff_id: int) -> FeedHealth:
    """The verdict for a person no snapshot block covers."""
    return FeedHealth(
        staff_id=staff_id, state=SOURCE_UNKNOWN,
        detail="this snapshot carries no feed-health block, so the state of "
               "the feed when it was taken is not known")


@dataclass
class FeedIncident:
    """A source failure worth reporting, kept apart from employee results."""

    staff_id: int
    person: str
    state: str
    detail: str
    down_since: str | None = None
    stale_minutes: int | None = None
    tags: list[str] = field(default_factory=list)


def incidents(health: dict[int, FeedHealth],
              names: dict[int, str]) -> list[FeedIncident]:
    """Every non-OK feed, as incidents for the validation-errors tab."""
    out = []
    for staff_id in sorted(health):
        h = health[staff_id]
        if h.state == OK:
            continue
        out.append(FeedIncident(
            staff_id=staff_id,
            person=names.get(staff_id, f"staff {staff_id}"),
            state=h.state, detail=h.detail, down_since=h.down_since,
            stale_minutes=h.stale_minutes,
            tags=["F-10", "SOURCE_NOT_EMPLOYEE"]))
    return out
