"""Quota discipline for the ONE Google identity this PC publishes under.

WHY THIS MODULE EXISTS - the incident it was written for
--------------------------------------------------------
2026-12-07 17:55:42, the evening checkpoint:

    gspread.exceptions.APIError: [429]: Quota exceeded for quota metric
    'Read requests' and limit 'Read requests per minute per user'

The collect step had already succeeded (68 tasks: 39 carried over, 29 late
added). The publish step then died on its FIRST read - `last_row("Assigned
Tasks")` - so nothing was written and the workbook stayed on 2026-12-04 data.

The limit that was hit is **per user**, not per project, and this PC
authenticates every one of its Sheets jobs as the SAME OAuth user
(`automation/google_credentials.py`, project `windows-automation-monitor`).
At 17:55 that one 60-reads-a-minute bucket was being spent by:

  * six `publish_request_worker.py` processes, one per PH team plus DM, each
    reading its request tab on a 20s poll (~3 reads a minute each);
  * `DM_Dashboard_EOD_1755`, which the scheduler fires at **17:55:25** - the
    same second as `eBay_EOD_Validation_1745`;
  * this project's own publish, which spent TWENTY-ONE reads where two would
    do, because it re-fetched the spreadsheet metadata once per tab and read
    every tab's whole grid just to learn its last row.

So three things were wrong and all three are addressed: our own read count
(see `sheets_writer.GspreadSheets`), the absence of any retry at all (`call`
below), and the lack of any coordination between processes that share the
bucket (`ReadBudget`).

WHAT THIS MODULE DELIBERATELY DOES NOT DO
-----------------------------------------
It does not raise a Google quota, mint a credential, or stop another team's
worker. Those need authorisation this code does not have. It makes THIS job
cheap, patient and polite instead, and it fails loudly rather than half
writing a sheet.

Everything here is pure or injectable - `sleep`, `rand`, `now`, `pid_alive`
are all parameters - so `tests/test_sheets_quota.py` covers the 429 path,
`Retry-After`, retry exhaustion and the overlap lock with no network, no
credential and no real waiting.
"""
from __future__ import annotations

import json
import os
import random
import time
from contextlib import contextmanager
from pathlib import Path

#: Google's documented Sheets v4 ceiling for ONE user: 60 read requests a
#: minute. Not configurable here - it is their number, recorded for arithmetic.
READS_PER_MINUTE = 60
WINDOW_SECONDS = 60.0

#: What this project allows ITSELF out of that shared 60. A publish needs two
#: reads and a verify needs one, so 15 leaves room for a rerun inside the same
#: minute while still leaving the PH workers the budget they have always had.
SELF_READ_BUDGET = 15

#: Retry shape. Six attempts with doubling waits spans about a minute and a
#: half, which outlives the 20s poll of every worker that competes with us.
DEFAULT_ATTEMPTS = 6
BASE_DELAY = 2.0
MAX_DELAY = 45.0
JITTER = 0.25

#: A lock older than this is treated as abandoned: a publish takes seconds,
#: so half an hour means the process died without releasing it.
STALE_LOCK_SECONDS = 1800.0


class QuotaExhausted(RuntimeError):
    """Every attempt was refused by the quota. Nothing was written."""

    def __init__(self, what: str, attempts: int, waited: float, cause=None):
        self.what = what
        self.attempts = attempts
        self.waited = waited
        self.cause = cause
        super().__init__(
            "%s was refused by the Google Sheets quota on all %d attempt(s) "
            "after waiting %.1fs in total. The sheet was NOT written. The "
            "quota is per USER and this PC runs every Sheets job as one user; "
            "see collector/sheets_quota.py." % (what, attempts, waited))


class RunBusy(RuntimeError):
    """Another run of this job holds the lock. This one did nothing."""


# --- recognising a quota refusal -------------------------------------------------------------

def _status(exc) -> int | None:
    """The HTTP status behind an exception, whichever client raised it.

    gspread wraps a `requests.Response`; googleapiclient wraps an httplib2
    response with `.status`. Both shapes are handled, and so is neither.
    """
    for attr in ("response", "resp"):
        obj = getattr(exc, attr, None)
        if obj is None:
            continue
        for name in ("status_code", "status"):
            code = getattr(obj, name, None)
            if code:
                try:
                    return int(code)
                except (TypeError, ValueError):
                    pass
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    return None


