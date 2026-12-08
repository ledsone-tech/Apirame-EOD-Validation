"""Refresh the PH / Utharsika dashboard's cached reading of the approved Sheet.

    python automation/refresh_ph_eod_cache.py                 # refresh now
    python automation/refresh_ph_eod_cache.py --status        # what is cached, no Google call
    python automation/refresh_ph_eod_cache.py --date 2026-12-04   # also that day's archive pair
    python automation/refresh_ph_eod_cache.py --check          # refresh only if the cache is stale

`apps/department_eod/ph_sheet.py` serves the dashboard from a cache so that a
page view is not five Sheets API calls. This is the job that fills it ahead of
the viewers. Run it after the 09:00 and 17:15 writes and the first person to
open the page gets a fresh reading without paying for it.

Read-only, and the same three ways over as the reader itself: only
`get_all_values()` is called, the tab names are a closed allow-list, and
`assert_no_write` refuses a write by name. Nothing is written back to Google.

**A failed refresh leaves the cache alone.** `ph_sheet.save_cache` refuses a
reading that is not usable, so a 429, an expired token or a renamed tab cannot
replace a good reading with an empty one - the dashboard keeps showing the last
verified reading and says that it is stale. That is the same rule as
`collector.source_gate`, for the same reason: an empty table and a failed read
look identical to a reader, and only one of them is a fact about the team.

Exit codes
    0  the cache now holds a fresh reading
    1  the refresh failed; any previous reading is untouched
    2  setup error (no credential configured, or the module is not importable)

Prints no credential, no row and no staff name - only tab names and counts.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

# The module ships inside the Django app; in this repository it lives under
# 04_Build. Either layout is importable, so the job runs from a checkout of
# this repo or from the deployed host.
for candidate in (REPO / "04_Build", REPO / "apps"):
    if candidate.is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

try:
    from department_eod import ph_sheet
except ImportError:                                  # pragma: no cover
    try:
        from apps.department_eod import ph_sheet     # type: ignore
    except ImportError as exc:
        print(f"SETUP: department_eod is not importable: {exc}")
        raise SystemExit(2) from exc


def _age(seconds) -> str:
    if seconds is None:
        return "unknown age"
    seconds = int(seconds)
    if seconds < 90:
        return f"{seconds}s ago"
    if seconds < 5400:
        return f"{seconds // 60} min ago"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m ago"


def status() -> int:
    """What is cached, without calling Google."""
    have = ph_sheet.load_cache()
    print(f"cache file : {ph_sheet.cache_file()}")
    print(f"ttl        : {ph_sheet.ttl_seconds()}s")
    if not have.ok:
        print(f"state      : EMPTY ({have.error})")
        return 1
    print(f"state      : holds {len(have.tabs)} tab(s), read {_age(have.age_seconds)}")
    for name in sorted(have.tabs):
        print(f"             {name}: {len(have.tabs[name])} rows")
    return 0


def refresh(work_date: str | None, *, only_if_stale: bool = False) -> int:
    have = ph_sheet.load_cache()

    if only_if_stale and have.ok and have.read_at is not None:
        if time.time() - have.read_at < ph_sheet.ttl_seconds():
            print(f"FRESH: cache read {_age(have.age_seconds)}; nothing to do")
            return 0

    tabs = ph_sheet.TABS
    if work_date:
        tabs = tabs + ph_sheet.archive_tabs_for(work_date)

    reading = ph_sheet.read_live(tabs=tabs)

    if not reading.ok:
        # Deliberately not a traceback, and deliberately not a cache write.
        print(f"FAILED: {reading.error}")
        if have.ok:
            print(f"        the cached reading from {_age(have.age_seconds)} "
                  f"is untouched and the dashboard will keep showing it, "
                  f"marked stale")
        else:
            print("        no previous reading exists, so the dashboard will "
                  "show the reason instead of figures")
        return 1

    # Keep any archive tabs already cached: a refresh asks for the live tabs
    # only, and dropping them would empty the task detail for past dates.
    reading = ph_sheet.carry_archives(reading, have)

    if not ph_sheet.save_cache(reading):
        print("FAILED: the reading was good but the cache could not be "
              f"written to {ph_sheet.cache_file()}")
        return 1

    print(f"OK: cached {len(reading.tabs)} tab(s) from {reading.title!r}")
    for name in sorted(reading.tabs):
        print(f"    {name}: {len(reading.tabs[name])} rows")
    if reading.error:
        # A partial read: some tab asked for was absent. Worth saying, not
        # worth failing - an archive tab for a date never archived is normal.
        print(f"    note: {reading.error}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--status", action="store_true",
                    help="show what is cached; makes no Google call")
    ap.add_argument("--date",
                    help="also cache the Archive tab pair for this work date "
                         "(YYYY-MM-DD), so a past day keeps its task detail")
    ap.add_argument("--check", action="store_true",
                    help="refresh only if the cached reading is past its TTL")
    args = ap.parse_args(argv)

    if args.status:
        return status()
    return refresh(args.date, only_if_stale=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
