"""Colour a whole task row by who put the task there.

    a named human publisher   light green   #E2F0D9
    the automated/bot path    light yellow  #FFF6C8

On the Central Task Queue the colour follows the **Publisher** dropdown,
because that is the cell the lead actually touches: pick `Utharsika` and
the row turns green as she types; pick `SYSTEM` and it turns yellow. On
`Today's Assignments` there is no such dropdown, so it follows
`Attribution`, which the checkpoint already computes from verified
provenance.

A value that is neither - including blank - is left UNCOLOURED. Unknown
provenance has to look unknown; painting it yellow because most unknown
rows happen to be bot rows is the same mistake as calling every bot task
"Discord" because most of them arrive that way.

Two things make these rules survive
-----------------------------------
1. `style_team18_workbook.managed_rule` claims - and deletes - any rule
   shaped `=AND($X5<>"",OR(...))` that carries one of its own status
   tokens. `SYSTEM` and `HUMAN` *are* such tokens, so a formula in that
   shape would be wiped by the next 09:00 styling pass. These use
   `=OR($X5="...")` with no leading `AND(`, which it does not claim.
2. The styler re-adds its status rules at index 0 every run, so anything
   appended here stays BELOW them. Google applies the first matching rule,
   so a `HELD_BY_GATE_NOT_DELIVERED` cell keeps its red and only the rest
   of the row takes the source colour. Validation highlighting is
   preserved by construction, not by a special case.

Run:
    python automation/add_source_row_colours.py --sheet-id <id>
    python automation/add_source_row_colours.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

HEADER_ROW = 4
FIRST_DATA_ROW = 5

#: Sampled from the operator's screenshot (Screenshot 2026-11-19 154945.png,
#: 93.8% of its pixels), not guessed at.
SYSTEM_FILL = "#FFF6C8"
HUMAN_FILL = "#E2F0D9"

#: header -> ((value, fill), ...). One rule per (column, fill) is emitted,
#: so five publisher values cost two rules, not five.
COLUMN_TOKENS: dict[str, tuple[tuple[str, str], ...]] = {
    # The dropdown the lead uses. Its five values are the sheet's own,
    # read from the live data validation, not invented here.
    "Publisher": (
        ("Utharsika", HUMAN_FILL),
        ("Sathees", HUMAN_FILL),
        ("MD", HUMAN_FILL),
        ("SYSTEM", SYSTEM_FILL),
        ("Discord", SYSTEM_FILL),
    ),
    # Computed by the checkpoint from Assignment Source / Assigned By.
    "Attribution": (
        ("HUMAN", HUMAN_FILL),
        ("SYSTEM", SYSTEM_FILL),
    ),
    # Written by the mirror import. Kept as a fallback on the queue for a
    # row whose Publisher cell is empty.
    "Task Source": (
        ("MANUAL_QUEUE", HUMAN_FILL),
        ("BOT_ASSIGNED", SYSTEM_FILL),
    ),
}

#: tab -> the columns to colour from, in PRIORITY order. Publisher first on
#: the queue: it is what the lead changes, so it must win over the stored
#: Task Source if the two ever disagree.
TAB_COLUMNS: dict[str, tuple[str, ...]] = {
    "Today's Assignments": ("Attribution",),
    "Central Task Queue": ("Publisher", "Task Source"),
}

ALL_TOKENS = {v for toks in COLUMN_TOKENS.values() for v, _ in toks}


def rgb(h: str) -> dict:
    return {"red": int(h[1:3], 16) / 255.0,
            "green": int(h[3:5], 16) / 255.0,
            "blue": int(h[5:7], 16) / 255.0}


def a1_col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def formula(col_letter: str, values: list[str]) -> str:
    """`=OR($D5="Utharsika",$D5="Sathees")` - deliberately not `=AND($...`.

    See the module docstring: the `AND(`-prefixed shape is what the daily
    styling pass recognises as its own and deletes.
    """
    tests = ",".join(f'${col_letter}{FIRST_DATA_ROW}="{v}"' for v in values)
    return f"=OR({tests})"


def is_ours(cf: dict) -> bool:
    """A rule this script wrote, so a re-run replaces rather than stacks."""
    rule = cf.get("booleanRule") or {}
    cond = rule.get("condition") or {}
    if cond.get("type") != "CUSTOM_FORMULA":
        return False
    vals = [(v.get("userEnteredValue") or "")
            for v in (cond.get("values") or [])]
    if not vals:
        return False
    f = vals[0]
    # `=$T5="BOT_ASSIGNED"` is the shape an earlier version of this script
    # wrote. It is still recognised so a re-run REPLACES those rules
    # instead of leaving them underneath the new ones, where they would
    # quietly keep colouring rows by a column the lead no longer edits.
    if not (f.startswith("=OR($") or f.startswith("=$")):
        return False
    return any(f'="{tok}"' in f for tok in ALL_TOKENS)


def build(sheet_id: int, title: str, header: list[str], last_row: int,
          existing: list[dict]) -> tuple[list, dict]:
    wanted = TAB_COLUMNS.get(title, ())
    present = [c for c in wanted if c in header]
    if not present:
        return [], {"skipped": f"none of {wanted} is a column here"}

    reqs: list = []
    removed = 0
    for i, cf in reversed(list(enumerate(existing))):
        if is_ours(cf):
            reqs.append({"deleteConditionalFormatRule":
                         {"sheetId": sheet_id, "index": i}})
            removed += 1

    tail = max(len(existing) - removed, 0)
    width = len(header)
    described: list[str] = []
    for name in present:
        col = header.index(name) + 1
        letter = a1_col(col)
        by_fill: dict[str, list[str]] = {}
        for value, fill in COLUMN_TOKENS[name]:
            by_fill.setdefault(fill, []).append(value)
        for fill, values in by_fill.items():
            reqs.append({"addConditionalFormatRule": {
                "index": tail,
                "rule": {
                    "ranges": [{"sheetId": sheet_id,
                                "startRowIndex": FIRST_DATA_ROW - 1,
                                "endRowIndex": max(last_row, FIRST_DATA_ROW),
                                "startColumnIndex": 0,
                                "endColumnIndex": width}],
                    "booleanRule": {
                        "condition": {"type": "CUSTOM_FORMULA", "values": [
                            {"userEnteredValue": formula(letter, values)}]},
                        "format": {"backgroundColor": rgb(fill)}}}}})
            tail += 1
            described.append(f"{letter} ({name}) {'/'.join(values)} -> {fill}")

    return reqs, {"columns": present, "removed": removed,
                  "width": width, "last_row": last_row,
                  "described": described}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--tabs", nargs="*", default=list(TAB_COLUMNS))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gc
    book = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE")) \
        .open_by_key(args.sheet_id)

    print(f"mode: {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}\n")
    meta = book.fetch_sheet_metadata({
        "fields": "sheets.properties,sheets.conditionalFormats"})
    by_title = {s["properties"]["title"]: s for s in meta["sheets"]}

    total = 0
    for title in args.tabs:
        sh = by_title.get(title)
        if sh is None:
            print(f"  {title!r}: NOT FOUND"); continue
        ws = book.worksheet(title)
        header = [h.strip() for h in ws.row_values(HEADER_ROW)]
        last = len(ws.col_values(1))
        reqs, rep = build(sh["properties"]["sheetId"], title, header, last,
                          sh.get("conditionalFormats") or [])
        if "skipped" in rep:
            print(f"  {title!r}: skipped - {rep['skipped']}"); continue
        print(f"  {title!r}  rows {FIRST_DATA_ROW}-{rep['last_row']}, "
              f"{rep['width']} cols")
        for d in rep["described"]:
            print(f"      {d}")
        print(f"      replaces {rep['removed']} previous rule(s); status "
              f"colours keep priority")
        total += len(reqs)
        if args.apply and reqs:
            book.batch_update({"requests": reqs})

    print(f"\n{total} request(s) {'sent' if args.apply else 'planned'}")
    if not args.apply:
        print("DRY RUN: nothing was written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
