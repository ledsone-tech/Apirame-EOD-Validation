"""Fill the three-source columns on the four live Utharsika tabs.

    python automation/backfill_three_source_columns.py --dry-run
    python automation/backfill_three_source_columns.py --live

The migration appended the columns; this fills them for the rows that
are ALREADY on the tabs. It writes only the appended column range of
each tab, row by row, aligned to the rows that are there. No row is
added, removed or reordered, and columns 1..N are never in range.

What each source can honestly say
---------------------------------
**My Work** (`staging_ai.person_board_post`) is live and per task.

**Central Task Queue** is the tab a lead types into. Read only.

**The PH Daily Register** is RETROSPECTIVE. Its rows for 23 Nov were
submitted at 17:43, 22:20 and - twice - the next morning at 09:29 and
09:52. There is no row for 24 Nov at all. So at the 09:00 checkpoint
the register legitimately holds nothing for the day being checked, and
`PH Register - Registered by 09:00` reads `N/A_RETROSPECTIVE` rather
than `NO`: reporting a `NO` there would invite a lead to chase five
people over a submission the system does not expect until the evening.
That distinction is the whole point of the column.

Absence is recorded, never scored
---------------------------------
One of the five has no register row anywhere in the window. That is
written as `NOT_SUBMITTED`, with no FAIL and no escalation, because
management has approved no registration deadline. Who it is belongs on
the lead's private tab, not in a repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import team18_migration as mig          # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
TEAM18_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"

NV = "NOT VERIFIED"
UNAVAIL = "SOURCE_UNAVAILABLE"
RETRO = "N/A_RETROSPECTIVE"

REGISTER_FILE = Path(
    r"C:/Users/LED222~1/AppData/Local/Temp/claude/620ee04671da0125"
    r"/5167836b-6611-4b2b-a4ca-92cd1279fbe2/scratchpad/register_t18.json")

#: Which source an existing escalation trigger came from. Every trigger
#: on the live tab today is a My Work / queue-delivery concern; the
#: register raises its own, prefixed REGISTRATION_.
TRIGGER_SOURCE = {
    "REGISTRATION_LATE": "PH_DAILY_REGISTER",
    "REGISTRATION_NO_PROOF": "PH_DAILY_REGISTER",
    "REGISTRATION_MISSING": "PH_DAILY_REGISTER",
    "QUEUE_DRAFT_NOT_PUBLISHED": "CENTRAL_TASK_QUEUE",
    "QUEUE_DELIVERY_FAILED": "CENTRAL_TASK_QUEUE",
    "QUEUE_MISSING_FIELDS": "CENTRAL_TASK_QUEUE",
}

#: Triggers that are about the SYSTEM, not the person. The brief is
#: explicit: never blame an employee for a publishing or delivery
#: failure. `About` carries that, so a lead reading the row knows
#: whether to talk to a person or to fix a pipeline.
SYSTEM_TRIGGERS = {
    "QUEUE_DRAFT_NOT_PUBLISHED", "QUEUE_DELIVERY_FAILED",
    "QUEUE_MISSING_FIELDS", "FEED_UNAVAILABLE", "SOURCE_UNAVAILABLE",
    "DB_UNAVAILABLE", "COLLECTION_FAILED", "PARTIAL_WRITE",
    "INDEX_RECOVERED",
}


def aligned(title, header, pairs, additions):
    """A block that lines up with the rows it describes.

    The tabs carry BLANK SEPARATOR ROWS between date groups. A
    contiguous block written from the first data row therefore drifts
    one row at every separator, and the first attempt at this backfill
    did exactly that: from row 10 onward every value sat against the
    wrong employee and the wrong date, and each row still looked
    plausible. Only the read-back row count gave it away.

    So the block spans the FULL height from the first data row to the
    last, and a separator row is written as blanks. Nothing is assumed
    contiguous, and re-running repairs a drifted tab, because the whole
    height is rewritten rather than appended to.
    """
    if not pairs:
        return None, None, None
    width = len(additions)
    first = min(i for i, _ in pairs)
    last = max(i for i, _ in pairs)
    by_row = dict(pairs)
    block = [by_row.get(i, [""] * width) for i in range(first, last + 1)]
    start = len(header) - width + 1
    rng = (f"{a1(title)}!{col(start)}{first}:"
           f"{col(start + width - 1)}{last}")
    return rng, block, start


def cells(header, row):
    """Read a row BY HEADING, never by assumed position.

    `Employee` is column 3 on the 09:00 tab and column 4 on the 15:00
    tab, and `Staff ID` is 4 and 5. A positional read is right on one
    tab and silently wrong on the other - which is how the DM queue
    dropdowns ended up on the wrong columns. Returns a callable so a
    missing heading gives "" rather than an IndexError.
    """
    index = {h: i for i, h in enumerate(header)}

    def get(name, default=""):
        i = index.get(name)
        if i is None or i >= len(row):
            return default
        return str(row[i]).strip()
    return get


def a1(t: str) -> str:
    return "'" + t.replace("'", "''") + "'"


def col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def register_absence(date: str, reg_dates: set, today: str):
    """What an empty register means for THIS date.

    The distinction the earlier pass got wrong: a register row absent
    for TODAY is not late, because nothing is due yet - the 23 Nov rows
    arrived at 17:43, 22:20 and the next morning. A row absent for a
    date that has already closed is a real absence.

    Neither is a FAIL. Management has approved no registration
    deadline, so this records what is there and leaves the judgement to
    a human.
    """
    if date >= today:
        return RETRO, NV
    if date in reg_dates:
        # Other people submitted for this date, so the source was
        # working and this person's row is genuinely absent.
        return "NOT_SUBMITTED", 0
    # Nobody submitted for a closed date: that is about the register,
    # not about any one person.
    return "NO_SUBMISSIONS_THAT_DAY", 0


def load_register() -> dict:
    """`{(employee, work_date): row}` plus the set of dates covered."""
    if not REGISTER_FILE.is_file():
        return {}
    payload = json.loads(REGISTER_FILE.read_text(encoding="utf-8"))
    return {(r["employee"], r["work_date"]): r
            for r in payload.get("rows", [])}


def read_tabs(session):
    """Every target tab's header row and data rows, in one request."""
    titles = list(mig.ADDITIONS)
    got = session.get(f"{SHEETS}/{TEAM18_ID}/values:batchGet",
                      params=[("ranges", f"{a1(t)}!A4:BZ1000")
                              for t in titles])
    if got.status_code != 200:
        raise RuntimeError(f"read failed [{got.status_code}]: "
                           f"{got.text[:200]}")
    out = {}
    for title, vr in zip(titles, got.json().get("valueRanges", [])):
        rows = vr.get("values") or []
        header = [str(c).strip() for c in (rows[0] if rows else [])]
        data = []
        for i, r in enumerate(rows[1:], start=mig.HEADER_ROW + 1):
            if any(str(c).strip() for c in r):
                data.append((i, r))
        out[title] = {"header": header, "data": data}
    return out


