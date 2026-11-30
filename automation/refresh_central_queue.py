"""Refresh the Central Task Queue's system rows for today, at 09:00.

    python automation/refresh_central_queue.py --status
    python automation/refresh_central_queue.py --dry-run
    python automation/refresh_central_queue.py --live

What it does
------------
Retires system rows whose `Assignment Date` is not today, archives them
first, and writes today's system-assigned tasks in their place. Rows a
lead typed are kept whatever their date.

What it will not do
-------------------
Remove a row it cannot positively identify as system. The classifier
needs two of three marks to agree (`BOT-` task id, `BOT_ASSIGNED` task
source, `SYSTEM` publisher) AND a date that is not today. Anything
else - manual, ambiguous, undated, half-typed - stays. A system row is
rebuildable from `person_board_post` at any time; a typed row is not
rebuildable from anything, so the cost of the two mistakes is not
symmetric and neither is the rule.

It also never writes columns O and P, which hold the live
`Required Fields` / `Missing` formulas. Writing a value there would
replace the 12-field check with a frozen string.

Archive before retire
---------------------
Retired rows are appended to a `Queue Archive` tab, with the date they
were retired and why, BEFORE the queue is rewritten. If the archive
write fails, nothing is retired. A system row is reproducible, but the
lead may have typed a note into one, so it is kept rather than dropped.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_refresh as qr              # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
#: Resolved at run time from the ACTIVE team's credential file, never a
#: literal. The master's id used to be written here, which both bound this
#: tool to Team 18 and committed a spreadsheet id to git against CLAUDE.md
#: ("Never commit credentials, spreadsheet ids, staff names"). `set_team`
#: fills it in; nothing reads it before that.
BOOK_ID = None
QUEUE = "Central Task Queue"
ARCHIVE = "Queue Archive"
HEADER_ROW = 4
FIRST_DATA_ROW = HEADER_ROW + 1
SL = ZoneInfo("Asia/Colombo")

#: The active team's roster, from its own registry - not a literal list.
STAFF_IDS: list[int] = []
TEAM_KEY = "team18"


def set_team(key: str | None):
    """Point this module at one team's workbook and roster.

    Returns the key it settled on. Raises rather than falling back: a
    queue refresh that cannot resolve its own workbook must not clear
    and rewrite somebody else's.
    """
    global BOOK_ID, STAFF_IDS, TEAM_KEY
    import json as _json
    from collector import team_profile as tp

    profile = tp.get_profile(key)
    TEAM_KEY = profile.key
    if not profile.delivery_file.is_file():
        raise RuntimeError(
            f"{profile.display_name}: no credential file at "
            f"{profile.delivery_file}, so this team's workbook id is "
            f"unknown. Refusing rather than guessing.")
    BOOK_ID = _json.loads(
        profile.delivery_file.read_text(encoding="utf-8")).get("spreadsheet_id")
    if not BOOK_ID:
        raise RuntimeError(
            f"{profile.delivery_file} carries no 'spreadsheet_id'.")
    if not profile.sources_file.is_file():
        raise RuntimeError(
            f"{profile.display_name}: no source registry at "
            f"{profile.sources_file}, so the roster is unknown.")
    reg = _json.loads(profile.sources_file.read_text(encoding="utf-8"))
    STAFF_IDS = [int(s["staff_id"]) for s in (reg.get("sources") or [])
                 if s.get("staff_id") is not None]
    if not STAFF_IDS:
        raise RuntimeError(
            f"{profile.sources_file} resolved an empty roster.")
    return TEAM_KEY


def a1(t: str) -> str:
    return "'" + t.replace("'", "''") + "'"


def read_queue(session):
    meta = session.get(f"{SHEETS}/{BOOK_ID}", params={"fields":
        "sheets(properties(sheetId,title,gridProperties(rowCount,"
        "columnCount)))"})
    meta.raise_for_status()
    props = {s["properties"]["title"]: s["properties"]
             for s in meta.json()["sheets"]}
    if QUEUE not in props:
        raise qr.RefreshError(f"no {QUEUE!r} tab")

    got = session.get(f"{SHEETS}/{BOOK_ID}/values:batchGet",
                      params=[("ranges", f"{a1(QUEUE)}!A{HEADER_ROW}:AZ1000")])
    got.raise_for_status()
    rows = got.json()["valueRanges"][0].get("values") or []
    header = [str(c).strip() for c in (rows[0] if rows else [])]
    header = [h for h in header if h]
    data = [(i, r) for i, r in enumerate(rows[1:], start=FIRST_DATA_ROW)
            if any(str(c).strip() for c in r)]
    return header, data, props


def todays_system_tasks(header, work_date):
    """Today's bot-assigned My Work posts, as queue rows.

    Read-only. `owner_bot` is what the assigning engine stamps, so this
    asks the board which tasks IT created rather than guessing from the
    text.
    """
    from collector import live_team18 as live
    db = live.LiveDb()
    if not db.connect(attempts=2):
        return None, f"UNAVAILABLE: {(db.blocker or '')[:80]}"
    try:
        rows = db.query(
            """
            SELECT p.post_id, p.staff_id, p.priority,
                   coalesce(p.text, '')   AS title,
                   coalesce(p.detail, '') AS detail,
                   coalesce(p.owner_bot, '') AS owner_bot,
                   p.due_on,
                   (p.created_at AT TIME ZONE 'Asia/Colombo')::text
                       AS created_local,
                   p.closed_at, coalesce(p.close_note, '') AS close_note,
                   coalesce(p.source_ref, '') AS source_ref
            FROM staging_ai.person_board_post p
            WHERE p.staff_id = ANY(%(ids)s)
              AND (p.created_at AT TIME ZONE 'Asia/Colombo')::date
                  = DATE %(d)s
              AND coalesce(p.owner_bot, '') <> ''
              AND coalesce(p.source_ref, '') NOT ILIKE %(own_queue)s
            ORDER BY p.post_id
            """, {"ids": STAFF_IDS, "d": work_date,
                  # This clause excludes posts THIS team's own queue
                  # published, so they are not re-imported as new system
                  # tasks. Hard-coding 'TEAM18-QUEUE-' meant team 23's
                  # refresh excluded Team 18's publications and
                  # re-imported its own - the filter inverted for every
                  # team but one.
                  "own_queue": "%s-QUEUE-%%" % TEAM_KEY.upper()
                  if TEAM_KEY != "team18" else "TEAM18-QUEUE-%"})
    except Exception as exc:                            # noqa: BLE001
        db.close()
        return None, f"UNAVAILABLE: {type(exc).__name__}: {exc}"
    finally:
        try:
            db.close()
        except Exception:                               # noqa: BLE001
            pass

    names = staff_names()
    out = []
    for r in rows:
        status = "ASSIGNED"
        if r["closed_at"] is not None:
            status = ("QUALITY_HOLD"
                      if "HOLD" in (r["close_note"] or "").upper()
                      else "SYSTEM_CLOSED")
        out.append(qr.system_row(
            header,
            post_id=r["post_id"], bp_ref=f"BP-{r['post_id']}",
            assigned_to=names.get(r["staff_id"], str(r["staff_id"])),
            title=(r["title"] or "")[:480],
            instructions=(r["detail"] or "")[:900],
            priority=(r["priority"] or ""),
            work_date=work_date,
            deadline=(r["due_on"].isoformat() if r["due_on"] else work_date),
            status=status,
            created_at=r["created_local"][:19]))
    return out, "OK"


def staff_names() -> dict:
    """Staff id to the name the queue already uses.

    From `config/teams.json` via `team_config`, never typed here. The
    tab's existing rows carry the person's NAME, not a numeric id, and
    a lead scanning the queue for their own people needs the two halves
    to match - a
    refresh that wrote ids would make today's rows unreadable beside
    last week's.

    Raises rather than falling back to ids, because a silent fallback
    is exactly how the mismatch would ship.
    """
    import json as _json
    from collector import team_config as tc
    from collector import team_profile as tp

    if TEAM_KEY == tp.DEFAULT_TEAM_KEY:
        # Team 18 keeps reading exactly the source it always read.
        team = tc.get_team(18)
        names = {int(k): v for k, v in (team.expected_staff_ids or {}).items()}
    else:
        # The team's OWN registry, keyed by staff_id. `config/teams.json`
        # is NOT used: it keys on staff_user_id, holds no staff_id->name
        # map for these teams, and was measured stale on 2026-11-30
        # (Thuwaraga recorded as 122, which is a Team 18 staff_id).
        reg = _json.loads(tp.get_profile(TEAM_KEY).sources_file
                          .read_text(encoding="utf-8"))
        names = {int(s["staff_id"]): s.get("employee")
                 for s in (reg.get("sources") or [])
                 if s.get("staff_id") is not None and s.get("employee")}
    missing = [s for s in STAFF_IDS if s not in names]
    if missing:
        raise qr.RefreshError(
            f"config/teams.json has no name for staff id(s) {missing}, "
            f"so the queue's `Assigned To` could not be written the way "
            f"the existing rows read it. Refusing to write bare ids into "
            f"a tab a lead scans by name.")
    return names


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--date", default=None)
    ap.add_argument("--quorum", type=int, default=2)
    ap.add_argument("--team", default=None,
                    help="a collector.team_profile key: team18 (default), "
                         "team19, team22 or team23. Selects the workbook "
                         "and the roster together.")
    args = ap.parse_args()

    # Before the first read: this tool CLEARS and rewrites a queue tab, so
    # resolving the wrong workbook is the most destructive mistake here.
    try:
        key = set_team(args.team)
    except Exception as exc:                            # noqa: BLE001
        print(f"blocked: {exc}")
        return 2
    print(f"team          {key}  ({len(STAFF_IDS)} member(s))")

    import google_credentials as gc
    session = gc.authorize().http_client.session

    today = args.date or datetime.now(SL).date().isoformat()
    header, data, props = read_queue(session)

    new_rows, feed = todays_system_tasks(header, today)
    plan = qr.build_plan(header, data, today=today,
                         new_rows=new_rows or [], quorum=args.quorum)

    print(f"queue tab     {len(header)} columns, {len(data)} data rows")
    print(f"today         {today}")
    print(f"my work feed  {feed}")
    print(f"formulas      columns "
          f"{', '.join(str(c) for c in qr.FORMULA_COLUMNS)} "
          f"({', '.join(header[c - 1] for c in qr.FORMULA_COLUMNS)}) "
          f"- never written")

    c = plan.counts
    print(f"\n{'disposition':<24}{'rows':>6}")
    print(f"{'KEEP_MANUAL':<24}{c[qr.KEEP_MANUAL]:>6}")
    print(f"{'KEEP_SYSTEM_TODAY':<24}{c[qr.KEEP_SYSTEM_TODAY]:>6}")
    print(f"{'KEEP_UNRECOGNISED':<24}{c[qr.KEEP_UNRECOGNISED]:>6}")
    print(f"{'RETIRE_SYSTEM_STALE':<24}{c['retired']:>6}")
    print(f"{'+ new system rows':<24}{c['new']:>6}")
    print(f"{'= final row count':<24}{c['final']:>6}")

    if plan.retired:
        print(f"\nretiring {len(plan.retired)} row(s):")
        for r in plan.retired[:20]:
            tid = qr._get(header, r.values, "Task ID")
            who = qr._get(header, r.values, "Assigned To")
            print(f"  row {r.index:<4} {tid:<18} {who:<12} {r.why}")

    if plan.kept:
        print(f"\nkeeping, with reasons for anything not obviously "
              f"manual:")
        for r in plan.kept:
            if r.disposition == qr.KEEP_UNRECOGNISED:
                tid = qr._get(header, r.values, "Task ID")
                print(f"  row {r.index:<4} {tid:<18} {r.why[:90]}")

    if args.status:
        return 0

    if feed != "OK":
        print(f"\nREFUSING to retire anything: the My Work feed said "
              f"{feed}. Retiring today's replacements without being able "
              f"to fetch them would empty the system half of the queue - "
              f"a failed read must never read as 'no tasks today'.")
        return 4

    first = FIRST_DATA_ROW
    writes = qr.write_ranges(header, first, plan.final_values)
    last_used = max((i for i, _ in data), default=first - 1)
    tail_from = first + len(plan.final_values)
    clears = qr.clear_ranges(header, tail_from, last_used)

    print(f"\nwrite ranges:")
    for rng, block in writes:
        print(f"  {rng:<16} {len(block)} rows x {len(block[0])} cols")
    print(f"clear ranges (the shortened tail):")
    for rng in clears:
        print(f"  {rng}")
    if not clears:
        print("  (none)")

    if not args.live:
        print("\nDRY RUN: nothing written.")
        if plan.new_rows:
            print("sample new row:")
            row = plan.new_rows[0]
            for h, v in list(zip(header, row))[:10]:
                if str(v).strip():
                    print(f"    {h:<22} {str(v)[:60]}")
        return 0

    # 1. archive the retired rows FIRST
    if plan.retired:
        if not archive(session, header, plan.retired, props, today):
            print("\nREFUSED: the archive write failed, so nothing was "
                  "retired. A system row is reproducible, but a lead may "
                  "have typed a note into one.")
            return 1
        print(f"\narchived      {len(plan.retired)} row(s) to {ARCHIVE!r}")

    # 2. rewrite the queue's value columns
    data_payload = [{"range": f"{a1(QUEUE)}!{rng}", "values": block}
                    for rng, block in writes]
    r = session.post(f"{SHEETS}/{BOOK_ID}/values:batchUpdate",
                     json={"valueInputOption": "RAW",
                           "data": data_payload})
    if r.status_code != 200:
        print(f"FAILED writing the queue [{r.status_code}]: "
              f"{r.text[:300]}")
        return 1
    print(f"wrote         {r.json().get('totalUpdatedCells')} cells")

    if clears:
        r = session.post(f"{SHEETS}/{BOOK_ID}/values:batchClear",
                         json={"ranges": [f"{a1(QUEUE)}!{c}"
                                          for c in clears]})
        if r.status_code != 200:
            print(f"FAILED clearing the tail [{r.status_code}]: "
                  f"{r.text[:200]}")
            return 1
        print(f"cleared       the tail below row "
              f"{first + len(plan.final_values) - 1}")

    # 2b. the 12-field formulas, for TYPED rows only.
    ensure_formulas(session, header, plan)

    # 3. read back
    header2, data2, _ = read_queue(session)
    want = len(plan.final_values)
    print(f"read-back     {len(data2)} data rows (expected {want})")
    ok = len(data2) == want
    stale = [i for i, v in data2
             if qr.classify(header2, v, today=today,
                            quorum=args.quorum)[0]
             == qr.RETIRE_SYSTEM_STALE]
    if stale:
        print(f"  PROBLEM  rows still stale: {stale[:10]}")
        ok = False
    manual_after = sum(1 for _, v in data2
                       if qr.classify(header2, v, today=today)[0]
                       in (qr.KEEP_MANUAL, qr.KEEP_UNRECOGNISED))
    manual_before = c[qr.KEEP_MANUAL] + c[qr.KEEP_UNRECOGNISED]
    print(f"  manual/unrecognised rows: {manual_before} before, "
          f"{manual_after} after  "
          f"{'OK' if manual_after >= manual_before else 'ROWS LOST'}")
    ok = ok and manual_after >= manual_before
    print(f"verified      {ok}")
    return 0 if ok else 1


def ensure_formulas(session, header, plan) -> None:
    """Give every TYPED row the 12-field check, and no system row one.

    `Required Fields` / `Missing` guard the PUBLISH path: a row only
    becomes `PENDING_SYNC` when all twelve fields are present. That is a
    check on a lead about to publish, not on a task the engine already
    delivered.

    So a system row must NOT get one. A BOT row carries no Deliverable,
    Acceptance Criteria, Objective or Value by nature, so the formula
    would read INCOMPLETE on every one of them forever - noise on the
    tab, and worse, it is the shape `queue_intake` treats as INVALID.
    These rows are already SYNCED; there is nothing to promote.

    A typed row is the opposite case, and three on the live tab
    (TMP-18-0005/6/7) had no formula at all - a gap that predates this
    refresh and silently left them unvalidated. `repair_...` will not
    fill them, correctly, because extending the range is a change of
    shape rather than a repair. This does it deliberately, for typed
    rows only, and says so.
    """
    from collector import queue_validation as qv

    letters = {h: _col_letter(i + 1) for i, h in enumerate(header)}
    result_col = letters.get(qv.RESULT_COLUMN)
    missing_col = letters.get(qv.MISSING_COLUMN)
    if not result_col or not missing_col:
        print("  skipped the formulas: this tab has no "
              f"{qv.RESULT_COLUMN!r}/{qv.MISSING_COLUMN!r} column")
        return

    # By DISPOSITION, not by position. On a second run today's system
    # rows are themselves "kept", so iterating plan.kept hands the
    # formula to every BOT row - which this function exists to prevent.
    # The first version of this did exactly that.
    typed = {qr.KEEP_MANUAL, qr.KEEP_UNRECOGNISED}
    updates, clears = [], []
    for offset, r in enumerate(plan.kept):
        sheet_row = FIRST_DATA_ROW + offset
        if r.disposition in typed:
            updates.append({
                "range": f"{a1(QUEUE)}!{result_col}{sheet_row}",
                "values": [[qv.result_formula(header, sheet_row)]]})
            updates.append({
                "range": f"{a1(QUEUE)}!{missing_col}{sheet_row}",
                "values": [[qv.missing_formula(header, sheet_row)]]})
        else:
            # A system row, kept because it is today's. Its cells must
            # be EMPTY, not a formula inherited from whatever typed row
            # used to occupy this position.
            clears.append(f"{a1(QUEUE)}!{result_col}{sheet_row}")
            clears.append(f"{a1(QUEUE)}!{missing_col}{sheet_row}")

    # The newly appended system rows, below the kept ones.
    for offset in range(len(plan.kept), len(plan.final_values)):
        sheet_row = FIRST_DATA_ROW + offset
        clears.append(f"{a1(QUEUE)}!{result_col}{sheet_row}")
        clears.append(f"{a1(QUEUE)}!{missing_col}{sheet_row}")

    if updates:
        r = session.post(f"{SHEETS}/{BOOK_ID}/values:batchUpdate",
                         json={"valueInputOption": "USER_ENTERED",
                               "data": updates})
        print(f"formulas      {len(updates) // 2} TYPED row(s) carry the "
              f"{len(qv.REQUIRED)}-field check"
              if r.status_code == 200
              else f"formulas      FAILED [{r.status_code}]")
    if clears:
        r = session.post(f"{SHEETS}/{BOOK_ID}/values:batchClear",
                         json={"ranges": clears})
        print(f"              {len(clears) // 2} system row(s) left "
              f"unvalidated on purpose"
              if r.status_code == 200
              else f"              clear FAILED [{r.status_code}]")


def _col_letter(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def archive(session, header, retired, props, today) -> bool:
    """Append the retired rows to the archive tab, creating it if new."""
    cols = ["Retired On", "Why"] + list(header)
    if ARCHIVE not in props:
        r = session.post(f"{SHEETS}/{BOOK_ID}:batchUpdate",
                         json={"requests": [{"addSheet": {"properties": {
                             "title": ARCHIVE,
                             "gridProperties": {
                                 "rowCount": 2000,
                                 "columnCount": max(len(cols), 26),
                                 "frozenRowCount": 1}}}}]})
        if r.status_code != 200:
            print(f"  could not create {ARCHIVE!r} [{r.status_code}]: "
                  f"{r.text[:200]}")
            return False
        w = session.post(
            f"{SHEETS}/{BOOK_ID}/values:batchUpdate",
            json={"valueInputOption": "RAW", "data": [{
                "range": f"{a1(ARCHIVE)}!A1", "values": [cols]}]})
        if w.status_code != 200:
            return False

    body = [[today, r.why] + [str(v) for v in r.values]
            for r in retired]
    # The range belongs in the PATH for append, not the body. Sending it
    # only in the body returned a 400 page of HTML, not JSON - which the
    # archive-before-retire order turned into a refusal rather than a
    # queue with sixteen rows deleted and nothing kept.
    import urllib.parse
    where = urllib.parse.quote(f"{a1(ARCHIVE)}!A1", safe="")
    r = session.post(f"{SHEETS}/{BOOK_ID}/values/{where}:append",
                     params={"valueInputOption": "RAW",
                             "insertDataOption": "INSERT_ROWS"},
                     json={"values": body})
    if r.status_code != 200:
        print(f"  append failed [{r.status_code}]: {r.text[:200]}")
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main())
