"""
The delivery worker: poll the Central Task Queue, submit, verify, log.

    python automation/delivery_worker.py --status
    python automation/delivery_worker.py --once            # dry run
    python automation/delivery_worker.py --once --fixture  # fake everything
    python automation/delivery_worker.py --once --live     # needs approval

What one pass does:

  1. take the single-instance lock, or exit quietly if another pass holds it;
  2. read PENDING_SYNC rows from the queue;
  3. hand them to `sync_queue_to_board.sync_all`, which pre-flights against
     the Prime gate, submits through `fn_task_submit`, confirms the saved
     row is open and correctly routed, writes the BP reference back, and
     checks the employee's own sheet;
  4. append one audit line per task, and one per pass, to a JSONL log;
  5. release the lock.

Configuration lives **outside** the repository, at
``~/.eod_secrets/team18_delivery.json`` (override: ``TEAM18_DELIVERY_CONFIG``):

    {
      "spreadsheet_id": "<the Central Task Queue spreadsheet>",
      "dsn": "<task database connection string>",
      "approved_by": null,
      "approved_at": null,
      "enabled": false,
      "poll_seconds": 900,
      "max_attempts": 3
    }

Three independent switches must all be set before anything is written:
``enabled`` true, ``approved_by`` naming whoever authorised production
writes, and the ``--live`` flag on the command line. Any one of them absent
and the pass is a dry run. That is deliberate: a single stray flag, config
file or environment variable should never be enough to start writing to
production and posting tasks to real people.

Idempotency and recovery. The queue's own Sync Status column is the state:
a row is picked up only while it reads PENDING_SYNC, and the worker writes
SYNCED or SYNC_FAILED the moment it learns the outcome. So a crash between
submitting and writing back leaves the row PENDING_SYNC and it is retried -
which is the safe direction, because `fn_task_submit` would then create a
second task. To make that visible rather than silent, every submission
carries ``source_ref = TEAM18-QUEUE-<TMP id>``, so a duplicate can always
be found afterwards with one query. `--status` reports rows stuck in
SYNC_FAILED, which need a human.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync              # noqa: E402
from collector import task_delivery as td       # noqa: E402
from collector import task_identity as ti       # noqa: E402
from collector import task_queue as tq          # noqa: E402

CONFIG_ENV = "TEAM18_DELIVERY_CONFIG"
SECRETS_DIR = Path.home() / ".eod_secrets"
DEFAULT_CONFIG = SECRETS_DIR / "team18_delivery.json"

#: Kept beside the config, outside the repository.
DEFAULT_LOCK = SECRETS_DIR / "team18_delivery.lock"
DEFAULT_AUDIT = SECRETS_DIR / "team18_delivery_audit.jsonl"

#: Environment overrides for the two paths above.
#:
#: These exist because the audit log is the evidence trail, and anything
#: that writes to it without being a real pass corrupts that evidence. A
#: test calling `main()` got the production path by default and wrote real
#: timestamps into it - including, from a frozen-clock test, a line saying
#: a Tuesday was "not a working day". `06_QA/conftest.py` now points both
#: paths at a temporary directory for the whole test session, so no test
#: can reach the real files whatever it calls.
AUDIT_ENV = "TEAM18_DELIVERY_AUDIT"
LOCK_ENV = "TEAM18_DELIVERY_LOCK"


def audit_path(explicit: str | Path | None = None) -> Path:
    return Path(explicit or os.environ.get(AUDIT_ENV) or DEFAULT_AUDIT)


def lock_path(explicit: str | Path | None = None) -> Path:
    return Path(explicit or os.environ.get(LOCK_ENV) or DEFAULT_LOCK)

#: A lock older than this is treated as abandoned by a crashed pass.
LOCK_STALE_SECONDS = 1800


class WorkerBlocked(RuntimeError):
    """The pass cannot run. The message is safe to show."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WorkerConfig:
    spreadsheet_id: str | None = None
    dsn: str | None = None
    approved_by: str | None = None
    approved_at: str | None = None
    enabled: bool = False
    poll_seconds: int = 900
    max_attempts: int = 3
    source: str = "(defaults)"
    #: Which team's publisher approvals `blockers()` should check, and
    #: which overlay goes with them. None means Team 18, so every
    #: existing caller keeps its meaning.
    #:
    #: It was not a field, and `blockers()` called
    #: `tq.load_pilot_config()` with no path - so a Digital Marketing
    #: worker was asking whether TEAM 18 had an approved publisher, and
    #: the message it printed named `config/team18_pilot.json`. The same
    #: cross-team leak as the one in `print_status`, in the other place
    #: an operator looks before publishing.
    pilot_path: str | None = None
    overlay_path: str | None = None
    #: Which team's My Work sheet registry maps a staff id to a sheet.
    #: None means Team 18, like the two fields above.
    #:
    #: The SAME cross-team leak, in the place where it would have been
    #: most expensive. `_MyWorkSheets` read `team18_mywork_sources.json`
    #: whatever team it was serving, so a DM employee was looked up in
    #: Team 18's registry: every one of the sixteen is absent from it, so
    #: `source_for` returned None and the post-publish refresh could only
    #: ever report "not in this team's My Work registry". It fails closed
    #: - nothing is written to a sheet it cannot identify - but it made
    #: immediate delivery silently impossible for DM.
    sources_path: str | None = None

    @property
    def writes_permitted(self) -> bool:
        """Config-side permission only. `--live` is still required."""
        return bool(self.enabled and self.approved_by)

    def pilot(self) -> "tq.PilotConfig":
        """This worker's OWN roster and publisher approvals.

        One method, so the three places that need the pilot config cannot
        disagree about which team's file to read. `run_pass` used
        `tq.load_pilot_config()` with no path and handed the result to
        `sync_all`, so a Digital Marketing submission was authorised
        against **Team 18's** publishers: staff 24 is not among them, and
        the refusal read "staff 24 is not one of the three permitted
        publishers" - the fall-through message, counting Team 18's three.

        `pilot_path` is None for Team 18, so its lookup is unchanged.
        """
        return tq.load_pilot_config(
            path=Path(self.pilot_path) if self.pilot_path else None,
            overlay=(Path(self.overlay_path) if self.overlay_path
                     else None))

    def mywork_sources_file(self) -> Path | None:
        """This team's My Work sheet registry, or None for Team 18.

        Derived from `pilot_path` rather than stored, so it cannot
        disagree with `pilot()` about which team is running. An
        unrecognised path returns None, which keeps the Team 18 default -
        the restrictive direction, since a wrong registry means a missing
        sheet and a refused submission, never a submission to the wrong
        person.
        """
        if not self.pilot_path:
            return None
        from collector import team_profile as _tp
        wanted = Path(self.pilot_path)
        for prof in _tp.load_profiles().values():
            if prof.config_file == wanted and prof.key != _tp.DEFAULT_TEAM_KEY:
                return prof.sources_file
        return None

    def blockers(self) -> list[str]:
        out = []
        if not self.spreadsheet_id:
            out.append("spreadsheet_id is not configured")
        if not self.dsn:
            out.append("dsn (task database) is not configured")
        if not self.approved_by:
            out.append("approved_by is empty: nobody has authorised "
                       "production writes through fn_task_submit")
        if not self.enabled:
            out.append("enabled is false")
        cred = os.environ.get("EOD_GSHEETS_CRED_FILE")
        if not cred:
            out.append("EOD_GSHEETS_CRED_FILE is not set, so the queue "
                       "cannot be read")
        pilot_path = Path(self.pilot_path) if self.pilot_path else None
        pilot = self.pilot()
        if not tq.authorised_publishers(pilot):
            named = pilot_path.name if pilot_path else "team18_pilot.json"
            out.append(f"no publisher is approved in config/{named}")
        return out


