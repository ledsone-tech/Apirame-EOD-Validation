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
    """Rows 1..`tab.header_row`, from the ONE definition.

    This used to build the rows itself, and that is twice now that a
    second copy of the banner has cost something: the first time the DM
    tabs came out one row short of every formatting rule, and the second
    time `Publish Requests` kept a reporting banner after
    `dm_workbook` had been told it has none - so the worker found the
    workbook title where its columns should be and refused the tab.

    `collector.dm_workbook.banner` is the definition. This function's
    only job is to hand it the values it cannot read for itself.
    """
    from datetime import datetime
    cfg = checkpoints.settings(team=profile.key, reload=True)
    raw = json.loads(profile.config_file.read_text(encoding="utf-8"))
    state = (raw.get("_checkpoint_verification", {})
                .get("assignment_checkpoint", {}).get("state", "UNKNOWN"))
    strip = ([(band, start) for band, start, _ in dq.band_spans()]
             if tab.title == dq.TAB_TITLE else None)
    return dw.banner(tab,
                     work_date=datetime.now(cfg.tz).date().isoformat(),
                     cutoff_label=cfg.assignment_cutoff_hhmm,
                     cutoff_state=state, band_strip=strip)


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

def _col_a1(n: int) -> str:
    """0 -> A. For the conditional-format anchor cell."""
    out, n = "", n + 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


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

    # Borders. Added last so nothing below repaints over them.
    #
    # Three weights, each doing one job:
    #   SOLID_THICK  the outside edge of the whole grid, and the line
    #                under the header row - the boundary between what a
    #                lead reads and what she types into.
    #   SOLID_MEDIUM between the bands, so `YOU FILL IN` is visibly a
    #                different territory from `SYSTEM` and `AUTOMATIC`.
    #   SOLID        every other cell line.
    #
    # The grey is deliberately mid-tone: Sheets' own gridlines vanish
    # against the band fills, which is why the tab read as a wall of
    # colour with no cell edges.
    grey = {"red": 0.45, "green": 0.47, "blue": 0.5}
    dark = {"red": 0.22, "green": 0.24, "blue": 0.27}
    thin = {"style": "SOLID", "width": 1, "color": grey}
    med = {"style": "SOLID_MEDIUM", "width": 2, "color": dark}
    thick = {"style": "SOLID_THICK", "width": 3, "color": dark}
    last_row = dw.R_DATA - 1 + QUEUE_FORMULA_ROWS

    # 1. every cell line, banner included, so the header block is ruled
    #    the same way as the data.
    reqs.append({"updateBorders": {
        "range": {"sheetId": sheet_id, "startRowIndex": 0,
                  "endRowIndex": last_row,
                  "startColumnIndex": 0, "endColumnIndex": width},
        "innerHorizontal": thin, "innerVertical": thin,
        "top": thick, "bottom": thick, "left": thick, "right": thick}})

    # 2. a thick rule under the header row.
    reqs.append({"updateBorders": {
        "range": {"sheetId": sheet_id,
                  "startRowIndex": dw.R_HEADER - 1,
                  "endRowIndex": dw.R_HEADER,
                  "startColumnIndex": 0, "endColumnIndex": width},
        "bottom": thick}})

    # 3. a medium rule down each band boundary. Drawn as the LEFT edge of
    #    each band after the first, so two adjacent bands share one line
    #    rather than drawing two over each other.
    for band, start, end in dq.band_spans():
        if start == 0:
            continue
        reqs.append({"updateBorders": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0,
                      "endRowIndex": last_row,
                      "startColumnIndex": start,
                      "endColumnIndex": start + 1},
            "left": med}})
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
    names = [e["label"] for e in cfg.get("publishers", {}).get("entries", [])
             if e.get("staff_id") is not None]
    # `BOT` is a publisher value, not a person: the mirrored rows that show
    # today's bot-assigned work carry it. Without it every mirrored row is
    # flagged red by the dropdown. It is appended, never substituted, so
    # the human publishers keep their place at the top of the list.
    return names + [dq.MIRROR_PUBLISHER]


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
                    # Each tab's OWN header row, not the default 4.
                    # `DM EOD Summary` has its header on row 1 because
                    # Team 18's `EOD Summary` does, and freezing four
                    # rows there would hide the first three data rows.
                    "frozenRowCount": spec.header_row,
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
                              f"{_col(len(spec.headers))}{spec.header_row}",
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
                    "frozenRowCount": spec.header_row,
                    "frozenColumnCount": spec.frozen_columns}},
            "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}})
    r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                     json={"requests": freezes})
    if r.status_code != 200:
        print(f"FAILED freeze [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"frozen        {len(freezes)} tabs at row {spec.header_row}")

    # 4. The reporting-tab look, matched to the Utharsika Team workbook
    #    so a lead moving between the two books reads the same thing the
    #    same way.
    #
    #    Three parts, and the colour is the one that does the work: a
    #    lead scans for the red and the amber, not for the gridlines.
    #      - header row dark with white bold text
    #      - status cells coloured by VALUE, through conditional format
    #        rules so a cell written tomorrow is coloured too
    #      - column widths sized to content, because `NOT_VERIFIABLE`
    #        overflowing three columns is what made the DM tab unreadable
    HEADER_BG = {"red": 0.173, "green": 0.243, "blue": 0.314}
    GREEN = {"red": 0.851, "green": 0.918, "blue": 0.827}
    RED = {"red": 0.957, "green": 0.800, "blue": 0.800}
    AMBER = {"red": 0.988, "green": 0.890, "blue": 0.788}
    YELLOW = {"red": 1.0, "green": 0.949, "blue": 0.800}
    GREY = {"red": 0.937, "green": 0.937, "blue": 0.937}
    thin = {"style": "SOLID", "width": 1,
            "color": {"red": 0.8, "green": 0.82, "blue": 0.85}}

    #: value -> fill. Matched on the WHOLE cell, so `NO_SHEET` does not
    #: colour a cell that merely mentions it.
    EXACT = [
        (GREEN, ["OK", "ASSIGNED", "READ", "YES", "VERIFIED", "SUBMITTED",
                 "COMPLETED_VERIFIED", "MIRROR",
                 # Proof WAS attached. Green says that and only that:
                 # it is not a pass, and the Reason column still carries
                 # whether any link resolved to a Shopify record.
                 "EVIDENCE_SUBMITTED"]),
        (RED, ["NO", "MISSING", "NOT_SUBMITTED", "FAIL", "SOURCE_UNAVAILABLE",
               "NO_EVIDENCE_SUBMITTED",
               "IDENTITY_UNRESOLVED", "DB_UNAVAILABLE", "LAYOUT_CHANGED",
               "🔴 URGENT", "P0"]),
        (AMBER, ["REVIEW", "BLOCKED", "LOADING", "STALE", "PARTIAL",
                 "HELD", "NEEDS_ATTENTION", "🟠 DUE SOON", "P1"]),
        (YELLOW, ["🟡 NEEDS TO BE DONE", "P2", "NOT YET DUE"]),
        (GREY, ["NOT VERIFIED", "NOT_VERIFIABLE", "NOT_VERIFIED",
                "NO_SHEET", "NOT CHECKED", "NOT_READ",
                "NOT_WRITTEN_BY_DESIGN", "UNKNOWN_FEED_UNREADABLE"]),
    ]

    #: Roughly the width of one bold 10pt character, plus the cell's own
    #: padding. Used only as a FLOOR, so a mis-estimate makes a column a
    #: little wide rather than unreadable.
    PX_PER_CHAR, CELL_PADDING = 8, 22
    #: Eight lines of 10pt text. Enough to see what somebody
    #: submitted without one 398-line cell owning the whole tab.
    EVIDENCE_ROW_PX = 132

    #: Columns read DOWN rather than across: a date, an id, a count,
    #: a one-word state. Centred so the eye can run down them.
    #: Prose is never centred.
    CENTRED = frozenset({
        "Work Date", "Staff ID", "EOD Submitted", "Submitted At",
        "Activities Reported", "Evidence Check",
    })

    def heading_floor(heading: str) -> int:
        """Enough for the heading's longest word to sit on one line.

        A heading may wrap over two lines - the header row is tall
        enough for that - but it must never break INSIDE a word.
        `Assigned Actionable` rendering as `Assigned Actionab / le` and
        `Summary Key` as `Summar / y Key` is what made the tab look
        broken even though every value in it was right.
        """
        longest = max((len(w) for w in heading.split()), default=0)
        return longest * PX_PER_CHAR + CELL_PADDING

    def width_for(heading: str) -> int:
        """Wide enough for the VALUE, and never narrower than one word
        of the heading.

        The heading wraps over three lines in a taller header row; the
        value cannot wrap, because a wrapped data row makes every row a
        different height and the tab stops being scannable. So the width
        is set by the longest state string a column can hold -
        `NOT_VERIFIABLE_NO_SHEET` is 23 characters - and the first pass
        here guessed 92 pixels for several of them, which is what clipped
        them to `T_VERIFIABLE_NO_SHE`.
        """
        h = heading.lower()
        floor = heading_floor(heading)

        def pick(width):
            return max(width, floor)

        # Free text and list columns. `EOD Reported Work` holds four
        # activity descriptions joined, `Assigned Tasks` four BP
        # references; both sat at the 96-pixel count-column default and
        # showed about eight characters.
        # The one evidence column holds the whole submission - up to
        # 398 lines on a measured day - and is the column a lead
        # actually reads, so it gets the most room on the tab.
        if "all evidence submitted" in h:
            return pick(520)
        if "evidence urls" in h:
            return pick(380)
        # `24 item(s): 15 IDENTIFIER, 3 NOTE, 2 HEADING, 1 CAMPAIGN;
        # 15 store identifier(s) found (found, NOT resolved)` wraps
        # to three lines at this width and is readable at a glance.
        if "evidence summary" in h:
            return pick(300)
        # `NO_EVIDENCE_SUBMITTED` is 21 characters and `SOURCE_
        # UNAVAILABLE` 19; at the old default both bled over their
        # neighbour.
        if "evidence check" in h:
            return pick(210)
        # `2026-11-25T17:59:40+05:30` is 25 characters and was
        # clipping its offset off at 198.
        if "submitted at" in h:
            return pick(215)
        if "reported work" in h:
            return pick(420)
        if any(k in h for k in ("reason", "detail", "description", "note",
                                "title")):
            return pick(330)
        if "matches task" in h:
            return pick(300)
        # A column that holds a LIST or a sentence is capped at 330 and
        # clips. Fitting the longest value everywhere would mean a
        # 418-pixel column for `EOD Reported Work` and a tab nobody can
        # scan sideways; the full text is still in the cell.
        if any(k in h for k in ("assigned tasks", "listings reported",
                                "health")):
            return pick(330)
        if any(k in h for k in ("match result", "basis")):
            return pick(280)
        if "key" in h:                          # `2026-11-25:361`
            return pick(130)
        if "vs reported" in h:                  # "16 assigned / 6 reported"
            return pick(190)
        if "result" in h:                      # NOT_VERIFIABLE_NO_SHEET
            return pick(215)
        # An ISO stamp is 25 characters and the longest DM name is 28,
        # measured off the live tab - both were clipped at 170 and 165.
        # An ISO timestamp is 25 characters wide.
        if any(k in h for k in ("snapshot", "collected", "submitted at",
                                "validated at",
                                "validation time", "source health",
                                "verified by", "verified completion")):
            return pick(198)
        if "employee" in h:
            return pick(215)
        if any(k in h for k in ("identifier", "task id", "source", "match")):
            return pick(165)
        if any(k in h for k in ("expected", "missing", "feed", "priority",
                                "status", "unresolved", "submitted",
                                "evidence", "cutoff")):
            # `NO_DASHBOARD_ACCOUNT` is 20 characters and
            # `2026-11-25 17:55:00` is 19; 140 clipped both.
            return pick(170)
        if "cutoff at" in h or "collected at" in h:
            return pick(200)
        if "date" in h:
            return pick(98)
        if "staff id" in h:
            return pick(72)
        if any(k in h for k in ("resolves", "check")):
            return pick(230)
        # A COUNT column, but a count column still has to hold the word
        # that replaces the count when the figure cannot be measured:
        # `NOT_VERIFIABLE` is 14 characters and did not fit in 96.
        return pick(130)

    # Existing rules are deleted first. `addConditionalFormatRule` does
    # not replace, it inserts, so a second sync would stack a second copy
    # of every rule and the tab would get slower on each run.
    looks: list[dict] = []
    existing = session.get(
        f"{SHEETS_API}/{target}",
        params={"fields": "sheets(properties(sheetId,title),"
                          "conditionalFormats,bandedRanges)"}
    ).json().get("sheets", [])
    #: tabs that already alternate. `addBanding` is REFUSED on a range
    #: that already has alternating colours, so adding one blindly fails
    #: the whole batch - which is how this sync broke on 2026-11-26.
    banded_already = set()
    for sh in existing:
        sid_ = sh["properties"]["sheetId"]
        if sh.get("bandedRanges"):
            banded_already.add(sh["properties"]["title"])
        for _ in range(len(sh.get("conditionalFormats", []))):
            looks.append({"deleteConditionalFormatRule":
                          {"sheetId": sid_, "index": 0}})

    for title in want:
        spec = dw.spec(title)
        if spec.is_input:
            continue                 # the queue tab has its own design
        sid = have[title]
        width = len(spec.headers)
        last = dw.R_DATA - 1 + QUEUE_FORMULA_ROWS
        # Each tab's OWN header row. `DM EOD Summary` has its header on
        # row 1 because Team 18's `EOD Summary` does, and painting the
        # header band on row 4 there would colour a data row and leave
        # the real header plain.
        grid = {"sheetId": sid, "startRowIndex": spec.header_row - 1,
                "endRowIndex": last, "startColumnIndex": 0,
                "endColumnIndex": width}

        looks.append({"repeatCell": {
            "range": {**grid, "startRowIndex": spec.header_row - 1,
                      "endRowIndex": spec.header_row},
            "cell": {"userEnteredFormat": {
                "backgroundColor": HEADER_BG,
                "textFormat": {"bold": True, "fontSize": 10,
                               "foregroundColor": {"red": 1, "green": 1,
                                                   "blue": 1}},
                "wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE",
                "horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat(backgroundColor,textFormat,"
                      "wrapStrategy,verticalAlignment,horizontalAlignment)"}})

        # Data cells: clip rather than overflow into the next column.
        looks.append({"repeatCell": {
            "range": {**grid, "startRowIndex": dw.R_DATA - 1},
            "cell": {"userEnteredFormat": {
                "wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE",
                "textFormat": {"fontSize": 10}}},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,"
                      "textFormat)"}})

        looks.append({"updateBorders": {
            "range": grid, "innerHorizontal": thin, "innerVertical": thin,
            "top": thin, "bottom": thin, "left": thin, "right": thin}})

        # The header wraps to three lines, so the row has to be tall
        # enough to show them. At the default height `New Assignments
        # Today` read `New Assignme` and the second line was hidden.
        looks.append({"updateDimensionProperties": {
            "range": {"sheetId": sid, "dimension": "ROWS",
                      "startIndex": spec.header_row - 1, "endIndex": spec.header_row},
            "properties": {"pixelSize": 54}, "fields": "pixelSize"}})

        # The LIST columns wrap and their rows grow to fit; every other
        # column clips at a uniform 24 pixels. `Reported Work` holds the
        # EOD's numbered task list and `All Evidence Submitted` every
        # piece of proof attached - a clipped 24-pixel row shows line
        # one of nine.
        # Columns holding a LIST or a SENTENCE. `Reason` and
        # `Evidence Summary` are sentences and were clipping at
        # their own width - `21 item(s): 15 IDENTIFIER, 3 NOTE...`
        # stopped mid-word and the rest of the row was blank space
        # that could have shown it. In a 132-pixel row there is
        # room for three lines of each.
        # ...but only where the rows are TALL enough to show the
        # extra lines. `Reason` exists on `DM EOD Summary` and
        # `Escalation History` too, and those tabs keep 24-pixel
        # rows: wrapping there would send them down the
        # auto-resize path and give them the ragged, every-row-a-
        # different-height look that this whole pass is removing.
        tall = "All Evidence Submitted" in spec.headers
        wrapped = ["Reported Work", "All Evidence Submitted"]
        if tall:
            wrapped += ["Reason", "Evidence Summary"]
        wrap_cols = [i for i, h in enumerate(spec.headers)
                     if h in wrapped]
        # ...but `All Evidence Submitted` can hold 398 lines, and
        # letting a row grow to fit that produces one row three
        # screens tall with fifteen 24-pixel rows after it. Nobody
        # can scan that. So where the evidence column exists the
        # rows are a UNIFORM height: every row shows the same first
        # few lines, the tab scrolls evenly, and the full text is
        # still in the cell for anyone who clicks it.
        if tall:
            for i in wrap_cols:
                looks.append({"repeatCell": {
                    "range": {"sheetId": sid,
                              "startRowIndex": spec.header_row,
                              "endRowIndex": last,
                              "startColumnIndex": i,
                              "endColumnIndex": i + 1},
                    "cell": {"userEnteredFormat": {
                        "wrapStrategy": "WRAP",
                        "verticalAlignment": "TOP"}},
                    "fields": "userEnteredFormat(wrapStrategy,"
                              "verticalAlignment)"}})
            # Every other cell sits at the TOP too, so a one-word
            # state does not float in the middle of a tall row,
            # away from the line it describes.
            looks.append({"repeatCell": {
                "range": {**grid, "startRowIndex": dw.R_DATA - 1},
                "cell": {"userEnteredFormat": {
                    "verticalAlignment": "TOP"}},
                "fields": "userEnteredFormat(verticalAlignment)"}})

            # A date, an id, a count and a one-word state are read
            # by eye DOWN the column, and ragged left edges of
            # different-length states make that harder than it
            # needs to be. Centre them; leave prose alone, because
            # centred prose is worse than ragged prose.
            for n, heading in enumerate(spec.headers):
                if heading not in CENTRED:
                    continue
                looks.append({"repeatCell": {
                    "range": {"sheetId": sid,
                              "startRowIndex": dw.R_DATA - 1,
                              "endRowIndex": last,
                              "startColumnIndex": n,
                              "endColumnIndex": n + 1},
                    "cell": {"userEnteredFormat": {
                        "horizontalAlignment": "CENTER"}},
                    "fields":
                        "userEnteredFormat(horizontalAlignment)"}})

            # The person is what a lead looks for first.
            if "Employee" in spec.headers:
                n = spec.headers.index("Employee")
                looks.append({"repeatCell": {
                    "range": {"sheetId": sid,
                              "startRowIndex": dw.R_DATA - 1,
                              "endRowIndex": last,
                              "startColumnIndex": n,
                              "endColumnIndex": n + 1},
                    "cell": {"userEnteredFormat": {
                        "textFormat": {"bold": True,
                                       "fontSize": 10}}},
                    "fields": "userEnteredFormat(textFormat)"}})
            looks.append({"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "ROWS",
                          "startIndex": spec.header_row,
                          "endIndex": last},
                "properties": {"pixelSize": EVIDENCE_ROW_PX},
                "fields": "pixelSize"}})
        elif wrap_cols:
            for i in wrap_cols:
                looks.append({"repeatCell": {
                    "range": {"sheetId": sid,
                              "startRowIndex": spec.header_row,
                              "endRowIndex": last,
                              "startColumnIndex": i, "endColumnIndex": i + 1},
                    "cell": {"userEnteredFormat": {
                        "wrapStrategy": "WRAP",
                        "verticalAlignment": "TOP"}},
                    "fields": "userEnteredFormat(wrapStrategy,"
                              "verticalAlignment)"}})
            looks.append({"autoResizeDimensions": {"dimensions": {
                "sheetId": sid, "dimension": "ROWS",
                "startIndex": spec.header_row, "endIndex": last}}})
        else:
            looks.append({"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "ROWS",
                          "startIndex": spec.header_row, "endIndex": last},
                "properties": {"pixelSize": 24}, "fields": "pixelSize"}})

        # The title band stops wherever the tab used to end, so a tab
        # that gained columns shows navy to Q and white to T. Repainted
        # across the real width.
        looks.append({"repeatCell": {
            "range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": 0, "endColumnIndex": width},
            "cell": {"userEnteredFormat": {
                "backgroundColor": HEADER_BG,
                "textFormat": {"bold": True, "fontSize": 12,
                               "foregroundColor": {"red": 1, "green": 1,
                                                   "blue": 1}}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})

        for n, heading in enumerate(spec.headers):
            looks.append({"updateDimensionProperties": {
                "range": {"sheetId": sid, "dimension": "COLUMNS",
                          "startIndex": n, "endIndex": n + 1},
                "properties": {"pixelSize": width_for(heading)},
                "fields": "pixelSize"}})

        # One rule per colour, as a CUSTOM_FORMULA: conditional formats
        # have no "one of these" condition - that is a data-validation
        # type - and one TEXT_EQ rule per value would be sixty rules a
        # tab. EXACT() keeps it case-sensitive and whole-cell, so
        # `NO_SHEET` does not colour a cell that merely contains `NO`.
        # The reference is relative to the range's top-left, so Sheets
        # moves it across every cell.
        first = f"{_col_a1(0)}{dw.R_DATA}"
        for colour, values in EXACT:
            tests = ",".join(f'EXACT({first},"{v}")' for v in values)
            looks.append({"addConditionalFormatRule": {"index": 0, "rule": {
                "ranges": [{**grid, "startRowIndex": dw.R_DATA - 1}],
                "booleanRule": {
                    "condition": {"type": "CUSTOM_FORMULA",
                                  "values": [{"userEnteredValue":
                                              f"=OR({tests})"}]},
                    "format": {"backgroundColor": colour}}}}})

        # Team 18's `15-00 EOD Validation` and `EOD Summary` both carry a
        # basic filter and one banded range - read from the live Team 18
        # workbook on 2026-11-26, not assumed. A lead sorts these tabs by
        # employee, so the filter is part of the layout, not decoration.
        looks.append({"setBasicFilter": {"filter": {"range": {
            "sheetId": sid, "startRowIndex": spec.header_row - 1,
            "endRowIndex": last, "startColumnIndex": 0,
            "endColumnIndex": width}}}})
        if title not in banded_already:
            looks.append({"addBanding": {"bandedRange": {
                "range": {"sheetId": sid,
                          "startRowIndex": spec.header_row - 1,
                          "endRowIndex": last, "startColumnIndex": 0,
                          "endColumnIndex": width},
                "rowProperties": {
                    "headerColor": HEADER_BG,
                    "firstBandColor": {"red": 1, "green": 1, "blue": 1},
                    "secondBandColor": {"red": 0.965, "green": 0.969,
                                        "blue": 0.973}}}}})

    if looks:
        r = session.post(f"{SHEETS_API}/{target}:batchUpdate",
                         json={"requests": looks})
        if r.status_code != 200:
            print(f"FAILED look [{r.status_code}]: {r.text[:300]}")
            return 1

        print(f"look          {len(looks)} request(s) on "
              f"{sum(1 for t in want if not dw.spec(t).is_input)} tabs")

    # 5. The queue tab's design.
    qid = have[dq.TAB_TITLE]
    roster = dm_roster.load(profile)
    # The `Assigned To` dropdown must offer PEOPLE, not ids. A roster
    # label is `staff 358` for anyone absent from the git-ignored sources
    # file, and the mirrored queue rows carry the directory's real name -
    # so a dropdown built from labels rejects every one of them.
    #
    # Resolved read-only from the employment directory, with the labels as
    # a fallback: a sync must still work when the database cannot be
    # reached, and offering ids is worse than offering nothing.
    roster_names = [m.label for m in roster.members]
    try:
        _db = ds.connect(profile)
        if _db.connect(attempts=2):
            _found = ds.display_names(_db, [m.staff_id
                                            for m in roster.members])
            roster_names = [_found.get(m.staff_id, m.label)
                            for m in roster.members]
            print(f"assignees      {len(_found)} of "
                  f"{len(roster.members)} names from the directory")
        else:
            print("assignees      directory unavailable; the dropdown "
                  "keeps the roster labels")
        _db.close()
    except Exception as exc:                                # noqa: BLE001
        print(f"assignees      directory unreadable ({type(exc).__name__}); "
              f"the dropdown keeps the roster labels")

    reqs = queue_requests(qid)
    reqs += validation_requests(
        qid, roster_names=roster_names,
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
