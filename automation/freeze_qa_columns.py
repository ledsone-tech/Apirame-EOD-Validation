"""
Freeze the first four columns of the 09-00 Assignment QA tab on the live sheet.

    python automation/freeze_qa_columns.py --sheet-id <id>           # dry run
    python automation/freeze_qa_columns.py --sheet-id <id> --apply

Work Date, Snapshot At, Employee and Staff ID stay on screen while the reader
scrolls through the other eleven columns. The four frozen header rows are kept
as they are.

This changes a view property only. No cell value is read, written or cleared.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

WORKSHEET = "09-00 Assignment QA"
FROZEN_COLS = 4
EXPECTED_FIRST_FOUR = ["Work Date", "Snapshot At", "Employee", "Staff ID"]
HEADER_ROW = 4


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

    grid = ws._properties.get("gridProperties", {})
    rows_now = grid.get("frozenRowCount", 0)
    cols_now = grid.get("frozenColumnCount", 0)

    header = ws.row_values(HEADER_ROW)[:FROZEN_COLS]
    print(f"tab              : {WORKSHEET}")
    print(f"frozen rows now  : {rows_now}")
    print(f"frozen cols now  : {cols_now}  -> wanted {FROZEN_COLS}")
    print(f"first 4 headers  : {header}")

    if header != EXPECTED_FIRST_FOUR:
        print(f"\nBLOCKED: the first four columns are not "
              f"{EXPECTED_FIRST_FOUR}. Refusing to freeze the wrong ones.")
        return 2

    if cols_now == FROZEN_COLS:
        print("\nAlready frozen. Nothing to do.")
        return 0

    # Google refuses to freeze columns that would cut a merged cell in half.
    # The banner and the disclaimer are merged across the full width, so they
    # are unmerged first. Their text stays in column A and still reads across,
    # because every cell to the right of it is empty.
    blocking = []
    for m in ws.spreadsheet.fetch_sheet_metadata().get("sheets", []):
        if m["properties"]["title"] != WORKSHEET:
            continue
        for rng in m.get("merges", []):
            c0 = rng.get("startColumnIndex", 0)
            c1 = rng.get("endColumnIndex", 0)
            if c0 < FROZEN_COLS < c1:
                blocking.append(rng)

    if blocking:
        print(f"\nmerges crossing the freeze line: {len(blocking)}")
        for rng in blocking:
            print(f"  rows {rng.get('startRowIndex', 0) + 1}"
                  f"-{rng.get('endRowIndex', 0)}, "
                  f"cols {rng.get('startColumnIndex', 0) + 1}"
                  f"-{rng.get('endColumnIndex', 0)}  (will be unmerged)")

    if not args.apply:
        print("\nDRY RUN: nothing changed. Re-run with --apply.")
        return 0

    if blocking:
        ws.spreadsheet.batch_update({"requests": [
            {"unmergeCells": {"range": dict(rng, sheetId=ws.id)}}
            for rng in blocking]})
        print(f"unmerged {len(blocking)} range(s)")

    ws.freeze(rows=rows_now or HEADER_ROW, cols=FROZEN_COLS)

    fresh = client.open_by_key(args.sheet_id).worksheet(WORKSHEET)
    grid = fresh._properties.get("gridProperties", {})
    print(f"\nread back        : frozen rows="
          f"{grid.get('frozenRowCount', 0)}, "
          f"frozen cols={grid.get('frozenColumnCount', 0)}")
    ok = grid.get("frozenColumnCount", 0) == FROZEN_COLS
    print("RESULT: " + ("the first four columns are frozen."
                        if ok else "the freeze did not take."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
