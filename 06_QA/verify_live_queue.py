"""
Read the REAL Central Task Queue through GoogleQueueReader. Read-only.

    python 06_QA/verify_live_queue.py --sheet-id <id>

Proves the live reader works against the operational tab, reports which of the
columns the Prime gate needs are present, and lists any pending rows. It never
writes, never submits, and never touches an employee sheet.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import sync_queue_to_board as sq  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    args = ap.parse_args(argv)

    cred = os.environ.get("EOD_GSHEETS_CRED_FILE")
    if not args.sheet_id:
        print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
        return 2

    print("=" * 72)
    print(" LIVE CENTRAL TASK QUEUE READ - read-only, no submission")
    print("=" * 72)

    try:
        reader = sq.GoogleQueueReader(args.sheet_id, cred)
    except sq.NotConfigured as exc:
        print(f"BLOCKED: {exc}")
        return 2
    print("reader constructed : OK")

    try:
        headers, rows, first_row = reader._grid()
    except Exception as exc:
        print(f"FAILED to read the tab: {type(exc).__name__}: {exc}")
        return 2

    print(f"tab                : {reader.WORKSHEET}")
    print(f"header row         : sheet row {first_row - 1}")
    print(f"data starts at row : {first_row}")
    print(f"columns found      : {len(headers)}")

    required = {
        "Task ID": reader.COL_TASK_ID,
        "Assigned To": reader.COL_ASSIGNEE,
        "Publisher": reader.COL_PUBLISHER,
        "Task Title": reader.COL_TITLE,
        "Instructions": reader.COL_INSTRUCTIONS,
        "Deliverable": reader.COL_DELIVERABLE,
        "Acceptance Criteria": reader.COL_ACCEPTANCE,
        "Priority": reader.COL_PRIORITY,
        "Objective": reader.COL_OBJECTIVE,
        "Objective How": reader.COL_OBJECTIVE_HOW,
        "Value GBP/week": reader.COL_VALUE,
        "Deadline": reader.COL_DEADLINE,
        "Sync Status": reader.COL_SYNC,
        "BP Ref": reader.COL_BP_REF,
    }

    print("\nPrime-gate columns the reader needs:")
    missing = []
    for label, col in required.items():
        present = col in headers
        if not present:
            missing.append(col)
        print(f"  {'OK  ' if present else 'MISS'}  {label:22} -> {col!r}")

    print(f"\nall headers on the tab:")
    for h in headers:
        if h:
            print(f"  - {h}")

    non_empty = [r for r in rows if any(str(c).strip() for c in r)]
    print(f"\ndata rows with any content : {len(non_empty)}")

    if non_empty:
        tid_i = headers.index(reader.COL_TASK_ID) if reader.COL_TASK_ID in headers else None
        for n, r in enumerate(non_empty[:10], 0):
            tid = r[tid_i] if tid_i is not None and tid_i < len(r) else "?"
            print(f"  row {first_row + n}: Task ID={tid!r}")
    else:
        print("  (the queue is empty - nothing is pending delivery)")

    print("\n" + "=" * 72)
    if missing:
        print(f"RESULT: the live read WORKS, but {len(missing)} column(s) the "
              f"gate needs are missing:")
        for m in missing:
            print(f"  - {m!r}")
        print("A task published today could not be submitted as-is.")
        return 1
    print("RESULT: the live read works and every required column is present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
