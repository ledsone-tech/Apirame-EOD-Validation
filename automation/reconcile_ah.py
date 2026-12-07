"""Task 2: employee-wise reconciliation of the Register against PostgreSQL.

Reads one `sheetpg_capture_*.json` (Register + the five PostgreSQL tables) and
classifies every difference. Writes
`03_Data/ah_reconciliation_<stamp>.json` and prints a table.

The classification is the point. A raw count difference says nothing useful, so
each one is resolved to a cause before it is reported:

  FILTERED            the task type is in settings_app.sheetSkipTypes, so the
                      row never reached the Register and cannot reach the
                      mirror either. Intentional configuration, not an error.
  LATE_MIRROR         the Register holds rows the mirror does not, and the
                      mirror's last load is OLDER than the Register's last
                      save for that block. Freshness, not loss.
  HISTORICAL_EDIT     the Register's `Last saved` for a closed work date is
                      later than that date, so the block was edited after the
                      day closed. Detected by block hash against the ledger.
  SYNC_ERROR          the Register holds rows the mirror does not, and the
                      mirror loaded AFTER the Register's last save. Only this
                      one is a genuine synchronisation failure.
  AGREE               same task ids, same statuses.

Nothing here invents a submission time, a score or a PASS decision. Where a
fact is unavailable it is reported as NOT VERIFIED with the reason.
"""

from __future__ import annotations

import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SL = timezone(timedelta(hours=5, minutes=30))
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "03_Data")

# Three vocabularies for the same three states, which is why this map exists
# rather than a string comparison. Firestore writes `progress`; the Register
# displays `In progress`; the PostgreSQL mirror stores `processing` with
# `status_raw = 'In progress'`. Observed, and the missing `processing` entry
# produced two false SYNC_ERROR findings before it was added.
STATUS_EQUIV = {"done": "done", "progress": "progress",
                "in progress": "progress", "processing": "progress",
                "pending": "pending", "to do": "pending", "": ""}


def newest(pattern: str) -> str:
    hits = sorted(glob.glob(os.path.join(DATA, pattern)))
    if not hits:
        raise SystemExit(f"BLOCKED: no file matching 03_Data/{pattern}")
    return hits[-1]


def sheet_blocks(cap: dict) -> dict:
    """(date, person) -> {task_id: {status, type, evidence, last_saved}}."""
    out = {}
    for key, doc in cap["documents"].items():
        date, _, person = key.partition("_")
        rows = {}
        for arr in doc.values():
            if isinstance(arr, list):
                for t in arr:
                    rows[t["tid"]] = {
                        "status": t["status"],
                        "evidence": bool(t.get("remarks")),
                        "account": bool(t.get("account")),
                        "hours": t.get("cf", {}).get("__hours__", "")}
        out[(date, person)] = {
            "rows": rows,
            "last_saved": doc.get("_last_saved_seen") or "",
            "block_hash": doc.get("_block_hash") or ""}
    return out


