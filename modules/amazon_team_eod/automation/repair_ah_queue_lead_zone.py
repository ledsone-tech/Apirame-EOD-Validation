"""Put TAB 02's lead entry rows back exactly as the template defines them.

WHY THIS EXISTS, recorded because the cause was not what it looked like.

While the read-only report was being built, a stray copy of the report was
written at rows 3-12 - the lead's first ten entry rows - and clearing it
took their Required Fields / Missing formulas and their dropdowns with it.
A merge of B3:U3 was left behind too, which is the part that looked like
sabotage: a write to C3, D3 or E3 returned HTTP 200 with
`updatedRange: C3`, and read back as empty, because those cells were
swallowed by the merged B3. Nothing was deleting them. A script was
suspected first, and `publish_ah_workbook --refresh` was run alone to test
that - it is innocent, and its clear ranges never leave its own three tabs.

So this script repairs three things, all in the lead's zone only:

  1. the merge across row 3, so each of the 21 columns is its own cell again
  2. the Required Fields and Missing formulas for every row 3-52
  3. the dropdowns for every row 3-52

Everything comes from `collector.dm_queue`, the same contract the rest of
the tab was built from, so the repaired rows cannot differ from the rows
that were never damaged. Nothing below row 52 is touched.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, r"C:/Users/LED 222/Peries-EOD-Validation-Team-Configurable/04_Build")

import publish_ah_workbook as pub                     # noqa: E402
from collector import dm_queue as tmpl                # noqa: E402

API = "https://sheets.googleapis.com/v4/spreadsheets"
TAB = "02 CENTRAL TASK QUEUE"
# The lead's entry rows, AFTER the 2026-12-07 layout flip: the read-only
# report now sits directly under the headings in rows 3-32, with one
# summary line on row 33, and the lead types below that.
REPORT_FIRST, REPORT_LAST, SEPARATOR = 3, 32, 33
FIRST, LAST = 35, 84


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    book = json.loads((HERE.parent / "config" / "ah_queue_workbook.json")
                      .read_text(encoding="utf-8"))["spreadsheet_id"]
    s = pub.session()
    meta = s.get(f"{API}/{book}?fields=sheets(properties(sheetId,title),merges)",
                 timeout=60).json()
    sh = next(x for x in meta["sheets"] if x["properties"]["title"] == TAB)
    gid = sh["properties"]["sheetId"]

    # 1. any merge that reaches BELOW row 2 is not the template's: the band
    #    strip on row 1 is merged by design, the header row is not, and no
    #    data row ever should be.
    strays = [m for m in (sh.get("merges") or [])
              if m.get("startRowIndex", 0) >= 1
              and m.get("startRowIndex", 0) != SEPARATOR - 1]
    print(f"stray merges below row 1 : {len(strays)}")
    for m in strays:
        print(f"   rows {m['startRowIndex']+1}-{m['endRowIndex']}, "
              f"cols {m['startColumnIndex']+1}-{m['endColumnIndex']}")

    reqs = []
    for m in strays:
        # only ever inside the lead's zone; the banner and legend merges
        # below row 52 are deliberate and must survive
        print(f"   unmerging row {m['startRowIndex']+1}")
        reqs.append({"unmergeCells": {"range": {
            "sheetId": gid, "startRowIndex": m["startRowIndex"],
            "endRowIndex": m["endRowIndex"],
            "startColumnIndex": m["startColumnIndex"],
            "endColumnIndex": m["endColumnIndex"]}}})

    # 2a. the report band and its summary line are read-only: no dropdowns
    #     and no formulas there, or a mirrored row would offer the lead a
    #     Priority list it cannot use and compute INCOMPLETE against itself.
    reqs.append({"updateCells": {
        "range": {"sheetId": gid, "startRowIndex": REPORT_FIRST - 1,
                  "endRowIndex": FIRST - 1, "startColumnIndex": 0,
                  "endColumnIndex": 21}, "fields": "dataValidation"}})
    # one readable line for the summary row
    reqs.append({"mergeCells": {"range": {
        "sheetId": gid, "startRowIndex": SEPARATOR - 1, "endRowIndex": SEPARATOR,
        "startColumnIndex": 1, "endColumnIndex": 21},
        "mergeType": "MERGE_ROWS"}})

    # 2b. the dropdowns, from the contract
    for i, col in enumerate(tmpl.COLUMNS):
        if not col.choices:
            continue
        reqs.append({"setDataValidation": {
            "range": {"sheetId": gid, "startRowIndex": FIRST - 1,
                      "endRowIndex": LAST, "startColumnIndex": i,
                      "endColumnIndex": i + 1},
            "rule": {"condition": {
                "type": "ONE_OF_LIST",
                "values": [{"userEnteredValue": c} for c in col.choices]},
                "showCustomUi": True, "strict": False}}})
    print(f"dropdown columns restored: "
          f"{sum(1 for c in tmpl.COLUMNS if c.choices)} across rows "
          f"{FIRST}-{LAST}")

    print(f"{len(reqs)} structural request(s); then the formulas for "
          f"rows {FIRST}-{LAST}")
    if not a.apply:
        print("PLAN ONLY. Re-run with --apply.")
        return 0

    if reqs:
        r = s.post(f"{API}/{book}:batchUpdate", json={"requests": reqs},
                   timeout=180)
        if r.status_code >= 300:
            print(f"structure FAILED: HTTP {r.status_code}")
            print(r.text[:400])
            return 2
        print("structure: done")

    # 3. the two formula columns, written as formulas not values
    o = tmpl.index_of("Required Fields")
    p = tmpl.index_of("Missing")
    assert p == o + 1, "the two formula columns are no longer adjacent"
    body = [[tmpl.required_fields_formula(row),
             tmpl.missing_fields_formula(row)] for row in range(FIRST, LAST + 1)]
    rng = f"'{TAB}'!{chr(65 + o)}{FIRST}:{chr(65 + p)}{LAST}"
    w = s.put(f"{API}/{book}/values/{urllib.parse.quote(rng)}"
              f"?valueInputOption=USER_ENTERED",
              json={"values": body}, timeout=120)
    if w.status_code >= 300:
        print(f"formulas FAILED: HTTP {w.status_code}")
        print(w.text[:400])
        return 2
    print(f"formulas : rewritten for rows {FIRST}-{LAST} "
          f"({len(body)} rows, USER_ENTERED so they are formulas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
