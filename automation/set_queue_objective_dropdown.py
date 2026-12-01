"""
Put MD-094's three objectives in the queue's `Objective` column, so a
value the gate will refuse cannot be typed in the first place.

    python automation/set_queue_objective_dropdown.py --team team23
    python automation/set_queue_objective_dropdown.py --team team23 --apply

Why this column and not another
-------------------------------
`Objective` is one of the twelve required fields, and it is the one
where a *filled-in* value is still wrong in the expensive way. CLAUDE.md
records how: `Objective = OBJ-9` reads a confident `OK` in the tab's own
`Required Fields` formula, because that formula judges presence. It then
reaches `fn_task_submit`, trips MD-094 Q19, is accepted into
`person_board_post` and closed in the same instant with `QUALITY_HOLD`.
The employee never sees the task and nothing fails loudly. That is how
BP-294275 was lost.

Teams 19, 22 and 23 had dropdowns on `Assigned To`, `Publisher`,
`Priority`, `Current Status` and `Sync Status`, and a free text box on
`Objective` - the one column where free text is dangerous.

The list is read from `collector.queue_rules.VALID_OBJECTIVES`, which is
itself `task_delivery.VALID_OBJECTIVES`, the live engine's own tuple. It
is never typed here, so the sheet cannot offer a fourth objective that
the gate would hold.

A dropdown is help, not enforcement: `queue_rules.check` and the Apps
Script menu still judge the value, and a pasted cell can still carry
anything. This only removes the typo from the common path.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_rules as qr               # noqa: E402
from collector import team_profile as tp              # noqa: E402
from set_queue_dropdowns import (                     # noqa: E402
    HEADER_ROW, FIRST_DATA_ROW, TAB,
    cell_text, column_of, read_state, validation_extent)
from set_queue_publisher_dropdown import sheet_id_for  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
OBJECTIVE_HEADER = "Objective"

#: MD-094 Q19's answer set, from the engine config. NOT a literal here.
OPTIONS = list(qr.VALID_OBJECTIVES)

MESSAGE = ("MD-094 Q19: does this save staff time (OBJ-1) or raise value "
           "per hour (OBJ-2)? BOTH is allowed. Any other value is accepted "
           "by the sheet, held by the gate, and never reaches the "
           "employee.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    tp.add_team_argument(ap)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sheet-id", default=None)
    args = ap.parse_args(argv)

    import google_credentials as gc
    import run_live_checkpoint as runner

    sheet_id = sheet_id_for(args.team, args.sheet_id)
    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    http = getattr(book.client, "http_client", book.client)

    sheet = runner.retry(lambda: read_state(http, sheet_id))
    gid = sheet["properties"]["sheetId"]
    rows = (sheet.get("data") or [{}])[0].get("rowData") or []
    headers = [cell_text(c) for c in (rows[HEADER_ROW - 1].get("values") or [])]
    col = column_of(headers, OBJECTIVE_HEADER)

    #: The extent of a column that HAS a rule, so the objective dropdown
    #: covers the same rows as the others rather than a guessed count.
    extent = max(validation_extent(rows, col),
                 validation_extent(rows, column_of(headers, "Priority")))

    before, bad = None, []
    for i in range(FIRST_DATA_ROW - 1, min(extent, len(rows))):
        cells = rows[i].get("values") or []
        if col >= len(cells):
            continue
        if before is None and cells[col].get("dataValidation"):
            before = cells[col]["dataValidation"]
        text = cell_text(cells[col]).strip().upper()
        if text and text not in OPTIONS:
            bad.append((i + 1, text))

    current = [v.get("userEnteredValue") for v in
               ((before or {}).get("condition", {}).get("values") or [])]

    print(f"team     : {args.team}")
    print(f"workbook : {book.title}")
    print(f"column   : {chr(65 + col)} ({OBJECTIVE_HEADER}), rows "
          f"{FIRST_DATA_ROW}-{extent}")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()
    print(f"current list : {current or 'none (free text)'}")
    print(f"new list     : {OPTIONS}")
    print(f"existing values the gate would HOLD: {len(bad)} "
          f"{[f'row {r}={v}' for r, v in bad[:8]]}")
    if bad:
        print("             -> left exactly as they are. This script "
              "writes no cell value; a strict dropdown will flag them "
              "so a human can decide.")

    if not args.apply:
        print("\nNothing was sent.")
        return 0

    stamp = datetime.now(SL).isoformat(timespec="seconds")
    backup = (ROOT / "03_Data"
              / f"_queue_objective_validation_before_{args.team}.json")
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_text(json.dumps(
        {"captured_at": stamp, "team": args.team, "tab": TAB,
         "column": chr(65 + col), "rows": [FIRST_DATA_ROW, extent],
         "dataValidation": before, "values_the_gate_would_hold": bad},
        indent=1), encoding="utf-8")
    print(f"\nbacked the old rule up to {backup}")

    rule = {"condition": {"type": "ONE_OF_LIST",
                          "values": [{"userEnteredValue": v}
                                     for v in OPTIONS]},
            "strict": True, "showCustomUi": True, "inputMessage": MESSAGE}
    requests = [{"setDataValidation": {
        "range": {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                  "endRowIndex": extent, "startColumnIndex": col,
                  "endColumnIndex": col + 1},
        "rule": rule}}]
    runner.retry(lambda: http.batch_update(sheet_id, {"requests": requests}))
    print(f"set the dropdown on rows {FIRST_DATA_ROW}-{extent}")

    after = runner.retry(lambda: read_state(http, sheet_id))
    after_rows = (after.get("data") or [{}])[0].get("rowData") or []
    first = after_rows[FIRST_DATA_ROW - 1].get("values") or []
    dv = (first[col].get("dataValidation") or {}) if col < len(first) else {}
    got = [v.get("userEnteredValue")
           for v in (dv.get("condition", {}).get("values") or [])]
    ok = got == OPTIONS
    print(f"\nread back    : {got}")
    print(f"dropdown set : {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
