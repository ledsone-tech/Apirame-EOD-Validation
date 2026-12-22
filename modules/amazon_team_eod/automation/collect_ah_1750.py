"""Task A: the 17:50 Amazon collection, Monday to Friday, Asia/Colombo.

Collects the CURRENT work date from every source that actually exists, writes
an immutable timestamped snapshot, and refreshes the validation workbook.

    Register (authoritative for EOD content)
  + registry.team_eod and friends (the mirror, read-only)
  + staging_ai.person_board_post (assigned tasks for the five AH staff)
  -> 03_Data/snapshots/ah_1750_<work_date>_<stamp>.json   (made read-only)
  -> the three workbook tabs

Why the snapshot is immutable: the 09:00 run compares against it to find what
changed after 17:50. If this file could be rewritten, that comparison would be
meaningless. It is written once, set read-only, and never deleted - a second
run on the same date writes a NEW file beside it, so the history is complete.

Two things this does NOT do, deliberately:

  * It does not mark anybody's work quality PASS. A Dashboard status of `Done`
    is the employee's own report that they finished, not a verification that
    the work was correct, and no management-approved AH PASS rule exists
    (B-09). Every quality cell stays NOT VERIFIED with that reason.
  * It does not invent assignments. The EOD review website records what an
    employee says they did; the assignment source is the central board.

Exit codes:  0 ok  |  2 bad usage  |  4 OPERATIONAL gate shut  |
             5 TARGET gate shut  |  6 the refresh failed
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_ah_0900 as base                                   # noqa: E402
import ah_sheets                                             # noqa: E402
import sheet_pg_source as src                                # noqa: E402

REGISTER = ah_sheets.register_id()
SNAPSHOTS = base.DATA / "snapshots"


def working_day(stamp: datetime) -> str | None:
    """Today, if today is a working day. Monday-Friday, Asia/Colombo.

    No holiday calendar is invented here: none is published for this team, so
    a public holiday is a normal working day as far as this code knows, and
    the run simply finds no EOD rows.
    """
    return None if stamp.weekday() >= 5 else stamp.strftime("%Y-%m-%d")


def write_immutable(payload: dict, path: Path) -> Path:
    """Write once, then drop the write bit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        # Never overwrite a snapshot - that is the one thing it must not do.
        n = 2
        while path.with_name(f"{path.stem}_r{n}{path.suffix}").exists():
            n += 1
        path = path.with_name(f"{path.stem}_r{n}{path.suffix}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return path


def collect(work_date: str, allow_dev: bool) -> dict:
    cap = src.capture(REGISTER, [work_date], allow_dev)
    # Write the capture to disk as well as the snapshot. The tab builder and
    # the publisher both read the NEWEST capture file, so without this the
    # 17:50 run would collect fresh data and then build the tabs from
    # whatever capture happened to be lying there - which is exactly what it
    # did until this was found: the queue tab stayed empty because the stale
    # capture had no board data in it.
    cap_path = base.DATA / f"sheetpg_capture_{datetime.now(base.SL):%Y-%m-%dT%H%M}.json"
    cap_path.write_text(json.dumps(cap, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    board = src.read_board_tasks(work_date, allow_dev)
    pg = cap["_postgres"]

    docs = {k: v for k, v in cap["documents"].items()
            if k.startswith(work_date + "_")}
    rows = sum(len(v) for d in docs.values()
               for v in d.values() if isinstance(v, list))

    return {
        "_snapshot": {
            "checkpoint": "EOD_1750",
            "work_date": work_date,
            "taken_at": datetime.now(base.SL).isoformat(timespec="seconds"),
            "timezone": "Asia/Colombo",
            "immutable": True,
            "_what_it_is_for": "the 09:00 next-working-day run compares "
                               "against this to find what changed after 17:50",
        },
        "_sources": {
            "capture_file": cap_path.name,
            "register": {"read_at": cap["_source"]["captured_at"],
                         "person_days_for_this_date": len(docs),
                         "task_rows_for_this_date": rows,
                         "excluded_task_types":
                             cap["_source"]["excluded_task_types"]},
            "postgres": {"available": pg["_available"],
                         "path": pg.get("_path"),
                         "read_only": pg.get("_transaction_read_only"),
                         "last_synced_at": pg.get("last_synced_at"),
                         "reason": pg.get("_reason", "")},
            "board": {"available": board["_available"],
                      "assigned_task_counts": board.get("_counts", {}),
                      "producers": board.get("producers", {}),
                      "reason": board.get("_reason", "")},
        },
        "_quality": {
            "employee_work_quality": "NOT VERIFIED",
            "_why": "A Dashboard status of 'Done' is the employee's own "
                    "report that they finished, not a verification that the "
                    "work was correct. No management-approved AH PASS/FAIL "
                    "rule exists (B-09), so no PASS is recorded here.",
        },
        "documents": docs,
        "postgres": {k: v for k, v in pg.items() if k != "_instruction"},
        "board": board,
        "directory": board.get("directory", []),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-date", default="")
    ap.add_argument("--workbook", default=ah_sheets.workbook_id(),
                    help="the workbook to refresh; defaults to "
                         "workbook_id in config/ah_sheets.json, which "
                         "is git-ignored because it holds a real id")
    ap.add_argument("--refresh", action="store_true",
                    help="refresh the workbook after collecting")
    ap.add_argument("--allow-dev-pg", action="store_true",
                    help="integration testing only; never in a scheduled run")
    a = ap.parse_args()

    stamp = datetime.now(base.SL)
    cfg = base.load_config()
    work_date = a.work_date or working_day(stamp)

    print(f"AH 17:50 collection   {stamp.isoformat(timespec='seconds')}")
    if work_date is None:
        print(f"  work date   : none - {stamp:%A} is not a working day "
              f"(Mon-Fri). Nothing collected, nothing written.")
        return 0
    print(f"  work date   : {work_date}  (today)")

    ok_op, why_op = base.operational_gate(cfg)
    print(f"  OPERATIONAL : {'open - ' + why_op if ok_op else 'SHUT - ' + why_op}")
    if not ok_op and a.refresh:
        print()
        print(f"REFUSED: {why_op}")
        return 4

    payload = collect(work_date, a.allow_dev_pg)
    s = payload["_sources"]
    print(f"  register    : {s['register']['person_days_for_this_date']} "
          f"person-day(s), {s['register']['task_rows_for_this_date']} task row(s)")
    print(f"  postgres    : "
          f"{'live on the ' + str(s['postgres']['path']).upper() + ' path, read_only=' + str(s['postgres']['read_only']) if s['postgres']['available'] else 'NOT VERIFIED - ' + s['postgres']['reason']}")
    if s["board"]["available"]:
        print(f"  board tasks : {sum(s['board']['assigned_task_counts'].values())} "
              f"open/due for the roster  {s['board']['assigned_task_counts']}")
        print(f"  producers   : {s['board']['producers']}")
    else:
        print(f"  board tasks : NOT VERIFIED - {s['board']['reason']}")
    print(f"  quality     : {payload['_quality']['employee_work_quality']} "
          f"- no approved AH PASS rule (B-09)")

    print(f"  capture     : {payload['_sources']['capture_file']}")
    out = write_immutable(payload, SNAPSHOTS /
                          f"ah_1750_{work_date}_{stamp:%Y-%m-%dT%H%M}.json")
    writable = os.access(out, os.W_OK)
    print(f"  snapshot    : snapshots/{out.name}")
    print(f"                immutable: write permission removed "
          f"(os.access W_OK = {writable})")

    if not a.refresh:
        print()
        print("COLLECTION complete. The workbook was not refreshed "
              "(--refresh not given). Nothing was written to Google, to "
              "Firestore, to any database or to any employee's sheet.")
        return 0

    if not a.workbook:
        print("\nREFUSED: --refresh needs --workbook.")
        return 2

    try:
        ok_t, why_t = base.target_gate(base.sheets_session(), a.workbook,
                                       cfg["workbook"]["expected_tabs"])
    except Exception as exc:                                  # noqa: BLE001
        print(f"  TARGET gate : could not be checked - {exc}")
        return 5
    print(f"  TARGET gate : {'open - ' + why_t if ok_t else 'SHUT - ' + why_t}")
    if not ok_t:
        return 5

    import build_ah_workbook_firestore as builder
    tab1, tab3, note, captured, meta = builder.build(
        work_date, None, "sheet+postgres")
    builder.write_out(tab1, tab3, note, work_date, captured, meta)
    print(f"  TAB 01      : {len(tab1)} rows")
    print(f"  TAB 03      : {len(tab3)} rows")

    cmd = [sys.executable, str(HERE / "publish_ah_workbook.py"),
           "--source", "sheet+postgres", "--refresh", a.workbook]
    proc = subprocess.run(cmd, cwd=str(HERE.parent), text=True,
                          capture_output=True, timeout=600)
    print(proc.stdout.strip()[-1200:] or "(no output)")
    if proc.returncode != 0:
        print(f"  refresh     : FAILED rc={proc.returncode}")
        print(proc.stderr.strip()[-800:])
        return 6
    print("  refresh     : done - TAB 01, TAB 03 and 04 ASSIGNMENT "
          "MIRROR rewritten, values only. The lead's TAB 02 entry rows "
          "3-52 were NOT touched.")

    # TAB 02's read-only zone: what each member's My Work sheet holds today.
    # A SEPARATE script, not a tab in the refresh above, because it may only
    # write row 53 and below - its own `reserved()` raises on anything
    # higher, so the lead's entry rows cannot be reached from here even by
    # mistake. A failure here is reported but does not fail the collection:
    # the snapshot and the three data tabs are the checkpoint's real output,
    # and a stale report block is better than a run that looks failed.
    blk = subprocess.run(
        [sys.executable, str(HERE / "ah_queue_mywork_block.py"),
         "--apply", "--workbook", a.workbook, "--date", work_date],
        cwd=str(HERE.parent), text=True, capture_output=True, timeout=600)
    tail = (blk.stdout or "").strip().splitlines()
    print("  my work     : " + (tail[-1] if tail else "(no output)"))
    if blk.returncode != 0:
        print(f"  my work     : FAILED rc={blk.returncode} - the read-only "
              f"block on TAB 02 may be stale. The rest of this run stands.")
        print((blk.stderr or "").strip()[-500:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
