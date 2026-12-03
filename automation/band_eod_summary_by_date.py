"""Tint `EOD Summary` rows by work date, so each date reads as one block.

The tab keeps every work date, one row per employee per day, across 27
columns. A lead opening it to read yesterday has to find where yesterday
ends and the day before begins, and a date column alone does not show
that at a glance.

`three_source_writer` now applies this on every write that changes the
tab, which is the path that keeps it true as new dates arrive. This
script is for the two cases that path cannot reach:

* the tabs that already hold rows written before banding existed, and
* a tab whose colours are wrong or were cleared, where re-running the
  checkpoint would report UNCHANGED and send nothing.

It reads the tab, builds exactly the same requests as the writer (one
call, `three_source_writer.date_band_requests`, so the two cannot drift)
and applies them. It changes **cell backgrounds only** - no value, no
formula, no row, no column, no tab. Dry run unless `--apply`.

Run:
    python automation/band_eod_summary_by_date.py --team team18
    python automation/band_eod_summary_by_date.py --team team18 --apply
    python automation/band_eod_summary_by_date.py --all-teams --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                         # noqa: E402
from collector import team_profile as tp                # noqa: E402
from collector import three_source_report as tsr        # noqa: E402
from collector import three_source_writer as tsw        # noqa: E402

SPEC = tsr.EOD_SUMMARY
TAB = SPEC.title


def workbook_id(team_key: str) -> str:
    """The team's OWN workbook. Never a default: banding one team's tab
    with another team's id is a write to the wrong lead's sheet."""
    return json.loads(
        tp.get_profile(team_key).delivery_file
        .read_text(encoding="utf-8"))["spreadsheet_id"]


def band_one(team_key: str, *, apply: bool) -> int:
    book = gc.authorize().open_by_key(workbook_id(team_key))
    ws = book.worksheet(TAB)

    head = [h.strip() for h in
            ws.get_values(f"A{tsr.R_HEADER}:ZZ{tsr.R_HEADER}")[0]]
    if head[:len(SPEC.headers)] != list(SPEC.headers):
        print(f"  REFUSED: {TAB} headers do not match the spec "
              f"({len(head)} found, {len(SPEC.headers)} expected). "
              f"Colouring a tab whose columns are not the ones this "
              f"script believes in would tint the wrong range.")
        return 1

    rows = ws.get_values(
        f"A{tsr.R_DATA}:{tsw._col(len(SPEC.headers))}5000")
    while rows and not any(str(c).strip() for c in rows[-1]):
        rows.pop()
    if not rows:
        print(f"  {TAB} holds no data rows; nothing to band.")
        return 3

    reqs = tsw.date_band_requests(SPEC, rows, getattr(ws, "id", None))
    dates = []
    for r in rows:
        d = str(r[SPEC.headers.index("Work Date")]).strip() if r else ""
        if d and d not in dates:
            dates.append(d)
    print(f"  {len(rows)} data row(s), {len(dates)} work date(s), "
          f"{len(reqs)} band(s)")
    for i, d in enumerate(dates):
        print(f"    {d}  ->  "
              f"{tsr.DATE_BAND_COLOURS[i % len(tsr.DATE_BAND_COLOURS)]}")

    if not apply:
        print("  DRY RUN: nothing sent to Google. Add --apply to write.")
        return 0
    tsw.retry(lambda: book.batch_update({"requests": reqs}))
    print(f"  applied {len(reqs)} band(s) to {TAB}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None,
                    help="team key, e.g. team18 (default: team18)")
    ap.add_argument("--all-teams", action="store_true",
                    help="every team with a three-source profile")
    ap.add_argument("--apply", action="store_true",
                    help="write. Backgrounds only; dry run without it.")
    args = ap.parse_args(argv)

    if args.all_teams and args.team:
        print("--team and --all-teams are mutually exclusive.")
        return 2
    if args.all_teams:
        teams = [k for k in tp.load_profiles() if k != "dm"]
    else:
        teams = [args.team or "team18"]

    worst = 0
    for key in teams:
        print(f"{key}  workbook {workbook_id(key)[:8]}...")
        try:
            rc = band_one(key, apply=args.apply)
        except Exception as exc:                            # noqa: BLE001
            # One team's failure must not stop the others: a missing tab
            # on team22 is no reason to leave team18 unbanded.
            print(f"  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            rc = 1
        worst = max(worst, 1 if rc == 1 else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
