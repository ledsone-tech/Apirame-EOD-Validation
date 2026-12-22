"""Phase 3: Firestore vs the Google EOD Register vs PostgreSQL, per person-day.

Read-only. Consumes three local evidence files and writes one comparison:

    03_Data/three_source_comparison_<stamp>.json   and a printed table

A difference is NOT reported as a synchronisation failure until the snapshot
freshness and the known, intentional export filter have been accounted for.
Each row therefore carries a `verdict` that names the cause.
"""

from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "03_Data")
SL = timezone(timedelta(hours=5, minutes=30))


def newest(pattern):
    hits = sorted(glob.glob(os.path.join(DATA, pattern)))
    if not hits:
        raise SystemExit(f"BLOCKED: no file matching 03_Data/{pattern}")
    return hits[-1]


def load():
    cap = json.load(open(newest("firestore_capture_*.json"), encoding="utf-8"))
    snap = json.load(open(newest("ah_register_snapshot_*.json"),
                          encoding="utf-8"))
    pg = json.load(open(newest("pg_evidence_*.json"), encoding="utf-8"))
    return cap, snap, pg


def type_labels(docs):
    st = docs.get("settings_task_types", {})
    lbl = {"health": "Account Health Related", "mail": "Mail Related",
           "listing": "Listing Fine Tuning", "notes": "Note"}
    for k, val in (st.get("base") or {}).items():
        lbl[k] = val.get("name", lbl.get(k, k))
    for t in st.get("types", []):
        lbl["c_" + t["id"]] = t.get("name", "?")
    return lbl


def firestore_rows(docs, lbl):
    """(date, person) -> {task_id: {status, type}} plus the doc's server stamp."""
    out, stamps, leave = {}, {}, {}
    for key, doc in docs.items():
        if not (len(key) > 11 and key[:4].isdigit() and key[4] == "-"):
            continue
        date, _, person = key.partition("_")
        stamps[(date, person)] = doc.get("_updateTime") or ""
        if doc.get("leave"):
            leave[(date, person)] = doc.get("leaveType") or "unspecified"
        bucket = out.setdefault((date, person), {})
        for cat, arr in doc.items():
            if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                for t in arr:
                    bucket[t.get("tid", "")] = {
                        "status": t.get("status", ""),
                        "type": lbl.get(cat, cat),
                        "imgs": len(t.get("imgs") or []),
                        "sid": t.get("id", "")}
    return out, stamps, leave


def sheet_rows(snap):
    vals = snap["values"]["Amazon Team"]
    hdr = vals[0]
    out = {}
    for r in vals[1:]:
        if not any(r):
            continue
        row = dict(zip(hdr, r))
        out.setdefault((row["Date"], row["person_id"]), {})[row["Task ID"]] = {
            "status": (row["Status"] or "").strip().lower(),
            "type": row["Task type"],
            "link": bool(re.search(r"https?://", row["Remarks / Links"] or "")),
            "last_saved": row["Last saved"]}
    return out


def pg_rows(pg):
    out = {}
    for r in pg.get("team_eod_task_ids", []):
        out.setdefault((r["work_date"], (r["person_name"] or "").lower()),
                       {})[r["task_id"]] = {
            "status": (r["status"] or "").lower(),
            "type": r["task_type"],
            "link": bool(r.get("reference")),
            "loaded_at": r.get("loaded_at")}
    counts = {}
    for r in pg.get("team_eod_by_date_person", []):
        counts[(r["work_date"], (r["person_name"] or "").lower())] = {
            "tasks": r["tasks"], "done": r["done"],
            "max_loaded": r["max_loaded"]}
    return out, counts


NORM = {"done": "done", "in progress": "progress", "to do": "pending",
        "progress": "progress", "pending": "pending"}


