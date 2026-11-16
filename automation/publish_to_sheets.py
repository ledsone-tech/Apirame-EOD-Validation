"""
Publish each team's EOD validation to its own Google Sheet for the team lead.

One spreadsheet per team, so a lead only ever sees their own people. The
content is the same judgement the rest of the tool makes (collector.sheet_rows
decides the status of each person); this script only puts it into plain
language, colours it, and writes it.

    python automation/publish_to_sheets.py --all-teams             # preview only
    python automation/publish_to_sheets.py --team 19 --dry-run     # same
    python automation/publish_to_sheets.py --all-teams --live      # writes to Google
    python automation/publish_to_sheets.py --all-teams --live --run-engine

Default is a DRY RUN: it writes a local HTML preview under 03_Data/ and never
contacts Google. Only --live writes to Google.

Input today is the newest 03_Data/mcp_snapshot_<date>.json (the path that works
without database logins). The full dataset written by collector.extract has a
different shape (no `proof_unverified` or `tasks_in_scope` counts), so it is NOT
read here until that mapping is made exactly; see 09_Documentation.

If the data is missing, unreadable, older than --max-snapshot-age-hours, or the
engine run (--run-engine) fails, the data rows are NOT overwritten. Only the top
banner changes, to a red "Update failed ... Showing data from ..." message.

Google access uses a service account via gspread (imported only for --live).
The key file path comes from the environment variable EOD_GSHEETS_CRED_FILE and
is never printed, logged or stored. Names are never written to the log; teams
are reported by id.

Exit codes: 0 ok, 1 failure banner written / a team skipped, 2 usage or setup error.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "04_Build"
DATA = ROOT / "03_Data"
CONFIG_DIR = ROOT / "config"
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(BUILD))
from collector import mcp_summary, rules, sheet_rows, team_config  # noqa: E402

CRED_ENV = "EOD_GSHEETS_CRED_FILE"
DEFAULT_WORKSHEET = "EOD Validation"
PLACEHOLDER_ID = "PASTE_ID_HERE"
DEFAULT_MAX_AGE_HOURS = 36.0

# --------------------------------------------------------------------------
# Plain-language labels: the ONLY place internal terms are translated.
# --------------------------------------------------------------------------

LABELS = {
    sheet_rows.NOT_VERIFIED: "No update found",
    sheet_rows.REVIEW: "Review needed",
    sheet_rows.NOTHING: "Nothing to review",
    rules.V_COMPLETED_PROOF_UNVERIFIED: "Link provided, not yet checked",
    rules.V_SYSTEM_CLOSED: "Closed automatically, not credited",
    "UNMAPPED": "Not linked to a staff record",
}

#: Lead attention order: things to act on first.
STATUS_ORDER = {sheet_rows.REVIEW: 0, sheet_rows.NOT_VERIFIED: 1,
                sheet_rows.NOTHING: 2}

STATUS_FILL = {sheet_rows.REVIEW: "#F4CCCC",          # red
               sheet_rows.NOT_VERIFIED: "#FFE599",    # amber
               sheet_rows.NOTHING: "#B6D7A8"}         # green
BANNER_OK_FILL = "#DCE6F5"
BANNER_FAIL_FILL = "#B3261E"
HEADER_FILL = "#E8EAED"

NOTE = ("'No update found' means no update was found to check. "
        "It does not mean the person did nothing. "
        "'Nothing to review' is not an approval.")

HEADER = ["Person", "Status", "Reason", "What to do next", "Tasks in scope",
          "Claimed done", "Done with no proof", "Blocked",
          "Closed automatically"]
NCOLS = len(HEADER)

# --------------------------------------------------------------------------
# Layouts. "classic" is the first published format and is kept unchanged as the
# rollback target (git tag sheets-classic-v1). "new" is the slim main tab plus a
# Details tab. Choose per run (--layout) or per team in config/sheets.json.
# --------------------------------------------------------------------------

LAYOUTS = ("classic", "new")
DEFAULT_LAYOUT = "classic"
DETAILS_WORKSHEET = "EOD Details"
DETAILS_UNUSED = "This tab is not used by the current layout."

ICONS = {sheet_rows.REVIEW: "\U0001F534", sheet_rows.NOT_VERIFIED: "\U0001F7E1",
         sheet_rows.NOTHING: "\U0001F7E2"}                 # red / yellow / green

LINKS_FILE = "mywork_links.json"
MYWORK_LABEL = "Open My Work"
MYWORK_URL = "https://docs.google.com/spreadsheets/d/{}"
_SHEET_ID = re.compile(r"^[A-Za-z0-9_-]{20,100}$")

HEADER_NEW = ["Person", "Status", "Reason", "What to do next", "My Work sheet"]
COL_MYWORK = 4
NCOLS_NEW = len(HEADER_NEW)
HEADER_DETAILS = ["Person", "Status", "Total tasks counted", "New today",
                  "Carried over (open from earlier days)", "Closed today",
                  "Claimed done", "Done with no proof", "Blocked",
                  "Auto-closed (not credited)"]
NCOLS_DETAILS = len(HEADER_DETAILS)
ROW_DETAILS_HEADER, FIRST_DETAILS_ROW = 1, 2

#: Hover notes on the header cells (Google Sheets cell notes).
HEADER_NOTES_NEW = {
    "My Work sheet": "Opens this person's own My Work sheet. You need access to "
                     "it: if Google shows 'Request access', ask the sheet "
                     "owner or the data owner. Blank means no sheet is on "
                     "record for this person.",
    "Status": "Review needed: a person should check this. No update "
              "found: no update was available to check, which says nothing about "
              "the person's work. Nothing to review: nothing needs attention, "
              "and it is not an approval.",
}
HEADER_NOTES_DETAILS = {
    "Total tasks counted": "Tasks counted for the work date: created that day, "
                           "closed that day, or created earlier and still open.",
    "New today": "Tasks created (assigned) on the work date.",
    "Carried over (open from earlier days)":
        "Created before the work date and still open.",
    "Closed today": "Tasks closed on the work date. A task created and closed "
                    "the same day is counted here and in 'New today'.",
    "Claimed done": "Tasks the person marked DONE.",
    "Done with no proof": "Marked DONE but no proof link was found.",
    "Blocked": "Tasks the person reported as blocked.",
    "Auto-closed (not credited)": "Tasks the system closed itself. They are "
                                  "included in the total but not credited to "
                                  "anyone, in either direction.",
}


def load_mywork_links(path: Path) -> dict[int, str]:
    """{staff_user_id: spreadsheet id} from the local, git-ignored links file.

    Missing or unreadable file means no links (blank cells), never a failure.
    Ids that do not look like Google ids are dropped, so nothing odd can end up
    inside a sheet formula.
    """
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8")).get("links", {})
        return {int(k): v for k, v in raw.items()
                if isinstance(v, str) and _SHEET_ID.match(v)}
    except (OSError, ValueError, AttributeError):
        return {}


def mywork_formula(sheet_id: str | None) -> str:
    if not sheet_id:
        return ""
    return f'=HYPERLINK("{MYWORK_URL.format(sheet_id)}","{MYWORK_LABEL}")'


def status_text(key: str, layout: str = DEFAULT_LAYOUT) -> str:
    """Status words as shown on the sheet (the new layout adds a colour icon)."""
    return (f"{ICONS[key]} {LABELS[key]}" if layout == "new" else LABELS[key])


ROW_BANNER, ROW_NOTE, ROW_SUMMARY, ROW_HEADER = 0, 1, 2, 3
FIRST_DATA_ROW = 4          # 0-based; frozen rows = FIRST_DATA_ROW
COL_STATUS = 1

# --------------------------------------------------------------------------
# Wording
# --------------------------------------------------------------------------


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _closed_sentence(c: dict) -> str:
    n, x = c.get("tasks_in_scope"), c.get("system_closed_excluded")
    if n in (None, "") or x in (None, ""):
        return ""
    return f" {LABELS[rules.V_SYSTEM_CLOSED]}: {x} of {n} tasks."


def plain_reason(status: str, e: dict,
                 include_closed: bool = True) -> tuple[str, str]:
    """(one-sentence reason, what to do next) in words a lead can act on.

    include_closed=False drops the auto-closed sentence; the new layout shows
    that number in its own Details column instead.
    """
    c = e["counts"] or {}
    closed = _closed_sentence(c) if include_closed else ""

    if e["mapping"] == "UNMAPPED":
        return (f"{LABELS['UNMAPPED']}, so nothing could be read for them. "
                "This is not the same as no work.",
                "Ask the data owner to link this person to a staff record.")

    if status == sheet_rows.NOT_VERIFIED:
        return (f"No sheet update was found on any of {c['tasks_in_scope']} "
                f"tasks.{closed}",
                "Check they have filled in their My Work sheet. "
                "This is not a finding about their work.")

    if status == sheet_rows.REVIEW:
        parts, steps = [], []
        if c["evidence_missing"]:
            parts.append(_count(c["evidence_missing"], "task")
                         + " marked DONE with no proof link")
            steps.append("Ask them to add proof links in column K.")
        if c["proof_unverified"]:
            parts.append(f"{LABELS[rules.V_COMPLETED_PROOF_UNVERIFIED]}: "
                         + _count(c["proof_unverified"], "task"))
            steps.append("Open the proof links and check they show the work.")
        if c["ambiguous"]:
            parts.append(_count(c["ambiguous"], "status entry", "status entries")
                         + " in column A couldn't be read")
            steps.append("Ask them to use a clear status such as DONE, "
                         "IN PROGRESS or BLOCKED.")
        if c["blocked"]:
            parts.append(_count(c["blocked"], "task") + " reported blocked")
            steps.append("Ask what is blocking them and whether you can help.")
        # F-01: these two were missing, so a REVIEW raised only by unverified
        # or in-progress tasks published with an empty reason line.
        if c["not_verified"]:
            parts.append(_count(c["not_verified"], "task")
                         + f" of {c['tasks_in_scope']} with no update to check")
            steps.append("Check they have filled in their My Work sheet for "
                         "this day. This is not a finding about their work.")
        if c["in_progress"]:
            parts.append(_count(c["in_progress"], "task") + " still in progress")
            steps.append("Check whether these are on track for their deadline.")
        return ("; ".join(parts) + "." + closed, " ".join(steps))

    return (f"Updates are readable and nothing needs attention.{closed}",
            "Nothing to do.")


def person_row(e: dict, layout: str = DEFAULT_LAYOUT,
               links: dict | None = None) -> dict:
    status, _ = sheet_rows.person_verdict(e)     # status decided by the engine
    reason, nxt = plain_reason(status, e, include_closed=layout != "new")
    c = e["counts"] or {}
    return {
        "person": e["name"], "status_key": status,
        "status": status_text(status, layout),
        "reason": reason, "next": nxt,
        "tasks": c.get("tasks_in_scope", ""),
        "new_today": c.get("assigned_today", ""),
        "carried": c.get("carried_forward_open", ""),
        "closed_today": c.get("closed_today", ""),
        "claimed": c.get("claimed_completed", ""),
        "no_proof": c.get("evidence_missing", ""),
        "blocked": c.get("blocked", ""),
        "closed_auto": c.get("system_closed_excluded", ""),
        "mywork": mywork_formula((links or {}).get(e.get("staff_user_id"))),
    }


# --------------------------------------------------------------------------
# Layout (pure: no network, no clock)
# --------------------------------------------------------------------------


def banner_ok(meta: dict) -> str:
    captured = datetime.fromisoformat(meta["captured_at_sl"]).astimezone(SL)
    text = f"Data as of {captured:%Y-%m-%d %H:%M} (Asia/Colombo)"
    work_date = meta.get("work_date")
    if work_date and work_date != f"{captured:%Y-%m-%d}":
        # e.g. the morning run showing the previous working day's closing picture
        text += f" · work date {work_date}"
    return text


def previous_data_time(existing: str | None) -> str | None:
    """The timestamp of the data currently on the sheet, from its banner."""
    if not existing:
        return None
    m = re.match(r"Data as of (.+?) \(Asia/Colombo\)", existing)
    if m:
        return m.group(1)
    m = re.search(r"Showing data from (.+?)\.\s*$", existing)
    return m.group(1) if m else None


def failure_banner(now: datetime, reason: str, previous: str | None) -> str:
    tail = (f"Showing data from {previous}." if previous
            else "No earlier data is available on this sheet.")
    return f"Update failed at {now:%Y-%m-%d %H:%M}: {reason} {tail}"


def build_layout(summary: dict, meta: dict, layout: str = DEFAULT_LAYOUT,
                 links: dict | None = None) -> dict:
    if layout not in LAYOUTS:
        raise ValueError(f"unknown layout {layout!r}")
    rows = sorted((person_row(e, layout, links) for e in summary["employees"]),
                  key=lambda r: STATUS_ORDER[r["status_key"]])
    counts = Counter(r["status_key"] for r in rows)
    keys = (sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED, sheet_rows.NOTHING)
    out = {"team_id": summary["team_id"], "rows": rows, "layout": layout,
           "counts": {k: counts.get(k, 0) for k in STATUS_ORDER}}

    if layout == "new":
        pad = [""] * (NCOLS_NEW - 1)
        total = len(rows)
        summary_cells = [f"{LABELS[k]}: {counts.get(k, 0)} of {total} people"
                         for k in keys]
        out["ncols"] = NCOLS_NEW
        out["values"] = [
            [banner_ok(meta)] + pad,
            [NOTE] + pad,
            summary_cells + [""] * (NCOLS_NEW - 3),
            list(HEADER_NEW),
        ] + [[r["person"], r["status"], r["reason"], r["next"], r["mywork"]]
             for r in rows]
        out["link_col"] = COL_MYWORK
        details_note = (
            f"Counts for work date {meta['work_date']}. A task is counted if it "
            "was created that day, closed that day, or created earlier and is "
            "still open. A task created and closed the same day appears in both "
            "'New today' and 'Closed today'. Auto-closed tasks are part of the "
            "total but are not credited to anyone.")
        out["details"] = [
            [details_note] + [""] * (NCOLS_DETAILS - 1),
            list(HEADER_DETAILS),
        ] + [[r["person"], r["status"], r["tasks"], r["new_today"],
              r["carried"], r["closed_today"], r["claimed"], r["no_proof"],
              r["blocked"], r["closed_auto"]] for r in rows]
        return out

    pad = [""] * (NCOLS - 1)
    summary_cells = [f"{LABELS[k]}: {counts.get(k, 0)}" for k in keys]
    out["ncols"] = NCOLS
    out["values"] = [
        [banner_ok(meta)] + pad,
        [NOTE] + pad,
        summary_cells + [""] * (NCOLS - 3),
        list(HEADER),
    ] + [[r["person"], r["status"], r["reason"], r["next"], r["tasks"],
          r["claimed"], r["no_proof"], r["blocked"], r["closed_auto"]]
         for r in rows]
    return out


def _preview_table(values: list, ncols: int, keyfill: dict, *,
                   top_rows: tuple, header_row: int, first_data_row: int,
                   summary_row: int | None) -> list[str]:
    out = ["<table>"]
    for r, row in enumerate(values):
        out.append("<tr>")
        if r in top_rows:
            fill = BANNER_OK_FILL if r == ROW_BANNER else "#fff"
            style = f" style='background:{fill};font-weight:{'700' if r == 0 else '400'}'"
            out.append(f"<td colspan='{ncols}'{style}>{html.escape(str(row[0]))}</td>")
        elif r == header_row:
            out += [f"<th>{html.escape(c)}</th>" for c in row]
        else:
            for c, cell in enumerate(row):
                fill = ""
                if summary_row is not None and r == summary_row and c < 3:
                    fill = STATUS_FILL[(sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED,
                                        sheet_rows.NOTHING)[c]]
                elif r >= first_data_row and c == COL_STATUS:
                    fill = keyfill.get(str(cell), "")
                style = f" style='background:{fill};font-weight:700'" if fill else ""
                m = re.match(r'=HYPERLINK\("([^"]+)","([^"]+)"\)$', str(cell))
                shown = (f"<a href='{html.escape(m.group(1))}'>"
                         f"{html.escape(m.group(2))}</a>" if m
                         else html.escape(str(cell)))
                out.append(f"<td{style}>{shown}</td>")
        out.append("</tr>")
    out.append("</table>")
    return out


def render_preview(layout: dict) -> str:
    """A local HTML picture of the sheet, for checking without Google."""
    keyfill = {}
    for k, v in STATUS_FILL.items():
        keyfill[status_text(k, "classic")] = v
        keyfill[status_text(k, "new")] = v
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           "<title>Sheet preview</title><style>",
           "body{font:14px system-ui,sans-serif;margin:16px}",
           "table{border-collapse:collapse;margin-bottom:24px}td,th{border:1px solid #bbb;"
           "padding:6px 8px;vertical-align:top}h2{font-size:15px}",
           "th{background:%s}</style></head><body>" % HEADER_FILL]
    name = layout.get("layout", DEFAULT_LAYOUT)
    out.append(f"<p><i>Layout: {name}</i></p>")
    ncols = layout.get("ncols", NCOLS)
    if name == "new":
        out.append(f"<h2>Tab: {html.escape(DEFAULT_WORKSHEET)}</h2>")
    out += _preview_table(layout["values"], ncols, keyfill,
                          top_rows=(ROW_BANNER, ROW_NOTE), header_row=ROW_HEADER,
                          first_data_row=FIRST_DATA_ROW, summary_row=ROW_SUMMARY)
    if name == "new":
        out.append(f"<h2>Tab: {html.escape(DETAILS_WORKSHEET)}</h2>")
        out += _preview_table(layout["details"], NCOLS_DETAILS, keyfill,
                              top_rows=(0,), header_row=ROW_DETAILS_HEADER,
                              first_data_row=FIRST_DETAILS_ROW, summary_row=None)
    out.append("</body></html>")
    return "".join(out)


# --------------------------------------------------------------------------
# Google Sheets requests (pure builders; the client just sends them)
# --------------------------------------------------------------------------


def _rgb(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return {"red": r, "green": g, "blue": b}


def _fmt(sheet_id, r0, r1, c0, c1, fmt, fields):
    return {"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": r0, "endRowIndex": r1,
                  "startColumnIndex": c0, "endColumnIndex": c1},
        "cell": {"userEnteredFormat": fmt}, "fields": fields}}


def banner_format_request(sheet_id: int, failed: bool) -> dict:
    return _fmt(sheet_id, ROW_BANNER, ROW_BANNER + 1, 0, NCOLS, {
        "backgroundColor": _rgb(BANNER_FAIL_FILL if failed else BANNER_OK_FILL),
        "textFormat": {"bold": True,
                       "foregroundColor": _rgb("#FFFFFF" if failed else "#000000")},
    }, "userEnteredFormat(backgroundColor,textFormat)")


def sheet_requests(sheet_id: int, existing_rules: int) -> list[dict]:
    """Formatting for a successful publish. Idempotent across runs."""
    f = "userEnteredFormat(backgroundColor,textFormat)"
    reqs: list[dict] = [
        {"mergeCells": {"range": {
            "sheetId": sheet_id, "startRowIndex": r, "endRowIndex": r + 1,
            "startColumnIndex": 0, "endColumnIndex": NCOLS},
            "mergeType": "MERGE_ALL"}} for r in (ROW_BANNER, ROW_NOTE)]
    reqs.append(banner_format_request(sheet_id, failed=False))
    for col, key in enumerate((sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED,
                               sheet_rows.NOTHING)):
        reqs.append(_fmt(sheet_id, ROW_SUMMARY, ROW_SUMMARY + 1, col, col + 1,
                         {"backgroundColor": _rgb(STATUS_FILL[key]),
                          "textFormat": {"bold": True}}, f))
    reqs.append(_fmt(sheet_id, ROW_HEADER, ROW_HEADER + 1, 0, NCOLS,
                     {"backgroundColor": _rgb(HEADER_FILL),
                      "textFormat": {"bold": True}}, f))
    reqs.append(_fmt(sheet_id, FIRST_DATA_ROW, 1000, 0, NCOLS,
                     {"wrapStrategy": "WRAP", "verticalAlignment": "TOP"},
                     "userEnteredFormat(wrapStrategy,verticalAlignment)"))
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": sheet_id,
                       "gridProperties": {"frozenRowCount": FIRST_DATA_ROW}},
        "fields": "gridProperties.frozenRowCount"}})
    for col, px in enumerate((150, 190, 380, 300, 100, 100, 110, 80, 130)):
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": sheet_id, "dimension": "COLUMNS",
                      "startIndex": col, "endIndex": col + 1},
            "properties": {"pixelSize": px}, "fields": "pixelSize"}})
    # Conditional formatting on the Status column. Old rules are removed first
    # so repeated runs never pile up duplicates.
    reqs += [{"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": 0}}
             for _ in range(existing_rules)]
    for i, key in enumerate(STATUS_ORDER):
        reqs.append({"addConditionalFormatRule": {"index": i, "rule": {
            "ranges": [{"sheetId": sheet_id, "startRowIndex": FIRST_DATA_ROW,
                        "startColumnIndex": COL_STATUS,
                        "endColumnIndex": COL_STATUS + 1}],
            "booleanRule": {
                "condition": {"type": "TEXT_EQ",
                              "values": [{"userEnteredValue": LABELS[key]}]},
                "format": {"backgroundColor": _rgb(STATUS_FILL[key]),
                           "textFormat": {"bold": True}}}}}})
    return reqs


def reset_requests(sheet_id: int) -> list[dict]:
    """Wipe merges and formatting so one layout never inherits another's.

    Needed for switching layouts in either direction (including rollback):
    Google refuses to merge cells that overlap an existing, different merge.
    Values are not touched here.
    """
    return [
        {"unmergeCells": {"range": {"sheetId": sheet_id}}},
        {"repeatCell": {"range": {"sheetId": sheet_id}, "cell": {},
                        "fields": "userEnteredFormat"}},
        {"updateCells": {"range": {"sheetId": sheet_id}, "fields": "note"}},
    ]


def _status_rules(sheet_id: int, col: int, first_row: int, layout: str,
                  existing_rules: int) -> list[dict]:
    reqs = [{"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": 0}}
            for _ in range(existing_rules)]
    for i, key in enumerate(STATUS_ORDER):
        reqs.append({"addConditionalFormatRule": {"index": i, "rule": {
            "ranges": [{"sheetId": sheet_id, "startRowIndex": first_row,
                        "startColumnIndex": col, "endColumnIndex": col + 1}],
            "booleanRule": {
                "condition": {"type": "TEXT_EQ",
                              "values": [{"userEnteredValue":
                                          status_text(key, layout)}]},
                "format": {"backgroundColor": _rgb(STATUS_FILL[key]),
                           "textFormat": {"bold": True}}}}}})
    return reqs


def _header_notes(sheet_id: int, row: int, header: list[str],
                  notes: dict) -> list[dict]:
    reqs = []
    for col, name in enumerate(header):
        if name in notes:
            reqs.append({"updateCells": {
                "range": {"sheetId": sheet_id, "startRowIndex": row,
                          "endRowIndex": row + 1, "startColumnIndex": col,
                          "endColumnIndex": col + 1},
                "rows": [{"values": [{"note": notes[name]}]}],
                "fields": "note"}})
    return reqs


def _widths(sheet_id: int, widths: tuple) -> list[dict]:
    return [{"updateDimensionProperties": {
        "range": {"sheetId": sheet_id, "dimension": "COLUMNS",
                  "startIndex": col, "endIndex": col + 1},
        "properties": {"pixelSize": px}, "fields": "pixelSize"}}
        for col, px in enumerate(widths)]


def sheet_requests_new(sheet_id: int, existing_rules: int) -> list[dict]:
    """Formatting for the slim main tab of the new layout."""
    f = "userEnteredFormat(backgroundColor,textFormat)"
    reqs: list[dict] = [
        {"mergeCells": {"range": {
            "sheetId": sheet_id, "startRowIndex": r, "endRowIndex": r + 1,
            "startColumnIndex": 0, "endColumnIndex": NCOLS_NEW},
            "mergeType": "MERGE_ALL"}} for r in (ROW_BANNER, ROW_NOTE)]
    reqs.append(_fmt(sheet_id, ROW_BANNER, ROW_BANNER + 1, 0, NCOLS_NEW, {
        "backgroundColor": _rgb(BANNER_OK_FILL),
        "textFormat": {"bold": True, "foregroundColor": _rgb("#000000")}}, f))
    for col, key in enumerate((sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED,
                               sheet_rows.NOTHING)):
        reqs.append(_fmt(sheet_id, ROW_SUMMARY, ROW_SUMMARY + 1, col, col + 1,
                         {"backgroundColor": _rgb(STATUS_FILL[key]),
                          "textFormat": {"bold": True}}, f))
    reqs.append(_fmt(sheet_id, ROW_HEADER, ROW_HEADER + 1, 0, NCOLS_NEW,
                     {"backgroundColor": _rgb(HEADER_FILL),
                      "textFormat": {"bold": True}}, f))
    reqs.append(_fmt(sheet_id, FIRST_DATA_ROW, 1000, 0, NCOLS_NEW,
                     {"wrapStrategy": "WRAP", "verticalAlignment": "TOP"},
                     "userEnteredFormat(wrapStrategy,verticalAlignment)"))
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": sheet_id,
                       "gridProperties": {"frozenRowCount": FIRST_DATA_ROW}},
        "fields": "gridProperties.frozenRowCount"}})
    reqs += _widths(sheet_id, (170, 210, 460, 340, 130))
    reqs += _header_notes(sheet_id, ROW_HEADER, HEADER_NEW, HEADER_NOTES_NEW)
    reqs += _status_rules(sheet_id, COL_STATUS, FIRST_DATA_ROW, "new",
                          existing_rules)
    return reqs


def details_requests(sheet_id: int, existing_rules: int) -> list[dict]:
    """Formatting for the Details tab of the new layout."""
    f = "userEnteredFormat(backgroundColor,textFormat)"
    reqs: list[dict] = [
        {"mergeCells": {"range": {
            "sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1,
            "startColumnIndex": 0, "endColumnIndex": NCOLS_DETAILS},
            "mergeType": "MERGE_ALL"}},
        _fmt(sheet_id, 0, 1, 0, NCOLS_DETAILS,
             {"backgroundColor": _rgb(BANNER_OK_FILL),
              "wrapStrategy": "WRAP", "verticalAlignment": "TOP"},
             "userEnteredFormat(backgroundColor,wrapStrategy,verticalAlignment)"),
        _fmt(sheet_id, ROW_DETAILS_HEADER, ROW_DETAILS_HEADER + 1, 0,
             NCOLS_DETAILS, {"backgroundColor": _rgb(HEADER_FILL),
                             "textFormat": {"bold": True},
                             "wrapStrategy": "WRAP"},
             "userEnteredFormat(backgroundColor,textFormat,wrapStrategy)"),
        _fmt(sheet_id, FIRST_DETAILS_ROW, 1000, 0, NCOLS_DETAILS,
             {"verticalAlignment": "TOP"}, "userEnteredFormat(verticalAlignment)"),
        {"updateSheetProperties": {
            "properties": {"sheetId": sheet_id, "gridProperties": {
                "frozenRowCount": FIRST_DETAILS_ROW}},
            "fields": "gridProperties.frozenRowCount"}},
        {"updateDimensionProperties": {
            "range": {"sheetId": sheet_id, "dimension": "ROWS",
                      "startIndex": 0, "endIndex": 1},
            "properties": {"pixelSize": 70}, "fields": "pixelSize"}},
    ]
    reqs += _widths(sheet_id, (170, 210, 120, 100, 150, 110, 110, 130, 90, 140))
    reqs += _header_notes(sheet_id, ROW_DETAILS_HEADER, HEADER_DETAILS,
                          HEADER_NOTES_DETAILS)
    reqs += _status_rules(sheet_id, COL_STATUS, FIRST_DETAILS_ROW, "new",
                          existing_rules)
    return reqs


class GspreadClient:
    """Thin Google Sheets writer. Imported and built only for --live."""

    def __init__(self, cred_file: Path, worksheet_name: str):
        import gspread                               # lazy: --live only

        # This file is also loaded by path in the tests, so its own directory
        # is not guaranteed to be importable.
        if str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
        import google_credentials                    # service account OR OAuth

        self._gspread = gspread
        # Accepts either a service-account key or an OAuth installed-app
        # client. An OAuth client needs a one-time consent first; see
        # `python automation/google_credentials.py --authorize`.
        self._gc = google_credentials.authorize(cred_file,
                                                gspread_module=gspread)
        self._name = worksheet_name

    def _get_ws(self, sh, name: str, create: bool, cols: int):
        try:
            return sh.worksheet(name)
        except self._gspread.WorksheetNotFound:
            if not create:
                return None
            return sh.add_worksheet(name, rows=200, cols=cols)

    def _worksheet(self, spreadsheet_id: str, create: bool):
        sh = self._gc.open_by_key(spreadsheet_id)
        return sh, self._get_ws(sh, self._name, create, NCOLS)

    @staticmethod
    def _rule_counts(sh) -> dict[int, int]:
        return {s["properties"]["sheetId"]: len(s.get("conditionalFormats", []))
                for s in sh.fetch_sheet_metadata()["sheets"]}

    def read_banner(self, spreadsheet_id: str) -> str | None:
        _, ws = self._worksheet(spreadsheet_id, create=False)
        return ws.acell("A1").value if ws else None

    def write_team(self, spreadsheet_id: str, layout: dict) -> None:
        sh, ws = self._worksheet(spreadsheet_id, create=True)
        is_new = layout.get("layout", DEFAULT_LAYOUT) == "new"
        dws = self._get_ws(sh, DETAILS_WORKSHEET, create=is_new,
                           cols=NCOLS_DETAILS)
        ws.clear()
        values = layout["values"]
        link_col = layout.get("link_col")
        if link_col is not None:
            # Everything is written raw (so text is never reinterpreted); only
            # the link column is then written as formulas.
            raw = [list(row) for row in values]
            for r in range(FIRST_DATA_ROW, len(raw)):
                raw[r][link_col] = ""
            ws.update(values=raw, range_name="A1")
            if len(values) > FIRST_DATA_ROW:
                col = chr(ord("A") + link_col)
                ws.update(values=[[row[link_col]] for row in values[FIRST_DATA_ROW:]],
                          range_name=f"{col}{FIRST_DATA_ROW + 1}", raw=False)
        else:
            ws.update(values=values, range_name="A1")
        if is_new:
            dws.clear()
            dws.update(values=layout["details"], range_name="A1")
        elif dws is not None:
            # Rollback: a Details tab left by the new layout must not show stale
            # numbers. It is cleared and marked, never deleted.
            dws.clear()
            dws.update(values=[[DETAILS_UNUSED]], range_name="A1")
        rules = self._rule_counts(sh)
        requests = reset_requests(ws.id)
        requests += (sheet_requests_new if is_new else sheet_requests)(
            ws.id, rules.get(ws.id, 0))
        if dws is not None:
            requests += reset_requests(dws.id)
            if is_new:
                requests += details_requests(dws.id, rules.get(dws.id, 0))
            else:
                requests += [{"deleteConditionalFormatRule": {
                    "sheetId": dws.id, "index": 0}}
                    for _ in range(rules.get(dws.id, 0))]
        sh.batch_update({"requests": requests})

    def write_failure(self, spreadsheet_id: str, text: str) -> None:
        sh, ws = self._worksheet(spreadsheet_id, create=True)
        ws.update(values=[[text]], range_name="A1")        # data rows untouched
        sh.batch_update({"requests": [banner_format_request(ws.id, failed=True)]})


# --------------------------------------------------------------------------
# Inputs and failure detection
# --------------------------------------------------------------------------


def find_snapshot(snapshot: Path | None, date: str | None) -> Path | None:
    if snapshot:
        return snapshot if snapshot.is_file() else None
    if date:
        p = DATA / f"mcp_snapshot_{date}.json"
        return p if p.is_file() else None
    found = sorted(DATA.glob("mcp_snapshot_*.json"))
    return found[-1] if found else None


def load_fresh_snapshot(args, now: datetime) -> tuple[dict | None, str | None]:
    path = find_snapshot(args.snapshot, args.date)
    if path is None:
        return None, "No data file was found for this update."
    try:
        snap = mcp_summary.load_snapshot(path)
        captured = datetime.fromisoformat(
            snap["meta"]["captured_at_sl"]).astimezone(SL)
        mcp_summary.parse_groups(snap)
    except (ValueError, KeyError, TypeError, OSError):
        return None, "The data file could not be read."
    # An explicit --date is a deliberate look at a past day; skip the age guard.
    if not args.date and now - captured > timedelta(
            hours=args.max_snapshot_age_hours):
        return None, (f"The data is out of date (captured "
                      f"{captured:%Y-%m-%d %H:%M}) and needs to be refreshed.")
    return snap, None


def explain_engine_failure(output: str) -> str:
    low = output.lower()
    if "days old" in low and "slice" in low:
        return ("The PH Dashboard roster data is more than 3 days old and "
                "needs to be re-captured.")
    if "credential file not found" in low:
        return "Database credentials are not set up on the scheduled machine."
    if "src-b" in low and "unavailable" in low:
        return "The task database could not be reached."
    return "The daily data run failed. Ask the system owner to check it."


def run_engine(args) -> str | None:
    """Run the daily engine; return a plain-language reason if it failed."""
    cmd = [sys.executable, str(ROOT / "automation" / "run_pilot.py")]
    if args.all_teams:
        cmd.append("--all-teams")
    elif args.team:
        cmd += ["--team", str(args.team)]
    if args.date:
        cmd += ["--date", args.date]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0:
        return None
    # The engine output names people, so only a plain reason leaves this function.
    return explain_engine_failure((proc.stdout or "") + (proc.stderr or ""))


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--team", type=int, help="PH team id from config/teams.json")
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--date", help="use the snapshot for this work date")
    ap.add_argument("--live", action="store_true",
                    help="write to Google Sheets (default is a dry run)")
    ap.add_argument("--dry-run", action="store_true",
                    help="local preview only (this is the default)")
    ap.add_argument("--run-engine", action="store_true",
                    help="run automation/run_pilot.py first; a failure becomes "
                         "the sheet's red banner")
    ap.add_argument("--layout", choices=LAYOUTS,
                    help="sheet format for every team in this run, overriding "
                         "config/sheets.json. 'classic' is the original format "
                         "(use it to roll back); 'new' is the slim main tab + "
                         "Details tab. Without this, each team uses its "
                         "'layout' in config/sheets.json, else the file's "
                         "top-level 'layout', else classic.")
    ap.add_argument("--links", type=Path, default=None,
                    help="personal My Work sheet ids (default "
                         "03_Data/mywork_links.json, git-ignored); the 'new' "
                         "layout shows them as a link column")
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--max-snapshot-age-hours", type=float,
                    default=DEFAULT_MAX_AGE_HOURS)
    ap.add_argument("--config", type=Path, default=CONFIG_DIR / "sheets.json")
    return ap


def _load_sheets_config(path: Path) -> tuple[str, dict[int, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = {int(k): v.get("spreadsheet_id", "")
           for k, v in data.get("teams", {}).items()}
    return (data.get("worksheet_name", DEFAULT_WORKSHEET),
            {k: v for k, v in ids.items() if v and v != PLACEHOLDER_ID})


def _load_layouts(path: Path) -> tuple[str, dict[int, str]]:
    """(default layout, {team id: layout}) from the sheets config."""
    data = json.loads(path.read_text(encoding="utf-8"))
    default = data.get("layout", DEFAULT_LAYOUT)
    per_team = {int(k): v["layout"] for k, v in data.get("teams", {}).items()
                if isinstance(v, dict) and v.get("layout")}
    for value in (default, *per_team.values()):
        if value not in LAYOUTS:
            raise ValueError(f"layout must be one of {', '.join(LAYOUTS)}")
    return default, per_team


def run(argv=None, *, now=None, client_factory=None, out_dir=None,
        engine_runner=None) -> int:
    args = _parser().parse_args(argv)
    if args.team and args.all_teams:
        print("use either --team or --all-teams, not both")
        return 2
    if args.live and args.dry_run:
        print("use either --live or --dry-run, not both")
        return 2
    now = now or datetime.now(SL)
    out_dir = Path(out_dir) if out_dir else DATA

    cfg_default, cfg_layouts = DEFAULT_LAYOUT, {}
    try:
        cfg_default, cfg_layouts = _load_layouts(args.config)
    except OSError:
        pass                      # no config yet: fine for a dry run
    except ValueError as exc:
        print(f"cannot use layout setting in {args.config.name}: {exc}")
        return 2

    def layout_for(team) -> str:
        return args.layout or cfg_layouts.get(team.team_id) or cfg_default

    try:
        configured = team_config.load_teams()
        teams = (list(configured.values()) if args.all_teams else
                 [team_config.get_team(args.team or team_config.default_team_id())])
    except team_config.TeamConfigError as exc:
        print(f"team config problem: {exc}")
        return 2

    client, sheet_ids = None, {}
    if args.live:
        try:
            ws_name, sheet_ids = _load_sheets_config(args.config)
        except (OSError, ValueError) as exc:
            print(f"cannot read {args.config.name}: {type(exc).__name__}")
            return 2
        cred = os.environ.get(CRED_ENV)
        if not cred or not Path(cred).is_file():
            print(f"set {CRED_ENV} to the service-account key file "
                  "(kept outside the project)")
            return 2
        try:
            client = (client_factory or GspreadClient)(Path(cred), ws_name)
        except ImportError:
            print("gspread is not installed: pip install -r requirements.txt")
            return 2

    failure = (engine_runner or run_engine)(args) if args.run_engine else None
    snapshot = None
    if failure is None:
        snapshot, failure = load_fresh_snapshot(args, now)

    skipped: list[int] = []
    if failure:
        for t in teams:
            if not args.live:
                print(f"[dry-run] team {t.team_id}: would show banner: "
                      f"{failure_banner(now, failure, None)}")
                continue
            sid = sheet_ids.get(t.team_id)
            if not sid:
                skipped.append(t.team_id)
                continue
            prev = previous_data_time(client.read_banner(sid))
            client.write_failure(sid, failure_banner(now, failure, prev))
            print(f"team {t.team_id}: failure banner written")
        print(f"update failed: {failure}")
        return 1

    links = load_mywork_links(args.links or DATA / LINKS_FILE)
    summaries = {s["team_id"]: s for s in mcp_summary.summarise_all(
        snapshot, {t.team_id: t for t in teams})}
    for t in teams:
        lay = layout_for(t)
        layout = build_layout(summaries[t.team_id], snapshot["meta"], lay, links)
        shown = ", ".join(f"{LABELS[k]}: {v}" for k, v in layout["counts"].items())
        if lay != DEFAULT_LAYOUT:
            shown += f"; layout: {lay}"
        if not args.live:
            out = out_dir / (f"sheets_preview_t{t.team_id}_"
                             f"{snapshot['meta']['work_date']}.html")
            out.write_text(render_preview(layout), encoding="utf-8")
            print(f"[dry-run] team {t.team_id}: {len(layout['rows'])} people "
                  f"({shown}) -> {out.name}")
            continue
        sid = sheet_ids.get(t.team_id)
        if not sid:
            skipped.append(t.team_id)
            print(f"team {t.team_id}: no spreadsheet id in the config; skipped")
            continue
        client.write_team(sid, layout)
        print(f"team {t.team_id}: published {len(layout['rows'])} people "
              f"({shown})")
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(run())