def config_path(explicit: str | Path | None = None) -> Path:
    return Path(explicit or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG)


def load_config(explicit: str | Path | None = None, *,
                pilot_path: str | None = None,
                overlay_path: str | None = None,
                sources_path: str | None = None) -> WorkerConfig:
    """The delivery config, plus which team's approvals go with it.

    `pilot_path`, `overlay_path` and `sources_path` are passed in rather
    than set on the result afterwards, so the object is never half-built
    - and so a caller holding a stub config (as the tests do) is
    unaffected.
    """
    extra = {"pilot_path": pilot_path, "overlay_path": overlay_path,
             "sources_path": sources_path}
    p = config_path(explicit)
    if not p.exists():
        return WorkerConfig(source=f"{p} (absent)", **extra)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkerBlocked(f"the config at {p.name} could not be read: "
                            f"{exc}") from exc
    known = {f for f in WorkerConfig.__dataclass_fields__
             if f not in ("source", "pilot_path", "overlay_path",
                          "sources_path")}
    return WorkerConfig(**{k: v for k, v in d.items() if k in known},
                        source=str(p), **extra)


# ---------------------------------------------------------------------------
# Single-instance lock
# ---------------------------------------------------------------------------

class SingleInstanceLock:
    """A lock file holding the owning pid and when it was taken.

    Not reentrant and not a substitute for an OS mutex, but enough to stop
    two scheduled passes overlapping. A lock left behind by a crashed pass
    is reclaimed after LOCK_STALE_SECONDS rather than blocking for ever.
    """

    def __init__(self, path: Path | None = None,
                 stale_seconds: int = LOCK_STALE_SECONDS, now=None):
        self.path = lock_path(path)
        self.stale_seconds = stale_seconds
        self._now = now or time.time
        self.held = False
        self.reclaimed_from = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            age = None
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                age = self._now() - float(d.get("taken_at", 0))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                age = self.stale_seconds + 1      # unreadable: reclaim it
                d = {}
            if age is not None and age <= self.stale_seconds:
                return False
            self.reclaimed_from = d.get("pid")
        self.path.write_text(json.dumps(
            {"pid": os.getpid(), "taken_at": self._now()}), encoding="utf-8")
        self.held = True
        return True

    def release(self) -> None:
        if self.held and self.path.exists():
            try:
                self.path.unlink()
            except OSError:
                pass
        self.held = False

    def __enter__(self):
        if not self.acquire():
            raise WorkerBlocked(
                f"another pass holds {self.path.name}; this one will exit "
                f"without doing anything")
        return self

    def __exit__(self, *exc):
        self.release()
        return False


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

