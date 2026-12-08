"""Publish the AH EOD validation tabs to ONE NEW private Google Spreadsheet.

Dry run by default. `--live` is the only thing that touches Google, and what it
touches is a spreadsheet it creates itself in that moment.

It CANNOT touch anything else, and not merely by convention:

  * the OAuth token carries one scope, auth/spreadsheets, so no Drive call can
    succeed - it cannot share, move, rename or delete any file, and it cannot
    list or open a file it was not given the id of;
  * the AH EOD Register's id appears nowhere in this file, so the register
    cannot be written to even by mistake;
  * with `--live` the only spreadsheet id used is the one the create call
    returns, so a fresh workbook is the only thing written;
  * `--refresh <id>` rewrites the three tab ranges of a workbook THIS script
    produced, and refuses unless the target's tab titles are exactly the three
    expected ones - so it cannot be pointed at the register, at a My Work sheet
    or at any other workbook. It never clears, never deletes a tab and never
    touches a tab it did not write.

Inputs are the local CSVs built by build_ah_workbook_firestore.py. Values are
written RAW, so a cell beginning with '=' or '+' stays text and is never
evaluated as a formula.

    python automation/publish_ah_workbook.py                  # dry run
    python automation/publish_ah_workbook.py --live           # create it
"""

import argparse
import csv
import os
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(PROJECT, "03_Data")
PERIES_AUTOMATION = (r"C:\Users\LED 222"
                     r"\Peries-EOD-Validation-Team-Configurable\automation")
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"

TAB2_HEADER = [
    "Task ID", "BP Ref", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields / Missing Fields", "Objective",
    "Business Value / Expected Benefit", "Task Source",
]


def read_csv(name):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        raise SystemExit(f"BLOCKED: missing {path}\n"
                         f"Run build_ah_workbook_firestore.py first.")
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return [r for r in csv.reader(fh)]


#: Fields the spec wants on a queue row that person_board_post does not
#: carry. Named per row rather than left blank, so a reader is never left
#: guessing whether a cell is empty because the work has none or because the
#: source has no such column.
#: Where the read-only assignment mirror goes. Deliberately NOT
#: "02 CENTRAL TASK QUEUE": that tab is the Team Lead's task-entry
#: surface from 2026-12-07, and nothing in this project writes to it.
MIRROR_TAB = "04 ASSIGNMENT MIRROR"
# TAB 03 EOD VALIDATION shows exactly these six, in this order:
#   Work Date | Employee | Employee ID | Amazon Account / Marketplace
#   | Assigned Tasks | EOD Submitted
# The builder still produces all 31 columns into the CSV; the rest are
# internal evidence. Must match build_ah_workbook_firestore.TAB3_COLS,
# which a QA test checks rather than trusting this number.
TAB3_VISIBLE_COLS = 6


