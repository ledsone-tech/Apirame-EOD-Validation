"""
Capture the day's EOD snapshot straight from the task database, no Claude.

Runs the same read-only queries that were run by hand through the MCP bridge
(04_Build/collector/mcp_snapshot_queries.sql) and saves
03_Data/mcp_snapshot_<work date>.json in the exact shape mcp_summary reads. It
also refreshes 03_Data/mywork_links.json (each person's My Work sheet id).

    python automation/capture_snapshot.py                 # work date chosen automatically
    python automation/capture_snapshot.py --date 2026-11-10

Work date when --date is not given: before 12:00 Sri Lanka time, the previous
working day (Monday to Friday; the morning run shows yesterday's closing
picture); from 12:00, today.

Needs the staging_ai connection script (see 09_Documentation/
SETUP_AND_DEPLOYMENT.md: EOD_OMC_CRED_FILE / EOD_SECRETS_DIR). Read-only: every
statement goes through collector.sources.assert_read_only.

Nothing is saved unless the result is complete and consistent (people found,
groups found, and the group task counts add up to an independent count). A
failed run leaves the previous file untouched. Messages never contain names,
hosts or passwords. Exit codes: 0 ok, 1 capture failed, 2 setup/usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKS_FILE = "mywork_links.json"
_SHEET_ID = re.compile(r"^[A-Za-z0-9_-]{20,100}$")

sys.path.insert(0, str(ROOT / "04_Build"))
from collector import checkpoints  # noqa: E402
from collector import mcp_summary, sources, team_config  # noqa: E402

#: The zone, the EOD deadline and the hour an automatic work date flips from
#: "yesterday's closing picture" to "today" all come from
#: `config/team18_pilot.json`. They were three literals here; a capture that
#: disagreed with the checkpoint about when 15:00 is would produce a
#: snapshot the checkpoint could not reconcile.
CFG = checkpoints.settings()
SL = CFG.tz
MORNING_CUTOFF = CFG.work_date_morning_cutoff
DEADLINE = CFG.eod_deadline


class CaptureError(RuntimeError):
    """A capture that must not be saved. The message is safe to show."""


# --------------------------------------------------------------------------
# Queries: kept identical to 04_Build/collector/mcp_snapshot_queries.sql (a
# test fails if they drift). <STAFF_USER_IDS> and <WORK_DATE> are filled in.
# --------------------------------------------------------------------------

BRIDGE_SQL = r"""
WITH m AS (
  SELECT ph_staff_user_id AS uid, staff_id, staff_name, match_basis,
         confirmed_at IS NOT NULL AS confirmed
    FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])),
e AS (
  SELECT staff_id, count(*) AS ev
    FROM staging_ai.person_board_event
   WHERE staff_id IN (SELECT staff_id FROM m)
   GROUP BY staff_id)
SELECT m.uid, m.staff_id, m.staff_name, m.match_basis, m.confirmed,
       coalesce(e.ev, 0) AS event_rows
  FROM m LEFT JOIN e USING (staff_id)
 ORDER BY m.uid
"""

# F-02/F-11: the event lookup below is bounded to the work date's 15:00 cutoff.
# Without that bound the LATERAL join took the person's latest event of all
# time, so a report for a past date absorbed events created after it and was
# not reproducible. The bound is "at or before the cutoff" rather than "on the
# work date", so that a claim carried forward from an earlier day survives.
# Keep this identical to mcp_snapshot_queries.sql: test_scheduled_run.py's
# test_queries_match_the_documented_sql_file compares them (it strips `--`
# comment lines from the .sql file only, so keep this SQL comment-free).
GROUPS_SQL = r"""
WITH s AS (
  SELECT staff_id FROM staging_ai.ph_holder_staff_map
   WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])),
