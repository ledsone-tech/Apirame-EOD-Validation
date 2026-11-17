"""
The two Central Task Queue schedules, 17:45 and 08:30, in one runner.

    python automation/run_queue_publisher.py --status
    python automation/run_queue_publisher.py --checkpoint 1745            # dry run
    python automation/run_queue_publisher.py --checkpoint 0830            # dry run
    python automation/run_queue_publisher.py --checkpoint 1745 --fixture  # no I/O
    python automation/run_queue_publisher.py --checkpoint 1745 --live     # refused today

Registered as, Monday to Friday, Asia/Colombo (this PC's local time):

    Team18_Central_Queue_Publisher_1745    17:45    the evening publish
    Team18_Central_Queue_Publisher_0830    08:30    the morning reconciliation

**17:45 - the evening publish.** Takes the queue rows that are validated,
submitted by an approved publisher and eligible, and submits each one
through `staging_ai.fn_task_submit` - the only sanctioned door. For each it
captures the real `post_id`, writes `BP-<post_id>` and `SYNCED` back to that
row of the Central Task Queue, and then reads the row back.

**08:30 - the morning reconciliation.** Read-only, always, whatever flags it
is given. It reconciles the evening's submissions, recovers any BP Ref
write-back that failed, reports whether each task reached its employee's My
Work sheet, and lists approved tasks still awaiting submission.

Both passes go through **one** idempotency gate, in one place:
`task_delivery.existing_submission`, keyed on
`source_ref = TEAM18-QUEUE-<TMP id>`. Before anything is submitted, that
key is looked up in `person_board_post`. A row that already produced a post
has its reference recovered instead; a row that produced two is reported for
a human and nothing is sent. A lookup that cannot run blocks the submission
rather than guessing - the unknown answer is never read as "nothing exists".
That is what makes "never insert the same task twice" a property of the code
and not a hope about timing.

Live publishing is **off**. `--live` needs all of: `enabled` true and
`approved_by` set in `~/.eod_secrets/team18_delivery.json`, an approved
publisher in `config/team18_pilot.json`, and the flag itself. Suman has not
given that approval, so the installed schedules carry no `--live` and the
runner refuses it. The 08:30 pass never writes to the database in any mode;
`--live` only lets it repair a BP Ref write-back in the queue sheet.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                     # noqa: E402
import sync_queue_to_board as sync               # noqa: E402
from collector import queue_reconcile as qr      # noqa: E402
from collector import task_delivery as td        # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import task_queue as tq           # noqa: E402

PUBLISH = "1745"
RECONCILE = "0830"
CHECKPOINTS = (PUBLISH, RECONCILE)

#: The scheduled names, so the installer, this runner and the tests cannot
#: drift apart.
TASK_NAMES = {
    PUBLISH: "Team18_Central_Queue_Publisher_1745",
    RECONCILE: "Team18_Central_Queue_Publisher_0830",
}

#: The trigger time of each, local (this PC runs Asia/Colombo).
TASK_TIMES = {PUBLISH: dtime(17, 45), RECONCILE: dtime(8, 30)}

#: The evening pass must not run before its cutoff. A publish at 11:00
#: would send the day's tasks hours early, and a 17:45 log line written at
#: 11:00 would misreport when it happened. The morning pass has no such
#: guard: reconciling earlier than 08:30 is read-only and harmless.
EARLIEST = {PUBLISH: dtime(17, 45)}

#: Exit codes. Distinct so Task Scheduler's "Last Run Result" is readable.
OK = 0
FAILED = 1
MISUSE = 2
BLOCKED = 3
TOO_EARLY = 4


def workday(d) -> bool:
    return d.weekday() < 5


# ---------------------------------------------------------------------------
# Eligibility - P3's "validated, explicitly approved, eligible"
# ---------------------------------------------------------------------------

def eligible_rows(rows: list[dict], *, cfg) -> tuple[list[dict], list[dict]]:
    """Split the queue into what may be published and what may not.

    "Eligible" is spelled out rather than implied, because this decides
    what reaches a real person:

    * the row has a usable Task ID (so a submission can be tied back to it);
    * its assignee is a Team 18 member in `config/team18_pilot.json`;
    * its Current Status is not one that closes the row;
    * its Sync Status is PENDING_SYNC;
    * its Publisher is explicitly approved - `task_queue.resolve_publisher`,
      which refuses a publisher whose identity mapping is unconfirmed
      (B-07) as well as one who is not named at all.

    The gate pre-flight (`task_delivery.preflight`) is the fifth test and
    runs inside `sync_one`, where its findings can be reported per task.
    """
    keep, skip = [], []
    for row in rows:
        temp_ref = str(row.get("temp_ref") or "").strip()
        staff_id = row.get("staff_id")
        status = str(row.get("queue_status") or "").strip().upper()
        sync_status = str(row.get("sync_status") or "").strip()
        reason = None
        if not ti.is_temp_ref(temp_ref):
            reason = "no usable Task ID"
        elif staff_id is None or not cfg.is_member(staff_id):
            reason = (f"{row.get('assignee_name') or 'the assignee'} is not a "
                      f"Team 18 member in the pilot config")
        elif status in qr.CLOSED_STATUSES:
            reason = f"the row reads {status}"
        elif sync_status and sync_status != ti.PENDING_SYNC:
            reason = f"Sync Status is {sync_status}, not {ti.PENDING_SYNC}"
        else:
            auth = tq.resolve_publisher(cfg, row.get("publisher_staff_id"))
            if not auth.allowed:
                reason = auth.reason
        if reason:
            skip.append({**row, "_skip_reason": reason})
        else:
            keep.append(row)
    return keep, skip


# ---------------------------------------------------------------------------
# The 17:45 pass
# ---------------------------------------------------------------------------

def run_publish(*, cfg: dw.WorkerConfig, queue, board, sheets, live: bool,
                audit: dw.AuditLog, now: datetime, lock=None):
    """Submit the eligible rows, capture the post id, write the BP Ref back."""
    pilot = tq.load_pilot_config()
    audit.write({"event": "publish_pass_started",
                 "checkpoint": PUBLISH, "at": now.isoformat(timespec="seconds"),
                 "dry_run": not live})
    all_rows = queue.rows()
    keep, skip = eligible_rows(all_rows, cfg=pilot)
    for row in skip:
        audit.write({"event": "not_eligible", "checkpoint": PUBLISH,
                     "temp_ref": row.get("temp_ref"),
                     "reason": row["_skip_reason"]})
    res = dw.run_pass(cfg=cfg, queue=_OnlyRows(queue, keep), board=board,
                      sheets=sheets, live=live, audit=audit, now=now,
                      lock=lock, max_attempts=cfg.max_attempts)
    return res, skip


class _OnlyRows(sync.QueueReader):
    """The real queue, narrowed to the rows eligibility already accepted.

    Write-backs pass straight through, so the BP reference still lands in
    the real sheet row, found by its Task ID.
    """

    def __init__(self, inner, rows):
        self._inner = inner
        self._rows = rows

    def rows(self, *, pending_only: bool = True):
        return [dict(r) for r in self._rows]

    def write_back(self, temp_ref, *, bp_ref, sync_status):
        return self._inner.write_back(temp_ref, bp_ref=bp_ref,
                                      sync_status=sync_status)


# ---------------------------------------------------------------------------
# The 08:30 pass
# ---------------------------------------------------------------------------

def run_reconcile(*, queue, board, sheets, audit: dw.AuditLog,
                  now: datetime, repair: bool = False) -> qr.ReconcileReport:
    """Reconcile last evening, and recover any missing BP Ref write-back.

    Never submits. `repair` permits the one write this pass can make: the
    BP Ref and Sync Status of a row whose task the database can prove. That
    is a correction to our own reporting column, not a task for anybody.
    """
    audit.write({"event": "reconcile_pass_started", "checkpoint": RECONCILE,
                 "at": now.isoformat(timespec="seconds"), "repair": repair})

    rows = queue.rows(pending_only=False)
    posts: dict[str, list[dict]] = {}
    lookup_failed = None
    for row in rows:
        key = qr.source_ref_for(str(row.get("temp_ref") or "").strip())
        if key in posts:
            continue
        try:
            posts[key] = board.find_by_source_ref(key)
        except NotImplementedError:
            lookup_failed = ("this board reader cannot search by source_ref, "
                             "so no submission can be confirmed")
            break
        except Exception as exc:                              # noqa: BLE001
            lookup_failed = f"{type(exc).__name__}: {exc}"
            break

    seen_sheets: dict = {}
    if sheets is not None:
        for row in rows:
            sid = row.get("staff_id")
            if sid is None or sid in seen_sheets:
                continue
            try:
                seen_sheets[sid] = sheets.sheet_for(sid)
            except Exception as exc:                          # noqa: BLE001
                seen_sheets[sid] = None
                audit.write({"event": "feed_read_failed", "staff_id": sid,
                             "error": f"{type(exc).__name__}: {exc}"})

    report = qr.reconcile(rows, posts_by_source_ref=posts,
                          sheets=seen_sheets, lookup_failed=lookup_failed)

    for f in report.rows:
        audit.write({"event": "reconciled", "checkpoint": RECONCILE,
                     "temp_ref": f.temp_ref, "staff_id": f.staff_id,
                     "state": f.state, "bp_ref": f.bp_ref,
                     "recoverable": f.recoverable_writeback,
                     "reason": f.reason[:300]})

    if repair:
        for f in report.recoverable():
            if not f.bp_ref:
                continue
            status = (ti.SYNCED if f.state in (qr.DELIVERED, qr.AWAITING_FEED,
                                               qr.FEED_UNREADABLE)
                      else ti.SYNC_FAILED)
            try:
                queue.write_back(f.temp_ref, bp_ref=f.bp_ref,
                                 sync_status=status)
                audit.write({"event": "writeback_recovered",
                             "temp_ref": f.temp_ref, "bp_ref": f.bp_ref,
                             "sync_status": status})
            except Exception as exc:                          # noqa: BLE001
                audit.write({"event": "writeback_recovery_failed",
                             "temp_ref": f.temp_ref, "bp_ref": f.bp_ref,
                             "error": f"{type(exc).__name__}: {exc}"})

    audit.write({"event": "reconcile_pass_finished", "counts": report.counts(),
                 "rows_seen": len(report.rows),
                 "recoverable": len(report.recoverable()),
                 "awaiting_submission": len(report.awaiting_submission()),
                 "needs_human": len(report.needs_human()),
                 "delivered": report.delivered()})
    return report


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_reconcile(report: qr.ReconcileReport) -> None:
    print("\nQUEUE ROWS")
    if not report.rows:
        print("  no identified rows on the Central Task Queue tab")
    cols = ["Queue Task ID", "Staff ID", "BP Ref", "State", "Recoverable"]
    widths = [14, 9, 12, 20, 12]
    print("  " + " ".join(c.ljust(w) for c, w in zip(cols, widths)) + "Reason")
    print("  " + " ".join("-" * w for w in widths) + "-" * 50)
    for f in report.rows:
        row = f.as_row()
        print("  " + " ".join(str(row[c])[:w].ljust(w)
                              for c, w in zip(cols, widths))
              + row["Reason"][:60])
    print(f"\n  counts: {report.counts()}")
    print(f"  BP Ref write-backs to recover : "
          f"{[f.temp_ref for f in report.recoverable()] or 'none'}")
    print(f"  approved, awaiting submission : "
          f"{[f.temp_ref for f in report.awaiting_submission()] or 'none'}")
    print(f"  needs a human                 : "
          f"{[f.temp_ref for f in report.needs_human()] or 'none'}")
    print(f"  delivered (sheet-verified)    : "
          f"{report.delivered() or 'none'}")
    if report.feeds:
        print("\nEMPLOYEE FEEDS")
        for f in report.feeds:
            print(f"  {str(f['Staff ID']):<6} {f['Employee'][:18]:<18} "
                  f"{f['Feed']:<20} tasks={f['Tasks On Sheet']} "
                  f"{str(f['Detail'])[:40]}")


def print_status(cfg: dw.WorkerConfig) -> int:
    print("TEAM 18 CENTRAL QUEUE PUBLISHER - STATUS\n")
    for cp in CHECKPOINTS:
        print(f"  {TASK_NAMES[cp]:<36} {TASK_TIMES[cp].strftime('%H:%M')} "
              f"Mon-Fri Asia/Colombo")
    print()
    print(f"  config            {cfg.source}")
    print(f"  enabled           {cfg.enabled}")
    print(f"  approved_by       {cfg.approved_by or '(nobody)'}")
    print(f"  spreadsheet_id    {'set' if cfg.spreadsheet_id else 'not set'}")
    print(f"  dsn               {'set' if cfg.dsn else 'not set'}")
    print(f"  writes permitted  {cfg.writes_permitted} "
          f"(and --live is still required)")
    print()
    print("  IDEMPOTENCY (shared by both schedules)")
    print(f"    key            source_ref = "
          f"{qr.source_ref_for('<TMP id>')}")
    print(f"    checked by     task_delivery.existing_submission, before "
          f"every submission")
    print(f"    unknown answer blocks the submission "
          f"({td.DUPLICATE_UNPROVEN})")
    print()
    blockers = cfg.blockers()
    if blockers:
        print("  BLOCKERS on live publishing")
        for b in blockers:
            print(f"    - {b}")
    else:
        print("  no blockers: a --live 17:45 pass would write to production")
    print()
    pubs = tq.authorised_publishers(tq.load_pilot_config())
    print(f"  approved publishers: {[p.label for p in pubs] or 'none'}")
    return OK if not blockers else BLOCKED


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", choices=CHECKPOINTS,
                    help="1745 to publish, 0830 to reconcile")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--live", action="store_true",
                    help="permit writes; needs enabled + approved_by too")
    ap.add_argument("--fixture", action="store_true",
                    help="run against the in-memory queue and fake gate")
    ap.add_argument("--config", help="override the config path")
    ap.add_argument("--force", action="store_true",
                    help="run the 17:45 pass before its cutoff (dry run only)")
    args = ap.parse_args(argv)

    try:
        cfg = dw.load_config(args.config)
    except dw.WorkerBlocked as exc:
        print(f"blocked: {exc}")
        return MISUSE

    if args.status or not args.checkpoint:
        return print_status(cfg)

    cp = args.checkpoint
    now = datetime.now(SL)
    audit = dw.AuditLog()

    if not workday(now.date()):
        print(f"{now:%Y-%m-%d} is not a working day (Mon-Fri). Nothing run.")
        audit.write({"event": "pass_skipped", "checkpoint": cp,
                     "reason": "not a working day"})
        return OK

    earliest = EARLIEST.get(cp)
    if earliest and now.timetz().replace(tzinfo=None) < earliest:
        if args.live:
            print(f"REFUSED: it is {now:%H:%M} and the {cp} pass must not "
                  f"publish before {earliest:%H:%M}. A task sent now would "
                  f"reach the employee hours early and the run would be "
                  f"logged as the {cp} pass.")
            audit.write({"event": "pass_refused", "checkpoint": cp,
                         "reason": f"before the {earliest:%H:%M} cutoff"})
            return TOO_EARLY
        if not args.force:
            print(f"it is {now:%H:%M}, before the {earliest:%H:%M} cutoff. "
                  f"Pass --force to dry-run it anyway.")
            return TOO_EARLY

    if args.live and cp == RECONCILE:
        print("note: the 08:30 pass never submits. --live only permits it to "
              "repair a BP Ref write-back in the queue sheet.")

    try:
        queue, board, sheets = dw.build_dependencies(
            cfg, live=args.live and cp == PUBLISH, fixture=args.fixture)
    except dw.WorkerBlocked as exc:
        print(f"blocked: {exc}")
        audit.write({"event": "pass_blocked", "checkpoint": cp,
                     "reason": str(exc)})
        return BLOCKED

    if cp == RECONCILE:
        # The morning needs to read task rows even in a dry pass, and the
        # dry-pass board refuses every call on purpose. With no approval to
        # write, read-only access is all it gets.
        if not args.fixture:
            if not cfg.dsn:
                print("blocked: no task-database connection configured, so "
                      "last evening's submissions cannot be confirmed")
                audit.write({"event": "pass_blocked", "checkpoint": cp,
                             "reason": "no dsn"})
                return BLOCKED
            board = _ReadOnlyBoard(cfg.dsn)
            sheets = dw._MyWorkSheets()
        report = run_reconcile(queue=queue, board=board, sheets=sheets,
                               audit=audit, now=now,
                               repair=bool(args.live))
        print(f"RECONCILE 08:30 at {now:%Y-%m-%d %H:%M %Z}"
              + ("  (fixture)" if args.fixture else "")
              + ("  (repairing write-backs)" if args.live else "  (read-only)"))
        print_reconcile(report)
        print(f"\n  audit: {audit.path}")
        if not args.live:
            print("\nRead-only pass: nothing was submitted and no sheet cell "
                  "was written.")
        return OK if report.clean else BLOCKED

    res, skipped = run_publish(cfg=cfg, queue=queue, board=board,
                               sheets=sheets, live=args.live, audit=audit,
                               now=now)
    mode = ("LIVE" if args.live else
            "FIXTURE" if args.fixture else "DRY RUN")
    print(f"PUBLISH 17:45 {mode} at {now:%Y-%m-%d %H:%M %Z}")
    print(f"  eligible rows        : {res.rows_seen}")
    print(f"  skipped, not eligible: {len(skipped)}")
    for row in skipped:
        print(f"      {str(row.get('temp_ref') or '(no id)'):<14} "
              f"{row['_skip_reason'][:80]}")
    if res.skipped:
        print(f"  skipped: {res.skipped}")
        return OK
    if res.error:
        print(f"  failed: {res.error}")
        return FAILED
    for r in res.results:
        flag = " [RECOVERED]" if r.recovered else ""
        if r.writeback == sync.WRITEBACK_FAILED:
            flag += " [WRITE-BACK FAILED]"
        print(f"  {r.temp_ref:<14} {r.state:<16}{flag} {r.reason[:70]}")
    print(f"  counts: {res.counts()}")
    print(f"  delivered (sheet-verified): {res.delivered or 'none'}")
    print(f"  audit: {audit.path}")
    if not args.live:
        print("\nDry run: nothing was submitted and no sheet cell was "
              "written.")
    return OK


class _ReadOnlyBoard(sync.BoardWriter):
    """Reads `person_board_post`; cannot submit at all.

    The morning pass has no business writing to the database, so it is
    handed a reader whose `submit` raises rather than one with writes
    merely switched off.
    """

    def __init__(self, dsn: str):
        self.dsn = dsn
        self._conn = None

    def connection(self):
        if self._conn is None:
            import psycopg
            self._conn = psycopg.connect(self.dsn)
            # Belt and braces: the session itself refuses writes.
            with self._conn.cursor() as cur:
                cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION "
                            "READ ONLY")
            self._conn.commit()
        return self._conn

    def submit(self, sub):
        raise AssertionError(
            "the 08:30 reconciliation tried to submit a task; it must never "
            "write to person_board_post")

    def _query(self, sql: str, params: dict) -> list[dict]:
        from collector import sources
        sources.assert_read_only(sql)
        conn = self.connection()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]

    def read_task(self, post_id):
        rows = self._query(td.VERIFY_SAVED_SQL, {"post_id": int(post_id)})
        return rows[0] if rows else None

    def find_by_source_ref(self, source_ref):
        return self._query(td.FIND_BY_SOURCE_REF_SQL,
                           {"source_ref": str(source_ref)})


if __name__ == "__main__":
    raise SystemExit(main())
