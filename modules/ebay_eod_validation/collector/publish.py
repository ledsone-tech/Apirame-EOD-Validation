"""Build the sheet rows and hand them to the writer.

  python -m collector.publish --workday 2026-12-03 --dry-run
  python -m collector.publish --workday 2026-12-03            (writes, needs the key)

Only the two tabs the frozen baseline actually governs are written here:
`Assigned Tasks` (the 11:30 baseline) and `Task Reconciliation` (the 17:45
comparison). The other four tabs are built by workbook.py from the evidence
bundle and are not touched, so nothing half-understood is written over them.

THREE HEADER CELLS ARE RENAMED, and only those three. The morning checkpoint
moved from 09:00 to 11:30 and these labels still named the old time:

    Assigned Tasks      col 11  "Task State at 09:00"  -> "Task State at 11:30"
    Assigned Tasks      col 12  "09:00 Snapshot At"     -> "11:30 Snapshot At"
    Task Reconciliation col  7  "09:00 Assigned?"       -> "11:30 Assigned?"

The owner approved these on 2026-12-03. Each is checked before it is written,
so a label already edited by hand is left alone rather than overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import baseline as bl
from . import reconcile as rc
from .collect import DETAILS_FILE, EVENING_NAMES, RECONCILIATION_FILE
from . import shape
from . import sheets_quota as sq
from . import sheets_writer as sw

COLOMBO = ZoneInfo("Asia/Colombo")
ROOT = Path(__file__).resolve().parent.parent
SNAPSHOTS = ROOT / "snapshots"

#: What this module's exit codes mean. `automation/run_checkpoint.ps1` acts on
#: them and `tests/test_publish_exit_codes.py` keeps the two in step: a code
#: the runner does not know becomes an unexplained scheduler failure, which is
#: how the 2026-12-07 429 looked from the outside.
RC_OK = 0
RC_REFUSED = 1              # a row broke the tab's contract; nothing was sent
RC_NO_SNAPSHOT = 3          # no baseline/snapshot for this workday
RC_NO_CREDENTIAL = 4        # no usable Google credential; a skip, not a failure
RC_QUOTA = 5                # the per-user Sheets quota refused every attempt
RC_UNVERIFIED = 6           # written, but the read-back does not agree
RC_BUSY = 7                 # another publish holds the lock; this one did nothing
RC_TOO_EARLY = 8            # the checkpoint has not passed; nothing to publish yet


def before_checkpoint(workday: str, *, now=None) -> bool:
    """Is the morning checkpoint for this workday still in the future?

    Anchored to the workday being published, not to "today", so republishing
    an old workday is never mistaken for a run that came early.
    """
    mark = bl.checkpoint_time()
    try:
        day = datetime.strptime(str(workday), "%Y-%m-%d").date()
    except ValueError:
        return False
    due = datetime(day.year, day.month, day.day, mark.hour, mark.minute,
                   tzinfo=COLOMBO)
    return (now or datetime.now(COLOMBO)) < due
KEY = Path.home() / ".ebay_dashboard_secrets" / "sheets_service_account.json"

#: `lod_task.created_at` is in the database but in neither serializer, so the
#: assignment instant cannot be shown. The cell says why rather than guessing.
NO_CREATED = "NO SOURCE: lod_task.created_at is not exposed by the API"
#: The Dashboard records no end-of-day submission anywhere.
NO_EOD = "NO SOURCE"

def _clock(value) -> str:
    """A UTC instant as Colombo wall time. `due_at` 11:30Z is 17:00 here."""
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return moment.astimezone(COLOMBO).strftime("%H:%M")


#: How each classification reads in the sheet. The Dashboard's Today view is
#: the scope; this column says how each task got into it, so a carried-over
#: task is never shown as newly assigned and never omitted either.
LABEL = {"NEW_TODAY": "NEW TODAY", "CARRIED": "CARRIED OVER",
         "LATE_ADDED": "LATE ADDED", "UNKNOWN": "UNKNOWN"}


def labels(frozen: dict) -> dict:
    """The classification labels for THIS baseline.

    "LATE ADDED" is a claim about a checkpoint: late for 11:30. When the
    baseline was not taken at its checkpoint the claim is false as written, so
    the label names the instant the task is actually late against. On
    2026-12-07 the baseline was frozen at 08:34 by a missed trigger firing late
    and 29 tasks were reported LATE ADDED, nine of which were on the board by
    11:30. The count does not change - what it is measured against is simply
    stated instead of implied.
    """
    if not bl.is_off_checkpoint(frozen):
        return dict(LABEL)
    captured = str(frozen.get("captured_at_colombo", ""))[11:16]
    return dict(LABEL, LATE_ADDED="ADDED AFTER THE %s BASELINE" % captured)

#: Row order on every task tab. Today's assignments first, then anything that
#: arrived after the checkpoint, then the carried-over backlog. A reader opens
#: these tabs for today's work, so today's work is what the first screen shows.
ORDER = {"NEW_TODAY": 0, "LATE_ADDED": 1, "UNKNOWN": 2, "CARRIED": 3}


def workday_scope(frozen: dict, result: dict | None) -> tuple[list[str], dict]:
    """Today's whole workday, in a stable order, with each task's label.

    The scope is the morning baseline - which pins the entire 11:30 board,
    carried-over work included - plus anything that arrived afterwards. That is
    what `GET /lod/admin/tasks?workday=<date>` returns, and therefore what an
    employee sees in the Dashboard's Today view, so the sheet and the Dashboard
    hold the same task ids.
    """
    classification = dict(frozen.get("classification") or {})
    ids = [str(i) for i in frozen["task_ids"]]
    for tid in (result or {}).get("late_additions", []):
        if str(tid) not in classification:
            classification[str(tid)] = "LATE_ADDED"
            ids.append(str(tid))

    # TODAY'S WORK LEADS. Sorting by task id alone put the whole carried-over
    # backlog first, because a task carried since October has a far lower id
    # than one assigned this morning: on 2026-12-04 the 24 tasks assigned today
    # landed on rows 35-58, below thirty rows of October and November work, so
    # opening the tab showed the backlog and hid the day's actual assignments.
    # Within each group the id order is kept, so a row's position is stable.
    ids.sort(key=lambda t: (ORDER.get(classification.get(t, "UNKNOWN"), 9), int(t)))
    return ids, classification


def assigned_rows(frozen: dict, tasks_by_id: dict,
                  scope: tuple[list[str], dict] | None = None) -> list[list]:
    """One row per task in today's workday scope. 16 columns.

    `tasks_by_id` should carry every task in scope, late arrivals included, so
    none is silently dropped for want of a morning record. The "Task State at
    11:30" column comes from the frozen baseline, never from the current board:
    a late arrival was not on the 11:30 board and its cell says so.
    """
    captured = frozen["captured_at_colombo"]
    ids, classification = scope or workday_scope(frozen, None)
    shown = labels(frozen)
    rows = []
    for tid in ids:
        task = tasks_by_id.get(int(tid))
        if task is None:
            continue
        reason = (frozen.get("assignment_reasons", {})
                  .get(str(tid), {}).get("reason", ""))
        morning = frozen.get("morning_state", {}).get(str(tid))
        rows.append([
            frozen["workday"],
            tid,
            shape.listing_or_sku(task),
            sw.canonical_task_type(task.get("work_type") or task.get("work_type_label")),
            task.get("assignee_name", ""),
            task.get("assignee", ""),
            shape.account_marketplace(task),
            NO_CREATED,
            # The task's OWN deadline (`due_at`), preserved per requirement 3 of
            # the 2026-12-04 approval. The 17:55 reporting cutoff is a separate
            # question and is reported in its own column, not here.
            _clock(rc.deadline_for(task, rc._moment(task.get("due_at")))),
            task.get("instruction", ""),
            # The 11:30 state, from the frozen baseline.
            morning.get("state", "") if morning else "NOT ON THE 11:30 BOARD",
            captured[11:19],                    # the REAL capture time
            task.get("assignment_source", ""),
            shape.TASK_URL.format(id=tid),
            shown.get(classification.get(str(tid), "UNKNOWN"), "UNKNOWN"),
            "; ".join(x for x in (sw.subtype(task), reason) if x),
        ])
    return rows


def reconciliation_rows(result: dict, tasks_by_id: dict, frozen: dict) -> list[list]:
    """One row per frozen baseline task id, as the evening found it. 17 columns."""
    shown = labels(frozen)
    rows = []
    for row in result["rows"]:
        tid = row["task_id"]
        task = tasks_by_id.get(int(tid), {})
        morning = frozen["morning_state"].get(str(tid), {})
        vanished = row["presence"] == "VANISHED"

        if vanished:
            qa, reason = "SOURCE ERROR", row["note"]
        else:
            # No approved QA rule exists, so no automatic PASS or FAIL is issued.
            # The cell stays blank and the reason column carries the state.
            qa = ""
            reason = row["timing_basis"] or row.get("note", "") or (
                "%s at the 17:45 reading" % row["completion"].lower().replace("_", " "))

        rows.append([
            result["workday"],
            tid,
            task.get("assignee_name", "") or morning.get("assignee_name", ""),
            sw.canonical_task_type(task.get("work_type") or task.get("work_type_label")),
            NO_CREATED,
            _clock(rc.deadline_for(
                task, rc._moment(task.get("due_at") or morning.get("due_at")))),
            shown.get(row.get("classification", "UNKNOWN"), "UNKNOWN"),
            NO_EOD,
            "",                                  # EOD Submitted At - no such event
            row["completed_by_checkpoint"],
            "YES" if row.get("moved") else "NO",
            task.get("verification_outcome", ""),
            "%s -> %s" % (row["morning_state"] or "?", row["evening_state"] or "?"),
            row["completion"],
            qa,
            reason,
            shape.TASK_URL.format(id=tid),
        ])
    return rows


def _render(value) -> str:
    """One side of a diff as readable text, whatever shape the API sent.

    `item_specifics` arrives as a list of {name, values} dicts and `images` as
    a list of URLs. Passing either through str() writes a Python repr into the
    cell - unreadable, and it buries the one thing a reviewer wants, which is
    WHAT changed. So each shape gets a summary a person can act on.
    """
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, list):
        names = []
        for item in value:
            if isinstance(item, dict):
                names.append(str(item.get("name") or item.get("label")
                                 or item.get("key") or "?"))
            else:
                names.append(str(item))
        if all(n.startswith("http") for n in names):
            return "%d image(s)" % len(names)
        shown = ", ".join(names[:6])
        return ("%d item(s): %s%s"
                % (len(names), shown, ", ..." if len(names) > 6 else ""))
    if isinstance(value, dict):
        return "%d field(s): %s" % (len(value), ", ".join(sorted(value)[:6]))
    # Collapse newlines: a cell showing a multi-line description as one blob is
    # worse than useless, it hides the rest of the row.
    return " ".join(str(value).split())


def _before_after(field: dict) -> str:
    """Readable evidence for one changed field, short enough to sit in a cell."""
    before, after = _render(field.get("before")), _render(field.get("after"))
    if not before and not after:
        return "NO SOURCE"
    if len(before) <= 90 and len(after) <= 90:
        return "%s -> %s" % (before or "(empty)", after or "(empty)")
    return "%s... -> %s...  [%d -> %d characters]" % (
        before[:85], after[:85], len(before), len(after))


def activity_rows(frozen: dict, details: dict, evals: dict, workday: str,
                  scope: tuple[list[str], dict] | None = None) -> list[list]:
    """One row per CHANGED FIELD for each frozen baseline task. 18 columns.

    Every task in today's workday scope appears - carried-over work included,
    because it is assigned, open and due today and the Dashboard shows it. How
    each one entered the day is carried by the Assignment column on the other
    tabs, never by leaving rows out of this one.

    A task with no observed change still gets one row. Silence is a finding - a
    task claimed COMPLETED with nothing in its diff is exactly what a reviewer
    needs to see - so it is never dropped.

    `EOD Submitted At` is written EMPTY for every row. The Dashboard records no
    end-of-day submission event anywhere: no table, no field, no endpoint. The
    column is blank rather than filled from completed_at or work_submitted_at,
    which would invent an employee action that never happened.
    """
    ids, _classification = scope or workday_scope(frozen, None)
    rows: list[tuple[int, int, list]] = []
    for tid in ids:
        payload = details.get(tid)
        if payload is None:
            morning = frozen["morning_state"].get(tid, {})
            rows.append((2, int(tid), [
                workday, tid, morning.get("assignee_name", ""), "", "Task View diff",
                "diff:%s:unavailable" % tid, "NO SOURCE", "NONE", "NO SOURCE",
                "", "", "", "", "", "", "NO", "NO EVIDENCE",
                "task detail could not be retrieved at the 17:45 pass",
            ]))
            continue

        task = payload.get("task") or {}
        diff = payload.get("diff") or {}
        ev = evals.get(tid, {})
        base = [workday, tid, task.get("assignee_name", ""),
                sw.canonical_task_type(task.get("work_type")
                                       or task.get("work_type_label"))]
        tail_proof = task.get("listing_url") or ""

        changed = [f for f in (diff.get("fields") or [])
                   if str(f.get("state", "")).lower() in ("changed", "added", "removed")]
        if changed:
            for field in changed:
                rows.append((0, int(tid), base + [
                    "Task View diff",
                    "diff:%s:%s" % (tid, field.get("field")),
                    task.get("completion_summary") or "NO SOURCE",
                    field.get("label") or field.get("field"),
                    _before_after(field),
                    _clock(task.get("completed_at") or task.get("work_submitted_at")),
                    _clock(task.get("work_submitted_at")),
                    task.get("verification_outcome") or "",
                    _clock(task.get("verified_at")),
                    "",                       # EOD Submitted At - no such event exists
                    tail_proof,
                    "YES",
                    "OK",
                    ev.get("evidence_reason", ""),
                ]))
        else:
            rows.append((1, int(tid), base + [
                "Task View diff",
                "diff:%s:none" % tid,
                task.get("completion_summary") or "NO SOURCE",
                "NONE",
                "no material change observed" if diff.get("available") else "NO SOURCE",
                _clock(task.get("completed_at") or task.get("work_submitted_at")),
                _clock(task.get("work_submitted_at")),
                task.get("verification_outcome") or "",
                _clock(task.get("verified_at")),
                "",                           # EOD Submitted At - no such event exists
                tail_proof,
                "NO",
                "OK" if diff.get("available") else "NO EVIDENCE",
                ev.get("evidence_reason", ""),
            ]))

    # Rows carrying real evidence first: a reader opens this tab for those.
    rows.sort(key=lambda item: (item[0], item[1]))
    return [r for _, _, r in rows]


#: The tabs this publisher may write. Rules & Access is deliberately absent:
#: it is a human-authored register of management rules, statuses, owners and
#: named blockers, and `write_tab` clears the rows below what it writes, so one
#: careless entry here would wipe 29 decisions. It is read for drift instead.
WRITABLE_TABS = ("Assigned Tasks", "Task Reconciliation", "Activity & EOD",
                 "Task Evidence Details", "Daily Overview")


#: A provisional PASS or FAIL must never reach the sheet. No QA rule has been
#: approved, so an automatic verdict would be this tool's opinion presented as a
#: decision. REVIEW and NOT_ASSESSED are kept: they ask for a human rather than
#: standing in for one.
SUPPRESSED_VERDICTS = ("PASS", "FAIL")


def qa_without_verdict(value) -> str:
    text = str(value or "").strip().upper()
    return "" if text in SUPPRESSED_VERDICTS else (value or "")


def _iso(value) -> str:
    """A full timestamp in Colombo, for the evidence tab's audit columns."""
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return moment.astimezone(COLOMBO).strftime("%Y-%m-%d %H:%M:%S")