sc AS (
  SELECT p.post_id, p.staff_id, p.close_note, p.closed_at, p.created_by,
         (p.created_at AT TIME ZONE '<TZ>')::date AS cd,
         (p.closed_at  AT TIME ZONE '<TZ>')::date AS xd
    FROM staging_ai.person_board_post p
   WHERE p.staff_id IN (SELECT staff_id FROM s)
     AND ((p.created_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
       OR (p.closed_at  AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
       OR ((p.created_at AT TIME ZONE '<TZ>')::date < DATE '<WORK_DATE>'
           AND p.closed_at IS NULL))),
ev AS (
  SELECT sc.*, l.event_id, l.progress, l.proof
    FROM sc LEFT JOIN LATERAL (
      SELECT e.event_id, e.progress, e.proof
        FROM staging_ai.person_board_event e
       WHERE e.item_id = 'BP-' || sc.post_id AND e.staff_id = sc.staff_id
         AND e.at < (DATE '<WORK_DATE>' + TIME '<EOD_CUTOFF>') AT TIME ZONE '<TZ>'
       ORDER BY e.at DESC LIMIT 1) l ON true),
g AS (
  SELECT staff_id,
         regexp_replace(left(coalesce(close_note,''),40), '[|\r\n]', ' ', 'g') AS np,
         (coalesce(close_note,'') ~* 'https?://')::int AS lk,
         (coalesce(close_note,'') ~* 'WITHDRAWN')::int AS wd,
         (coalesce(close_note,'') ~* 'REJECTED BY LEAD|LEAD_DECIDED REJECTED')::int AS rj,
         (coalesce(close_note,'') ~* 'LEAD_DECIDED APPROVED')::int AS ap,
         (closed_at IS NOT NULL)::int AS cl,
         (xd = DATE '<WORK_DATE>')::int AS ct,
         (coalesce(created_by,'') LIKE '%LEAD_REVIEW_MIRROR%')::int AS mi,
         (cd = DATE '<WORK_DATE>')::int AS asg,
         (event_id IS NOT NULL)::int AS he,
         regexp_replace(left(coalesce(progress,''),60), '[|\r\n]', ' ', 'g') AS pr,
         (coalesce(proof,'') <> '')::int AS hp,
         count(*) AS n
    FROM ev GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13)
SELECT concat_ws('|', staff_id, np, lk, wd, rj, ap, cl, ct, mi, asg, he, pr, hp, n) AS g
  FROM g ORDER BY staff_id, n DESC
"""

#: Independent total, used only to prove the group counts add up.
COUNT_SQL = r"""
WITH s AS (SELECT staff_id FROM staging_ai.ph_holder_staff_map WHERE ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[]))
SELECT count(*) AS tasks_in_scope FROM staging_ai.person_board_post p
 WHERE p.staff_id IN (SELECT staff_id FROM s)
   AND ((p.created_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR (p.closed_at AT TIME ZONE '<TZ>')::date = DATE '<WORK_DATE>'
     OR ((p.created_at AT TIME ZONE '<TZ>')::date < DATE '<WORK_DATE>' AND p.closed_at IS NULL))
"""

LINKS_SQL = r"""
SELECT m.ph_staff_user_id AS uid, l.sheet_id
  FROM staging_ai.ph_holder_staff_map m
  JOIN staging_ai.ph_sheet_link l ON l.kind = 'PERSON' AND l.ph_staff_id = m.staff_id
 WHERE m.ph_staff_user_id = ANY('{<STAFF_USER_IDS>}'::int[])
   AND coalesce(l.sheet_id, '') <> ''
 ORDER BY 1
"""


def fill(sql: str, uids: list[int], work_date: str) -> str:
    """Substitute the placeholders, after checking they are plain values.

    Four placeholders now: the two call-supplied ones (`<STAFF_USER_IDS>`,
    `<WORK_DATE>`) and the two configured windows (`<EOD_CUTOFF>`, `<TZ>`),
    which `collector.checkpoints.fill_windows` validates before it writes
    them in. The configured values are re-checked there rather than trusted
    because they end up as literals in the statement text - these queries
    are also pasted into a psql or MCP session by hand, where a bind
    parameter has nothing to bind to.
    """
    if not all(isinstance(u, int) for u in uids) or not uids:
        raise CaptureError("The team list is missing or invalid.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", work_date):
        raise CaptureError("The work date is not a valid date.")
    try:
        sql = checkpoints.fill_windows(sql, CFG)
    except checkpoints.CheckpointConfigError as exc:
        raise CaptureError(f"The configured windows are unusable: {exc}") from exc
    return (sql.replace("<STAFF_USER_IDS>", ",".join(str(u) for u in sorted(set(uids))))
               .replace("<WORK_DATE>", work_date).strip())


# --------------------------------------------------------------------------
# Work date (Monday to Friday; no holiday calendar)
# --------------------------------------------------------------------------


def previous_workday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def is_workday(d: date) -> bool:
    return d.weekday() < 5


def auto_work_date(now: datetime) -> date:
    """Morning: the previous working day's closing picture. Afternoon: today."""
    now = now.astimezone(SL)
    return previous_workday(now.date()) if now.time() < MORNING_CUTOFF else now.date()


# --------------------------------------------------------------------------
# Capture
# --------------------------------------------------------------------------


def _configured_uids() -> list[int]:
    teams = team_config.load_teams()
    return sorted({m.staff_user_id for t in teams.values() for m in t.members})


def _connect_failure(blocker: str | None) -> str:
    if blocker and "credential file not found" in blocker:
        return "Database credentials are not set up on this machine."
    return "The task database could not be reached."


def _is_permission_denied(exc: BaseException) -> bool:
    """True for a database 'permission denied' (SQLSTATE 42501 or its wording)."""
    if getattr(exc, "pgcode", None) == "42501":
        return True
    return "permission denied" in str(exc).lower()


def _previous_bridge_uids(work_date: str, root: Path) -> set[int] | None:
    """People mapped in the newest earlier snapshot, or None if there is none."""
    folder = root / "03_Data"
    earlier = sorted(p for p in folder.glob("mcp_snapshot_????-??-??.json")
                     if p.stem[len("mcp_snapshot_"):] < work_date)
    for path in reversed(earlier):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {int(b["uid"]) for b in data["bridge"]}
        except (OSError, ValueError, KeyError, TypeError):
            continue                       # unreadable file: try the one before
    return None


def _check_people_not_lost(bridge: list, uids: list[int], work_date: str,
                           root: Path) -> None:
    """A login that silently sees fewer rows raises no error, only wrong totals.

    Everyone mapped in the previous snapshot (and still configured) must still
    be mapped now; otherwise nothing is saved."""
    previous = _previous_bridge_uids(work_date, root)
    if previous is None:
        return
    lost = (previous & set(uids)) - {int(b["uid"]) for b in bridge}
    if lost:
        raise CaptureError(f"{len(lost)} people who were mapped in the previous "
                           "capture are missing now (a login that sees fewer rows?); "
                           "nothing was saved.")


def _limits(work_date: str, captured: datetime) -> list[str]:
    base = [
        "close notes truncated to 40 chars; link/withdrawn/rejected/approved are "
        "sent as flags so the closure rules read the same text",
        "column A truncated to 60 chars; the claim rules only read its start and "
        "its length above 40",
        "listing outcome checks (ledsone) were not run",
        "event timestamps were not pulled, so EOD timeliness is not computed",
    ]
    if work_date == f"{captured:%Y-%m-%d}":
        base.append("captured after the 15:00 Sri Lanka EOD deadline, so this is the "
                    "day's closing picture" if captured.time() >= DEADLINE else
                    "captured before the 15:00 Sri Lanka EOD deadline: the day is "
                    "incomplete")
    else:
        base.append(f"closing picture of an earlier work date ({work_date}), "
                    "captured on a later morning")
    return base


def capture(work_date: str, root: Path = ROOT, *, source=None, now=None,
            uids: list[int] | None = None) -> Path:
    """Run the queries and save the snapshot. Raises CaptureError, saves nothing."""
    now = (now or datetime.now(SL)).astimezone(SL)
    uids = uids if uids is not None else _configured_uids()
    src = source or sources.order_management_copy()
    if not src.connect():
        raise CaptureError(_connect_failure(getattr(src, "blocker", None)))
    try:
        try:
            bridge = src.query(fill(BRIDGE_SQL, uids, work_date))
            groups = [r["g"] for r in src.query(fill(GROUPS_SQL, uids, work_date))]
            total = int(src.scalar(fill(COUNT_SQL, uids, work_date)) or 0)
            links = src.query(fill(LINKS_SQL, uids, work_date))
        except CaptureError:
            raise
        except Exception as exc:                          # noqa: BLE001
            if _is_permission_denied(exc):
                raise CaptureError("The database login is not allowed to read the "
                                   "required tables; nothing was saved.") from exc
            raise CaptureError("A database query failed; nothing was saved.") from exc
    finally:
        src.close()

    if not bridge:
        raise CaptureError("The database returned no people for the configured "
                           "teams; nothing was saved.")
    if not groups:
        raise CaptureError("The database returned no tasks for the work date; "
                           "nothing was saved.")
    _check_people_not_lost(bridge, uids, work_date, root)

    snap = {
        "meta": {
            "work_date": work_date,
            "captured_at_sl": now.replace(microsecond=0).isoformat(),
            "captured_by": "read-only SELECT queries run directly by "
                           "automation/capture_snapshot.py (staging_ai)",
            "scope": "tasks created today, closed today, or carried forward open, "
                     f"for the staff mapped from the {len(uids)} configured PH team "
                     "members",
            "group_fields": "staff_id|close_note[:40]|has_link|withdrawn|"
                            "lead_rejected|lead_approved|closed|closed_today|"
                            "lead_mirror|assigned_today|has_own_event|"
                            "latest_own_progress[:60]|has_proof|n_tasks",
            "limits": _limits(work_date, now),
        },
        "bridge": [{"uid": int(b["uid"]), "staff_id": int(b["staff_id"]),
                    "staff_name": b["staff_name"], "match_basis": b["match_basis"],
                    "confirmed": bool(b["confirmed"]),
                    "event_rows": int(b["event_rows"])} for b in bridge],
        "groups": groups,
    }

    out = root / "03_Data" / f"mcp_snapshot_{work_date}.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    try:
        parsed = mcp_summary.parse_groups(mcp_summary.load_snapshot(tmp))
        counted = sum(g["n"] for g in parsed)
        if counted != total:
            raise CaptureError(f"The captured task counts do not add up "
                               f"({counted} vs {total}); nothing was saved.")
    except CaptureError:
        tmp.unlink(missing_ok=True)
        raise
    except (ValueError, KeyError, TypeError) as exc:
        tmp.unlink(missing_ok=True)
        raise CaptureError("The captured data was not in the expected shape; "
                           "nothing was saved.") from exc
    os.replace(tmp, out)

    good = {str(int(r["uid"])): r["sheet_id"] for r in links
            if isinstance(r.get("sheet_id"), str) and _SHEET_ID.match(r["sheet_id"])}
    if good:                       # an empty result never wipes the links file
        link_path = root / "03_Data" / LINKS_FILE
        link_path.write_text(json.dumps({
            "_note": "Each person's personal My Work spreadsheet id, keyed by PH "
                     "staff_user_id. Written by automation/capture_snapshot.py "
                     "from staging_ai.ph_sheet_link. Git-ignored.",
            "generated_on": f"{now:%Y-%m-%d}", "links": good}, indent=2),
            encoding="utf-8")
    capture.last = {"people": len(bridge), "groups": len(groups), "tasks": total,
                    "links": len(good)}
    return out


capture.last = {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--date", help="work date YYYY-MM-DD (default: automatic)")
    args = ap.parse_args(argv)
    now = datetime.now(SL)
    try:
        wd = date.fromisoformat(args.date) if args.date else auto_work_date(now)
    except ValueError:
        print("--date must look like 2026-11-10")
        return 2
    try:
        out = capture(f"{wd:%Y-%m-%d}", now=now)
    except CaptureError as exc:
        print(f"capture failed: {exc}")
        return 1
    c = capture.last
    print(f"captured work date {wd:%Y-%m-%d}: {c['people']} people, {c['groups']} groups, "
          f"{c['tasks']} tasks, {c['links']} My Work links -> {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