def _headers(exc) -> dict:
    for attr in ("response", "resp"):
        obj = getattr(exc, attr, None)
        headers = getattr(obj, "headers", None)
        if headers:
            return {str(k).lower(): v for k, v in dict(headers).items()}
    return {}


def is_quota_error(exc: BaseException) -> bool:
    """True for a rate-limit refusal, false for anything else.

    429 always. 403 ONLY when its text names a rate or quota limit: a plain
    403 is "this account cannot open this spreadsheet", which retrying will
    never fix and which must surface immediately instead.
    """
    status = _status(exc)
    if status == 429:
        return True
    if status == 403:
        text = str(exc).lower()
        return any(word in text for word in
                   ("rate limit", "ratelimit", "quota", "user rate"))
    return False


def retry_after_seconds(exc: BaseException) -> float | None:
    """Google's own `Retry-After`, when it sends one. Honoured over our guess."""
    raw = _headers(exc).get("retry-after")
    if raw in (None, ""):
        return None
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return None                       # an HTTP-date form; our backoff stands
    return value if value >= 0 else None


# --- the retry shape, pure ------------------------------------------------------------------

def backoff_delays(attempts: int = DEFAULT_ATTEMPTS, *, base: float = BASE_DELAY,
                   cap: float = MAX_DELAY, jitter: float = JITTER,
                   rand=random.random) -> list[float]:
    """The waits BETWEEN attempts: exponential, capped, jittered.

    `attempts` attempts have `attempts - 1` waits - the last refusal is not
    followed by a pointless sleep. Jitter matters because several processes
    share one bucket: identical backoff would make them collide again in step.
    """
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    out = []
    for n in range(attempts - 1):
        raw = min(cap, base * (2 ** n))
        out.append(round(raw * (1 - jitter + 2 * jitter * rand()), 3))
    return out


def call(fn, *, what: str = "a Sheets request", attempts: int = DEFAULT_ATTEMPTS,
         sleep=time.sleep, rand=random.random, log=None, budget=None):
    """Run `fn`, retrying ONLY a quota refusal, a bounded number of times.

    Any other exception propagates on the first raise: a refused credential,
    a missing tab or a rejected value is not something waiting can mend.
    """
    delays = backoff_delays(attempts, rand=rand)
    waited = 0.0
    last = None
    for index in range(attempts):
        if budget is not None:
            waited += budget.take(what=what, sleep=sleep, log=log)
        try:
            return fn()
        except Exception as exc:                        # noqa: BLE001
            if not is_quota_error(exc):
                raise
            last = exc
            if index == attempts - 1:
                break
            hinted = retry_after_seconds(exc)
            pause = max(hinted or 0.0, delays[index])
            if log:
                log("quota: %s refused (attempt %d/%d); waiting %.1fs%s"
                    % (what, index + 1, attempts, pause,
                       " (Retry-After)" if hinted else ""))
            sleep(pause)
            waited += pause
    raise QuotaExhausted(what, attempts, waited, last)


# --- a ledger the processes sharing one identity can agree on --------------------------------

@contextmanager
def _file_lock(path: Path, *, attempts: int = 40, sleep=time.sleep):
    """Crude exclusive lock for the ledger. Fails OPEN, on purpose.

    A ledger is an optimisation. If its lock cannot be taken - another process
    is slow, the directory is read-only - the publish must still run, so the
    body is entered anyway rather than blocking an unattended 11:30 job on
    bookkeeping.
    """
    lock = path.with_suffix(path.suffix + ".lock")
    handle = None
    for _ in range(attempts):
        try:
            handle = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            sleep(0.05)
        except OSError:
            break
    try:
        yield
    finally:
        if handle is not None:
            os.close(handle)
            try:
                lock.unlink()
            except OSError:
                pass


