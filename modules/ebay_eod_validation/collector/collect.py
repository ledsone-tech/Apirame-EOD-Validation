"""The two daily checkpoints. Read-only.

  python -m collector.collect morning  [--workday YYYY-MM-DD]
  python -m collector.collect evening  [--workday YYYY-MM-DD]

morning (11:30 Asia/Colombo)  writes snapshots/<workday>/1130.json
                              then FREEZES snapshots/<workday>/baseline_1130.json
evening (17:55 Asia/Colombo)  writes snapshots/<workday>/1755.json
                              then compares it against that frozen baseline

Both snapshots are immutable: a rerun writes <name>.rerun-<n>.json beside the first
and leaves the original alone, so no evidence is ever destroyed by a repeat run.
The baseline is stricter still - it is written once and never rewritten, because
it is the only record of which tasks existed at the morning checkpoint.

The evening REFUSES TO RUN without a baseline (exit 3). Building one from the
evening board would report tasks assigned after 11:30 as morning assignments,
which is the specific falsification this design exists to prevent. A missing
baseline is a scheduler gap, never evidence about anybody's work.

11:30 Asia/Colombo is 06:00Z. Do not confuse it with the tasks' own `due_at`,
which is 11:30Z - that is the 17:00 Colombo deadline.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import baseline as bl
from . import reconcile as rc
from . import settings
from . import workday as wd
from .api_client import ApiError, DashboardClient, load_credentials

COLOMBO = ZoneInfo("Asia/Colombo")

#: Snapshot names, which are the checkpoint times. The evening checkpoint moved
#: from 17:45 to 17:55 on 2026-12-04, matching the approved EOD reporting cutoff
#: in config/ebay_pilot.json, so the job starts after the line it reports
#: against. Earlier files keep their own names: snapshots are never renamed, and
#: `captured_at_colombo` inside each one is the authoritative instant anyway.
#:
#: These names are LABELS. The cutoff that decides a verdict is read from the
#: approved config via collector.settings, never inferred from a file name.
MORNING_NAME = "1130"
EVENING_NAME = "1755"
#: Evening snapshot names this project has used, newest first, for reading back.
EVENING_NAMES = ("1755", "1745")
#: Derived files carry no time in their name. They are recomputable from the
#: snapshots, and a name that moves whenever the schedule moves is a name that
#: lies about older runs.
RECONCILIATION_FILE = "reconciliation_evening.json"
DETAILS_FILE = "details_evening.json"
ROOT = Path(__file__).resolve().parent.parent
SNAPSHOTS = ROOT / "snapshots"


def now_colombo() -> datetime:
    return datetime.now(COLOMBO)


def snapshot_path(workday: str, name: str) -> Path:
    folder = SNAPSHOTS / workday
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("%s.json" % name)
    if not target.exists():
        return target
    n = 2
    while (folder / ("%s.rerun-%d.json" % (name, n))).exists():
        n += 1
    return folder / ("%s.rerun-%d.json" % (name, n))


def run(checkpoint: str, workday: str | None, *,
        no_freeze: bool = False) -> int:
    started = now_colombo()
    workday = workday or started.date().isoformat()
    name = MORNING_NAME if checkpoint == "morning" else EVENING_NAME
    folder = SNAPSHOTS / workday

    # The evening's precondition is checked BEFORE logging in, so a missed
    # morning run costs neither a session nor a rate-limited login attempt.
    if checkpoint == "evening":
        try:
            frozen = bl.load(folder)
        except bl.MissingBaseline as exc:
            print("BLOCKED: %s" % exc, file=sys.stderr)
            return 3

    client = DashboardClient()
    try:
        me = client.login(load_credentials())
    except FileNotFoundError as exc:
        print("BLOCKED: %s" % exc, file=sys.stderr)
        return 2
    except ApiError as exc:
        print("BLOCKED: login refused (%s). The endpoint is rate-throttled - do not retry in a loop."
              % exc, file=sys.stderr)
        return 2

    role = me.get("role")
    print("authenticated as role=%s" % role)
    if role not in ("ADMIN", "SUPERADMIN"):
        print("BLOCKED: /lod/admin/tasks needs Admin or Super Admin; this account is %s." % role,
              file=sys.stderr)
        client.logout()
        return 2

    try:
        tasks, envelope = client.collect(client.all_tasks_page, workday=workday)
        attempts, attempts_envelope = client.collect(
            client.update_logs_page, date_from=workday, date_to=workday
        )
    except ApiError as exc:
        print("FAILED: %s payload=%r" % (exc, exc.payload), file=sys.stderr)
        client.logout()
        return 1
    finally:
        pass

    client.logout()

    payload = {
        "checkpoint": checkpoint,
        "workday": workday,
        "captured_at_colombo": started.isoformat(),
        "captured_at_utc": started.astimezone(ZoneInfo("UTC")).isoformat(),
        "api_base": client.base,
        "collected_by_role": role,
        "task_count": len(tasks),
        "task_summary": envelope.get("summary"),
        "update_log_count": len(attempts),
        "tasks": tasks,
        "update_logs": attempts,
        "eod_submissions": None,
        "eod_note": (
            "The eBay Dashboard records no end-of-day submission. This key is null by design "
            "and must never be filled from CHANGE_DETECTED, COMPLETED or WORK_SUBMITTED."
        ),
    }

    target = snapshot_path(workday, name)
    target.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("wrote %s  (%d tasks, %d update logs)" % (target, len(tasks), len(attempts)))
    if "rerun" in target.name:
        print("note: the original snapshot was preserved; this run was written beside it.")

    if checkpoint == "morning":
        if no_freeze:
            # Capturing early is harmless - snapshots are additive - but
            # FREEZING early is not: the baseline is written once, so an early
            # freeze would make the 11:30 run a no-op and every task assigned
            # between now and 11:30 would read as a late addition.
            groups = wd.split(payload["tasks"], payload["workday"])
            print("assignment split: %d new today, %d carried, %d unknown" % (
                len(groups[wd.NEW_TODAY]), len(groups[wd.CARRIED]),
                len(groups[wd.UNKNOWN])))
            print("--no-freeze: the baseline was NOT written. The 11:30 run "
                  "still owns it.")
            return 0
        return _freeze(folder, payload)
    return _compare(folder, frozen, payload, started, target)


def _freeze(folder: Path, payload: dict) -> int:
    """Pin the morning's task ids. A second run reports and changes nothing."""
    groups = wd.split(payload["tasks"], payload["workday"])
    print("assignment split: %d new today, %d carried, %d unknown" % (
        len(groups[wd.NEW_TODAY]), len(groups[wd.CARRIED]), len(groups[wd.UNKNOWN])))
    for tid in groups[wd.UNKNOWN]:
        print("  UNKNOWN %s: %s" % (tid, groups["reasons"][str(tid)]["reason"]))

    try:
        record = bl.freeze(folder, payload)
    except FileExistsError as exc:
        # Idempotent on purpose: the second run of a day is a no-op, not a failure.
        print("baseline already frozen - left untouched: %s" % exc)
        return 0
    except bl.TooEarly as exc:
        # The StartWhenAvailable catch-up path. Both scheduled jobs restart a
        # missed trigger when the PC comes up, which on 2026-12-07 ran the
        # morning job at 08:34 and froze a baseline three hours before its
        # checkpoint. The capture is kept - snapshots are additive and this one
        # is real - and the baseline is left for the run that owns it.
        print("baseline NOT frozen: %s" % exc)
        print("  this is the missed-trigger catch-up path, not a failure: the "
              "snapshot above is saved and the checkpoint's own run will "
              "freeze the baseline from the board as it stands then.")
        return 0
    print("froze %s  (%d task ids)" % (bl.path(folder), len(record["task_ids"])))
    return 0


