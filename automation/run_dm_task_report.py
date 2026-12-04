"""Build the readable task-wise DM report for a business date.

    python automation/run_dm_task_report.py --date 2026-11-24
    python automation/run_dm_task_report.py --date 2026-11-24 --staff-id 51
    python automation/run_dm_task_report.py --date 2026-11-24 --live

Why a separate runner and not another checkpoint
------------------------------------------------
`run_dm_checkpoint.py` reads TODAY against a pinned cutoff; that is what a
checkpoint is. This report has to be buildable for a PAST business date -
the pilot date is 24 November - and re-buildable without spending a run key
or disturbing a snapshot. So it takes `--date`, reads the same authorised
sources read-only, and writes one tab.

`--live` asks; `live_reporting_enabled` in the credential file outside the
repository permits. Dry run is the default.

What it reads, and what each source may conclude
------------------------------------------------
  A   `staging_ai.person_board_post` + `person_sheet_position` - the only
      assignment authority. Held and never-delivered posts are EXCLUDED
      from the workload and counted separately.
  A'  the employee's own My Work sheet - status, note and proof link, read
      from the sheet rather than from the database's claim about it.
  B   `staging_ai.completion_review` - the only source with a proof
      verdict. Nothing else may say a task was independently verified.
  D   `eod.daily_reports` on the DM Dashboard - what the employee says
      they did. A CLAIM source: it never raises an assigned-task count.

It issues no score, no PASS and no FAIL, and it writes no source system.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                       # noqa: E402
from collector import dm_dashboard_eod as dd            # noqa: E402
from collector import dm_roster                         # noqa: E402
from collector import dm_sources as ds                  # noqa: E402
from collector import dm_task_report as dtr             # noqa: E402
from collector import dm_workbook as dw                 # noqa: E402
from collector import dm_writer as dwr                  # noqa: E402
from collector import live_team18 as live               # noqa: E402
from collector import mywork_sheet as mw                # noqa: E402
from collector import sources as src                    # noqa: E402
from collector import team_profile as tp                # noqa: E402

import google_credentials as gc                         # noqa: E402

Q_REVIEW = """
SELECT item_id, proof_present, proof_is_link, proof_matches_task,
       proof_reachable, verdict
FROM staging_ai.completion_review
WHERE staff_id = %(staff_id)s AND claimed_at::date = %(work_date)s
"""


def _status_of(task) -> str:
    """The employee's own column A, mapped to the report's vocabulary.

    Read from column A only. Column I is the system's computed status and
    is NOT the employee speaking, so it is never used here.
    """
    raw = (getattr(task, "employee_update_raw", "") or "").strip().upper()
    if not raw:
        return dtr.NOT_VERIFIED
    if "BLOCK" in raw:
        return "BLOCKED"
    if "DONE" in raw or "100" in raw:
        return "DONE"
    return "PROGRESS"


def _verified_of(review: dict | None) -> tuple[str, str]:
    """Independent completion, and why it is or is not claimed.

    Only a `completion_review` row with a verdict that accepts completion
    AND a proof link that matches the task counts. Everything else is
    `NO`/`NOT VERIFIED` with the reason, because a reachable page shows an
    attribute exists now, not who changed it.
    """
    if review is None:
        return dtr.NOT_VERIFIED, dtr.R_NO_REVIEW
    verdict = str(review.get("verdict") or "").upper()
    ok = (verdict in ("COMPLETED_VERIFIED",)
          and bool(review.get("proof_is_link"))
          and bool(review.get("proof_matches_task")))
    return ("YES" if ok else "NO"), f"completion_review={verdict or 'NONE'}"


def _named(profile, members):
    """Replace placeholder labels with the directory's own names."""
    import dataclasses

    want = [m.staff_id for m in members
            if str(getattr(m, "label", "")).lower().startswith("staff ")]
    if not want:
        return members
    try:
        db = ds.connect(profile)
        if not db.connect(attempts=2):
            return members
        found = ds.display_names(db, want)
        db.close()
    except Exception:                                   # noqa: BLE001
        return members
    # `label` is derived from `employee`, so that is the field to set.
    return [dataclasses.replace(m, employee=found[m.staff_id])
            if m.staff_id in found else m for m in members]


