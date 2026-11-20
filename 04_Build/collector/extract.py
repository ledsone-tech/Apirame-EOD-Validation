"""
Yarl PH EOD Validation - read-only collector and validation run.

Produces data/dataset_<work_date>.json: every figure the dashboard shows,
each carrying the source identifiers it came from. The web app renders
this file and computes nothing of its own, so any number on screen can be
traced back to a source row.

Usage
    python -m collector.extract                 # default team, today
    python -m collector.extract --date 2026-11-04
    python -m collector.extract --team 19       # any team in config/teams.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, time, timedelta
from pathlib import Path

from . import checkpoints, rules, sources, team_config, verify_listing
from .rules import SL

#: collector/ lives at <project>/04_Build/collector, so the project root
#: is two levels up and the Mini-AIOS data folder is <project>/03_Data.
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "03_Data"
VALIDATION = ROOT / "05_Validation"
EVIDENCE = ROOT / "07_Evidence"


# ---------------------------------------------------------------------------
# SQL (read-only)
# ---------------------------------------------------------------------------

Q_IDENTITY = """
SELECT ph_employee_id, ph_employee_name, ph_staff_user_id, staff_id,
       staff_name, phase_id, match_basis, confirmed_by, confirmed_at
  FROM staging_ai.ph_holder_staff_map
 WHERE ph_staff_user_id = ANY(%(staff_user_ids)s::int[])
"""

Q_SUBTEAM = """
SELECT staff_id, department, sub_team, lead_staff_id, source,
       set_at, confirmed_by, confirmed_at
  FROM staging_ai.sub_team_member
 WHERE sub_team = %(team_name)s
"""

Q_TASKS = """
SELECT p.post_id,
       'BP-' || p.post_id            AS source_ref,
       p.staff_id,
       p.priority,
       p.text,
       p.detail,
       p.due_on,
       p.created_at,
       p.created_by,
       p.owner_bot,
       p.closed_at,
       p.close_note,
       p.objective,
       p.value_kind,
       (p.created_at AT TIME ZONE 'Asia/Colombo')::date AS created_day_sl,
       (p.closed_at  AT TIME ZONE 'Asia/Colombo')::date AS closed_day_sl
  FROM staging_ai.person_board_post p
 WHERE p.staff_id = ANY(%(staff_ids)s::int[])
   AND (
         (p.created_at AT TIME ZONE 'Asia/Colombo')::date = %(work_date)s
      OR (p.closed_at  AT TIME ZONE 'Asia/Colombo')::date = %(work_date)s
      OR ((p.created_at AT TIME ZONE 'Asia/Colombo')::date < %(work_date)s
          AND p.closed_at IS NULL)
       )
 ORDER BY p.staff_id, p.post_id
"""

Q_EVENTS = """
SELECT e.event_id, e.staff_id, e.item_id, e.progress, e.note, e.proof,
       e.lead_comment, e.stl_comment, e.action, e.at
  FROM staging_ai.person_board_event e
 WHERE e.item_id = ANY(%(refs)s::text[])
 ORDER BY e.item_id, e.at
"""

Q_ALIGNMENT = """
SELECT day_sl, staff_id, name, department, tasks_allocated,
       completed_with_proof, done_no_proof, progressed, blocked,
       not_updated, due_today_not_updated, snapshot_at
  FROM staging_ai.eod_task_alignment_daily
 WHERE staff_id = ANY(%(staff_ids)s::int[])
   AND day_sl >= %(from_date)s
 ORDER BY day_sl DESC, staff_id
"""

Q_EOD_DAILY = """
SELECT day_sl, staff_id, name, items, updated, done_with_proof, blocked,
       lead_comments, score, basis, sent_code
  FROM staging_ai.person_eod_daily
 WHERE staff_id = ANY(%(staff_ids)s::int[])
   AND day_sl >= %(from_date)s
 ORDER BY day_sl DESC, staff_id
"""

Q_COMPLETION_REVIEW = """
SELECT count(*) AS rows_for_team
  FROM staging_ai.completion_review
 WHERE staff_id = ANY(%(staff_ids)s::int[])
"""

Q_CR_SCALE = """
SELECT verdict, count(*) AS n, min(score) AS min_score, max(score) AS max_score
  FROM staging_ai.completion_review
 GROUP BY verdict
 ORDER BY n DESC
"""

Q_ORPHAN_EVENTS = """
SELECT count(*) AS orphans
  FROM staging_ai.person_board_event e
 WHERE NOT EXISTS (SELECT 1 FROM staging_ai.person_board_post p
                    WHERE 'BP-' || p.post_id = e.item_id)