class AuditLog:
    """Append-only JSONL. One line per task and one per pass."""

    def __init__(self, path: Path | None = None):
        self.path = audit_path(path)
        self.lines: list[dict] = []

    def write(self, record: dict) -> dict:
        record = {"at": datetime.now(SL).isoformat(timespec="seconds"),
                  **record}
        self.lines.append(record)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
        except Exception:                                   # noqa: BLE001
            # A log that cannot be written must never stop a delivery, and
            # the reasons are not all OSError: a bad path raises
            # ValueError, an unserialisable value TypeError. The record
            # stays in memory either way, so the pass can still report it.
            pass
        return record


# ---------------------------------------------------------------------------
# One pass
# ---------------------------------------------------------------------------

@dataclass
class PassResult:
    started_at: str
    finished_at: str | None = None
    dry_run: bool = True
    rows_seen: int = 0
    results: list = field(default_factory=list)
    error: str | None = None
    skipped: str | None = None

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.state] = out.get(r.state, 0) + 1
        return out

    @property
    def delivered(self) -> list[str]:
        return [r.bp_ref for r in self.results
                if r.state == td.SHEET_VISIBLE and r.bp_ref]


def run_pass(*, cfg: WorkerConfig, queue, board, sheets, live: bool,
             audit: AuditLog, lock=None, now=None,
             max_attempts: int = 3) -> PassResult:
    """One polling pass. Writes only when `live` and the config agree."""
    now = now or datetime.now(SL)
    res = PassResult(started_at=now.isoformat(timespec="seconds"),
                     dry_run=not live)

    lock = lock or SingleInstanceLock()
    if not lock.acquire():
        res.skipped = "another pass holds the lock"
        res.finished_at = res.started_at
        audit.write({"event": "pass_skipped", "reason": res.skipped})
        return res
    if lock.reclaimed_from is not None:
        audit.write({"event": "lock_reclaimed",
                     "from_pid": lock.reclaimed_from,
                     "note": "a previous pass left the lock behind"})

    try:
        rows = _read_with_backoff(queue, audit=audit,
                                  max_attempts=max_attempts)
        res.rows_seen = len(rows)
        audit.write({"event": "queue_read", "pending_rows": len(rows),
                     "dry_run": not live})

        pilot = cfg.pilot()
        res.results = sync.sync_all(rows, cfg=pilot, board=board,
                                    queue=queue, sheets=sheets,
                                    dry_run=not live, now=now)
        for r in res.results:
            audit.write({
                "event": "task", "temp_ref": r.temp_ref,
                "staff_id": r.staff_id, "bp_ref": r.bp_ref,
                "state": r.state, "reason": r.reason[:300],
                "findings": [f.get("code") for f in r.findings],
                "dry_run": not live,
            })
    except Exception as exc:                            # noqa: BLE001
        res.error = f"{type(exc).__name__}: {exc}"
        audit.write({"event": "pass_failed", "error": res.error})
    finally:
        lock.release()

    res.finished_at = datetime.now(SL).isoformat(timespec="seconds")
    audit.write({"event": "pass_finished", "counts": res.counts(),
                 "rows_seen": res.rows_seen, "dry_run": not live,
                 "error": res.error,
                 "delivered": res.delivered})
    return res


