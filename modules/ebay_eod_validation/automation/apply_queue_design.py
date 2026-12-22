"""Give the four eBay management tabs the PH workbook's design.

    python -m automation.apply_queue_design              # dry run, counts only
    python -m automation.apply_queue_design --live       # apply it
    python -m automation.apply_queue_design --live --only "EOD Summary"

WHAT IT TOUCHES. Only the four tabs in `collector.queue_tabs.SPECS`. Every
request it builds carries that tab's own `sheetId`, so the six reporting tabs
are unreachable from here - there is no code path that names them.

TWO SAFETY RULES, BOTH CHECKED BEFORE ANYTHING IS SENT.

1. **A tab with a user-entered row is never restructured.** Moving headers
   from row 4 to row 1 rewrites the top of a tab. If anybody has typed a task
   below the header row, this refuses that tab and reports it, because a
   design change must never cost somebody their work.
2. **A missing tab is refused, not created.** `create_queue_tabs.py` makes
   tabs; this one only dresses them.

IDEMPOTENT. Conditional-format rules and banded ranges are removed from the
target tab before the new set is added, so running twice leaves one set and
not two. Everything else is an overwrite by nature.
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
from collector import sheet_design as sd     # noqa: E402
from collector import sheets_writer as sw    # noqa: E402

COLOMBO = ZoneInfo("Asia/Colombo")

#: The queue's own columns that carry a STATE, and therefore get the nine
#: state rules. PH applies them to exactly these four on its queue.
QUEUE_STATE_COLUMNS = ("Priority", "Current Status", "Sync Status",
                       "Required Fields")
#: PH applies the same set to these two on `Escalation History`.
ESCALATION_STATE_COLUMNS = ("Trigger", "State")
#: `EOD Summary` gets NONE of them. PH gives that tab 13 plain TEXT_EQ rules
#: in its own softer palette - see `sheet_design.SUMMARY_RULES`. Applying the
#: nine-state set there put 36 rules on it in the wrong colours, which is the
#: mistake this empty entry records.
STATE_COLUMNS = {
    "Central Task Queue": QUEUE_STATE_COLUMNS,
    "Escalation History": ESCALATION_STATE_COLUMNS,
    "EOD Summary": (),
    "Publish Requests": (),
}


class DesignRefused(RuntimeError):
    """Nothing was sent to Google."""


# ---------------------------------------------------------------------------
# Request builders - pure, so the dry run shows exactly what --live sends
# ---------------------------------------------------------------------------

def _fmt(bg=None, fg=None, size=None, bold=None, halign=None, valign=None,
         wrap=None) -> tuple[dict, str]:
    """(cellFormat, fields) for a repeatCell request."""
    cell: dict = {}
    fields = []
    if bg is not None:
        cell["backgroundColor"] = sd.rgb(bg)
        fields.append("userEnteredFormat.backgroundColor")
    text: dict = {}
    if fg is not None:
        text["foregroundColor"] = sd.rgb(fg)
        fields.append("userEnteredFormat.textFormat.foregroundColor")
    if size is not None:
        text["fontSize"] = size
        fields.append("userEnteredFormat.textFormat.fontSize")
    if bold is not None:
        text["bold"] = bold
        fields.append("userEnteredFormat.textFormat.bold")
    if text:
        cell["textFormat"] = text
    if halign is not None:
        cell["horizontalAlignment"] = halign
        fields.append("userEnteredFormat.horizontalAlignment")
    if valign is not None:
        cell["verticalAlignment"] = valign
        fields.append("userEnteredFormat.verticalAlignment")
    if wrap is not None:
        cell["wrapStrategy"] = wrap
        fields.append("userEnteredFormat.wrapStrategy")
    return {"userEnteredFormat": cell}, ",".join(fields)


def _repeat(sheet_id: int, first_row: int, last_row: int, first_col: int,
            last_col: int, **kw) -> dict:
    cell, fields = _fmt(**kw)
    return {"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": first_row - 1,
                  "endRowIndex": last_row, "startColumnIndex": first_col,
                  "endColumnIndex": last_col},
        "cell": cell, "fields": fields}}


def _row_height(sheet_id: int, first_row: int, last_row: int, px: int) -> dict:
    return {"updateDimensionProperties": {
        "range": {"sheetId": sheet_id, "dimension": "ROWS",
                  "startIndex": first_row - 1, "endIndex": last_row},
        "properties": {"pixelSize": px}, "fields": "pixelSize"}}


def _col_width(sheet_id: int, col_index: int, px: int) -> dict:
    return {"updateDimensionProperties": {
        "range": {"sheetId": sheet_id, "dimension": "COLUMNS",
                  "startIndex": col_index, "endIndex": col_index + 1},
        "properties": {"pixelSize": px}, "fields": "pixelSize"}}


def grid_requests(sheet_id: int, spec: qt.TabSpec) -> list[dict]:
    """Size and freeze the grid as PH has it."""
    return [{"updateSheetProperties": {
        "properties": {"sheetId": sheet_id, "gridProperties": {
            "rowCount": spec.grid_rows,
            "columnCount": spec.grid_columns,
            "frozenRowCount": spec.frozen_rows,
            "frozenColumnCount": spec.frozen_columns}},
        "fields": ("gridProperties.rowCount,gridProperties.columnCount,"
                   "gridProperties.frozenRowCount,"
                   "gridProperties.frozenColumnCount")}}]


def banner_requests(sheet_id: int, spec: qt.TabSpec) -> list[dict]:
    """Title row, note row, spacer and the frozen header band.

    An interface tab (`header_row == 1`) gets none of this: it has no reader
    to inform, and a title in row 1 would be read as a column name.
    """
    n = len(spec.headers)
    out: list[dict] = []
    if not spec.has_banner:
        # These two tabs were built with a four-row banner, which MERGED
        # cells across rows 1 and 2. A merged A1 swallows the row-1 headers
        # and the worker's L1 heartbeat cell, so the merges have to go before
        # the headers land there.
        out.append({"unmergeCells": {"range": {
            "sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 4,
            "startColumnIndex": 0, "endColumnIndex": spec.grid_columns}}})
        # And the banner's row heights must go back to a normal row.
        out.append(_row_height(sheet_id, 1, 4, 20))
        # `values_clear` removes the banner's TEXT but not its navy fill and
        # grey note styling, which would otherwise sit on rows 1-4 of a tab
        # PH keeps plain.
        #
        # A full CLEAR, not a reset to chosen values: naming `userEnteredFormat`
        # in `fields` while sending an empty cell returns those rows to the
        # Sheets default, which is exactly what PH has there - no explicit
        # format at all. Writing white/10pt/LEFT instead left the tab one
        # difference from PH, and would have left-aligned the numeric
        # `Attempts` column that the default right-aligns.
        out.append({"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 0,
                      "endRowIndex": 4, "startColumnIndex": 0,
                      "endColumnIndex": spec.grid_columns},
            "cell": {}, "fields": "userEnteredFormat"}})
    if spec.has_banner and spec.frozen_columns == 0:
        # PH merges the title and note across the first 16 columns, not the
        # whole width, so the columns beyond stay individually addressable.
        #
        # ONLY on a tab with no frozen columns. Google refuses a merge that
        # spans the freeze boundary - "You can't merge frozen and non-frozen
        # columns" - and PH's `Escalation History`, which freezes five, has
        # no merges at all for exactly that reason. So this is PH's own rule,
        # not a workaround for it.
        merge_to = min(16, n)
        for row in (1, 2):
            out.append({"unmergeCells": {"range": {
                "sheetId": sheet_id, "startRowIndex": row - 1,
                "endRowIndex": row, "startColumnIndex": 0,
                "endColumnIndex": spec.grid_columns}}})
            out.append({"mergeCells": {"mergeType": "MERGE_ALL", "range": {
                "sheetId": sheet_id, "startRowIndex": row - 1,
                "endRowIndex": row, "startColumnIndex": 0,
                "endColumnIndex": merge_to}}})
        out.append(_repeat(sheet_id, 1, 1, 0, spec.grid_columns,
                           bg=sd.NAVY, fg=sd.WHITE, size=11, bold=True,
                           valign="MIDDLE", wrap="CLIP"))
        out.append(_repeat(sheet_id, 2, 2, 0, spec.grid_columns,
                           bg=sd.WHITE, fg=sd.NOTE_GREY, size=9, bold=False,
                           valign="MIDDLE", wrap="CLIP"))
        out.append(_row_height(sheet_id, 1, 1, 34))
        out.append(_row_height(sheet_id, 2, 2, 30))
        out.append(_row_height(sheet_id, 3, 3, 8))
        out.append(_row_height(sheet_id, spec.header_row, spec.header_row, 46))
    if spec.header_bg:
        out.append(_repeat(sheet_id, spec.header_row, spec.header_row, 0, n,
                           bg=spec.header_bg, fg=sd.WHITE, size=10, bold=True,
                           halign="CENTER", valign="MIDDLE", wrap="WRAP"))
    return out


def body_requests(sheet_id: int, spec: qt.TabSpec) -> list[dict]:
    """Column widths, the base data format, and PH's per-column align/wrap."""
    first, last = spec.first_data_row, spec.grid_rows
    out: list[dict] = []
    for i, header in enumerate(spec.headers):
        px, _from_ph = sd.width_for(spec.title, header)
        out.append(_col_width(sheet_id, i, px))

    if not sd.CELL_STYLE.get(spec.title):
        # PH leaves this tab entirely unformatted. Match it.
        return out

    out.append(_row_height(sheet_id, first, last, spec.data_row_height))
    # The base every data cell shares, then the per-column overrides.
    out.append(_repeat(sheet_id, first, last, 0, len(spec.headers),
                       fg=sd.INK, size=10, bold=False, valign="MIDDLE"))
    for i, header in enumerate(spec.headers):
        style, _from_ph = sd.cell_style_for(spec.title, header)
        if style is None:
            continue
        halign, wrap = style
        out.append(_repeat(sheet_id, first, last, i, i + 1,
                           halign=halign, wrap=wrap))
    return out