"""

Q_CA_PUSH = "SELECT count(*) AS rows FROM staging_ai.ca_result_push"

Q_CA_WATCH = """
SELECT checked_at, step, ok, detail
  FROM staging_ai.ca_link_watch
 ORDER BY checked_at DESC
 LIMIT 1
"""

#: The deadline and the pilot lead are configuration, not assumptions.
Q_ENGINE_CONFIG = """
SELECT config_key, config_value, updated_at, note
  FROM staging_ai.engine_config
 WHERE config_key = ANY(%(keys)s::text[])
 ORDER BY config_key
"""

Q_ROSTER_EXCLUSION = """
SELECT staff_id, name, reason_code, reason
  FROM staging_ai.eod_roster_exclusion
 WHERE staff_id = ANY(%(staff_ids)s::int[])
"""

#: Health of the EOD jobs that produce the evidence this report depends on.
Q_JOB_HEALTH = """
SELECT j.job_id, j.enabled,
       j.window_from_sl::text AS window_from_sl,
       j.window_to_sl::text   AS window_to_sl,
       j.last_run_at,
       count(l.run_id)                                        AS runs_since,
       count(*) FILTER (WHERE l.run_id IS NOT NULL
                          AND l.status IS DISTINCT FROM 'OK') AS failed_runs,
       max(l.started_at)                                      AS last_logged_at
  FROM staging_ai.job_registry j
  LEFT JOIN staging_ai.job_run_log l
         ON l.job_id = j.job_id AND l.started_at >= %(since)s
 WHERE j.job_id = ANY(%(ids)s::text[])
 GROUP BY j.job_id, j.enabled, j.window_from_sl, j.window_to_sl, j.last_run_at
 ORDER BY j.job_id
"""

#: Morning list-check and sub-team-check results for the pilot lead.
Q_BOT_AUDIT = """
SELECT audit_date, check_id, scope, measured, verdict, detail, run_at
  FROM staging_ai.eod_bot_audit_result
 WHERE scope = ANY(%(scopes)s::text[]) AND audit_date >= %(since_date)s
 ORDER BY audit_date DESC, check_id
"""

EOD_JOBS_WATCHED = [
    "EOD_LIST_CHECK", "LEAVE_MIRROR", "EOD_SUBTEAM_CHECK_1514",
    "EOD_SCORE_1540", "MYWORK_SCORE_1605", "EOD_SCORE_CHECK_1610",
    "EOD_DAY_MARK_1510",
]

#: Sheet-sync health per member: proves the Sheet->Postgres feed is reading
#: each member's sheet, so an absence of updates is a submission gap, not an
#: unread sheet (see POSTGRES_TASK_AND_UPDATE_DATA_CONTRACT.md section 4).
Q_SHEET_STATE = """
SELECT staff_id, read_state, last_read_status, last_read_at, last_ok_at,
       down_since
  FROM staging_ai.mywork_sheet_state
 WHERE staff_id = ANY(%(staff_ids)s::int[])
"""

Q_DAY_RECORD = """
SELECT staff_id, name, status, proof_ref
  FROM staging_ai.v_mywork_day_record
 WHERE staff_id = ANY(%(staff_ids)s::int[]) AND day_sl = %(work_date)s
"""

Q_DAY_RECORD_TOTAL = """
SELECT count(*) AS submitters
  FROM staging_ai.v_mywork_day_record
 WHERE day_sl = %(work_date)s
