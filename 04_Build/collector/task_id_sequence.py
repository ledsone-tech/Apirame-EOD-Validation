"""The authoritative per-team Task ID high-water store.

Why this exists
---------------
`task_identity.plan_id_issue` takes the next id from **the highest
sequence already on the tab**. That is correct for a middle row - deleting
it retires its id - and **wrong for the highest row**, which was measured
on 2026-11-30:

    existing TMP-19-0001, TMP-19-0002  -> issues TMP-19-0003   correct
    existing TMP-19-0001               -> issues TMP-19-0002   REUSED

So a tab is not an allocator. It is a *view*, and a view that loses a row
loses the fact that the number was ever used. This module is the fact that
survives the row: a per-team high-water mark that **only ever increases**.

What it guarantees
------------------
1. **Never reused.** `high_water` is monotonic. A number handed out is
   never handed out again, whatever happens to the sheet afterwards -
   deletion, sorting, a restored backup.
2. **Never duplicated across concurrent callers.** Allocation happens
   under an exclusive lock, so two issuer runs cannot both read N and
   both return N+1.
3. **A manual id advances the mark.** `observe()` raises the high-water
   to a human-typed id, so a later automatic id cannot collide with it.
   This is what makes manual and automatic ids one sequence rather than
   two that eventually meet.
4. **Seeded from reality, never from zero.** `reserve`/`observe` refuse to
   run until the team has been seeded with the maximum id that already
   exists in the sheet AND the database, so a fresh store on an
   established team cannot reissue history.

What it deliberately does NOT do
--------------------------------
* **It is not in PostgreSQL.** CLAUDE.md: read-only against every
  database, every query through `sources.assert_read_only`. A sequence
  table would be a write to a source system, which needs a migration and
  an approval neither of which exists. The store is therefore a local
  file, and `seed()` reads the database only to learn what is already
  there.
* **It does not decide policy.** Whether a team issues automatically at
  all is `task_id_namespace`, from that team's own configuration. This
  module allocates when asked and is silent otherwise.
* **It is not used by Team 18.** Team 18's behaviour must not change
  (P1/Phase 2.B.10), so `plan_id_issue` keeps its existing path there.
  Only teams listed in `STORE_TEAMS` consult this.

Where it lives
--------------
    ~/.eod_secrets/task_id_highwater.json     (override: EOD_TASK_ID_STORE)

Outside the repository: CLAUDE.md forbids committing ids, and this file
is a list of them.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

#: Teams whose ids come from this store. Team 18 is ABSENT on purpose:
#: its issuing behaviour is proven in production and must not change.
STORE_TEAMS = ("team19", "team22", "team23")

STORE_ENV = "EOD_TASK_ID_STORE"
DEFAULT_STORE = Path.home() / ".eod_secrets" / "task_id_highwater.json"

#: How long to wait for the lock before giving up, and when to call a
#: lock file abandoned. A reservation is a few milliseconds of work, so a
#: lock older than this is a crashed process, not a slow one.
LOCK_TIMEOUT_SECONDS = 20.0
LOCK_STALE_SECONDS = 120.0
_LOCK_POLL = 0.05

#: Sequence width. `TMP-19-0001`, four digits, as the approved namespaces
#: spell it. A sequence that outgrows four digits keeps its own width
#: rather than being truncated - 10000 is still a usable reference.
WIDTH = 4


class TaskIdSequenceError(RuntimeError):
    """Raised rather than returning an id that might not be unique."""


@dataclass(frozen=True)
class Reservation:
    """What a caller got, and the state it came from."""

    team: str
    refs: tuple[str, ...]
    high_water_before: int
    high_water_after: int


def store_path(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get(STORE_ENV)
    return Path(raw).expanduser() if raw else DEFAULT_STORE


# ---------------------------------------------------------------------------
# Locking
# ---------------------------------------------------------------------------

class _Lock:
    """An exclusive lock on the store, built on O_CREAT|O_EXCL.

    Why not `msvcrt.locking` or `fcntl.flock`: the two platforms need
    different calls and the failure modes differ. An exclusive-create
    lock file behaves identically everywhere, and the one thing it needs -
    that two processes cannot both create the same path - is guaranteed by
    the OS on both.

    A lock file older than `LOCK_STALE_SECONDS` is broken deliberately and
    loudly. The alternative is a crashed issuer wedging every later run,
    and the window is far longer than a reservation takes.
    """

    def __init__(self, target: Path):
        self.path = target.with_suffix(target.suffix + ".lock")
        self._fd: int | None = None

    def __enter__(self) -> "_Lock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                self._fd = os.open(
                    self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self._fd, f"{os.getpid()}\n".encode())
                return self
            except FileExistsError:
                if self._break_if_stale():
                    continue
                if time.monotonic() >= deadline:
                    raise TaskIdSequenceError(
                        f"could not take the Task ID lock at {self.path} "
                        f"within {LOCK_TIMEOUT_SECONDS}s. Another issuer "
                        f"run is holding it. Nothing was allocated, so "
                        f"retrying is safe.")
                time.sleep(_LOCK_POLL)

    def _break_if_stale(self) -> bool:
        try:
            age = time.time() - self.path.stat().st_mtime
        except FileNotFoundError:
            return True                 # it just went away; try again
        if age <= LOCK_STALE_SECONDS:
            return False
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        return True

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------

def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, data: dict) -> None:
    """Write via a temporary file and replace, so a crash mid-write cannot
    leave a truncated store - which would read as a LOWER high-water mark
    and reissue ids."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_team(team: str) -> None:
    if team not in STORE_TEAMS:
        raise TaskIdSequenceError(
            f"{team!r} does not use this store. Teams that do: "
            f"{list(STORE_TEAMS)}. Team 18 keeps its existing issuing "
            f"behaviour on purpose and must not be added here without a "
            f"decision recorded in CONTRACT.md.")


