"""
Write ONE real task into the live Central Task Queue. Nothing else.

    python automation/publish_pilot_task.py --sheet-id <id>           # dry run
    python automation/publish_pilot_task.py --sheet-id <id> --apply

Writes a single row by HEADER NAME, so a column order change cannot put a
value in the wrong field. It never touches the two generated columns
(`Required Fields`, `Missing`), never touches another row, and never touches
an employee sheet. The delivery worker does the submission afterwards.

The task itself is real work, chosen from what the 09:00 check actually
measured for this person on 2026-11-16: 8 open tasks, 6 of them overdue, and
no status or proof link readable against any of them.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

WORKSHEET = "Central Task Queue"
TASK_ID = "Task ID"

#: Columns the sheet computes for itself. Never written here.
GENERATED = {"Required Fields", "Missing", "BP Ref (Phase 2)", "Created At"}

INSTRUCTIONS = (
    "Your My Work sheet shows 8 open tasks today and 6 of them overdue, and "
    "the 09:00 check could not read a status update or a proof link against "
    "any of them. Because of that the 15:00 EOD check cannot evidence your "
    "work, so your row reads 'no update found' to the lead even where the "
    "work was actually done. Go through the 6 overdue tasks and fill in the "
    "current status in column A, a one-line note of what you did in column "
    "J, and a link to the evidence in column K. This removes about 20 "
    "minutes of manual chasing per working day for the lead."
)

ROW = {
    "Task ID": "TMP-18-0001",
    "Assigned To": "Jathisha",
    "Publisher": "Utharsika",
    "Task Title": "Add a status and a proof link to your 6 overdue My Work tasks",
    "Instructions": INSTRUCTIONS,
    "Deliverable": ("Columns A, J and K completed for each of the 6 overdue "
                    "tasks on your My Work sheet."),
    "Acceptance Criteria": ("The 15:00 EOD check reads a status and a proof "
                           "link for each of the 6 overdue tasks, and none "
                           "of them is reported as 'no update found'."),
    "Priority": "P2",
    "Assignment Date": "2026-11-16",
    "Deadline": "2026-11-17",
    "Current Status": "ASSIGNED",
    "Sync Status": "PENDING_SYNC",
    "Objective": "OBJ-1",
    "Objective How": ("Removes about 20 minutes of manual chasing per "
                      "working day for the team lead, and lets the 15:00 "
                      "check evidence work that is already being done."),
    # Value GBP/week is deliberately left empty: no approved hourly rate
    # exists, so no number is invented. Q2 is satisfied by the minutes saved
    # stated in the instructions above.
}


def a1(row: int, col: int) -> str:
    letters, c = "", col
    while c > 0:
        c, rem = divmod(c - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return f"{letters}{row}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    if not args.sheet_id:
        print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
        return 2

    import google_credentials as gcred

    client = gcred.authorize(gcred.credential_path())
    ws = client.open_by_key(args.sheet_id).worksheet(WORKSHEET)
    values = ws.get_all_values()

    hdr_i = next((i for i, r in enumerate(values[:12])
                  if any(str(c).strip() == TASK_ID for c in r)), None)
    if hdr_i is None:
        print(f"BLOCKED: no {TASK_ID!r} header on {WORKSHEET!r}")
        return 2
    headers = [str(c).strip() for c in values[hdr_i]]
    data = [r for r in values[hdr_i + 1:] if any(str(c).strip() for c in r)]

    if data:
        print(f"BLOCKED: the queue already holds {len(data)} row(s). This "
              f"script only ever writes the first one, so it refuses rather "
              f"than risk a duplicate.")
        return 2

    target_row = hdr_i + 2
    unknown = [k for k in ROW if k not in headers]
    if unknown:
        print(f"BLOCKED: these fields are not columns on the tab: {unknown}")
        return 2

    print("=" * 72)
    print(f" PUBLISH ONE PILOT TASK - {'APPLY' if args.apply else 'DRY RUN'}")
    print("=" * 72)
    print(f"tab        : {WORKSHEET}")
    print(f"sheet row  : {target_row} (the first data row; queue is empty)")
    print(f"not written: {sorted(GENERATED)}\n")

    cells = []
    for name, value in ROW.items():
        if name in GENERATED:
            continue
        col = headers.index(name) + 1
        ref = a1(target_row, col)
        cells.append({"range": ref, "values": [[value]]})
        shown = value if len(value) <= 64 else value[:61] + "..."
        print(f"  {ref:>4}  {name:22} = {shown}")

    print(f"\ncells to write: {len(cells)}")
    print(f"detail length the gate will see (Q1 needs >= 80): "
          f"{len(INSTRUCTIONS)} chars of instructions, plus the deliverable "
          f"and acceptance text the reader folds in")

    if not args.apply:
        print("\nDRY RUN: nothing written. Re-run with --apply.")
        return 0

    ws.batch_update(cells)
    print("\nwritten. reading back:")
    after = ws.get_all_values()[target_row - 1]
    ok = True
    for name, value in ROW.items():
        if name in GENERATED:
            continue
        i = headers.index(name)
        got = str(after[i]).strip() if i < len(after) else ""
        match = got == str(value).strip()
        ok = ok and match
        print(f"  {'OK  ' if match else 'DIFF'}  {name}")
        if not match:
            print(f"        wanted {value[:50]!r}")
            print(f"        got    {got[:50]!r}")

    print("\nRESULT: " + ("the row is in the queue and reads back correctly."
                          if ok else "the row did not read back as written."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