"""


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def _jsonable(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _clean(rows):
    return [{k: _jsonable(v) for k, v in row.items()} for row in rows]


def build_roster(omc, team) -> tuple[list[dict], list[dict]]:
    """Reconcile the team's PH Dashboard roster with the staff_id namespace."""
    ph_roster = [{"alloc_name": m.name, "staff_user_id": m.staff_user_id,
                  "alloc_emp_id": m.alloc_emp_id, "is_lead": m.is_lead}
                 for m in team.members]
    staff_user_ids = [r["staff_user_id"] for r in ph_roster]

    identity = {r["ph_staff_user_id"]: r
                for r in omc.query(Q_IDENTITY,
                                   {"staff_user_ids": staff_user_ids})}
    # A team whose sub_team name is not configured cannot be checked against
    # sub_team_member; that is reported, never read as "absent".
    subteam = ({r["staff_id"]: r
                for r in omc.query(Q_SUBTEAM, {"team_name": team.sub_team})}
               if team.sub_team else {})

    roster, exceptions = [], []
    for entry in ph_roster:
        suid = entry["staff_user_id"]
        ident = identity.get(suid)

        if ident is None:
            exceptions.append({
                "employee": entry["alloc_name"], "staff_user_id": suid,
                "issue": "NO_STAFF_ID_BRIDGE",
                "detail": ("no staging_ai.ph_holder_staff_map row maps this "
                           "PH staffUserId to a staff_id"),
            })
            roster.append({
                "name": entry["alloc_name"], "staff_user_id": suid,
                "staff_id": None, "is_lead": entry["is_lead"],
                "mapping_status": "UNMAPPED",
                "team_membership": "PH_DASHBOARD_ONLY",
            })
            continue

        staff_id = ident["staff_id"]
        member = subteam.get(staff_id)

        if not team.sub_team:
            membership = "SUB_TEAM_NOT_CONFIGURED"
        elif entry["is_lead"]:
            membership = "LEAD (referenced as sub_team_member.lead_staff_id)"
        elif member is not None:
            membership = "MEMBER (sub_team_member row present)"
        else:
            membership = "NOT_IN_SUB_TEAM_MEMBER"
            exceptions.append({
                "employee": entry["alloc_name"], "staff_id": staff_id,
                "issue": "MISSING_SUB_TEAM_ROW",
                "detail": ("present in the PH Dashboard team but absent from "
                           "staging_ai.sub_team_member"),
            })

        basis = ident["match_basis"] or ""
        if ident["confirmed_at"] is None:
            mapping_status = "DERIVED_NOT_CONFIRMED"
            exceptions.append({
                "employee": entry["alloc_name"], "staff_id": staff_id,
                "issue": "MAPPING_NOT_SIGNED_OFF",
                "detail": (f"match_basis={basis!r} but confirmed_by and "
                           "confirmed_at are NULL - no human sign-off"),
            })
        else:
            mapping_status = "CONFIRMED"

        if "NAME_NEAR" in basis or "DIRECTORY" in basis:
            exceptions.append({
                "employee": entry["alloc_name"], "staff_id": staff_id,
                "issue": "WEAK_MATCH_BASIS",
                "detail": f"identity resolved only by {basis!r}",
            })

        roster.append({
            "name": entry["alloc_name"],
            "staff_name": ident["staff_name"],
            "staff_user_id": suid,
            "staff_id": staff_id,
            "ph_employee_id": ident["ph_employee_id"],
            "alloc_emp_id": entry["alloc_emp_id"],
            "is_lead": entry["is_lead"],
            "match_basis": basis,
            "mapping_status": mapping_status,
            "team_membership": membership,
            "subteam_source": member["source"] if member else None,
            "handover_id_agrees": (
                staff_id in team.expected_staff_ids
                if team.expected_staff_ids else None),
        })

    return roster, exceptions


def _team_slice(slice_data, team) -> dict:
    """The part of the manual PH Dashboard slice that belongs to `team`.

    The slice is a point-in-time capture and may not cover this team at all.
    `covered` says so, so the caller reports NOT VERIFIED instead of zeros.
    """
    uids = set(team.staff_user_ids)
    names = {m.name.lower() for m in team.members}
    lcd = slice_data["listing_change_detection"]
    zsar = slice_data["zsar_actor_linked_activity"]
    return {
        "covered": any(r.get("team_id") == team.team_id
                       for r in slice_data["roster"]),
        "listing_change_detection": {
            **lcd,
            "aggregates": [a for a in lcd["aggregates"]
                           if a["staff_user_id"] in uids]},
        "evidence_samples": {
            **slice_data["evidence_samples"],
            "rows": [r for r in slice_data["evidence_samples"]["rows"]
                     if r.get("staff_user_id") in uids]},
        "zsar_actor_linked_activity": {
            **zsar,
            "draft_edits": [x for x in zsar["draft_edits"]
                            if str(x.get("actor", "")).lower() in names],
            "section_reviews": [x for x in zsar["section_reviews"]
                                if str(x.get("actor", "")).lower() in names]},
    }


