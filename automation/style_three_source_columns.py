"""Format the appended three-source columns on the live Utharsika tabs.

    python automation/style_three_source_columns.py --dry-run
    python automation/style_three_source_columns.py --live

Two jobs:

1. **Header styling** for the appended columns, matching the banner the
   rest of row 4 already uses, so the new columns do not read as a
   foreign bolt-on.

2. **Full-row source colours** on `Escalation History`, as
   CONDITIONAL formats keyed on the `Source` column:

       MY_WORK             #FCE4EC   light pink
       PH_DAILY_REGISTER   #EDE7F6   light purple
       CENTRAL_TASK_QUEUE  #E3F2FD   light blue

   Conditional rather than static on purpose. A static colour has to be
   re-applied for every row the next checkpoint adds, and a run that
   dies between writing a row and colouring it leaves a row that looks
   like a different source. A rule colours whatever is there, including
   rows written months from now, and costs one API call once.

Idempotence
-----------
`setDataValidation` is additive by range and so are conditional
formats: applying these twice would stack duplicate rules that are
invisible in the UI and impossible to reason about later. This is how
the DM queue dropdowns ended up on the wrong columns. So the script
DELETES the rules it owns - identified by their exact colour and range
- before adding them, and adds nothing it cannot first remove.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import team18_migration as mig          # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"

ESCALATIONS = "Escalation History"

SOURCE_COLOURS = {
    "MY_WORK": "#FCE4EC",
    "PH_DAILY_REGISTER": "#EDE7F6",
    "CENTRAL_TASK_QUEUE": "#E3F2FD",
}

#: The appended header's look. Taken from what row 4 already carries so
#: the new columns match rather than approximate.
HEADER_BG = "#37474F"
HEADER_FG = "#FFFFFF"


def rgb(hex_colour: str) -> dict:
    h = hex_colour.lstrip("#")
    return {"red": int(h[0:2], 16) / 255,
            "green": int(h[2:4], 16) / 255,
            "blue": int(h[4:6], 16) / 255}


def close(a: dict, b: dict, tol: float = 0.004) -> bool:
    """Google round-trips colours through 0..1 floats, so an equality
    test on the way back fails on the last decimal place."""
    return all(abs(a.get(k, 0) - b.get(k, 0)) <= tol
               for k in ("red", "green", "blue"))


def read_state(session):
    r = session.get(f"{SHEETS}/{TEAM18_ID}", params={"fields":
        "sheets(properties(sheetId,title,gridProperties(columnCount,"
        "rowCount)),conditionalFormats)"})
    if r.status_code != 200:
        raise RuntimeError(f"read failed [{r.status_code}]: "
                           f"{r.text[:200]}")
    out = {}
    for sh in r.json()["sheets"]:
        p = sh["properties"]
        out[p["title"]] = {
            "sheet_id": p["sheetId"],
            "columns": p.get("gridProperties", {}).get("columnCount", 26),
            "rows": p.get("gridProperties", {}).get("rowCount", 1000),
            "formats": sh.get("conditionalFormats") or []}
    return out


def header_requests(state, headers_by_tab) -> list:
    """Style only the appended header cells."""
    out = []
    for title, additions in mig.ADDITIONS.items():
        info = state[title]
        width = len(additions)
        start = len(headers_by_tab[title]) - width
        out.append({"repeatCell": {
            "range": {"sheetId": info["sheet_id"],
                      "startRowIndex": mig.HEADER_ROW - 1,
                      "endRowIndex": mig.HEADER_ROW,
                      "startColumnIndex": start,
                      "endColumnIndex": start + width},
            "cell": {"userEnteredFormat": {
                "backgroundColor": rgb(HEADER_BG),
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
                "textFormat": {"bold": True,
                               "foregroundColor": rgb(HEADER_FG),
                               "fontSize": 10}}},
            "fields": "userEnteredFormat(backgroundColor,"
                      "horizontalAlignment,verticalAlignment,"
                      "wrapStrategy,textFormat)"}})
    return out


def mine(fmt, sheet_id) -> bool:
    """Is this one of the three rules this script owns?

    Matched on its colour AND its single-condition custom formula, so a
    rule somebody else added to the tab is never deleted.
    """
    rng = (fmt.get("ranges") or [{}])[0]
    if rng.get("sheetId") != sheet_id:
        return False
    rule = fmt.get("booleanRule") or {}
    bg = (rule.get("format") or {}).get("backgroundColor") or {}
    if not any(close(bg, rgb(c)) for c in SOURCE_COLOURS.values()):
        return False
    cond = rule.get("condition") or {}
    if cond.get("type") != "CUSTOM_FORMULA":
        return False
    text = ((cond.get("values") or [{}])[0]).get("userEnteredValue", "")
    return "$S" in text


def colour_requests(state, headers) -> tuple[list, int]:
    """Delete the rules we own, then add them back. Never stack."""
    info = state[ESCALATIONS]
    sheet_id = info["sheet_id"]
    hdr = headers[ESCALATIONS]
    if "Source" not in hdr:
        raise RuntimeError(
            f"{ESCALATIONS} has no 'Source' column; the migration must "
            f"run before the colours")
    src_i = hdr.index("Source")
    src_a1 = ""
    n = src_i + 1
    while n:
        n, rem = divmod(n - 1, 26)
        src_a1 = chr(65 + rem) + src_a1

    out = []
    # Delete highest-index first: each delete reindexes the rest.
    owned = [i for i, f in enumerate(info["formats"])
             if mine(f, sheet_id)]
    for i in reversed(owned):
        out.append({"deleteConditionalFormatRule":
                    {"sheetId": sheet_id, "index": i}})

    full_row = {"sheetId": sheet_id,
                "startRowIndex": mig.HEADER_ROW,
                "endRowIndex": info["rows"],
                "startColumnIndex": 0,
                "endColumnIndex": len(hdr)}
    for source, colour in SOURCE_COLOURS.items():
        out.append({"addConditionalFormatRule": {
            "index": 0,
            "rule": {
                "ranges": [full_row],
                "booleanRule": {
                    "condition": {
                        "type": "CUSTOM_FORMULA",
                        "values": [{"userEnteredValue":
                                    f'=$%s5="%s"' % (src_a1, source)}]},
                    "format": {"backgroundColor": rgb(colour)}}}}})
    return out, len(owned)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import google_credentials as gc
    session = gc.authorize().http_client.session

    state = read_state(session)

    def a1(t):
        return "'" + t.replace("'", "''") + "'"

    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges",
                               f"{a1(t)}!A{mig.HEADER_ROW}:BZ"
                               f"{mig.HEADER_ROW}")
                              for t in mig.ADDITIONS])
    headers = {}
    for title, vr in zip(mig.ADDITIONS, got.json()["valueRanges"]):
        rows = vr.get("values") or [[]]
        headers[title] = [str(c).strip() for c in (rows[0] if rows else [])
                          if str(c).strip()]

    for title, additions in mig.ADDITIONS.items():
        tail = headers[title][-len(additions):]
        if tuple(tail) != tuple(additions):
            print(f"refused: {title} does not end with the appended "
                  f"columns. Run the migration first.")
            return 2

    hreqs = header_requests(state, headers)
    creqs, replaced = colour_requests(state, headers)

    print(f"header styling     {len(hreqs)} range(s)")
    for title, additions in mig.ADDITIONS.items():
        start = len(headers[title]) - len(additions) + 1
        print(f"  {title:<24} {len(additions)} cells from column {start}")
    print(f"\nsource colours     {ESCALATIONS}, full row, "
          f"{len(SOURCE_COLOURS)} rules")
    for s, c in SOURCE_COLOURS.items():
        print(f"  {s:<20} {c}")
    print(f"  existing rules of ours to replace: {replaced}")

    if not args.live:
        print("\nDRY RUN: nothing applied.")
        return 0

    r = session.post(f"{SHEETS}/{TEAM18_ID}:batchUpdate",
                     json={"requests": hreqs + creqs})
    if r.status_code != 200:
        print(f"\nFAILED [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"\napplied            {len(hreqs + creqs)} request(s)")

    after = read_state(session)
    owned = [f for f in after[ESCALATIONS]["formats"]
             if mine(f, after[ESCALATIONS]["sheet_id"])]
    print(f"read-back          {len(owned)} source rule(s) present "
          f"(expected {len(SOURCE_COLOURS)})")
    if len(owned) != len(SOURCE_COLOURS):
        print("  the rule count is wrong; inspect before re-running, "
              "because a second run would stack more.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
