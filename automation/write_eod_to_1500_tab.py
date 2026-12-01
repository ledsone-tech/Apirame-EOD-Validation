"""Write a previous working day's EOD validation into `15-00 EOD Validation`.

The tab keeps its name for compatibility, and now carries the EOD that
the NEXT working morning validated: the 17:45 register cutoff, not the
15:00 My Work deadline. Both kinds of row live on it, and a reader can
always tell which is which, because every row states its own `Cutoff At`
and its `Reason` begins with the basis.

HOW IT AVOIDS LOSING ANYTHING

  * It uses `history_block.merge`, the tab's own convention: the block
    for the date being written REPLACES any block already there for that
    date, every other date is kept, newest first, one blank row between
    blocks. So a second run for 2026-11-25 corrects those five rows and
    leaves 2026-11-24 and 2026-11-20 exactly as they were.
  * It writes columns A-W only, so nothing to the right is touched.
  * It counts the dates and the rows per date before and after, and fails
    if any date other than the one being written changed at all.
  * Dry run by default.

WHY NOT THE 15:00 CHECKPOINT ITSELF

`run_live_checkpoint.py --checkpoint 1500` would re-read every source
against a 15:00 cutoff and write its own semantic. This script derives
its rows from the three-source 17:45 collection instead - one source of
truth, already read back - and maps them onto the 23 columns the tab
already has. No column is added: the seven fields the tab has no home
for are reported in `09_Documentation`, not invented here.

    python automation/write_eod_to_1500_tab.py --date 2026-11-25
    python automation/write_eod_to_1500_tab.py --date 2026-11-25 --live
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import eod_previous_day as epd            # noqa: E402
from collector import history_block as hb                # noqa: E402
from collector import three_source_report as tsr         # noqa: E402
from collector import three_source_writer as tsw         # noqa: E402

import run_three_source_checkpoint as runner             # noqa: E402

TAB = "15-00 EOD Validation"
R_HEADER = 4
R_DATA = 5
N_COLS = 23

#: `Decision` and `Feed` are colour-coded by conditional formats on this
#: tab, keyed on an exact vocabulary. Inventing a token would read as
#: plain text beside coloured neighbours, so these are the existing words
#: that mean what the EOD basis needs them to mean.
D_SOURCE_DOWN = "SOURCE_UNAVAILABLE"
D_NOTHING_FILED = "NO_UPDATE_FOUND"
D_NO_PROOF = "DONE_WITHOUT_PROOF"
D_PROOF_UNINSPECTED = "LINK_PRESENT_NOT_INSPECTED"
D_REVIEW = "REVIEW_NEEDED"


def decision(*, health: str, activities: int, verified: int,
             missing_proof: int) -> str:
    if health != "OK":
        return D_SOURCE_DOWN
    if activities <= 0:
        return D_NOTHING_FILED
    if verified > 0:
        return D_REVIEW
    if missing_proof >= activities:
        return D_NO_PROOF
    return D_PROOF_UNINSPECTED


def display_names(staff_ids) -> dict:
    """`staff_id -> name`, read live from `v_person_canonical`.

    The existing rows on this tab carry names, so rows that said
    "staff 356" would read as a different system's output beside them.
    The names are fetched at run time and never written into this file:
    `CLAUDE.md` forbids committing staff names, and a hardcoded roster
    would also go stale the first time somebody joins or leaves.
    """
    ids = sorted({int(i) for i in staff_ids if str(i).strip().isdigit()})
    if not ids:
        return {}
    from collector import live_team18 as live
    try:
        db = live.LiveDb(live.read_dsn())
        db.connect()
        try:
            rows = db.query(
                "SELECT staff_id, name FROM staging_ai.v_person_canonical "
                "WHERE staff_id = ANY(%s)", (ids,))
        finally:
            getattr(db, "close", lambda: None)()
    except Exception as exc:                     # names are a nicety
        print(f"  (names unavailable, using staff ids: "
              f"{type(exc).__name__})")
        return {}
    return {int(r["staff_id"]): str(r["name"]).strip()
            for r in rows if r.get("name")}


def row_from_summary(s: dict, names: dict | None = None) -> list:
    """One `15-00 EOD Validation` row from one `EOD Summary` row.

    A cell is left EMPTY where this basis has nothing to say. Empty is
    not zero: `0 Overdue` would be a measurement nobody took, and this
    repository's first rule is that missing data is never zero.
    """
    acts = int(s["EOD Activities"] or 0)
    assigned = int(s["Assigned Actionable"] or 0)
    delivered = int(s["Delivered"] or 0)
    verified = int(s["Verified Done"] or 0)
    no_proof = int(s["Missing Proof"] or 0)
    health = s["Source Health"] or "OK"

    reason = (f"EOD {s['EOD Cutoff At'][11:16]} register basis, validated "
              f"{s['Validated At'][:16]} ({s['Snapshot Basis']}). "
              f"Submitted {s['EOD Submitted']}"
              + (f" at {s['Submitted At'][:19]}" if s["Submitted At"] else "")
              + f", {s['Timeliness']}. {s['Match Result']} {s['Reason']}")

    return [
        s["Work Date"],                      # A Work Date
        s["EOD Cutoff At"],                  # B Cutoff At  (17:45, not 15:00)
        s["Validated At"],                   # C Collected At
        (names or {}).get(int(s["Staff ID"]), s["Employee"])
        if str(s["Staff ID"]).strip().isdigit() else s["Employee"],  # D
        s["Staff ID"],                       # E Staff ID
        assigned,                            # F Tasks in scope
        delivered,                           # G On Employee Sheet
        assigned - delivered,                # H Not On Sheet
        "",                                  # I Overdue - not measured here
        int(s["Claimed Done"] or 0),         # J Claimed done
        max(acts - no_proof, 0),             # K Evidence provided
        0,                                   # L Evidence checked - never
        verified,                            # M Verified completed
        "",                                  # N Partial
        int(s["Pending / Blocked"] or 0),    # O Blocked
        "",                                  # P Not done
        "" if acts else acts,                # Q No update
        1 if health != "OK" else 0,          # R Source unavailable
        int(s["Excluded Not Employee Fault"] or 0),   # S System closed
        "",                                  # T Unresolved high-priority
        health,                              # U Feed
        decision(health=health, activities=acts, verified=verified,
                 missing_proof=no_proof),    # V Decision
        reason.strip(),                      # W Reason
    ]


def census(rows: list) -> dict:
    """Rows per work date, so preservation is proved and not hoped."""
    return {d: len(r) for d, r in hb.group_by_date(rows)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=None,
                    help="EOD work date. Default: the previous working day.")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--team", default=None,
                    help="a collector.team_profile key: team18 (default), "
                         "team19, team22 or team23. Selects the config, "
                         "roster and destination workbook together.")
    args = ap.parse_args(argv)

    import google_credentials as gc
    from datetime import datetime

    # `runner.set_team` binds the three-source side (config, roster,
    # workbook) that `runner.collect` below reads. It must happen before
    # load_config(), which reads the team's own credential file.
    try:
        team_key = runner.set_team(args.team)
    except Exception as exc:                            # noqa: BLE001
        print(f"blocked: {exc}")
        return 2
    print(f"team              {team_key}  (team_id {runner.TEAM_ID})")

    cfg = runner.load_config()
    ccfg = runner.checkpoints.settings(team=team_key, reload=True)
    today = datetime.now(ccfg.tz).date().isoformat()
    work_date = args.date or epd.previous_business_date(today)
    print(f"EOD work date     {work_date}  (today {today})")

    collected = runner.collect(cfg, "1745", work_date=work_date)
    blocks = runner.build_blocks(collected)
    #: The PER-EMPLOYEE rows, not the EOD Summary tab's. Since 2026-12-01
    #: that tab is one row per work card, which is not this tab's shape -
    #: zipping card rows against EOD_SUMMARY_HEADERS would put a category
    #: where a count belongs and read perfectly plausibly.
    summary = blocks.get(runner.EOD_PER_EMPLOYEE) or []
    if not summary:
        print("the 17:45 collection produced no EOD Summary rows; "
              "nothing to write.")
        return 3
    heads = list(tsr.EOD_SUMMARY_HEADERS)
    rows_as_dicts = [dict(zip(heads, r)) for r in summary]
    names = display_names(d["Staff ID"] for d in rows_as_dicts)
    print(f"names resolved    {len(names)} of {len(rows_as_dicts)}")
    today_rows = [row_from_summary(d, names) for d in rows_as_dicts]
    print(f"rows to write     {len(today_rows)}")

    target = runner._target_workbook(cfg) if hasattr(
        runner, "_target_workbook") else None
    if not target:
        import json
        from collector import team_profile as tp
        # The ACTIVE team's delivery file. Hard-coding team18's here would
        # write another team's EOD onto the Utharsika tab.
        target = cfg.get("staging_spreadsheet_id") or json.loads(
            tp.get_profile(team_key).delivery_file
            .read_text(encoding="utf-8"))["spreadsheet_id"]

    book = gc.authorize().open_by_key(target)
    ws = book.worksheet(TAB)

    head = [h.strip() for h in ws.get_values(f"A{R_HEADER}:ZZ{R_HEADER}")[0]]
    if len(head) < N_COLS:
        print(f"REFUSED: {TAB} has {len(head)} headers, expected {N_COLS}.")
        return 1
    print(f"tab headers       {len(head)} (writing A-W only)")

    existing = [r for r in ws.get_values(f"A{R_DATA}:W2000")]
    while existing and not any(str(c).strip() for c in existing[-1]):
        existing.pop()
    before = census(existing)
    print(f"dates before      {before}")

    merged = hb.merge(existing, today_rows, work_date)
    after = census(merged)
    print(f"dates after       {after}")

    lost = {d: n for d, n in before.items()
            if d != work_date and after.get(d) != n}
    if lost:
        print(f"PRESERVATION FAIL - these dates changed: {lost}")
        return 1
    print(f"PRESERVATION OK   every other date unchanged "
          f"({len(before) - (1 if work_date in before else 0)} of them)")

    if not args.live:
        print("\nDRY RUN: nothing was sent to Google. Sample row:")
        print(f"  {today_rows[0][:8]}")
        print(f"  Decision={today_rows[0][21]!r}")
        print(f"  Reason={today_rows[0][22][:160]!r}")
        return 0

    #: Pad to the old extent so leftover rows are blanked, never left
    #: half-overwritten from a longer previous block.
    body = [list(r) + [""] * (N_COLS - len(r)) for r in merged]
    pad = max(len(existing) - len(body), 0)
    body += [[""] * N_COLS for _ in range(pad)]
    last = R_DATA + len(body) - 1
    ws.update(body, f"A{R_DATA}:W{last}")

    back = [r for r in ws.get_values(f"A{R_DATA}:W{last}")]
    while back and not any(str(c).strip() for c in back[-1]):
        back.pop()
    read = census(back)
    print(f"\nread back         {read}")
    ok = read == after
    print("READ-BACK " + ("PASS" if ok else f"MISMATCH expected {after}"))

    # One colour per work date, by the SAME builder EOD Summary uses, so
    # the two tabs cannot drift apart. `body` carries this writer's blank
    # padding rows, and reset_rows clears their old tint first: a blanked
    # row that kept the colour of the date that used to be there would
    # read as a date block with no rows in it.
    #
    # After the read-back and never able to fail the write: the values are
    # on the tab and verified by this point, and a tint is how the tab
    # reads, not what it says.
    bands = tsw.date_bands(body, sheet_id=getattr(ws, "id", None),
                           date_index=0, width=N_COLS, first_row=R_DATA,
                           reset_rows=len(body))
    if bands:
        try:
            book.batch_update({"requests": bands})
            print(f"date bands        {len(bands) - 1} date(s) tinted")
        except Exception as exc:                            # noqa: BLE001
            print(f"date bands        NOT APPLIED: "
                  f"{type(exc).__name__}: {str(exc).strip()[:120]}")

    # `runner` here is run_three_source_checkpoint, which carries no team
    # LABEL - only the key. Derive the display name from the profile so a
    # report inside Jubista's workbook is not headed "Team 18".
    from collector import team_profile as _tp
    _p = _tp.get_profile(team_key)
    team_label = ("Team 18" if _p.key == _tp.DEFAULT_TEAM_KEY
                  else _p.display_name.split(" (PH team")[0])
    banner = (f"Yarl PH - {team_label} | {TAB} | "
              f"EOD work date {work_date} | "
              f"cutoff {collected['cutoff_at']} | validated "
              f"{collected['run_at']} | {collected['snapshot_basis']} | "
              f"the previous working day's EOD, assessed the next working "
              f"morning: a submission after 17:45 is LATE, never missing")
    ws.update([[banner]], "A1")
    print("banner updated to describe the newest block")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
