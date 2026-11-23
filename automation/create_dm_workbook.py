"""Create the Digital Marketing reporting workbook. Structure only.

    python automation/create_dm_workbook.py --dry-run     # what it would do
    python automation/create_dm_workbook.py --create      # actually create

This is the one script in the DM path that writes to Google, and it
writes **no employee data**: eight tabs, a title row, a note row and a
header row each. Nothing else. The report rows come later, from a runner
that does not exist yet, behind approvals that have not been given.

Three guards, because creating a spreadsheet is not undoable by this tool
-------------------------------------------------------------------------
* **It refuses if a DM workbook is already configured.** If
  `~/.eod_secrets/dm_delivery.json` already names a `spreadsheet_id`,
  running this again would create a second workbook and leave the first
  orphaned with nothing pointing at it. Use `--force-new` only when you
  mean exactly that.
* **It creates; it never opens.** There is no `open_by_key` here, so
  there is no code path, typo-reachable or otherwise, that touches the
  Utharsika workbook or any other existing spreadsheet.
* **It reads back what it wrote** and fails if what came back is not what
  was sent, the same rule the Team 18 checkpoints follow.

After it runs, put the printed id into `~/.eod_secrets/dm_delivery.json`
beside the read-only `dsn`. From that moment `collector.workbook_guard`
binds every DM write to that one workbook and refuses the rest.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                      # noqa: E402
from collector import dm_queue as dq                   # noqa: E402
from collector import dm_workbook as dw                # noqa: E402
from collector import team_profile as tp               # noqa: E402
from collector import workbook_guard as wg             # noqa: E402

TITLE = "Yarl PH EOD Validation - Digital Marketing"

#: Rows reserved on every tab before the first data row.
ROWS_PER_TAB = 500


def banner(profile: tp.TeamProfile, tab: dw.TabSpec) -> list[list[str]]:
    """Rows 1-4, from the one definition in `collector.dm_workbook`."""
    from datetime import datetime as _dt
    import json as _json
    cfg = checkpoints.settings(team=profile.key, reload=True)
    raw = _json.loads(profile.config_file.read_text(encoding="utf-8"))
    state = (raw.get("_checkpoint_verification", {})
                .get("assignment_checkpoint", {}).get("state", "UNKNOWN"))
    strip = ([(band, start) for band, start, _ in dq.band_spans()]
             if tab.title == dq.TAB_TITLE else None)
    return dw.banner(tab, work_date=_dt.now(cfg.tz).date().isoformat(),
                     cutoff_label=cfg.assignment_cutoff_hhmm,
                     cutoff_state=state, band_strip=strip)


def already_configured(profile: tp.TeamProfile) -> str | None:
    try:
        return wg.configured_target(profile)
    except wg.CrossTeamWriteError:
        return None


def plan(profile: tp.TeamProfile) -> list[dict]:
    return [{"tab": tab.title, "columns": len(tab.headers),
             "rows_reserved": ROWS_PER_TAB,
             "append_only": tab.append_only,
             "db_derived": tab.db_derived,
             "data_rows_written": 0}
            for tab in dw.TABS]


#: The Sheets API, not the Drive API. `gspread.Client.create` posts to
#: Drive, which needs a Drive scope this project's token deliberately does
#: not have: its scope is `auth/spreadsheets` and nothing wider. The Sheets
#: API has its own `spreadsheets.create`, which that scope does permit, and
#: it takes the whole workbook - eight sheets, their grid properties and
#: their banner rows - in ONE request. So the workbook is created already
#: laid out, there is no half-built intermediate state, and no existing
#: spreadsheet is ever opened.
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"


def _row_data(values: list[str]) -> dict:
    return {"values": [{"userEnteredValue": {"stringValue": v}}
                       for v in values]}


def _sheet_payload(profile: tp.TeamProfile, index: int,
                   tab: dw.TabSpec) -> dict:
    width = max(len(tab.headers), 20)
    return {
        "properties": {
            "sheetId": index + 1,
            "title": tab.title,
            "index": index,
            "gridProperties": {
                "rowCount": ROWS_PER_TAB,
                "columnCount": width,
                # Freeze down to the header row, whichever row that is.
                # `Publish Requests` has its header on row 1, because it
                # is an interface two programs read rather than a report
                # a human reads.
                "frozenRowCount": tab.header_row,
                "frozenColumnCount": tab.frozen_columns,
            },
        },
        "data": [{
            "startRow": 0, "startColumn": 0,
            "rowData": [_row_data(r) for r in banner(profile, tab)],
        }],
    }


def create(profile: tp.TeamProfile) -> dict:
    """Create the workbook and lay out its eight tabs. Returns the id."""
    import google_credentials as gc

    session = gc.authorize().http_client.session
    payload = {
        "properties": {"title": TITLE, "locale": "en_GB",
                       "timeZone": checkpoints.settings(
                           team=profile.key).timezone_name},
        "sheets": [_sheet_payload(profile, i, tab)
                   for i, tab in enumerate(dw.TABS)],
    }
    resp = session.post(SHEETS_API, json=payload)
    if resp.status_code != 200:
        raise RuntimeError(
            f"Sheets API refused to create the workbook "
            f"[{resp.status_code}]: {resp.text[:300]}")
    created = resp.json()
    created_id = created["spreadsheetId"]

    # Read back. What came back must be what was sent. The header row of
    # every tab is fetched in ONE request, by range, so the read-back
    # costs one call rather than eight.
    ranges = [f"{_a1_sheet(tab.title)}!A{dw.R_HEADER}:"
              f"{_col(len(tab.headers))}{dw.R_HEADER}" for tab in dw.TABS]
    got = session.get(f"{SHEETS_API}/{created_id}/values:batchGet",
                      params=[("ranges", r) for r in ranges])
    if got.status_code != 200:
        raise RuntimeError(
            f"created {created_id} but could not read it back "
            f"[{got.status_code}]: {got.text[:300]}")
    # batchGet answers in the order the ranges were asked for, so the
    # reply is zipped with the tabs rather than matched back by parsing
    # the echoed range - which is what got `Today's Assignments` wrong:
    # its apostrophe is doubled inside A1 quoting and no amount of
    # stripping quotes turns `Today''s Assignments` back into the title.
    value_ranges = got.json().get("valueRanges", [])
    if len(value_ranges) != len(dw.TABS):
        raise RuntimeError(
            f"asked for {len(dw.TABS)} header ranges, got "
            f"{len(value_ranges)} back; refusing to report a read-back "
            f"that did not cover every tab")

    mismatches = []
    for tab, vr in zip(dw.TABS, value_ranges):
        rows = vr.get("values") or [[]]
        row = [c.strip() for c in rows[0]]
        if row != list(tab.headers):
            mismatches.append(tab.title)

    return {"spreadsheet_id": created_id, "title": TITLE,
            "url": created.get("spreadsheetUrl", ""),
            "tabs": [s["properties"]["title"]
                     for s in created.get("sheets", [])],
            "header_mismatches": mismatches,
            "data_rows_written": 0,
            "created_at": datetime.now().isoformat(timespec="seconds")}


def _a1_sheet(title: str) -> str:
    """A sheet title, quoted for A1 notation.

    An apostrophe inside the title is doubled, which is the rule A1
    notation has always had and the reason the first read-back of
    `Today's Assignments` reported a mismatch against a tab that was
    perfectly correct.
    """
    return "'" + title.replace("'", "''") + "'"


def _col(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA."""
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan and touch nothing")
    ap.add_argument("--create", action="store_true",
                    help="create the workbook (writes to Google)")
    ap.add_argument("--force-new", action="store_true",
                    help="create a SECOND workbook even though one is "
                         "already configured")
    args = ap.parse_args()

    profile = tp.get_profile("dm")
    existing = already_configured(profile)

    if args.dry_run or not args.create:
        print(f"title : {TITLE}")
        print(f"owner : the account behind the current OAuth token")
        print(f"guard : {profile.delivery_file.name} currently names "
              f"{'a workbook' if existing else 'NO workbook'}")
        print("tabs  :")
        for row in plan(profile):
            flags = []
            if row["append_only"]:
                flags.append("append-only")
            if row["db_derived"]:
                flags.append("held on db failure")
            print(f"  {row['tab']:<30} {row['columns']:>2} cols  "
                  f"{row['rows_reserved']} rows  "
                  f"{', '.join(flags)}")
        print("\ndata rows that would be written: 0")
        if not args.create:
            print("\nthis was a dry run; pass --create to create it")
        return 0

    if existing and not args.force_new:
        print(f"REFUSED: {profile.delivery_file} already names a Digital "
              f"Marketing workbook (...{existing[-6:]}). Creating another "
              f"would orphan it. Pass --force-new if that is what you "
              f"mean.")
        return 2

    result = create(profile)
    print(json.dumps(result, indent=2))
    if result["header_mismatches"]:
        print(f"\nFAILED read-back on: {result['header_mismatches']}")
        return 1
    print(f"\nCreated. {len(result['tabs'])} tabs, 0 data rows.")
    print(f"spreadsheet id: {result['spreadsheet_id']}")
    print(f"\nNext: put it in {profile.delivery_file} as "
          f"'spreadsheet_id', beside the read-only 'dsn'. Until then "
          f"workbook_guard has nothing to bind DM writes to.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
