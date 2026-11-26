"""Add the one `EOD Summary` tab to the existing Utharsika workbook.

ADD-ONLY. This script creates at most one worksheet and writes at most
one header row. It never deletes a tab, never clears a cell, never
reorders anything, and refuses outright if a tab of that name already
exists - in which case it verifies the header instead, so running it
twice is safe and the second run proves rather than repeats.

Dry run by default. `--live` is required to touch Google, and even then
the script counts every tab and every tab's rows before and after, and
fails loudly if a single pre-existing tab or row count changed.

    python automation/add_eod_summary_tab.py            # inspect only
    python automation/add_eod_summary_tab.py --live     # create it
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import three_source_report as tsr       # noqa: E402

SPEC = tsr.EOD_SUMMARY


def _target() -> str:
    cfg = json.loads((Path.home() / ".eod_secrets" / "team18_three_source.json")
                     .read_text(encoding="utf-8"))
    tid = cfg.get("staging_spreadsheet_id")
    if not tid:
        tid = json.loads((Path.home() / ".eod_secrets"
                          / "team18_delivery.json")
                         .read_text(encoding="utf-8"))["spreadsheet_id"]
    return tid


def _census(sh) -> dict:
    """Every tab's row count, so preservation can be proved and not hoped."""
    return {ws.title: ws.row_count for ws in sh.worksheets()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="actually create the tab (default: inspect only)")
    ap.add_argument("--rewrite-header", action="store_true",
                    help="repair a header that no longer matches the spec. "
                         "Rewrites row 1 ONLY and touches no data row. The "
                         "next run upserts every row by its key, so a "
                         "column set that changed shape is refilled rather "
                         "than left half-meaning the old columns.")
    args = ap.parse_args(argv)

    import google_credentials as gc

    sh = gc.authorize().open_by_key(_target())
    before = _census(sh)
    print(f"tabs before: {len(before)}")

    if SPEC.title in before:
        ws = sh.worksheet(SPEC.title)
        head = ws.get_values(f"A{tsr.R_HEADER}:ZZ{tsr.R_HEADER}")
        head = head[0] if head else []
        want = list(SPEC.headers)
        ok = [h.strip() for h in head][:len(want)] == want
        print(f"{SPEC.title!r} ALREADY EXISTS - verifying, not duplicating")
        print(f"  headers: {len(head)} found, {len(want)} expected -> "
              f"{'PASS' if ok else 'MISMATCH'}")
        if not ok:
            print(f"  expected: {want}")
            print(f"  found   : {head}")
            if not (args.live and args.rewrite_header):
                print("  Re-run with --live --rewrite-header to repair row 1 "
                      "only. No data row is touched.")
                return 1
            rows_before = len([r for r in ws.get_values(f"A{tsr.R_DATA}:A2000")
                               if str(r[0]).strip()])
            ws.update([want], f"A{tsr.R_HEADER}")
            back = ws.get_values(f"A{tsr.R_HEADER}:ZZ{tsr.R_HEADER}")
            back = [h.strip() for h in (back[0] if back else [])]
            if back != want:
                print("  READ-BACK FAILED: row 1 is not what was sent")
                return 1
            rows_after = len([r for r in ws.get_values(f"A{tsr.R_DATA}:A2000")
                              if str(r[0]).strip()])
            print(f"  header rewritten and read back, {len(back)} columns")
            print(f"  data rows {rows_before} -> {rows_after} "
                  f"{'PASS' if rows_before == rows_after else 'CHANGED !!'}")
            return 0 if rows_before == rows_after else 1
        print("SCHEMA READ-BACK PASS")
        return 0

    if not args.live:
        print(f"DRY RUN: would create {SPEC.title!r} with "
              f"{len(SPEC.headers)} headers. Nothing was sent to Google.")
        print(f"  headers: {list(SPEC.headers)}")
        return 0

    ws = sh.add_worksheet(title=SPEC.title, rows=500,
                          cols=max(26, len(SPEC.headers)))
    ws.update([list(SPEC.headers)], f"A{tsr.R_HEADER}")

    back = ws.get_values(f"A{tsr.R_HEADER}:ZZ{tsr.R_HEADER}")
    back = [h.strip() for h in (back[0] if back else [])]
    if back != list(SPEC.headers):
        print("READ-BACK FAILED: the header row is not what was sent")
        print(f"  expected: {list(SPEC.headers)}")
        print(f"  found   : {back}")
        return 1
    print(f"created {SPEC.title!r}, {len(back)} headers written and read back")

    after = _census(sh)
    lost = sorted(set(before) - set(after))
    changed = sorted(t for t in before
                     if t in after and after[t] != before[t])
    print(f"tabs after : {len(after)}  created {len(after) - len(before)}")
    if lost:
        print(f"PRESERVATION FAIL - tabs no longer present: {lost}")
        return 1
    if changed:
        print(f"PRESERVATION FAIL - row counts changed: {changed}")
        return 1
    print(f"PRESERVATION PASS - all {len(before)} pre-existing tabs intact "
          f"at their original row counts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
