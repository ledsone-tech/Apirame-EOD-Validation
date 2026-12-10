"""Invented EOD records, for a deployment that must not hold real ones.

Why this exists
---------------
The approved Sheet holds real people's submission records: who filed late,
who filed nothing, and the exact reason a day failed validation. Putting that
on third-party hosting is a disclosure, and it is not authorised. So the
standalone Render host runs on this instead, and reads the real Sheet only
when someone sets `DEPARTMENT_EOD_SOURCE=live` **and** has the authorisation
to do it.

The default is `live`, so nothing about the existing in-house deployment
changes. It is the Render host that opts into synthetic, in its own
`render.yaml`. That way the safe choice is the one written down at the
deployment that needs it, rather than a default that quietly weakens the
real one.

What is invented and what is not
--------------------------------
**Invented:** every submission time, timeliness verdict, task count, claim,
decision and reason. No value here was read from the Sheet, so no row tells
you anything about a real day's work.

**Not invented:** the roster - five people, their staff ids and names - and
the column names. Both are already tracked in this repository
(`contracts.py`, `ph_report.ROSTER`), so repeating them discloses nothing
new, and keeping them real is what makes the deployment a true rehearsal:
the same five rows, the same five tabs, the same code paths.

Impossible to mistake for real
------------------------------
Every reading carries an `error` string saying the data is invented, and the
page renders that string in its notes. A reader who lands on the Render host
is told, on the page, before any figure. A demo that cannot be told from
production is worse than no demo.
"""

from __future__ import annotations

import time

from . import ph_sheet, ph_tabs
from .ph_report import ROSTER

#: Shown on the page, every reading, no way to switch off.
BANNER = (
    "SYNTHETIC DATA. Every figure on this page is invented for a deployment "
    "rehearsal. No real submission record, time, verdict or reason has been "
    "read from the approved Google Sheet. Nothing here says anything about "
    "any person's actual work."
)

WORK_DATES = ("2026-12-07", "2026-12-04", "2026-12-03")
CUTOFF = "T17:15:00+05:30"

KPI_HEADER = ["KPI Key", "Work Date", "Team", "Total Verified Employees",
              "EOD Submitted", "EOD Not Submitted", "On-Time Submissions",
              "Late Submissions", "Total Reported Work Cards"]
#: The REAL 25 columns, taken from the verified schema rather than
#: listed again here. This was nine, which meant the rehearsal host
#: exercised a narrower table than production renders - so a column
#: that broke the real page could not break the rehearsal.
SUMMARY_HEADER = list(ph_tabs.SCHEMA["EOD Summary"])
VALIDATION_HEADER = list(ph_tabs.SCHEMA["15-00 EOD Validation"])
QUEUE_HEADER = list(ph_tabs.SCHEMA["Central Task Queue"])
QA0900_HEADER = list(ph_tabs.SCHEMA["09-00 Assignment QA"])
ESCALATION_HEADER = list(ph_tabs.SCHEMA["Escalation History"])

#: The request tab's header comes from `collector.publish_requests` where
#: that is importable, because it is the worker's own column order and a
#: retyped copy here would let the rehearsal host disagree with the real
#: tab. Where it is not importable the rehearsal simply omits the tab -
#: better than inventing a layout the worker would not recognise.
try:
    from collector import publish_requests as _pr
    REQUEST_HEADER = list(_pr.COLUMNS)
    REQUEST_STATES = (_pr.PUBLISH_REQUESTED, _pr.PROCESSING, _pr.SUBMITTED)
except Exception:                                      # noqa: BLE001
    REQUEST_HEADER = []
    REQUEST_STATES = ()
ASSIGN_HEADER = ["Work Date", "Assigned At", "Actual Collected At",
                 "Employee", "Staff ID", "BP Task ID",
                 "Task Title / Description", "Priority", "Deadline",
                 "Assignment Source", "Assigned By", "Attribution",
                 "Publisher / Created By", "PostgreSQL Status",
                 "Employee Sheet Visibility", "Verification Result"]
