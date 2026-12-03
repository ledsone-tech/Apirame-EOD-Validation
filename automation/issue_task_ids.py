"""
Issue the Task ID for any Central Task Queue row that has none. P1.

    python automation/issue_task_ids.py --sheet-id <id>            # dry run
    python automation/issue_task_ids.py --sheet-id <id> --apply    # writes
    python automation/issue_task_ids.py --team dm --sheet-id <id>  # DM
    python automation/issue_task_ids.py --fixture                  # no I/O

A lead types a task into the queue. On Team 18 they must **not** type its
Task ID: a hand-typed id can be a duplicate, can be skipped, and tells you
nothing about when it was issued. So this issues it instead, and the Task ID
column is a protected column in the workbook for the same reason.

The namespace, and which team it belongs to, is NOT a literal here
--------------------------------------------------------------------
It was, and that is the defect this version fixes. `TEAM_ID` came from
`task_queue.load_pilot_config()`, which with no argument reads
`config/team18_pilot.json`, and `--team-id` was typed `int`. So the only id
this tool could format was `TMP-<number>-NNNN`: pointed at the Digital
Marketing workbook it would have stamped **Team 18 ids on DM rows**, and
`config/dm_pilot.json` has `team_id: null`, so the only other outcome was a
crash. Digital Marketing is a DEPARTMENT and has no team number at all.

`--team` now names a team key, and `collector.task_id_namespace` answers
with that team's own approved prefix and issuing mode, or refuses. There is
no default prefix, because the only one available to fall back on is the
other team's.

Two issuing modes, and the difference is a decision, not a flag
---------------------------------------------------------------
* **AUTOMATIC** (Team 18) - an empty Task ID cell is filled in by this tool.
* **MANUAL_ONLY** (Digital Marketing, `CONTRACT.md` §1.7) - every Task ID is
  typed by a human and **this tool writes no cell at all.** It still reads
  the whole tab and reports: a malformed id, a duplicate, another team's id,
  and a content row that is owed an id. That reporting is the entire value
  it adds to a manual queue, and it is weaker than issuing - a skipped
  sequence on a manual queue is a human error this tool names rather than
  prevents.

Which mode a team is in comes from that team's configuration file, not from
the command line, so a run cannot opt into writing cells on a queue whose
owner decided they would be typed by hand.

The three properties P1 asks for, and where each comes from:

* **automatic** - the lead fills in the task and leaves column A empty;
  this fills it, from `task_identity.plan_id_issue`.
* **unique** - the next id is the highest sequence already on the tab plus
  one. Never a row count, so deleting a row retires its id instead of
  letting the next task reuse it, and never a formula, so it cannot change
  when the sheet recalculates.
* **permanent** - a row that already has an id is never rewritten, whatever
  order the rows are in. Editing a row, sorting the tab, or running this
  again changes nothing. Re-running it is therefore safe, which is why the
  08:30 schedule can call it.

The write is one cell per new row, found by re-reading the Task ID column
rather than by the row number seen a moment earlier, so a sort between read
and write cannot put an id on the wrong task. A tab carrying the same id
twice is refused outright rather than added to.

This touches the queue tab's Task ID column and nothing else. It never
submits a task, never reads the database, and never touches an employee's
My Work sheet.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync               # noqa: E402
from collector import task_id_namespace as tin   # noqa: E402
from collector import task_id_sequence as tseq   # noqa: E402
from collector import task_identity as ti        # noqa: E402
from collector import team_profile as tp         # noqa: E402

#: The team this tool works on when nothing says otherwise. Team 18, which
#: is what every existing caller means: `run_queue_publisher.py` and the
#: 08:30 pass call `plan_from_intake` with no team.
DEFAULT_TEAM = tp.DEFAULT_TEAM_KEY

#: The queue columns that mean a row holds a real task rather than being a
#: leftover blank. Any one of them is enough.
CONTENT_COLUMNS = ("Assigned To", "Task Title", "Instructions",
                   "Deliverable", "Acceptance Criteria")


def rows_from_grid(headers: list[str], data: list[list[str]],
                   first_row: int) -> list[dict]:
    """The queue tab as the planner wants it: id, content, row hint."""
    def cell(row, name):
        if name not in headers:
            return ""
        i = headers.index(name)
        return str(row[i]).strip() if i < len(row) else ""

    out = []
    for offset, row in enumerate(data):
        out.append({
            "row_hint": first_row + offset,
            "temp_ref": cell(row, sync.GoogleQueueReader.COL_TASK_ID),
            "assignee": cell(row, "Assigned To"),
            "title": cell(row, "Task Title"),
            "detail": " ".join(cell(row, c) for c in
                               ("Instructions", "Deliverable",
                                "Acceptance Criteria")),
        })
    return out


#: The row fields `task_identity` reads to decide a row has content.
CONTENT_FIELDS = ("assignee", "title", "detail")


def namespace(team: str | None = None) -> tin.Namespace:
    """The team's approved Task ID namespace, or raise.

    One lookup, used by every entry point here, so a caller cannot reach
    the planner with a prefix the configuration never approved.
    """
    return tin.namespace(team or DEFAULT_TEAM)


def sequence_allocator(ns: tin.Namespace, rows: list[dict]):
    """The allocator for a team that has a high-water store, else None.

    Two steps, in this order, and the order is the point:

    1. **Observe** every id already on the tab, which raises the mark past
       anything a human typed. A lead who types `TMP-19-0010` has used
       0010, so the next automatic id must be 0011 - not 0002, which
       would collide the moment the counter caught up. This is what makes
       manual and automatic ONE sequence rather than two that eventually
       meet.
    2. Return a callable that **reserves** the next id, durably, under an
       exclusive lock, before any cell is written.

    Team 18 gets `None` and keeps taking the next id from the highest on
    the tab. Its behaviour is proven in production and this must not
    change it.

    One `reserve(1)` per row rather than one batch: a queue gains a
    handful of rows at a time, the lock is held for a few milliseconds,
    and per-row allocation means a failure part-way through leaves the
    rows before it correctly issued.
    """
    if not ns.uses_sequence_store:
        return None
    present = [str(r.get("temp_ref") or "").strip() for r in rows]
    tseq.observe(ns.team_key, present, prefix=ns.prefix)

    def allocate() -> str:
        return tseq.reserve(ns.team_key, 1, prefix=ns.prefix,
                            actor="issue_task_ids").refs[0]

    return allocate


def plan(headers, data, first_row, *, team: str | None = None):
    rows = rows_from_grid(headers, data, first_row)
    ns = namespace(team)
    decisions, findings = ti.plan_id_issue(
        rows, team=ns.token, content_fields=CONTENT_FIELDS,
        issue=ns.issues_automatically,
        allocator=sequence_allocator(ns, rows)
        if ns.issues_automatically else None)
    return rows, decisions, findings


def rows_from_intake(intake_rows: list[dict]) -> list[dict]:
    """`QueueReader.intake_rows()` shaped for the planner.

    The same shape `rows_from_grid` produces, so the scheduled pass issues
    ids by exactly the rule this CLI does rather than a second one that
    could drift from it.
    """
    out = []
    for row in intake_rows:
        cells = row.get("cells") or {}

        def cell(name, _cells=cells):
            return str(_cells.get(name, "") or "").strip()

        out.append({
            "row_hint": int(row["row_hint"]),
            "temp_ref": cell(sync.GoogleQueueReader.COL_TASK_ID),
            "assignee": cell("Assigned To"),
            "title": cell("Task Title"),
            "detail": " ".join(cell(c) for c in
                               ("Instructions", "Deliverable",
                                "Acceptance Criteria")),
        })
    return out


def plan_from_intake(intake_rows: list[dict], *, team: str | None = None):
    """(decisions, findings) for the rows a scheduled pass just read."""
    rows = rows_from_intake(intake_rows)
    ns = namespace(team)
    return ti.plan_id_issue(rows, team=ns.token,
                            content_fields=CONTENT_FIELDS,
                            issue=ns.issues_automatically,
                            allocator=sequence_allocator(ns, rows)
                            if ns.issues_automatically else None)


def apply_to_sheet(reader: "sync.GoogleQueueReader", decisions,
                   *, ns: tin.Namespace | None = None) -> list[dict]:
    """Write the issued ids, one cell each, each located by a fresh read.

    A row is only written when its Task ID cell is *still* empty. If
    somebody typed an id in between, theirs is kept and the write is
    skipped: this tool exists so nobody has to type one, not to overrule
    somebody who did.

    On a MANUAL_ONLY queue this refuses outright. The planner already
    returns no decision with `writes` set, so this is the second of two
    guards rather than the only one - the write path is the place a future
    edit would reach first, and the Task ID column on a manual queue holds
    the one value a human typed.
    """
    if ns is not None and not ns.issues_automatically:
        raise tin.TaskIdNamespaceError(
            f"team {ns.team_key!r} is {ns.issuing}: every Task ID on that "
            f"queue is typed by a human and this tool writes no cell "
            f"(CONTRACT.md 1.7)")
    written = []
    for d in decisions:
        if not d.writes:
            continue
        headers, data, first_row = reader._grid()
        col = headers.index(sync.GoogleQueueReader.COL_TASK_ID) + 1
        i = d.row_hint - first_row
        if i < 0 or i >= len(data):
            written.append({"row": d.row_hint, "temp_ref": d.temp_ref,
                            "result": "SKIPPED: that row is no longer on "
                                      "the tab"})
            continue
        current = reader._cell(data[i], headers,
                               sync.GoogleQueueReader.COL_TASK_ID)
        if current:
            written.append({"row": d.row_hint, "temp_ref": d.temp_ref,
                            "result": f"SKIPPED: the row now reads "
                                      f"{current!r}"})
            continue
        reader._worksheet().update(
            [[d.temp_ref]], sync.gspread_a1(d.row_hint, col))
        written.append({"row": d.row_hint, "temp_ref": d.temp_ref,
                        "result": "WRITTEN"})
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheet-id", default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    ap.add_argument("--apply", action="store_true",
                    help="write the issued ids; without it, nothing is "
                         "written")
    ap.add_argument("--fixture", action="store_true",
                    help="plan against an in-memory tab, no Google at all")
    ap.add_argument("--team", default=DEFAULT_TEAM,
                    help="team key: team18, dm. NOT a team number - "
                         "Digital Marketing has none")
    args = ap.parse_args(argv)

    try:
        ns = namespace(args.team)
    except (tin.TaskIdNamespaceError, tp.TeamProfileError) as exc:
        print(f"BLOCKED: {exc}")
        return 2

    if args.fixture:
        headers = ["Task ID", "BP Ref (Phase 2)", "Assigned To", "Task Title",
                   "Instructions", "Deliverable", "Acceptance Criteria"]
        data = [
            [ns.format(1), "BP-254178", "Jathisha", "An existing task",
             "already issued", "", ""],
            ["", "", "Arudchelvi", "A task typed in with no id",
             "needs an id", "", ""],
            ["", "", "", "", "", "", ""],
            ["", "", "Yathushan", "Another new one", "needs an id", "", ""],
        ]
        first_row = 5
    else:
        if not args.sheet_id:
            print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
            return 2
        try:
            reader = sync.GoogleQueueReader(
                args.sheet_id, os.environ.get("EOD_GSHEETS_CRED_FILE"))
        except sync.NotConfigured as exc:
            print(f"BLOCKED: {exc}")
            return 2
        headers, data, first_row = reader._grid()

    rows, decisions, findings = plan(headers, data, first_row,
                                     team=args.team)

    print(f"TASK ID ISSUE - {'FIXTURE' if args.fixture else args.sheet_id}")
    print(f"  team            : {ns.team_key} ({ns.prefix}NNNN, "
          f"{ns.issuing}, {ns.state})")
    print(f"  rows on the tab : {len(rows)}")
    counts: dict[str, int] = {}
    for d in decisions:
        counts[d.outcome] = counts.get(d.outcome, 0) + 1
    print(f"  outcomes        : {counts}")
    print()
    for d in decisions:
        if d.outcome == ti.ID_SKIPPED_EMPTY:
            continue
        print(f"  row {d.row_hint:<4} {str(d.temp_ref or '(none)'):<14} "
              f"{d.outcome:<22} {d.detail[:70]}")
    if findings:
        print("\n  FINDINGS - nothing is issued while any of these stand:")
        for f in findings:
            print(f"    {f.code}: {f.detail[:140]}")

    owed = [d for d in decisions if d.outcome == ti.ID_MANUAL_REQUIRED]
    if not ns.issues_automatically:
        print(f"\nNothing is written: {ns.team_key} Task IDs are typed by a "
              f"human ({ns.issuing}, CONTRACT.md 1.7).")
        if owed:
            print(f"  {len(owed)} row(s) are owed a {ns.prefix}NNNN id: "
                  f"{[d.row_hint for d in owed]}")
        # Exit 3 is this repository's "a queue row is owed an action", the
        # code the 08:30 pass already uses. A finding is a different thing
        # from an owed id and keeps its own exit.
        return 3 if (owed or findings) else 0

    to_write = [d for d in decisions if d.writes]
    if not to_write:
        print("\nNothing to issue: every row with content already has a "
              "Task ID.")
        return 0

    if not args.apply or args.fixture:
        print(f"\nDry run. {len(to_write)} id(s) would be written: "
              f"{[d.temp_ref for d in to_write]}")
        print("Re-run with --apply to write them.")
        return 0

    written = apply_to_sheet(reader, decisions, ns=ns)
    print()
    for w in written:
        print(f"  row {w['row']:<4} {w['temp_ref']:<14} {w['result']}")

    # Read back: the only proof that the cell holds what we meant.
    headers, data, first_row = reader._grid()
    after = {r["row_hint"]: r["temp_ref"]
             for r in rows_from_grid(headers, data, first_row)}
    print("\n  READ BACK")
    ok = True
    for d in to_write:
        got = after.get(d.row_hint)
        good = got == d.temp_ref
        ok = ok and good
        print(f"    row {d.row_hint:<4} expected {d.temp_ref:<14} "
              f"got {str(got):<14} {'OK' if good else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