def my_work_counts(db, staff_ids):
    """`{(staff_id, work_date): row}` from the live board.

    There is no `held` column. A task that was accepted and closed in
    the same instant with a HOLD note is the shape of the lost
    BP-294275: it is IN the table and the employee never saw it. So
    `delivered` excludes exactly that, and the difference is reported
    rather than averaged away.

    `source_ref` is what the queue stamps on a post it created
    (`TEAM18-QUEUE-<TMP id>`), so it tells us - from My Work's own
    table - which tasks the Central Task Queue is responsible for,
    without needing the queue tab to agree.
    """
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
               count(*) FILTER (WHERE p.closed_at IS NOT NULL)
                                                          AS closed,
               count(*) FILTER (
                   WHERE p.source_ref ILIKE 'TEAM18-QUEUE-%%'
               )                                          AS from_queue,
               count(*) FILTER (
                   WHERE p.source_ref ILIKE 'TEAM18-QUEUE-%%'
                     AND p.closed_at IS NOT NULL
                     AND coalesce(p.close_note, '') ILIKE '%%HOLD%%'
               )                                          AS queue_held
        FROM staging_ai.person_board_post p
        WHERE p.staff_id = ANY(%(ids)s)
          AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date
              BETWEEN DATE '2026-11-17' AND DATE '2026-11-24'
        GROUP BY 1, 2
        """, {"ids": list(staff_ids)})
    return {(r["staff_id"], r["work_date"]): r for r in rows}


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
    tabs = read_tabs(session)
    register = load_register()

    # --- My Work, live. A refusal here must not become a zero. -------
    mw = {}
    mw_health = UNAVAIL
    db = live.LiveDb()
    if db.connect(attempts=2):
        try:
            qa = tabs["09-00 Assignment QA"]
            ids = set()
            for _, row in qa["data"]:
                sid = cells(qa["header"], row)("Staff ID")
                if sid.isdigit():
                    ids.add(int(sid))
            if not ids:
                raise RuntimeError(
                    "no Staff ID resolved from the 09:00 tab; refusing "
                    "to query the board with an empty id set and call "
                    "the empty answer zero")
            mw = my_work_counts(db, ids)
            mw_health = "OK"
        except Exception as exc:                        # noqa: BLE001
            mw_health = f"{UNAVAIL}: {type(exc).__name__}"
        finally:
            db.close()
    else:
        mw_health = f"{UNAVAIL}: {(db.blocker or '')[:60]}"

    reg_health = "OK" if register else UNAVAIL
    reg_dates = {d for _, d in register}
    today = datetime.now().date().isoformat()

    def absent(date):
        return register_absence(date, reg_dates, today)

    writes = []
    summary = []

    # ---------------- 09-00 Assignment QA ----------------------------
    t = "09-00 Assignment QA"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    start = len(hdr) - len(mig.ADDITIONS[t]) + 1
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        date, name, sid = get("Work Date"), get("Employee"), get("Staff ID")
        sidi = int(sid) if sid.isdigit() else None

        m = mw.get((sidi, date))
        if mw_health != "OK" or m is None:
            mwv, mwc = (NV, NV) if mw_health != "OK" else ("NO", 0)
        else:
            mwv, mwc = ("YES" if m["assigned"] > 0 else "NO"), m["assigned"]

        # The queue's own stamp on a My Work post, so this does not
        # depend on the queue tab agreeing with the board.
        if mw_health != "OK" or m is None:
            qv, qc = (NV, NV) if mw_health != "OK" else ("NO", 0)
        else:
            qv, qc = ("YES" if m["from_queue"] > 0 else "NO"), m["from_queue"]

        rg = register.get((name, date))
        if reg_health != "OK":
            rgv, rgc = NV, NV
        elif rg:
            rgv, rgc = "YES", rg["tasks"]
        else:
            rgv, rgc = absent(date)

        pairs.append((row_i, [mwv, mwc, qv, qc, rgv, rgc,
                              mw_health, mw_health, reg_health,
                              "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT"]))
    writes.append((t, *aligned(t, hdr, pairs, mig.ADDITIONS[t])))
    summary.append((t, len(pairs), len(mig.ADDITIONS[t])))

    # ---------------- 15-00 EOD Validation ---------------------------
    t = "15-00 EOD Validation"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    start = len(hdr) - len(mig.ADDITIONS[t]) + 1
    pairs = []
    for row_i, r in rows:
        get = cells(hdr, r)
        date, name, sid = get("Work Date"), get("Employee"), get("Staff ID")
        sidi = int(sid) if sid.isdigit() else None
        m = mw.get((sidi, date))
        rg = register.get((name, date))

        late = ""
        if rg:
            sub = datetime.fromisoformat(rg["submitted_at"])
            cutoff = datetime.fromisoformat(f"{date}T15:00:00")
            late = "LATE" if sub > cutoff else "ON_TIME"

        def mwv(key):
            if mw_health != "OK":
                return NV
            return m[key] if m else 0

        pairs.append((row_i, [
            f"{date}:{sid}",                                   # EOD Key
            mwv("assigned"),
            mwv("delivered"),
            mwv("closed"),
            mwv("from_queue"),
            # A queue task closed with a HOLD never reached the person.
            # Reported as the queue's failure, not theirs.
            mwv("queue_held"),
            mwv("queue_held"),
            ("YES" if rg else absent(date)[0]),
            (rg["submitted_at"] if rg else ""),
            (rg["tasks"] if rg else absent(date)[1]),
            (rg["hours"] if rg else absent(date)[1]),
            (rg["ids"] if rg else NV),
            (rg["proofs"] if rg else NV),
            late or NV,
        ]))
    writes.append((t, *aligned(t, hdr, pairs, mig.ADDITIONS[t])))
    summary.append((t, len(pairs), len(mig.ADDITIONS[t])))

    # ---------------- Today's Assignments ----------------------------
    t = "Today's Assignments"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    start = len(hdr) - len(mig.ADDITIONS[t]) + 1
    i_bp = hdr.index("BP Task ID") if "BP Task ID" in hdr else 5
    i_src = (hdr.index("Assignment Source")
             if "Assignment Source" in hdr else 9)
    pairs = []
    for row_i, r in rows:
        bp = str(r[i_bp]).strip() if len(r) > i_bp else ""
        src_txt = str(r[i_src]).strip() if len(r) > i_src else ""
        queue_born = "QUEUE" in src_txt.upper()
        source = ("MY_WORK+CENTRAL_TASK_QUEUE" if queue_born
                  else "MY_WORK")
        pairs.append((row_i, [
            source,
            "QUEUE_DELIVERED" if queue_born else "BOARD_NATIVE",
            bp or NV,                       # canonical key is the BP ref
            NV,                             # queue Task ID: needs the tab
            NV,                             # register row id
            NV,                             # proof state: 15:00 reads it
            "MERGED_ON_BP_REF" if queue_born else "SINGLE_SOURCE",
            mw_health,
        ]))
    writes.append((t, *aligned(t, hdr, pairs, mig.ADDITIONS[t])))
    summary.append((t, len(pairs), len(mig.ADDITIONS[t])))

    # ---------------- Escalation History -----------------------------
    t = "Escalation History"
    hdr, rows = tabs[t]["header"], tabs[t]["data"]
    start = len(hdr) - len(mig.ADDITIONS[t]) + 1
    i_trig = hdr.index("Trigger") if "Trigger" in hdr else 2
    i_task = hdr.index("Task ID") if "Task ID" in hdr else 3
    pairs = []
    for row_i, r in rows:
        trig = str(r[i_trig]).strip() if len(r) > i_trig else ""
        task = str(r[i_task]).strip() if len(r) > i_task else ""
        if not trig:
            # The tier-reference rows at the top are not escalations.
            pairs.append((row_i, ["", "", "", ""]))
            continue
        source = TRIGGER_SOURCE.get(trig, "MY_WORK")
        about = "SYSTEM" if trig in SYSTEM_TRIGGERS else "EMPLOYEE"
        pairs.append((row_i, [source, task or NV, about,
                              reg_health if source == "PH_DAILY_REGISTER"
                              else mw_health]))
    writes.append((t, *aligned(t, hdr, pairs, mig.ADDITIONS[t])))
    summary.append((t, len(pairs), len(mig.ADDITIONS[t])))

    # ------------------------------------------------------------------
    print(f"my work      {mw_health}")
    print(f"register     {reg_health}  dates {sorted(reg_dates)}")
    print(f"\n{'tab':<24}{'rows':>6}{'span':>6}{'cols':>6}  range")
    for (ttl, cnt, c), (_, rng, block, start) in zip(summary, writes):
        print(f"{ttl[:23]:<24}{cnt:>6}{len(block):>6}{c:>6}  "
              f"{rng.split('!')[1]}")

    for ttl, rng, block, start in writes:
        first = len(tabs[ttl]["header"]) - len(mig.ADDITIONS[ttl]) + 1
        assert start == first, (
            f"{ttl}: would write from column {start}, not {first}")
        assert all(len(r) == len(mig.ADDITIONS[ttl]) for r in block), (
            f"{ttl}: a row is not the width of the appended block")
    print("\nrange check  starts at the first appended column, and spans "
          "the full height so no separator row shifts what is below it")

    if not args.live:
        print("\nDRY RUN: nothing written. Sample rows:")
        for ttl, _, block, _ in writes:
            print(f"  {ttl}")
            for row in block[:3]:
                print(f"      {row}")
        return 0

    data = [{"range": rng, "values": block}
            for _, rng, block, _ in writes if block]
    r = session.post(f"{SHEETS}/{TEAM18_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW", "data": data})
    if r.status_code != 200:
        print(f"\nFAILED [{r.status_code}]: {r.text[:300]}")
        return 1
    res = r.json()
    print(f"\nwrote        {res.get('totalUpdatedCells')} cells across "
          f"{len(data)} ranges")

    after = read_tabs(session)
    ok = True
    for t in mig.ADDITIONS:
        n = len(after[t]["data"])
        before = len(tabs[t]["data"])
        same = n == before
        ok = ok and same
        print(f"  {t:<24} {n:>4} rows (was {before})  "
              f"{'OK' if same else 'ROW COUNT CHANGED'}")
    print(f"read-back    {'verified' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
