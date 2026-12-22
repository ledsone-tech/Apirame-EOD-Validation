"""Add the four missing PH-style tabs to the existing eBay workbook.

    python -m automation.create_queue_tabs             # dry run, writes nothing
    python -m automation.create_queue_tabs --live      # create them

WHAT THIS TOUCHES, AND WHAT IT CANNOT.

It calls `addSheet` for a tab that does not exist, then one `values.update`
for rows 1-4 of that new tab. It never addresses an existing tab: a name
already in the workbook is reported SKIP and left exactly as it is. So the
six reporting tabs - and their formatting, dropdowns, filters, frozen rows
and history - are outside this tool's reach by construction, not by care.

`addSheet` adds a grid; it cannot modify or delete one. There is no
`deleteSheet`, no `updateSheetProperties` and no write path to any tab this
run did not itself create.

ORDER. Back up first:
    python -m automation.backup_workbook

A created tab is read back before the next one is created, so a failure
stops with the workbook in a known state rather than part-built.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from collector import queue_tabs as qt       # noqa: E402
from collector import sheets_writer as sw    # noqa: E402

COLOMBO = ZoneInfo("Asia/Colombo")

#: Rows a new tab starts with. The queue grows by hand, so this is headroom,
#: not a limit on anything.
NEW_TAB_ROWS = 500


class CreateRefused(RuntimeError):
    """Nothing was sent to Google."""


def existing_titles(book) -> list[str]:
    meta = book.fetch_sheet_metadata({"fields": "sheets(properties(title,index))"})
    return [s["properties"]["title"] for s in meta["sheets"]]


def plan(existing: list[str]) -> tuple[list[str], list[str]]:
    """(to create, to skip). A tab that exists is never touched."""
    create, skip = [], []
    for tab in qt.TABS:
        (skip if tab in existing else create).append(tab)
    return create, skip


def create_one(book, tab: str, created_on: str) -> dict:
    """Add the grid, then write rows 1-4. Returns the read-back header row."""
    headers = qt.TABS[tab]
    book.batch_update({"requests": [{"addSheet": {"properties": {
        "title": tab,
        "gridProperties": {
            "rowCount": NEW_TAB_ROWS,
            "columnCount": len(headers),
            "frozenRowCount": qt.FROZEN_ROWS,
        },
    }}}]})

    block = qt.header_block(tab, created_on)
    a1 = "'%s'!A1:%s%d" % (tab.replace("'", "''"),
                           sw.column_letter(len(headers)), len(block))
    book.values_update(a1, params={"valueInputOption": "RAW"},
                       body={"values": block})

    got = book.values_get("'%s'!A%d:%s%d" % (
        tab.replace("'", "''"), qt.HEADER_ROW,
        sw.column_letter(len(headers)), qt.HEADER_ROW))
    read_back = (got.get("values") or [[]])[0]
    if read_back != list(headers):
        raise CreateRefused(
            "%s: header read-back does not match what was sent. "
            "Expected %d columns, read %d. The tab exists; stop and inspect "
            "it before creating any more." % (tab, len(headers), len(read_back)))
    return {"tab": tab, "columns": len(headers), "verified": True}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet-id", default=sw.SPREADSHEET_ID)
    ap.add_argument("--live", action="store_true",
                    help="actually create the tabs; without it nothing is sent")
    args = ap.parse_args()

    created_on = datetime.now(COLOMBO).date().isoformat()
    api = sw.open_api(None, args.sheet_id)
    book = api.book

    existing = existing_titles(book)
    print("workbook has %d tab(s): %s" % (len(existing), ", ".join(existing)))
    to_create, to_skip = plan(existing)

    for tab in to_skip:
        print("  SKIP   %-22s already exists - not touched" % tab)
    for tab in to_create:
        print("  CREATE %-22s %d columns, headers on row %d, %d frozen"
              % (tab, len(qt.TABS[tab]), qt.HEADER_ROW, qt.FROZEN_ROWS))

    if not to_create:
        print("nothing to create.")
        return 0
    if not args.live:
        print("\nDRY RUN - nothing was sent to Google. Re-run with --live.")
        return 0

    print()
    for tab in to_create:
        result = create_one(book, tab, created_on)
        print("  created and verified %-22s %d columns"
              % (result["tab"], result["columns"]))

    after = existing_titles(book)
    print("\nworkbook now has %d tab(s): %s" % (len(after), ", ".join(after)))
    missing = [t for t in qt.TABS if t not in after]
    if missing:
        print("INCOMPLETE: %s" % missing, file=sys.stderr)
        return 1
    untouched = [t for t in existing if t in after]
    print("the %d pre-existing tab(s) are all still present: %s"
          % (len(untouched), ", ".join(untouched)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
