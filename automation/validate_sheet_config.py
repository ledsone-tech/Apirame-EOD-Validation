"""Check config/sheets.json before anything tries to open a workbook.

    python automation/validate_sheet_config.py

Reports every group's status and exits non-zero when one is misconfigured,
so a wrong id is a clear message here rather than an opaque Google 404 at
the moment somebody is relying on the page.

It prints no spreadsheet id. An id is an address; this answers whether the
configuration is sound, which is the question being asked.

Exit codes follow CONTRACT.md section 5.1:
    0  every configured group is usable
    2  a value is wrong (invalid or duplicated) - an approval/setup error
    3  nothing is wrong but groups remain unconfigured: work is owed
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "04_Build"))

from department_eod import sheet_registry as reg  # noqa: E402

LABEL = {
    reg.CONFIGURED: "ok",
    reg.NOT_CONFIGURED: "not configured",
    reg.INVALID: "INVALID",
    reg.DUPLICATE: "DUPLICATE",
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true",
                    help="print only problems")
    args = ap.parse_args(argv)

    entries = reg.load()
    summary = reg.summary()

    broken = [e for e in entries.values()
              if e.status in (reg.INVALID, reg.DUPLICATE)]
    waiting = [e for e in entries.values()
               if e.status == reg.NOT_CONFIGURED]

    if not args.quiet:
        print(f"{'group':<10}{'status':<16}note")
        print("-" * 76)
        for key in reg.GROUP_KEYS:
            entry = entries[key]
            note = entry.reason
            if entry.status == reg.CONFIGURED and entry.origin == reg.FROM_CODE:
                note = "pinned in code, not in config/sheets.json"
            elif entry.status == reg.CONFIGURED:
                note = f"from config/sheets.json, worksheet " \
                       f"{entry.worksheet or '(default)'}"
            print(f"{key:<10}{LABEL[entry.status]:<16}{note[:60]}")
        print()
        print(f"{summary['configured']} of {summary['groups']} groups have a "
              f"workbook ({summary['from_code']} pinned in code).")

    for entry in broken:
        print(f"PROBLEM  {entry.key}: {entry.reason}", file=sys.stderr)

    if broken:
        return 2
    if waiting:
        if not args.quiet:
            print(f"{len(waiting)} group(s) still have no workbook. Nothing "
                  f"is wrong with the configuration that exists; ids are "
                  f"owed by whoever owns those documents.")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
