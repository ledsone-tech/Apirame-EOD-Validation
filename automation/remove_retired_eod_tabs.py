"""Delete the two retired EOD tabs from each team's workbook.

Asked for on 2026-12-02: remove `EOD Card Detail` and
`EOD Summary archive 2026-12-02` from all five workbooks and stop
maintaining per-card rows. The requester was told first that
`EOD Card Detail` is the live per-card tab and the only remaining copy of
those rows, and chose to remove it anyway, so **this deletion loses the
per-card record on purpose**.

THIS IS THE ONLY SCRIPT HERE THAT DELETES A WORKSHEET
-----------------------------------------------------
So it is narrow on purpose:

* it deletes **only** the titles in `DOOMED`, matched exactly. Any other
  tab, including the other dated archives, is untouched and unlisted.
* it **exports every row to a local CSV first** and refuses to delete if
  the export fails. The requester accepted losing the per-card tab; they
  did not ask for the rows to be unrecoverable the same minute, and a
  local file costs nothing. Delete `03_Data/retired_eod_tabs/` yourself
  once you are sure.
* it counts the workbook's tabs before and after and fails loudly if
  anything other than the doomed tabs disappeared.
* dry run by default.

    python automation/remove_retired_eod_tabs.py --all-teams
    python automation/remove_retired_eod_tabs.py --all-teams --live
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                          # noqa: E402
from collector import team_profile as tp                 # noqa: E402
from collector import three_source_report as tsr         # noqa: E402

#: Exactly what may be deleted. Spelled in full, matched exactly, and
#: nothing is derived by pattern - an `EOD Summary archive ...` glob would
#: have swept up `EOD Summary archive 2026-12-01` too, which nobody asked
#: about.
DOOMED = (
    "EOD Card Detail",
    "EOD Summary archive 2026-12-02",
)

OUT = ROOT / "03_Data" / "retired_eod_tabs"


def workbook_id(team_key: str) -> str:
    delivery = tp.get_profile(team_key).delivery_file
    return json.loads(
        delivery.read_text(encoding="utf-8"))["spreadsheet_id"]


def export(ws, *, team_key: str) -> int:
    """Every value on the tab, to a local CSV. Returns the row count."""
    values = ws.get_values()
    OUT.mkdir(parents=True, exist_ok=True)
    safe = ws.title.replace(" ", "_").replace("/", "-")
    path = OUT / f"{team_key}_{safe}.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(values)
    data = [r for r in values[1:] if any(str(c).strip() for c in r)]
    print(f"      exported {len(data)} data row(s) -> {path}")
    return len(data)


def handle_team(team_key: str, *, live: bool) -> int:
    book = gc.authorize().open_by_key(workbook_id(team_key))
    print(f"{team_key}  {book.title!r}")
    before = [ws.title for ws in book.worksheets()]
    print(f"  tabs before {len(before)}")

    present = [t for t in DOOMED if t in before]
    missing = [t for t in DOOMED if t not in before]
    for t in missing:
        print(f"  {t!r} is not in this workbook - nothing to do")

    if not present:
        print("  nothing to delete")
        return 0

    for title in present:
        ws = book.worksheet(title)
        print(f"  {title!r}  gid={ws.id}")
        try:
            export(ws, team_key=team_key)
        except Exception as exc:                            # noqa: BLE001
            print(f"      REFUSED to delete: the export failed "
                  f"({type(exc).__name__}: {str(exc)[:90]}). Nothing was "
                  f"removed from this workbook.")
            return 1
        if not live:
            print("      dry run: not deleted")
            continue
        book.del_worksheet(ws)
        print("      DELETED")

    after = [ws.title for ws in book.worksheets()]
    if live:
        unexpected = sorted(set(before) - set(after) - set(present))
        if unexpected:
            print(f"  FAIL a tab disappeared that was not on the list: "
                  f"{unexpected}")
            return 1
        still = [t for t in present if t in after]
        if still:
            print(f"  FAIL still present after deletion: {still}")
            return 1
        print(f"  tabs after  {len(after)} - only the listed tab(s) went")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None)
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args(argv)

    #: A guard, not decoration: this script deletes, and a tab still in
    #: `tsr.TABS` is one the next run would recreate - so deleting it
    #: would churn rather than retire it.
    live_titles = set(tsr.TAB_TITLES)
    clash = sorted(set(DOOMED) & live_titles)
    if clash:
        print(f"REFUSED: {clash} are still in tsr.TABS, so the next run "
              f"would write them straight back. Retire them in the code "
              f"first.")
        return 2

    teams = ([k for k in tp.load_profiles() if k != "dm"]
             if args.all_teams else [args.team or "team18"])
    worst = 0
    for key in teams:
        try:
            worst = max(worst, handle_team(key, live=args.live))
        except Exception as exc:                            # noqa: BLE001
            print(f"{key}  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            worst = 1
    if not args.live:
        print("\nDRY RUN: nothing was deleted.")
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
