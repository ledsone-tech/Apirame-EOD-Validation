"""The READ ME FIRST tab: what a reader needs before they open anything else.

One screen. The headline counts, the rows that need a person, the gaps, and the
legend for every status word used in the other tabs.
"""
from __future__ import annotations

from collections import Counter

from openpyxl.styles import Alignment, Font, PatternFill

from .styling import NAVY, SLATE, STATUS, headline, kv

TAB = "READ ME FIRST"
CLAIMED_DONE = ("WORK_SUBMITTED", "COMPLETED", "LISTED")


def build(wb, snap: dict, bundle: dict) -> None:
    det, evals = bundle["details"], bundle["evaluations"]
    ws = wb[TAB] if TAB in wb.sheetnames else wb.create_sheet(TAB)
    if ws.max_row > 1:
        ws.delete_rows(1, ws.max_row + 1)

    ws.sheet_view.showGridLines = False
    for col, width in {1: 34, 2: 13, 3: 78, 4: 16, 5: 16, 6: 16}.items():
        ws.column_dimensions[chr(64 + col)].width = width

    ws.cell(1, 1).value = "eBay Daily Task & EOD Validation  |  %s" % snap["workday"]
    ws.cell(1, 1).font = Font(bold=True, size=16, color=NAVY)
    ws.row_dimensions[1].height = 26
    ws.cell(2, 1).value = (
        "Read-only from the eBay Dashboard API. Source captured %s, task details %s "
        "(Asia/Colombo). Every QA verdict is PROVISIONAL." % (
            snap["captured_at_colombo"][11:19], bundle["details_captured_at_colombo"][11:19])
    )
    ws.cell(2, 1).font = Font(size=10, italic=True, color=SLATE)

    work = Counter(e["work_state"] for e in evals.values())
    evidence = Counter(e["evidence_state"] for e in evals.values())
    qa = Counter(e["qa_provisional"] for e in evals.values())
    cov = Counter(e["coverage"] for e in evals.values())
    kinds = Counter(t["task"]["task_type"] for t in det.values())
    people = {t["task"]["assignee_name"] for t in det.values()}
    carried = sum(1 for t in det.values() if int(t["task"].get("carry_count") or 0))

    row = 4
    row = headline(ws, row, "THE DAY IN NUMBERS")
    row = kv(ws, row, "Tasks on the board", len(det), "%d employees" % len(people))
    row = kv(ws, row, "Optimization / New Listing / Manual", "%d / %d / 0" % (
        kinds["OPTIMIZATION"], kinds["NEW_LISTING"]), "no Manual task exists today")
    row = kv(ws, row, "Carried over from an earlier day", carried,
             "only %d tasks are new today" % (len(det) - carried))
    row = kv(ws, row, "Claimed done", sum(work[s] for s in CLAIMED_DONE),
             "submitted, completed or listed")
    row = kv(ws, row, "Not started yet", work["NOT_STARTED"],
             "the deadline is 17:00; this is not a finding")
    row = kv(ws, row, "On hold", work["ON_HOLD"], "awaiting an administrator")
    row += 1

    row = headline(ws, row, "WHAT NEEDS A PERSON")
    row = kv(ws, row, "REVIEW", qa["REVIEW"],
             "a human decision is required - see the list below", "REVIEW")
    row = kv(ws, row, "PASS (provisional)", qa["PASS"],
             "requested work verified, within the task deadline", "PASS")
    row = kv(ws, row, "FAIL", 0,
             "never issued automatically; no approved criteria exist", "NOT_ASSESSED")
    row = kv(ws, row, "Not assessed", qa["NOT_ASSESSED"],
             "work is unfinished at the capture time", "NOT_ASSESSED")
    row += 1

    row = headline(ws, row, "THE REVIEW LIST - OPEN THESE ROWS")
    ws.cell(row, 1).value = "Task"
    ws.cell(row, 2).value = "Employee"
    ws.cell(row, 3).value = "Why it needs you"
    for col in range(1, 4):
        ws.cell(row, col).font = Font(bold=True, size=10, color=SLATE)
    row += 1
    for tid in sorted(evals, key=int):
        ev = evals[tid]
        if ev["qa_provisional"] != "REVIEW":
            continue
        ws.cell(row, 1).value = tid
        ws.cell(row, 1).font = Font(size=10, bold=True)
        ws.cell(row, 2).value = det[tid]["task"]["assignee_name"]
        ws.cell(row, 2).font = Font(size=10)
        ws.cell(row, 2).alignment = Alignment(horizontal="left")
        ws.cell(row, 3).value = ev["qa_reason"]
        ws.cell(row, 3).font = Font(size=10)
        ws.cell(row, 3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 28
        for col in range(1, 4):
            ws.cell(row, col).fill = PatternFill("solid", fgColor="FFF6E0")
        row += 1
    row += 1

    stale = sorted(
        ((int(t["task"].get("carry_count") or 0), tid, t["task"]["assignee_name"],
          t["task"].get("original_workday"), t["task"]["state"])
         for tid, t in det.items() if int(t["task"].get("carry_count") or 0) >= 20),
        reverse=True)
    if stale:
        row = headline(ws, row, "STALE TASKS - CARRIED 20 DAYS OR MORE")
        ws.cell(row, 1).value = "Task"
        ws.cell(row, 2).value = "Days"
        ws.cell(row, 3).value = "Who, since when, and where it is now"
        for col in range(1, 4):
            ws.cell(row, col).font = Font(bold=True, size=10, color=SLATE)
        row += 1
        for days, tid, who, since, state in stale:
            ws.cell(row, 1).value = tid
            ws.cell(row, 1).font = Font(size=10, bold=True)
            ws.cell(row, 2).value = days
            ws.cell(row, 2).font = Font(size=10, bold=True, color="9C0006")
            ws.cell(row, 2).fill = PatternFill("solid", fgColor="FFC7CE")
            ws.cell(row, 2).alignment = Alignment(horizontal="center")
            ws.cell(row, 3).value = "%s - first assigned %s - still %s" % (who, since, state)
            ws.cell(row, 3).font = Font(size=10)
            row += 1
        ws.cell(row, 3).value = (
            "%d of %d tasks have been carried for 20 working days or more. A task that "
            "moves to tomorrow every day is not visible as a problem in a daily view, "
            "which is why it is listed here." % (len(stale), len(det))
        )
        ws.cell(row, 3).font = Font(size=10, italic=True, color=SLATE)
        ws.cell(row, 3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 28
        row += 2

    row = headline(ws, row, "WHAT THIS REPORT CANNOT TELL YOU")
    gaps = [
        ("No EOD submission exists", "0 of 37",
         "The Dashboard has no end-of-day submission anywhere: no table, no field, no endpoint. "
         "Every EOD column is deliberately EMPTY. Decision owed: adopt the existing 17:00 task "
         "deadline as day-close, or build a real submission record."),
        ("Instructions are missing", "%d of %d" % (
            cov["NO_INSTRUCTION"] + cov["NOT_PARSEABLE"], len(det)),
         "%d tasks carry no instruction at all and %d more are too vague ('optimize', 'Low Clicks'). "
         "Requested-vs-actual can only be compared on %d tasks. Cause: 35 of 37 tasks were "
         "worker-chosen, not assigned, so nobody wrote an instruction."
         % (cov["NO_INSTRUCTION"], cov["NOT_PARSEABLE"],
            cov["MATCH"] + cov["PARTIAL"] + cov["MISMATCH"])),
        ("New Listing work is unprovable", "%d tasks" % kinds["NEW_LISTING"],
         "The listing id is typed by the worker and checked by nothing. A new listing has no "
         "earlier version to compare against, so verification is NOT_APPLICABLE by design."),
        ("Four fields never verifiable", "shipping, dispatch, returns, promotion",
         "The Dashboard itself reports these as not automatically verifiable on every "
         "Optimization task. Work there cannot be confirmed by any automated means."),
        ("This is not a 09:00 snapshot", snap["captured_at_colombo"][11:16],
         "Captured at %s. A single snapshot also cannot distinguish a task added after 09:00 "
         "from one present at 09:00." % snap["captured_at_colombo"][11:19]),
        ("QA criteria are not approved", "PROVISIONAL",
         "No approved expected-task rule, no working-day calendar, no signed-off QA thresholds. "
         "Nobody may be marked non-compliant from this report."),
    ]
    for label, value, note in gaps:
        ws.cell(row, 1).value = label
        ws.cell(row, 1).font = Font(bold=True, size=10)
        ws.cell(row, 2).value = value
        ws.cell(row, 2).font = Font(size=10, bold=True, color="9C0006")
        ws.cell(row, 2).alignment = Alignment(horizontal="center", wrap_text=True)
        ws.cell(row, 3).value = note
        ws.cell(row, 3).font = Font(size=10)
        ws.cell(row, 3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 40
        row += 1
    row += 1

    row = headline(ws, row, "WHERE TO LOOK")
    for tab, what in [
        ("Daily Overview", "one row per employee - start here"),
        ("Assigned Tasks", "every task with its instruction, deadline and source"),
        ("Activity & EOD", "one row per changed field, with before and after"),
        ("Task Reconciliation", "requested work vs actual work, and the verdict"),
        ("Task Evidence Details", "the full evidence record per task (45 columns)"),
        ("Rules & Access", "every rule, its status, and the evidence behind it"),
    ]:
        ws.cell(row, 1).value = tab
        ws.cell(row, 1).font = Font(bold=True, size=10, color=NAVY)
        ws.cell(row, 3).value = what
        ws.cell(row, 3).font = Font(size=10)
        row += 1
    row += 1

    row = headline(ws, row, "LEGEND")
    legend = [
        ("PASS", "Requested field changed, verified, within the task deadline"),
        ("REVIEW", "A person must decide. Not a failure"),
        ("VERIFIED", "A before/after pair shows a material change"),
        ("NOT_AUTOMATICALLY_VERIFIABLE", "No automated evidence can exist for this work"),
        ("MISMATCH", "A change was verified, but not in the requested field"),
        ("MISSING", "Expected evidence is absent"),
        ("PENDING", "Submitted; the marketplace has not been observed yet"),
        ("ON_TIME", "Met its own 17:00 deadline - the Dashboard's own verdict"),
        ("NOT_DUE", "The deadline has not arrived"),
        ("NOT_ASSESSED", "Work unfinished; nothing to judge yet"),
        ("NO SOURCE", "The Dashboard does not record this. Never guessed"),
    ]
    for word, meaning in legend:
        cell = ws.cell(row, 1)
        cell.value = word
        style = STATUS.get(word) or STATUS["NO SOURCE"]
        cell.fill = PatternFill("solid", fgColor=style[0])
        cell.font = Font(size=10, bold=style[2], color=style[1])
        cell.alignment = Alignment(horizontal="center")
        ws.cell(row, 3).value = meaning
        ws.cell(row, 3).font = Font(size=10)
        row += 1

    row += 1
    ws.cell(row, 1).value = (
        "Collected read-only. The collector can only issue GET requests plus session login "
        "and logout; nothing in it can write to the Dashboard."
    )
    ws.cell(row, 1).font = Font(size=9, italic=True, color=SLATE)