def collect(work_date, team) -> dict:
    slice_path = DATA / "ph_dashboard_slice.json"
    slice_data = json.loads(slice_path.read_text(encoding="utf-8"))
    team_slice = _team_slice(slice_data, team)

    # Optional authoritative row-level sheet read (direct Drive read, captured
    # out-of-band because the collector itself stays DB-only / unattended-safe).
    rowlevel_path = DATA / f"rowlevel_mywork_{work_date.isoformat()}.json"
    rowlevel = (json.loads(rowlevel_path.read_text(encoding="utf-8"))
                if rowlevel_path.exists() else None)

    now_sl = datetime.now(SL)
    deadline = datetime.combine(work_date, rules.EOD_DEADLINE, tzinfo=SL)

    omc = sources.order_management_copy()
    _ = deadline  # recomputed below once engine_config has been read
    led = sources.ledsone()
    omc.connect()
    led.connect()

    if omc.status != "CONNECTED":
        omc.close(); led.close()
        raise SystemExit(
            "SRC-B (order_management_copy) is unavailable, so no task record "
            f"can be read. Blocker: {omc.blocker}")

    # --- configuration that governs this report, read from source ---------
    # `eod_deadline_sl` is the key this reader was written against and it
    # does not exist in `staging_ai.engine_config`; the live engine writes
    # the EOD cutoff as `eod_time_task_cutoff` (checked read-only
    # 2026-11-20: 602 keys, no `eod_deadline_sl`). So both names are asked
    # for, the explicit one wins if it is ever added, and the fallback is
    # the APPROVED value in `config/team18_pilot.json` rather than a
    # literal in this file. The source string records which one was used,
    # because the report states its own provenance.
    deadline_keys = ("eod_deadline_sl", "eod_time_task_cutoff")
    cfg_rows = omc.query(Q_ENGINE_CONFIG, {"keys": [
        *deadline_keys, "eod_pilot_lead_staff_id", "eod_deadline_departments",
        "eod_day_mark_enabled", "eod_day_mark_dm_enabled"]})
    cfg = {r["config_key"]: r for r in cfg_rows}

    cp = checkpoints.settings()
    deadline_key = next((k for k in deadline_keys
                         if (cfg.get(k) or {}).get("config_value")), None)
    deadline_cfg = ((cfg.get(deadline_key) or {}).get("config_value")
                    if deadline_key else None)
    if deadline_cfg:
        hh, mm = (int(x) for x in str(deadline_cfg).split(":")[:2])
        deadline = datetime.combine(work_date, time(hh, mm), tzinfo=SL)
        agrees = time(hh, mm) == cp.eod_deadline
        deadline_source = (
            f"staging_ai.engine_config.{deadline_key} = {deadline_cfg} "
            f"({(cfg[deadline_key].get('note') or '')[:60]})"
            + ("" if agrees else
               f" - DISAGREES with the approved "
               f"{cp.eod_deadline_hhmm} in {cp.source.name}"))
    else:
        deadline = cp.eod_deadline_at(work_date)
        deadline_source = (
            f"none of {', '.join(deadline_keys)} found in "
            f"staging_ai.engine_config; using the approved "
            f"{cp.eod_deadline_hhmm} from {cp.source.name}")

    pilot_lead_cfg = (cfg.get("eod_pilot_lead_staff_id") or {}).get("config_value")

    roster, identity_exceptions = build_roster(omc, team)
    staff_ids = [r["staff_id"] for r in roster if r["staff_id"] is not None]
    lead_staff_id = next((r["staff_id"] for r in roster
                          if r["is_lead"] and r["staff_id"] is not None), None)
    by_staff = {r["staff_id"]: r for r in roster if r["staff_id"]}

    tasks = omc.query(Q_TASKS, {"staff_ids": staff_ids,
                                "work_date": work_date})
    refs = [t["source_ref"] for t in tasks]
    events = omc.query(Q_EVENTS, {"refs": refs}) if refs else []

    events_by_ref: dict[str, list[dict]] = {}
    for ev in events:
        events_by_ref.setdefault(ev["item_id"], []).append(ev)

    # --- per-task validation ------------------------------------------------
    validated = []
    for task in tasks:
        ref = task["source_ref"]
        task_events = events_by_ref.get(ref, [])

        # An event only evidences THIS employee's claim when the event's own
        # staff_id matches the task owner. Updates written by a lead or
        # another bot on someone else's task are third-party activity and
        # must never be read as that person's completion claim.
        own_events = [e for e in task_events
                      if e["staff_id"] == task["staff_id"]]
        other_events = [e for e in task_events
                        if e["staff_id"] != task["staff_id"]]

        latest = own_events[-1] if own_events else None

        claim_info = rules.normalise_claim(latest["progress"] if latest else None)
        closure = rules.classify_closure(task["close_note"], task["closed_at"])

        proof = latest["proof"] if latest else None
        note = latest["note"] if latest else None

        parsed = verify_listing.parse_listing_task(task["text"], task["detail"])
        outcome = {"outcome_state": rules.OUTCOME_UNAVAILABLE,
                   "reason": "not a quantity-target task", "checked": 0,
                   "results": []}
        if parsed["is_quantity_task"] and led.status == "CONNECTED":
            outcome = verify_listing.verify_quantity_task(
                led, parsed, task["created_at"])
        elif parsed["is_quantity_task"]:
            outcome = {"outcome_state": rules.OUTCOME_UNAVAILABLE,
                       "reason": f"ledsone unavailable: {led.blocker}",
                       "checked": 0, "results": []}

        verdict = rules.classify_task(
            claim=claim_info["claim"], proof=proof,
            closure_class=closure["closure_class"],
            outcome_state=outcome["outcome_state"],
            claim_channel_readable=bool(own_events),
        )

        is_carry_in = task["created_day_sl"] < work_date
        is_lead_mirror = bool(task["created_by"]
                              and "LEAD_REVIEW_MIRROR" in task["created_by"])

        mirror_of = None
        if is_lead_mirror:
            tail = task["created_by"].rsplit("for post", 1)
            if len(tail) == 2:
                mirror_of = "BP-" + tail[1].strip()

        validated.append({
            "post_id": task["post_id"],
            "source_ref": ref,
            "staff_id": task["staff_id"],
            "employee": by_staff.get(task["staff_id"], {}).get("name"),
            "priority": task["priority"],
            "title": task["text"],
            "detail": task["detail"],
            "due_on": _jsonable(task["due_on"]),
            "created_at": _jsonable(task["created_at"]),
            "created_day_sl": _jsonable(task["created_day_sl"]),
            "created_by": task["created_by"],
            "owner_bot": task["owner_bot"],
            "closed_at": _jsonable(task["closed_at"]),
            "closed_day_sl": _jsonable(task["closed_day_sl"]),
            "close_note": task["close_note"],
            "is_carry_in": is_carry_in,
            "is_lead_mirror": is_lead_mirror,
            "mirrors_ref": mirror_of,
            "assigned_today": (task["created_day_sl"] == work_date),
            "claim": claim_info,
            "claim_note": note,
            "proof_url": proof,
            "proof_present": bool(proof and proof.strip()),
            "event_count": len(own_events),
            "events": _clean(own_events),
            "last_event_at": _jsonable(latest["at"]) if latest else None,
            "third_party_event_count": len(other_events),
            "third_party_events": _clean(other_events),
            "closure": closure,
            "outcome_check": outcome,
            "listing_scope": {k: v for k, v in parsed.items() if k != "items"},
            "validation": verdict["validation"],
            "validation_reason": verdict["reason"],
            "counts_as_verified_completion":
                verdict["counts_as_verified_completion"],
            "evidence_sources": _evidence_sources(task_events, outcome),
        })

    # --- sheet-sync health: is the feed reading each member's sheet? -------
    sheet_state = {r["staff_id"]: r
                   for r in omc.query(Q_SHEET_STATE, {"staff_ids": staff_ids})}
    day_records = {r["staff_id"]: r
                   for r in omc.query(Q_DAY_RECORD,
                                      {"staff_ids": staff_ids,
                                       "work_date": work_date})}
    day_record_total = omc.scalar(Q_DAY_RECORD_TOTAL, {"work_date": work_date})

    # --- per-employee rollup ------------------------------------------------
    employees = []
    for person in roster:
        sid = person["staff_id"]
        mine = [t for t in validated if t["staff_id"] == sid]
        own = [t for t in mine if not t["is_lead_mirror"]]

        # Timeliness is about THIS work date. An update made yesterday
        # must not be measured against today's 15:00 deadline.
        own_today = [
            e["at"] for t in mine for e in t["events"]
            if datetime.fromisoformat(e["at"]).astimezone(SL).date()
            == work_date
        ]
        last_today = max(own_today, default=None)
        last_dt = (datetime.fromisoformat(last_today).astimezone(SL)
                   if last_today else None)

        # Any own update, on any date - used to say whether a claim channel
        # exists for this person at all.
        last_event = max((t["last_event_at"] for t in mine
                          if t["last_event_at"]), default=None)
        channel_readable = any(t["event_count"] for t in mine)

        timeliness = rules.classify_timeliness(
            last_update_sl=last_dt, work_date=work_date, now_sl=now_sl,
            channel_readable=channel_readable)

        counts = {
            "assigned_today": sum(1 for t in own if t["assigned_today"]),
            "lead_mirror_tasks": sum(1 for t in mine if t["is_lead_mirror"]),
            "carried_forward_open": sum(
                1 for t in own if t["is_carry_in"] and not t["closed_at"]),
            "claimed_completed": sum(
                1 for t in own if t["claim"]["claim"] == rules.CLAIM_DONE),
            "verified_completed": sum(
                1 for t in own if t["counts_as_verified_completion"]),
            "in_progress": sum(1 for t in own
                               if t["validation"] == rules.V_IN_PROGRESS),
            "blocked": sum(1 for t in own
                           if t["validation"] == rules.V_BLOCKED),
            "system_closed_excluded": sum(
                1 for t in own if t["closure"]["closure_class"]
                in rules.EXCLUDED_FROM_ACHIEVEMENT),
            "evidence_missing": sum(
                1 for t in own
                if t["validation"] == rules.V_COMPLETED_NO_EVIDENCE),
            "ambiguous": sum(1 for t in own
                             if t["validation"] == rules.V_AMBIGUOUS),
            "not_verified": sum(1 for t in own
                                if t["validation"] == rules.V_NOT_VERIFIED),
        }

        agg = [a for a in team_slice["listing_change_detection"]["aggregates"]
               if a["staff_user_id"] == person["staff_user_id"]]
        content_fields = set(
            team_slice["listing_change_detection"]["content_fields"])
        if team_slice["covered"]:
            listing = {
                "content_changes_detected": sum(
                    a["changes"] for a in agg if a["field"] in content_fields),
                "content_skus": sum(
                    a["skus"] for a in agg if a["field"] in content_fields),
                "status_changes_detected": sum(
                    a["changes"] for a in agg
                    if a["field"] == "Listing status"),
                "price_changes_detected": sum(
                    a["changes"] for a in agg if a["field"] == "Price"),
                "attribution": "PORTFOLIO_OWNER_NOT_ACTOR",
                "verification": "PARTIAL",
                "caveat": (
                    "Detected by a nightly batch diff that attributes changes "
                    "to the listing's portfolio owner. It does not prove this "
                    "person performed the change, and it cannot be timed "
                    "within the day."),
            }
        else:
            # Missing data is NOT VERIFIED, never zero.
            listing = {
                "content_changes_detected": None,
                "content_skus": None,
                "status_changes_detected": None,
                "price_changes_detected": None,
                "attribution": "PORTFOLIO_OWNER_NOT_ACTOR",
                "verification": "NOT_VERIFIED",
                "caveat": (
                    f"The PH Dashboard slice has no capture for team "
                    f"{team.team_id} ({team.name}), so listing changes are "
                    "unknown, not zero."),
            }

        st = sheet_state.get(sid)
        rl = (rowlevel or {}).get("members", {}).get(str(sid))
        sheet_sync = {
            "sheet_read_state": st["read_state"] if st else "UNKNOWN",
            "last_read_status": st["last_read_status"] if st else None,
            "last_read_at": _jsonable(st["last_read_at"]) if st else None,
            "sheet_down_since": _jsonable(st["down_since"]) if st else None,
            "eod_day_record_submitted": sid in day_records,
            # Authoritative row-level read of the actual sheet (if captured).
            "rowlevel_read": rl is not None,
            "colA_status_entered": rl["colA_status_entered"] if rl else None,
            "colK_proof_entered": rl["colK_proof_entered"] if rl else None,
            "eod_bot_update_count": rl.get("eod_bot_update_count") if rl else None,
        }

        employees.append({
            **person,
            "counts": counts,
            "listing_activity": listing,
            "sheet_sync": sheet_sync,
            "eod_timeliness": timeliness["timeliness"],
            "eod_timeliness_reason": timeliness["reason"],
            "last_sheet_update_observed": last_event,
            "last_sheet_update_on_work_date": last_today,
            "claim_channel_readable": channel_readable,
            "quality_result": "NOT VERIFIED",
            "quality_blocker": "SRC-E (Ramakrishnan CA Tool) unavailable",
            "score": rules.employee_score(counts),
        })

    # --- existing engine outputs (displayed, never trusted as approved) -----
    from_date = work_date - timedelta(
        days=cp.recent_engine_output_lookback_days)
    existing = {
        "_note": (
            "These are outputs of systems that already exist in staging_ai. "
            "They are shown for reconciliation only and are NOT a "
            "management-approved score."),
        "eod_task_alignment_daily": _clean(
            omc.query(Q_ALIGNMENT, {"staff_ids": staff_ids,
                                    "from_date": from_date})),
        "person_eod_daily": _clean(
            omc.query(Q_EOD_DAILY, {"staff_ids": staff_ids,
                                    "from_date": from_date})),
        "completion_review_rows_for_team":
            omc.scalar(Q_COMPLETION_REVIEW, {"staff_ids": staff_ids}),
        "completion_review_scale_global": _clean(omc.query(Q_CR_SCALE)),
    }

    ca_watch = omc.query(Q_CA_WATCH)
    integrity = {
        "orphan_events_global": omc.scalar(Q_ORPHAN_EVENTS),
        "ca_result_push_rows": omc.scalar(Q_CA_PUSH),
        "ca_link_watch_latest": _clean(ca_watch)[0] if ca_watch else None,
    }

    # --- EOD job health: the pipeline that produces our evidence ----------
    since_jobs = datetime.combine(work_date - timedelta(days=1),
                                  time(0, 0), tzinfo=SL)
    job_rows = omc.query(Q_JOB_HEALTH, {"ids": EOD_JOBS_WATCHED,
                                        "since": since_jobs})
    jobs = []
    for j in job_rows:
        never_ran = j["last_run_at"] is None and j["runs_since"] == 0
        if not j["enabled"]:
            health = "DISABLED"
        elif never_ran:
            health = "NEVER_RAN"
        elif j["failed_runs"]:
            health = "FAILING"
        elif j["runs_since"] == 0:
            health = "NOT_DUE_YET"
        else:
            health = "HEALTHY"
        jobs.append({**{k: _jsonable(v) for k, v in j.items()},
                     "health": health})

    # Bot audit rows are scoped by the team lead's staff_id. A team whose lead
    # has no staff_id bridge has no scope to look up.
    audit_rows = (omc.query(Q_BOT_AUDIT, {
        "scopes": [f"LIST:{lead_staff_id}", f"SUBTEAM:{lead_staff_id}"],
        "since_date": (work_date - timedelta(days=1)).isoformat()})
        if lead_staff_id is not None else [])

    excl = omc.query(Q_ROSTER_EXCLUSION, {"staff_ids": staff_ids})

    sheets_read_ok = sum(1 for e in employees
                         if e["sheet_sync"]["sheet_read_state"] == "OK")
    eod_submitters = sum(1 for e in employees
                         if e["sheet_sync"]["eod_day_record_submitted"])
    eod_pipeline = {
        "_note": (
            "Health of the EOD jobs that generate the evidence this report "
            "depends on. A job that has never run or is failing means the "
            "corresponding evidence is absent, not that an employee failed."),
        "jobs": jobs,
        "bot_audit_results": _clean(audit_rows),
        "roster_exclusions": _clean(excl),
        "sheet_sync_summary": {
            "_note": (
                "The My Work sheet -> Postgres feed reads each member's sheet "
                "directly. Sheets reading OK with no updates is a submission "
                "gap, not an unread sheet. See the Postgres data contract."),
            "members": len(employees),
            "sheets_read_ok": sheets_read_ok,
            "eod_day_record_submitters_team": eod_submitters,
            "eod_day_record_submitters_all_staff": day_record_total,
        },
    }

    config_provenance = {
        "_note": ("Rules this report applies are read from source "
                  "configuration, not assumed."),
        "eod_deadline_sl": deadline_cfg,
        "eod_deadline_source": deadline_source,
        "eod_pilot_lead_staff_id": pilot_lead_cfg,
        "pilot_lead_matches_roster": any(
            e["is_lead"] and str(e["staff_id"]) == str(pilot_lead_cfg)
            for e in roster),
        "team_lead_staff_id": lead_staff_id,
        "engine_pilot_lead_applies": (
            lead_staff_id is not None
            and str(lead_staff_id) == str(pilot_lead_cfg)),
        "entries": _clean(cfg_rows),
    }

    # --- reconciliation -----------------------------------------------------
    own_all = [t for t in validated if not t["is_lead_mirror"]]
    summary = {
        "team_name": team.name,
        "ph_team_id": team.team_id,
        "tasks_in_scope": len(validated),
        "lead_mirror_tasks_excluded": len(validated) - len(own_all),
        "assigned_today": sum(1 for t in own_all if t["assigned_today"]),
        "carried_forward_open": sum(
            1 for t in own_all if t["is_carry_in"] and not t["closed_at"]),
        "closed_today": sum(1 for t in own_all
                            if t["closed_day_sl"] == work_date.isoformat()),
        "verified_completed": sum(
            1 for t in own_all if t["counts_as_verified_completion"]),
        "claimed_completed": sum(
            1 for t in own_all if t["claim"]["claim"] == rules.CLAIM_DONE),
        "system_closed_excluded": sum(
            1 for t in own_all
            if t["closure"]["closure_class"] in rules.EXCLUDED_FROM_ACHIEVEMENT),
        "evidence_missing": sum(
            1 for t in own_all
            if t["validation"] == rules.V_COMPLETED_NO_EVIDENCE),
        "blocked": sum(1 for t in own_all
                       if t["validation"] == rules.V_BLOCKED),
        "in_progress": sum(1 for t in own_all
                           if t["validation"] == rules.V_IN_PROGRESS),
        "not_verified": sum(1 for t in own_all
                            if t["validation"] == rules.V_NOT_VERIFIED),
        "ambiguous": sum(1 for t in own_all
                         if t["validation"] == rules.V_AMBIGUOUS),
    }

    by_validation: dict[str, int] = {}
    for t in own_all:
        by_validation[t["validation"]] = by_validation.get(t["validation"], 0) + 1
    summary["validation_breakdown"] = by_validation
    summary["reconciles"] = sum(by_validation.values()) == len(own_all)

    by_closure: dict[str, int] = {}
    for t in own_all:
        key = t["closure"]["closure_class"]
        by_closure[key] = by_closure.get(key, 0) + 1
    summary["closure_breakdown"] = by_closure

    coverage = {
        "task_records": "VERIFIED",
        "employee_claims": ("PARTIAL" if any(
            e["claim_channel_readable"] for e in employees) else "NOT_VERIFIED"),
        "listing_optimisation": ("PARTIAL" if team_slice["covered"]
                                 else "NOT_VERIFIED"),
        "correction_quality": "NOT_VERIFIED",
        "eod_timeliness": "PENDING" if now_sl < deadline else "PARTIAL",
        "employees_with_no_claim_channel": [
            e["name"] for e in employees if not e["claim_channel_readable"]],
    }

    provenance = [omc.provenance(), led.provenance()]
    provenance.append({
        "source_id": "SRC-A",
        "name": slice_data["_provenance"]["source_name"],
        "status": "SLICE_FILE",
        "captured_at_sl": slice_data["_provenance"]["captured_at_sl"],
        "blocker": slice_data["_provenance"]["why_not_automated"],
    })
    provenance.extend(sources.UNAVAILABLE_SOURCES)

    omc.close()
    led.close()

    return {
        "meta": {
            "work_date_sl": work_date.isoformat(),
            "timezone": "Asia/Colombo",
            "collected_at_sl": now_sl.isoformat(),
            "eod_deadline_sl": deadline.isoformat(),
            "deadline_passed": now_sl >= deadline,
            "team": team.name,
            "team_id": team.team_id,
            "sub_team": team.sub_team,
            "pilot_scope": f"{team.name} only",
            "scoring_policy_approved": rules.SCORING_POLICY_APPROVED,
            "generator": "collector/extract.py",
        },
        "sources": provenance,
        "roster": employees,
        "identity_exceptions": identity_exceptions,
        "tasks": validated,
        "team_summary": summary,
        "coverage": coverage,
        "existing_engine_outputs": existing,
        "data_integrity": integrity,
        "eod_pipeline": eod_pipeline,
        "config_provenance": config_provenance,
        "listing_change_slice": team_slice["listing_change_detection"],
        "listing_evidence_samples": team_slice["evidence_samples"],
        "zsar_actor_activity": team_slice["zsar_actor_linked_activity"],
    }