def banding_requests(sheet_id: int, spec: qt.TabSpec,
                     existing_bands: list[dict]) -> list[dict]:
    """Alternating row colours over the WHOLE data range.

    PH's own banded range on the queue stops at row 10 and on
    `Escalation History` at row 25 - they were set once and never extended as
    the tabs grew. The COLOURS are PH's; the range is the full data block,
    which is what the brief's "extend the same PH formatting consistently"
    asks for.
    """
    out: list[dict] = [{"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}}
                       for b in existing_bands if "bandedRangeId" in b]
    if not spec.banded:
        # PH does not band this tab. Remove any band we previously added and
        # add none, so the tab matches PH rather than matching the other tabs.
        return out
    out.append({"addBanding": {"bandedRange": {
        "range": {"sheetId": sheet_id,
                  "startRowIndex": spec.first_data_row - 1,
                  "endRowIndex": spec.grid_rows,
                  "startColumnIndex": 0,
                  "endColumnIndex": len(spec.headers)},
        "rowProperties": {"firstBandColor": sd.rgb(sd.BAND_FIRST),
                          "secondBandColor": sd.rgb(sd.BAND_SECOND)}}}})
    return out


def filter_requests(sheet_id: int, spec: qt.TabSpec) -> list[dict]:
    """A basic filter over the header row and its data, as PH has."""
    if not sd.CELL_STYLE.get(spec.title):
        return []          # PH's Publish Requests has no filter either
    return [{"setBasicFilter": {"filter": {"range": {
        "sheetId": sheet_id, "startRowIndex": spec.header_row - 1,
        "endRowIndex": spec.grid_rows, "startColumnIndex": 0,
        "endColumnIndex": len(spec.headers)}}}}]


def validation_requests(sheet_id: int, spec: qt.TabSpec) -> list[dict]:
    """Clear every rule on the data block, then set the ones that belong.

    The clear comes first so a rule this tool set WRONGLY in an earlier run
    is removed rather than left behind. That is not hypothetical: keying the
    vocabularies by header name alone put `Escalation History`'s `State`
    list onto `Publish Requests`, and only a clear takes it off again.
    """
    out: list[dict] = [{"setDataValidation": {
        "range": {"sheetId": sheet_id,
                  "startRowIndex": spec.first_data_row - 1,
                  "endRowIndex": spec.grid_rows,
                  "startColumnIndex": 0,
                  "endColumnIndex": spec.grid_columns}}}]
    for i, header in enumerate(spec.headers):
        values = sd.dropdown_for(spec.title, header)
        if values:
            out.append(sd.validation_request(
                sheet_id, i, spec.first_data_row, spec.grid_rows, values))
    return out


def conditional_requests(sheet_id: int, spec: qt.TabSpec,
                         existing_count: int) -> list[dict]:
    """The nine state rules on every state column, plus PH's three others."""
    first, last = spec.first_data_row, spec.grid_rows
    n = len(spec.headers)
    out: list[dict] = [{"deleteConditionalFormatRule":
                        {"sheetId": sheet_id, "index": 0}}
                       for _ in range(existing_count)]

    index = {h: i for i, h in enumerate(spec.headers)}
    for header in STATE_COLUMNS.get(spec.title, ()):
        if header not in index:
            continue
        col = sw.column_letter(index[header] + 1)
        for bg, fg, bold, values, searches in sd.STATE_RULES:
            out.append(sd.boolean_rule(
                sheet_id, index[header], first, last,
                sd.state_formula(col, first, values, searches),
                bg, fg=fg, bold=bold))

    if spec.title == "EOD Summary":
        for header, cond, value, bg in sd.SUMMARY_RULES:
            if header in index:
                out.append(sd.simple_rule(sheet_id, index[header], first,
                                          last, cond, value, bg))

    if spec.title == "Escalation History":
        src = sw.column_letter(index["Source"] + 1)
        for value, bg in sd.ESCALATION_SOURCE_TINTS:
            out.append(sd.boolean_rule(
                sheet_id, 0, first, last,
                '=$%s%d="%s"' % (src, first, value), bg, end_col_index=n))
        names = {"review": sw.column_letter(index["Employee Completion Review"] + 1),
                 "proof": sw.column_letter(index["Proof Verified"] + 1),
                 "by": sw.column_letter(index["Reviewed By"] + 1),
                 "row": first}
        for first_h, last_h, template, bg, bold in sd.ESCALATION_REVIEW_RULES:
            out.append(sd.boolean_rule(
                sheet_id, index[first_h], first, last, template % names, bg,
                fg=sd.INK if bold else None, bold=bold or None,
                end_col_index=index[last_h] + 1))

    if spec.title == "Central Task Queue":
        dl = sw.column_letter(index["Deadline"] + 1)
        st = sw.column_letter(index["Current Status"] + 1)
        tid = sw.column_letter(index["Task ID"] + 1)
        src = sw.column_letter(index["Task Source"] + 1)
        # Overdue: past its deadline and not in a state that closes a row.
        out.append(sd.boolean_rule(
            sheet_id, index["Deadline"], first, last,
            '=AND(%s%d<>"",%s%d<NOW(),NOT(OR(%s%d="VERIFIED_COMPLETED",'
            '%s%d="CANCELLED",%s%d="SYSTEM_CLOSED")))'
            % (dl, first, dl, first, st, first, st, first, st, first),
            sd.WARN_PINK))
        # A Task ID typed twice would collide in `source_ref`.
        out.append(sd.boolean_rule(
            sheet_id, index["Task ID"], first, last,
            '=AND(%s%d<>"",COUNTIF(%s$%d:%s$%d,%s%d)>1)'
            % (tid, first, tid, first, tid, last, tid, first),
            sd.WARN_PINK))
        # Provenance tints across the whole row, as PH does on Task Source.
        out.append(sd.boolean_rule(
            sheet_id, 0, first, last,
            '=$%s%d="MANUAL_QUEUE"' % (src, first),
            sd.TINT_GREEN, end_col_index=n))
        out.append(sd.boolean_rule(
            sheet_id, 0, first, last,
            '=$%s%d="BOT_ASSIGNED"' % (src, first),
            sd.TINT_AMBER, end_col_index=n))
    return out


def requests_for(sheet_id: int, spec: qt.TabSpec, existing_bands: list[dict],
                 existing_cf: int) -> list[dict]:
    return (grid_requests(sheet_id, spec)
            + banner_requests(sheet_id, spec)
            + body_requests(sheet_id, spec)
            + banding_requests(sheet_id, spec, existing_bands)
            + filter_requests(sheet_id, spec)
            + validation_requests(sheet_id, spec)
            + conditional_requests(sheet_id, spec, existing_cf))


# ---------------------------------------------------------------------------
# The live run
# ---------------------------------------------------------------------------

def current_header_row(rows: list[list], spec: qt.TabSpec) -> int | None:
    """Which row the headers sit on RIGHT NOW, by looking for them.

    The target layout cannot be assumed here. `Publish Requests` and
    `EOD Summary` were built with their headers on row 4 and this tool moves
    them to row 1, so "below the header" means something different before and
    after. Measuring against the row the headers are actually on is what
    stops this tool from reading its own banner as somebody's typing.
    """
    probe = [h for h in spec.headers[:3]]
    for i, row in enumerate(rows, start=1):
        cells = [str(c).strip() for c in row]
        if all(p in cells for p in probe):
            return i
    return None


def user_rows_below(book, spec: qt.TabSpec) -> tuple[int, int | None]:
    """(populated rows below the CURRENT header row, that header row).

    A populated row below the headers is somebody's work. The banner rows
    ABOVE the headers are this project's own scaffolding and are not counted:
    they are what the tool is here to rewrite.
    """
    width = sw.column_letter(max(len(spec.headers), spec.grid_columns))
    rows = book.values_get("'%s'!A1:%s%d" % (
        spec.title.replace("'", "''"), width, spec.grid_rows)).get("values") or []
    header_at = current_header_row(rows, spec)
    if header_at is None:
        # No header row found at all: treat every populated row as somebody's,
        # because there is no way to tell scaffolding from content.
        return sum(1 for r in rows if any(str(c).strip() for c in r)), None
    below = rows[header_at:]
    return sum(1 for r in below if any(str(c).strip() for c in r)), header_at


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet-id", default=sw.SPREADSHEET_ID)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--only", action="append",
                    help="limit to these tab titles (repeatable)")
    args = ap.parse_args()

    api = sw.open_api(None, args.sheet_id)
    book = api.book
    meta = book.fetch_sheet_metadata({"fields":
        "sheets(properties(title,sheetId),bandedRanges(bandedRangeId),"
        "conditionalFormats(booleanRule(condition(type))))"})
    by_title = {s["properties"]["title"]: s for s in meta["sheets"]}

    wanted = [s for s in qt.SPECS
              if not args.only or s.title in set(args.only)]
    created_on = datetime.now(COLOMBO).date().isoformat()

    plan: list[tuple[qt.TabSpec, int, list[dict]]] = []
    for spec in wanted:
        live = by_title.get(spec.title)
        if live is None:
            raise DesignRefused(
                "%r is not in the workbook. This tool dresses tabs; it does "
                "not create them. Run automation.create_queue_tabs first."
                % spec.title)
        sheet_id = live["properties"]["sheetId"]
        typed, header_at = user_rows_below(book, spec)
        if typed:
            print("  REFUSED %-22s %d populated row(s) below its header row "
                  "(%s). A design change must not cost somebody their work."
                  % (spec.title, typed, header_at), file=sys.stderr)
            continue
        reqs = requests_for(sheet_id, spec,
                            live.get("bandedRanges") or [],
                            len(live.get("conditionalFormats") or []))
        plan.append((spec, sheet_id, reqs))
        move = ("" if header_at == spec.header_row
                else "  HEADERS MOVE row %s -> %d" % (header_at, spec.header_row))
        print("  %-22s %3d request(s)  header row %d, frozen %d/%d, %d cols%s"
              % (spec.title, len(reqs), spec.header_row, spec.frozen_rows,
                 spec.frozen_columns, spec.grid_columns, move))

    if not args.live:
        print("\nDRY RUN - nothing was sent. Re-run with --live.")
        return 0

    print()
    for spec, sheet_id, reqs in plan:
        # The header band is rewritten first, because moving headers from
        # row 4 to row 1 must happen before the row-1 format is applied.
        block = qt.header_block(spec.title, created_on)
        if spec.header_row == 1:
            book.values_clear("'%s'!A1:%s4" % (
                spec.title.replace("'", "''"),
                sw.column_letter(max(len(spec.headers), spec.grid_columns))))
        book.values_update(
            "'%s'!A1:%s%d" % (spec.title.replace("'", "''"),
                              sw.column_letter(len(spec.headers)), len(block)),
            params={"valueInputOption": "RAW"}, body={"values": block})
        book.batch_update({"requests": reqs})
        print("  applied %-22s %d request(s)" % (spec.title, len(reqs)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
