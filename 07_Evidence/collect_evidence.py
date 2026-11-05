"""
Re-run the Phase-1 discovery queries and save their output as an evidence pack.

Read-only. Each query is paired with the finding it supports, so an evidence
file always states which claim it backs. Re-running this reproduces the
evidence from source rather than relying on a transcription.

Usage
    python 07_Evidence/collect_evidence.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import sources  # noqa: E402

SL = ZoneInfo("Asia/Colombo")
ROSTER = "(136,85,122,325,356)"

OMC_QUERIES: list[tuple[str, str, str]] = [
    ("E01_roster_subteam",
     "Finding: sub_team_member holds only the 4 members; the lead appears as "
     "lead_staff_id. confirmed_at is NULL for every row (blocker B-07).",
     """SELECT staff_id, department, sub_team, lead_staff_id, source,
               set_at, confirmed_by, confirmed_at
          FROM staging_ai.sub_team_member
         WHERE sub_team = 'Utharsika Team'
         ORDER BY staff_id"""),

    ("E02_identity_bridge",
     "Finding: four ID namespaces exist and all five members bridge on "
     "ph_staff_user_id. match_basis is weak for Abinayaa and Yathushan, and "
     "no row is confirmed (B-07).",
     f"""SELECT ph_employee_id, ph_employee_name, ph_staff_user_id, staff_id,
                staff_name, phase_id, match_basis, confirmed_by, confirmed_at
           FROM staging_ai.ph_holder_staff_map
          WHERE staff_id IN {ROSTER}
          ORDER BY staff_id"""),

    ("E03_id_collision",
     "Finding: ph_employee_id overlaps the staff_id range. staff_id 114 is a "
     "different person from Yathushan, whose ph_employee_id is 114. Joining "
     "on a bare number misattributes work.",
     """SELECT 'ph_employee_id 114 belongs to' AS note, ph_employee_name,
               staff_id AS their_real_staff_id
          FROM staging_ai.ph_holder_staff_map WHERE ph_employee_id = 114
         UNION ALL
        SELECT 'staff_id 114 belongs to', staff_name, staff_id
          FROM staging_ai.ph_holder_staff_map WHERE staff_id = 114"""),

    ("E04_team_task_totals",
     "Finding: 913 tasks, 767 closed. Jathisha alone has 447 of 458 closed.",
     f"""SELECT staff_id,
                count(*) AS posts_total,
                count(*) FILTER (WHERE closed_at IS NOT NULL) AS closed,
                count(*) FILTER (WHERE closed_at IS NULL)     AS still_open
           FROM staging_ai.person_board_post
          WHERE staff_id IN {ROSTER}
          GROUP BY staff_id ORDER BY staff_id"""),

    ("E05_closure_causes",
     "Finding: essentially every pilot-team closure is a system closure. Only "
     "'Listing Fix Pack' notes are evidence-based.",
     f"""SELECT left(close_note, 55) AS close_note_head, count(*) AS n
           FROM staging_ai.person_board_post
          WHERE staff_id IN {ROSTER} AND closed_at IS NOT NULL
          GROUP BY 1 ORDER BY n DESC"""),

    ("E06_claim_channel_coverage",
     "Finding (B-01): person_board_event has rows for staff_id 136 only. The "
     "other four members have none, so a DONE claim would be invisible.",
     f"""SELECT staff_id, count(*) AS events,
                count(DISTINCT item_id) AS items, max(at) AS last_event
           FROM staging_ai.person_board_event
          WHERE staff_id IN {ROSTER}
          GROUP BY staff_id ORDER BY staff_id"""),

    ("E07_lead_events_actions",
     "Finding: even the lead has zero DONE claims - only PROGRESS, "
     "LEAD_VALIDATED and IDEAS_FILED, with progress NULL throughout.",
     """SELECT action, progress, count(*) AS n
          FROM staging_ai.person_board_event
         WHERE staff_id = 136
         GROUP BY action, progress ORDER BY n DESC"""),

    ("E08_cross_attribution_risk",
     "Evidence for defect D-01: events on team tasks written by someone other "
     "than the task owner. Reading these as the owner's claim was the bug.",
     f"""SELECT e.staff_id AS event_staff, p.staff_id AS task_staff,
                count(*) AS n
           FROM staging_ai.person_board_event e
           JOIN staging_ai.person_board_post p
             ON 'BP-' || p.post_id = e.item_id
          WHERE p.staff_id IN {ROSTER}
          GROUP BY 1, 2 ORDER BY n DESC"""),

    ("E09_poll_cadence",
     "Finding: event.at is a poller instant, not an edit time - 4,982 rows "
     "share only 398 distinct timestamps.",
     """SELECT count(*) AS total_events,
               count(DISTINCT at) AS distinct_timestamps,
               count(DISTINCT item_id) AS distinct_items,
               min(at) AS first_at, max(at) AS last_at
          FROM staging_ai.person_board_event"""),

    ("E10_column_a_vocabulary",
     "Finding (B-08): column A is free text with 67 distinct values, "
     "including spelling variants, percentages, emails and URLs.",
     """SELECT count(DISTINCT progress) AS distinct_progress_values
          FROM staging_ai.person_board_event"""),

    ("E11_completion_review_coverage",
     "Finding (B-05): the existing proof-validation engine covers 56 staff "
     "but zero of the pilot team.",
     f"""SELECT count(*) AS rows_total,
                count(DISTINCT staff_id) AS staff_covered,
                count(*) FILTER (WHERE staff_id IN {ROSTER}) AS pilot_rows
           FROM staging_ai.completion_review"""),

    ("E12_ca_tool_blocked",
     "Finding (B-02): the CA result channel exists but is empty, and the "
     "platform's own monitor reports SERVER_MISSING.",
     """SELECT (SELECT count(*) FROM staging_ai.ca_result_push) AS push_rows,
               (SELECT count(*) FROM staging_ai.ca_link_watch) AS watch_rows,
               (SELECT step FROM staging_ai.ca_link_watch
                 ORDER BY checked_at DESC LIMIT 1) AS latest_step,
               (SELECT detail::text FROM staging_ai.ca_link_watch
                 ORDER BY checked_at DESC LIMIT 1) AS latest_detail"""),

    ("E13_orphan_events",
     "Finding: 101 event rows reference an item_id with no matching task.",
     """SELECT count(*) AS orphan_events
          FROM staging_ai.person_board_event e
         WHERE NOT EXISTS (SELECT 1 FROM staging_ai.person_board_post p
                            WHERE 'BP-' || p.post_id = e.item_id)"""),

    ("E14_tasks_assigned_on_work_date",
     "Finding: 11 tasks created 06:16 SL, of which 3 are lead-approval "
     "mirrors, giving 8 genuinely assigned. One was system-closed within "
     "two hours.",
     f"""SELECT 'BP-' || post_id AS ref, staff_id, priority,
                left(text, 60) AS task, created_by,
                to_char(created_at AT TIME ZONE 'Asia/Colombo',
                        'YYYY-MM-DD HH24:MI') AS created_sl,
                closed_at IS NOT NULL AS closed,
                left(coalesce(close_note, ''), 45) AS close_note
           FROM staging_ai.person_board_post
          WHERE staff_id IN {ROSTER}
            AND (created_at AT TIME ZONE 'Asia/Colombo')::date
                = (now() AT TIME ZONE 'Asia/Colombo')::date
          ORDER BY staff_id, post_id"""),
]

LEDSONE_QUERIES: list[tuple[str, str, str]] = [
    ("E15_live_listing_fields",
     "Finding: ledsone carries live quantity, status and updated_at, which "
     "makes the task's own acceptance test evaluable.",
     """SELECT table_name, column_name, data_type
          FROM information_schema.columns
         WHERE table_schema = 'listings'
           AND table_name IN ('ebay_listings', 'amazon_listings')
           AND column_name IN ('quantity', 'status', 'updated_at',
                               'wrong_sku', 'sku', 'item_id', 'asin')
         ORDER BY table_name, column_name"""),

    ("E16_feed_refresh_time",
     "Finding: the listing feed refreshed at 02:01-03:01 SL today, BEFORE "
     "the 06:16 task creation. This is why the temporal guard is required.",
     """SELECT 'ebay' AS src, max(updated_at) AS latest_feed_refresh
          FROM listings.ebay_listings
         UNION ALL
        SELECT 'amazon', max(updated_at) FROM listings.amazon_listings"""),
]


def run_pack(source, queries, report) -> None:
    for name, finding, sql in queries:
        try:
            rows = source.query(sql)
            report.append({"id": name, "finding_supported": finding,
                           "sql": " ".join(sql.split()),
                           "row_count": len(rows), "rows": rows,
                           "status": "OK"})
            print(f"  {name}: {len(rows)} row(s)")
        except Exception as exc:                      # noqa: BLE001
            report.append({"id": name, "finding_supported": finding,
                           "sql": " ".join(sql.split()),
                           "status": "ERROR",
                           "error": f"{type(exc).__name__}: {exc}"})
            print(f"  {name}: ERROR {type(exc).__name__}")


def main() -> None:
    now = datetime.now(SL)
    report: list[dict] = []

    print("SRC-B order_management_copy")
    omc = sources.order_management_copy()
    if omc.connect():
        run_pack(omc, OMC_QUERIES, report)
        omc.close()
    else:
        print(f"  UNAVAILABLE: {omc.blocker}")

    print("SRC-L ledsone")
    led = sources.ledsone()
    if led.connect():
        run_pack(led, LEDSONE_QUERIES, report)
        led.close()
    else:
        print(f"  UNAVAILABLE: {led.blocker}")

    out = Path(__file__).parent / f"{now:%Y-%m-%d}_evidence_pack.json"
    out.write_text(json.dumps({
        "generated_at_sl": now.isoformat(),
        "access": "read-only; sessions opened READ ONLY and every statement "
                  "screened before execution",
        "scope": "Utharsika Team pilot, staff_id " + ROSTER,
        "queries": report,
    }, indent=2, default=str), encoding="utf-8")

    errors = [q for q in report if q["status"] == "ERROR"]
    print(f"\nwrote {out}")
    print(f"{len(report) - len(errors)}/{len(report)} queries succeeded")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
