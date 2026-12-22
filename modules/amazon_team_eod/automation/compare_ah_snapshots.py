"""Task B: what changed between the 17:50 snapshot and 09:00 the next working day.

Compares the immutable 17:50 snapshot of a work date against the Register and
the mirror as they stand now, and puts every task row in exactly one category:

  UNCHANGED           same status, same evidence, still present
  NEW_AFTER_1750      not in the 17:50 snapshot, in the Register now
  STATUS_CHANGED      same row, different status
  EVIDENCE_CHANGED    same row, different remarks / proof link
  REMOVED_FROM_SOURCE in the 17:50 snapshot, absent from the Register now
  LATE_MIRROR         the Register has it, the mirror does not, and the
                      mirror's load is older than the Register's save
  FILTERED_EXPORT     the task type is dropped by sheetSkipTypes, so neither
                      the Register nor the mirror can ever hold it
  NOT_VERIFIED        the comparison cannot be made, with the reason

A mismatch is not assumed to be an error. Only a difference that survives both
the freshness check and the known export filter is reported as a problem, and
even then it is named for what it is rather than called a failure.

Backdated edits to OLDER dates are detected separately, from the block hashes
in the revision ledger, because a 17:50 snapshot of one date says nothing
about another.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SL = timezone(timedelta(hours=5, minutes=30))
HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "03_Data"
SNAPSHOTS = DATA / "snapshots"

CATEGORIES = ["UNCHANGED", "NEW_AFTER_1750", "STATUS_CHANGED",
              "EVIDENCE_CHANGED", "REMOVED_FROM_SOURCE", "LATE_MIRROR",
              "FILTERED_EXPORT", "NOT_VERIFIED"]


def newest_snapshot(work_date: str) -> Path | None:
    hits = sorted(SNAPSHOTS.glob(f"ah_1750_{work_date}_*.json"))
    return hits[-1] if hits else None


def rows_of(docs: dict, work_date: str) -> dict:
    """{(person, task_id): row} for one work date."""
    out = {}
    for key, doc in docs.items():
        if not key.startswith(work_date + "_"):
            continue
        person = key.partition("_")[2]
        for arr in doc.values():
            if isinstance(arr, list):
                for t in arr:
                    out[(person, t.get("tid", ""))] = {
                        "status": t.get("status", ""),
                        "evidence": (t.get("remarks") or "").strip(),
                        "account": t.get("account", ""),
                        "name": t.get("name", ""),
                        "hours": (t.get("cf") or {}).get("__hours__", ""),
                    }
    return out


def compare(snap: dict, now_cap: dict, work_date: str) -> dict:
    before = rows_of(snap.get("documents", {}), work_date)
    after = rows_of(now_cap.get("documents", {}), work_date)

    pg = now_cap.get("_postgres") or {}
    mirror = {}
    for key, val in (pg.get("by_day") or {}).items():
        d, _, person = key.partition("_")
        if d == work_date:
            mirror[person] = val

    saved = {}
    for key, doc in now_cap.get("documents", {}).items():
        if key.startswith(work_date + "_"):
            saved[key.partition("_")[2]] = doc.get("_last_saved_seen") or ""

    findings = []
    for ident in sorted(set(before) | set(after)):
        person, tid = ident
        b, a = before.get(ident), after.get(ident)

        if b is None:
            cat, why = ("NEW_AFTER_1750",
                        f"absent from the 17:50 snapshot, present now with "
                        f"status '{a['status']}'")
        elif a is None:
            cat, why = ("REMOVED_FROM_SOURCE",
                        f"in the 17:50 snapshot with status '{b['status']}', "
                        f"absent from the Register now. The export rewrites a "
                        f"whole person-day block, so a deleted row leaves no "
                        f"trace behind it")
        elif b["status"] != a["status"]:
            cat, why = ("STATUS_CHANGED",
                        f"'{b['status']}' at 17:50, '{a['status']}' now")
        elif b["evidence"] != a["evidence"]:
            cat, why = ("EVIDENCE_CHANGED",
                        f"remarks / proof link differs from 17:50 "
                        f"({len(b['evidence'])} -> {len(a['evidence'])} chars)")
        else:
            cat, why = "UNCHANGED", "same status, same evidence"

        # The mirror is a second question, asked only of rows that still exist.
        mirror_note = ""
        if a is not None:
            md = mirror.get(person)
            if not pg.get("_available"):
                mirror_note = ("NOT_VERIFIED: the mirror could not be read - "
                               + (pg.get("_reason") or "no reason given"))
            elif md is None or tid not in (md.get("task_ids") or []):
                loaded = (md or {}).get("loaded_at") or pg.get("last_synced_at") or ""
                sv = saved.get(person, "")
                if loaded and sv and loaded[:16] < sv[:16]:
                    mirror_note = (f"LATE_MIRROR: the mirror loaded "
                                   f"{loaded[:16]}, the Register block was "
                                   f"saved {sv[:16]}")
                else:
                    mirror_note = (f"the mirror loaded {loaded[:16] or 'never'} "
                                   f"and still has no row for this task")

        findings.append({"person": person, "task_id": tid, "category": cat,
                         "why": why, "mirror": mirror_note,
                         "status_at_1750": (b or {}).get("status"),
                         "status_now": (a or {}).get("status")})

    # FILTERED_EXPORT is a whole-category statement, not a per-row one: these
    # rows are in neither snapshot, because they never reach the Register.
    skip = now_cap.get("_source", {}).get("excluded_task_types") or []
    if skip:
        findings.append({
            "person": "(all)", "task_id": "(n/a)",
            "category": "FILTERED_EXPORT",
            "why": f"the task types {skip} are dropped at source by "
                   f"settings_app.sheetSkipTypes, so neither the 17:50 "
                   f"snapshot nor the Register nor the mirror can hold them. "
                   f"Measured at 7.4% of task rows on closed dates to "
                   f"2026-12-04. This is partial validation coverage, not an "
                   f"absence of work (B-15).",
            "mirror": "", "status_at_1750": None, "status_now": None})
    return findings


def backdated(ledger: dict, now_cap: dict, work_date: str) -> list[dict]:
    """Edits to dates OTHER than the one being reconciled, by block hash."""
    out = []
    for key, doc in (now_cap.get("documents") or {}).items():
        if key.startswith(work_date + "_") or "_" not in key[10:]:
            continue
        was = (ledger.get("documents") or {}).get(key)
        if was and was.get("update_time") != (doc.get("_block_hash") or ""):
            out.append({"document": key,
                        "hash_was": str(was.get("update_time"))[:12],
                        "hash_now": (doc.get("_block_hash") or "")[:12],
                        "rows_was": was.get("rows"),
                        "why": "a closed work date's block content changed "
                               "since the last run; the Register cannot say "
                               "which row or when (B-20)"})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-date", required=True,
                    help="the date whose 17:50 snapshot to compare against")
    ap.add_argument("--capture", default="",
                    help="a sheetpg capture to use as 'now'; default newest")
    ap.add_argument("--ledger", default="ah_revision_ledger_sheetpg.json")
    a = ap.parse_args()

    snap_path = newest_snapshot(a.work_date)
    if snap_path is None:
        print(f"NOT VERIFIED: no 17:50 snapshot exists for {a.work_date}.")
        print(f"  Looked in {SNAPSHOTS} for ah_1750_{a.work_date}_*.json")
        print("  The comparison needs one. Nothing is assumed about what "
              "changed, and no figure is invented.")
        return 3
    snap = json.loads(snap_path.read_text(encoding="utf-8"))

    caps = sorted(glob.glob(str(DATA / "sheetpg_capture_*.json")))
    cap_path = Path(a.capture) if a.capture else (Path(caps[-1]) if caps else None)
    if cap_path is None:
        print("NOT VERIFIED: no sheet+postgres capture to compare against.")
        return 3
    now_cap = json.loads(cap_path.read_text(encoding="utf-8"))

    ledger_path = DATA / a.ledger
    ledger = (json.loads(ledger_path.read_text(encoding="utf-8"))
              if ledger_path.is_file() else {})

    findings = compare(snap, now_cap, a.work_date)
    older = backdated(ledger, now_cap, a.work_date)

    print(f"17:50 snapshot : snapshots/{snap_path.name}")
    print(f"                 taken {snap['_snapshot']['taken_at']}")
    print(f"now            : {now_cap['_source']['captured_at']}  "
          f"({cap_path.name})")
    print(f"work date      : {a.work_date}")
    print()

    tally = {c: 0 for c in CATEGORIES}
    for f in findings:
        tally[f["category"]] = tally.get(f["category"], 0) + 1
        if f["mirror"].startswith("LATE_MIRROR"):
            tally["LATE_MIRROR"] += 1
        elif f["mirror"].startswith("NOT_VERIFIED"):
            tally["NOT_VERIFIED"] += 1

    for c in CATEGORIES:
        print(f"   {c:20s} {tally[c]:3d}")
    print()
    for f in findings:
        if f["category"] not in ("UNCHANGED",):
            print(f"   {f['category']:19s} {f['person']:9s} {f['task_id']:8s} "
                  f"{f['why'][:62]}")
        if f["mirror"] and not f["mirror"].startswith("the mirror loaded"):
            # Name the row on its own mirror line: a bare arrow under an
            # UNCHANGED row that was not printed reads as belonging to
            # whatever came before it.
            print(f"   {'(mirror)':19s} {f['person']:9s} {f['task_id']:8s} "
                  f"{f['mirror'][:62]}")
    if older:
        print(f"\n   backdated edits to OTHER dates: {len(older)}")
        for o in older:
            print(f"      {o['document']}: {o['hash_was']} -> {o['hash_now']}")
    else:
        print("\n   backdated edits to OTHER dates: none detected by block hash")

    out = DATA / f"ah_1750_vs_0900_{datetime.now(SL):%Y-%m-%dT%H%M}.json"
    out.write_text(json.dumps(
        {"work_date": a.work_date,
         "snapshot": snap_path.name,
         "snapshot_taken_at": snap["_snapshot"]["taken_at"],
         "compared_at": datetime.now(SL).isoformat(timespec="seconds"),
         "now_capture": cap_path.name,
         "tally": tally, "findings": findings,
         "backdated_other_dates": older}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"\nwritten: {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
