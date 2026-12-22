"""Populate the five-tab validation workbook from genuine collected evidence.

Reads the stored snapshot and details.json. Makes no network call. Writes a NEW
dated file; the template in Downloads is never modified.

  python -m collector.workbook snapshots/2026-12-03

RULES THIS FILE ENFORCES
  - Every EOD column stays EMPTY and is marked NO SOURCE. The Dashboard records no
    daily EOD submission, so there is nothing to put there. A task-level
    work_submitted_at is NEVER copied into an EOD column.
  - The five original tabs keep their titles and their header rows. Rules & Access
    keeps its existing Area and Rule text; only Status and Evidence are updated,
    and new findings are appended below.
  - A field the source does not provide is written as "NO SOURCE"; the reason is
    stated once in READ ME FIRST and in Rules & Access, not repeated down every row.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from . import readme_tab, styling

TEMPLATE = Path.home() / "Downloads" / "eBay_Daily_Task_EOD_Validation_Template_2026-12-03.xlsx"
HEADER_ROW = 4
FIRST_DATA_ROW = 5
DASHBOARD = "https://ebay-dashboard.severdigitweb.uk/management/lod-tasks"
CELL_MAX = 32000

#: Short in the grid, explained once in READ ME FIRST and in Rules & Access. A
#: paragraph repeated down 37 rows is unreadable and tells the reader nothing new.
NO_EOD = "NO SOURCE"
NO_CREATED = "NO SOURCE"

CLAIMED_DONE = ("WORK_SUBMITTED", "COMPLETED", "LISTED")

EVIDENCE_TAB = "Task Evidence Details"
EVIDENCE_HEADERS = [
    "Work Date", "Task ID", "Employee", "Employee Key", "Task Type",
    "Listing ID", "Published Listing ID", "Account / Marketplace",
    "Instruction", "Requested Fields", "Changed Fields", "Material Changes",
    "Diff Available", "Diff Comparable", "Before Provenance", "After Provenance",
    "Baseline Captured At", "Work State", "Started At", "Work Submitted At",
    "Completed At", "Time Spent (min)", "Completion Summary", "Actions Taken",
    "Verification Outcome", "Verified At", "Verification Checks",
    "Verification Observations", "Fields Not Verifiable", "Due At",
    "Deadline Outcome", "Exceptions Filed", "Checklist Ready", "Checklist Missing",
    "Carry Count", "Original Workday", "Pre-work Change", "Evidence State",
    "Evidence Reason", "Instruction Coverage", "Coverage Detail",
    "QA (PROVISIONAL)", "QA Reason", "Source Endpoint", "Captured At",
]


# --- small helpers ----------------------------------------------------------------------------

def _s(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value if v not in (None, ""))
    if isinstance(value, bool):
        return "YES" if value else "NO"
    return str(value)[:CELL_MAX]


def last_data_row(ws, header_row: int = HEADER_ROW) -> int:
    """The last row that actually holds data.

    openpyxl keeps max_row at the template's size even after the placeholder rows
    are cleared, so styling and the filter were being applied over ~14 empty rows
    and the sheet looked as if it ran on past its content.
    """
    for row in range(ws.max_row, header_row, -1):
        if any(ws.cell(row, col).value not in (None, "") for col in range(1, ws.max_column + 1)):
            return row
    return header_row


def _blank_rows(ws, first_row: int) -> None:
    """Clear any template placeholder rows without touching the header."""
    for row in ws.iter_rows(min_row=first_row, max_row=ws.max_row):
        for cell in row:
            cell.value = None


def _write(ws, row: int, values: list) -> None:
    for col, value in enumerate(values, start=1):
        ws.cell(row, col).value = _s(value)


COLOMBO = ZoneInfo("Asia/Colombo")

#: The template puts a dropdown on Task Type (column D of three tabs) and on Final
#: QA Decision. A value outside the list is flagged as an error by Excel and Google
#: Sheets, so these columns use the template's vocabulary, not our friendlier labels.
TYPE_ALLOWED = ("OPTIMIZATION", "NEW_LISTING", "MANUAL")
QA_ALLOWED = ("PASS", "FAIL", "REVIEW", "SOURCE ERROR")


def _qa_cell(ev: dict) -> str:
    """Our verdict in the template's four words.

    NOT_ASSESSED has no equivalent and must not be forced into one: an unfinished
    task has no QA decision, so the cell is left EMPTY and the Reason column says
    why. A source outage is the one case that maps to SOURCE ERROR.
    """
    verdict = ev["qa_provisional"]
    if verdict in ("PASS", "REVIEW"):
        if "outage" in (ev.get("evidence_reason") or ""):
            return "SOURCE ERROR"
        return verdict
    return ""  # NOT_ASSESSED - no decision exists yet


def _clock(value) -> str:
    """An ISO timestamp as the time the team actually works to.

    The API answers in UTC: a 17:00 Colombo deadline arrives as 11:30:00Z. Showing
    that to a Colombo team is misleading, so every timestamp in the grid is local.
    """
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    local = moment.astimezone(COLOMBO)
    return local.strftime("%H:%M") if local.date() == datetime.now(COLOMBO).date() \
        else local.strftime("%d %b %H:%M")


def _listing_ref(task: dict) -> str:
    return (
        (task.get("source_item_id") or "").strip()
        or (task.get("source_sku") or "").strip()
        or (task.get("published_listing_id") or "").strip()
        or "NO SOURCE"
    )


def _account(task: dict) -> str:
    bits = [(task.get("account") or "").strip(), (task.get("marketplace_name") or "").strip()]
    return " / ".join(b for b in bits if b)


def _before_after(field: dict) -> str:
    """The actual change, in words.

    A length alone ("1650 -> 1818 characters") proves a change happened but shows
    nobody what changed. Long values are truncated and the size noted, so the
    reader sees the real text and still knows how much moved.
    """
    before, after = _s(field.get("before")), _s(field.get("after"))
    if len(before) <= 90 and len(after) <= 90:
        return "%s\n->  %s" % (before or "(empty)", after or "(empty)")
    clip = lambda text: (text[:85].rstrip() + "...") if len(text) > 90 else (text or "(empty)")
    return "%s\n->  %s\n[%d -> %d characters]" % (
        clip(before), clip(after), len(before), len(after))


# --- the tabs ---------------------------------------------------------------------------------

def fill_assigned_tasks(ws, snap: dict, det: dict) -> int:
    _blank_rows(ws, FIRST_DATA_ROW)
    row = FIRST_DATA_ROW
    snap_state = {t["id"]: t.get("state") for t in snap["tasks"]}
    for tid in sorted(det, key=int):
        task = det[tid]["task"]
        carried = int(task.get("carry_count") or 0)
        _write(ws, row, [
            snap["workday"],
            tid,
            _listing_ref(task),
            task.get("task_type"),
            task.get("assignee_name"),
            task.get("assignee"),                     # the join key, never the name
            _account(task),
            NO_CREATED,
            _clock(task.get("due_at")),
            task.get("instruction") or "NO SOURCE",
            snap_state.get(int(tid)),
            snap["captured_at_colombo"],
            task.get("assignment_source_label") or task.get("assignment_source"),
            DASHBOARD,
            "%d days" % carried if carried else "NEW TODAY",
            "since %s" % task.get("original_workday") if carried else "",
        ])
        row += 1
    return row - FIRST_DATA_ROW


def fill_activity(ws, snap: dict, det: dict, evals: dict) -> int:
    """Rows carrying real evidence come first.

    33 of 42 rows are tasks with nothing to show yet. Left in task order they bury
    the 9 rows that actually record work, which are the only reason to open this tab.
    """
    _blank_rows(ws, FIRST_DATA_ROW)
    built: list[tuple[int, int, list]] = []
    for tid in sorted(det, key=int):
        payload = det[tid]
        task, diff = payload["task"], payload.get("diff") or {}
        ev = evals[tid]
        base = [snap["workday"], tid, task.get("assignee_name"),
                task.get("task_type")]

        changed = [
            f for f in (diff.get("fields") or [])
            if str(f.get("state", "")).lower() in ("changed", "added", "removed")
        ]
        if changed:
            for field in changed:
                built.append((0, int(tid), base + [
                    "Task View diff",
                    "diff:%s:%s" % (tid, field.get("field")),
                    task.get("completion_summary") or "NO SOURCE",
                    field.get("label") or field.get("field"),
                    _before_after(field),
                    _clock(task.get("completed_at") or task.get("work_submitted_at")),
                    _clock(task.get("work_submitted_at")),
                    task.get("verification_outcome"),
                    _clock(task.get("verified_at")),
                    "",                                    # EOD Submitted At - stays empty
                    task.get("listing_url"),
                    "YES",
                    "OK",
                    ev["evidence_reason"],
                ]))
        else:
            built.append((1, int(tid), base + [
                "Task View diff",
                "diff:%s:none" % tid,
                task.get("completion_summary") or "NO SOURCE",
                "NONE",
                "no material change observed" if diff.get("available") else "NO SOURCE",
                _clock(task.get("completed_at") or task.get("work_submitted_at")),
                _clock(task.get("work_submitted_at")),
                task.get("verification_outcome"),
                _clock(task.get("verified_at")),
                "",                                        # EOD Submitted At - stays empty
                task.get("listing_url"),
                "NO",
                "OK" if diff.get("available") else "NO EVIDENCE",
                ev["evidence_reason"],
            ]))

    built.sort(key=lambda item: (item[0], item[1]))
    row = FIRST_DATA_ROW
    for _, _, values in built:
        _write(ws, row, values)
        row += 1
    return row - FIRST_DATA_ROW


def fill_reconciliation(ws, snap: dict, det: dict, evals: dict) -> int:
    _blank_rows(ws, FIRST_DATA_ROW)
    row = FIRST_DATA_ROW
    for tid in sorted(det, key=int):
        task = det[tid]["task"]
        ev = evals[tid]
        claimed = ev["work_state"] in CLAIMED_DONE
        carried = int(task.get("carry_count") or 0)
        _write(ws, row, [
            snap["workday"], tid, task.get("assignee_name"),
            task.get("task_type"),
            NO_CREATED,
            _clock(task.get("due_at")),
            "%d days" % carried if carried else "NEW TODAY",
            NO_EOD,
            "",                                            # EOD Submitted At - stays empty
            NO_EOD,
            "YES" if ev["changed_fields"] else ("NO" if claimed else "NOT YET"),
            ev["evidence_state"],
            ev["coverage"],
            ev["evidence_reason"],
            _qa_cell(ev),
            ev["qa_reason"],
            DASHBOARD,
        ])
        row += 1
    return row - FIRST_DATA_ROW


def fill_overview(ws, snap: dict, det: dict, evals: dict) -> int:
    _blank_rows(ws, FIRST_DATA_ROW)
    by_person = defaultdict(list)
    for tid in det:
        by_person[(det[tid]["task"].get("assignee"), det[tid]["task"].get("assignee_name"))].append(tid)

    row = FIRST_DATA_ROW
    for (uid, name), ids in sorted(by_person.items(), key=lambda kv: -len(kv[1])):
        tasks = [det[t]["task"] for t in ids]
        evs = [evals[t] for t in ids]
        kinds = [t.get("task_type") for t in tasks]
        claimed = sum(1 for e in evs if e["work_state"] in CLAIMED_DONE)
        verified = sum(1 for e in evs if e["evidence_state"] == "VERIFIED")
        review = sum(1 for e in evs if e["qa_provisional"] == "REVIEW")
        passes = sum(1 for e in evs if e["qa_provisional"] == "PASS")
        accounts = sorted({_account(t) for t in tasks if _account(t)})

        overall = "REVIEW (%d)" % review if review else ("PASS (%d)" % passes if passes else "NOT ASSESSED")
        _write(ws, row, [
            snap["workday"], name, "; ".join(accounts),
            "seen at %s" % snap["captured_at_colombo"][11:16],
            len(ids),
            kinds.count("OPTIMIZATION"), kinds.count("NEW_LISTING"), kinds.count("MANUAL"),
            NO_EOD,
            "",                                            # EOD Submitted At - stays empty
            NO_EOD,
            claimed, verified, review, overall,
            "key %s | %s | QA PROVISIONAL"
            % (uid, ", ".join("%s %d" % (k, sum(1 for e in evs if e["deadline_state"] == k))
                              for k in sorted({e["deadline_state"] for e in evs}))),
        ])
        row += 1
    return row - FIRST_DATA_ROW


def fill_rules(ws, snap: dict, det: dict, evals: dict) -> int:
    """Update Status/Evidence on the existing rows; append the new findings below."""
    updates = {
        "Task types": ("VERIFIED IN LIVE DATA",
                       "37 tasks on %s: 26 OPTIMIZATION, 11 NEW_LISTING, 0 MANUAL" % snap["workday"]),
        "09:00 checkpoint": ("BLOCKED",
                             "No expected-task quota and no working-day calendar exist. 35 of 37 tasks "
                             "were worker-chosen (USER_REQUEST or SELF_SELECTION), not admin-assigned."),
        "17:45 cutoff": ("BLOCKED - NO SOURCE EVENT",
                         "No EOD submission exists in the Dashboard. Decision owed: adopt the existing "
                         "17:00 task deadline as day-close, or build a real submission record."),
        "On-time task completion": ("VERIFIED AND AVAILABLE",
                                    "deadline_outcome is a stored field, frozen against due_at (17:00). "
                                    "On %s: 7 ON_TIME, 30 NOT_DUE. Carried, never recomputed." % snap["workday"]),
        "Optimization evidence": ("VERIFIED IN LIVE DATA",
                                  "GET /lod/tasks/{id} returns a 12-field before/after diff with "
                                  "provenance. 3 tasks VERIFIED on %s." % snap["workday"]),
        "New Listing evidence": ("VERIFIED ABSENT",
                                 "published_listing_id is worker-entered and never checked. 3 LISTED "
                                 "tasks have NOT_APPLICABLE verification. All route to REVIEW."),
        "Manual/Other evidence": ("VERIFIED ABSENT",
                                  "Source states the completion note is the only record. 0 MANUAL tasks "
                                  "exist on %s, so this is untested against live data." % snap["workday"]),
        "Employee identity": ("IMPLEMENTED",
                              "Every join uses assignee id. Names are display-only in this workbook."),
        "EOD definition": ("VERIFIED ABSENT",
                           "Zero matches for eod/end_of_day/daily_submission/day_end/shift_end across "
                           "the backend and all 40 lod_*/aila_* tables. Functional gap."),
        "Source outage": ("IMPLEMENTED",
                          "DATA_UNAVAILABLE maps to REVIEW with the reason 'our outage, not the "
                          "worker's inactivity'. Never a QA failure."),
        "Quality scoring": ("ENFORCED",
                            "QA column is PROVISIONAL. No FAIL is emitted automatically. Awaiting "
                            "approved criteria and Suman's sign-off."),
        "Data policy": ("IMPLEMENTED",
                        "Collector allow-list is GET-only plus session login/logout, enforced in "
                        "_request() and asserted by tests. No write path exists in the code."),
        "Task history": ("PARTIALLY AVAILABLE",
                         "GET /lod/tasks/{id} returns carry_history, verification checks and "
                         "exceptions. No general lod_task_event endpoint was found."),
        "Source DB": ("CONFIRMED - NOT USED",
                      "Collected over the authenticated API instead. No database access was needed, "
                      "and order_management_copy was not touched."),
        "Timezone": ("IMPLEMENTED",
                     "All checkpoints computed in Asia/Colombo (fixed UTC+5:30). Beat runs "
                     "Europe/London, so no crontab hour is trusted."),
        "Scheduler": ("DESIGNED, NOT DEPLOYED",
                      "lod-workday-tick is */10 and never fires at :45, so 17:45 executes at 17:50. "
                      "Cutoff recorded separately from capture time."),
    }
    for row in range(FIRST_DATA_ROW, ws.max_row + 1):
        area = ws.cell(row, 1).value
        if area in updates:
            status, evidence = updates[area]
            ws.cell(row, 3).value = status
            ws.cell(row, 4).value = evidence

    row = ws.max_row + 2
    ws.cell(row, 1).value = "NEW FINDINGS FROM LIVE DATA - %s" % snap["workday"]
    ws.cell(row, 1).font = Font(bold=True)
    row += 1

    added = [
        ("View button source", "The All Tasks View button calls GET /api/v1/lod/tasks/{id}",
         "VERIFIED IN SOURCE",
         "columns.tsx onViewDetails -> LodAllTasksPage setViewTask -> TaskDetailDialog -> "
         "lodApi.task(id) -> TaskDetailView. Commit 5297d380."),
        ("View payload", "13 sections: task, diff, checklist, observations, baseline, action_plan, "
         "listing, pre_work_change, verification, exceptions, read_only, hold/cancel pending",
         "VERIFIED IN LIVE DATA", "All 37 tasks retrieved successfully, 0 failures."),
        ("Detail vs list API", "The detail serializer returns 65 task fields; the All Tasks list "
         "returns fewer and carries no diff",
         "VERIFIED", "View data is NOT already in GET /lod/admin/tasks. The detail call is required."),
        ("Assignment Created At", "lod_task.created_at exists in the database but is in neither serializer",
         "GAP - NEEDS DILAIKSHAN",
         "original_workday is the nearest available proxy. The only field this project asks him to add."),
        ("Instruction coverage", "Compare the requested fields in the instruction with the fields the "
         "diff shows actually changed",
         "IMPLEMENTED - ROUTES TO REVIEW ONLY",
         "Heuristic text matching. Never used to fail anybody; only to raise a question."),
        ("Instruction quality", "24 of 37 tasks carry NO instruction at all; 8 more are too vague to "
         "compare ('optimize', 'Low Clicks')",
         "BLOCKER FOR RECONCILIATION",
         "Only 2 of 37 tasks can have requested-vs-actual work compared. This is the single biggest "
         "obstacle to real EOD validation."),
        ("Verified mismatch found", "A task can be COMPLETED, ON_TIME and CHANGE_DETECTED while the "
         "assigned instruction was not carried out",
         "CONFIRMED IN LIVE DATA",
         "Task 1351: instruction 'title and images'; the diff shows title unchanged, images unchanged, "
         "item_specifics changed. Needs human review, not a conclusion."),
        ("Fields never verifiable", "shipping, dispatch, returns and promotion are reported by the "
         "Dashboard as not automatically verifiable",
         "VERIFIED IN LIVE DATA", "verification.not_verifiable_fields on every Optimization task."),
        ("Live data moves", "Task state changed between the list read and the detail read minutes later",
         "OBSERVED",
         "Task 1363 was IN_PROGRESS in the 12:40 list and WORK_SUBMITTED in the 12:50 detail. A "
         "checkpoint is a moment, not a day."),
        ("Snapshot honesty", "The stored 09:00 snapshot was captured at %s" % snap["captured_at_colombo"][11:19],
         "DISCLOSED",
         "Not a true 09:00 state. The file name is the checkpoint; captured_at is the truth."),
    ]
    for area, rule, status, evidence in added:
        _write(ws, row, [area, rule, status, evidence])
        row += 1
    return len(added)


def fill_evidence_tab(wb, snap: dict, det: dict, evals: dict) -> int:
    ws = wb[EVIDENCE_TAB] if EVIDENCE_TAB in wb.sheetnames else wb.create_sheet(EVIDENCE_TAB)
    ws.delete_rows(1, ws.max_row)
    ws.cell(1, 1).value = "eBay EOD Validation | Task-wise Evidence from the All Tasks View panel"
    ws.cell(1, 1).font = Font(bold=True, size=12)
    ws.cell(2, 1).value = (
        "Source: GET /api/v1/lod/tasks/{id} - the endpoint behind the View button. "
        "Read-only. No EOD column appears here because the Dashboard records no EOD submission."
    )
    for col, header in enumerate(EVIDENCE_HEADERS, start=1):
        cell = ws.cell(HEADER_ROW, col)
        cell.value = header
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3864")
        cell.alignment = Alignment(wrap_text=True, vertical="center")

    row = FIRST_DATA_ROW
    for tid in sorted(det, key=int):
        payload = det[tid]
        task, ev = payload["task"], evals[tid]
        _write(ws, row, [
            snap["workday"], tid, task.get("assignee_name"), task.get("assignee"),
            task.get("work_type_label") or task.get("task_type"),
            _listing_ref(task),
            task.get("published_listing_id") or "",
            _account(task),
            task.get("instruction") or "NO SOURCE",
            ev["requested_fields"] or "none identified",
            ev["changed_fields"] or "none",
            ev["material_changes"],
            ev["diff_available"], ev["diff_comparable"],
            ev["before_provenance"], ev["after_provenance"], ev["baseline_captured_at"],
            ev["work_state"], task.get("started_at"), task.get("work_submitted_at"),
            task.get("completed_at"), task.get("time_spent_minutes"),
            task.get("completion_summary") or "", task.get("actions_taken") or "",
            task.get("verification_outcome"), task.get("verified_at"),
            ev["verification_checks"], ev["verification_observations"],
            ev["not_verifiable_fields"],
            task.get("due_at"), ev["deadline_state"], ev["exception_count"],
            ev["checklist_ready"], ev["checklist_missing"] or "none",
            task.get("carry_count"), task.get("original_workday"), ev["pre_work_change"],
            ev["evidence_state"], ev["evidence_reason"],
            ev["coverage"], ev["coverage_detail"],
            ev["qa_provisional"], ev["qa_reason"],
            "GET /api/v1/lod/tasks/%s" % tid,
            snap["captured_at_colombo"],
        ])
        row += 1

    widths = {1: 12, 2: 9, 3: 14, 4: 12, 5: 14, 6: 15, 7: 18, 8: 20, 9: 40,
              10: 20, 11: 26, 29: 28, 39: 46, 41: 60, 43: 56}
    for col, width in widths.items():
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = width
    ws.freeze_panes = "C5"
    return row - FIRST_DATA_ROW


# --- presentation -----------------------------------------------------------------------------

#: per tab: column widths, which columns wrap, which get a status colour, which
#: are hidden, and where to freeze. Columns are 1-based, in the template's order.
#:
#: "hide" lists columns whose value is the SAME on every row. They stay in the
#: sheet - the template's header order is untouched - but 37 copies of one value
#: crowd out the columns that actually differ. EOD columns are never hidden: their
#: emptiness is the finding.
LAYOUT = {
    "Daily Overview": {
        "widths": {1: 11, 2: 15, 3: 26, 4: 13, 5: 9, 6: 12, 7: 11, 8: 13,
                   9: 12, 10: 15, 11: 12, 12: 10, 13: 10, 14: 9, 15: 14, 16: 40},
        "wrap": (3, 16), "colour": (9, 11, 15), "hide": (1, 4), "freeze": "C5",
    },
    "Assigned Tasks": {
        "widths": {1: 11, 2: 8, 3: 22, 4: 13, 5: 14, 6: 6, 7: 22, 8: 12, 9: 10,
                   10: 46, 11: 15, 12: 20, 13: 18, 14: 30, 15: 11, 16: 16},
        "wrap": (10,), "colour": (11,), "heat": 15, "hide": (1, 8, 12, 14),
        "freeze": "C5",
    },
    "Activity & EOD": {
        "widths": {1: 11, 2: 8, 3: 14, 4: 13, 5: 26, 6: 22, 7: 34, 8: 16,
                   9: 62, 10: 11, 11: 13, 12: 18, 13: 11, 14: 15, 15: 30,
                   16: 13, 17: 14, 18: 38},
        "wrap": (7, 9, 18), "colour": (12, 14, 16, 17), "hide": (1, 5, 6),
        "freeze": "C5",
    },
    "Task Reconciliation": {
        "widths": {1: 11, 2: 8, 3: 14, 4: 13, 5: 12, 6: 10, 7: 16, 8: 13,
                   9: 15, 10: 16, 11: 15, 12: 24, 13: 16, 14: 44, 15: 16,
                   16: 54, 17: 30},
        "wrap": (14, 16), "colour": (8, 10, 11, 12, 13, 15), "heat": 7,
        "hide": (1, 5, 17), "freeze": "C5",
    },
    "Rules & Access": {
        "widths": {1: 26, 2: 62, 3: 26, 4: 70},
        "wrap": (2, 4), "colour": (), "hide": (), "freeze": "A5",
    },
}


def _polish(wb) -> None:
    for name, spec in LAYOUT.items():
        ws = wb[name]
        last_col = max(spec["widths"])
        last_row = last_data_row(ws)
        styling.style_title(ws)
        styling.style_header(ws, HEADER_ROW, last_col)
        styling.set_widths(ws, spec["widths"])
        styling.body(ws, HEADER_ROW, last_col, last_row, wrap_cols=spec["wrap"])
        if spec["colour"]:
            styling.colour(ws, HEADER_ROW, last_row, list(spec["colour"]))
        if spec.get("heat"):
            styling.heat(ws, HEADER_ROW, last_row, spec["heat"])
        styling.hide(ws, spec["hide"])
        styling.freeze_and_filter(ws, spec["freeze"], HEADER_ROW, last_col, last_row)

    ws = wb[EVIDENCE_TAB]
    last_col, last_row = len(EVIDENCE_HEADERS), last_data_row(ws)
    styling.style_title(ws)
    styling.style_header(ws, HEADER_ROW, last_col)
    styling.body(ws, HEADER_ROW, last_col, last_row, wrap_cols=(9, 39, 41, 43))
    # Instruction, the two verdict reasons and the coverage detail are the only
    # columns worth wrapping; the rest read as single values.
    styling.colour(ws, HEADER_ROW, last_row, [31, 38, 40, 42])
    styling.heat(ws, HEADER_ROW, last_row, 35)
    styling.hide(ws, (1, 45))
    styling.freeze_and_filter(ws, "F5", HEADER_ROW, last_col, last_row)


# --- entry point ------------------------------------------------------------------------------

def build(folder: str) -> int:
    base = Path(folder)
    # The morning checkpoint moved from 09:00 to 11:30, so new runs write
    # 1130.json. 0900.json stays readable: snapshots are evidence and are never
    # renamed after the fact.
    morning = next((base / n for n in ("1130.json", "0900.json")
                    if (base / n).is_file()), None)
    if morning is None:
        print("BLOCKED: no morning snapshot (1130.json or 0900.json) in %s" % base,
              file=sys.stderr)
        return 3
    snap = json.loads(morning.read_text(encoding="utf-8"))
    bundle = json.loads((base / "details.json").read_text(encoding="utf-8"))
    det, evals = bundle["details"], bundle["evaluations"]

    if not TEMPLATE.exists():
        print("BLOCKED: template not found at %s" % TEMPLATE, file=sys.stderr)
        return 2

    wb = openpyxl.load_workbook(TEMPLATE)
    counts = {
        "Daily Overview": fill_overview(wb["Daily Overview"], snap, det, evals),
        "Assigned Tasks": fill_assigned_tasks(wb["Assigned Tasks"], snap, det),
        "Activity & EOD": fill_activity(wb["Activity & EOD"], snap, det, evals),
        "Task Reconciliation": fill_reconciliation(wb["Task Reconciliation"], snap, det, evals),
        "Rules & Access": fill_rules(wb["Rules & Access"], snap, det, evals),
        EVIDENCE_TAB: fill_evidence_tab(wb, snap, det, evals),
    }

    # Every original tab, Rules & Access included: it still carried the template's
    # "no real employee data" line, which became untrue the moment this was populated.
    for name in ("Daily Overview", "Assigned Tasks", "Activity & EOD",
                 "Task Reconciliation", "Rules & Access"):
        wb[name].cell(2, 1).value = (
            "POPULATED FROM GENUINE DASHBOARD DATA | workday %s | source captured %s | "
            "details captured %s | every EOD column is empty: the Dashboard records no EOD submission"
            % (snap["workday"], snap["captured_at_colombo"],
               bundle["details_captured_at_colombo"])
        )

    readme_tab.build(wb, snap, bundle)
    wb.move_sheet(readme_tab.TAB, offset=-wb.sheetnames.index(readme_tab.TAB))
    _polish(wb)

    out_dir = Path(__file__).resolve().parent.parent / "reports"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(ZoneInfo("Asia/Colombo")).strftime("%H%M")
    out = out_dir / ("eBay_EOD_Validation_%s_built_%s.xlsx" % (snap["workday"], stamp))
    wb.save(out)

    print("wrote %s" % out)
    for name, n in counts.items():
        print("  %-24s %3d rows" % (name, n))
    return 0


if __name__ == "__main__":
    raise SystemExit(build(sys.argv[1]))