UPDATE_HEADER = ["Work Date", "Collected At", "Employee", "Staff ID",
                 "BP Task ID", "Task Title / Description", "Status (col A)",
                 "Status Read As", "Work Notes (col J)", "Proof Link (col K)",
                 "Evidence State", "Update Time", "Source Row", "Feed Health"]

BANNER_ROWS = [["SYNTHETIC - invented data, not a real reading"], [], []]

#: One invented shape per person per day. Deliberately varied, so every
#: branch the page can take is exercised: submitted and not, on time and
#: late, a claim with no proof, a proof link that is still not inspected,
#: and a person with no validation row at all.
_SHAPES = {
    "2026-12-07": {
        85:  ("SUBMITTED", "17:02:11", "ON TIME", 12, 3, 3, 1, 0, 0,
              "DONE_WITHOUT_PROOF", "3 claimed done, 0 independently verified"),
        122: ("SUBMITTED", "17:41:02", "LATE", 9, 2, 2, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "2 claimed done, no proof link recorded"),
        136: ("SUBMITTED", "18:12:40", "LATE", 15, 4, 4, 2, 1, 0,
              "PARTIAL_EVIDENCE", "4 claimed, 2 links provided, 1 inspected"),
        325: ("NOT SUBMITTED", "", "NOT SUBMITTED", 7, 0, 0, 0, 0, 0,
              "NO_UPDATE_FOUND", "nothing filed for this work date"),
        356: ("NOT SUBMITTED", "", "NOT SUBMITTED", 5, 0, 0, 0, 0, 0,
              "NO_UPDATE_FOUND", "nothing filed for this work date"),
    },
    "2026-12-04": {
        85:  ("SUBMITTED", "16:58:03", "ON TIME", 11, 4, 4, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "4 claimed done, 0 independently verified"),
        122: ("SUBMITTED", "17:05:19", "ON TIME", 8, 3, 3, 1, 1, 0,
              "PARTIAL_EVIDENCE", "1 of 3 inspected"),
        136: ("SUBMITTED", "19:40:00", "LATE", 14, 2, 2, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "2 claimed done, no proof link recorded"),
        325: ("SUBMITTED", "17:33:44", "LATE", 6, 1, 1, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "1 claimed done, no proof link recorded"),
        356: ("NOT SUBMITTED", "", "NOT SUBMITTED", 5, 0, 0, 0, 0, 0,
              "NO_UPDATE_FOUND", "nothing filed for this work date"),
    },
    "2026-12-03": {
        85:  ("SUBMITTED", "17:10:00", "ON TIME", 10, 5, 5, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "5 claimed done, 0 independently verified"),
        122: ("NOT SUBMITTED", "", "NOT SUBMITTED", 9, 0, 0, 0, 0, 0,
              "NO_UPDATE_FOUND", "nothing filed for this work date"),
        136: ("SUBMITTED", "17:12:30", "ON TIME", 13, 3, 3, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "3 claimed done, no proof link recorded"),
        325: ("SUBMITTED", "20:01:12", "LATE", 7, 2, 2, 0, 0, 0,
              "DONE_WITHOUT_PROOF", "2 claimed done, no proof link recorded"),
        # 356 deliberately absent: the page must name an absent roster
        # member rather than render a row of zeros, and that path needs
        # exercising in the rehearsal too.
    },
}


