"""The sheet+postgres 09:00 phase, end to end. Dry run unless --live.

    capture -> revision detection -> build the tabs -> refresh the workbook

It reuses the pieces that already exist rather than restating them:
`sheet_pg_source` for the read, `run_ah_0900` for the gates, the ledger, the
audit trail and the working-day calendar, `build_ah_workbook_firestore` for the
tabs, `publish_ah_workbook` for the refresh. This file is only the order.

Exit codes:  0 ok  |  2 bad usage  |  4 OPERATIONAL gate shut  |
             5 TARGET gate shut  |  6 the refresh itself failed

A dry run reads the Register and PostgreSQL and writes only local files: the
capture, the two CSVs, the workbook, the ledger and the audit trail. It never
touches Google, Firestore, any database or any employee's sheet.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_ah_0900 as base                                   # noqa: E402
import ah_sheets                                             # noqa: E402
import sheet_pg_source as src                                # noqa: E402

REGISTER = ah_sheets.register_id()
LEDGER = base.DATA / "ah_revision_ledger_sheetpg.json"
AUDIT = base.DATA / "ah_revision_audit_sheetpg.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-date", default="")
    ap.add_argument("--live", action="store_true",
                    help="refresh the real workbook. Refused unless both the "
                         "OPERATIONAL and TARGET gates are open.")
    ap.add_argument("--workbook", default=ah_sheets.workbook_id(),
                    help="the workbook id to refresh or to gate-check; "
                         "defaults to workbook_id in the git-ignored "
                         "config/ah_sheets.json")
    ap.add_argument("--allow-dev-pg", action="store_true",
                    help="use the development read-only PostgreSQL path for "
                         "integration testing while the rotation is "
                         "outstanding. Never opens the production path and "
                         "never enables the scheduler.")
    ap.add_argument("--refresh-now", action="store_true",
                    help="refresh the workbook once, manually, on the "
                         "operator's instruction. Needs the TARGET gate open; "
                         "it does NOT need the scheduler approvals, because "
                         "it installs nothing and runs once.")
    a = ap.parse_args()

    stamp = datetime.now(base.SL)
    cfg = base.load_config()
    work_date = a.work_date or base.previous_working_day(stamp)
    tabs = cfg["workbook"]["expected_tabs"]

    print(f"AH 09:00 refresh - sheet+postgres   "
          f"{stamp.isoformat(timespec='seconds')}")
    if a.live:
        print("  mode        : LIVE (scheduled)")
    elif a.refresh_now:
        print("  mode        : LIVE (manual one-off refresh)")
    else:
        print("  mode        : DRY RUN")
    print(f"  work date   : {work_date}  (previous working day)")

    # ---- OPERATIONAL gate
    ok_op, why_op = base.operational_gate(cfg)
    print(f"  OPERATIONAL : {'open - ' + why_op if ok_op else 'SHUT - ' + why_op}")
    if not ok_op and a.live:
        print()
        print(f"REFUSED: {why_op}")
        return 4

    # ---- capture (read-only)
    cap = src.capture(REGISTER, [work_date], a.allow_dev_pg)
    docs = cap["documents"]
    pg = cap["_postgres"]
    out_cap = base.DATA / f"sheetpg_capture_{stamp:%Y-%m-%dT%H%M}.json"
    out_cap.write_text(json.dumps(cap, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    rows = sum(len(v) for d in docs.values()
               for v in d.values() if isinstance(v, list))
    print(f"  captured    : {len(docs)} person-days, {rows} task rows "
          f"-> {out_cap.name}")
    if pg["_available"]:
        print(f"  PG reading  : live on the {pg['_path'].upper()} path "
              f"({pg['_user']}@{pg['_database']}, "
              f"transaction_read_only={pg['_transaction_read_only']})")
        if pg.get("_risk"):
            print(f"  RISK        : {pg['_risk']}")
    else:
        print(f"  PG reading  : NOT VERIFIED - {pg['_reason']}")

    # ---- revision detection by block hash (requirement 10)
    ledger = {}
    if LEDGER.is_file():
        ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    revisions = base.detect_revisions(docs, ledger)
    kinds = {r["change"] for r in revisions}
    print(f"  revisions   : {len(revisions)} ({', '.join(sorted(kinds)) or 'none'})")
    for r in revisions[:8]:
        if r["change"] == "REVISED":
            print(f"      REVISED {r['document']}: rows "
                  f"{r.get('rows_was')} -> {r.get('rows_now')}, token "
                  f"{r.get('token_kind')}, backdated={r.get('backdated')}")
    if len(revisions) > 8:
        print(f"      ... and {len(revisions) - 8} more (all in the audit file)")

    # ---- preserve the history (requirement 11)
    with AUDIT.open("a", encoding="utf-8") as fh:
        for r in revisions:
            fh.write(json.dumps({"observed_at": stamp.isoformat(
                timespec="seconds"), **r}, ensure_ascii=False) + "\n")
    base.save_ledger(docs, LEDGER)
    print(f"  history     : {AUDIT.name} appended, {LEDGER.name} rewritten "
          f"(snapshots are never deleted)")

    # ---- compare against the 17:50 snapshot of this work date (Task B)
    #
    # This is the whole reason the 17:50 run writes an immutable file: without
    # it, "what changed overnight" is unanswerable and would have to be
    # guessed. When no snapshot exists the comparison reports NOT VERIFIED
    # rather than assuming nothing changed.
    import compare_ah_snapshots as cmpsnap
    snap_path = cmpsnap.newest_snapshot(work_date)
    if snap_path is None:
        print(f"  vs 17:50    : NOT VERIFIED - no 17:50 snapshot for "
              f"{work_date}. Changes after 17:50 cannot be identified; "
              f"nothing is assumed.")
    else:
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        findings = cmpsnap.compare(snap, cap, work_date)
        tally = {c: 0 for c in cmpsnap.CATEGORIES}
        for f in findings:
            tally[f["category"]] = tally.get(f["category"], 0) + 1
            if f["mirror"].startswith("LATE_MIRROR"):
                tally["LATE_MIRROR"] += 1
            elif f["mirror"].startswith("NOT_VERIFIED"):
                tally["NOT_VERIFIED"] += 1
        print(f"  vs 17:50    : snapshots/{snap_path.name}")
        print("                " + "  ".join(
            f"{c}={tally[c]}" for c in cmpsnap.CATEGORIES if tally[c]))
        out_cmp = base.DATA / f"ah_1750_vs_0900_{stamp:%Y-%m-%dT%H%M}.json"
        out_cmp.write_text(json.dumps(
            {"work_date": work_date, "snapshot": snap_path.name,
             "snapshot_taken_at": snap["_snapshot"]["taken_at"],
             "compared_at": stamp.isoformat(timespec="seconds"),
             "tally": tally, "findings": findings}, ensure_ascii=False,
            indent=1), encoding="utf-8")
        print(f"                comparison saved: {out_cmp.name}")

    # ---- build the tabs
    import build_ah_workbook_firestore as builder
    tab1, tab3, note, captured, meta = builder.build(
        work_date, None, "sheet+postgres")
    out = builder.write_out(tab1, tab3, note, work_date, captured, meta)
    print(f"  TAB 01      : {len(tab1)} rows")
    print(f"  TAB 03      : {len(tab3)} rows")
    print(f"  workbook    : {Path(out).name}")

    # ---- TARGET gate
    if not a.workbook:
        print("  TARGET gate : not checked - no --workbook given")
        print()
        print("DRY RUN complete. Nothing was written to Google, to Firestore, "
              "to any database or to any employee's sheet.")
        return 0

    try:
        session = base.sheets_session()
        ok_t, why_t = base.target_gate(session, a.workbook, tabs)
    except Exception as exc:                                  # noqa: BLE001
        print(f"  TARGET gate : could not be checked - {exc}")
        return 5
    print(f"  TARGET gate : {'open - ' + why_t if ok_t else 'SHUT - ' + why_t}")
    if not ok_t:
        return 5
    if not (a.live or a.refresh_now):
        print()
        print("DRY RUN complete. All gates reported; the workbook was NOT "
              "refreshed. A dry run is not a deployment.")
        return 0

    # ---- the refresh itself (values only, formatting untouched)
    #
    # publish_ah_workbook is a CLI, and --refresh is its real interface: it
    # rewrites only the three tab ranges and refuses a target whose tab titles
    # are not the three expected ones. Calling it as a subprocess keeps that
    # single refusal path rather than duplicating it here.
    import subprocess
    # --source is required: the two modes write differently named CSVs, and
    # publishing the firestore set here would silently change what the
    # workbook means. --work-date is NOT a publisher argument - passing it
    # made the whole phase exit 6 in the supervised test.
    cmd = [sys.executable, str(HERE / "publish_ah_workbook.py"),
           "--source", "sheet+postgres", "--refresh", a.workbook]
    print(f"  refresh     : {' '.join(cmd[1:])}")
    proc = subprocess.run(cmd, cwd=str(HERE.parent), text=True,
                          capture_output=True, timeout=600)
    print(proc.stdout.strip()[-2000:] or "(no output)")
    if proc.returncode != 0:
        print(f"  refresh     : FAILED rc={proc.returncode}")
        print(proc.stderr.strip()[-1200:])
        return 6
    print("  refresh     : done - three tab ranges rewritten, values only")

    # TAB 02's read-only zone. THIS is the module the 09:00 scheduled action
    # actually runs - action 2 of Team18_Daily_0900_Validation is
    # run_ah_sheetpg_hidden.vbs, not run_ah_0900.py, whose sheet+postgres
    # mode returns before its own refresh and delegates here. A hook placed
    # only there would never have run in the morning, and the block would
    # have quietly shown the previous evening's tasks every day.
    blk = subprocess.run(
        [sys.executable, str(HERE / "ah_queue_mywork_block.py"),
         "--apply", "--workbook", a.workbook], capture_output=True,
        text=True, cwd=str(HERE.parent), timeout=600)
    _tail = (blk.stdout or "").strip().splitlines()
    print("  my work     : " + (_tail[-1] if _tail else "(no output)"))
    if blk.returncode:
        print(f"  my work     : FAILED rc={blk.returncode} - TAB 02's "
              f"read-only zone may be stale; the refresh above stands.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
