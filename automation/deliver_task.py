"""
Pre-flight and verify a Central Task Queue task on its way to a My Work sheet.

    python automation/deliver_task.py --template > task.json
    python automation/deliver_task.py --preflight task.json
    python automation/deliver_task.py --matrix --from-dir <my work csv dir>
    python automation/deliver_task.py --submit task.json      # refused

What each mode does
-------------------
`--preflight` checks a draft against the Prime gate's own rules and prints
the exact `fn_task_submit` call it would make. Nothing is written.

`--matrix` builds the five-employee delivery matrix: for each Team 18
member it reports how far a test task could get, and what blocks the next
step. With `--from-dir` it reads the employees' sheets so the SHEET_VISIBLE
column is answered from their real sheets rather than assumed.

`--submit` is refused. `staging_ai.fn_task_submit` writes to production
`person_board_post`, and a successfully delivered task appears on a real
employee's My Work sheet. That needs explicit approval, so the refusal
prints the approval checklist instead.

Exit codes: 0 ok, 1 the draft would be held, 2 setup or usage error,
3 refused for want of approval.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import task_delivery as td        # noqa: E402
from collector import task_queue as tq           # noqa: E402

SOURCES = ROOT / "config" / "team18_mywork_sources.json"

TEMPLATE = {
    "staff_id": "<one of 85, 122, 136, 325, 356>",
    "text": "<the task line the employee sees: start with an action verb>",
    "detail": "<at least 80 characters: what was found, what it costs or "
              "unlocks, and why this person>",
    "priority": "TASK",
    "due_on": (date.today() + timedelta(days=1)).isoformat(),
    "value_gbp_week": None,
    "objective": "OBJ-1",
    "objective_how": "<at least 20 characters saying how it saves time or "
                     "raises value per hour>",
    "bot": "TEAM18_QUEUE",
    "source_ref": "TEAM18-QUEUE-<your reference>",
    "_publisher_staff_id": "<Sathees, Utharsika or MD - checked separately>",
}


def load_roster() -> dict[int, str]:
    data = json.loads(SOURCES.read_text(encoding="utf-8"))
    return {s["staff_id"]: s["employee"] for s in data["sources"]}


def do_preflight(draft: dict, roster: dict[int, str]) -> int:
    cfg = tq.load_pilot_config()

    # The publisher is a separate gate from the task's content.
    publisher = draft.get("_publisher_staff_id")
    auth = tq.resolve_publisher(
        cfg, publisher if isinstance(publisher, int) else None)
    print("PUBLISHER")
    print(f"  {'ALLOWED' if auth.allowed else 'REFUSED'}: {auth.reason}")
    print()

    pf = td.preflight(draft, roster=roster)
    print("PRIME GATE PREFLIGHT")
    if not pf.findings:
        print("  no blocking finding")
    for f in pf.findings:
        mark = "BLOCKS" if f.blocking else "warns"
        print(f"  {mark} {f.rule}: {f.detail}")
    print()
    if pf.needs_live_check:
        print("NEEDS A LIVE DATABASE CHECK (cannot be settled offline)")
        for n in pf.needs_live_check:
            print(f"  - {n}")
        print()

    if pf.submission:
        print("THE CALL THIS WOULD MAKE")
        print(f"  {pf.submission.call_sql()}")
        print()
        print("  parameters:")
        for k, v in sorted(pf.submission.params().items()):
            shown = v if not isinstance(v, str) or len(v) <= 70 \
                else v[:67] + "..."
            print(f"    {k:<16} {shown!r}")
        print()

    verdict = "WOULD PASS" if (pf.ok and auth.allowed) else "WOULD NOT BE SENT"
    print(f"VERDICT: {verdict}")
    if not auth.allowed:
        print("  The content may be fine, but no publisher is authorised, so "
              "nothing may be submitted.")
    print("\nNothing was written. fn_task_submit was not called.")
    return 0 if (pf.ok and auth.allowed) else 1


def do_matrix(roster: dict[int, str], from_dir: Path | None) -> int:
    cfg = tq.load_pilot_config()
    sheets = {}
    if from_dir and from_dir.is_dir():
        sys.path.insert(0, str(ROOT / "automation"))
        import run_0900_mywork as runner
        for s in runner.read_all(from_dir, runner.load_sources()):
            sheets[s.staff_id] = s

    authorised = tq.authorised_publishers(cfg)
    matrix = td.DeliveryMatrix()

    for staff_id in sorted(roster):
        employee = roster[staff_id]
        sheet = sheets.get(staff_id)

        if not authorised:
            blocked = ("no approved publisher: Suman must confirm Sathees, "
                       "Utharsika or MD and record the approval")
            reason = ("the task can be composed and pre-flighted, but not "
                      "submitted")
            matrix.add(staff_id=staff_id, employee=employee, bp_ref=None,
                       state=td.CREATED, reason=reason, blocked_by=blocked)
            continue

        matrix.add(staff_id=staff_id, employee=employee, bp_ref=None,
                   state=td.CREATED,
                   reason="ready to submit", blocked_by="approval to write")

    print("FIVE-EMPLOYEE DELIVERY MATRIX")
    print()
    cols = ["Staff ID", "Employee", "Task ID", "CREATED", "SAVED",
            "FEED_PUBLISHED", "SHEET_VISIBLE", "FAILED", "Furthest State"]
    widths = [8, 24, 14, 8, 6, 15, 14, 7, 16]
    print("  " + " ".join(c.ljust(w) for c, w in zip(cols, widths)))
    print("  " + " ".join("-" * w for w in widths))
    for r in matrix.rows:
        print("  " + " ".join(str(r[c])[:w].ljust(w)
                              for c, w in zip(cols, widths)))
    print()
    print(f"  counts: {matrix.counts()}")
    print(f"  acknowledged as delivered: "
          f"{matrix.acknowledged() or 'none'}")
    print()

    print("WHAT EACH STATE WOULD REQUIRE")
    print("  CREATED         done - the queue validates a structured task "
          "and the preflight mirrors the Prime gate")
    print("  SAVED           needs approval to call "
          "staging_ai.fn_task_submit, which writes to production")
    print("  FEED_PUBLISHED  automatic once SAVED and not held: "
          "PERSON_SHEET_FEED runs about every 40 minutes")
    print("  SHEET_VISIBLE   verified by reading the intended employee's "
          "own My Work sheet - the only basis for an acknowledgement")
    print("  FAILED          a refused staff id, a guard trigger, a "
          "QUALITY_HOLD, or routing to the wrong employee")
    print()

    if sheets:
        print("FEED READABILITY RIGHT NOW (affects whether SHEET_VISIBLE "
              "could even be checked)")
        for staff_id in sorted(roster):
            s = sheets.get(staff_id)
            if s is None:
                print(f"  {roster[staff_id]:<24} no export supplied")
            else:
                print(f"  {roster[staff_id]:<24} {s.read_state:<16} "
                      f"{len(s.tasks)} rows")
        print()

    print("No task was submitted and no employee sheet was modified.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", action="store_true")
    ap.add_argument("--preflight", type=Path, metavar="TASK_JSON")
    ap.add_argument("--submit", type=Path, metavar="TASK_JSON",
                    help="refused; present so the refusal is explicit")
    ap.add_argument("--matrix", action="store_true")
    ap.add_argument("--from-dir", type=Path,
                    help="directory of My Work CSV exports, for --matrix")
    args = ap.parse_args(argv)

    if args.template:
        print(json.dumps(TEMPLATE, indent=2))
        return 0

    try:
        roster = load_roster()
    except (OSError, ValueError, KeyError) as exc:
        print(f"could not read {SOURCES.name}: {exc}")
        return 2

    if args.submit:
        print("REFUSED.\n")
        print("staging_ai.fn_task_submit writes a row to production "
              "person_board_post, and a task that passes the gate appears "
              "on a real employee's My Work sheet within about 40 minutes. "
              "That needs explicit approval.\n")
        print("Before a first submission, these must all be true:")
        print("  1. Suman has confirmed a publisher identity and the "
              "approval is recorded in config/team18_pilot.json")
        print("  2. Suman has approved writing to person_board_post through "
              "fn_task_submit from the Team 18 queue, with an agreed "
              "p_bot value so the rows are attributable")
        print("  3. The draft passes --preflight with no blocking finding")
        print("  4. The Q3 and Q20 live checks have been run")
        print("  5. One named employee has agreed to receive the test task")
        print("\nRun --preflight to see exactly what would be sent.")
        return 3

    if args.preflight:
        try:
            draft = json.loads(args.preflight.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"could not read the draft: {exc}")
            return 2
        return do_preflight(draft, roster)

    if args.matrix:
        return do_matrix(roster, args.from_dir)

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
