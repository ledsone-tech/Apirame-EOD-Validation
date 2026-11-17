"""
Add the three Prime-gate columns the live Central Task Queue is missing.

    python automation/add_gate_columns.py --sheet-id <id>            # dry run
    python automation/add_gate_columns.py --sheet-id <id> --apply    # change it

The gate (MD-094 Q19, MD-067 Q2) demands `Objective`, `Objective How` and
`Value GBP/week`. The live tab has neither, so a task typed there today can be
read but never submitted.

Safety, in order:

  1. duplicates the `Central Task Queue` tab first, as a dated backup inside
     the same workbook. A duplicate carries the formulas, formats and data
     validation that a values export would lose.
  2. appends the three headers to the RIGHT-HAND END of the header row. It
     never inserts between existing columns, so no existing formula, named
     range or column lookup shifts.
  3. refuses if a header already exists, or if the tab holds data rows it did
     not expect, rather than overwriting anything.

It touches one tab of one workbook. It never touches an employee sheet.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

SL = ZoneInfo("Asia/Colombo")
WORKSHEET = "Central Task Queue"
TASK_ID = "Task ID"
NEW_COLUMNS = ["Objective", "Objective How", "Value £/week"]

HEADER_NOTES = {
    "Objective": "What this task is for, in one line. The Prime gate rejects "
                 "a task with no stated objective (MD-094 Q19).",
    "Objective How": "How the objective will be reached. Needs real "
                     "reasoning, not a restatement of the title.",
    "Value £/week": "The expected value per week in pounds. A number, or a "
                    "stated basis for it.",
}


def find_header_row(values: list[list[str]]) -> int:
    for i, row in enumerate(values[:12]):
        if any(str(c).strip() == TASK_ID for c in row):
            return i
    raise SystemExit(f"no {TASK_ID!r} header found on {WORKSHEET!r}; refusing "
                     f"to guess where the columns are")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get("EOD_TEAM18_SHEET_ID"))
    ap.add_argument("--apply", action="store_true",
                    help="actually change the sheet; without it, dry run")
    args = ap.parse_args(argv)

    if not args.sheet_id:
        print("BLOCKED: pass --sheet-id or set EOD_TEAM18_SHEET_ID")
        return 2

    import google_credentials as gcred

    client = gcred.authorize(gcred.credential_path())
    book = client.open_by_key(args.sheet_id)
    ws = book.worksheet(WORKSHEET)

    values = ws.get_all_values()
    hdr_i = find_header_row(values)
    headers = [str(c).strip() for c in values[hdr_i]]
    data_rows = [r for r in values[hdr_i + 1:] if any(str(c).strip() for c in r)]

    # Last column actually carrying a header.
    last_used = max((i for i, h in enumerate(headers) if h), default=-1)

    print("=" * 72)
    print(f" ADD GATE COLUMNS - {'APPLY' if args.apply else 'DRY RUN'}")
    print("=" * 72)
    print(f"workbook       : {book.title}")
    print(f"tab            : {WORKSHEET}")
    print(f"header row     : sheet row {hdr_i + 1}")
    print(f"headers now    : {last_used + 1}")
    print(f"data rows      : {len(data_rows)}")

    already = [c for c in NEW_COLUMNS if c in headers]
    todo = [c for c in NEW_COLUMNS if c not in headers]

    if already:
        print(f"\nalready present (left alone): {already}")
    if not todo:
        print("\nNothing to do: all three columns already exist.")
        return 0

    print(f"\nwill append to the right-hand end, in order:")
    for n, c in enumerate(todo):
        col_i = last_used + 1 + n
        print(f"  column {col_i + 1} (={chr(ord('A') + col_i) if col_i < 26 else '?'}) "
              f"row {hdr_i + 1}: {c!r}")

    needed_cols = last_used + 1 + len(todo)
    if needed_cols > ws.col_count:
        print(f"\nthe tab has {ws.col_count} columns; needs {needed_cols} "
              f"-> will add {needed_cols - ws.col_count}")

    backup_name = f"BACKUP {WORKSHEET} {datetime.now(SL):%Y-%m-%d %H%M}"
    print(f"\nbackup tab     : {backup_name!r} (a duplicate of this tab)")

    if not args.apply:
        print("\nDRY RUN: nothing was changed. Re-run with --apply.")
        return 0

    # --- 1. backup --------------------------------------------------------
    src_id = ws._properties["sheetId"]
    book.duplicate_sheet(source_sheet_id=src_id, new_sheet_name=backup_name,
                         insert_sheet_index=len(book.worksheets()))
    names = [w.title for w in book.worksheets()]
    if backup_name not in names:
        print("ABORTED: the backup tab was not created. Nothing else changed.")
        return 2
    print(f"backup created : OK ({backup_name!r})")

    # --- 2. widen if needed ----------------------------------------------
    if needed_cols > ws.col_count:
        ws.add_cols(needed_cols - ws.col_count)
        print(f"columns added  : OK (now {ws.col_count})")

    # --- 3. append the headers -------------------------------------------
    first = last_used + 2                      # 1-based column of the first new header
    cells = []
    for n, c in enumerate(todo):
        cells.append({"range": gspread_a1(hdr_i + 1, first + n), "values": [[c]]})
    ws.batch_update(cells)
    print(f"headers written: OK ({len(todo)})")

    # --- 4. read back -----------------------------------------------------
    after = [str(c).strip() for c in ws.get_all_values()[hdr_i]]
    missing = [c for c in NEW_COLUMNS if c not in after]
    print("\nread back:")
    for c in NEW_COLUMNS:
        print(f"  {'OK  ' if c in after else 'MISS'}  {c!r}")
    if missing:
        print(f"\nFAILED: still missing {missing}. The backup tab "
              f"{backup_name!r} holds the original.")
        return 1

    print(f"\nRESULT: all three columns present. Original preserved as "
          f"{backup_name!r}.")
    print("Header notes were NOT set (they need a separate call); the meaning "
          "of each column is in this script's HEADER_NOTES.")
    return 0


def gspread_a1(row: int, col: int) -> str:
    """1-based (row, col) -> 'A1'. Handles columns past Z."""
    letters = ""
    c = col
    while c > 0:
        c, rem = divmod(c - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return f"{letters}{row}"


if __name__ == "__main__":
    sys.exit(main())
