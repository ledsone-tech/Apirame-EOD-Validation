"""Read back column U, `Assigned Task vs EOD Validation`, per team.

    python 06_QA/read_back_eod_validation_column.py

Read-only. Opens each team's `Three-Source Task Detail`, confirms the
header row still matches the spec exactly, and reports how the one new
column actually came out: row count and the spread of statuses.

It paces itself between teams for the same reason
`automation/run_all_teams_0900.py` does - the Sheets read quota is per
minute per user, and five workbooks read back-to-back is what trips it.
`--pace 0` is available for a single team.

It does not write anything, and it does not start a checkpoint. If the
shared 09:00 task is still running, wait: reading across it both risks a
429 and reports a half-finished picture.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                          # noqa: E402
from collector import team_profile as tp                 # noqa: E402
from collector import three_source_report as tsr         # noqa: E402
from collector import three_source_writer as tsw         # noqa: E402
from collector import eod_task_validation as etv         # noqa: E402

TEAMS = ("team18", "team19", "team20", "team22", "team23")
COLUMN = "Assigned Task vs EOD Validation"


def status_of(cell: str) -> str:
    """The bare status from a `STATUS - reason` cell."""
    text = str(cell or "").strip()
    if not text:
        return "(blank)"
    head = text.split(" - ")[0].strip()
    return head if head in etv.STATUSES or head == tsr.NV else f"?{head}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", action="append", default=None)
    ap.add_argument("--pace", type=float, default=22.0,
                    help="seconds between teams; the quota is per minute")
    ap.add_argument("--work-date", default=None,
                    help="only rows with this Work Date")
    args = ap.parse_args(argv)

    teams = args.team or list(TEAMS)
    client = gc.authorize()
    idx_u = tsr.DETAIL_HEADERS.index(COLUMN)
    idx_wd = tsr.DETAIL_HEADERS.index("Work Date")
    idx_bp = tsr.DETAIL_HEADERS.index("BP Ref")

    print(f"tab     {tsr.DETAIL.title}")
    print(f"column  {idx_u + 1} ({COLUMN})")
    if args.work_date:
        print(f"filter  Work Date = {args.work_date}")
    print()

    rc, totals = 0, collections.Counter()
    for n, team in enumerate(teams):
        if n and args.pace:
            time.sleep(args.pace)
        try:
            sid = json.loads(
                tp.get_profile(team).delivery_file.read_text(
                    encoding="utf-8"))["spreadsheet_id"]
            ws = client.open_by_key(sid).worksheet(tsr.DETAIL.title)
            grid = ws.get_all_values()
            header = grid[0] if grid else []
            ok, why = tsw.validate_headers(header, tsr.DETAIL)
            rows = grid[1:] if len(grid) > 1 else []
            if args.work_date:
                rows = [r for r in rows
                        if len(r) > idx_wd and r[idx_wd] == args.work_date]

            counts = collections.Counter(
                status_of(r[idx_u] if len(r) > idx_u else "") for r in rows)
            totals.update(counts)

            print(f"  {team:8} {len(rows):5} row(s)   "
                  f"header_ok={ok}{'' if ok else '  ' + why[:50]}")
            for status, c in sorted(counts.items(),
                                    key=lambda kv: -kv[1]):
                pct = 100.0 * c / len(rows) if rows else 0.0
                print(f"           {status:16} {c:5}  {pct:5.1f}%")
            if not ok:
                rc = max(rc, 1)
            #: a wholly blank column means the run did not populate it
            if rows and counts.get("(blank)", 0) == len(rows):
                print(f"           NOTE column {idx_u + 1} is blank on "
                      f"every row - no checkpoint has written it yet")
                rc = max(rc, 1)

            #: the four refs the brief asks about, when present
            for r in rows:
                if len(r) > idx_u and r[idx_bp] in (
                        "BP-479516", "BP-710252", "BP-710256", "BP-710257"):
                    print(f"           {r[idx_bp]:12} {str(r[idx_u])[:66]}")

        except Exception as exc:                         # noqa: BLE001
            print(f"  {team:8} ERROR {type(exc).__name__}: "
                  f"{str(exc)[:80]}")
            rc = max(rc, 1)

    print(f"\n  {'ALL':8} {sum(totals.values()):5} row(s)")
    for status, c in sorted(totals.items(), key=lambda kv: -kv[1]):
        print(f"           {status:16} {c:5}")
    print(f"\n{'OK' if rc == 0 else 'PROBLEMS FOUND'} (read-only; nothing "
          f"was written)")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
