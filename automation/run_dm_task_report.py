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


def collect(profile, work_date: str, staff_ids: list[int] | None,
            check_evidence: bool) -> dict:
    cfg = checkpoints.settings(team=profile.key, reload=True)
    out: dict = {"work_date": work_date, "team": profile.key,
                 "validated_at": datetime.now(cfg.tz).isoformat(
                     timespec="seconds")}

    roster = dm_roster.load(profile)
    members = [m for m in roster.members
               if staff_ids is None or m.staff_id in staff_ids]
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
    try:
        with dd.DmDashboardReader() as reader:
            known = {str(m.get("member_name", "")).strip().lower(): m
                     for m in reader.active_members()}
            for m in members:
                label = str(getattr(m, "label", "") or "").strip().lower()
                if label and label in known:
                    name = str(known[label]["member_name"])
                    eod_by_name[m.staff_id] = reader.report(name, work_date)
        eod_state = "OK"
    except Exception as exc:                                # noqa: BLE001
        eod_state = "SOURCE_UNAVAILABLE"
        out["eod_error"] = f"{type(exc).__name__}: {exc}"[:160]
    out["eod_state"] = eod_state

    # -- assemble one EmployeeDay per member ----------------------------
    by_staff: dict[int, list] = {}
    for p in posts:
        by_staff.setdefault(p.get("staff_id"), []).append(p)

    days: list[dtr.EmployeeDay] = []
    for m in members:
        mine = by_staff.get(m.staff_id, [])
        work_posts, _notices, _unknown = ds.split_posts(mine, profile=profile)
        held = [p for p in work_posts if ds.is_held_or_undelivered(p)]
        held_ids = {p["post_id"] for p in held}
        actionable = [p for p in work_posts if p["post_id"] not in held_ids]

        sheet = sheets_by_staff.get(m.staff_id)
        feed = sheet.read_state if sheet else "NO_SHEET"
        on_sheet = {t.bp_ref: t for t in (
            sheet.tasks if sheet and sheet.read_state == mw.READ_OK else ())}

        tasks = []
        for p in actionable:
            ref = f"BP-{p['post_id']}"
            st = on_sheet.get(ref)
            verified, review_note = _verified_of(reviews.get(ref))
            tasks.append(dtr.TaskFacts(
                task_id=ref,
                assigned_at=(p["created_at"].isoformat(timespec="seconds")
                             if p.get("created_at") else ""),
                description=p.get("text") or "",
                delivered=("YES" if st is not None else
                           ("NO" if feed == mw.READ_OK else dtr.NOT_VERIFIED)),
                mywork_status=(_status_of(st) if st is not None
                               else dtr.NOT_VERIFIED),
                mywork_note=(getattr(st, "note", "") or "") if st else "",
                proof_link=(getattr(st, "proof_link", "") or "") if st else "",
                verified_completed=verified, review_note=review_note))

        report = eod_by_name.get(m.staff_id)
        if eod_state != "OK":
            submitted, at = dtr.SOURCE_UNAVAILABLE, ""
            activities, evidence = [], []
        elif m.staff_id not in eod_by_name:
            submitted, at = dtr.IDENTITY_UNRESOLVED, ""
            activities, evidence = [], []
        elif report is None:
            submitted, at = "NO", ""
            activities, evidence = [], []
        else:
            submitted = "LEAVE" if report.is_leave else "YES"
            at = (report.submitted_at.isoformat(timespec="seconds")
                  if report.submitted_at else "")
            activities = [
                dtr.ActivityFacts(
                    index=t.index, description=t.description,
                    duration=(dd.format_minutes(t.minutes) or t.time_raw
                              or ""),
                    tier=" ".join(x for x in (t.tier_code,
                                              t.tier_description) if x))
                for t in report.tasks]
            evidence = [e.url for e in report.evidence]

        health = f"staging_ai {db_state}; My Work {feed}; DM Dashboard " \
                 f"{eod_state}"
        days.append(dtr.EmployeeDay(
            work_date=work_date, employee=m.label, staff_id=m.staff_id,
            tasks=tasks, activities=activities,
            eod_submitted=submitted, eod_submitted_at=at,
            evidence_urls=evidence,
            evidence_check=(dtr.NOT_CHECKED if not check_evidence
                            else "NOT CHECKED (--check-evidence not built)"),
            source_health=health,
            identity_state=(dtr.IDENTITY_UNRESOLVED
                            if submitted == dtr.IDENTITY_UNRESOLVED else ""),
            held_excluded=len(held),
            held_reason=("gate-held, closed on insert, never rendered to the "
                         "sheet" if held else ""),
            validated_at=out["validated_at"]))

    out["rows"] = dtr.build(dw.REPORT_HEADERS, days)
    out["days"] = days
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", required=True, help="business date YYYY-MM-DD")
    ap.add_argument("--staff-id", type=int, action="append", default=None,
                    help="limit to these staff ids (repeatable)")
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
    print("DM Dashboard     %s" % result["eod_state"])
    print("report rows      %d" % len(rows))
    by_type: dict[str, int] = {}
    for r in rows:
        by_type[r[-1]] = by_type.get(r[-1], 0) + 1
    for k in (dtr.SUMMARY, dtr.ASSIGNED_TASK, dtr.EOD_ACTIVITY):
        print("  %-16s %d" % (k, by_type.get(k, 0)))

    if not args.live:
        print("\nDRY RUN - nothing was sent to Google.")
        return 0

    book = gc.authorize().open_by_key(ds.operational_sheet_id(profile))
    writer = dwr.DmSheetWriter(book=book, profile=profile, dry_run=False)
    writer.write_block(dw.REPORT_TAB, rows, work_date=result["work_date"])
    print("\nwrote %s and verified it by read-back: %s"
          % (dw.REPORT_TAB, writer.read_back.get(dw.REPORT_TAB)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
