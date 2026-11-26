"""The readable, task-wise DM validation report.

What this is for
----------------
`15-00 EOD Validation` carries 32 columns and a paragraph-long `Reason`
cell per employee. It is a good audit record and a poor answer to the
question a lead actually asks: *which assigned task does this EOD line
correspond to?* This module renders the same verified facts one row per
task, so that question is answerable by reading across.

It REPLACES nothing. The audit tab keeps its figures and its provenance;
this report cites the same sources and adds no new claim of its own.

Three record types, one tab
---------------------------
* `SUMMARY` - section A, one row per employee per work date.
* `ASSIGNED_TASK` - section B, one row per actionable assigned task, with
  the EOD activity beside it where an identifier tied them together.
* `EOD_ACTIVITY` - section C, one row per EOD activity that no assigned
  task claimed.

Nothing is dropped in either direction. An assigned task with no match is
`UNMATCHED_ASSIGNED`; an EOD activity with no match is
`UNMATCHED_EOD_ACTIVITY` and still appears. Neither is a finding of fault:
on the pilot date the employee's assigned tasks carried SKUs and her EOD
was written in prose, so nothing could match and the honest output is
every row unmatched with the reason naming the source, not the person.

What this module will not do
----------------------------
* **No fuzzy matching.** Identifier equality only, through
  `collector.dm_eod_match`. Similar wording is not evidence that two
  descriptions are the same task, and a semantic match would manufacture
  completions nobody did.
* **No verified completion from a reachable page.** Only
  `staging_ai.completion_review` can say a task was independently verified.
  A page that loads shows the attribute exists now, not who changed it.
* **No score, PASS or FAIL.** `CLAUDE.md`: no scoring policy is approved.
  A task row carries a reason code; an employee row carries `REVIEW` or
  `NOT VERIFIED`.
* **No invented timestamp.** A My Work sheet's column B is the feed's
  BUILD time, so `My Work Status` is reported without a claim about when
  it was written.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import dm_eod_match as dmm

# -- record types ----------------------------------------------------------

SUMMARY = "SUMMARY"
ASSIGNED_TASK = "ASSIGNED_TASK"
EOD_ACTIVITY = "EOD_ACTIVITY"

# -- match verdicts --------------------------------------------------------

MATCHED = "MATCHED"
UNMATCHED_ASSIGNED = "UNMATCHED_ASSIGNED"
UNMATCHED_EOD = "UNMATCHED_EOD_ACTIVITY"
NOT_COMPARABLE = "NOT_COMPARABLE"

# -- cell values that are states, not measurements -------------------------

NOT_VERIFIED = "NOT VERIFIED"
NOT_CHECKED = "NOT CHECKED"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
IDENTITY_UNRESOLVED = "IDENTITY_UNRESOLVED"

#: Short reason codes. The request asked for concise codes rather than
#: multi-paragraph cells; the long provenance stays in the audit tab.
R_NO_ID_EITHER = "NO_IDENTIFIER_EITHER_SIDE"
R_NO_ID_ASSIGNED = "NO_IDENTIFIER_ON_ASSIGNED_TASK"
R_NO_ID_EOD = "NO_IDENTIFIER_IN_EOD_REPORT"
R_NO_EOD = "NO_EOD_SUBMITTED_FOR_THIS_DATE"
R_EOD_UNREAD = "EOD_SOURCE_UNAVAILABLE"
R_NOT_ON_SHEET = "NOT_ON_EMPLOYEE_SHEET"
R_NO_UPDATE = "NO_EMPLOYEE_UPDATE"
R_NO_PROOF = "CLAIMED_DONE_WITHOUT_PROOF_LINK"
R_PROOF_UNCHECKED = "PROOF_LINK_PRESENT_NOT_INSPECTED"
R_NO_REVIEW = "NO_INDEPENDENT_COMPLETION_REVIEW"
R_MATCHED = "IDENTIFIER_MATCH"


@dataclass
class TaskFacts:
    """One actionable assigned task, with whatever the sources said."""

    task_id: str                       # BP-<n>
    assigned_at: str = ""              # the post's own created_at
    description: str = ""
    delivered: str = NOT_VERIFIED      # YES / NO / NOT VERIFIED
    mywork_status: str = NOT_VERIFIED  # DONE / BLOCKED / PROGRESS / ...
    mywork_note: str = ""
    proof_link: str = ""
    verified_completed: str = NOT_VERIFIED
    review_note: str = ""


@dataclass
class ActivityFacts:
    """One parsed EOD activity. Parsed, never read from a column."""

    index: int
    description: str = ""
    duration: str = ""
    tier: str = ""


@dataclass
class EmployeeDay:
    """Everything one employee's row set is built from.

    Assembled by the runner from the authorised sources and handed over
    whole, so this module reads no database and opens no sheet - which is
    what makes every case below testable without either.
    """

    work_date: str
    employee: str
    staff_id: object
    tasks: list[TaskFacts] = field(default_factory=list)
    activities: list[ActivityFacts] = field(default_factory=list)
    eod_submitted: str = NOT_VERIFIED     # YES / NO / NOT YET DUE / ...
    eod_submitted_at: str = ""
    evidence_urls: list[str] = field(default_factory=list)
    evidence_check: str = NOT_CHECKED
    source_health: str = ""
    identity_state: str = ""
    held_excluded: int = 0
    held_reason: str = ""
    validated_at: str = ""


def _truncate(text: str, limit: int) -> str:
    """Keep a cell readable. The audit tab holds the untruncated text."""
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _match_state(day: EmployeeDay) -> tuple[dmm.MatchResult, str]:
    """The one identifier comparison for this employee-day, and its code."""
    result = dmm.match(
        [(t.task_id, t.description) for t in day.tasks],
        [a.description for a in day.activities])
    if result.comparable:
        return result, ""
    if result.no_identifiers:
        return result, R_NO_ID_EITHER
    if not result.assigned_has_identifiers:
        return result, R_NO_ID_ASSIGNED
    return result, R_NO_ID_EOD


def _task_reason(day: EmployeeDay, task: TaskFacts, matched: bool,
                 not_comparable_code: str) -> str:
    """The shortest TRUE reason for this task's verdict.

    Ordered worst-first: a task that never reached the employee cannot be
    judged on its update, and an absent EOD cannot be judged on matching.
    """
    if task.delivered == "NO":
        return R_NOT_ON_SHEET
    if day.eod_submitted == SOURCE_UNAVAILABLE:
        return R_EOD_UNREAD
    if day.eod_submitted == "NO":
        return R_NO_EOD
    if not matched and not_comparable_code:
        return not_comparable_code
    if matched:
        if task.verified_completed == "YES":
            return R_MATCHED
        return R_NO_REVIEW
    return UNMATCHED_ASSIGNED


def _mywork_reason(task: TaskFacts) -> str:
    """A second, independent note about the employee's own update."""
    status = (task.mywork_status or "").upper()
    if status in ("", NOT_VERIFIED.upper()):
        return R_NO_UPDATE
    if status == "DONE" and not task.proof_link:
        return R_NO_PROOF
    if task.proof_link:
        return R_PROOF_UNCHECKED
    return ""