def _compare(folder: Path, frozen: dict, payload: dict, started,
             snapshot_file: Path) -> int:
    """Judge the frozen ids against the evening board."""
    # The APPROVED reporting cutoff for this workday, not the instant this run
    # started. A job that fires late (or a rerun days later) must not move the
    # line it judges people against; collector.settings refuses rather than
    # defaults if that value is missing or unapproved.
    cutoff = settings.reporting_cutoff_at(payload["workday"])
    result = rc.compare(frozen, payload["tasks"], checkpoint_at=cutoff)
    out = folder / RECONCILIATION_FILE
    out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")

    totals = result["totals"]
    print("reporting cutoff %s (approved %s); task deadline from each task's own due_at"
          % (result["reporting_cutoff_colombo"],
             settings.describe()["approved_at"]))
    print("reconciled %d baseline task(s) against the evening board" % totals["baseline_tasks"])
    print("  completed %d  (on time %d, late %d, timing unknown %d)" % (
        totals["completed"], totals["completed_on_time"],
        totals["completed_late"], totals["completed_timing_unknown"]))
    print("  submitted %d  in progress %d  not started %d  on hold %d" % (
        totals["submitted_not_completed"], totals["in_progress"],
        totals["not_started"], totals["on_hold"]))
    scope = result["scope"]
    print("  workday scope %d task(s): %d new today, %d carried over, %d late added"
          % (scope["workday_tasks"], scope["new_today"], scope["carried_over"],
             scope["late_added"]))
    print("  closed not by employee %d  source error %d  unrecognised state %d" % (
        totals["closed_not_by_employee"], totals["source_error"],
        totals["unrecognised_state"]))
    if result["late_additions"]:
        print("  %d late addition(s) NOT scored: %s" % (
            len(result["late_additions"]),
            ", ".join(str(i) for i in result["late_additions"])))
    if result["vanished"]:
        print("  %d baseline task(s) absent from the evening board: %s" % (
            len(result["vanished"]), ", ".join(str(i) for i in result["vanished"])))
    print("wrote %s" % out)

    # The Activity & EOD tab needs the before/after `diff`, which lives only in
    # GET /lod/tasks/{id}. Fetch it for the FROZEN BASELINE IDS ONLY: carried-over
    # tasks are not today's assignments and must not reach that tab.
    from . import evidence                                    # noqa: PLC0415
    # The whole workday scope: the frozen board plus anything that arrived after
    # 11:30. Fetching only the new tasks left carried-over work with no evidence
    # row at all, which is most of the board.
    scope = {int(i) for i in frozen["task_ids"]}
    scope |= {int(i) for i in result.get("late_additions", [])}
    rc_code = evidence.collect(str(snapshot_file), only=scope,
                               out_name=DETAILS_FILE)
    if rc_code != 0:
        print("evening evidence fetch returned %d; Activity & EOD will be skipped"
              % rc_code, file=sys.stderr)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="eBay EOD validation - read-only checkpoint collector")
    ap.add_argument("checkpoint", choices=["morning", "evening"])
    ap.add_argument("--workday", help="YYYY-MM-DD; defaults to today in Asia/Colombo")
    ap.add_argument("--no-freeze", action="store_true",
                    help="morning only: capture a snapshot but leave the "
                         "baseline to the real 11:30 run")
    args = ap.parse_args()
    return run(args.checkpoint, args.workday, no_freeze=args.no_freeze)


if __name__ == "__main__":
    raise SystemExit(main())
