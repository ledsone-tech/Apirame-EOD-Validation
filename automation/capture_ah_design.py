"""Record the agreed design of the AH workbook, so it cannot drift.

WHY THIS EXISTS.

On 2026-12-08 the team lead settled on a design and asked that a later
data update never change it. Measuring the live workbook turned up
something worth writing down: the header colour on every tab is
``#1B3445`` with a per-tab accent border underneath, and **that colour
appears nowhere in this project's code**. The design on the sheet was
applied by hand in Google Sheets. It is the lead's, not the styler's.

Two consequences:

1. The daily refreshes are safe. ``publish_ah_workbook --refresh``
   returns immediately after ``values:batchUpdate``; its formatting
   block runs only when CREATING a workbook. Values change, design does
   not. Verified, not assumed.

2. ``style_ah_workbook.py --apply`` is the hazard. It would repaint
   headers in its own Montserrat / ``#13315C`` scheme and overwrite the
   lead's work. It therefore refuses to run unless the baseline this
   script writes says the live design is its own.

Run this again, and commit the result, whenever the lead deliberately
changes the design - that is how the new look becomes the agreed one.

    python automation/capture_ah_design.py            # show
    python automation/capture_ah_design.py --write     # and save

Formatting only: no spreadsheet id, no cell value, no staff name ever
enters the baseline file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import publish_ah_workbook as pub                      # noqa: E402

API = "https://sheets.googleapis.com/v4/spreadsheets"
BASELINE = HERE.parent / "config" / "ah_design_baseline.json"

# TAB 02 carries a band strip on row 1, so its headings are row 2. Every
# other tab heads row 1. Reading row 1 everywhere measured the band and
# reported the queue's header as pale green.
HEADER_ROW = {"02 CENTRAL TASK QUEUE": 2}


def _rgb(c):
    return None if not c else [round(c.get(k, 0), 4)
                               for k in ("red", "green", "blue")]


def capture(book, s):
    # No `ranges` on this call. Adding one suppresses conditionalFormats
    # and merges, which reported 0 rules on a tab that has 22.
    meta = s.get(f"{API}/{book}?fields=sheets(properties(title,"
                 f"gridProperties,tabColor),conditionalFormats,merges)",
                 timeout=120).json()
    if "sheets" not in meta:
        raise SystemExit(f"could not read the workbook: "
                         f"{json.dumps(meta)[:300]}")
    tabs = {}
    for sh in meta["sheets"]:
        p = sh["properties"]
        g = p.get("gridProperties", {})
        title = p["title"]
        hr = HEADER_ROW.get(title, 1)
        d = s.get(f"{API}/{book}"
                  f"?ranges={urllib.parse.quote(f'{title}!A{hr}:F{hr}')}"
                  f"&fields=sheets(data(rowData(values(userEnteredFormat("
                  f"backgroundColor,textFormat,wrapStrategy,borders))),"
                  f"columnMetadata(pixelSize)))", timeout=90).json()
        dd = (d["sheets"][0].get("data") or [{}])[0]
        cells = ((dd.get("rowData") or [{}])[0].get("values") or [{}])
        uf = cells[0].get("userEnteredFormat") or {}
        tf = uf.get("textFormat") or {}
        under = ((uf.get("borders") or {}).get("bottom") or {})
        tabs[title] = {
            "header_row": hr,
            "frozen_rows": g.get("frozenRowCount", 0),
            "frozen_cols": g.get("frozenColumnCount", 0),
            "columns": g.get("columnCount"),
            "hide_gridlines": g.get("hideGridlines", False),
            "tab_colour": _rgb(p.get("tabColor")),
            "header_bg": _rgb(uf.get("backgroundColor")),
            "header_font": tf.get("fontFamily"),
            "header_size": tf.get("fontSize"),
            "header_bold": tf.get("bold"),
            "header_ink": _rgb(tf.get("foregroundColor")),
            "header_wrap": uf.get("wrapStrategy"),
            # the per-tab accent underline, the clearest sign this was
            # designed deliberately rather than written by one loop
            "header_underline": {"style": under.get("style"),
                                 "colour": _rgb(under.get("color"))},
            "conditional_formats": len(sh.get("conditionalFormats") or []),
            "merges": len(sh.get("merges") or []),
            "column_px": [c.get("pixelSize")
                          for c in (dd.get("columnMetadata") or [])],
        }
    return tabs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true",
                    help="save to config/ah_design_baseline.json")
    a = ap.parse_args()

    book = json.loads((HERE.parent / "config" / "ah_queue_workbook.json")
                      .read_text(encoding="utf-8"))["spreadsheet_id"]
    tabs = capture(book, pub.session())

    for t, v in tabs.items():
        print(f"  {t:26s} hdr row {v['header_row']} | "
              f"{v['columns']:3d} cols | frozen {v['frozen_rows']}r/"
              f"{v['frozen_cols']}c | bg {v['header_bg']} "
              f"{v['header_font']}/{v['header_size']} | "
              f"underline {v['header_underline']['style']} "
              f"{v['header_underline']['colour']} | "
              f"cf {v['conditional_formats']} | merges {v['merges']}")

    doc = {
        "_what": "the agreed design of the AH workbook",
        "_why": ("The team lead settled on this design on 2026-12-08 and "
                 "asked that a later data update never change it."),
        "_who_designed_it": (
            "The lead, by hand in Google Sheets. The header colour "
            "#1B3445 appears nowhere in this project's code, so the live "
            "design is NOT style_ah_workbook.py's output. That is why "
            "the styler refuses to run against it."),
        "_safe": ("The 17:50 and 09:00 refreshes write values only - "
                  "publish_ah_workbook --refresh returns straight after "
                  "values:batchUpdate, and its formatting block runs "
                  "only when creating a workbook."),
        "_note": ("formatting only - no spreadsheet id, no cell value, "
                  "no staff name"),
        "_captured": dt.datetime.now().strftime("%Y-%m-%dT%H:%M"),
        "tabs": tabs,
    }
    if not a.write:
        print("\nSHOW ONLY. Re-run with --write to save the baseline.")
        return 0
    BASELINE.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"\nwritten: {BASELINE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