def _rows_for(day):
    shapes = _SHAPES[day]
    summary, validation, assignments, updates = [], [], [], []
    submitted = on_time = late = cards = 0

    for staff_id, name in ROSTER:
        shape = shapes.get(staff_id)
        if shape is None:
            continue
        (status, at, timely, assigned, claimed, done_cards, provided,
         checked, verified, decision, reason) = shape

        if status == "SUBMITTED":
            submitted += 1
            on_time += timely == "ON TIME"
            late += timely == "LATE"
            cards += done_cards

        summary.append([
            f"{day}:{staff_id}", day, name, str(staff_id), status,
            f"{day} {at}" if at else "", timely, str(assigned),
            str(done_cards)])

        validation.append([
            day, day + CUTOFF, f"{day}T17:20:00+05:30", name, str(staff_id),
            str(assigned), str(assigned), "0", "0", str(claimed),
            str(provided), str(checked), str(verified), "0", "0", "0",
            str(assigned - claimed), "0", "0", "0", "SYNTHETIC", decision,
            f"SYNTHETIC - {reason}"])

        for n in range(1, min(assigned, 6) + 1):
            task_id = f"SYN-{staff_id}-{n:02d}"
            assignments.append([
                day, f"{day}T06:20:00+05:30", f"{day}T09:00:00+05:30", name,
                str(staff_id), task_id,
                f"Synthetic task {n} for the deployment rehearsal", "TASK",
                day, "SYNTHETIC", "rehearsal", "n/a", "n/a", "OPEN", "YES",
                "NOT VERIFIED"])
            has_proof = n <= provided
            updates.append([
                day, f"{day}T09:00:00+05:30", name, str(staff_id), task_id,
                f"Synthetic task {n} for the deployment rehearsal", "",
                "DONE" if n <= claimed else "NO_UPDATE",
                "synthetic note - no real work is described here",
                f"https://example.invalid/synthetic/{task_id}"
                if has_proof else "",
                "PROOF_LINK" if has_proof else "NO_PROOF_LINK",
                f"{day} {at}" if at else "", str(n), "SYNTHETIC"])

    kpi = [f"{day}:Utharsika Team (PH team 18)", day,
           "Utharsika Team (PH team 18) - SYNTHETIC",
           str(len(ROSTER)), str(submitted),
           str(len(shapes) - submitted), str(on_time), str(late), str(cards)]
    return kpi, summary, validation, assignments, updates


