"""
Run a Team 18 checkpoint: the 09:00 assignment QA or the 15:00 EOD check.

    python automation/run_checkpoint.py --checkpoint 0900 --fixture
    python automation/run_checkpoint.py --checkpoint 1500 --fixture
    python automation/run_checkpoint.py --checkpoint 1500 --date 2026-11-16

Safety, in the order it is enforced:

* **Dry run is the default and the only mode that works today.** `--live`
  exists but refuses to run: the Team 18 spreadsheet id is not configured,
  the escalation chain is unapproved, and no production job may be enabled
  from here. A dry run writes an HTML preview under 03_Data/ and a JSON
  result, and touches nothing else.
* **`--fixture` uses the synthetic dataset** in `collector/dev_fixture.py`.
  Without it the runner needs the read-only database connection, and it will
  say so plainly rather than inventing data.
* **Working-day calendar.** A weekend run exits SKIPPED_NOT_WORKDAY rather
  than producing a report nobody should read.
* **Idempotent run keys.** The key is (work date, checkpoint, team). A second
  run on the same key reuses the first run's escalation keys, so a repeat
  produces no second escalation - requirements T10. Keys are kept in a local
  JSON ledger during development; migration 001 provides the table for when
  a development database is approved.

Exit codes: 0 ok, 1 run failed, 2 setup or usage error, 3 skipped.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "03_Data"
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
from collector import checks_0900 as c09           # noqa: E402
from collector import checkpoints                  # noqa: E402
from collector import checks_1500 as c15           # noqa: E402
from collector import dev_fixture                  # noqa: E402
from collector import escalation as esc            # noqa: E402
from collector import feed_health as fh            # noqa: E402
from collector import sheets_team18 as sheets      # noqa: E402
from collector import task_queue as tq             # noqa: E402
from collector.task_identity import (              # noqa: E402
    TaskRecord, check_update_alignment, integrity_report)

#: Times from `config/team18_pilot.json`; keys unchanged, because they are
#: the run keys already written into every published archive row.
CFG = checkpoints.settings()
CHECKPOINTS = {"0900": ("ASSIGNMENT_0900", CFG.assignment_cutoff),
               "1500": ("EOD_1500", CFG.eod_deadline)}

LEDGER = DATA / "team18_checkpoint_runs.json"

OK = "OK"
FAILED = "FAILED"
SKIPPED_NOT_WORKDAY = "SKIPPED_NOT_WORKDAY"
SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"


class RunError(RuntimeError):
    """A run that must not publish. The message is safe to show."""


def run_key(work_date: str, checkpoint: str, team_id: int) -> str:
    """The idempotency key. Nothing about *this* run may enter it."""
    return f"{work_date}:{checkpoint}:T{team_id}"


# ---------------------------------------------------------------------------
# Run ledger (development stand-in for ph_team18_checkpoint_run)
# ---------------------------------------------------------------------------

def load_ledger(path: Path = LEDGER) -> dict:
    if not path.exists():
        return {"runs": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"runs": {}}


def save_ledger(ledger: dict, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, sort_keys=True),
                    encoding="utf-8")


def previous_run(ledger: dict, key: str) -> dict | None:
    return ledger.get("runs", {}).get(key)


def record_run(ledger: dict, key: str, payload: dict) -> dict:
    prev = ledger.setdefault("runs", {}).get(key, {})
    attempt = int(prev.get("attempt", 0)) + 1
    merged = {**prev, **payload, "attempt": attempt,
              "escalation_keys": sorted(
                  set(prev.get("escalation_keys", []))
                  | set(payload.get("escalation_keys", [])))}
    ledger["runs"][key] = merged
    return merged


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

@dataclass
class CheckpointResult:
    run_key: str
    work_date: str
    checkpoint: str
    status: str
    started_at: str
    finished_at: str | None = None
    attempt: int = 1
    people_checked: int = 0
    tasks_checked: int = 0
    escalations_raised: int = 0
    escalations_suppressed: int = 0
    preview_path: str | None = None
    error: str | None = None
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def workday(d: date) -> bool:
    return d.weekday() < 5


def auto_work_date(now: datetime) -> date:
    """Today if it is a working day, else the previous working day."""
    d = now.date()
    while not workday(d):
        d = date.fromordinal(d.toordinal() - 1)
    return d


def build_reports(cfg: tq.PilotConfig, data: dict, *, checkpoint: str,
                  work_date: str, at: datetime, health: dict,
                  policy: c09.AssignmentPolicy | None = None):
    """Run whichever checkpoint was asked for."""
    tasks_by_staff = data["tasks_by_staff"]
    if checkpoint == "ASSIGNMENT_0900":
        report = c09.run_assignment_check(
            tasks_by_staff, cfg, work_date=work_date, at=at, health=health,
            policy=policy or c09.AssignmentPolicy(),
            declarations=data.get("declarations"))
        return report, None
    records = [
        TaskRecord(post_id=int(t["post_id"]), staff_id=t["assignee_staff_id"])
        for t in data["tasks"]]
    integrity = integrity_report(
        records, updates=data.get("updates"), raw_rows=None)
    report = c15.reconcile(
        tasks_by_staff, cfg, work_date=work_date, cutoff=at, health=health,
        integrity=integrity, snapshot_id=data.get("snapshot_id"))
    return None, report


def run(checkpoint_arg: str, *, cfg: tq.PilotConfig, work_date: str,
        now: datetime, data: dict, live: bool = False,
        ledger_path: Path = LEDGER,
        policy: c09.AssignmentPolicy | None = None) -> CheckpointResult:
    name, at_time = CHECKPOINTS[checkpoint_arg]
    key = run_key(work_date, name, cfg.team_id)
    started = now.isoformat(timespec="seconds")
    wd = date.fromisoformat(work_date)

    ledger = load_ledger(ledger_path)
    prev = previous_run(ledger, key)

    if not workday(wd):
        result = CheckpointResult(
            run_key=key, work_date=work_date, checkpoint=name,
            status=SKIPPED_NOT_WORKDAY, started_at=started,
            finished_at=now.isoformat(timespec="seconds"),
            detail={"reason": f"{work_date} is not a working day"})
        record_run(ledger, key, result.as_dict())
        save_ledger(ledger, ledger_path)
        return result

    at = datetime.combine(wd, at_time, tzinfo=SL)
    health = data["health_0900" if checkpoint_arg == "0900" else "health_1500"]

    try:
        assignment, eod = build_reports(
            cfg, data, checkpoint=name, work_date=work_date, at=at,
            health=health, policy=policy)
    except Exception as exc:                       # noqa: BLE001
        result = CheckpointResult(
            run_key=key, work_date=work_date, checkpoint=name, status=FAILED,
            started_at=started,
            finished_at=now.isoformat(timespec="seconds"),
            error=f"{type(exc).__name__}: {exc}")
        record_run(ledger, key, result.as_dict())
        save_ledger(ledger, ledger_path)
        return result

    # Escalation. Seeding with the previous run's keys is what makes a
    # repeat run produce nothing new (T10).
    engine = esc.EscalationEngine(
        cfg, work_date=work_date, now=now,
        existing_keys=set((prev or {}).get("escalation_keys", [])))
    if assignment is not None:
        esc.route_assignment_report(assignment, engine)
    if eod is not None:
        esc.route_eod_report(eod, engine)

    tasks = data["tasks"]
    archive = {
        "Run key": key, "Work date": work_date, "Checkpoint": name,
        "Generated at": now.isoformat(timespec="seconds"),
        "Snapshot ID": data.get("snapshot_id") or "",
        "People": len(cfg.roster), "Tasks": len(tasks), "Status": OK,
        "Report link": "",
    }
    plan = sheets.build_write_plan(
        cfg=cfg, work_date=work_date, generated_at=now, tasks=tasks,
        assignment=assignment, eod=eod, escalations=engine.rows(),
        archive_row=archive, snapshot_id=data.get("snapshot_id"),
        checkpoint=name)

    DATA.mkdir(parents=True, exist_ok=True)
    preview = DATA / f"team18_{checkpoint_arg}_{work_date}.html"
    preview.write_text(sheets.render_preview(plan), encoding="utf-8")

    if live:
        raise RunError(
            "--live is refused. The Team 18 spreadsheet is not configured, "
            "the escalation chain has no approved recipients, and enabling "
            "a production write needs Suman's authorisation. The dry run "
            "has been written instead.")

    summary = engine.summary()
    result = CheckpointResult(
        run_key=key, work_date=work_date, checkpoint=name, status=OK,
        started_at=started, finished_at=now.isoformat(timespec="seconds"),
        people_checked=len(cfg.roster), tasks_checked=len(tasks),
        escalations_raised=summary["raised"],
        escalations_suppressed=summary["suppressed_duplicates"],
        preview_path=str(preview),
        detail={
            "counts": (assignment.counts() if assignment else eod.counts()),
            "totals": (assignment.totals() if assignment else eod.totals()),
            "escalation": summary,
            "tabs": plan.summary(),
        })
    merged = record_run(ledger, key, {
        **result.as_dict(),
        "escalation_keys": [r.dedupe_key for r in engine.records]})
    result.attempt = merged["attempt"]
    save_ledger(ledger, ledger_path)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", choices=sorted(CHECKPOINTS), required=True)
    ap.add_argument("--date", help="work date YYYY-MM-DD (Asia/Colombo)")
    ap.add_argument("--fixture", action="store_true",
                    help="use the synthetic development dataset")
    ap.add_argument("--live", action="store_true",
                    help="refused; present so the refusal is explicit")
    ap.add_argument("--require-assignment", action="store_true",
                    help="treat a member with no task at 09:00 as a finding "
                         "(the rule is not approved; Phase 0 Q6)")
    args = ap.parse_args(argv)

    now = datetime.now(SL)
    try:
        cfg = tq.load_pilot_config()
    except (OSError, ValueError, KeyError) as exc:
        print(f"could not read config/team18_pilot.json: {exc}")
        return 2

    work_date = args.date or auto_work_date(now).isoformat()

    if not args.fixture:
        print("No data source. This runner needs either --fixture (the "
              "synthetic development dataset) or a read-only connection to "
              "the task database, which is not wired into it yet.\n"
              "Nothing was read and nothing was written.")
        return 2

    data = dev_fixture.build(cfg, day=work_date)
    policy = c09.AssignmentPolicy(
        require_assignment_by_check_time=args.require_assignment)

    try:
        result = run(args.checkpoint, cfg=cfg, work_date=work_date, now=now,
                     data=data, live=args.live, policy=policy)
    except RunError as exc:
        print(f"refused: {exc}")
        return 2

    print(f"run key      {result.run_key}")
    print(f"status       {result.status}  (attempt {result.attempt})")
    if result.status == SKIPPED_NOT_WORKDAY:
        print(f"skipped      {result.detail.get('reason')}")
        return 3
    if result.status == FAILED:
        print(f"error        {result.error}")
        return 1
    print(f"people       {result.people_checked}")
    print(f"tasks        {result.tasks_checked}")
    print(f"counts       {result.detail['counts']}")
    print(f"escalations  raised {result.escalations_raised}, "
          f"suppressed as duplicates {result.escalations_suppressed}")
    print(f"             {result.detail['escalation']['by_state']}")
    print(f"preview      {result.preview_path}")
    print("nothing was written to Google, the database or any scheduler.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