class ReadBudget:
    """A shared record of recent reads, so one identity's jobs take turns.

    HOW IT COORDINATES. Every participating process appends the instant of
    each read to one small JSON ledger, named for the Google identity. Before
    a read, a process prunes the ledger to the last minute and, if the window
    already holds `limit` reads, waits until the oldest falls out of it.

    WHAT IT CANNOT DO. A process that does not use this module is invisible to
    it - the six PH `publish_request_worker` processes were started on
    2026-12-07 and still hold their old code in memory, and stopping them
    needs authorisation. So `limit` is deliberately a SELF-restraint (15 of
    the 60), not an allocation: it keeps this project from being the burst
    that tips the bucket over, and `call`'s backoff covers the rest.

    Every failure path fails open. A publish must never be blocked by its own
    bookkeeping.
    """

    def __init__(self, path=None, *, limit: int = SELF_READ_BUDGET,
                 window: float = WINDOW_SECONDS, max_wait: float = 90.0,
                 now=time.time, identity: str = "shared-oauth-user"):
        self.path = Path(path) if path is not None else default_ledger(identity)
        self.limit = limit
        self.window = window
        self.max_wait = max_wait
        self.now = now
        self.waits: list[float] = []

    def _load(self) -> list[float]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        reads = data.get("reads") if isinstance(data, dict) else None
        if not isinstance(reads, list):
            return []
        return [float(t) for t in reads if isinstance(t, (int, float))]

    def _save(self, reads: list[float]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"reads": reads[-200:]}),
                                 encoding="utf-8")
        except OSError:
            pass                                    # fail open; see the docstring

    def take(self, *, what: str = "", sleep=time.sleep, log=None) -> float:
        """Record one read, waiting first if the window is full. Seconds waited."""
        waited = 0.0
        with _file_lock(self.path, sleep=sleep):
            reads = [t for t in self._load() if self.now() - t < self.window]
            if len(reads) >= self.limit:
                oldest = min(reads)
                pause = min(self.max_wait,
                            max(0.0, self.window - (self.now() - oldest)))
                if pause > 0:
                    if log:
                        log("quota: %d read(s) already spent in the last %ds by "
                            "this identity; holding %.1fs before %s"
                            % (len(reads), int(self.window), pause,
                               what or "the next read"))
                    sleep(pause)
                    waited = pause
                    reads = [t for t in reads if self.now() - t < self.window]
            reads.append(self.now())
            self._save(reads)
        self.waits.append(waited)
        return waited


def default_ledger(identity: str = "shared-oauth-user") -> Path:
    """Beside the other operational state, never in the repository."""
    base = os.environ.get("EBAY_EOD_STATE_DIR") or os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home()
    return root / ("sheets_read_budget_%s.json" % identity)


# --- one run at a time ----------------------------------------------------------------------

def _pid_alive(pid: int) -> bool:
    """Best effort, and True when unsure - a false 'alive' only delays a run."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes                                     # noqa: PLC0415
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        except Exception:                                      # noqa: BLE001
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


class RunLock:
    """Refuse to start a second publish while one is already running.

    Two publishes writing the same ranges at once is how a sheet ends up
    holding half of each. The scheduler can produce exactly that: a missed
    11:30 run fires late, a person reruns the evening job by hand, and both
    are inside the same minute - which also doubles the read bill.

    A lock whose process is gone, or which is older than `stale_seconds`, is
    taken over and said so: a crashed run must not block tomorrow's.
    """

    def __init__(self, path, *, now=time.time, stale_seconds: float = STALE_LOCK_SECONDS,
                 pid_alive=_pid_alive, pid=None, log=None):
        self.path = Path(path)
        self.now = now
        self.stale_seconds = stale_seconds
        self.pid_alive = pid_alive
        self.pid = os.getpid() if pid is None else pid
        self.log = log
        self.taken_over = False

    def _holder(self) -> dict | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def acquire(self) -> "RunLock":
        held = self._holder()
        if held is not None:
            age = self.now() - float(held.get("at") or 0)
            pid = int(held.get("pid") or 0)
            if age < self.stale_seconds and self.pid_alive(pid):
                raise RunBusy(
                    "another publish is already running (pid %d, started %.0fs "
                    "ago). This run did nothing: two runs writing the same "
                    "ranges is how a sheet ends up holding half of each."
                    % (pid, age))
            self.taken_over = True
            if self.log:
                self.log("lock: taking over an abandoned lock (pid %d, %.0fs old)"
                         % (pid, age))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"pid": self.pid, "at": self.now()}),
                                 encoding="utf-8")
        except OSError:
            pass                                    # fail open; see ReadBudget
        return self

    def release(self) -> None:
        held = self._holder()
        if held is not None and int(held.get("pid") or 0) != self.pid:
            return                                  # someone else's lock now
        try:
            self.path.unlink()
        except OSError:
            pass

    def __enter__(self) -> "RunLock":
        return self.acquire()

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


def default_lock(job: str = "publish") -> Path:
    base = os.environ.get("EBAY_EOD_STATE_DIR") or os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home()
    return root / ("ebay_eod_%s.lock.json" % job)
