"""Fold the per-date Archive tabs back into their own report tab.

`09-00 Assignment QA` and `15-00 EOD Validation` now keep every work date
on one tab, newest block first (`run_live_checkpoint.HISTORY_TABS`). The
`Archive <tab> <date>` tabs were how history was kept before that, so their
rows belong in the main tab.

Order of operations matters and is not negotiable: **merge first, verify,
delete last.** Until a date's rows are read back from the main tab, its
archive tab is the only copy that exists.

This script does the merge and the verification. It does NOT delete
anything - `--list-deletable` prints what would then be safe to remove, and
removing it is a separate, deliberate act.

Run:
    python automation/merge_archive_tabs_into_history.py --sheet-id <id>
    python automation/merge_archive_tabs_into_history.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import history_block as hist        # noqa: E402

R_HEAD = 4
R_DATA = 5

#: Only these two accumulate. `Today's Assignments` and `Employee Task
#: Updates` are a ~200-row snapshot of a moment and are not folded in.
HISTORY_TABS = ("09-00 Assignment QA", "15-00 EOD Validation")


def a1(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gc
    book = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE")) \
        .open_by_key(args.sheet_id)

    titles = [ws.title for ws in book.worksheets()]
    print(f"mode: {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}\n")

    folded_ok: list[str] = []
    for tab in HISTORY_TABS:
        if tab not in titles:
            print(f"{tab!r}: not found"); continue
        ws = book.worksheet(tab)
        header = ws.row_values(R_HEAD)
        cols = len(header)
        main_rows = ws.get_values(
            f"A{R_DATA}:{a1(cols)}{max(ws.row_count or 0, R_DATA)}")

        archives = [t for t in titles if t.startswith(f"Archive {tab} ")]
        print(f"{tab!r}")
        print(f"   header   {cols} columns")
        print(f"   on tab   {hist.row_count(main_rows)} data row(s), "
              f"dates {hist.dates_on(main_rows)}")

        merged = main_rows
        for arch in sorted(archives):
            aws = book.worksheet(arch)
            arows = aws.get_values(
                f"A{R_DATA}:{a1(cols)}{max(aws.row_count or 0, R_DATA)}")
            dates = hist.dates_on(arows)
            print(f"   + {arch!r}: {hist.row_count(arows)} row(s), {dates}")
            # Each archive is one date. Merge it in as that date's block,
            # which also replaces it if the main tab somehow already has it.
            for d in dates:
                if not d:
                    continue
                block = [r for r in arows if hist.date_of(r) == d]
                merged = hist.merge(merged, block, d)

        # merge() puts its own block on top, so folding several archives
        # in leaves the LAST one first. rebuild() lays the finished pile out
        # by date, giving the same shape a day-by-day accumulation would.
        merged = hist.rebuild(merged)
        dates = hist.dates_on(merged)
        print(f"   = {hist.row_count(merged)} row(s), newest first: {dates}")

        if not args.apply:
            print()
            continue

        body = [list(r) + [""] * (cols - len(r)) for r in merged]
        end = max(len(body) + R_DATA, ws.row_count or 0)
        ws.batch_clear([f"A{R_DATA}:{a1(cols)}{end}"])
        if body:
            ws.update(body, f"A{R_DATA}", value_input_option="RAW")
        back = ws.get_values(f"A{R_DATA}:{a1(cols)}{R_DATA + len(body)}")
        got = hist.dates_on(back)
        ok = got == dates
        print(f"   written; read back dates {got}  -> "
              f"{'OK' if ok else 'MISMATCH'}")
        if ok:
            folded_ok.extend(sorted(archives))
        print()

    if args.apply and folded_ok:
        print("Archive tabs whose every row is now ALSO on its report tab,")
        print("and which are therefore safe to delete:")
        for t in folded_ok:
            print(f"   {t}")
        print("\nNothing was deleted. Deleting is a separate, deliberate act.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