def sequence_of(ref: str, prefix: str) -> int | None:
    """The numeric tail of `TMP-19-0007`, or None if it is not ours."""
    text = str(ref or "").strip().upper()
    want = prefix.upper()
    if not text.startswith(want):
        return None
    tail = text[len(want):]
    return int(tail) if tail.isdigit() else None


def format_ref(prefix: str, seq: int) -> str:
    return f"{prefix}{seq:0{WIDTH}d}"


def state(team: str, *, path: str | Path | None = None) -> dict:
    """This team's stored state, or an empty record. Read-only."""
    _check_team(team)
    return _load(store_path(path)).get(team, {})


def is_seeded(team: str, *, path: str | Path | None = None) -> bool:
    return bool(state(team, path=path).get("seeded_at"))


def seed(team: str, *, sheet_max: int, db_max: int,
         evidence: str, path: str | Path | None = None,
         force: bool = False) -> int:
    """Record what already exists, once, before any id is allocated.

    `sheet_max` and `db_max` are the highest sequences found in the team's
    Central Task Queue and in `staging_ai.person_board_post`. The mark
    becomes the greater of the two: a number that exists in either place
    has been used, and the database is the one that remembers a row the
    sheet has lost.

    Seeding is refused a second time unless `force`, because re-seeding
    from a sheet that has since been cleared would LOWER the mark, which
    is the one thing this store exists to prevent.
    """
    _check_team(team)
    target = store_path(path)
    with _Lock(target):
        data = _load(target)
        current = data.get(team, {})
        if current.get("seeded_at") and not force:
            raise TaskIdSequenceError(
                f"{team} is already seeded (high_water="
                f"{current.get('high_water')}, seeded "
                f"{current.get('seeded_at')}). Re-seeding could LOWER the "
                f"mark and reissue a used id. Pass force=True only with a "
                f"recorded reason.")
        mark = max(int(sheet_max), int(db_max), 0)
        if current.get("high_water") is not None:
            mark = max(mark, int(current["high_water"]))
        data[team] = {
            "high_water": mark,
            "seeded_at": _now(),
            "seeded_from": {"sheet_max": int(sheet_max),
                            "db_max": int(db_max),
                            "evidence": evidence},
            "issued": current.get("issued", []),
        }
        _save(target, data)
        return mark


def observe(team: str, refs: list[str], *, prefix: str,
            path: str | Path | None = None) -> int:
    """Raise the mark to cover manually typed ids. Returns the new mark.

    Phase 2.A.8. A lead who types `TMP-19-0010` has used 0010, and the
    next automatic id must be 0011 - not 0002, which would collide the
    moment the sequence caught up. Observing is idempotent and never
    lowers the mark.

    A ref belonging to another team is ignored here, not reported: that
    judgement is `plan_id_issue`'s `FOREIGN_TEAM_REF`, and this function
    must not quietly let another team's number move this team's sequence.
    """
    _check_team(team)
    target = store_path(path)
    with _Lock(target):
        data = _load(target)
        rec = data.get(team)
        if not rec or not rec.get("seeded_at"):
            raise TaskIdSequenceError(
                f"{team} is not seeded. Run the seeding step first so the "
                f"mark starts from what already exists, never from zero.")
        mark = int(rec["high_water"])
        highest = mark
        for ref in refs:
            seq = sequence_of(ref, prefix)
            if seq is not None and seq > highest:
                highest = seq
        if highest > mark:
            rec["high_water"] = highest
            rec.setdefault("issued", []).append(
                {"at": _now(), "reason": "OBSERVED_MANUAL",
                 "from": mark, "to": highest})
            data[team] = rec
            _save(target, data)
        return highest


def reserve(team: str, count: int, *, prefix: str, actor: str,
            path: str | Path | None = None) -> Reservation:
    """Allocate `count` ids under an exclusive lock. They are now used.

    The allocation is durable BEFORE the caller writes anything, so a
    crash between reserving and writing the cell loses the id rather than
    reusing it. An id that is never written is a gap, and a gap is
    correct: it means that number was handed out once.
    """
    _check_team(team)
    if count <= 0:
        raise TaskIdSequenceError(f"count must be positive, got {count}")
    target = store_path(path)
    with _Lock(target):
        data = _load(target)
        rec = data.get(team)
        if not rec or not rec.get("seeded_at"):
            raise TaskIdSequenceError(
                f"{team} is not seeded. Refusing to allocate: a mark that "
                f"started at zero would reissue every existing id.")
        before = int(rec["high_water"])
        after = before + count
        refs = tuple(format_ref(prefix, n)
                     for n in range(before + 1, after + 1))
        rec["high_water"] = after
        rec.setdefault("issued", []).append(
            {"at": _now(), "reason": "RESERVED", "actor": actor,
             "from": before, "to": after, "refs": list(refs)})
        data[team] = rec
        _save(target, data)
    return Reservation(team=team, refs=refs,
                       high_water_before=before, high_water_after=after)
