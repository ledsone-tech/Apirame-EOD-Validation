"""
Set the Central Task Queue's Priority dropdown to the colour language the
employees already see on their own My Work sheets.

    python automation/set_queue_dropdowns.py                 # dry run
    python automation/set_queue_dropdowns.py --apply
    python automation/set_queue_dropdowns.py --apply --fix-legacy

Why this is not in the formatting script
----------------------------------------
A dropdown is data validation, not formatting. `style_team18_workbook.py` is
forbidden from touching validation and is tested for it, so a change to what
a manager may type belongs here, on its own, where it can be read and
reverted on its own.

What changes
------------
The Priority list goes from the sheet's private ladder::

    P0 · P1 · P2 · P3

to the bands the feed itself puts in front of the employee::

    \U0001f534 URGENT              (red)
    \U0001f7e0 DUE SOON            (amber)
    \U0001f7e1 NEEDS TO BE DONE    (yellow)
    \U0001f7e2 LATER               (green)

The point is that the manager now picks the same word the employee will read
on their sheet. `mywork_sheet._KINDS` already classifies the live feed by
exactly these bands.

The trap this avoids
--------------------
`sync_queue_to_board.PRIORITY_MAP.get(sheet_priority, "TASK")` falls back to
TASK for anything it does not recognise. Relabelling the dropdown without
teaching the map the new labels would have published every urgent task as an
ordinary one, silently. So the map learns the four labels in the same commit,
and keeps P0-P3 so a legacy row still maps the way it always did.

Nothing else is touched: the other four dropdowns on the tab (Assigned To,
Publisher, Current Status, Sync Status), every value, every formula and every
other tab are left exactly as they are. `--fix-legacy` is the only mode that
writes a cell value, and only in the Priority column, and only where it finds
a bare P-code.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

SL = ZoneInfo("Asia/Colombo")

TAB = "Central Task Queue"
HEADER_ROW = 4
FIRST_DATA_ROW = 5
PRIORITY_HEADER = "Priority"

#: The new list, most urgent first, in the feed's own words.
PRIORITY_OPTIONS = [
    "\U0001f534 URGENT",
    "\U0001f7e0 DUE SOON",
    "\U0001f7e1 NEEDS TO BE DONE",
    "\U0001f7e2 LATER",
]

#: Which legacy code each option replaces, used only by --fix-legacy and to
#: keep the gate mapping honest. P0 is still the only level that becomes
#: URGENT at the gate; that mapping is unchanged, only its label is new.
LEGACY_EQUIVALENT = {
    "P0": PRIORITY_OPTIONS[0],
    "P1": PRIORITY_OPTIONS[1],
    "P2": PRIORITY_OPTIONS[2],
    "P3": PRIORITY_OPTIONS[3],
}


def column_of(headers: list[str], name: str) -> int:
    """0-based column index, found by header text and never by position."""
    for j, h in enumerate(headers):
        if str(h).strip() == name:
            return j
    raise RuntimeError(
        f"no {name!r} header on the {TAB!r} tab; refusing to guess which "
        f"column to put a dropdown on")


def validation_extent(rows: list[dict], col: int) -> int:
    """The last row that already carries a validation rule in this column.

    The new rule covers exactly the rows the old one did, so the dropdown
    neither shrinks nor suddenly appears on a thousand empty rows.
    """
    last = FIRST_DATA_ROW - 1
    for i, row in enumerate(rows, start=1):
        cells = row.get("values") or []
        if col < len(cells) and cells[col].get("dataValidation"):
            last = i
    return last


def read_state(gcl, sheet_id: str) -> dict:
    meta = gcl.spreadsheets_get(sheet_id, params={"fields":
        "sheets(properties(title,sheetId),data(rowData(values("
        "dataValidation,userEnteredValue))))"})
    for s in meta["sheets"]:
        if s["properties"]["title"] == TAB:
            return s
    raise RuntimeError(f"no {TAB!r} tab in this workbook")


def cell_text(cell: dict) -> str:
    v = cell.get("userEnteredValue") or {}
    for key in ("stringValue", "formulaValue", "numberValue"):
        if key in v:
            return str(v[key])
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--fix-legacy", action="store_true",
                    help="also rewrite bare P0-P3 values in the Priority "
                         "column to their new label. Same meaning, same "
                         "gate mapping; it only stops the strict dropdown "
                         "flagging a legacy row.")
    ap.add_argument("--sheet-id", default=None)
    args = ap.parse_args(argv)

    import google_credentials as gc
    import run_live_checkpoint as runner

    sheet_id = runner.operational_sheet_id(args.sheet_id)
    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    http = getattr(book.client, "http_client", book.client)

    sheet = runner.retry(lambda: read_state(http, sheet_id))
    gid = sheet["properties"]["sheetId"]
    rows = (sheet.get("data") or [{}])[0].get("rowData") or []
    headers = [cell_text(c) for c in (rows[HEADER_ROW - 1].get("values") or [])]
    col = column_of(headers, PRIORITY_HEADER)
    last_row = validation_extent(rows, col)

    before = None
    cells = rows[FIRST_DATA_ROW - 1].get("values") or []
    if col < len(cells):
        before = cells[col].get("dataValidation")

    legacy = []
    for i, row in enumerate(rows[FIRST_DATA_ROW - 1:last_row],
                            start=FIRST_DATA_ROW):
        vals = row.get("values") or []
        text = cell_text(vals[col]) if col < len(vals) else ""
        if text.strip() in LEGACY_EQUIVALENT:
            legacy.append((i, text.strip()))

    print(f"workbook : {book.title}")
    print(f"tab      : {TAB}")
    print(f"column   : {chr(65 + col)} ({PRIORITY_HEADER}), rows "
          f"{FIRST_DATA_ROW}-{last_row}")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()
    print("current list :", [v.get("userEnteredValue") for v in
                             ((before or {}).get("condition", {})
                              .get("values") or [])] or "none")
    print("new list     :", PRIORITY_OPTIONS)
    print(f"legacy P-code cells in that column: {len(legacy)} "
          f"{[f'row {r}={v}' for r, v in legacy]}")
    if legacy and not args.fix_legacy:
        print("             -> left as they are. A strict dropdown will "
              "flag them until they are changed; pass --fix-legacy to "
              "relabel them (same meaning, same gate mapping).")

    if not args.apply:
        print("\nNothing was sent.")
        return 0

    stamp = datetime.now(SL).isoformat(timespec="seconds")
    backup = ROOT / "03_Data" / "_queue_priority_validation_before.json"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_text(json.dumps(
        {"captured_at": stamp, "tab": TAB,
         "column": chr(65 + col), "rows": [FIRST_DATA_ROW, last_row],
         "dataValidation": before, "legacy_cells": legacy}, indent=1),
        encoding="utf-8")
    print(f"\nbacked the old rule up to {backup}")

    rule = {"condition": {"type": "ONE_OF_LIST",
                          "values": [{"userEnteredValue": v}
                                     for v in PRIORITY_OPTIONS]},
            "strict": True, "showCustomUi": True,
            "inputMessage": "Pick the band the employee will see on their "
                            "My Work sheet."}
    requests = [{"setDataValidation": {
        "range": {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                  "endRowIndex": last_row, "startColumnIndex": col,
                  "endColumnIndex": col + 1},
        "rule": rule}}]
    runner.retry(lambda: http.batch_update(sheet_id, {"requests": requests}))
    print(f"set the dropdown on {len(PRIORITY_OPTIONS)} options")

    if args.fix_legacy and legacy:
        ws = book.worksheet(TAB)
        letter = chr(65 + col)
        for row_no, old in legacy:
            new = LEGACY_EQUIVALENT[old]
            runner.retry(lambda r=row_no, n=new: ws.update(
                [[n]], f"{letter}{r}", value_input_option="RAW"))
            print(f"  row {row_no}: {old} -> {new}")

    # -- read back ---------------------------------------------------------
    after_sheet = runner.retry(lambda: read_state(http, sheet_id))
    after_rows = (after_sheet.get("data") or [{}])[0].get("rowData") or []
    got = []
    first = (after_rows[FIRST_DATA_ROW - 1].get("values") or [])
    if col < len(first):
        dv = first[col].get("dataValidation") or {}
        got = [v.get("userEnteredValue")
               for v in (dv.get("condition", {}).get("values") or [])]
    ok = got == PRIORITY_OPTIONS
    print(f"\nread back    : {got}")
    print(f"dropdown set : {ok}")

    other = {"Assigned To": None, "Publisher": None, "Current Status": None,
             "Sync Status": None}
    for name in list(other):
        j = column_of(headers, name)
        dv = (first[j].get("dataValidation") or {}) if j < len(first) else {}
        other[name] = len((dv.get("condition", {}).get("values") or []))
    print(f"other dropdowns untouched (option counts): {other}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