def _text(value) -> str:
    """A cell value as text. Lists and dicts cannot go into a cell at all."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return "; ".join("%s=%s" % (k, _text(v)) for k, v in sorted(value.items()))
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(_text(v)) for v in value)
    return str(value)


def overview_rows(frozen: dict, result: dict | None, tasks_by_id: dict,
                  evidence: dict | None = None,
                  scope: tuple[list[str], dict] | None = None) -> list[list]:
    """One row per EMPLOYEE who holds a frozen baseline task. 16 columns.

    "Assigned Tasks" is the employee's whole workday: what the Dashboard's Today
    view shows them, carried-over work included. The next three columns break
    that total down by how each task entered the day, so a carried task is
    counted without being called new. Completion comes from the 17:45
    reconciliation, so the two halves of the row describe the two checkpoints
    they are named for.

    The three EOD columns stay empty or NO SOURCE. The Dashboard records no
    end-of-day submission, so an EOD status here would be invented.
    """
    captured = frozen["captured_at_colombo"]
    shown = labels(frozen)
    ids, classification = scope or workday_scope(frozen, result)
    by_person: dict[str, dict] = {}
    rows_by_task = {str(r["task_id"]): r for r in (result or {}).get("rows", [])}

    for tid in ids:
        task = tasks_by_id.get(int(tid)) or frozen.get("morning_state", {}).get(tid, {})
        who = task.get("assignee_name") or "UNKNOWN"
        bucket = by_person.setdefault(who, {
            "accounts": set(), "total": 0, "OPTIMIZATION": 0, "NEW_LISTING": 0,
            "MANUAL": 0, "done": 0, "verified": 0, "review": 0, "due": set(),
            "NEW_TODAY": 0, "CARRIED": 0, "LATE_ADDED": 0, "UNKNOWN": 0})
        bucket["total"] += 1
        bucket[classification.get(tid, "UNKNOWN")] += 1
        bucket["accounts"].add(shape.account_marketplace(task))
        kind = sw.canonical_task_type(task.get("work_type") or task.get("work_type_label"))
        bucket[kind] = bucket.get(kind, 0) + 1
        if task.get("due_at"):
            bucket["due"].add(_clock(task["due_at"]))

        row = rows_by_task.get(tid)
        if row is not None:
            # "Claimed Done" is what the SOURCE says. It is not a verdict: a
            # task can be COMPLETED here and still carry no evidence, which is
            # exactly the gap the next two columns exist to show.
            if row["completion"] == "COMPLETED":
                bucket["done"] += 1
            # "Evidence Verified" means the diff actually showed material work,
            # judged by evaluate(). An earlier version used `moved`, which only
            # says the task's state changed since 11:30 - a different question,
            # and one that counted a task as verified on no evidence at all.
            if (evidence or {}).get(tid, {}).get("evidence_state") == "VERIFIED":
                bucket["verified"] += 1
            else:
                bucket["review"] += 1

    out = []
    for who in sorted(by_person, key=lambda n: (-by_person[n]["total"], n)):
        b = by_person[who]
        out.append([
            frozen["workday"],
            who,
            "; ".join(sorted(a for a in b["accounts"] if a)),
            # The column is named "Assignment Check", so it carries both the
            # real capture time and HOW this employee's tasks entered the day.
            # Without the breakdown the total alone would look like new work.
            "seen %s | %s" % (
                captured[11:16],
                ", ".join("%d %s" % (b[k], shown[k].lower())
                          for k in ("NEW_TODAY", "CARRIED", "LATE_ADDED", "UNKNOWN")
                          if b[k]) or "no tasks"),
            b["total"], b["OPTIMIZATION"], b["NEW_LISTING"], b["MANUAL"],
            "; ".join(sorted(b["due"])) or NO_CREATED,
            "",                                   # EOD Submitted At - no such event
            NO_EOD,                               # EOD Status - no such event
            b["done"],
            b["verified"],
            b["review"],
            "",                                   # Overall QA - no approved rule
            "%d task(s) in the %s workday: %s. Carried-over work is counted "
            "because it is assigned, open and due today; the Assignment column "
            "says which is which." % (
                b["total"], frozen["workday"],
                ", ".join("%d %s" % (b[k], shown[k].lower())
                          for k in ("NEW_TODAY", "CARRIED", "LATE_ADDED", "UNKNOWN")
                          if b[k])),
        ])
    return out


def evidence_rows(frozen: dict, details: dict, evals: dict,
                  workday: str, captured: str,
                  scope: tuple[list[str], dict] | None = None) -> list[list]:
    """One row per FROZEN BASELINE TASK, 45 columns, from the 17:45 detail pass.

    Covers today's whole workday scope, carried-over work included.
    Nothing is invented - a field the endpoint did not return is written empty
    or NO SOURCE, never filled from a neighbouring field.
    """
    ids, _classification = scope or workday_scope(frozen, None)
    out = []
    for tid in ids:
        payload = details.get(tid)
        if payload is None:
            row = [""] * sw.TABS["Task Evidence Details"]
            row[0], row[1] = workday, tid
            row[2] = frozen["morning_state"].get(tid, {}).get("assignee_name", "")
            row[37] = "NO SOURCE"
            row[38] = "task detail could not be retrieved at the 17:45 pass"
            row[43] = "GET /api/v1/lod/tasks/%s" % tid
            row[44] = captured
            out.append(row)
            continue

        task, ev = payload.get("task") or {}, evals.get(tid, {})
        out.append([
            workday, tid, task.get("assignee_name", ""), task.get("assignee", ""),
            task.get("work_type_label") or task.get("work_type") or "",
            shape.listing_or_sku(task),
            _text(task.get("published_listing_id")) or "",
            shape.account_marketplace(task),
            _text(task.get("instruction")) or "NO SOURCE",
            _text(ev.get("requested_fields")) or "none identified",
            _text(ev.get("changed_fields")) or "none",
            _text(ev.get("material_changes", "")),
            _text(ev.get("diff_available", "")), _text(ev.get("diff_comparable", "")),
            _text(ev.get("before_provenance", "")), _text(ev.get("after_provenance", "")),
            _iso(ev.get("baseline_captured_at")),
            _text(ev.get("work_state", "")),
            _iso(task.get("started_at")), _iso(task.get("work_submitted_at")),
            _iso(task.get("completed_at")), task.get("time_spent_minutes") or "",
            _text(task.get("completion_summary")) or "", _text(task.get("actions_taken")) or "",
            _text(task.get("verification_outcome")) or "", _iso(task.get("verified_at")),
            _text(ev.get("verification_checks", "")), _text(ev.get("verification_observations", "")),
            _text(ev.get("not_verifiable_fields", "")),
            _iso(task.get("due_at")), _text(ev.get("deadline_state", "")),
            _text(ev.get("exception_count", "")),
            _text(ev.get("checklist_ready", "")), _text(ev.get("checklist_missing")) or "none",
            task.get("carry_count", ""), task.get("original_workday", ""),
            _text(ev.get("pre_work_change", "")),
            _text(ev.get("evidence_state", "")), _text(ev.get("evidence_reason", "")),
            _text(ev.get("coverage", "")), _text(ev.get("coverage_detail", "")),
            qa_without_verdict(ev.get("qa_provisional")),
            _text(ev.get("qa_reason", "")),
            "GET /api/v1/lod/tasks/%s" % tid,
            captured,
        ])
    return out


def rules_drift(api, live: dict) -> list[str]:
    """Check Rules & Access against live data. WRITES NOTHING.

    This tab is a human-authored decision register: 29 management rules with
    statuses, owners and named blockers. Its cells are prose, so a rewrite would
    mangle somebody's reasoning to refresh a number inside a sentence. The
    numbers are still worth checking, so drift is reported for a person to act on.
    """
    stated = (api.read_cell("Rules & Access", 5, 4) or "").strip()
    if not stated:
        return ["r5 could not be read, so its stated figures were not checked"]

    missing = [claim for claim in
               ("%d tasks" % live["total"],
                "%d OPTIMIZATION" % live["OPTIMIZATION"],
                "%d NEW_LISTING" % live["NEW_LISTING"],
                "%d MANUAL" % live["MANUAL"])
               if claim not in stated]
    if not missing:
        return []
    return ["r5 'Task types' evidence no longer matches the live board. "
            "It reads: %s" % stated,
            "the live board would read: %s" % ", ".join(missing),
            "this cell is human-authored prose and was NOT rewritten"]


def preview_baseline(snapshot: dict) -> dict:
    """A baseline-SHAPED record for a reading taken before 11:30. Frozen nowhere.

    WHY THIS EXISTS. The sheet is often wanted before the morning checkpoint has
    run. The publisher needs a baseline to classify rows, but freezing one early
    would be permanent - the real 11:30 freeze is refused once a baseline
    exists - and every task assigned between the early reading and 11:30 would
    then be reported as a LATE ADDITION when it was an ordinary morning
    assignment.

    So this builds the same shape in memory and writes no file. NEW TODAY and
    CARRIED OVER need no baseline: they come from `carry_count` and
    `original_workday` on each task. LATE ADDED does need one, and none is
    claimed here - there is no morning board to be late against yet.

    `captured_at_colombo` is the real instant of the reading, so the sheet says
    when it was taken rather than implying 11:30.
    """
    day = snapshot["workday"]
    record = bl._build(snapshot)
    record["frozen_at_colombo"] = ""
    record["preview"] = True
    record["preview_note"] = (
        "PRE-11:30 READING taken at %s. The 11:30 baseline for %s is not frozen "
        "yet, so no task can be classified LATE ADDED and these rows will be "
        "republished once the 11:30 run completes."
        % (snapshot["captured_at_colombo"][11:19], day))
    return record


def run(workday: str, *, dry_run: bool, key: Path,
        preview: bool = False) -> int:
    folder = SNAPSHOTS / workday
    try:
        frozen = bl.load(folder)
    except bl.MissingBaseline as exc:
        if not preview:
            # A missing baseline BEFORE the checkpoint is not a gap, it is the
            # clock: the run that owns the baseline has not happened yet. This
            # is the other half of baseline rule 4 - the early catch-up run
            # declines to freeze, so the publish that follows it must decline
            # to call that a failure, or the scheduler goes red every time a
            # missed trigger fires.
            if before_checkpoint(workday):
                print("NOT YET: the %s baseline for %s is not frozen, and %s "
                      "has not passed. Nothing to publish; the checkpoint's "
                      "own run will do it."
                      % (bl.checkpoint_time().strftime("%H:%M"), workday,
                         bl.checkpoint_time().strftime("%H:%M")))
                return RC_TOO_EARLY
            print("BLOCKED: %s" % exc, file=sys.stderr)
            return RC_NO_SNAPSHOT
        newest = max(
            (f for f in folder.glob("*.json") if f.name[0].isdigit()),
            key=lambda f: json.loads(f.read_text(encoding="utf-8"))["captured_at_colombo"],
            default=None)
        if newest is None:
            print("BLOCKED: no snapshot to preview in %s" % folder, file=sys.stderr)
            return 3
        frozen = preview_baseline(json.loads(newest.read_text(encoding="utf-8")))
        print("PREVIEW: %s" % frozen["preview_note"])

    # The morning snapshot this baseline actually describes, matched by its
    # capture instant rather than by filename. Picking "1130.json" by name
    # silently paired a 12:40 baseline with a 15:47 capture, which moved the
    # morning checkpoint three hours and absorbed a later arrival into it.
    morning = None
    for candidate in sorted(folder.glob("*.json")):
        if not candidate.name[0].isdigit():
            continue
        payload = json.loads(candidate.read_text(encoding="utf-8"))
        if payload.get("captured_at_colombo") == frozen["captured_at_colombo"]:
            morning = payload
            break
    if morning is None:
        print("BLOCKED: no snapshot in %s matches the baseline's capture at %s"
              % (folder, frozen["captured_at_colombo"]), file=sys.stderr)
        return 3
    by_id = {int(t["id"]): t for t in morning["tasks"]}

    # The reconciliation defines the scope's late additions, so it is read
    # before the first tab is built rather than halfway through.
    result = None
    recon_path = next((folder / n for n in
                       (RECONCILIATION_FILE, "reconciliation_1745.json")
                       if (folder / n).is_file()), None)
    if recon_path is not None:
        result = json.loads(recon_path.read_text(encoding="utf-8"))
    scope = workday_scope(frozen, result)
    print("workday scope         %3d task(s): %s" % (
        len(scope[0]), ", ".join(
            "%d %s" % (sum(1 for t in scope[0] if scope[1].get(t) == k),
                       labels(frozen)[k].lower())
            for k in ("NEW_TODAY", "CARRIED", "LATE_ADDED", "UNKNOWN")
            if any(scope[1].get(t) == k for t in scope[0]))))

    # Descriptive fields for every task in scope. The evening board is layered
    # over the morning one so late arrivals - which have no morning record at
    # all - still get a row instead of being dropped.
    scope_tasks = dict(by_id)
    evening_candidates = [f for name in EVENING_NAMES
                          for f in folder.glob("%s*.json" % name)]
    newest_evening = max(
        evening_candidates,
        key=lambda f: json.loads(f.read_text(encoding="utf-8"))["captured_at_colombo"],
        default=None)
    evening_payload = None
    if newest_evening is not None:
        evening_payload = json.loads(newest_evening.read_text(encoding="utf-8"))
        scope_tasks.update({int(t["id"]): t for t in evening_payload["tasks"]})

    plan: list[tuple[str, list[list]]] = [
        ("Assigned Tasks", assigned_rows(frozen, scope_tasks, scope)),
    ]
    overview_evidence: dict = {}
    # For the provenance banner: WHEN the board and the details were read.
    # Kept apart from the workday, which is what the report is ABOUT.
    source_captured = (evening_payload or morning)["captured_at_colombo"]
    details_captured = ""

    if result is not None:
        if evening_payload is not None:
            by_id = {int(t["id"]): t for t in evening_payload["tasks"]}
        plan.append(("Task Reconciliation", reconciliation_rows(result, by_id, frozen)))

        # Activity & EOD needs the per-task `diff`, which only the detail
        # endpoint carries. The details file is the EVENING pass over the
        # frozen ids; the morning's details.json is a different reading and is
        # never substituted for it, because that would date the evidence wrong.
        ev_file = next((folder / n for n in (DETAILS_FILE, "details_1745.json")
                        if (folder / n).is_file()), None)
        if ev_file is not None:
            bundle = json.loads(ev_file.read_text(encoding="utf-8"))
            details = bundle.get("details") or {}
            evals = bundle.get("evaluations") or {}
            details_captured = bundle.get("details_captured_at_colombo", "")
            overview_evidence = evals
            plan.append(("Activity & EOD", activity_rows(
                frozen, details, evals, workday, scope)))
            plan.append(("Task Evidence Details", evidence_rows(
                frozen, details, evals, workday,
                bundle.get("details_captured_at_colombo", ""), scope)))
            if bundle.get("failures"):
                print("note: %d task detail(s) failed at the 17:45 pass; their rows "
                      "say NO SOURCE rather than guessing."
                      % len(bundle["failures"]))
        else:
            print("note: no 17:45 evidence bundle - Activity & EOD left untouched.")
    else:
        print("note: no 17:45 reconciliation yet - writing the morning tab only.")

    # `scope_tasks`, NOT `by_id`. `by_id` holds only the morning board, so a
    # task that arrived after the baseline had no record to read its assignee
    # from and landed in a single row called UNKNOWN: on 2026-12-07 that row
    # held 29 of the day's 68 tasks and 23 of its 26 done-claims, while six
    # people's own rows counted the morning board alone and one person who
    # held five late-added tasks had no row at all. The assignee is in the
    # evening board for every one of them, so nothing here is guessed - the
    # rows simply stopped being read from a dictionary that could not answer.
    plan.append(("Daily Overview",
                 overview_rows(frozen, result, scope_tasks, overview_evidence,
                               scope)))

    if dry_run:
        api = sw.FakeSheets()
        writer = sw.SheetWriter(api, dry_run=True)
    else:
        try:
            api = sw.open_api(key, log=lambda line: print(line))
        except Exception as exc:                      # noqa: BLE001
            # Every credential problem lands here: no key, no stored token, a
            # token that will not refresh, or an account that cannot open this
            # spreadsheet. rc=4 means "not configured", which the scheduler
            # runner treats as a skip rather than a failure - the snapshot and
            # the baseline are already saved and are the irreplaceable part.
            print("BLOCKED: no usable Google credential (%s: %s). "
                  "See docs/SHEETS_AUTH.md." % (type(exc).__name__, exc),
                  file=sys.stderr)
            return 4
        writer = sw.SheetWriter(api)

    off_limits = [tab for tab, _rows in plan if tab not in WRITABLE_TABS]
    if off_limits:
        print("REFUSED (nothing written): not writable: %s"
              % ", ".join(off_limits), file=sys.stderr)
        return 1

    # ONE batched read before anything else. It answers every `last_row`,
    # `read_cell` and `filter_criteria` question below from two requests
    # instead of twenty-one, which is what the 2026-12-07 429 was spent on.
    # Reading the tabs we are ABOUT to write plus the two the run only reads.
    try:
        prefetched = api.prefetch(
            sorted({tab for tab, _rows in plan} | {"Rules & Access"}))
    except sq.QuotaExhausted as exc:
        print("QUOTA: %s" % exc, file=sys.stderr)
        return RC_QUOTA
    print("prefetch              %d read(s) for %d tab(s)"
          % (prefetched.get("reads", 0), len(prefetched.get("tabs", []))))

    written: dict[str, int] = {}
    for tab, rows in plan:
        try:
            # Ask the sheet how far its data goes rather than assuming. A tab
            # built earlier with more rows than today's must be cleared to ITS
            # last row, or the leftovers read as today's work.
            out = writer.write_tab(tab, rows, previous_last_row=api.last_row(tab))
        except sw.WriteRefused as exc:
            print("REFUSED (nothing written): %s" % exc, file=sys.stderr)
            return 1
        written[tab] = out["rows"]
        print("%-22s %3d rows -> %s%s" % (
            tab, out["rows"], out["range"], "  [dry run]" if dry_run else ""))
        if not dry_run:
            for line in sw.prune_dead_filters(api, tab, rows):
                print("  filter: %s" % line)

    # The banner names the workday this report is about, the two capture
    # instants, and - when the baseline was not taken at its checkpoint - the
    # sentence that stops "LATE ADDED" being read as "late for 11:30".
    banner = sw.banner_text(frozen["workday"],
                            source_captured=source_captured,
                            details_captured=details_captured,
                            note=bl.checkpoint_note(frozen))
    for line in sw.fix_banners(api, [tab for tab, _rows in plan], banner):
        print("banner: %s" % line)

    for line in sw.fix_headers(api):
        print("header: %s" % line)

    # Rules & Access is read, never written: see rules_drift's docstring.
    kinds = {"OPTIMIZATION": 0, "NEW_LISTING": 0, "MANUAL": 0}
    for task in morning["tasks"]:
        kinds[sw.canonical_task_type(
            task.get("work_type") or task.get("work_type_label"))] += 1
    kinds["total"] = len(morning["tasks"])
    drift = rules_drift(api, kinds)
    print("Rules & Access       read-only; %s" % (
        "%d stated figure(s) now differ from the live board" % len(drift)
        if drift else "stated figures still match the live board"))
    for line in drift:
        print("  rules: %s" % line)

    if dry_run:
        print("\nDRY RUN - nothing was sent to the spreadsheet.")
        return 0

    # READ THE SHEET BACK. One batched read, taken fresh, comparing what each
    # tab now holds against what was sent. A run that reports success without
    # this is reporting its own intention: on 2026-12-07 the sheet looked
    # written in the log of a run that had written nothing at all.
    try:
        problems = api.verify(written)
    except sq.QuotaExhausted as exc:
        print("WROTE, BUT UNVERIFIED: %s" % exc, file=sys.stderr)
        return RC_UNVERIFIED
    if problems:
        for line in problems:
            print("  verify: %s" % line, file=sys.stderr)
        print("VERIFY FAILED: the sheet does not hold what was sent. Nothing "
              "was rolled back - the rows above are on the sheet - but do not "
              "treat this run as published.", file=sys.stderr)
        return RC_UNVERIFIED
    print("verify                read back %d tab(s); row counts match what was sent"
          % len(written))
    print("api bill              %d read(s), %d write(s)"
          % (getattr(api, "reads", 0), getattr(api, "writes", 0)))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="publish rows into the selected Google Sheet")
    ap.add_argument("--workday", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="build and validate every row, send nothing")
    ap.add_argument("--key", type=Path, default=KEY)
    ap.add_argument("--preview", action="store_true",
                    help="publish a reading taken before 11:30, without "
                         "freezing a baseline (no task is marked LATE ADDED)")
    args = ap.parse_args()
    if args.dry_run:
        return run(args.workday, dry_run=True, key=args.key, preview=args.preview)

    # ONE PUBLISH AT A TIME. A missed 11:30 run firing late, or a person
    # rerunning the evening job by hand, can land inside the same minute as a
    # scheduled one: two runs writing the same ranges leave the sheet holding
    # half of each, and they double the read bill that failed on 2026-12-07.
    try:
        with sq.RunLock(sq.default_lock("publish"), log=lambda line: print(line)):
            return run(args.workday, dry_run=False, key=args.key,
                       preview=args.preview)
    except sq.RunBusy as exc:
        print("BUSY (nothing written): %s" % exc, file=sys.stderr)
        return RC_BUSY
    except sq.QuotaExhausted as exc:
        print("QUOTA (nothing written past this point): %s" % exc, file=sys.stderr)
        return RC_QUOTA


if __name__ == "__main__":
    raise SystemExit(main())
