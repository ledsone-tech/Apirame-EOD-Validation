"""Back up the live eBay workbook before any structural change. READ-ONLY.

Writes, per tab, every populated cell value plus the tab's grid properties,
into snapshots/<workday>/sheet_backup/workbook_<stamp>/. Nothing is written to
Google.

    python -m automation.backup_workbook
    python -m automation.backup_workbook --sheet-id <id>

This is the backup the integration brief requires before the destination is
modified ("Back up the destination before any live modification"). It is not a
restore tool: restoring formatting is not possible from values alone, which is
exactly why no run of this project ever rewrites a tab it did not create.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from collector import sheets_writer as sw   # noqa: E402

COLOMBO = ZoneInfo("Asia/Colombo")

STRUCTURE_FIELDS = (
    "properties(title),"
    "sheets(properties(title,sheetId,index,gridProperties,hidden),"
    "basicFilter(range,criteria),"
    "protectedRanges(description,range,editors(users,groups,domainUsersCanEdit)))"
)

#: Everything that makes a tab LOOK and BEHAVE as it does: colours, fonts,
#: borders, widths, heights, merges, banding, conditional formats, validation
#: rules, number formats and the formulas as entered. Captured per tab so a
#: design change can be compared against what was there before.
FORMAT_FIELDS = (
    "sheets("
    "properties(title,sheetId,gridProperties,tabColor),"
    "merges,basicFilter,bandedRanges,conditionalFormats,protectedRanges,"
    "data(startRow,startColumn,"
    "rowMetadata(pixelSize),columnMetadata(pixelSize,hiddenByUser),"
    "rowData(values("
    "userEnteredValue,formattedValue,"
    "userEnteredFormat(backgroundColor,borders,horizontalAlignment,"
    "verticalAlignment,wrapStrategy,numberFormat,padding,textRotation,"
    "textFormat(foregroundColor,fontFamily,fontSize,bold,italic,"
    "strikethrough,underline)),"
    "dataValidation(condition,strict,showCustomUi,inputMessage)"
    "))))"
)

#: How many leading rows of each tab carry formatting worth capturing. The
#: header band plus enough data rows to record the banding and the per-column
#: validation, which are set on the data rows and not on the header.
FORMAT_ROWS = 10


def backup(sheet_id: str, out_root: Path) -> Path:
    api = sw.open_api(None, sheet_id)
    book = api.book
    meta = book.fetch_sheet_metadata({"fields": STRUCTURE_FIELDS})

    stamp = datetime.now(COLOMBO).strftime("%d%H%M%S")
    folder = out_root / ("workbook_%s" % stamp)
    folder.mkdir(parents=True, exist_ok=True)

    (folder / "structure.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    index = []
    for s in meta["sheets"]:
        p = s["properties"]
        title = p["title"]
        g = p.get("gridProperties") or {}
        rng = "'%s'!A1:%s%d" % (
            title.replace("'", "''"),
            sw.column_letter(min(g.get("columnCount") or 26, 200)),
            min(g.get("rowCount") or 1000, 5000))
        values = book.values_get(rng).get("values") or []
        safe = title.replace("/", "_").replace("\\", "_").replace(" ", "_")
        (folder / ("%s.json" % safe)).write_text(
            json.dumps({"tab": title, "grid": g, "values": values},
                       indent=2, ensure_ascii=False), encoding="utf-8")

        # The formatting, validations, merges, banding and conditional rules.
        fmt_rng = "'%s'!A1:%s%d" % (
            title.replace("'", "''"),
            sw.column_letter(min(g.get("columnCount") or 26, 60)), FORMAT_ROWS)
        fmt = book.fetch_sheet_metadata({"ranges": [fmt_rng],
                                         "fields": FORMAT_FIELDS})
        (folder / ("%s.format.json" % safe)).write_text(
            json.dumps(fmt["sheets"][0], indent=1, ensure_ascii=False),
            encoding="utf-8")
        formulas = book.values_get(
            rng, params={"valueRenderOption": "FORMULA"}).get("values") or []
        (folder / ("%s.formulas.json" % safe)).write_text(
            json.dumps({"tab": title, "values": formulas}, indent=2,
                       ensure_ascii=False), encoding="utf-8")
        populated = sum(1 for r in values if any(str(c).strip() for c in r))
        index.append({"tab": title, "file": "%s.json" % safe,
                      "rows_returned": len(values),
                      "rows_populated": populated,
                      "cols": g.get("columnCount"),
                      "frozen": g.get("frozenRowCount", 0),
                      "has_filter": bool(s.get("basicFilter")),
                      "protected_ranges": len(s.get("protectedRanges") or [])})
        print("  %-26s %4d rows returned, %4d populated, %s cols"
              % (title, len(values), populated, g.get("columnCount")))

    (folder / "index.json").write_text(
        json.dumps({"spreadsheet": meta["properties"]["title"],
                    "sheet_id": sheet_id,
                    "captured_at_colombo": datetime.now(COLOMBO).isoformat(),
                    "tabs": index}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    return folder


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet-id", default=sw.SPREADSHEET_ID)
    ap.add_argument("--workday",
                    default=datetime.now(COLOMBO).date().isoformat())
    args = ap.parse_args()

    out = ROOT / "snapshots" / args.workday / "sheet_backup"
    print("backing up %s" % args.sheet_id)
    folder = backup(args.sheet_id, out)
    print("wrote %s" % folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