def _read_with_backoff(queue, *, audit: AuditLog, max_attempts: int,
                       sleep=time.sleep) -> list[dict]:
    """Read the queue, retrying a transient failure with backoff.

    A configuration problem is not retried: it will not fix itself, and
    retrying only delays the report.
    """
    last = None
    for attempt in range(1, max_attempts + 1):
        try:
            return queue.rows()
        except sync.NotConfigured:
            raise
        except Exception as exc:                        # noqa: BLE001
            last = exc
            audit.write({"event": "queue_read_failed", "attempt": attempt,
                         "error": f"{type(exc).__name__}: {exc}"})
            if attempt < max_attempts:
                sleep(min(2 ** attempt, 30))
    raise last if last else RuntimeError("the queue could not be read")


# ---------------------------------------------------------------------------
# Wiring the real dependencies
# ---------------------------------------------------------------------------

def build_dependencies(cfg: WorkerConfig, *, live: bool, fixture: bool):
    """Return (queue, board, sheets) or raise WorkerBlocked."""
    if fixture:
        rows = sync.fixture_rows()
        queue = sync.FakeQueue(_rows=rows)
        board = sync.FakeBoard(behaviour={"TEAM18-QUEUE-0003": "held"})
        return queue, board, sync.FakeSheets(board=board, down=(85,))

    try:
        queue = sync.GoogleQueueReader(
            cfg.spreadsheet_id, os.environ.get("EOD_GSHEETS_CRED_FILE"),
            pilot_path=cfg.pilot_path, overlay_path=cfg.overlay_path)
    except sync.NotConfigured as exc:
        raise WorkerBlocked(f"the queue cannot be read: {exc}") from exc

    if not live:
        # A dry pass never needs the database: nothing is submitted.
        return queue, _RefusingBoard(), None

    if not cfg.writes_permitted:
        raise WorkerBlocked(
            "--live was given but the config does not permit writes: "
            + "; ".join(cfg.blockers()))
    board = sync.PostgresBoardWriter(cfg.dsn, approved_by=cfg.approved_by,
                                     enable_writes=True)
    return queue, board, _MyWorkSheets(cfg.mywork_sources_file())


class _RefusingBoard(sync.BoardWriter):
    """Stands in during a dry pass, and refuses if anything calls it."""

    def submit(self, sub):
        raise AssertionError(
            "a dry pass tried to submit; this is a bug, not a config error")

    def read_task(self, post_id):
        raise AssertionError("a dry pass tried to read a task row")


