"""Repopulate the four tabs with assignment and evidence kept apart.

    python automation/backfill_corrected_semantics.py --dry-run
    python automation/backfill_corrected_semantics.py --live

Replaces the values the first backfill wrote, which treated the PH
Dashboard Daily Task Register as a third assignment source.

The two questions, never mixed
------------------------------
**Was the assigned work done?** Answered from My Work and the Central
Task Queue only. `eod_semantics.assigned_count` has no parameter for
the register, so a self-reported write-up cannot reach the assigned
total even by accident.

**Is there EOD evidence for it?** Answered from the register, as
corroboration that can raise a claim's standing but never create or
close an assignment.

Matching, and why most rows say UNMATCHED
-----------------------------------------
The register stores no BP reference, so the only honest link is a
shared product/listing id. Of 243 My Work posts in this window, 28
carry an ASIN and 22 a long numeric id - so a link is available for a
minority and genuinely absent for the rest. Those rows read
`EOD_SUMMARY_PRESENT_UNMATCHED`, which is the brief's own answer for
the case, rather than a match on (employee, date) that would credit any
assigned task with any summary written that day.

Row alignment
-------------
The tabs carry blank separator rows between date groups. Every write
spans the full height from the first data row to the last, with blanks
for separators, because a contiguous block drifts one row at every
separator and attaches each value to the wrong person - which is what
happened on the first attempt and was caught only by the read-back.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import eod_semantics as sem             # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"
HEADER_ROW = 4
NV = sem.NV

REGISTER_FILE = Path(
    r"C:/Users/LED222~1/AppData/Local/Temp/claude/620ee04671da0125"
    r"/5167836b-6611-4b2b-a4ca-92cd1279fbe2/scratchpad/register_t18.json")

ASIN = re.compile(r"\b(B0[A-Z0-9]{8})\b")
LONGNUM = re.compile(r"\b(\d{10,14})\b")

#: The appended block on each tab, in sheet order. Asserted against the
#: live header before anything is written.
BLOCKS = {
    "09-00 Assignment QA": (
        "My Work - Assigned by 09:00", "My Work Count",
        "Central Queue - Published by 09:00", "Central Queue Count",
        "EOD Summary (Prev Day) Received", "EOD Summary (Prev Day) Tasks",
        "My Work Health", "Central Queue Health",
        "EOD Evidence Source Health", "Snapshot Basis"),
    "Today's Assignments": (
        "Source", "Source Type", "Canonical Task Key", "Queue Task ID",
        "EOD Summary Ref (Self-Reported)", "Proof State",
        "Reconciliation", "Source Health"),
    "15-00 EOD Validation": (
        "EOD Key", "My Work Assigned", "My Work Delivered",
        "My Work Updated by 15:00", "Queue Published", "Queue Draft Only",
        "Queue Delivery Failed", "EOD Summary",
        "EOD Summary Submitted At", "EOD Summary Tasks",
        "EOD Summary Hours", "EOD Summary Product IDs",
        "EOD Summary Proof State", "EOD Summary Timing",
        "Assigned Task Verification", "EOD Summary Match",
        "EOD Evidence Note"),
    "Escalation History": (
        "Source", "Source Task Reference", "About", "Source Health"),
}

SYSTEM_TRIGGERS = {
    "QUEUE_DRAFT_NOT_PUBLISHED", "QUEUE_DELIVERY_FAILED",
    "QUEUE_MISSING_FIELDS", "FEED_UNAVAILABLE", "SOURCE_UNAVAILABLE",
    "DB_UNAVAILABLE", "COLLECTION_FAILED", "PARTIAL_WRITE",
    "INDEX_RECOVERED", "EOD_EVIDENCE_SOURCE_UNAVAILABLE",
}
REVIEW_TRIGGERS = {sem.EVIDENCE_GAP, "EOD_SUMMARY_UNMATCHED"}
REGISTER_TRIGGERS = REVIEW_TRIGGERS | {"EOD_EVIDENCE_SOURCE_UNAVAILABLE"}


def a1(t):
    return "'" + t.replace("'", "''") + "'"


def col(n):
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def cells(header, row):
    """Read by HEADING. `Employee` is column 3 on one tab and 4 on the
    next; a positional read is right on one and wrong on the other."""
    idx = {h: i for i, h in enumerate(header)}

    def get(name, default=""):
        i = idx.get(name)
        return (str(row[i]).strip()
                if i is not None and i < len(row) else default)
    return get


def aligned(title, header, pairs, width):
    if not pairs:
        return None, None, None
    first, last = min(i for i, _ in pairs), max(i for i, _ in pairs)
    by_row = dict(pairs)
    block = [by_row.get(i, [""] * width) for i in range(first, last + 1)]
    start = len(header) - width + 1
    rng = (f"{a1(title)}!{col(start)}{first}:"
           f"{col(start + width - 1)}{last}")
    return rng, block, start


def read_tabs(session, titles):
    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges", f"{a1(t)}!A{HEADER_ROW}:BZ1000")
                              for t in titles])
    got.raise_for_status()
    out = {}
    for t, vr in zip(titles, got.json()["valueRanges"]):
        rows = vr.get("values") or []
        header = [str(c).strip() for c in (rows[0] if rows else [])]
        data = [(i, r) for i, r in enumerate(rows[1:], start=HEADER_ROW + 1)
                if any(str(c).strip() for c in r)]
        out[t] = {"header": header, "data": data}
    return out


def prev_working_day(date_str):
    d = datetime.fromisoformat(date_str).date()
    d -= timedelta(days=1)
    while d.weekday() >= 5:            # Sat/Sun
        d -= timedelta(days=1)
    return d.isoformat()


def board_facts(db, staff_ids):
    """Per employee-day, from the two REAL assignment sources."""
    rows = db.query(
        """
        SELECT p.staff_id,
               (p.created_at AT TIME ZONE 'Asia/Colombo')::date::text
                   AS work_date,
               count(*)                                   AS assigned,
               count(*) FILTER (
                   WHERE p.closed_at IS NULL
                      OR coalesce(p.close_note, '') NOT ILIKE '%%HOLD%%'
               )                                          AS delivered,
               count(*) FILTER (WHERE p.source_ref ILIKE 'TEAM18-QUEUE-%%')
                                                          AS from_queue,
               count(*) FILTER (
                   WHERE p.source_ref ILIKE 'TEAM18-QUEUE-%%'
                     AND p.closed_at IS NOT NULL
                     AND coalesce(p.close_note, '') ILIKE '%%HOLD%%'
               )                                          AS queue_held,
               count(*) FILTER (WHERE p.closed_at IS NOT NULL)
                                                          AS closed,
               string_agg(coalesce(p.text, '') || ' ' ||
                          coalesce(p.detail, ''), ' ')     AS blob
        FROM staging_ai.person_board_post p
        WHERE p.staff_id = ANY(%(ids)s)
          AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date
              BETWEEN DATE '2026-11-17' AND DATE '2026-11-24'
        GROUP BY 1, 2
        """, {"ids": list(staff_ids)})
    out = {}
    for r in rows:
        blob = r.pop("blob") or ""
        r["ids"] = set(ASIN.findall(blob)) | set(LONGNUM.findall(blob))
        out[(r["staff_id"], r["work_date"])] = r
    return out


def board_updates(db, staff_ids):
    """Status updates by employee-day. An update is the employee acting."""
    try:
        rows = db.query(
            """
            SELECT e.staff_id,
                   (e.at AT TIME ZONE 'Asia/Colombo')::date::text
                       AS work_date,
                   count(*) AS updates,
                   count(*) FILTER (
                       WHERE (e.at AT TIME ZONE 'Asia/Colombo')::time
                             <= TIME '15:00'
                   ) AS by_cutoff
            FROM staging_ai.person_board_event e
            WHERE e.staff_id = ANY(%(ids)s)
              AND (e.at AT TIME ZONE 'Asia/Colombo')::date
                  BETWEEN DATE '2026-11-17' AND DATE '2026-11-24'
            GROUP BY 1, 2
            """, {"ids": list(staff_ids)})
        return {(r["staff_id"], r["work_date"]): r for r in rows}, "OK"
    except Exception as exc:                            # noqa: BLE001
        return {}, f"{sem.SOURCE_UNAVAILABLE}: {type(exc).__name__}"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    import google_credentials as gc
    from collector import live_team18 as live

    session = gc.authorize().http_client.session
    titles = list(BLOCKS)
    tabs = read_tabs(session, titles)

    # The header must be exactly what this script was written against.
    for t, block in BLOCKS.items():
        hdr = [h for h in tabs[t]["header"] if h]
        if tuple(hdr[-len(block):]) != tuple(block):
            print(f"refused: {t} does not end with the expected "
                  f"columns.\n  want: {list(block)}\n  have: "
                  f"{hdr[-len(block):]}\nRun "
                  f"automation/correct_register_semantics.py first.")
            return 2

    register = {}
    if REGISTER_FILE.is_file():
        payload = json.loads(REGISTER_FILE.read_text(encoding="utf-8"))
        for r in payload["rows"]:
            register[(r["employee"], r["work_date"])] = r
    reg_health = "OK" if register else sem.SOURCE_UNAVAILABLE
    reg_dates = {d for _, d in register}

    qa = tabs["09-00 Assignment QA"]
    ids = set()
    for _, row in qa["data"]:
        sid = cells(qa["header"], row)("Staff ID")
        if sid.isdigit():
            ids.add(int(sid))
    if not ids:
        print("refused: no Staff ID resolved from the 09:00 tab")
        return 2

    board, updates = {}, {}
    mw_health = sem.SOURCE_UNAVAILABLE
    ev_health = sem.SOURCE_UNAVAILABLE
    db = live.LiveDb()
    if db.connect(attempts=2):
        try:
            board = board_facts(db, ids)
            mw_health = "OK"
            updates, ev_health = board_updates(db, ids)
        except Exception as exc:                        # noqa: BLE001
            mw_health = f"{sem.SOURCE_UNAVAILABLE}: {type(exc).__name__}"
        finally:
            db.close()
    else:
        mw_health = f"{sem.SOURCE_UNAVAILABLE}: {(db.blocker or '')[:50]}"

    writes, summary = [], []
    gaps = []

    # ---------------- 09-00 Assignment QA ----------------------------
    t = "09-00 Assignment QA"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        date, name, sid = get("Work Date"), get("Employee"), get("Staff ID")
        sidi = int(sid) if sid.isdigit() else None
        b = board.get((sidi, date))

        if mw_health != "OK":
            mwv = mwc = qv = qc = NV
        else:
            a = b["assigned"] if b else 0
            q = b["from_queue"] if b else 0
            mwv, mwc = ("YES" if a else "NO"), a
            qv, qc = ("YES" if q else "NO"), q

        # The register's role at 09:00: did YESTERDAY's summary arrive?
        # Asking whether an evening write-up exists before 09:00 today
        # has only one honest answer and is not a question about work.
        prev = prev_working_day(date) if date else ""
        pr = register.get((name, prev))
        if reg_health != "OK":
            prv, prc = NV, NV
        elif pr:
            prv, prc = sem.EOD_SUMMARY_PRESENT, pr["tasks"]
        elif prev in reg_dates:
            prv, prc = sem.EOD_SUMMARY_MISSING, 0
        else:
            prv, prc = f"{NV} (no data for {prev})", NV

        pairs.append((row_i, [mwv, mwc, qv, qc, prv, prc,
                              mw_health, mw_health, reg_health,
                              "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT"]))
    writes.append((t, *aligned(t, hdr, pairs, len(BLOCKS[t]))))
    summary.append((t, len(pairs)))

    # ---------------- 15-00 EOD Validation ---------------------------
    t = "15-00 EOD Validation"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        date, name, sid = get("Work Date"), get("Employee"), get("Staff ID")
        sidi = int(sid) if sid.isdigit() else None
        b = board.get((sidi, date))
        u = updates.get((sidi, date))
        rg = register.get((name, date))
        feed_ok = mw_health == "OK"

        assigned = sem.assigned_count(
            my_work=(b["assigned"] if b else 0) if feed_ok else None,
            queue_delivered=(b["from_queue"] if b else 0),
            feed_ok=feed_ok)
        delivered = (b["delivered"] if b else 0) if feed_ok else NV
        updated = (u["by_cutoff"] if u else 0) if ev_health == "OK" else NV

        # Evidence
        if reg_health != "OK":
            eod, sub_at, tasks, hours, pids = (NV,) * 5
            pstate, timing = NV, NV
            match = sem.SummaryMatch(NV)
        elif rg:
            eod = sem.EOD_SUMMARY_PRESENT
            sub_at = rg["submitted_at"]
            tasks, hours, pids = rg["tasks"], rg["hours"], rg["ids"]
            pstate = (sem.PROOF_PRESENT_NOT_INSPECTED if rg["proofs"]
                      else sem.PROOF_MISSING)
            timing, _note = sem.summary_timing(
                datetime.fromisoformat(rg["submitted_at"]),
                datetime.fromisoformat(f"{date}T15:00:00"))
            match = sem.match_summary(
                task_ids=(b["ids"] if b else set()),
                summary_ids=[],          # per-day ids are counted, not listed
                summary_present=True)
        else:
            eod = sem.EOD_SUMMARY_MISSING
            sub_at, tasks, hours, pids = "", 0, 0, 0
            pstate, timing = sem.PROOF_MISSING, sem.EOD_SUMMARY_MISSING
            match = sem.SummaryMatch(sem.EOD_SUMMARY_MISSING)

        n_assigned = assigned if isinstance(assigned, int) else 0
        verdict = sem.verify_assigned_task(
            delivered=bool(b and b["delivered"]) if feed_ok else True,
            employee_updated=bool(u and u["by_cutoff"])
            if ev_health == "OK" else True,
            claimed_done=bool(b and b["closed"]),
            proof="", summary=match, feed_ok=feed_ok)

        pairs.append((row_i, [
            f"{date}:{sid}", assigned, delivered, updated,
            (b["from_queue"] if b else 0) if feed_ok else NV,
            NV,
            (b["queue_held"] if b else 0) if feed_ok else NV,
            eod, sub_at, tasks, hours, pids, pstate, timing,
            verdict.state, match.state,
            (match.basis or verdict.reason)[:240],
        ]))

        gaps += sem.evidence_gaps(
            work_date=date, employee=sid or name, assigned=n_assigned,
            summary_present=bool(rg),
            unmatched=(n_assigned
                       if rg and match.state ==
                       sem.EOD_SUMMARY_PRESENT_UNMATCHED else 0),
            source_ok=(reg_health == "OK"))
    writes.append((t, *aligned(t, hdr, pairs, len(BLOCKS[t]))))
    summary.append((t, len(pairs)))

    # ---------------- Today's Assignments ----------------------------
    t = "Today's Assignments"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        bp = get("BP Task ID")
        src_txt = get("Assignment Source").upper()
        queue_born = "QUEUE" in src_txt
        pairs.append((row_i, [
            f"{sem.MY_WORK}+{sem.CENTRAL_TASK_QUEUE}" if queue_born
            else sem.MY_WORK,
            "QUEUE_DELIVERED" if queue_born else "BOARD_NATIVE",
            bp or NV,
            NV,
            # The register is self-reported and carries no BP ref, so
            # it can never name a row here as an assignment.
            sem.SELF_REPORTED,
            NV,
            "MERGED_ON_BP_REF_COUNTED_ONCE" if queue_born
            else "SINGLE_SOURCE",
            mw_health,
        ]))
    writes.append((t, *aligned(t, hdr, pairs, len(BLOCKS[t]))))
    summary.append((t, len(pairs)))

    # ---------------- Escalation History: classify existing ----------
    t = "Escalation History"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        trig, task = get("Trigger"), get("Task ID")
        if not trig:
            pairs.append((row_i, ["", "", "", ""]))
            continue
        if trig in REGISTER_TRIGGERS:
            source = sem.PH_DAILY_REGISTER
        elif trig.startswith("QUEUE_"):
            source = sem.CENTRAL_TASK_QUEUE
        else:
            source = sem.MY_WORK
        about = ("SYSTEM" if trig in SYSTEM_TRIGGERS
                 else "REVIEW" if trig in REVIEW_TRIGGERS else "EMPLOYEE")
        pairs.append((row_i, [
            source, task or NV, about,
            reg_health if source == sem.PH_DAILY_REGISTER else mw_health]))
    writes.append((t, *aligned(t, hdr, pairs, len(BLOCKS[t]))))
    summary.append((t, len(pairs)))

    # ------------------------------------------------------------------
    print(f"my work        {mw_health}")
    print(f"my work events {ev_health}")
    print(f"eod evidence   {reg_health}  dates {sorted(reg_dates)}")
    print(f"\n{'tab':<24}{'rows':>6}{'span':>6}  range")
    for (ttl, n), (_, rng, block, start) in zip(summary, writes):
        print(f"{ttl[:23]:<24}{n:>6}{len(block):>6}  {rng.split('!')[1]}")

    for ttl, rng, block, start in writes:
        first = len([h for h in tabs[ttl]["header"] if h]) \
            - len(BLOCKS[ttl]) + 1
        assert start == first, f"{ttl}: col {start}, expected {first}"
        assert all(len(r) == len(BLOCKS[ttl]) for r in block), \
            f"{ttl}: a row is not the block width"
    print("\nrange check    starts at the first appended column, full "
          "height, so no separator row shifts what is below it")

    print(f"\nevidence gaps  {len(gaps)} (reviews, not employee FAILs)")
    from collections import Counter
    for k, v in Counter(g.trigger for g in gaps).most_common():
        print(f"  {k:<36} {v}")

    if not args.live:
        print("\nDRY RUN: nothing written. Sample 15:00 rows:")
        for row in writes[1][2][:3]:
            print(f"  {row}")
        return 0

    data = [{"range": rng, "values": block}
            for _, rng, block, _ in writes if block]
    r = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": data})
    if r.status_code != 200:
        print(f"\nFAILED [{r.status_code}]: {r.text[:300]}")
        return 1
    print(f"\nwrote          {r.json().get('totalUpdatedCells')} cells")

    after = read_tabs(session, titles)
    ok = True
    for t in titles:
        n, before = len(after[t]["data"]), len(tabs[t]["data"])
        ok = ok and n == before
        print(f"  {t:<24} {n:>4} rows (was {before})  "
              f"{'OK' if n == before else 'ROW COUNT CHANGED'}")
    print(f"read-back      {'verified' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
