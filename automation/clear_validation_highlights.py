"""Remove the Apps Script validator's leftover highlights and notes.

`team18_queue_validation.gs` marks a failing cell with a fill and a note
beginning `[VALIDATION]`. Those marks are a working aid, not data - and
they outlive the row. Validate a half-typed task, clear the row, and the
red stays behind on empty cells for ever, so the tab reads as if it were
full of errors.

The sheet's own `Task Queue -> Clear Validation Highlights` does this too.
This exists for when the script is not installed, or when there are more
marks than a menu click should have to walk.

What it will and will not touch
-------------------------------
A cell is cleaned only when its note starts with `[VALIDATION]`. That
string is the script's own signature, so:

* a note a human wrote is never removed;
* a fill the automation applied - the banded rows, the grey
  "written by the automation" columns, every conditional format - is
  untouched, because none of them carries that note;
* the cell's VALUE is never read or written. Only the note and the static
  background are cleared, and the background is cleared rather than set to
  white, so banding and conditional formatting show through again.

Run:
    python automation/clear_validation_highlights.py --sheet-id <id>
    python automation/clear_validation_highlights.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

MARKER = "[VALIDATION]"
DEFAULT_TABS = ("Central Task Queue",)


def a1(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def find_marks(book, title: str) -> tuple[int, list[tuple[int, int]]]:
    """(sheetId, [(row_index, col_index), ...]) for every validator mark."""
    ws = book.worksheet(title)
    last_col = a1(max(ws.col_count or 1, 1))
    meta = book.fetch_sheet_metadata({
        "includeGridData": True,
        "ranges": [f"'{title}'!A1:{last_col}{max(ws.row_count or 1, 1)}"],
        "fields": ("sheets.properties.sheetId,"
                   "sheets.data.rowData.values.note")})
    sheet = meta["sheets"][0]
    gid = sheet["properties"]["sheetId"]
    out: list[tuple[int, int]] = []
    for r, rd in enumerate(sheet.get("data", [{}])[0].get("rowData", [])):
        for c, cell in enumerate(rd.get("values", [])):
            note = cell.get("note") or ""
            if note.startswith(MARKER):
                out.append((r, c))
    return gid, out


def requests_for(gid: int, marks: list[tuple[int, int]]) -> list:
    """One updateCells per cell, clearing the note and the static fill.

    `userEnteredFormat: {}` with that field mask CLEARS the background
    rather than setting it white, so the row banding and the conditional
    formats underneath become visible again instead of being painted over.
    """
    reqs = []
    for r, c in marks:
        reqs.append({"updateCells": {
            "range": {"sheetId": gid, "startRowIndex": r, "endRowIndex": r + 1,
                      "startColumnIndex": c, "endColumnIndex": c + 1},
            "rows": [{"values": [{"note": "", "userEnteredFormat": {}}]}],
            "fields": "note,userEnteredFormat.backgroundColor"}})
    return reqs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--tabs", nargs="*", default=list(DEFAULT_TABS))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gc
    book = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE")) \
        .open_by_key(args.sheet_id)

    print(f"mode: {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print(f"a cell is cleaned only if its note starts {MARKER!r}\n")

    total = 0
    for title in args.tabs:
        try:
            gid, marks = find_marks(book, title)
        except Exception as exc:                  # noqa: BLE001
            print(f"  {title!r}: {type(exc).__name__}: {exc}")
            continue
        if not marks:
            print(f"  {title!r}: no validator marks")
            continue
        rows = sorted({r + 1 for r, _ in marks})
        cols = sorted({a1(c + 1) for _, c in marks})
        print(f"  {title!r}: {len(marks)} mark(s)")
        print(f"      rows    {rows[0]}-{rows[-1]} ({len(rows)} row(s))")
        print(f"      columns {', '.join(cols)}")
        total += len(marks)
        if args.apply:
            reqs = requests_for(gid, marks)
            for i in range(0, len(reqs), 200):     # keep each batch modest
                book.batch_update({"requests": reqs[i:i + 200]})
            _gid, left = find_marks(book, title)
            print(f"      cleared; {len(left)} mark(s) remain")

    print(f"\n{total} mark(s) {'cleared' if args.apply else 'found'}")
    if not args.apply:
        print("DRY RUN: nothing was written. Add --apply to clear them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