def _evidence_sources(task_events, outcome) -> list[str]:
    out = []
    if task_events:
        out.append("staging_ai.person_board_event "
                   f"({len(task_events)} rows)")
    out.append("staging_ai.person_board_post")
    if outcome.get("checked"):
        out.append("ledsone listings.ebay_listings / listings.amazon_listings "
                   f"({outcome['checked']} listings checked)")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", help="work date (YYYY-MM-DD), Asia/Colombo")
    ap.add_argument("--out", help="output path override")
    ap.add_argument("--team", type=int,
                    help="PH team id from config/teams.json "
                         "(default: the config's default_team_id)")
    args = ap.parse_args()

    team_id = args.team if args.team else team_config.default_team_id()
    team = team_config.get_team(team_id)

    work_date = (datetime.fromisoformat(args.date).date() if args.date
                 else datetime.now(SL).date())

    dataset = collect(work_date, team)
    payload = json.dumps(dataset, indent=2, default=str)

    DATA.mkdir(exist_ok=True)
    out = Path(args.out) if args.out else (
        DATA / f"dataset_t{team.team_id}_{work_date.isoformat()}.json")
    out.write_text(payload, encoding="utf-8")
    (DATA / f"dataset_t{team.team_id}_latest.json").write_text(
        payload, encoding="utf-8")
    # Transitional: run_pilot.py and run_qa.py still read the un-stamped names
    # until they take --team (plan steps 5 and 6). Only the default team may
    # write them, so another team can never overwrite its results.
    if team.team_id == team_config.default_team_id():
        (DATA / f"dataset_{work_date.isoformat()}.json").write_text(
            payload, encoding="utf-8")
        (DATA / "dataset_latest.json").write_text(payload, encoding="utf-8")

    s = dataset["team_summary"]
    print(f"work date {dataset['meta']['work_date_sl']} (Asia/Colombo)")
    print(f"collected {dataset['meta']['collected_at_sl']}")
    print(f"wrote {out}")
    print("-" * 62)
    print(f"  tasks in scope           {s['tasks_in_scope']}")
    print(f"  lead-mirror excluded     {s['lead_mirror_tasks_excluded']}")
    print(f"  assigned today           {s['assigned_today']}")
    print(f"  carried forward open     {s['carried_forward_open']}")
    print(f"  closed today             {s['closed_today']}")
    print(f"  claimed completed        {s['claimed_completed']}")
    print(f"  VERIFIED completed       {s['verified_completed']}")
    print(f"  system-closed (excluded) {s['system_closed_excluded']}")
    print(f"  reconciles               {s['reconciles']}")
    print("-" * 62)
    for src in dataset["sources"]:
        print(f"  {src['source_id']:7} {src['status']:24} {src['name'][:40]}")


if __name__ == "__main__":
    main()