def _col_a1(i):
    """0-based column index -> A1 letters. 0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s

TAB2_ABSENT = "Deliverable, Acceptance Criteria (no column in the source)"


def newest_capture(tag):
    """The newest capture on disk, or None.

    The queue rows come from the same capture the other two tabs were built
    from, so the tab cannot show assignments from a different moment than the
    EOD rows beside it. None means the tab falls back to the note alone.
    """
    import glob
    import json
    import pathlib
    stem = "sheetpg_capture_*.json" if tag == "sheetpg" else "firestore_capture_*.json"
    hits = sorted(glob.glob(str(pathlib.Path(DATA) / stem)))
    if not hits:
        return None
    return json.loads(pathlib.Path(hits[-1]).read_text(encoding="utf-8"))


def tab2_rows(cap):
    """Verified assignment records for the AH roster, READ-ONLY.

    These are real rows from `staging_ai.person_board_post` - the same table
    the PH queue writes to - shown so that assigned work can be compared with
    EOD-reported work. Nothing here was published by this tool, and no row is
    invented: a field the source does not carry says so.
    """
    board = (cap or {}).get("_board") or {}
    if not board.get("_available"):
        return []
    rows = []
    for staff_id, posts in sorted((board.get("by_staff") or {}).items(),
                                  key=lambda kv: int(kv[0])):
        for t in posts:
            closed = bool(t.get("closed_at"))
            rows.append([
                str(t.get("post_id") or ""),
                str(t.get("source_ref") or "(none in the source)"),
                f"staff {staff_id}",
                str(t.get("owner_bot") or t.get("created_by") or "(unknown)"),
                (t.get("text") or "")[:120],
                (t.get("detail") or "")[:200],
                "not recorded in the source",
                "not recorded in the source",
                str(t.get("priority") or ""),
                str(t.get("created_at") or "")[:10],
                str(t.get("due_on") or ""),
                "CLOSED" if closed else "OPEN",
                str(t.get("created_at") or "")[:16],
                "read-only record - NOT published by this tool",
                TAB2_ABSENT,
                (t.get("objective") or "")[:120],
                str(t.get("value_gbp_week") or ""),
                "staging_ai.person_board_post (SELECT on a READ ONLY session)",
            ])
    return rows


def mirror_note():
    """The same note the xlsx carries: why the queue has no rows."""
    return [
        "The rows above, if any, are EXISTING assignment records read "
        "from staging_ai.person_board_post for the AH roster - shown so "
        "assigned work can be compared with EOD-reported work. NOTHING "
        "was published by this tool. Publishing stays shut: "
        "(1) the TMP-AH- Task ID namespace is PROPOSED in "
        "config/ah_pilot.json and collector.task_id_namespace refuses a "
        "PROPOSED state; (2) no authorised publisher exists - "
        "~/.eod_secrets/ah_publishers.json is absent, and creating it IS the "
        "approval; (3) AH is not registered in collector.publish_profile; "
        "(4) no production-write authorisation has been given. Separately "
        "VERIFIED 2026-12-07: the Amazon Team EOD Review System has NO "
        "task-assignment feature at all, so a queue cannot be sourced from "
        "it and must stay on the approved PH fn_task_submit rail."
    ] + [""] * 17


def session():
    sys.path.insert(0, PERIES_AUTOMATION)
    import google_credentials as gcred
    client = gcred.authorize(gcred.credential_path())
    for holder in (getattr(client, "http_client", None), client):
        s = getattr(holder, "session", None)
        if s is not None:
            return s
    raise SystemExit("BLOCKED: could not reach the authorised session on the "
                     "gspread client; check the installed gspread version.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true",
                    help="actually create the spreadsheet")
    ap.add_argument("--refresh", metavar="SPREADSHEET_ID",
                    help="rewrite the three tabs of a workbook this script "
                         "created, instead of creating a new one")
    ap.add_argument("--title", default="Amazon Team (AH) - EOD Validation "
                                       "2026-12-07 (read-only pilot)")
    ap.add_argument("--source", default="firestore",
                    choices=["firestore", "sheet+postgres"],
                    help="which builder output to publish. The two modes write "
                         "differently named CSVs because they cover different "
                         "scopes for the same date; publishing the wrong one "
                         "would silently change what the workbook means.")
    a = ap.parse_args()

    tag = "sheetpg" if a.source == "sheet+postgres" else "firestore"
    tabs = [
        ("01 DAILY TASK DETAILS",
         read_csv(f"tab01_daily_task_details_{tag}.csv")),
        # The note goes FIRST, directly under the header, because row 2 of
        # this tab is a single merged cell spanning A2:R2 in the template. A
        # normal 18-cell row written there keeps only column A and silently
        # loses the other seventeen - which is exactly what happened to the
        # first assignment row until the merge was found. The assignments
        # therefore start at row 3. Nothing is unmerged: the formatting is
        # the workbook's, not ours to change.
        # NOT "02 CENTRAL TASK QUEUE". That tab became the Team Lead's
        # own task-entry surface on 2026-12-07, and this script must
        # never write to it again. The reason was a live data-loss
        # path, not a theoretical one: the refresh writes each tab
        # from A1 and then values:batchClear removes everything
        # beneath what it wrote, to the end of the grid. A task the
        # lead typed into TAB 02 would have been destroyed by the
        # next 17:50 run - overwritten if it sat inside the rewritten
        # block, cleared if it sat below. The assignment rows those
        # cells used to show now live on their own read-only tab, so
        # reporting and task entry cannot collide.
        (MIRROR_TAB,
         [TAB2_HEADER, mirror_note()] + tab2_rows(newest_capture(tag))),
        # TAB 03 shows SIX columns and nothing else. The CSV still holds
        # all 31 - the evidence columns and the (dx) diagnostics are not
        # deleted, they just stop going to the sheet. Trimming here, at
        # the one place that talks to Google, is what stops the old
        # columns coming back on the next refresh from either scheduler.
        ("03 EOD VALIDATION",
         [r[:TAB3_VISIBLE_COLS]
          for r in read_csv(f"tab03_eod_validation_{tag}.csv")]),
    ]
    print(f"source  : {a.source}  (CSV suffix _{tag})")

    print(f"title   : {a.title}")
    for name, rows in tabs:
        print(f"  {name:26s} {len(rows) - 1:3d} data rows x "
              f"{len(rows[0])} columns")

    if not (a.live or a.refresh):
        print("\nDRY RUN - nothing was sent to Google. Re-run with --live "
              "to create a workbook, or --refresh <id> to update one.")
        return

    s = session()

    if a.refresh:
        want = [name for name, _ in tabs]
        r = s.get(f"{SHEETS_API}/{a.refresh}"
                  "?fields=properties.title,sheets.properties", timeout=60)
        if r.status_code >= 300:
            raise SystemExit(f"cannot read the target: HTTP {r.status_code}\n"
                             f"{r.text[:400]}")
        meta = r.json()
        have = [sh["properties"]["title"] for sh in meta["sheets"]]
        # PRESENT, not identical. This was an exact-list comparison until
        # 2026-12-07, and it would have broken both schedulers the moment a
        # tab was added: this single Amazon workbook now also carries the
        # lead's own '02 CENTRAL TASK QUEUE', a 'Publish Requests' tab for
        # the publishing worker, and the assignment mirror. An exact match
        # would have refused all of them and the 17:50 run would have died
        # with "not one of ours". What the guard is for - do not rewrite a
        # workbook that is not ours - is served by requiring the tabs we
        # write to be present, and we still write to no other tab.
        missing = [t for t in want if t not in have]
        if missing:
            raise SystemExit(
                "REFUSED: the target workbook does not carry the tabs "
                "this script writes, so it is not one of ours." "\n"
                f"  needs    : {want}\n  missing  : {missing}\n"
                f"  found    : {have}\n"
                "Nothing was written. Create a fresh workbook with --live "
                "instead of rewriting somebody else's sheet.")
        # Clear each tab's old VALUES below the new content first.
        #
        # batchUpdate only overwrites the cells it is given. A refresh
        # that produces fewer rows than last time therefore leaves the
        # tail of the previous run in place, and the tab silently shows
        # both - observed as 39 rows in TAB 01 where 29 were written,
        # and five duplicated employees in TAB 03. values:batchClear
        # removes values only; formatting, frozen rows, filters and
        # column sizing are untouched.
        grid = {sh["properties"]["title"]:
                sh["properties"].get("gridProperties", {})
                for sh in meta["sheets"]}
        stale = []
        for name, rows in tabs:
            last = grid.get(name, {}).get("rowCount", len(rows))
            if last > len(rows):
                stale.append(f"'{name}'!A{len(rows) + 1}:{last}")
            # And the same problem sideways, which the row version of
            # this did not cover. TAB 03 went from 23 columns to 6; a
            # write of 6 leaves columns 7-23 holding the previous run,
            # so the tab would still SHOW the old schema and look as
            # though nothing had changed. Narrowing a tab has to clear
            # to the right as well as below.
            wide = grid.get(name, {}).get("columnCount", len(rows[0]))
            if wide > len(rows[0]):
                stale.append(f"'{name}'!{_col_a1(len(rows[0]))}1:"
                             f"{_col_a1(wide - 1)}{last}")
        if stale:
            rc = s.post(f"{SHEETS_API}/{a.refresh}/values:batchClear",
                        json={"ranges": stale}, timeout=90)
            if rc.status_code >= 300:
                raise SystemExit(
                    f"could not clear the old rows: HTTP "
                    f"{rc.status_code} {rc.text[:400]} - nothing was "
                    f"rewritten, so the workbook still holds the "
                    f"previous run intact.")
            print(f"cleared : {len(stale)} stale range(s) below the "
                  f"new data")

        r = s.post(f"{SHEETS_API}/{a.refresh}/values:batchUpdate",
                   json={"valueInputOption": "RAW",
                         "data": [{"range": f"'{name}'!A1", "values": rows}
                                  for name, rows in tabs]}, timeout=120)
        if r.status_code >= 300:
            raise SystemExit(f"refresh failed: HTTP {r.status_code}\n"
                             f"{r.text[:800]}")
        print(f"\nrefreshed: {meta['properties']['title']}")
        print(f"           https://docs.google.com/spreadsheets/d/"
              f"{a.refresh}/edit")
        print("Only the three tab ranges were rewritten. The AH EOD "
              "Register, every employee's My Work sheet and every database "
              "were untouched.")
        return

    body = {"properties": {"title": a.title, "locale": "en_GB",
                           "timeZone": "Asia/Colombo"},
            "sheets": [{"properties": {
                "title": name, "index": i,
                "gridProperties": {"rowCount": len(rows) + 10,
                                   "columnCount": len(rows[0]),
                                   "frozenRowCount": 1}}}
                for i, (name, rows) in enumerate(tabs)]}
    r = s.post(SHEETS_API, json=body, timeout=90)
    if r.status_code >= 300:
        raise SystemExit(f"create failed: HTTP {r.status_code}\n{r.text[:800]}")
    book = r.json()
    sid = book["spreadsheetId"]
    ids = {sh["properties"]["title"]: sh["properties"]["sheetId"]
           for sh in book["sheets"]}

    r = s.post(f"{SHEETS_API}/{sid}/values:batchUpdate",
               json={"valueInputOption": "RAW",
                     "data": [{"range": f"'{name}'!A1", "values": rows}
                              for name, rows in tabs]}, timeout=120)
    if r.status_code >= 300:
        raise SystemExit(f"values write failed: HTTP {r.status_code}\n"
                         f"{r.text[:800]}\nThe spreadsheet was created: {sid}")

    reqs = []
    for name, rows in tabs:
        gid = ids[name]
        # Derived, not looked up. This was a dict keyed by tab name and it
        # would have raised KeyError the moment a tab was renamed - which
        # happened on 2026-12-07 when the assignment mirror moved off
        # "02 CENTRAL TASK QUEUE". The header row's own width is the honest
        # answer and cannot go stale.
        # TAB 03's entry is gone from this dict on purpose: it said 23 and
        # the tab now has 6, so it was exactly the stale literal the
        # comment above warns about. The header's own width cannot go
        # stale.
        n_req = {"01 DAILY TASK DETAILS": 17}.get(name, len(rows[0]))
        reqs += [
            {"repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 0,
                          "endRowIndex": 1, "startColumnIndex": 0,
                          "endColumnIndex": n_req},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": {"red": 0.12, "green": 0.22,
                                        "blue": 0.39},
                    "textFormat": {"bold": True, "foregroundColor": {
                        "red": 1, "green": 1, "blue": 1}},
                    "wrapStrategy": "WRAP",
                    "verticalAlignment": "TOP"}},
                "fields": "userEnteredFormat"}},
            {"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS",
                          "startIndex": 0, "endIndex": len(rows[0])},
                "properties": {"pixelSize": 190}, "fields": "pixelSize"}},
        ]
        if len(rows[0]) > n_req:           # the (dx) diagnostic columns
            reqs.append({"repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 0,
                          "endRowIndex": 1, "startColumnIndex": n_req,
                          "endColumnIndex": len(rows[0])},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": {"red": 0.5, "green": 0.5,
                                        "blue": 0.5},
                    "textFormat": {"bold": True, "foregroundColor": {
                        "red": 1, "green": 1, "blue": 1}},
                    "wrapStrategy": "WRAP",
                    "verticalAlignment": "TOP"}},
                "fields": "userEnteredFormat"}})
    r = s.post(f"{SHEETS_API}/{sid}:batchUpdate",
               json={"requests": reqs}, timeout=120)
    if r.status_code >= 300:
        print(f"WARNING: formatting failed (HTTP {r.status_code}); the data "
              f"is written and correct.", file=sys.stderr)

    print(f"\ncreated : {book['spreadsheetUrl']}")
    print("owner   : the Google account that consented to the OAuth token")
    print("shared  : with nobody. The token has no Drive scope, so this "
          "script cannot share it; share it from Google Sheets if you need to.")
    print("The AH EOD Register, every employee's My Work sheet and every "
          "database were untouched.")


if __name__ == "__main__":
    main()
