"""Sit the EOD Summary archive tab immediately beside EOD Summary.

Requested 2026-12-01: the archive of the old 27-column layout should be
next to the live tab, not wherever a duplicate happened to land, so a
lead reading the new tab can reach the history in one click.

Moves a tab. It writes no cell, changes no value and touches no database.
Dry run unless `--apply`.

Run:
    python automation/place_eod_archive_tab.py --all-teams
    python automation/place_eod_archive_tab.py --all-teams --apply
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

TAB = tsr.EOD_SUMMARY.title
PREFIX = f"{TAB} archive"


def workbook_id(team_key: str) -> str:
    return json.loads(
        tp.get_profile(team_key).delivery_file
        .read_text(encoding="utf-8"))["spreadsheet_id"]


def place(team_key: str, *, apply: bool) -> int:
    sh = gc.authorize().open_by_key(workbook_id(team_key))
    meta = sh.fetch_sheet_metadata()
    by_title = {s["properties"]["title"]: s["properties"]
                for s in meta["sheets"]}

    if TAB not in by_title:
        print(f"  REFUSED: no {TAB!r} tab.")
        return 1
    archives = sorted(t for t in by_title if t.startswith(PREFIX))
    if not archives:
        print(f"  nothing to move: no tab starting {PREFIX!r}.")
        return 3

    live_index = by_title[TAB]["index"]
    reqs = []
    for offset, title in enumerate(archives, start=1):
        want = live_index + offset
        now = by_title[title]["index"]
        if now == want:
            print(f"  {title!r} already at index {now}")
            continue
        print(f"  {title!r}: index {now} -> {want}")
        reqs.append({"updateSheetProperties": {
            "properties": {"sheetId": by_title[title]["sheetId"],
                           "index": want},
            "fields": "index"}})

    if not reqs:
        return 0
    if not apply:
        print("  DRY RUN: nothing sent. Add --apply to move.")
        return 0

    sh.batch_update({"requests": reqs})
    after = {s["properties"]["title"]: s["properties"]["index"]
             for s in sh.fetch_sheet_metadata()["sheets"]}
    ok = all(after[t] == after[TAB] + i
             for i, t in enumerate(archives, start=1))
    print(f"  read back: {TAB} at {after[TAB]}, "
          + ", ".join(f"{t} at {after[t]}" for t in archives))
    print("  MOVE " + ("PASS" if ok else "MISMATCH"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None)
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    teams = ([k for k in tp.load_profiles() if k != "dm"]
             if args.all_teams else [args.team or "team18"])
    worst = 0
    for key in teams:
        print(f"{key}  workbook {workbook_id(key)[:8]}...")
        try:
            rc = place(key, apply=args.apply)
        except Exception as exc:                            # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            rc = 1
        worst = max(worst, 1 if rc == 1 else 0)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
