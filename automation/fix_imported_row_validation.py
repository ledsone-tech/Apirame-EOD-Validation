"""Clear the validation warnings on the mirrored bot rows.

The import put real values from the task database into three columns whose
dropdowns only knew the queue's own hand-entry vocabulary, so every
mirrored row showed a red corner. Two different repairs are needed, and
telling them apart is the whole job:

* `Current Status` **OPEN** is the queue's `ASSIGNED` under another name -
  the task exists, is not closed, and the employee has it. That is a
  translation, and translating is right.
* `Priority` **URGENT / TASK / NOTICE / INFO** are not the queue's four
  bands and have no honest translation into them. `config/team18_pilot.json`
  names these as `existing_kinds_untouched` - the kinds the task system
  already uses and that this project deliberately does not reinterpret.
  Mapping `TASK` to a band would be inventing a priority nobody set, so the
  words are added to the list instead.
* `QUALITY_HOLD` is likewise kept, not mapped. It means the Prime gate
  accepted and held the task and the employee never saw it; `SYSTEM_CLOSED`
  would be true but would lose exactly the part that matters.
* `Publisher` held the bot's own name, which is not a Team 18 publisher at
  all. `SYSTEM` is added once rather than adding every bot name that will
  ever exist; the specific creator stays visible on `Today's Assignments`
  under `Publisher / Created By` and is always recoverable from the BP Ref.

`Discord` is left in the Publisher list exactly as it was found. Nothing in
`person_board_post` marks a row as Discord-origin, so this script does not
assign it to anything.

Run:
    python automation/fix_imported_row_validation.py --sheet-id <id>
    python automation/fix_imported_row_validation.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import task_identity as ti          # noqa: E402

TAB = "Central Task Queue"
HEADER_ROW = 4
FIRST_DATA_ROW = 5
LAST_ROW = 1000

#: Values that already exist, plus the ones the task database really uses.
#: Nothing is removed: every word a lead could already choose still works.
ADD_TO_LIST: dict[str, tuple[str, ...]] = {
    "Publisher": ("SYSTEM",),
    "Priority": ("URGENT", "TASK", "NOTICE", "INFO"),
    "Current Status": ("QUALITY_HOLD",),
}

#: Cell rewrites on MIRRORED rows only. A manual row is never touched.
TRANSLATE: dict[str, dict[str, str]] = {
    "Current Status": {"OPEN": "ASSIGNED"},
}

#: Columns whose value on a mirrored row is replaced outright.
REPLACE_ON_IMPORTED: dict[str, str] = {
    "Publisher": "SYSTEM",
}


def a1(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gc
    client = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE"))
    book = client.open_by_key(args.sheet_id)
    ws = book.worksheet(TAB)
    hdr = [h.strip() for h in ws.row_values(HEADER_ROW)]

    meta = book.fetch_sheet_metadata({
        "includeGridData": True,
        "ranges": [f"'{TAB}'!A{FIRST_DATA_ROW}:{a1(len(hdr))}{FIRST_DATA_ROW}"],
        "fields": "sheets.data.rowData.values.dataValidation"})
    cells = meta["sheets"][0]["data"][0]["rowData"][0].get("values", [])

    print(f"mode: {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}\n")

    # --- 1. widen the dropdown lists -------------------------------------
    reqs = []
    for name, extra in ADD_TO_LIST.items():
        if name not in hdr:
            print(f"  {name!r}: column not found"); continue
        i = hdr.index(name)
        dv = (cells[i].get("dataValidation") if i < len(cells) else None) or {}
        cond = dv.get("condition") or {}
        current = [v.get("userEnteredValue")
                   for v in cond.get("values", []) if v.get("userEnteredValue")]
        missing = [v for v in extra if v not in current]
        if not missing:
            print(f"  {name:<15} already complete")
            continue
        merged = current + missing
        print(f"  {name:<15} {len(current)} -> {len(merged)}   adding "
              f"{', '.join(missing)}")
        reqs.append({"setDataValidation": {
            "range": {"sheetId": ws.id, "startRowIndex": FIRST_DATA_ROW - 1,
                      "endRowIndex": LAST_ROW,
                      "startColumnIndex": i, "endColumnIndex": i + 1},
            "rule": {"condition": {"type": "ONE_OF_LIST", "values": [
                        {"userEnteredValue": v} for v in merged]},
                     "strict": dv.get("strict", True),
                     "showCustomUi": True}}})

    # --- 2. repair the mirrored rows' own values -------------------------
    tid_i = hdr.index("Task ID")
    ids = ws.col_values(tid_i + 1)[HEADER_ROW:]
    grid = ws.get_values(f"A{FIRST_DATA_ROW}:{a1(len(hdr))}"
                         f"{FIRST_DATA_ROW + len(ids) - 1}")
    ups, changed = [], 0
    for off, tid in enumerate(ids):
        tid = tid.strip()
        if not ti.is_imported_ref(tid):
            continue                     # a lead's own row is never touched
        row = grid[off] if off < len(grid) else []
        rown = FIRST_DATA_ROW + off
        for name, newval in REPLACE_ON_IMPORTED.items():
            i = hdr.index(name)
            cur = row[i] if i < len(row) else ""
            if cur.strip() != newval:
                ups.append({"range": f"{a1(i+1)}{rown}",
                            "values": [[newval]]})
                changed += 1
        for name, table in TRANSLATE.items():
            i = hdr.index(name)
            cur = (row[i] if i < len(row) else "").strip()
            if cur in table:
                ups.append({"range": f"{a1(i+1)}{rown}",
                            "values": [[table[cur]]]})
                changed += 1

    print(f"\n  {changed} cell(s) to repair on mirrored rows "
          f"(manual rows untouched)")
    for u in ups[:6]:
        print(f"    {u['range']} -> {u['values'][0][0]}")
    if len(ups) > 6:
        print(f"    ... and {len(ups)-6} more")

    if not args.apply:
        print("\nDRY RUN: nothing was written. Add --apply to write.")
        return 0

    if reqs:
        book.batch_update({"requests": reqs})
    if ups:
        ws.batch_update(ups, value_input_option="RAW")
    print(f"\napplied: {len(reqs)} validation rule(s), {len(ups)} cell(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