def collect(profile, work_date: str, staff_ids: list[int] | None,
            check_evidence: bool) -> dict:
    cfg = checkpoints.settings(team=profile.key, reload=True)
    out: dict = {"work_date": work_date, "team": profile.key,
                 "validated_at": datetime.now(cfg.tz).isoformat(
                     timespec="seconds")}

    roster = dm_roster.load(profile)
    members = [m for m in roster.members
               if staff_ids is None or m.staff_id in staff_ids]
    # A member absent from the git-ignored sources file carries the label
    # `staff 24`, which is an id wearing a word. The employment directory
    # is read at RUN time so a real name reaches this team's own workbook
    # without any name being committed. It is a DISPLAY name: it confirms
    # no identity mapping and authorises nothing.
    members = _named(profile, members)
    out["members"] = len(members)

    # -- source A: assignments, read-only -------------------------------
    posts: list[dict] = []
    db_state = "NOT_CONFIGURED"
    reviews: dict[int, dict] = {}
    try:
        db = ds.connect(profile)
        if db.connect(attempts=2):
            db_state = "OK"
            posts = db.query(
                live.POSTS_IN_SCOPE_SQL,
                live.query_params(staff_ids=[m.staff_id for m in members],
                                  work_date=work_date, tz=cfg.timezone_name))
            for m in members:
                for r in db.query(Q_REVIEW, {"staff_id": m.staff_id,
                                             "work_date": work_date}):
                    reviews[str(r.get("item_id"))] = r
        else:
            db_state = "UNAVAILABLE"
        db.close()
    except ds.DmSourceError as exc:
        db_state = f"UNAVAILABLE: {exc}"[:120]
    out["db_state"] = db_state
    out["posts_in_scope"] = len(posts)
    out["completion_reviews"] = len(reviews)

    # -- source A': the employees' own sheets ---------------------------
    sheets_by_staff: dict[int, object] = {}
    try:
        # The same reader the checkpoints use, so a layout change or a
        # mid-refresh `Loading...` is classified identically here.
        sheets = live.read_mywork_live(gc.authorize(),
                                       ds.sources_for(roster))
    except Exception as exc:                                # noqa: BLE001
        sheets, out["sheet_error"] = [], f"{type(exc).__name__}: {exc}"[:160]
    for s in sheets:
        sheets_by_staff[s.staff_id] = s

    # -- source D: the DM Dashboard EOD ---------------------------------
    eod_state, eod_by_name = "NOT_READ", {}
    no_account: set = set()
    try:
        # The CONFIGURED name wins over the roster label, because the two
        # systems spell several people differently. It is still an EXACT
        # lookup: the config is where a human writes down what "exact"
        # means for each person, not a licence to match loosely.
        configured = ds.dashboard_names(profile)
        with dd.DmDashboardReader() as reader:
            known = {str(m.get("member_name", "")).strip().lower(): m
                     for m in reader.active_members()}
            for m in members:
                if m.staff_id in configured and not configured[m.staff_id]:
                    # Recorded as having no DM Dashboard account at all.
                    # Say that, rather than reporting our own matching as
                    # the gap.
                    no_account.add(m.staff_id)
                    continue
                wanted = (configured.get(m.staff_id)
                          or str(getattr(m, "label", "") or ""))
                key = wanted.strip().lower()
                if key and key in known:
                    name = str(known[key]["member_name"])
                    eod_by_name[m.staff_id] = reader.report(name, work_date)
        eod_state = "OK"
    except Exception as exc:                                # noqa: BLE001
        eod_state = "SOURCE_UNAVAILABLE"
        out["eod_error"] = f"{type(exc).__name__}: {exc}"[:160]
    # The DM Dashboard EOD has its OWN approved cutoff (17:55), not the
    # 15:00 My Work deadline: DM people file in the evening, and judging
    # a 17:49 submission against 15:00 would call ten compliant people
    # late.
    out["eod_cutoff_at"] = "%s %s" % (work_date, cfg.dashboard_eod_cutoff)
    out["eod_state"] = eod_state
    out["no_dashboard_account"] = sorted(no_account)

    # -- source E: the ledsone warehouse, for evidence resolution -------
    # OPTIONAL. Without it the evidence is still parsed and associated
    # and every state says NOT_VERIFIABLE_NO_RESOLVER; it never reads as
    # a clean check that did not happen.
    led, led_state = None, "NOT_CONFIGURED"
    try:
        led = src.ledsone()
        led_state = "OK" if led.connect(timeout=25) else (
            "UNAVAILABLE: %s" % (led.blocker or "")[:90])
        if led_state != "OK":
            led = None
    except Exception as exc:                            # noqa: BLE001
        led, led_state = None, f"UNAVAILABLE: {type(exc).__name__}"
    out["ledsone_state"] = led_state

    # -- assemble one EmployeeDay per member ----------------------------
    # The assembly lives in `collector.dm_task_report` so the 17:55
    # checkpoint can build the same rows from data it has ALREADY read,
    # rather than querying the sources a second time.
    days = dtr.assemble_days(
        work_date=work_date, members=members, posts=posts,
        sheets_by_staff=sheets_by_staff, reports_by_staff=eod_by_name,
        no_account=no_account,
        reviews_by_item=reviews,
        split_posts=lambda rows: ds.split_posts(rows, profile=profile),
        is_held=ds.is_held_or_undelivered, read_ok=mw.READ_OK,
        eod_state=eod_state, db_state=db_state,
        validated_at=out["validated_at"], format_minutes=dd.format_minutes,
        evidence_query=(led.query if led is not None else None))

    if led is not None:
        led.close()

    out["rows"] = dtr.build(dw.REPORT_HEADERS, days)
    out["days"] = days
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", required=True, help="business date YYYY-MM-DD")
    ap.add_argument("--staff-id", type=int, action="append", default=None,
                    help="limit to these staff ids (repeatable)")
    ap.add_argument("--tab", default=None,
                    help="which tab to write: the any-date report by "
                         "default; dm_dashboard or 'EOD Summary' for one "
                         "side alone; 'both' to write the assigned tasks "
                         "and the reported EOD to their own tabs")
    ap.add_argument("--live", action="store_true",
                    help="write the tab; without it nothing is sent")
    ap.add_argument("--check-evidence", action="store_true",
                    help="not implemented: proof fetching is not built here")
    args = ap.parse_args(argv)

    try:
        date.fromisoformat(args.date)
    except ValueError:
        print("--date must be YYYY-MM-DD", file=sys.stderr)
        return 2

    profile = tp.DM
    result = collect(profile, args.date, args.staff_id, args.check_evidence)
    rows = result["rows"]

    print("work date        %s" % result["work_date"])
    print("members          %d" % result["members"])
    print("staging_ai       %s  (%d posts in scope, %d completion reviews)"
          % (result["db_state"], result["posts_in_scope"],
             result["completion_reviews"]))
    print("DM Dashboard     %s  (%d with no account there)"
          % (result["eod_state"],
             len(result.get("no_dashboard_account", []))))
    print("ledsone          %s" % result.get("ledsone_state"))
    print("report rows      %d" % len(rows))
    by_type: dict[str, int] = {}
    for r in rows:
        by_type[r[-1]] = by_type.get(r[-1], 0) + 1
    for k in (dtr.SUMMARY, dtr.ASSIGNED_TASK, dtr.EOD_ACTIVITY):
        print("  %-16s %d" % (k, by_type.get(k, 0)))

    if not args.live:
        print("\nDRY RUN - nothing was sent to Google.")
        return 0

    # Retried: `open_by_key` fetches workbook metadata, which is a READ
    # against the per-minute quota. See the note in run_dm_checkpoint.py.
    book = dwr.retry(lambda: gc.authorize().open_by_key(
        ds.operational_sheet_id(profile)))
    writer = dwr.DmSheetWriter(book=book, profile=profile, dry_run=False)
    # `--tab` so a date the 17:55 sweep did not run for can be back-filled
    # into `dm_dashboard`, which is otherwise written only by that sweep
    # and only for today. Restricted to the two tabs that carry these 25
    # columns: anything else would write the wrong shape.
    tab = args.tab or dw.REPORT_TAB
    allowed = (dw.REPORT_TAB, dw.DASHBOARD_TAB, dw.EOD_SUMMARY_TAB, "both")
    if tab not in allowed:
        print("--tab must be one of %s, not %r" % (allowed, tab),
              file=sys.stderr)
        return 2

    # `both` writes the day to the two tabs it belongs on, split by what
    # each row IS. One tab carrying assigned tasks, reported activities
    # and summary lines together is what nobody could read.
    # Each tab has its OWN shape now, not a filtered view of one wide
    # table. `DM EOD Summary` carries Team 18's EOD Summary columns and
    # `dm_dashboard` eleven plain ones, because a lead who knows the
    # Team 18 workbook should not meet a different sheet here.
    days = result["days"]
    cut = result.get("eod_cutoff_at", "")
    built = {
        dw.REPORT_TAB: lambda: rows,
        dw.EOD_SUMMARY_TAB: lambda: dtr.summary_rows(
            dw.EOD_SUMMARY_HEADERS, days, cutoff_at=cut,
            basis="run_dm_task_report --date %s" % result["work_date"]),
        dw.DASHBOARD_TAB: lambda: dtr.dashboard_rows(
            dw.DASHBOARD_HEADERS, days),
    }
    names = ((dw.EOD_SUMMARY_TAB, dw.DASHBOARD_TAB) if tab == "both"
             else (tab,))

    for name in names:
        part = built[name]()
        if dw.spec(name).append_only:
            # Keyed on `<work date>:<staff id>`, so a re-run of the same
            # date CORRECTS those rows rather than adding a twin. This
            # is Team 18's behaviour for the same tab.
            n = writer.append_rows(name, part)
            print("appended %-25s %3d of %d rows were new" % (name, n,
                                                              len(part)))
        else:
            writer.write_block(name, part, work_date=result["work_date"])
            print("wrote %-28s %3d rows, read-back %s"
                  % (name, len(part), writer.read_back.get(name)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
