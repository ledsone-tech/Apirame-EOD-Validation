"""Report which My Work layout an employee's sheet actually carries.

READ-ONLY. It writes nothing, anywhere. It answers the one question the
delivery path needs answered before it can promise anything:

    can `collector.sheet_refresh` refresh THIS sheet?

`sheet_refresh` rewrites the cache-buster in a `=IMPORTDATA(B3&"&r=...")`
formula in B4, and refuses anything else. Two layouts exist:

* **v2** - B3 holds the `/functions/v1/ph-sheet-feed` URL and B4 holds that
  formula. Refreshable, and the four teams' delivery runs on it.
* **v3** ("one-screen My Work", `fn_job_person_sheet_feed_v3`, 21 Nov 2026) -
  the system area is B:I, the employee types in A, J and K, and the feed
  comes from `mywork_page_base_url?k=<feed key>&p=`, which is NOT the
  ph-sheet-feed path. Where its IMPORTDATA lives, and whether it has one at
  all, is a property of each sheet and is what this script reads.

A staff id can be listed in `engine_config.mywork_v3_staff_ids` and still
have a v2-shaped sheet: that list says which feed BUILDS run, not which
layout the person's sheet uses. So the build version is not evidence about
the sheet, and this script reads the sheet.

Sheet ids are arguments, never stored here: CLAUDE.md forbids committing
them.

    python 06_QA/inspect_mywork_layout.py --sheet 36=<sheet id> ...
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                           # noqa: E402
from collector import sheet_refresh as srf                # noqa: E402

#: The block the v3 builder owns, and the columns the employee types in.
#: Read so that a refusal can say which layout was found, not just that the
#: formula was unrecognised.
V3_SYSTEM_RANGE = "A1:K6"


def describe(sheet_id: str, *, staff_id: str) -> dict:
    """What this sheet holds in the cells delivery depends on."""
    book = gc.authorize().open_by_key(sheet_id)
    ws = book.sheet1
    out = {"staff_id": staff_id, "tab": ws.title,
           "rows": ws.row_count, "cols": ws.col_count}

    #: `value_render_option="FORMULA"` is the whole point: the rendered
    #: value of an IMPORTDATA cell is the data it fetched, not the formula.
    grid = ws.get(V3_SYSTEM_RANGE, value_render_option="FORMULA")

    def cell(a1: str) -> str:
        col = ord(a1[0].upper()) - 65
        row = int(a1[1:]) - 1
        if row >= len(grid) or col >= len(grid[row]):
            return ""
        return str(grid[row][col] or "").strip()

    out["B3"] = cell(srf.URL_CELL)
    out["B4"] = cell(srf.FORMULA_CELL)

    #: Any IMPORTDATA anywhere in the system block, so a v3 sheet can say
    #: where its own feed formula lives instead of only failing the B4 test.
    found = []
    for r, row in enumerate(grid, start=1):
        for c, raw in enumerate(row):
            if "IMPORTDATA" in str(raw or "").upper():
                found.append(f"{chr(65 + c)}{r}")
    out["importdata_cells"] = found
    out["header_row1"] = [str(c or "").strip() for c in (grid[0] if grid
                                                         else [])][:11]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", action="append", default=[], metavar="STAFF=ID",
                    help="staff id and sheet id, e.g. 36=1mmEW...")
    args = ap.parse_args(argv)
    if not args.sheet:
        print("give at least one --sheet STAFF=SHEETID")
        return 2

    worst = 0
    for pair in args.sheet:
        staff, _, sheet_id = pair.partition("=")
        print(f"staff {staff}")
        try:
            info = describe(sheet_id, staff_id=staff)
        except Exception as exc:                            # noqa: BLE001
            print(f"  FAILED to read: {type(exc).__name__}: "
                  f"{str(exc).strip()[:200]}")
            worst = 1
            continue

        print(f"  tab            {info['tab']!r} "
              f"({info['rows']}x{info['cols']})")
        print(f"  row 1          {info['header_row1']}")
        b3, b4 = info["B3"], info["B4"]
        #: The feed key is a secret (CONTRACT §3.x): report the SHAPE of B3,
        #: never its value.
        shape = ("ph-sheet-feed URL" if srf.FEED_PATH in b3
                 else (f"something else ({len(b3)} chars)" if b3
                       else "(empty)"))
        print(f"  {srf.URL_CELL}             {shape}")
        print(f"  {srf.FORMULA_CELL}             "
              f"{b4 if 'IMPORTDATA' in b4.upper() else (b4 or '(empty)')}")
        print(f"  IMPORTDATA in  {info['importdata_cells'] or 'NOWHERE in '
                                 + V3_SYSTEM_RANGE}")

        #: The real verdict: ask the module that will actually be asked at
        #: delivery time, with a stamp that cannot match, so the answer is
        #: READY or REFUSED and never ALREADY_FRESH.
        plan = srf.plan_refresh(b4, url_cell_value=b3,
                                feed_key=_key_in(b3), stamp="00000000000000")
        print(f"  refreshable    {plan.state}: {plan.reason}")
        if plan.state == srf.REFUSED:
            worst = max(worst, 3)
    return worst


def _key_in(url: str) -> str:
    """The `k=` value already in B3.

    This script does not hold anybody's feed key and does not fetch one. It
    takes the key out of the cell it just read purely so `plan_refresh` can
    run its own B3-carries-this-employee's-key test; at delivery time the
    key comes from `ph_sheet_link` and the test is meaningful. Here it only
    confirms the formula SHAPE is refreshable.
    """
    if "k=" not in url:
        return ""
    return url.split("k=", 1)[1].split("&", 1)[0]


if __name__ == "__main__":
    raise SystemExit(main())
