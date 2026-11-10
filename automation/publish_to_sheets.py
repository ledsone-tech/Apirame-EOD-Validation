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
    sheet_rows.NOT_VERIFIED: "We couldn't check this",
    sheet_rows.REVIEW: "Needs a look",
    sheet_rows.NOTHING: "No issues found",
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

NOTE = ("'We couldn't check this' means we lack the data. "
        "It does not mean the person did nothing.")

HEADER = ["Person", "Status", "Reason", "What to do next", "Tasks in scope",
          "Claimed done", "Done with no proof", "Blocked",
          "Closed automatically"]
NCOLS = len(HEADER)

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


def plain_reason(status: str, e: dict) -> tuple[str, str]:
    """(one-sentence reason, what to do next) in words a lead can act on."""
    c = e["counts"] or {}
    closed = _closed_sentence(c)

    if e["mapping"] == "UNMAPPED":
        return (f"{LABELS['UNMAPPED']}, so nothing could be read for them. "
                "This is not the same as no work.",
                "Ask the data owner to link this person to a staff record.")

    if status == sheet_rows.NOT_VERIFIED:
        return (f"No sheet update was found on any of {c['tasks_in_scope']} "
                f"tasks, so we couldn't check.{closed}",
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
        return ("; ".join(parts) + "." + closed, " ".join(steps))

    return (f"Updates are readable and nothing needs attention.{closed}",
            "Nothing to do.")


def person_row(e: dict) -> dict:
    status, _ = sheet_rows.person_verdict(e)     # status decided by the engine
    reason, nxt = plain_reason(status, e)
    c = e["counts"] or {}
    return {
        "person": e["name"], "status_key": status, "status": LABELS[status],
        "reason": reason, "next": nxt,
        "tasks": c.get("tasks_in_scope", ""),
        "claimed": c.get("claimed_completed", ""),
        "no_proof": c.get("evidence_missing", ""),
        "blocked": c.get("blocked", ""),
        "closed_auto": c.get("system_closed_excluded", ""),
    }


# --------------------------------------------------------------------------
# Layout (pure: no network, no clock)
# --------------------------------------------------------------------------


def banner_ok(meta: dict) -> str:
    captured = datetime.fromisoformat(meta["captured_at_sl"]).astimezone(SL)
    return f"Data as of {captured:%Y-%m-%d %H:%M} (Asia/Colombo)"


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


def build_layout(summary: dict, meta: dict) -> dict:
    rows = sorted((person_row(e) for e in summary["employees"]),
                  key=lambda r: STATUS_ORDER[r["status_key"]])
    counts = Counter(r["status_key"] for r in rows)
    pad = [""] * (NCOLS - 1)
    summary_cells = [
        f"{LABELS[k]}: {counts.get(k, 0)}"
        for k in (sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED, sheet_rows.NOTHING)]
    values = [
        [banner_ok(meta)] + pad,
        [NOTE] + pad,
        summary_cells + [""] * (NCOLS - 3),
        list(HEADER),
    ] + [[r["person"], r["status"], r["reason"], r["next"], r["tasks"],
          r["claimed"], r["no_proof"], r["blocked"], r["closed_auto"]]
         for r in rows]
    return {"team_id": summary["team_id"], "values": values, "rows": rows,
            "counts": {k: counts.get(k, 0) for k in STATUS_ORDER}}


def render_preview(layout: dict) -> str:
    """A local HTML picture of the sheet, for checking without Google."""
    keyfill = {LABELS[k]: v for k, v in STATUS_FILL.items()}
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           "<title>Sheet preview</title><style>",
           "body{font:14px system-ui,sans-serif;margin:16px}",
           "table{border-collapse:collapse}td,th{border:1px solid #bbb;"
           "padding:6px 8px;vertical-align:top}",
           "th{background:%s}</style></head><body><table>" % HEADER_FILL]
    for r, row in enumerate(layout["values"]):
        out.append("<tr>")
        if r in (ROW_BANNER, ROW_NOTE):
            fill = BANNER_OK_FILL if r == ROW_BANNER else "#fff"
            style = f" style='background:{fill};font-weight:{'700' if r == 0 else '400'}'"
            out.append(f"<td colspan='{NCOLS}'{style}>{html.escape(str(row[0]))}</td>")
        elif r == ROW_HEADER:
            out += [f"<th>{html.escape(c)}</th>" for c in row]
        else:
            for c, cell in enumerate(row):
                fill = ""
                if r == ROW_SUMMARY and c < 3:
                    fill = STATUS_FILL[(sheet_rows.REVIEW, sheet_rows.NOT_VERIFIED,
                                        sheet_rows.NOTHING)[c]]
                elif r >= FIRST_DATA_ROW and c == COL_STATUS:
                    fill = keyfill.get(str(cell), "")
                style = f" style='background:{fill};font-weight:700'" if fill else ""
                out.append(f"<td{style}>{html.escape(str(cell))}</td>")
        out.append("</tr>")
    out.append("</table></body></html>")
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


class GspreadClient:
    """Thin Google Sheets writer. Imported and built only for --live."""

    def __init__(self, cred_file: Path, worksheet_name: str):
        import gspread                               # lazy: --live only
        self._gspread = gspread
        self._gc = gspread.service_account(filename=str(cred_file))
        self._name = worksheet_name

    def _worksheet(self, spreadsheet_id: str, create: bool):
        sh = self._gc.open_by_key(spreadsheet_id)
        try:
            return sh, sh.worksheet(self._name)
        except self._gspread.WorksheetNotFound:
            if not create:
                return sh, None
            return sh, sh.add_worksheet(self._name, rows=200, cols=NCOLS)

    def read_banner(self, spreadsheet_id: str) -> str | None:
        _, ws = self._worksheet(spreadsheet_id, create=False)
        return ws.acell("A1").value if ws else None

    def write_team(self, spreadsheet_id: str, layout: dict) -> None:
        sh, ws = self._worksheet(spreadsheet_id, create=True)
        ws.clear()
        ws.update(values=layout["values"], range_name="A1")
        meta = next(s for s in sh.fetch_sheet_metadata()["sheets"]
                    if s["properties"]["sheetId"] == ws.id)
        existing = len(meta.get("conditionalFormats", []))
        sh.batch_update({"requests": sheet_requests(ws.id, existing)})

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

    summaries = {s["team_id"]: s for s in mcp_summary.summarise_all(
        snapshot, {t.team_id: t for t in teams})}
    for t in teams:
        layout = build_layout(summaries[t.team_id], snapshot["meta"])
        shown = ", ".join(f"{LABELS[k]}: {v}" for k, v in layout["counts"].items())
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