class _MyWorkSheets(sync.SheetChecker):
    """Reads an employee's own My Work sheet, read-only, to confirm delivery."""

    def __init__(self, sources_file: Path | None = None):
        """`sources_file` is the team's My Work registry.

        It defaulted to `team18_mywork_sources.json` unconditionally, so a
        Digital Marketing submission looked for Dilaksi in Team 18's
        registry, found nothing, and `sync_one` refused with "no My Work
        sheet was read for this employee" - **before** submitting, which is
        why no post was created and the `source_ref` was not spent. The
        delivery check is a pre-flight, not an afterthought.

        `None` keeps the Team 18 file, so its behaviour is unchanged.

        Kept as `self.path`, not a local: test_no_argument_still_means_team_18
        asserts the default registry through it, and a wrong registry must
        stay visible to a caller rather than disappear into the constructor.
        """
        from collector import mywork_sheet as mw
        self._mw = mw
        self.path = (Path(sources_file) if sources_file
                     else ROOT / "config" / "team18_mywork_sources.json")
        self._sources = json.loads(
            self.path.read_text(encoding="utf-8"))["sources"]

    def source_for(self, staff_id: int) -> dict | None:
        return next((s for s in self._sources
                     if int(s["staff_id"]) == int(staff_id)), None)

    def _worksheet(self, staff_id: int):
        """The employee's first worksheet, or None if they are not ours."""
        src = self.source_for(staff_id)
        if src is None:
            return None, None
        import google_credentials as gc
        client = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE"))
        return client.open_by_key(src["sheet_id"]).get_worksheet(0), src

    def read_refresh_cells(self, staff_id: int) -> tuple[str, str]:
        """(the B4 formula, the B3 value) - read as formulas, not values."""
        from collector import sheet_refresh as sr
        ws, src = self._worksheet(staff_id)
        if ws is None:
            raise KeyError(f"staff {staff_id} is not in this team's My Work "
                           f"registry")
        got = ws.get(f"{sr.URL_CELL}:{sr.FORMULA_CELL}",
                     value_render_option="FORMULA")
        flat = [(r[0] if r else "") for r in (got or [])]
        url = flat[0] if len(flat) > 0 else ""
        formula = flat[1] if len(flat) > 1 else ""
        return str(formula), str(url)

    def write_refresh_cell(self, staff_id: int, cell: str,
                           formula: str) -> None:
        """Write ONE cell on the employee's sheet, and only the feed cell.

        The cell is checked here as well as in `sheet_refresh.plan_refresh`,
        because this is the method that touches a live employee sheet: a
        caller that passed the wrong address would overwrite somebody's own
        work, and no outcome is worth that.
        """
        from collector import sheet_refresh as sr
        if str(cell).strip().upper() != sr.FORMULA_CELL:
            raise ValueError(
                f"refusing to write {cell!r} on staff {staff_id}'s My Work "
                f"sheet: only {sr.FORMULA_CELL} may ever be written")
        ws, _src = self._worksheet(staff_id)
        if ws is None:
            raise KeyError(f"staff {staff_id} is not in this team's My Work "
                           f"registry")
        ws.update([[formula]], sr.FORMULA_CELL,
                  value_input_option="USER_ENTERED")

    def sheet_for(self, staff_id: int):
        src = self.source_for(staff_id)
        if src is None:
            return None
        ws, _src = self._worksheet(staff_id)
        rows = ws.get_all_values()
        text = "\n".join(",".join(str(c).replace(",", " ") for c in r)
                         for r in rows)
        return self._mw.parse_csv(text, staff_id=int(src["staff_id"]),
                                  employee=src["employee"],
                                  source_sheet_id=src["sheet_id"])


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def print_status(cfg: WorkerConfig) -> int:
    print("TEAM 18 DELIVERY WORKER — STATUS\n")
    print(f"  config            {cfg.source}")
    print(f"  enabled           {cfg.enabled}")
    print(f"  approved_by       {cfg.approved_by or '(nobody)'}")
    print(f"  spreadsheet_id    {'set' if cfg.spreadsheet_id else 'not set'}")
    print(f"  dsn               {'set' if cfg.dsn else 'not set'}")
    print(f"  poll_seconds      {cfg.poll_seconds}")
    print(f"  writes permitted  {cfg.writes_permitted} "
          f"(and --live is still required)")
    print(f"  lock file         {DEFAULT_LOCK}")
    print(f"  audit log         {DEFAULT_AUDIT}")
    print()
    blockers = cfg.blockers()
    if blockers:
        print("  BLOCKERS")
        for b in blockers:
            print(f"    - {b}")
    else:
        print("  no blockers: a --live pass would write to production")
    print()
    pubs = tq.authorised_publishers(cfg.pilot())
    print(f"  approved publishers: "
          f"{[p.label for p in pubs] or 'none'}")
    return 0 if not blockers else 3


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--once", action="store_true",
                    help="run a single pass and exit")
    ap.add_argument("--live", action="store_true",
                    help="permit writes; also needs enabled + approved_by")
    ap.add_argument("--fixture", action="store_true",
                    help="use the in-memory queue and fake gate")
    ap.add_argument("--config", help="override the config path")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except WorkerBlocked as exc:
        print(f"blocked: {exc}")
        return 2

    if args.status or not args.once:
        return print_status(cfg)

    audit = AuditLog()
    try:
        queue, board, sheets = build_dependencies(
            cfg, live=args.live, fixture=args.fixture)
    except WorkerBlocked as exc:
        print(f"blocked: {exc}")
        audit.write({"event": "pass_blocked", "reason": str(exc)})
        return 3

    res = run_pass(cfg=cfg, queue=queue, board=board, sheets=sheets,
                   live=args.live, audit=audit,
                   max_attempts=cfg.max_attempts)

    mode = "LIVE" if args.live else ("FIXTURE" if args.fixture
                                     else "DRY RUN")
    print(f"pass {mode}: {res.rows_seen} pending row(s)")
    if res.skipped:
        print(f"  skipped: {res.skipped}")
        return 0
    if res.error:
        print(f"  failed: {res.error}")
        return 1
    for r in res.results:
        print(f"  {r.temp_ref:<14} {r.state:<16} {r.reason[:70]}")
    print(f"  counts: {res.counts()}")
    print(f"  delivered (sheet-verified): {res.delivered or 'none'}")
    print(f"  audit: {audit.path}")
    if not args.live:
        print("\nDry run: nothing was submitted and no sheet was written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
