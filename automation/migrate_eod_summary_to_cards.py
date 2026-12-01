"""Archive the 27-column EOD Summary, then lay out the card version.

Approved by the requester 2026-12-01, Decision 1: take a dated, verified
backup first; preserve every historical record exactly as it stands in a
clearly named archive tab; only then put the 19-column, one-row-per-work-
card layout on the live tab.

The two shapes cannot share a tab - the old one is one row per employee
per day in 27 columns, the new one is one row per PH Dashboard work card
in 19 - so this is a migration, not a column edit.

How history is preserved
------------------------
By `duplicate_sheet`, which copies the worksheet whole: values, formats,
widths, frozen panes, conditional rules, the lot. Not by reading cells
and writing them somewhere else, because a read-write round trip is
exactly where a value gets reformatted, re-typed or truncated. The copy
is then verified cell for cell against the original before the live tab
is touched, and **nothing is cleared if that comparison fails**.

What it refuses
---------------
* A tab whose headers are neither the old 27 nor the new 19 - something
  else has been done to it and a guess would destroy evidence.
* A tab already carrying the new headers: reports ALREADY MIGRATED and
  exits 3. Running this twice must not archive an empty tab over a good
  archive.
* Any failure of the archive verification. The live tab is cleared last
  and only on a clean comparison.

It changes no database and writes no row of EOD data: the writer fills
the new tab on the next run. Dry run unless `--apply`.

Run:
    python automation/migrate_eod_summary_to_cards.py --team team18
    python automation/migrate_eod_summary_to_cards.py --all-teams --apply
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

import google_credentials as gc                         # noqa: E402
from collector import team_profile as tp                # noqa: E402
from collector import three_source_report as tsr        # noqa: E402
from collector import three_source_writer as tsw        # noqa: E402

TAB = tsr.EOD_SUMMARY.title
NEW = list(tsr.EOD_SUMMARY_CARD_HEADERS)
OLD = list(tsr.EOD_SUMMARY_HEADERS)

#: Widest column letter the OLD layout reached, so its header row and data
#: are cleared in full rather than leaving columns T..AA behind the new
#: 19 - a stale old header sitting to the right of the new ones would be
#: read as part of the layout.
OLD_END = tsw._col(max(len(OLD), len(NEW)))


def workbook_id(team_key: str) -> str:
    return json.loads(
        tp.get_profile(team_key).delivery_file
        .read_text(encoding="utf-8"))["spreadsheet_id"]


def archive_name(today: str) -> str:
    return f"{TAB} archive {today}"


def migrate(team_key: str, *, apply: bool, today: str) -> int:
    book = gc.authorize().open_by_key(workbook_id(team_key))
    ws = book.worksheet(TAB)

    head = [h.strip() for h in
            ws.get_values(f"A{tsr.R_HEADER}:{OLD_END}{tsr.R_HEADER}")[0]]
    live = [c for c in head if c]

    if live[:len(NEW)] == NEW:
        print(f"  ALREADY MIGRATED: {TAB} carries the card headers. "
              f"Nothing archived, nothing cleared.")
        return 3
    if live != OLD:
        print(f"  REFUSED: {TAB} headers are neither the old {len(OLD)} "
              f"nor the new {len(NEW)} ({len(live)} found). Something else "
              f"has been done to this tab; guessing would destroy "
              f"evidence.")
        return 1

    rows = ws.get_values(f"A{tsr.R_DATA}:{OLD_END}5000")
    while rows and not any(str(c).strip() for c in rows[-1]):
        rows.pop()
    dates = sorted({r[1] for r in rows if len(r) > 1 and str(r[1]).strip()})
    print(f"  live tab: {len(rows)} historical row(s), "
          f"{len(dates)} work date(s) {dates[:1]}..{dates[-1:]}")

    name = archive_name(today)
    if name in [w.title for w in book.worksheets()]:
        print(f"  REFUSED: a tab named {name!r} already exists. Refusing "
              f"to write a second archive over today's.")
        return 1

    if not apply:
        print(f"  DRY RUN: would duplicate {TAB} -> {name!r}, verify it "
              f"cell for cell, then clear the live tab and write the "
              f"{len(NEW)} card headers. Nothing sent.")
        return 0

    # 1. the copy, whole-worksheet so formatting survives
    arch = book.duplicate_sheet(source_sheet_id=ws.id, new_sheet_name=name)
    print(f"  archived -> {name!r} (sheet id {arch.id})")

    # 2. verify it BEFORE anything is cleared
    back_head = [h.strip() for h in
                 arch.get_values(
                     f"A{tsr.R_HEADER}:{OLD_END}{tsr.R_HEADER}")[0]]
    back = arch.get_values(f"A{tsr.R_DATA}:{OLD_END}5000")
    while back and not any(str(c).strip() for c in back[-1]):
        back.pop()
    if [c for c in back_head if c] != OLD or back != rows:
        print(f"  ARCHIVE VERIFY FAILED: {len(back)} row(s) read back "
              f"against {len(rows)} read. The live tab has NOT been "
              f"touched; delete {name!r} and investigate.")
        return 1
    print(f"  archive verified: {len(back)} row(s) match cell for cell")

    # 3. only now: clear the live tab and lay out the new header
    ws.batch_clear([f"A{tsr.R_HEADER}:{OLD_END}5000"])
    ws.update([NEW], f"A{tsr.R_HEADER}:{tsw._col(len(NEW))}{tsr.R_HEADER}")
    check = [h.strip() for h in
             ws.get_values(f"A{tsr.R_HEADER}:{OLD_END}{tsr.R_HEADER}")[0]]
    if [c for c in check if c] != NEW:
        print(f"  HEADER WRITE FAILED: read back {len(check)} header(s). "
              f"History is safe in {name!r}.")
        return 1
    print(f"  live tab reset: {len(NEW)} card headers written and read back")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None)
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                    help="archive tab date suffix (default: today)")
    args = ap.parse_args(argv)

    if args.all_teams and args.team:
        print("--team and --all-teams are mutually exclusive.")
        return 2
    teams = ([k for k in tp.load_profiles() if k != "dm"]
             if args.all_teams else [args.team or "team18"])

    worst = 0
    for key in teams:
        print(f"{key}  workbook {workbook_id(key)[:8]}...")
        try:
            rc = migrate(key, apply=args.apply, today=args.date)
        except Exception as exc:                            # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            rc = 1
        worst = max(worst, 1 if rc == 1 else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