def reading(*, tabs=None, **_ignored) -> ph_sheet.Reading:
    """A `Reading` shaped exactly like a real one, holding invented rows.

    Signature-compatible with `ph_sheet.read_live`, so it drops straight into
    the same seam and every code path downstream is the real one.
    """
    kpis, summary, validation, assignments, updates = [], [], [], [], []
    archives = {}

    for day in WORK_DATES:
        kpi, summ, val, assign, upd = _rows_for(day)
        kpis.append(kpi)
        summary.extend(summ)
        validation.extend(val)
        if day == WORK_DATES[0]:
            assignments, updates = assign, upd
        else:
            # Older days live in archive tabs, as they do in the real
            # workbook, so the archive path is rehearsed too.
            archives[f"Archive Today's Assignments {day}"] = (
                BANNER_ROWS + [ASSIGN_HEADER] + assign)
            archives[f"Archive Employee Task Updates {day}"] = (
                BANNER_ROWS + [UPDATE_HEADER] + upd)

    # The three tabs added 2026-12-10. Invented rows, real headers, so
    # every panel the production page renders is rendered here too - a
    # rehearsal host that offered a tab no columns is a rehearsal of
    # nothing.
    queue, qa0900, escalations = [], [], []
    for index, (staff_id, person) in enumerate(ROSTER):
        row = [""] * len(QUEUE_HEADER)
        row[QUEUE_HEADER.index("Task ID")] = f"TMP-SYN-{index:04d}"
        row[QUEUE_HEADER.index("Assigned To")] = person
        row[QUEUE_HEADER.index("Publisher")] = "SYNTHETIC"
        row[QUEUE_HEADER.index("Task Title")] = (
            "Invented task, not a real assignment")
        row[QUEUE_HEADER.index("Priority")] = "TASK"
        row[QUEUE_HEADER.index("Assignment Date")] = WORK_DATES[0]
        row[QUEUE_HEADER.index("Current Status")] = "OPEN"
        row[QUEUE_HEADER.index("Sync Status")] = (
            ["PENDING_SYNC", "SYNCED", "SYNC_FAILED"][index % 3])
        row[QUEUE_HEADER.index("Task Source")] = (
            ["DISCORD_BOT", "TEAM_LEAD", "DASHBOARD", ""][index % 4])
        if row[QUEUE_HEADER.index("Sync Status")] == "SYNCED":
            row[QUEUE_HEADER.index("BP Ref (Phase 2)")] = f"BP-SYN-{index}"
        queue.append(row)

        qa = [""] * len(QA0900_HEADER)
        qa[QA0900_HEADER.index("Work Date")] = WORK_DATES[0]
        qa[QA0900_HEADER.index("Snapshot At")] = WORK_DATES[0] + "T09:00:01"
        qa[QA0900_HEADER.index("Employee")] = person
        qa[QA0900_HEADER.index("Staff ID")] = str(staff_id)
        qa[QA0900_HEADER.index("Feed Health")] = "SYNTHETIC"
        qa[QA0900_HEADER.index("Assignment QA Result")] = "NOT VERIFIED"
        qa[QA0900_HEADER.index("Snapshot Basis")] = "SYNTHETIC_NOT_A_SNAPSHOT"
        qa0900.append(qa)

    esc = [""] * len(ESCALATION_HEADER)
    esc[ESCALATION_HEADER.index("Escalation ID")] = "ESC-SYN-0001"
    esc[ESCALATION_HEADER.index("Work Date")] = WORK_DATES[0]
    esc[ESCALATION_HEADER.index("Employee")] = ROSTER[0][1]
    esc[ESCALATION_HEADER.index("Trigger")] = "SYNTHETIC"
    esc[ESCALATION_HEADER.index("State")] = "INVENTED"
    esc[ESCALATION_HEADER.index("Source")] = "SYNTHETIC"
    escalations.append(esc)

    # The request tab. Header at row 1, as the worker writes it.
    requests = []
    if REQUEST_HEADER:
        for index, (_staff_id, _person) in enumerate(ROSTER[:3]):
            row = [""] * len(REQUEST_HEADER)
            ref = f"TMP-SYN-{index:04d}"
            row[REQUEST_HEADER.index("Request ID")] = (
                f"{WORK_DATES[0]}:REQ:{ref}:1")
            row[REQUEST_HEADER.index("Task ID")] = ref
            row[REQUEST_HEADER.index("Requested By")] = "SYNTHETIC"
            row[REQUEST_HEADER.index("Requested At")] = (
                WORK_DATES[0] + "T09:05:00")
            row[REQUEST_HEADER.index("State")] = REQUEST_STATES[
                index % len(REQUEST_STATES)]
            row[REQUEST_HEADER.index("Attempts")] = 0
            requests.append(row)

    built = {
        "EOD Dashboard KPIs": [KPI_HEADER] + kpis,
        "Central Task Queue": BANNER_ROWS + [QUEUE_HEADER] + queue,
        "09-00 Assignment QA": BANNER_ROWS + [QA0900_HEADER] + qa0900,
        "Escalation History": BANNER_ROWS + [ESCALATION_HEADER] + escalations,
        **({"Publish Requests": [REQUEST_HEADER] + requests}
           if REQUEST_HEADER else {}),
        "EOD Summary": [SUMMARY_HEADER] + summary,
        "15-00 EOD Validation": BANNER_ROWS + [VALIDATION_HEADER] + validation,
        "Today's Assignments": BANNER_ROWS + [ASSIGN_HEADER] + assignments,
        "Employee Task Updates": BANNER_ROWS + [UPDATE_HEADER] + updates,
    }
    built.update(archives)

    if tabs is not None:
        wanted = {t: built[t] for t in tabs if t in built}
        if wanted:
            built = wanted

    return ph_sheet.Reading(
        ph_sheet.FRESH, tabs=built, read_at=time.time(),
        title="SYNTHETIC - Utharsika PH EOD rehearsal data", error=BANNER)