def main():
    cap, snap, pg = load()
    docs = cap["documents"]
    lbl = type_labels(docs)
    fs, stamps, leave = firestore_rows(docs, lbl)
    sh = sheet_rows(snap)
    pgr, pgc = pg_rows(pg)

    skip = set((docs.get("settings_app") or {}).get("sheetSkipTypes") or [])
    fs_at = cap["_source"]["captured_at"]
    sh_at = snap.get("read_at", "?")
    pg_at = (pg.get("registered_source") or [{}])[0].get("last_synced_at", "?")

    dates = sorted({d for d, _ in list(fs) + list(sh) + list(pgc)},
                   reverse=True)[:14]
    people = sorted({p for _, p in list(fs) + list(sh)})

    print(f"A Firestore captured : {fs_at}")
    print(f"B Google Register    : {sh_at}")
    print(f"C PostgreSQL loaded  : {pg_at}  (loader TEAM_EOD_AMAZON)")
    print(f"\nexport filter in force: sheetSkipTypes = {sorted(skip)}\n")
    print(f"{'date':11s} {'person':9s} {'A':>3s} {'B':>3s} {'C':>3s}  verdict")
    print("-" * 104)

    report = []
    for date in dates:
        for person in people:
            a, b = fs.get((date, person)), sh.get((date, person))
            c = pgc.get((date, person))
            if a is None and b is None and c is None:
                continue
            na = len(a) if a else 0
            nb = len(b) if b else 0
            nc = c["tasks"] if c else None
            filtered = sorted(tid for tid, t in (a or {}).items()
                              if t["type"] in skip)
            missing_b = sorted(set(a or {}) - set(b or {}) - set(filtered))
            extra_b = sorted(set(b or {}) - set(a or {}))
            mism = sorted(
                tid for tid in (set(a or {}) & set(b or {}))
                if NORM.get(a[tid]["status"], a[tid]["status"])
                != NORM.get(b[tid]["status"], b[tid]["status"]))
            srv = stamps.get((date, person), "")

            bits = []
            if filtered:
                bits.append(f"{len(filtered)} row(s) filtered out of B by "
                            f"settings_app.sheetSkipTypes: {','.join(filtered)}")
            if missing_b:
                bits.append(f"in A not in B: {','.join(missing_b)} - "
                            f"B was read {sh_at[11:16]}, A written {srv[:16]}")
            if extra_b:
                bits.append(f"in B not in A: {','.join(extra_b)}")
            if mism:
                bits.append(f"status differs: {','.join(mism)}")
            if nc is None and (na or nb):
                bits.append("C has not loaded this date (loader last ran "
                            f"{pg_at[:16]})")
            elif nc is not None and nc != nb:
                bits.append(f"C={nc} vs B={nb}: C is a snapshot of B at "
                            f"{c['max_loaded'][:16]}, not a live copy")
            if (date, person) in leave:
                bits.append(f"leave in A: {leave[(date, person)]} "
                            f"(B and C have no leave column)")
            verdict = "; ".join(bits) or "three sources agree"

            print(f"{date:11s} {person:9s} {na:3d} {nb:3d} "
                  f"{(str(nc) if nc is not None else '-'):>3s}  {verdict[:78]}")
            report.append({"work_date": date, "person": person,
                           "firestore": na, "sheet": nb, "postgres": nc,
                           "filtered_from_sheet": filtered,
                           "in_firestore_not_sheet": missing_b,
                           "in_sheet_not_firestore": extra_b,
                           "status_mismatches": mism,
                           "firestore_server_update": srv,
                           "leave_in_firestore": leave.get((date, person)),
                           "verdict": verdict})

    out = os.path.join(DATA, f"three_source_comparison_"
                             f"{datetime.now(SL):%Y-%m-%dT%H%M}.json")
    json.dump({"_sources": {"A_firestore_captured_at": fs_at,
                            "B_register_read_at": sh_at,
                            "C_postgres_last_synced_at": pg_at,
                            "export_filter": sorted(skip)},
               "rows": report},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\nwritten: {os.path.basename(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
