"""
Read-only: has setupTeam18Sheet actually run on the operational workbook?

    python 06_QA/verify_sheet_structure.py --sheet-id <id>

Checks the things the Apps Script is responsible for and an uploaded .xlsx
cannot carry: the spreadsheet time zone, protected ranges, named ranges,
data-validation dropdowns, frozen headers. Reports what is there; changes
nothing.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

SHEET_ID_ENV = "EOD_TEAM18_SHEET_ID"
WANT_TZ = "Asia/Colombo"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get(SHEET_ID_ENV))
    args = ap.parse_args(argv)

    import google_credentials as gcred

    if not args.sheet_id:
        print(f"BLOCKED: pass --sheet-id or set {SHEET_ID_ENV}")
        return 2

    client = gcred.authorize(gcred.credential_path())
    book = client.open_by_key(args.sheet_id)
    meta = book.fetch_sheet_metadata()

    props = meta.get("properties", {})
    tz = props.get("timeZone")
    print("=" * 70)
    print(" OPERATIONAL WORKBOOK STRUCTURE - read-only")
    print("=" * 70)
    print(f"title      : {props.get('title')}")
    print(f"time zone  : {tz}   -> {'OK' if tz == WANT_TZ else 'WRONG'}"
          f"{'' if tz == WANT_TZ else f' (want {WANT_TZ})'}")
    print(f"locale     : {props.get('locale')}")

    named = meta.get("namedRanges", [])
    print(f"\nnamed ranges : {len(named)}")
    for n in named[:12]:
        print(f"  - {n.get('name')}")

    total_prot = 0
    print("\nper tab:")
    print(f"  {'tab':30} {'frozen':>6} {'protected':>9}")
    for sh in meta.get("sheets", []):
        p = sh["properties"]
        grid = p.get("gridProperties", {})
        frozen = grid.get("frozenRowCount", 0)
        prot = len(sh.get("protectedRanges", []))
        total_prot += prot
        print(f"  {p['title'][:30]:30} {frozen:>6} {prot:>9}")

    print(f"\ntotals: protected ranges {total_prot}")
    # Data validation is only returned with grid data, which this script does
    # not request (it would pull the whole workbook). So dropdowns are NOT
    # checked here, and their absence from this report is not evidence that
    # they are missing. Check the Task ID dropdown by opening the sheet.
    print("dropdowns: NOT CHECKED - needs grid data, see note in the source")

    verdict_tz = tz == WANT_TZ
    print("\n" + "=" * 70)
    if verdict_tz and total_prot:
        print("RESULT: time zone correct and protections present - the setup "
              "script appears to have run.")
        return 0
    if verdict_tz and not total_prot:
        print("RESULT: time zone correct but NO protected ranges. Either the "
              "setup script has not run, or it ran with EDITORS empty in "
              "warning-only mode.")
        return 1
    print("RESULT: time zone is NOT Asia/Colombo. setupTeam18Sheet has not "
          "run. TODAY() will be a day behind and Work Date will be wrong.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
