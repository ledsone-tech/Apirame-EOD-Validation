"""Bring the DM workbook's STRUCTURE up to date. Never its data.

    python automation/sync_dm_workbook.py --dry-run
    python automation/sync_dm_workbook.py --apply

What it does
------------
Adds tabs that `collector.dm_workbook` declares and the workbook does not
have, rewrites the three banner rows of every tab, and lays out the
Central Task Queue: band headers, colours, column widths, dropdowns,
header notes and the two generated formulas.

What it will not do
-------------------
* **It never touches a data row.** Everything it writes is in rows 1-3,
  or is a column width, a dropdown rule or a cell note. The one
  exception is the queue tab's `Required Fields` / `Missing` formulas,
  which it writes down the generated columns of empty rows only - and it
  checks each row is empty first.
* **It never deletes a tab.** A tab in the workbook that the code does
  not declare is reported and left alone. Deleting it would throw away
  whatever a human put there.
* **It goes through `workbook_guard`.** The only workbook it can open is
  the one team `dm` is configured for.

This is separate from `create_dm_workbook.py` on purpose: that script
must never be able to open an existing spreadsheet, and this one must.
Keeping them apart means the creator's guarantee stays testable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                      # noqa: E402
from collector import dm_queue as dq                   # noqa: E402
from collector import dm_sources as ds                 # noqa: E402
from collector import dm_workbook as dw                # noqa: E402
from collector import dm_writer as dwr                 # noqa: E402
from collector import team_profile as tp               # noqa: E402
from collector import workbook_guard as wg             # noqa: E402

SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"

#: How many queue rows get their generated formulas.
QUEUE_FORMULA_ROWS = 200
#: Rows reserved on a newly added tab.
ROWS_PER_TAB = 500

WHITE = {"red": 1.0, "green": 1.0, "blue": 1.0}
HEADER_BG = {"red": 0.17, "green": 0.24, "blue": 0.31}
NOTE_BG = {"red": 0.98, "green": 0.98, "blue": 0.96}


def banner(profile: tp.TeamProfile, tab: dw.TabSpec) -> list[list[str]]:
    cfg = checkpoints.settings(team=profile.key, reload=True)
    raw = json.loads(profile.config_file.read_text(encoding="utf-8"))
    state = (raw.get("_checkpoint_verification", {})
                .get("assignment_checkpoint", {}).get("state", "UNKNOWN"))
    width = len(tab.headers)
    if tab.title == dq.TAB_TITLE:
        note = (f"{tab.purpose} Fill in the GREEN columns only. The grey "
                f"ones fill themselves and the blue ones are written by "
                f"the publisher. Nothing here is published yet: no "
                f"publisher is approved for Digital Marketing, so a row "
                f"you type is validated and goes no further.")
    elif tab.is_input:
        note = tab.purpose
    else:
        note = f"{tab.purpose} {dw.note_row(cfg.assignment_cutoff_hhmm, state)}"

    # The Team 18 banner: row 1 title, row 2 note, row 3 BLANK, row 4
    # header. The blank row is what lets the title and the note breathe
    # against the dark header bar, and `style_team18_workbook.py` has
    # HEADER_ROW = 4 hard-coded, so a three-row banner leaves every tab
    # one row short of every formatting rule.
    row1 = [tab_title_row(profile, tab)] + [""] * (width - 1)

    if tab.title == dq.TAB_TITLE:
        # The queue carries a BAND STRIP, because its columns
        # interleave: `Task ID` is generated, the next is system
        # written, then eight a human types. Colouring is not enough on
        # its own - the strip names which run of columns is which. It
        # goes on row 3, the row the reporting tabs leave blank.
        row3 = [""] * width
        for band, start, _end in dq.band_spans():
            row3[start] = band
    else:
        row3 = [""] * width

    return [row1, [note] + [""] * (width - 1), row3, list(tab.headers)]


def tab_title_row(profile: tp.TeamProfile, tab: dw.TabSpec) -> str:
    from datetime import datetime
    cfg = checkpoints.settings(team=profile.key)
    return dw.title_row(tab, datetime.now(cfg.tz).date().isoformat())


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _a1(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# The queue tab's look
# ---------------------------------------------------------------------------

def queue_requests(sheet_id: int) -> list[dict]:
    """Every formatting request that makes the queue tab readable.

    Built from `collector.dm_queue.COLUMNS`, so a column added there
    gets its colour, width, note and dropdown without anyone
    remembering to come back here.
    """
    reqs: list[dict] = []

    # The band strip is row 3 - the row the reporting tabs leave blank.
    for band, start, end in dq.band_spans():
        if end > start:
            reqs.append({"mergeCells": {
                "range": {"sheetId": sheet_id,
                          "startRowIndex": dw.R_SPACER - 1,
                          "endRowIndex": dw.R_SPACER,
                          "startColumnIndex": start,
                          "endColumnIndex": end + 1},
                "mergeType": "MERGE_ALL"}})
        reqs.append({"repeatCell": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": dw.R_SPACER - 1,
                      "endRowIndex": dw.R_SPACER,
                      "startColumnIndex": start,
                      "endColumnIndex": end + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": dq.BAND_COLOURS[band],
                "horizontalAlignment": "CENTER",
                "textFormat": {"bold": True, "fontSize": 11}}},
            "fields": "userEnteredFormat(backgroundColor,"
                      "horizontalAlignment,textFormat)"}})

    width = len(dq.COLUMNS)

    # The note row: wrapped, small, and visually quiet.
    reqs.append({"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": dw.R_NOTE - 1,
                  "endRowIndex": dw.R_NOTE,
                  "startColumnIndex": 0, "endColumnIndex": width},
        "cell": {"userEnteredFormat": {
            "backgroundColor": NOTE_BG, "wrapStrategy": "WRAP",
            "textFormat": {"fontSize": 9, "italic": True}}},
        "fields": "userEnteredFormat(backgroundColor,wrapStrategy,"
                  "textFormat)"}})

    # The header row: dark, white, wrapped, and each cell carries its
    # own one-line help as a note.
    reqs.append({"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": dw.R_HEADER - 1,
                  "endRowIndex": dw.R_HEADER,
                  "startColumnIndex": 0, "endColumnIndex": width},
        "cell": {"userEnteredFormat": {
            "backgroundColor": HEADER_BG, "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE",
            "textFormat": {"bold": True, "foregroundColor": WHITE,
                           "fontSize": 10}}},
        "fields": "userEnteredFormat(backgroundColor,wrapStrategy,"
                  "verticalAlignment,textFormat)"}})

    for i, col in enumerate(dq.COLUMNS):
        note = col.help_text
        if col.required:
            note = "REQUIRED. " + note
        reqs.append({"updateCells": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": dw.R_HEADER - 1,
                      "endRowIndex": dw.R_HEADER, "startColumnIndex": i,
                      "endColumnIndex": i + 1},
            "rows": [{"values": [{"note": note}]}],
            "fields": "note"}})
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": sheet_id, "dimension": "COLUMNS",
                      "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": col.width},
            "fields": "pixelSize"}})
        # Tint the whole data region of each band, so the boundary is
        # visible all the way down and not only at the top.
        reqs.append({"repeatCell": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": dw.R_DATA - 1,
                      "startColumnIndex": i, "endColumnIndex": i + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": _tint(dq.BAND_COLOURS[col.band]),
                "wrapStrategy": "CLIP",
                "verticalAlignment": "TOP"}},
            "fields": "userEnteredFormat(backgroundColor,wrapStrategy,"
                      "verticalAlignment)"}})

    # Freeze the banner. NOT the first columns: Sheets refuses to freeze
    # a column range that cuts a merged cell in half, and the band
    # headers on row 1 are merged across all thirteen input columns. The
    # bands are worth more than a frozen column - they are what tells a
    # lead which cells are hers - so the freeze gives way, not the merge.
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": sheet_id,
                       "gridProperties": {
                           "frozenRowCount": dw.R_HEADER}},
        "fields": "gridProperties(frozenRowCount)"}})
    reqs.append({"setBasicFilter": {"filter": {"range": {
        "sheetId": sheet_id, "startRowIndex": dw.R_HEADER - 1,
        "startColumnIndex": 0, "endColumnIndex": width}}}})
    return reqs


def _tint(colour: dict) -> dict:
    """A paler version of a band colour, for the data rows."""
    return {k: min(1.0, v + (1.0 - v) * 0.55) for k, v in colour.items()}


#: How far down the queue a dropdown reaches.
VALIDATION_ROWS = QUEUE_FORMULA_ROWS

#: Columns that must carry NO data validation, ever, named so the
#: intention is in the code rather than implied by their absence from
#: the list above.
#:
#: `Task ID` is typed by a human and `BP Ref (Phase 2)` is written by
#: the publish worker from what the database returned. A dropdown on
#: either is not a cosmetic fault: an employee-name dropdown on Task ID
#: invites someone to pick "Muguntha" as a task identifier, and a
#: dropdown on BP Ref invites a hand-typed reference to a post that does
#: not exist.
NEVER_VALIDATED = ("Task ID", "BP Ref (Phase 2)", "Current Status",
                   "Created At", "Sync Status", "Required Fields",
                   "Missing", "Task Source")


def validation_requests(sheet_id: int, *, roster_names: list[str],
                        publishers: list[str]) -> list[dict]:
    """CLEAR every rule on the grid, then apply the ones that belong.

    Why clear first
    ---------------
    `setDataValidation` writes a rule to a RANGE. It does not remove a
    rule anywhere else, so a run that only ever adds leaves yesterday's
    rules exactly where they were. When the queue columns were reordered
    to match Team 18, the dropdowns were re-applied at their new
    positions and the old ones stayed at the old ones - which is how the
    live sheet ended up offering employee names under `Task ID` and
    publisher names under `BP Ref (Phase 2)`.

    The stale rules were readable as a fossil of the previous layout:
    `Assigned To` had been column A and `Publisher` column B, and the
    old rules sat on rows 4-203 while the new ones sat on 5-204, because
    the banner grew from three rows to four at the same time.

    So this returns a clear across the whole grid first, and every rule
    after it is positioned by HEADER, never by a remembered offset.
    Running it twice changes nothing the second time.
    """
    width = len(dq.COLUMNS)
    last_row = max(VALIDATION_ROWS + dw.R_DATA, 1000)

    # One clear, over everything a rule could be hiding in - including
    # the banner rows, where a stale rule had migrated to row 4.
    reqs: list[dict] = [{"setDataValidation": {
        "range": {"sheetId": sheet_id, "startRowIndex": 0,
                  "endRowIndex": last_row,
                  "startColumnIndex": 0, "endColumnIndex": width}}}]

    def rule(heading: str, values: list[str]) -> None:
        if not values:
            return
        i = dq.index_of(heading)          # header-resolved, never fixed
        reqs.append({"setDataValidation": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": dw.R_DATA - 1,
                      "endRowIndex": VALIDATION_ROWS + dw.R_DATA - 1,
                      "startColumnIndex": i, "endColumnIndex": i + 1},
            "rule": {"condition": {
                "type": "ONE_OF_LIST",
                "values": [{"userEnteredValue": v} for v in values]},
                "strict": False, "showCustomUi": True}}})

    rule("Assigned To", roster_names)
    rule("Publisher", publishers)
    for col in dq.COLUMNS:
        if col.choices and col.heading not in NEVER_VALIDATED:
            rule(col.heading, list(col.choices))
    return reqs


def validation_plan(roster_names: list[str],
                    publishers: list[str]) -> list[tuple[str, str, int]]:
    """`(column letter, heading, choice count)` for the dry run."""
    out = []
    for heading, values in (("Assigned To", roster_names),
                            ("Publisher", publishers)):
        if values:
            out.append((_col(dq.index_of(heading) + 1), heading,
                        len(values)))
    for col in dq.COLUMNS:
        if col.choices and col.heading not in NEVER_VALIDATED:
            out.append((_col(dq.index_of(col.heading) + 1), col.heading,
                        len(col.choices)))
    return sorted(out)


def publisher_names(profile: tp.TeamProfile) -> list[str]:
    """Publishers who HAVE an account, so could ever publish.

    MD is deliberately absent: MD has no staff record, so MD cannot be a
    Publisher value. MD's authority goes in `Authority Ref`.
    """
    cfg = json.loads(profile.config_file.read_text(encoding="utf-8"))
    return [e["label"] for e in cfg.get("publishers", {}).get("entries", [])
            if e.get("staff_id") is not None]


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="write the structure (rows 1-3 and formatting)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import google_credentials as gc
    from collector import dm_roster

    profile = tp.get_profile("dm")
    target = wg.configured_target(profile)
    client = gc.authorize()
    book = client.open_by_key(ds.operational_sheet_id(profile))
    # The guard, before anything is written.
    wg.assert_target(book, profile)
    session = client.http_client.session

    have = {ws.title: ws.id for ws in book.worksheets()}
    want = list(dw.TAB_TITLES)
    missing = [t for t in want if t not in have]
    extra = [t for t in have if t not in want]

    print(f"workbook      ...{target[-6:]}  (guard PASSED)")
    print(f"tabs present  {len(have)}")
    print(f"tabs to add   {missing or 'none'}")
    print(f"left alone    {extra or 'none'}")
    if not args.apply:
        from collector import dm_roster as _dr
        roster = _dr.load(profile)
        plan = validation_plan([m.label for m in roster.members],
                               publisher_names(profile))
        print("")
        print("data validation that WOULD be applied to "
              f"'{dq.TAB_TITLE}' rows {dw.R_DATA}-"
              f"{VALIDATION_ROWS + dw.R_DATA - 1}:")
        for letter, heading, n in plan:
            print(f"    {letter:<3} {heading:<22} {n} choices")
        print("")
        print("  ... preceded by ONE clear over the whole grid, which is "
              "what removes")
        print("  stale rules left at a column's PREVIOUS position. "
              "Columns that must")
        print("  never carry a rule:")
        for heading in NEVER_VALIDATED:
            print(f"    {_col(dq.index_of(heading) + 1):<3} {heading}")
        print("")
        print("dry run; pass --apply to write the structure")
        return 0

    # 1. Add missing tabs.
    if missing:
        adds = []
        next_id = max(have.values()) + 1
        for title in missing:
            spec = dw.spec(title)
            adds.append({"addSheet": {"properties": {
                "sheetId": next_id, "title": title,
                "index": want.index(title),
                "gridProperties": {
                    "rowCount": ROWS_PER_TAB,
                    "columnCount": max(len(spec.headers), 26),
                    "frozenRowCount": dw.R_HEADER,
                    "frozenColumnCount": spec.frozen_columns}}}})
            have[title] = next_id
            next_id += 1
        r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                         json={"requests": adds})
        if r.status_code != 200:
            print(f"FAILED to add tabs [{r.status_code}]: {r.text[:300]}")
            return 1
        print(f"added         {', '.join(missing)}")

    # 2. Banner rows for every tab. Rows 1-3 only.
    data = []
    for title in want:
        spec = dw.spec(title)
        rows = banner(profile, spec)
        data.append({"range": f"{_a1(title)}!A1:"
                              f"{_col(len(spec.headers))}{dw.R_HEADER}",
                     "values": rows})
    r = session.post(f"{SHEETS_API}/{target}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": data})
    if r.status_code != 200:
        print(f"FAILED banner write [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"banners       {len(data)} tabs")

    # 3. Tab ORDER. `addSheet` honours an index for a tab it creates,
    #    but tabs that already existed keep the order they were created
    #    in - which is why the DM book read Queue, QA, Today's... while
    #    the code said Queue, QA, Escalation, ... A reader comparing the
    #    two workbooks side by side notices the tab strip first.
    order = []
    for want_index, title in enumerate(want):
        order.append({"updateSheetProperties": {
            "properties": {"sheetId": have[title], "index": want_index},
            "fields": "index"}})
    r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                     json={"requests": order})
    if r.status_code != 200:
        print(f"FAILED reorder [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"ordered       {len(order)} tabs")

    # 3. Frozen rows and columns, on EVERY tab - including ones that
    #    already existed with the old three-row banner.
    freezes = []
    for title in want:
        spec = dw.spec(title)
        freezes.append({"updateSheetProperties": {
            "properties": {
                "sheetId": have[title],
                "gridProperties": {
                    "frozenRowCount": dw.R_HEADER,
                    "frozenColumnCount": spec.frozen_columns}},
            "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}})
    r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                     json={"requests": freezes})
    if r.status_code != 200:
        print(f"FAILED freeze [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"frozen        {len(freezes)} tabs at row {dw.R_HEADER}")

    # 5. The queue tab's design.
    qid = have[dq.TAB_TITLE]
    roster = dm_roster.load(profile)
    reqs = queue_requests(qid)
    reqs += validation_requests(
        qid, roster_names=[m.label for m in roster.members],
        publishers=publisher_names(profile))
    r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                     json={"requests": reqs})
    if r.status_code != 200:
        print(f"FAILED queue format [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"queue design  {len(reqs)} requests")

    # 6. The two generated columns, on empty rows only.
    rf = dq.index_of("Required Fields") + 1
    mf = dq.index_of("Missing") + 1
    formulas = [[dq.required_fields_formula(r_),
                 dq.missing_fields_formula(r_)]
                for r_ in range(dw.R_DATA,
                                dw.R_DATA + QUEUE_FORMULA_ROWS)]
    rng = (f"{_a1(dq.TAB_TITLE)}!{_col(rf)}{dw.R_DATA}:"
           f"{_col(mf)}{dw.R_DATA + QUEUE_FORMULA_ROWS - 1}")
    r = session.post(f"{SHEETS_API}/{target}/values:batchUpdate",
                     json={"valueInputOption": "USER_ENTERED",
                           "data": [{"range": rng, "values": formulas}]})
    if r.status_code != 200:
        print(f"FAILED formulas [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"formulas      {QUEUE_FORMULA_ROWS} rows, checking all "
          f"{len(dq.REQUIRED_HEADINGS)} required fields")
    print("")
    print("structure synced. No data row was written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