def rows(headers: tuple, day: EmployeeDay) -> list[list]:
    """Sections A, B and C for one employee-day, in that order."""
    result, not_comparable = _match_state(day)
    matched_ids = result.matched_keys
    by_task: dict[object, str] = {}
    for key, token in result.pairs:
        by_task.setdefault(key, token)

    # Which activities were claimed by some assigned task.
    claimed_activities: set[int] = set()
    if result.comparable:
        assigned_blob = " ".join(t.description or ""
                                 for t in day.tasks).lower()
        for act in day.activities:
            toks = dmm.sku_tokens(act.description)
            if any(tok.lower() in assigned_blob for tok in toks):
                claimed_activities.add(act.index)

    out: list[list] = []

    def emit(cells: dict, record_type: str) -> None:
        base = {
            "Work Date": day.work_date,
            "Employee Name": day.employee,
            "Staff ID": day.staff_id,
            "Source Health": day.source_health,
            "Last Validation Time": day.validated_at,
            "Record Type": record_type,
        }
        base.update(cells)
        out.append([base.get(h, "") for h in headers])

    # -- Section A: one summary row ------------------------------------
    done = sum(1 for t in day.tasks
               if (t.mywork_status or "").upper() == "DONE")
    blocked = sum(1 for t in day.tasks
                  if (t.mywork_status or "").upper() == "BLOCKED")
    verified = sum(1 for t in day.tasks if t.verified_completed == "YES")
    with_proof = sum(1 for t in day.tasks if t.proof_link)
    unmatched_assigned = sum(1 for t in day.tasks
                             if t.task_id not in matched_ids)
    unmatched_eod = sum(1 for a in day.activities
                        if a.index not in claimed_activities)

    if day.identity_state == IDENTITY_UNRESOLVED:
        verdict, main = NOT_VERIFIED, IDENTITY_UNRESOLVED
    elif day.eod_submitted == SOURCE_UNAVAILABLE:
        verdict, main = NOT_VERIFIED, R_EOD_UNREAD
    elif not day.tasks and not day.activities:
        verdict, main = NOT_VERIFIED, "NO_TASK_IN_SCOPE_AND_NO_EOD"
    else:
        verdict = "REVIEW"
        main = not_comparable or (
            UNMATCHED_ASSIGNED if unmatched_assigned else R_NO_REVIEW)

    summary = (
        f"assigned {len(day.tasks)}; DONE {done}; BLOCKED {blocked}; "
        f"EOD activities {len(day.activities)}; matched {len(matched_ids)}; "
        f"unmatched assigned {unmatched_assigned}; unmatched EOD "
        f"{unmatched_eod}; verified completed {verified}; proof links "
        f"{with_proof}")
    if day.held_excluded:
        summary += (f"; EXCLUDED {day.held_excluded} held/undelivered "
                    f"({day.held_reason or 'never reached the sheet'})")

    emit({
        "Assigned Task ID": f"{len(day.tasks)} actionable",
        "Assigned Task Description": _truncate(summary, 480),
        "Delivered to My Work": (
            "YES" if day.tasks and all(t.delivered == "YES" for t in day.tasks)
            else NOT_VERIFIED),
        "My Work Status": f"DONE {done} / BLOCKED {blocked}",
        "DM EOD Submitted": day.eod_submitted,
        "EOD Submitted At": day.eod_submitted_at,
        "EOD Task / Activity Description": f"{len(day.activities)} activities",
        "Matching Identifier": f"{len(matched_ids)} matched",
        "Assignment ↔ EOD Match": (
            MATCHED if matched_ids else UNMATCHED_ASSIGNED),
        "Evidence URL / Reference": f"{len(day.evidence_urls)} links",
        "Evidence Check": day.evidence_check,
        "Independently Verified Completion":
            verified if verified else NOT_VERIFIED,
        "Task Validation Result": verdict,
        "Exact Reason / Missing Evidence": main,
    }, SUMMARY)

    # -- Section B: one row per assigned task --------------------------
    for task in day.tasks:
        is_matched = task.task_id in matched_ids
        token = by_task.get(task.task_id, "")
        act_desc = act_dur = act_tier = ""
        if is_matched:
            for act in day.activities:
                if token and token.lower() in (act.description or "").lower():
                    act_desc, act_dur, act_tier = (
                        _truncate(act.description, 200), act.duration,
                        act.tier)
                    break
        reason = _task_reason(day, task, is_matched, not_comparable)
        mywork = _mywork_reason(task)
        emit({
            "Assigned Task ID": task.task_id,
            "Assignment Date": task.assigned_at,
            "Assigned Task Description": _truncate(task.description, 200),
            "Delivered to My Work": task.delivered,
            "My Work Status": task.mywork_status,
            "My Work Notes": _truncate(task.mywork_note, 200),
            "My Work Proof Link": task.proof_link,
            "DM EOD Submitted": day.eod_submitted,
            "EOD Submitted At": day.eod_submitted_at,
            "EOD Task / Activity Description": act_desc,
            "EOD Reported Duration": act_dur,
            "EOD Tier": act_tier,
            # Blank, not NOT VERIFIED: there is no identifier to show, and
            # a state word in an identifier column reads like a value.
            "Matching Identifier": token,
            # Always the plain verdict. The task genuinely has no matched
            # EOD activity, which is what UNMATCHED_ASSIGNED means, and the
            # reason column says WHY - whether nothing matched or nothing
            # could be compared. The audit tab's COUNTS stay NOT_VERIFIABLE
            # when the comparison could not run, because a count there
            # would imply a measurement; a per-row verdict does not.
            "Assignment ↔ EOD Match": (
                MATCHED if is_matched else UNMATCHED_ASSIGNED),
            "Evidence Check": day.evidence_check,
            "Independently Verified Completion": task.verified_completed,
            "Task Validation Result": "REVIEW",
            "Exact Reason / Missing Evidence":
                reason + (f"; {mywork}" if mywork else ""),
        }, ASSIGNED_TASK)

    # -- Section C: EOD activities nothing claimed ---------------------
    for act in day.activities:
        if act.index in claimed_activities:
            continue
        emit({
            "Assigned Task ID": "",
            "Assigned Task Description": "",
            "DM EOD Submitted": day.eod_submitted,
            "EOD Submitted At": day.eod_submitted_at,
            "EOD Task / Activity Description": _truncate(act.description, 200),
            "EOD Reported Duration": act.duration,
            "EOD Tier": act.tier,
            "Matching Identifier": "",
            "Assignment ↔ EOD Match": UNMATCHED_EOD,
            "Evidence Check": day.evidence_check,
            "Independently Verified Completion": NOT_VERIFIED,
            "Task Validation Result": "REVIEW",
            # Said plainly, because an unmatched EOD line is the one most
            # likely to be misread as the employee inventing work.
            "Exact Reason / Missing Evidence": (
                (not_comparable or "NO_ASSIGNED_TASK_CARRIED_THIS_IDENTIFIER")
                + "; reported work not tied to an assigned task - NOT a "
                  "finding that it was not done"),
        }, EOD_ACTIVITY)

    return out


def build(headers: tuple, days: list[EmployeeDay]) -> list[list]:
    """Every employee-day's rows, grouped by employee in roster order."""
    out: list[list] = []
    for day in days:
        out.extend(rows(headers, day))
    return out