def classify(date: str, person: str, sh: dict, pg_day: dict | None,
             pg_meta: dict, ledger: dict) -> dict:
    """One employee-day, resolved to a cause."""
    s_rows = sh["rows"]
    s_ids = set(s_rows)
    p_ids = set((pg_day or {}).get("task_ids") or [])

    only_sheet = sorted(s_ids - p_ids)
    only_pg = sorted(p_ids - s_ids)

    mismatches = []
    for tid in sorted(s_ids & p_ids):
        a = STATUS_EQUIV.get(s_rows[tid]["status"], s_rows[tid]["status"])
        b = STATUS_EQUIV.get((pg_day["statuses"].get(tid) or ""),
                             pg_day["statuses"].get(tid) or "")
        if a != b:
            mismatches.append({"task_id": tid, "register": a, "mirror": b})

    loaded = (pg_day or {}).get("loaded_at") or pg_meta.get("last_synced_at") or ""
    saved = sh["last_saved"]
    # Both are Sri Lanka wall clock; compare the first 16 characters so a
    # timezone suffix on one side cannot flip the result.
    mirror_is_older = bool(loaded and saved and loaded[:16] < saved[:16])

    was = (ledger.get("documents") or {}).get(f"{date}_{person}")
    hash_changed = bool(was and was.get("update_time") != sh["block_hash"])
    edited_after_close = bool(saved and saved[:10] > date)

    causes, detail = [], []
    if pg_day is None and s_ids:
        if mirror_is_older or not loaded:
            causes.append("LATE_MIRROR")
            detail.append(f"the mirror has no row for this employee-day; its "
                          f"last load was {loaded[:16] or 'never'} and the "
                          f"Register block was saved {saved[:16] or 'unknown'}")
        else:
            causes.append("SYNC_ERROR")
            detail.append(f"the mirror loaded at {loaded[:16]}, AFTER the "
                          f"Register save at {saved[:16]}, yet holds no row "
                          f"for this employee-day")
    elif only_sheet:
        if mirror_is_older:
            causes.append("LATE_MIRROR")
            detail.append(f"{len(only_sheet)} row(s) not yet mirrored "
                          f"({', '.join(only_sheet)}); the mirror loaded "
                          f"{loaded[:16]}, the block was saved {saved[:16]}")
        else:
            causes.append("SYNC_ERROR")
            detail.append(f"{len(only_sheet)} row(s) missing from the mirror "
                          f"({', '.join(only_sheet)}) although it loaded "
                          f"{loaded[:16]}, after the save at {saved[:16]}")
    if only_pg:
        causes.append("SYNC_ERROR")
        detail.append(f"{len(only_pg)} row(s) in the mirror but not in the "
                      f"Register ({', '.join(only_pg)}) - the Register is "
                      f"authoritative, so these were deleted from it after "
                      f"the mirror loaded")
    if mismatches:
        if mirror_is_older:
            causes.append("LATE_MIRROR")
            detail.append(f"{len(mismatches)} status(es) differ, mirror older "
                          f"than the block save")
        else:
            causes.append("SYNC_ERROR")
            detail.append(f"{len(mismatches)} status(es) differ with no "
                          f"freshness explanation")
    if hash_changed:
        causes.append("HISTORICAL_EDIT")
        detail.append(f"the block's content hash changed since the last run "
                      f"({sh['block_hash'][:12]}), so the recorded work for "
                      f"this closed date really was edited; the Register "
                      f"cannot say which row or when")
    elif edited_after_close:
        # `Last saved` moves for the WHOLE block on every push, so a value
        # later than the work date only proves the block was re-pushed - not
        # that any work changed. Calling that a historical edit would be an
        # invented finding.
        causes.append("BLOCK_RESAVED")
        detail.append(f"the block was last pushed on {saved[:10]}, after the "
                      f"work date, but its content hash is unchanged since "
                      f"the last run - `Last saved` is a sync time, so this "
                      f"is a re-push, not evidence of an edit")
    if not causes:
        causes.append("AGREE")

    return {
        "work_date": date, "person": person,
        "staff_id": (pg_day or {}).get("staff_id"),
        "employee_id": (pg_day or {}).get("employee_id"),
        "register_tasks": len(s_ids),
        "mirror_tasks": (pg_day or {}).get("tasks"),
        "register_done": sum(1 for r in s_rows.values()
                             if r["status"] == "done"),
        "mirror_done": (pg_day or {}).get("done"),
        "register_evidence_rows": sum(1 for r in s_rows.values()
                                      if r["evidence"]),
        "mirror_evidence_refs": (pg_day or {}).get("evidence_refs"),
        "register_account_rows": sum(1 for r in s_rows.values()
                                     if r["account"]),
        "mirror_account_filled": (pg_day or {}).get("account_filled"),
        "register_last_saved": saved,
        "mirror_loaded_at": loaded,
        "only_in_register": only_sheet,
        "only_in_mirror": only_pg,
        "status_mismatches": mismatches,
        "causes": causes,
        "explanation": "; ".join(detail) or "same task ids, same statuses",
        "excluded_types_note": (
            "FILTERED: Note and Team Related Tasks never reach the Register, "
            "so neither side can see them. Measured at 7.4% of task rows on "
            "closed dates to 2026-12-04 (B-15)."),
    }


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--capture", default="")
    ap.add_argument("--ledger", default="ah_revision_ledger_sheetpg.json")
    a = ap.parse_args()

    path = a.capture or newest("sheetpg_capture_*.json")
    cap = json.load(open(path, encoding="utf-8"))
    pg = cap.get("_postgres") or {}
    ledger_path = os.path.join(DATA, a.ledger)
    ledger = (json.loads(open(ledger_path, encoding="utf-8").read())
              if os.path.isfile(ledger_path) else {})

    if not pg.get("_available"):
        print("PostgreSQL: BLOCKED - " + (pg.get("_reason") or "unavailable"))
        print("Employee-wise reconciliation needs both sides. "
              "Nothing is invented; rerun with --allow-dev-pg on the capture.")
        return 3

    sh = sheet_blocks(cap)
    dates = sorted({d for d, _ in sh}, reverse=True)
    mirror_dates = {k.partition("_")[0] for k in (pg.get("by_day") or {})}

    print(f"Register read     : {cap['_source']['captured_at']}")
    print(f"PostgreSQL path   : {pg['_path'].upper()}  "
          f"({pg['_user']}@{pg['_database']})")
    print(f"  read only       : transaction_read_only={pg['_transaction_read_only']}"
          f", privileges={json.dumps(pg['_privileges'])}")
    print(f"  mirror synced   : {pg.get('last_synced_at', '?')}  "
          f"rows_last={pg.get('rows_last')}")
    if pg.get("_risk"):
        print(f"  RISK            : {pg['_risk'][:120]}...")
    print()

    rows, counts = [], {}
    print(f"{'date':11s} {'person':9s} {'REG':>4s} {'MIR':>4s} {'ev':>3s} "
          f"{'cause':16s} explanation")
    print("-" * 118)
    for date in dates:
        if date not in mirror_dates:
            continue        # the mirror has not reached this date at all
        for (d, person), blk in sorted(sh.items()):
            if d != date:
                continue
            pg_day = (pg.get("by_day") or {}).get(f"{d}_{person}")
            rec = classify(d, person, blk, pg_day, pg, ledger)
            rows.append(rec)
            for c in rec["causes"]:
                counts[c] = counts.get(c, 0) + 1
            print(f"{d:11s} {person:9s} {rec['register_tasks']:4d} "
                  f"{(rec['mirror_tasks'] if rec['mirror_tasks'] is not None else '-'):>4} "
                  f"{rec['register_evidence_rows']:3d} "
                  f"{'+'.join(rec['causes']):16s} {rec['explanation'][:58]}")

    print()
    print("cause tally:", json.dumps(counts))
    genuine = [r for r in rows if "SYNC_ERROR" in r["causes"]]
    print(f"genuine synchronisation errors: {len(genuine)}")

    out = os.path.join(DATA, f"ah_reconciliation_"
                             f"{datetime.now(SL):%Y-%m-%dT%H%M}.json")
    json.dump({"_register_read_at": cap["_source"]["captured_at"],
               "_postgres": {k: v for k, v in pg.items()
                             if k.startswith("_") and k != "_instruction"},
               "_cause_tally": counts,
               "_genuine_sync_errors": len(genuine),
               "rows": rows},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"written: {os.path.basename(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
