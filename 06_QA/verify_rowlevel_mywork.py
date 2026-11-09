"""
Step 2 + 4: prove per-task, row-level My Work status/note/proof for each
pilot member, by reading the authorized Sheet feed directly.

Why this exists: person_board_event is a CHANGE log and v_mywork_day_record
is the structured EOD submission. Neither is the live, row-level column
A / J / K per task row. The master prompt is explicit that an empty day
record must NOT be taken as proof that no task row was updated. This script
reads each member's live sheet through the authorized Supabase ph-sheet-feed
(the same feed the Sheet->Postgres sync uses) and extracts, per task
reference, the actual column A (status), J (note) and K (proof).

Security:
  * Feed keys are read at runtime from staging_ai.ph_sheet_link (read-only).
    They are NEVER written into a shell command, printed, or saved to any
    output file - results are keyed by staff_id only.
  * HTTP GET only. The feed is a read endpoint; nothing is written back.

Output: 05_Validation/<date>_rowlevel_mywork.json  (keys redacted)
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
from collector import sources  # noqa: E402

DATA = ROOT / "03_Data"
OUT = ROOT / "05_Validation"
SL = ZoneInfo("Asia/Colombo")

FEED_BASE = "https://qobwxdaazzcmpwcjycyy.supabase.co/functions/v1/ph-sheet-feed"
PILOT = (136, 85, 122, 325, 356)

Q_FEED_KEYS = """
SELECT ph_staff_id, ph_name, feed_key
  FROM staging_ai.ph_sheet_link
 WHERE ph_staff_id = ANY(%(ids)s::int[]) AND kind = 'PERSON'
   AND feed_key IS NOT NULL
"""


def read_feed(key: str) -> list[dict]:
    """Return the member's live sheet rows as dicts (CSV feed)."""
    r = requests.get(FEED_BASE, params={"k": key},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
    r.raise_for_status()
    text = r.text
    # The feed is CSV with a header row (Updated, Ref, Colour, No, What to do,
    # Details, When, Status, MY NOTE, PROOF LINK, ...). Column A (the member's
    # update) is the first column in the sheet; in the feed it appears as the
    # leading 'Updated'/status column. Parse generically and keep all columns.
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    out = []
    for raw in rows[1:]:
        out.append({header[i] if i < len(header) else f"col{i}": (raw[i] if i < len(raw) else "")
                    for i in range(max(len(header), len(raw)))})
    return out


def find_col(header_keys, *patterns):
    for k in header_keys:
        for p in patterns:
            if re.search(p, k, re.I):
                return k
    return None


def main() -> None:
    ds = json.loads((DATA / "dataset_latest.json").read_text(encoding="utf-8"))
    work_date = ds["meta"]["work_date_sl"]

    # today's assigned task refs per member (own tasks, not lead mirrors)
    tasks_by_staff: dict[int, dict[str, dict]] = {s: {} for s in PILOT}
    for t in ds["tasks"]:
        if t["is_lead_mirror"]:
            continue
        if t["staff_id"] in tasks_by_staff:
            tasks_by_staff[t["staff_id"]][t["source_ref"]] = t

    omc = sources.order_management_copy()
    if not omc.connect():
        raise SystemExit(f"SRC-B unavailable: {omc.blocker}")
    keyrows = omc.query(Q_FEED_KEYS, {"ids": list(PILOT)})
    omc.close()
    keys = {r["ph_staff_id"]: r["feed_key"] for r in keyrows}
    names = {r["ph_staff_id"]: r["ph_name"] for r in keyrows}

    report = {"generated_at_sl": datetime.now(SL).isoformat(),
              "work_date_sl": work_date,
              "method": "live read of each member's authorized ph-sheet-feed; "
                        "feed keys sourced read-only from ph_sheet_link and "
                        "never persisted",
              "members": []}

    for staff_id in PILOT:
        entry = {"staff_id": staff_id, "name": names.get(staff_id),
                 "feed_available": staff_id in keys}
        if staff_id not in keys:
            entry["error"] = "no feed key in ph_sheet_link"
            report["members"].append(entry)
            continue
        try:
            rows = read_feed(keys[staff_id])
        except Exception as exc:                          # noqa: BLE001
            entry["error"] = f"{type(exc).__name__}: {exc}"
            report["members"].append(entry)
            continue

        hdr = list(rows[0].keys()) if rows else []
        col_ref = find_col(hdr, r"^ref$", r"\bref\b")
        col_a = find_col(hdr, r"my ?update", r"^update", r"^a$", r"status")
        col_j = find_col(hdr, r"my ?note", r"\bnote\b")
        col_k = find_col(hdr, r"proof")

        entry["feed_rows"] = len(rows)
        entry["detected_columns"] = {"ref": col_ref, "colA": col_a,
                                     "colJ": col_j, "colK": col_k}

        # Count how many rows carry ANY column-A status value at all.
        a_values = [(r.get(col_a) or "").strip() for r in rows] if col_a else []
        nonblank_a = [v for v in a_values if v and not v.startswith("\U0001f4cc")]
        entry["rows_with_any_colA_value"] = len(nonblank_a)
        entry["distinct_colA_values"] = sorted(set(nonblank_a))[:20]

        # Row-level match to today's assigned tasks.
        want = tasks_by_staff.get(staff_id, {})
        matched = []
        for r in rows:
            ref = (r.get(col_ref) or "").strip() if col_ref else ""
            if ref in want:
                matched.append({
                    "task_ref": ref,
                    "colA_status": (r.get(col_a) or "").strip() if col_a else None,
                    "colJ_note": ((r.get(col_j) or "").strip()[:120]) if col_j else None,
                    "colK_proof": (r.get(col_k) or "").strip() if col_k else None,
                })
        entry["today_tasks_assigned"] = len(want)
        entry["today_tasks_found_in_feed"] = len(matched)
        entry["today_task_rows"] = matched
        entry["today_tasks_with_status"] = sum(
            1 for m in matched if m["colA_status"])
        report["members"].append(entry)

    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{work_date}_rowlevel_mywork.json"
    dest.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    print(f"wrote {dest}\n")
    for m in report["members"]:
        if m.get("error"):
            print(f"{m['name'] or m['staff_id']:<14} ERROR: {m['error']}")
            continue
        print(f"{(m['name'] or '')[:14]:<14} feed_rows={m['feed_rows']:<4} "
              f"rows_with_colA={m['rows_with_any_colA_value']:<3} "
              f"today_assigned={m['today_tasks_assigned']} "
              f"today_in_feed={m['today_tasks_found_in_feed']} "
              f"today_with_status={m['today_tasks_with_status']}")
        if m["distinct_colA_values"]:
            print(f"               colA values seen: {m['distinct_colA_values']}")


if __name__ == "__main__":
    main()
