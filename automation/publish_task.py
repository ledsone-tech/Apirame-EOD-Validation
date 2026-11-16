"""
Publish a structured task into the Team 18 queue.

    python automation/publish_task.py --check-auth
    python automation/publish_task.py --from-json task.json --dry-run
    python automation/publish_task.py --template > task.json

This is the authorised task-creation front door (requirements section 5).
It validates a draft against every structured-task rule, resolves the
publisher, and emits the rows and audit event that would be written.

It cannot write to the database, by design and not by omission:

* the Route A extension table does not exist in any database yet - migration
  `04_Build/migrations/001_team18_task_ext.up.sql` is written and unapplied;
* none of the three named publishers is approved, so `--publish` refuses
  before it reaches any storage layer;
* `person_board_post` is a production table with twenty-five existing
  producers, and writing to it needs an authorisation nobody has given.

So the useful mode is `--dry-run`: it exercises the whole validation path
and prints exactly what would be stored and what would be rejected, with
reasons. That is what makes the rules reviewable before anything is live.

Exit codes: 0 accepted, 1 rejected, 2 setup or usage error, 3 not authorised.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
from collector import task_queue as tq           # noqa: E402

TEMPLATE = {
    "created_by_staff_id": "<the publisher's staff id: Sathees, Utharsika "
                           "or MD>",
    "assignee_staff_id": "<one of the five Team 18 staff ids>",
    "task_title": "<a short name for the task>",
    "task_description": "<what the person should actually do>",
    "deliverable": "<the specific output expected>",
    "acceptance_criteria": "<how anyone can check it is finished>",
    "priority_code": "P2",
    "priority_justification": "<required for P0 only>",
    "due_at": "2026-11-17T17:00:00+05:30",
    "assigned_at": "2026-11-17T09:00:00+05:30",
    "external_bp_ref": None,
}


def print_auth(cfg: tq.PilotConfig) -> int:
    """Who may publish today, and why the others may not."""
    print(f"Team {cfg.team_id} - authorised publishers\n")
    any_ok = False
    for p in cfg.publishers:
        if p.authorised:
            any_ok = True
            print(f"  AUTHORISED   {p.label} (staff {p.staff_id}), "
                  f"approved by {p.approved_by} on {p.approved_at}")
        else:
            who = (f"staff {p.staff_id}" if p.staff_id
                   else (f"candidate staff {p.candidate_staff_id}"
                         if p.candidate_staff_id else "no staff record"))
            print(f"  BLOCKED      {p.label} ({who})")
            print(f"               resolution: {p.resolution}")
            print(f"               blocker:    {p.blocker}")
    print()
    if not any_ok:
        print("No publisher is authorised. Publishing is blocked until "
              "Suman confirms an identity and records an approval in "
              "config/team18_pilot.json (approved_by and approved_at).")
        return 3
    return 0


def describe(result: tq.ValidationResult, event: dict) -> None:
    if result.ok:
        print("ACCEPTED\n")
        print("Would be stored in staging_ai.ph_team18_task_ext as:\n")
        for k, v in sorted(result.normalised.items()):
            print(f"  {k:<24} {v}")
    else:
        print(f"{result.status}\n")
        print("The task was not enqueued. Fix these and resubmit:\n")
        for e in result.errors:
            print(f"  {e['field']:<24} {e['detail']}")
    print("\nAudit event that records the attempt:\n")
    print(json.dumps(event, indent=2, sort_keys=True))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check-auth", action="store_true",
                    help="list who may publish, and why the rest may not")
    ap.add_argument("--template", action="store_true",
                    help="print a blank task as JSON")
    ap.add_argument("--from-json", type=Path,
                    help="a draft task as JSON")
    ap.add_argument("--dry-run", action="store_true", default=True,
                    help="validate and show the result (the default)")
    ap.add_argument("--publish", action="store_true",
                    help="refused; present so the refusal is explicit")
    args = ap.parse_args(argv)

    if args.template:
        print(json.dumps(TEMPLATE, indent=2))
        return 0

    try:
        cfg = tq.load_pilot_config()
    except (OSError, ValueError, KeyError) as exc:
        print(f"could not read config/team18_pilot.json: {exc}")
        return 2

    if args.check_auth:
        return print_auth(cfg)

    if not args.from_json:
        ap.print_help()
        return 2

    try:
        draft = json.loads(args.from_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"could not read the draft: {exc}")
        return 2

    now = datetime.now(SL)
    result, event = tq.publish_task(draft, cfg, now=now)
    describe(result, event)

    if args.publish:
        print("\n--publish is refused. The Route A extension table has not "
              "been created in any database, and no publisher is approved. "
              "Nothing was written.")
        return 3

    print("\nDry run: nothing was written to any database.")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
