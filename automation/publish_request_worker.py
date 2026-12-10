"""
The local worker behind `Publish Selected Task`.

    python automation/publish_request_worker.py --status          # config, no polling
    python automation/publish_request_worker.py --once            # one pass, DRY RUN
    python automation/publish_request_worker.py --once --live     # one pass, may submit
    python automation/publish_request_worker.py --live            # poll forever
    python automation/publish_request_worker.py --setup-tab       # create the tab (dry run)
    python automation/publish_request_worker.py --setup-tab --live # ... and write it

WHAT THIS IS
------------
Apps Script cannot reach PostgreSQL, and this project will not put a
database credential in a spreadsheet or behind a public URL. So the click
and the submission are separated:

    Apps Script  ->  appends PUBLISH_REQUESTED to the `Publish Requests`
                     tab. That is ALL it does. It never writes Task ID,
                     BP Ref or Sync Status, and it never claims success.
    this worker   -> polls that tab from the Windows PC where the
                     credential already lives, runs the existing chain,
                     and writes the outcome back.

The credential stays on this machine. Nothing is exposed.

WHAT IT REUSES - and it reuses everything that matters
------------------------------------------------------
    queue_validation.REQUIRED      the 12 mandatory fields
    queue_rules                    whether those fields hold usable values
    queue_intake.review            every row on the tab, judged
    task_queue.resolve_publisher   B-07: may this person publish at all
    run_queue_publisher.eligible_rows  the six eligibility tests
    task_delivery.preflight        would the Prime gate hold it
    task_delivery.existing_submission  source_ref idempotency, inside sync_one
    staging_ai.fn_task_submit      the only door

`sync_one` is called unmodified. This module adds no rule and relaxes
none. If a check belongs anywhere, it belongs in `collector`, where the
17:45 and 08:30 schedules see it too.

ORDERING, WHICH IS THE SAFETY PROPERTY
--------------------------------------
1. claim the request  -> PROCESSING, stamped with this run's id
2. run the full chain -> fn_task_submit returns a real post_id or nothing
3. ONLY THEN write BP Ref + SYNCED to the Central Task Queue row
4. write the request's terminal state

A BP Ref is never written before step 2 returns one, and `SYNCED` is never
written from anything but a real `post_id`. If step 3 fails, the request
becomes `WRITEBACK_PENDING`, **not** `FAILED`: the task exists, a retry
would hunt for a second one, and the 08:30 reconciliation already recovers
the reference from `source_ref`.

INDEPENDENCE FROM THE EXISTING SCHEDULES
----------------------------------------
The 17:45 publish and 08:30 reconciliation are untouched and keep working
on their own. This worker shares their idempotency key
(`TEAM18-QUEUE-<Task ID>` via `queue_reconcile.source_ref_for`), so a task
this worker submits is never submitted again by the 17:45 pass, and the
08:30 pass still recovers any write-back either of them missed.

READ BUDGET
-----------
Google's Sheets quota counts **requests** per minute per user, and a 429
on a read is what silently broke the 09:00 checkpoint on 2026-11-19. One
poll reads the request tab once. At the 15s floor that is 4 requests a
minute; the queue tab and the employee feeds are read only when there is
actually a request to process. Do not lower the floor.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                      # noqa: E402
import run_queue_publisher as rqp                 # noqa: E402
import sync_queue_to_board as sync                # noqa: E402
from collector import publish_profile as pp
from collector import publish_requests as pr      # noqa: E402
from collector import sheet_refresh as srf         # noqa: E402
from collector import send_permit as sp           # noqa: E402
from collector import queue_intake as qi          # noqa: E402
from collector import task_identity as ti         # noqa: E402
from collector import publisher_identity as pid   # noqa: E402
from collector import publisher_registry as preg  # noqa: E402
from collector import task_queue as tq            # noqa: E402
#: The hardened Sheets retry, reused rather than copied a fourth time.
#:
#: Three `retry` helpers exist in this repository and only this one can
#: outlast a quota window: six attempts, waits of 2-4-8-16-32s totalling
#: 62s, `Retry-After` obeyed when the API sends one, and 401/403 refused
#: at once instead of five times. The read quota resets on a SIXTY-second
#: boundary, so `three_source_writer.retry`'s six-second schedule cannot
#: clear it. It lives in `dm_writer` because that is where the
#: 2026-12-02 quota failure was diagnosed and fixed, not because it is
#: DM-specific: it takes a callable and nothing else.
from collector.dm_writer import retry             # noqa: E402

#: The lowest poll interval permitted. See READ BUDGET above.
MIN_INTERVAL = 15
DEFAULT_INTERVAL = 20

#: Where the worker records what it did, and its liveness.
#:
#: Both are overridable, and that is not a convenience. They were plain
#: constants, so every `pytest` run wrote its fixtures into the real
#: operational files: the live log still carries `-> SUBMITTED  BP-777001`
#: and `by u@x` from the suite, which an operator reading it would take for
#: real submissions, and a suite run while the worker was up would overwrite
#: the heartbeat file a health check trusts. A fake BP Ref in a log an
#: operator reads is the same class of mistake as a fake BP Ref on a sheet.
#: `06_QA/tests/test_publish_request_worker.py` redirects both, and
#: `test_the_suite_never_writes_the_operational_files` keeps it that way.
LOG = Path(os.environ.get("EOD_PUBLISH_WORKER_LOG")
           or Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
           / "team18_publish_worker.log")
HEARTBEAT = Path(os.environ.get("EOD_PUBLISH_WORKER_HEARTBEAT")
                 or Path.home() / ".eod_secrets"
                 / "team18_publish_worker_heartbeat.json")

#: Which team this process publishes for. Team 18 by default, so every
#: existing command line, scheduled job and test keeps its meaning.
#:
#: `use_profile` swaps LOG and HEARTBEAT too, because a second worker
#: writing the first one's log would make a health check unable to tell
#: which of them had stopped - and because the log is where an operator
#: reads what was submitted to whom.
PROFILE = pp.TEAM18


def use_profile(profile) -> None:
    """Point this process at a team. Called once, from main()."""
    global PROFILE, LOG, HEARTBEAT
    PROFILE = profile
    LOG = profile.log_path
    HEARTBEAT = profile.heartbeat_path

OK = 0
FAILED_RC = 1
MISUSE = 2
BLOCKED = 3


def log(msg: str) -> None:
    line = f"{datetime.now(SL):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:                             # noqa: BLE001
        pass                                      # logging must never fail a run


def beat(state: str, **extra) -> None:
    """A health file a human or a check script can read."""
    try:
        HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
        HEARTBEAT.write_text(json.dumps({
            "at": datetime.now(SL).isoformat(timespec="seconds"),
            "state": state, "pid": os.getpid(), **extra},
            indent=2), encoding="utf-8")
    except Exception:                             # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# The request tab
# ---------------------------------------------------------------------------

class RequestTab:
    """Read and write the `Publish Requests` tab. Nothing else touches it."""

    def __init__(self, spreadsheet_id: str, cred_file: str | None):
        import gspread                            # noqa: F401
        import google_credentials as gc
        self._client = gc.authorize(cred_file)
        # Retried. `open_by_key` fetches the workbook metadata, so it is
        # a READ against the per-minute quota and 429s exactly as a tab
        # read does - and this one happens before the worker has done
        # anything, so an unretried 429 here is a worker that will not
        # start at all. The same gap killed the DM 09:00 checkpoint on
        # 2026-12-02.
        self._book = retry(lambda: self._client.open_by_key(spreadsheet_id))
        self._ws = None
        self._last_beat = None                    # see heartbeat()

    @property
    def ws(self):
        if self._ws is None:
            try:
                self._ws = retry(lambda: self._book.worksheet(pr.TAB))
            except Exception as exc:              # noqa: BLE001
                raise dw.WorkerBlocked(
                    f"the '{pr.TAB}' tab does not exist. Create it with "
                    f"--setup-tab --live.") from exc
        return self._ws

    def read(self) -> list[pr.Request]:
        grid = retry(lambda: self.ws.get_all_values())
        if not grid:
            return []
        header = [h.strip() for h in grid[0]]
        missing = [c for c in pr.COLUMNS if c not in header]
        if missing:
            raise dw.WorkerBlocked(
                f"the '{pr.TAB}' tab is missing column(s): "
                f"{', '.join(missing)}. Refusing to guess their position.")
        idx = {h: i for i, h in enumerate(header)}
        out = []
        for offset, row in enumerate(grid[1:], start=2):
            cells = {c: (row[idx[c]] if idx[c] < len(row) else "")
                     for c in pr.COLUMNS}
            if not any(str(v).strip() for v in cells.values()):
                continue
            out.append(pr.from_cells(cells, row_hint=offset))
        return out

    def update(self, req: pr.Request, **changes) -> None:
        """Write named columns of one request row, found by Request ID."""
        for k, v in changes.items():
            setattr(req, k, v)
        grid = retry(lambda: self.ws.get_all_values())
        header = [h.strip() for h in grid[0]]
        target = None
        for offset, row in enumerate(grid[1:], start=2):
            if row and row[header.index("Request ID")].strip() == req.request_id:
                target = offset
                break
        if target is None:
            raise dw.WorkerBlocked(
                f"request {req.request_id} is no longer on the tab; "
                f"refusing to write a row by position.")
        updates = []
        for col, value in changes.items():
            pretty = {"state": "State", "attempts": "Attempts",
                      "bp_ref": "BP Ref", "processed_at": "Processed At",
                      "worker_run": "Worker Run", "detail": "Detail"}[col]
            c = header.index(pretty) + 1
            updates.append({
                "range": sync.gspread_a1(target, c),
                "values": [[("" if value is None else str(value))[:500]]],
            })
        if updates:
            retry(lambda: self.ws.batch_update(updates))

    def heartbeat(self, run_id: str, mode: str, *, force: bool = False,
                  now=None) -> bool:
        """Stamp liveness ON THE TAB so Apps Script can read it.

        One cell, outside the ten data columns. A heartbeat file on this PC
        tells a lead nothing; this is what makes "is the worker running?"
        answerable from the spreadsheet.

        THROTTLED, and the quota is the reason. This ran once per pass - at
        a 20s interval that is 3 writes a minute on top of the 3 reads
        `one_pass` needs, all day, for a tab that is empty most of it. The
        09:00 checkpoint died on a Sheets 429 because the quota counts
        **requests** per minute, and an idle worker spending budget beside
        a checkpoint is how that happens again.
        `pr.HEARTBEAT_WRITE_SECONDS` stays well inside
        `pr.HEARTBEAT_STALE_SECONDS`, so the sheet still never shows a
        false "worker is down". A pass that actually did something passes
        `force` and is stamped at once, because then the time is news.

        Returns True when the cell was written.
        """
        now = now or datetime.now(SL)
        if not force and self._last_beat is not None:
            age = (now - self._last_beat).total_seconds()
            if age < pr.HEARTBEAT_WRITE_SECONDS:
                return False
        try:
            self.ws.update(
                [[f"{pr.HEARTBEAT_LABEL} | {datetime.now(SL).isoformat(timespec='seconds')} "
                  f"| run {run_id} | {mode}"]],
                pr.HEARTBEAT_CELL)
            self._last_beat = now
            return True
        except Exception:                         # noqa: BLE001
            # A heartbeat must never fail a pass. _last_beat is NOT moved
            # on a failure, so the next pass tries again instead of going
            # quiet for a minute after one transient error.
            return False

    def create(self) -> None:
        # Two spare columns beyond the ten data ones, because the
        # heartbeat lives at pr.HEARTBEAT_CELL (L1 = column 12) and a
        # grid sized to exactly len(COLUMNS) puts it out of bounds -
        # Sheets answers "exceeds grid limits" and the sheet's own
        # connection test can never work.
        from gspread.utils import a1_to_rowcol
        _hb_row, hb_col = a1_to_rowcol(pr.HEARTBEAT_CELL)
        retry(lambda: self._book.add_worksheet(
            title=pr.TAB, rows=500,
            cols=max(len(pr.COLUMNS) + 2, hb_col)))
        ws = retry(lambda: self._book.worksheet(pr.TAB))
        retry(lambda: ws.update([list(pr.COLUMNS)], "A1"))
        retry(lambda: ws.freeze(rows=1))


# ---------------------------------------------------------------------------
# One pass
# ---------------------------------------------------------------------------

def _promote_if_ready(req, *, intake, queue, live: bool, audit,
                      run_id: str) -> int | None:
    """Set Sync Status to PENDING_SYNC for a READY_FOR_SYNC row.

    Returns the sheet row it wrote, or None when nothing was done - which
    is the normal case for a row that is already PENDING_SYNC, already
    SYNCED, incomplete, or invalid.

    This writes ONE cell, on ONE row, and only the Sync Status column. It
    cannot touch Task ID, BP Ref or anything a lead typed.
    """
    finding = next((f for f in intake.rows()
                    if f.temp_ref == req.temp_ref), None)
    if finding is None or finding.state != qi.READY_FOR_SYNC:
        return None
    if not live:
        return None
    row_hint = finding.row_hint
    try:
        queue.write_cell(row_hint, "Sync Status", ti.PENDING_SYNC)
        back = queue.read_cell(row_hint, "Sync Status")
    except Exception as exc:                      # noqa: BLE001
        audit.write({"event": "publish_request_promote_failed",
                     "at": datetime.now(SL).isoformat(timespec="seconds"),
                     "request_id": req.request_id, "temp_ref": req.temp_ref,
                     "row": row_hint, "worker_run": run_id,
                     "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        return None
    audit.write({"event": "publish_request_promoted",
                 "at": datetime.now(SL).isoformat(timespec="seconds"),
                 "request_id": req.request_id, "temp_ref": req.temp_ref,
                 "row": row_hint, "worker_run": run_id,
                 "requested_by": req.requested_by, "read_back": back})
    # A write that did not stick is not a promotion. Saying nothing here
    # and carrying on would hand `eligible_rows` a row it still cannot
    # see, and the lead would get the same confusing refusal twice.
    return row_hint if back == ti.PENDING_SYNC else None


def session_identity_check(req: pr.Request, *, pilot, team: str):
    """Was the person who CLICKED an approved publisher? `None` if yes.

    The second half of the authorisation, and the half the `Publisher`
    cell cannot answer. `rqp.publisher_check` asks whether the NAME in
    that column is approved; the column is editable by everyone who can
    edit the sheet, so on a team queue it alone would let any member
    publish as the lead. This asks whether the person who clicked IS
    that publisher, using the Google session email Apps Script wrote
    into `Requested By` at click time.

    Returns a refusal `Outcome`, or `None` to continue. Both checks must
    pass; neither replaces the other.

    Skipped entirely for Team 18, whose authorisation is unchanged: it
    has no identity registry, and adding this gate there would refuse
    every click until one existed.
    """
    if team == pp.DEFAULT_TEAM_KEY:
        return None

    approved = frozenset(
        p.staff_id for p in tq.authorised_publishers(pilot)
        if p.staff_id is not None)
    registry = preg.load(team_key=team)
    decision = pid.check(team_key=team,
                         requester_email=req.requested_by,
                         registry=registry,
                         approved_staff_ids=approved)
    if decision.allowed:
        return None
    return pr.Outcome(
        pr.REJECTED,
        f"not published: {decision.reason} [{decision.code}]")


def process_one(req: pr.Request, *, tab, queue, board, sheets, pilot,
                live: bool, run_id: str, audit, now,
                team: str | None = None) -> pr.Outcome:
    """Take one request as far as it can honestly go."""
    refused = session_identity_check(req, pilot=pilot,
                                     team=team or PROFILE.team_key)
    if refused is not None:
        return refused

    # BOTH identity gates run, because they ask different questions.
    # `session_identity_check` above asks whether the person who clicked
    # is an approved publisher at all. `tq.authorise_click` below asks
    # whether they match THIS ROW's `Publisher` cell. Either one alone
    # leaves a hole: the first would let an approved publisher send a
    # task under a colleague's name, the second would trust a cell any
    # editor can type into. `cells` is read once here because that later
    # check needs the same rows.
    cells = queue.intake_rows()
    intake = qi.review(cells,
                       publisher_allowed=rqp.publisher_check(pilot, queue))

    # WHO CLICKED, before anything at all is written.
    #
    # The Apps Script has always recorded `Session.getActiveUser()
    # .getEmail()` in `Requested By`, and this worker has always logged
    # it and then authorised the row's `Publisher` CELL instead. Those
    # are different questions. Anybody with edit access to the workbook
    # could type an approved publisher's name into that cell and send a
    # task to an employee under somebody else's authority; the address
    # of whoever actually clicked went into an audit line that nothing
    # compared against anything.
    #
    # This runs FIRST - ahead of `_promote_if_ready`, which writes
    # PENDING_SYNC - so a click nobody can account for leaves the queue
    # tab exactly as it was. Every later gate is untouched: the twelve
    # required fields, `queue_rules`, the Prime gate, the roster check
    # and the `source_ref` duplicate lookup all still have to pass.
    row_publisher = next(
        (r["cells"].get(sync.GoogleQueueReader.COL_PUBLISHER, "") for r in cells
         if str(r["cells"].get(sync.GoogleQueueReader.COL_TASK_ID, "")).strip()
         == req.temp_ref), "")
    click = tq.authorise_click(pilot, session_email=req.requested_by,
                               row_publisher=row_publisher)
    audit.write({
        # `event` as well as the decision's own `event_type`: every
        # other line this worker writes is keyed on `event`, and a
        # reader that iterates the log and reads that key raises
        # KeyError on a line without it.
        "event": ("publish_request_click_authorised" if click.allowed
                  else "publish_request_click_denied"),
        **click.audit_event(
            email=req.requested_by,
            at=datetime.now(SL).isoformat(timespec="seconds")),
        "request_id": req.request_id, "temp_ref": req.temp_ref,
        "worker_run": run_id, "row_publisher": row_publisher})
    if not click.allowed:
        log(f"    REFUSED {click.state}: {click.reason[:160]}")
        return pr.Outcome(pr.REJECTED, f"{click.state}: {click.reason}")
    log(f"    click authorised: {click.reason[:140]}")

    # A brand-new row the lead has just finished typing has a BLANK Sync
    # Status, and `QueueReader.rows()` returns only PENDING_SYNC rows - so
    # the row the request names is invisible to `eligible_rows` and every
    # first click was refused with "not awaiting publication". The 08:30
    # intake pass promotes such a row; the button never did.
    #
    # Clicking Publish IS the publisher's submission instruction, so the
    # promotion happens here, under three conditions that keep every gate
    # intact:
    #   * only the exact row this request names;
    #   * only from READY_FOR_SYNC, which `queue_intake` gives only when
    #     all twelve required fields are present AND hold a value the rest
    #     of the system can act on - never INCOMPLETE, never INVALID;
    #   * only when live, and through `queue.write_cell`, the same call
    #     and the same audit event the 08:30 pass uses.
    # Everything after this - publisher authorisation, the Prime gate, the
    # source_ref duplicate check - is unchanged and still has to pass.
    promoted = _promote_if_ready(req, intake=intake, queue=queue,
                                 live=live, audit=audit, run_id=run_id)
    if promoted:
        log(f"    promoted {req.temp_ref} to {ti.PENDING_SYNC} "
            f"(row {promoted})")
        intake = qi.review(queue.intake_rows(),
                           publisher_allowed=rqp.publisher_check(pilot, queue))

    keep, skip = rqp.eligible_rows(queue.rows(), cfg=pilot,
                                   incomplete=intake.blockers())

    row = next((r for r in keep
                if str(r.get("temp_ref")) == req.temp_ref), None)
    if row is None:
        why = next((r["_skip_reason"] for r in skip
                    if str(r.get("temp_ref")) == req.temp_ref), None)
        if why is None:
            why = (f"{req.temp_ref} is not awaiting publication on the "
                   f"Central Task Queue (it may already be SYNCED, closed, "
                   f"or carry no Task ID).")
        return pr.Outcome(pr.REJECTED, why)

    # The third gate, read BEFORE spending the id. `preflight` mirrors
    # MD-094 and MD-067; neither of them is what held TMP-22-0001.
    # `send_permit` is time-dependent - FailureCatch shuts a scope the
    # moment one of its self-tests fails - and a task submitted into a
    # shut scope gets a real post_id, is closed in the same instant, and
    # spends its source_ref FOREVER. Refusing here costs a retry;
    # submitting costs the Task ID.
    may_send, shut = sp.check(board, text=row.get("text") or "",
                              owner_bot=PROFILE.bot)
    if not may_send:
        return pr.Outcome(
            pr.FAILED,
            f"NOT submitted, and the Task ID is NOT spent: {shut} A task "
            f"sent into a shut scope is held on arrival and can never be "
            f"published again under this reference. Click Publish again "
            f"once the scope reopens - the self-test reopens it on a full "
            f"PASS.")

    if not live:
        return pr.Outcome(
            pr.FAILED,
            "DRY RUN: every check passed and this task WOULD be submitted. "
            "Start the worker with --live to submit.")

    result = sync.sync_one(row, cfg=pilot, board=board, queue=queue,
                           sheets=sheets, dry_run=False, now=now)
    delivery = deliver_now(result, board=board, sheets=sheets, audit=audit,
                           request_id=req.request_id, run_id=run_id)
    audit.write({"event": "publish_request_processed",
                 "at": datetime.now(SL).isoformat(timespec="seconds"),
                 "request_id": req.request_id, "temp_ref": req.temp_ref,
                 "requested_by": req.requested_by, "worker_run": run_id,
                 "state": result.state, "bp_ref": result.bp_ref,
                 "recovered": result.recovered,
                 "writeback": result.writeback,
                 "reason": (result.reason or "")[:300]})
    outcome = pr.outcome_from_sync(
        result, writeback_failed_marker=sync.WRITEBACK_FAILED)
    if delivery is not None:
        log(f"    delivery {delivery.state}: {delivery.reason}")
    #: The merge lives in `publish_requests` so a test can reach it. It used
    #: to be an inline f-string here reading `outcome.reason`, an attribute
    #: `Outcome` does not have, on the one path a dry run never reaches.
    #: See `pr.with_delivery` for what that cost.
    return pr.with_delivery(outcome, delivery)


def _refresh_bound(env_name: str, key: str, explicit):
    """How long to wait on Google: the caller, the environment, or the
    documented default - in that order. Never a constant in this function.
    """
    if explicit is not None:
        return explicit
    raw = os.environ.get(env_name)
    if raw:
        try:
            return float(raw) if "." in raw else int(raw)
        except ValueError:
            log(f"    {env_name}={raw!r} is not a number; using the "
                f"documented default")
    return srf.DEFAULTS[key]


def deliver_now(result, *, board, sheets, audit, request_id: str,
                run_id: str, attempts: int | None = None,
                pause_seconds: float | None = None, sleep=None):
    """Make the employee's sheet show the task, now, and read it back.

    Returns a `sheet_refresh.DeliveryAttempt`, or None when there is
    nothing to deliver (no post was created) or the pieces are missing.

    This runs AFTER `sync_one` and changes nothing it decided: the task is
    already saved or already failed. A fault here is reported, never raised
    into the submission path - a task that exists must not be reported as
    unsubmitted because Google timed out.
    """
    bp_ref = getattr(result, "bp_ref", None)
    staff_id = getattr(result, "staff_id", None)
    if not bp_ref or staff_id is None:
        return None
    if not hasattr(board, "publish_feed"):
        return None
    try:
        feed_key = board.feed_key_for(staff_id)
    except Exception as exc:                                # noqa: BLE001
        log(f"    delivery not attempted: no feed key for staff "
            f"{staff_id}: {exc}")
        return None

    attempt = srf.refresh_and_confirm(
        bp_ref=str(bp_ref), staff_id=int(staff_id), feed_key=feed_key,
        read_formula=lambda: sheets.read_refresh_cells(int(staff_id)),
        write_formula=lambda cell, f: sheets.write_refresh_cell(
            int(staff_id), cell, f),
        read_sheet=lambda: sheets.sheet_for(int(staff_id)),
        build_feed=lambda: board.publish_feed(int(staff_id)),
        attempts=_refresh_bound("EOD_SHEET_REFRESH_ATTEMPTS",
                                "sheet_refresh_read_attempts", attempts),
        pause_seconds=_refresh_bound("EOD_SHEET_REFRESH_PAUSE_SECONDS",
                                     "sheet_refresh_read_pause_seconds",
                                     pause_seconds),
        sleep=sleep)
    audit.write({"event": "post_publish_delivery",
                 "at": attempt.at, "request_id": request_id,
                 "worker_run": run_id, "bp_ref": attempt.bp_ref,
                 "staff_id": attempt.staff_id, "state": attempt.state,
                 "reads": attempt.reads,
                 "reason": (attempt.reason or "")[:300],
                 "notes": [str(n)[:200] for n in attempt.notes]})
    return attempt


def one_pass(*, tab, cfg, live: bool, run_id: str, audit,
             now=None) -> dict:
    """Read the tab, process what is claimable, report what happened."""
    now = now or datetime.now(SL)
    requests = tab.read()

    unknown = pr.unknown_states(requests)
    for r in unknown:
        log(f"  WARNING request {r.request_id or '(no id)'} has an "
            f"unrecognised State {r.state!r} - not processed, not ignored")

    stale = pr.stale_processing(requests, now=now)
    for r in stale:
        log(f"  WARNING request {r.request_id} has been PROCESSING since "
            f"{r.processed_at or r.requested_at} - a worker probably died. "
            f"NOT retried: the task may exist. Check source_ref "
            f"{PROFILE.queue_ref_prefix}{r.temp_ref}.")

    # `dedupe_claimable`, not `claimable`: at most one row per Request
    # ID and per Task ID, tie-broken on row position so this pass and
    # the next one choose the same row.
    #
    # The dashboard can now create requests too, and it runs on Vercel,
    # where there is no medium to lock against - no durable filesystem,
    # a per-process cache, a READ ONLY database credential, and no KV.
    # So two concurrent executions can append two rows. They carry the
    # SAME deterministic Request ID, which is what makes them
    # recognisable here.
    #
    # This can only ever NARROW what is worked. `source_ref` in
    # `person_board_post` remains the guarantee that nothing is
    # submitted twice; this just stops the second row being attempted
    # at all, which saves a Task ID and a gate check.
    todo = pr.dedupe_claimable(requests)
    duplicates = pr.superseded_duplicates(requests)
    for r in duplicates:
        log(f"  WARNING request {r.request_id} (row {r.row_hint}) is a "
            f"duplicate of one already being worked for {r.temp_ref}. "
            f"NOT claimed. Two appends, one publication.")
    for request_id, rows in pr.duplicate_request_ids(requests).items():
        log(f"  WARNING request id {request_id} appears on "
            f"{len(rows)} rows ({', '.join(str(r.row_hint) for r in rows)})"
            f" - concurrent writers. One is worked; the rest are not.")

    summary = {"read": len(requests), "claimable": len(todo),
               "superseded_duplicates": len(duplicates),
               "stale_processing": len(stale), "unknown_state": len(unknown),
               "outcomes": {}}
    if not todo:
        return summary

    # The team's OWN configuration, so approving a publisher for one
    # team does not approve them for the other.
    pilot = tq.load_pilot_config(path=PROFILE.config_file,
                                 overlay=PROFILE.overlay_path)
    queue, board, sheets = dw.build_dependencies(cfg, live=live,
                                                 fixture=False)

    for req in todo:
        log(f"  claiming {req.request_id} ({req.temp_ref}, "
            f"by {req.requested_by or 'unknown'})")
        tab.update(req, state=pr.PROCESSING, worker_run=run_id,
                   attempts=req.attempts + 1,
                   processed_at=now.isoformat(timespec="seconds"),
                   detail="claimed by the local worker")
        try:
            outcome = process_one(req, tab=tab, queue=queue, board=board,
                                  sheets=sheets, pilot=pilot, live=live,
                                  run_id=run_id, audit=audit, now=now)
        except Exception as exc:                  # noqa: BLE001
            outcome = pr.Outcome(
                pr.FAILED,
                f"the worker raised {type(exc).__name__}: {exc}. Whether a "
                f"task was created is UNKNOWN - check source_ref "
                f"{PROFILE.queue_ref_prefix}{req.temp_ref} before "
                f"retrying.")
            audit.write({"event": "publish_request_worker_error",
                         "request_id": req.request_id,
                         "temp_ref": req.temp_ref,
                         "error": f"{type(exc).__name__}: {exc}"})

        tab.update(req, state=outcome.state, bp_ref=outcome.bp_ref,
                   processed_at=datetime.now(SL).isoformat(timespec="seconds"),
                   detail=outcome.detail)
        summary["outcomes"][outcome.state] = \
            summary["outcomes"].get(outcome.state, 0) + 1
        log(f"    -> {outcome.state}"
            + (f"  {outcome.bp_ref}" if outcome.bp_ref else "")
            + f"  {outcome.detail[:110]}")
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def print_status(cfg) -> int:
    # The team's OWN configuration. Reading the default file here
    # reported `approved publishers ['Utharsika']` on a `--team dm`
    # run - the exact cross-team leak the profile exists to stop, and
    # in the one place an operator looks to decide whether DM may
    # publish.
    pilot = tq.load_pilot_config(path=PROFILE.config_file,
                                 overlay=PROFILE.overlay_path)
    approved = [p.label for p in tq.authorised_publishers(pilot)]
    print(f"{PROFILE.team.display_name.upper()} PUBLISH REQUEST WORKER "
          f"- STATUS\n")
    print(f"  request tab        {pr.TAB!r}")
    print(f"  poll floor         {MIN_INTERVAL}s (default {DEFAULT_INTERVAL}s)")
    print(f"  log                {LOG}")
    print(f"  heartbeat          {HEARTBEAT}")
    print(f"  spreadsheet id     {'set' if cfg.spreadsheet_id else 'NOT SET'}")
    print(f"  database dsn       {'set' if cfg.dsn else 'NOT SET'}")
    print(f"  writes permitted   {cfg.writes_permitted}")
    print(f"  approved publishers {approved or 'NONE'}")

    # A publisher with no registered Google account cannot click
    # Publish, whatever their approval says - the button's own gate
    # refuses an address it cannot account for. An operator has to be
    # able to see that here rather than discover it from a refusal.
    print("\n  PUBLISH BUTTON - registered Google accounts")
    for p in pilot.publishers:
        if not p.authorised:
            continue
        print(f"    {p.label:<12} "
              + (f"{len(p.session_emails)} account(s) registered"
                 if p.session_emails
                 else "NO ACCOUNT REGISTERED - approved for the scheduled "
                      "passes, refused at the button"))
    if not approved:
        print("    (no approved publisher, so no account can publish)")

    print("\n  BLOCKERS on live publishing")
    blockers = cfg.blockers()
    for b in blockers:
        print(f"    - {b}")
    if not blockers:
        print("    none")
    print("\n  The 17:45 and 08:30 schedules are independent of this worker "
          "and keep running.")
    print(f"  team                 {PROFILE.team_key}")
    print(f"  Shared idempotency key: source_ref = "
          f"{PROFILE.queue_ref_prefix}<Task ID>")
    print(f"  owner_bot            {PROFILE.bot}")
    print(f"  log                  {LOG}")
    return OK if not blockers else BLOCKED


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true", help="one pass, then exit")
    ap.add_argument("--live", action="store_true",
                    help="permit submission; needs the delivery config too")
    ap.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--setup-tab", action="store_true",
                    help=f"create the {pr.TAB!r} tab")
    ap.add_argument("--config")
    ap.add_argument("--team", default=pp.DEFAULT_TEAM_KEY,
                    choices=sorted(pp.load_profiles()),
                    help=f"which team to publish for (default "
                         f"{pp.DEFAULT_TEAM_KEY}). Selects the source_ref "
                         f"namespace, the owner_bot, the publisher "
                         f"approvals, the log and the heartbeat.")
    args = ap.parse_args(argv)

    # Before anything reads LOG or HEARTBEAT.
    try:
        use_profile(pp.get_profile(args.team))
    except pp.PublishProfileError as exc:
        print(f"blocked: {exc}")
        return MISUSE

    # The team's approvals travel WITH the config, so `blockers()` asks
    # whether THIS team has an approved publisher. Without it, a DM
    # worker was asking about Team 18 and naming team18_pilot.json in
    # the answer.
    try:
        cfg = dw.load_config(
            args.config or (None if args.team == pp.DEFAULT_TEAM_KEY
                            else str(PROFILE.team.delivery_file)),
            pilot_path=str(PROFILE.config_file),
            overlay_path=str(PROFILE.overlay_path),
            sources_path=str(PROFILE.team.sources_file))
    except dw.WorkerBlocked as exc:
        print(f"blocked: {exc}")
        return MISUSE

    if args.status:
        return print_status(cfg)

    interval = max(args.interval, MIN_INTERVAL)
    if args.interval < MIN_INTERVAL:
        log(f"interval raised to the {MIN_INTERVAL}s floor "
            f"(Sheets quota counts requests per minute)")

    try:
        tab = RequestTab(cfg.spreadsheet_id,
                         os.environ.get("EOD_GSHEETS_CRED_FILE"))
    except Exception as exc:                      # noqa: BLE001
        print(f"blocked: the spreadsheet could not be opened: "
              f"{type(exc).__name__}: {exc}")
        return BLOCKED

    if args.setup_tab:
        if not args.live:
            print(f"DRY RUN: would create the {pr.TAB!r} tab with columns:")
            for c in pr.COLUMNS:
                print(f"    {c}")
            print("\nRe-run with --live to create it.")
            return OK
        tab.create()
        print(f"created the {pr.TAB!r} tab with {len(pr.COLUMNS)} columns.")
        return OK

    if args.live and not cfg.writes_permitted:
        print("blocked: --live was given but the delivery config does not "
              "permit writes:")
        for b in cfg.blockers():
            print(f"    - {b}")
        print("\nNothing was polled. Fix the config or run without --live "
              "to see what would happen.")
        return BLOCKED

    run_id = f"{datetime.now(SL):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    audit = dw.AuditLog()
    mode = "LIVE" if args.live else "DRY RUN"
    log(f"worker starting: run={run_id} mode={mode} interval={interval}s")
    beat("starting", run=run_id, mode=mode)

    rc = OK
    try:
        while True:
            try:
                summary = one_pass(tab=tab, cfg=cfg, live=args.live,
                                   run_id=run_id, audit=audit)
                tab.heartbeat(run_id, mode, force=bool(
                    summary["claimable"] or summary["stale_processing"]))
                beat("idle", run=run_id, mode=mode, last_pass=summary)
                if summary["claimable"] or summary["stale_processing"]:
                    log(f"  pass: {summary}")
            except dw.WorkerBlocked as exc:
                log(f"  blocked: {exc}")
                beat("blocked", run=run_id, mode=mode, reason=str(exc))
                rc = BLOCKED
            except Exception as exc:              # noqa: BLE001
                log(f"  pass failed: {type(exc).__name__}: {exc}")
                beat("error", run=run_id, mode=mode,
                     error=f"{type(exc).__name__}: {exc}")
                rc = FAILED_RC
            if args.once:
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        log("worker stopped by the operator")
    finally:
        beat("stopped", run=run_id, mode=mode)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
