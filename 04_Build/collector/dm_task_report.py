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

from collector import dm_evidence as ev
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
#: evidence exists but no resolver was supplied to judge it
NOT_VERIFIABLE_NO_RESOLVER = "NOT_VERIFIABLE_NO_RESOLVER"
#: the employee supplied no evidence URL at all
NOT_VERIFIABLE_NO_EVIDENCE = "NOT_VERIFIABLE_NO_EVIDENCE"
#: the member has no DM Dashboard account at all
NO_DASHBOARD_ACCOUNT = "NO_DASHBOARD_ACCOUNT"

#: What the `dm_dashboard` Evidence Check column says, in the team's own
#: words. `REFERENCE_RESOLVED` and the rest are TECHNICAL states about
#: whether a URL matched a Shopify record; a lead reading the tab wants
#: to know whether the employee attached proof at all. Both are kept -
#: the technical verdict stays on every activity and on the audit
#: report, and `Reason` carries it here too.
EVIDENCE_SUBMITTED = "EVIDENCE_SUBMITTED"
NO_EVIDENCE_SUBMITTED = "NO_EVIDENCE_SUBMITTED"
SOURCE_UNAVAILABLE_EVIDENCE = "SOURCE_UNAVAILABLE"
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
    #: `dm_evidence.Resolution` objects for the URLs this activity owns.
    #: Day-level until 2026-11-26: the evidence was parsed and then
    #: dropped on the floor, so every activity row read NOT CHECKED with
    #: an empty identifier while thirty-one usable URLs sat in memory.
    evidence: list = field(default_factory=list)
    #: HOW the tie-up was made - `dm_evidence.BY_DESCRIPTION` and the
    #: rest. An inferred basis is shown to the reader, never hidden.
    association_basis: str = ""
    #: this activity's own evidence state, not the day's
    evidence_check: str = NOT_CHECKED

    @property
    def evidence_is_uncertain(self) -> bool:
        from . import dm_evidence as _ev
        return self.association_basis in _ev.UNCERTAIN_BASES

    def identifier_cell(self) -> str:
        """Every distinct identifier this activity resolved to."""
        out, seen = [], set()
        for r in self.evidence:
            cell = r.identifier_cell()
            if cell and cell not in seen:
                seen.add(cell)
                out.append(cell)
        return "; ".join(out)

    def evidence_cell(self) -> str:
        """The URLs as the employee wrote them, not as we normalised."""
        return chr(10).join(r.ref.source_url for r in self.evidence)

    def evidence_note(self) -> str:
        """Ambiguity and bundle warnings, deduplicated."""
        out, seen = [], set()
        for r in self.evidence:
            if r.note and r.note not in seen:
                seen.add(r.note)
                out.append(r.note)
        return "; ".join(out)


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
    #: EVERY evidence line submitted, not only the links. Carries
    #: `collector.dm_dashboard_eod.EvidenceItem` objects.
    evidence_items: list = field(default_factory=list)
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
        # The count plus how many URLs no single activity could claim.
        # Those stay with the DAY rather than being spread across
        # activities to make the arithmetic look tidy.
        "Evidence URL / Reference": _evidence_summary(day),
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
            # The identifiers the employee's own evidence URLs resolve
            # to. Blank only when she supplied no URL for this activity.
            "Matching Identifier": act.identifier_cell(),
            "Evidence URL / Reference": act.evidence_cell(),
            "Assignment ↔ EOD Match": UNMATCHED_EOD,
            "Evidence Check": act.evidence_check,
            "Independently Verified Completion": NOT_VERIFIED,
            "Task Validation Result": "REVIEW",
            # Said plainly, because an unmatched EOD line is the one most
            # likely to be misread as the employee inventing work.
            # Said plainly: an unmatched EOD line is the one most
            # likely to be misread as the employee inventing work.
            "Exact Reason / Missing Evidence": "; ".join(x for x in (
                # Only when the activity really resolved nothing. The
                # day-level code says the ASSIGNED side had no
                # identifier to compare; printing it beside three
                # resolved SKUs contradicts the row's own cells.
                ((not_comparable
                  or "NO_ASSIGNED_TASK_CARRIED_THIS_IDENTIFIER")
                 if not act.evidence else
                 "NO_ASSIGNED_TASK_CARRIED_THIS_IDENTIFIER"),
                "reported work not tied to an assigned task - NOT a "
                "finding that it was not done",
                ("evidence linked to this activity by %s - REVIEW"
                 % act.association_basis) if act.evidence_is_uncertain
                else "",
                act.evidence_note(),
            ) if x),
        }, EOD_ACTIVITY)

    return out


def build(headers: tuple, days: list[EmployeeDay]) -> list[list]:
    """Every employee-day's rows, grouped by employee in roster order."""
    out: list[list] = []
    for day in days:
        out.extend(rows(headers, day))
    return out


# --------------------------------------------------------------------------
# assembling the facts from already-read sources
# --------------------------------------------------------------------------

def _status_from_update(raw: str) -> str:
    """The employee's own column A, in this report's vocabulary.

    Column A only. Column I is the system's computed status and is not the
    employee speaking, so it never reaches this report.
    """
    text = (raw or "").strip().upper()
    if not text:
        return NOT_VERIFIED
    if "BLOCK" in text:
        return "BLOCKED"
    if "DONE" in text or "100" in text:
        return "DONE"
    return "PROGRESS"


def _evidence_summary(day) -> str:
    """`15 links, 9 not tied to one activity` - the day's evidence at a
    glance, including what could not be attributed."""
    total = len(day.evidence_urls)
    if not total:
        return ""
    tied = sum(len(a.evidence) for a in day.activities)
    loose = total - tied
    if loose <= 0:
        return "%d links" % total
    return "%d links, %d not tied to one activity" % (total, loose)


def _attach_evidence(activities, parsed_evidence, query):
    """Associate parsed evidence with activities and resolve it.

    Returns the DAY's evidence state. Each activity keeps its own, so a
    day where one activity is resolved and another has nothing does not
    report a single misleading verdict for both.

    With no `query` the association still happens - it needs no database
    - but nothing is resolved and every state says so.
    """
    refs = [r for r in (ev.normalise(e.url) for e in parsed_evidence) if r]
    if not refs:
        for a in activities:
            a.evidence_check = NOT_VERIFIABLE_NO_EVIDENCE
        return NOT_VERIFIABLE_NO_EVIDENCE

    associations, _leftover = ev.associate(activities, refs)
    by_index = {a.activity_index: a for a in associations}

    all_res = []
    for act in activities:
        assoc = by_index.get(act.index)
        if assoc is None or not assoc.refs:
            act.evidence_check = NOT_VERIFIABLE_NO_EVIDENCE
            continue
        act.association_basis = assoc.basis
        if query is None:
            # Parsed and associated, but nothing was looked up. Showing
            # the URLs while claiming a check would be the same fault
            # this module was written to remove.
            act.evidence = []
            act.evidence_check = NOT_VERIFIABLE_NO_RESOLVER
            continue
        act.evidence = [ev.resolve(r, query) for r in assoc.refs]
        act.evidence_check = ev.day_state(act.evidence)
        all_res.extend(act.evidence)

    if query is None:
        return NOT_VERIFIABLE_NO_RESOLVER
    # The leftovers are resolved too: they are the day's evidence even
    # though no single activity could claim them.
    all_res.extend(ev.resolve(r, query) for r in _leftover)
    return ev.day_state(all_res)


def assemble_days(*, work_date, members, posts, sheets_by_staff,
                  reports_by_staff, reviews_by_item, split_posts,
                  is_held, read_ok, eod_state, db_state, validated_at,
                  format_minutes,
                  evidence_query=None, no_account=None) -> list[EmployeeDay]:
    """Build one `EmployeeDay` per member from sources the CALLER read.

    Reads nothing itself - no database, no sheet, no HTTP - so the 17:55
    checkpoint can pass the data it already has rather than query twice,
    and so every branch below is testable without either. The collaborators
    it cannot import without a cycle (`split_posts`, `is_held`,
    `format_minutes`) are passed in.

    `evidence_query(sql, params) -> rows` is the read-only warehouse
    reader used to turn an evidence URL into SKUs. It is OPTIONAL: when
    it is absent the evidence is still parsed and associated, and every
    state reads NOT_VERIFIABLE_NO_RESOLVER rather than pretending the
    links were checked. A resolver that cannot be reached must never
    look like a clean result.
    """
    by_staff: dict = {}
    for p in posts:
        by_staff.setdefault(p.get("staff_id"), []).append(p)

    days: list[EmployeeDay] = []
    for m in members:
        mine = by_staff.get(m.staff_id, [])
        work_posts, _notices, _unknown = split_posts(mine)
        held = [p for p in work_posts if is_held(p)]
        held_ids = {p["post_id"] for p in held}
        actionable = [p for p in work_posts if p["post_id"] not in held_ids]

        sheet = sheets_by_staff.get(m.staff_id)
        feed = sheet.read_state if sheet else "NO_SHEET"
        on_sheet = {t.bp_ref: t for t in (
            sheet.tasks if sheet and sheet.read_state == read_ok else ())}

        tasks = []
        for p in actionable:
            ref = f"BP-{p['post_id']}"
            st = on_sheet.get(ref)
            review = reviews_by_item.get(ref)
            verdict = str((review or {}).get("verdict") or "").upper()
            verified = (
                "YES" if (verdict == "COMPLETED_VERIFIED"
                          and (review or {}).get("proof_is_link")
                          and (review or {}).get("proof_matches_task"))
                else ("NO" if review else NOT_VERIFIED))
            tasks.append(TaskFacts(
                task_id=ref,
                assigned_at=(p["created_at"].isoformat(timespec="seconds")
                             if p.get("created_at") else ""),
                description=p.get("text") or "",
                delivered=("YES" if st is not None
                           else ("NO" if feed == read_ok else NOT_VERIFIED)),
                mywork_status=(_status_from_update(
                    getattr(st, "employee_update_raw", ""))
                    if st is not None else NOT_VERIFIED),
                mywork_note=(getattr(st, "note", "") or "") if st else "",
                proof_link=(getattr(st, "proof_link", "") or "") if st else "",
                verified_completed=verified,
                review_note=f"completion_review={verdict or 'NONE'}"))

        report = reports_by_staff.get(m.staff_id)
        activities: list[ActivityFacts] = []
        evidence: list[str] = []
        evidence_items: list = []
        day_check = NOT_VERIFIABLE_NO_EVIDENCE
        if eod_state != "OK":
            submitted, at = SOURCE_UNAVAILABLE, ""
        elif m.staff_id in (no_account or ()):
            # Recorded in the config as having NO DM Dashboard account.
            # Calling that IDENTITY_UNRESOLVED would blame our own
            # matching for how the team is simply set up, and would bury
            # the members we genuinely cannot resolve among them.
            submitted, at = NO_DASHBOARD_ACCOUNT, ""
        elif m.staff_id not in reports_by_staff:
            # Resolved to no Dashboard member by EXACT name. Never a near
            # name: one EOD id already resolves to two different people.
            submitted, at = IDENTITY_UNRESOLVED, ""
        elif report is None:
            submitted, at = "NO", ""
        else:
            submitted = "LEAVE" if report.is_leave else "YES"
            at = (report.submitted_at.isoformat(timespec="seconds")
                  if report.submitted_at else "")
            activities = [
                ActivityFacts(
                    index=t.index, description=t.description,
                    duration=(format_minutes(t.minutes) or t.time_raw or ""),
                    tier=" ".join(x for x in (t.tier_code,
                                              t.tier_description) if x))
                for t in report.tasks]
            evidence = [e.url for e in report.evidence]
            evidence_items = list(report.evidence_items)
            day_check = _attach_evidence(activities, report.evidence,
                                         evidence_query)

        days.append(EmployeeDay(
            work_date=work_date, employee=m.label, staff_id=m.staff_id,
            tasks=tasks, activities=activities,
            eod_submitted=submitted, eod_submitted_at=at,
            evidence_urls=evidence, evidence_items=evidence_items,
            evidence_check=day_check,
            source_health=(f"staging_ai {db_state}; My Work {feed}; "
                           f"DM Dashboard {eod_state}"),
            identity_state=(IDENTITY_UNRESOLVED
                            if submitted == IDENTITY_UNRESOLVED else ""),
            held_excluded=len(held),
            held_reason=("gate-held, closed on insert, never rendered to the "
                         "sheet" if held else ""),
            validated_at=validated_at))
    return days


# --------------------------------------------------------------------------
# the two reader-facing tabs
# --------------------------------------------------------------------------

def _joined(values, limit=3, sep="; "):
    """At most `limit` items, then a count. A cell nobody can read is
    not evidence."""
    vals = [str(v) for v in values if str(v).strip()]
    if not vals:
        return ""
    head = sep.join(vals[:limit])
    extra = len(vals) - limit
    return head + (" +%d more" % extra if extra > 0 else "")


#: Google Sheets refuses a cell over 50,000 characters. The whole
#: submission is kept up to this, and what is dropped is NAMED rather
#: than silently cut - a reader must never mistake a truncated cell
#: for the whole of what somebody submitted.
CELL_LIMIT = 45000


def _all_evidence_cell(items: list) -> str:
    """Every evidence line as the employee wrote it, in her order.

    The kind is prefixed as a reading aid for a long cell. It is not a
    verdict: IDENTIFIER means digits shaped like a store id were found
    in the line, never that anything was resolved or done.
    """
    if not items:
        return ""
    lines, used, dropped = [], 0, 0
    for it in items:
        row = "[%s] %s" % (it.kind, it.text)
        if used + len(row) + 1 > CELL_LIMIT:
            dropped += 1
            continue
        lines.append(row)
        used += len(row) + 1
    if dropped:
        lines.append("... %d further evidence line(s) submitted but not "
                     "shown: this cell is at the %d-character limit. "
                     "The full submission is in the DM Dashboard "
                     "report." % (dropped, CELL_LIMIT))
    return chr(10).join(lines)


def _evidence_summary_cell(items: list) -> str:
    """How much was submitted, and of what kind."""
    if not items:
        return ""
    counts = {}
    for it in items:
        counts[it.kind] = counts.get(it.kind, 0) + 1
    parts = ["%d %s" % (n, k)
             for k, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    ids = sum(len(it.identifiers) for it in items)
    out = "%d item(s): %s" % (len(items), ", ".join(parts))
    if ids:
        out += "; %d store identifier(s) found (found, NOT resolved)" % ids
    return out


def dashboard_rows(headers: tuple, days: list) -> list:
    """`dm_dashboard`: ONE row per employee, answering one question.

    Did this person file an EOD today, what did they say they did, and
    does any of it point at a product we can name. The twenty-five
    column version carried summary lines, assigned tasks and reported
    activities interleaved, and the project owner could not read it.
    """
    out = []
    for day in days:
        acts = list(day.activities)
        resolved, checks = [], set()
        for a in acts:
            cell = a.identifier_cell()
            if cell:
                resolved.append(cell)
            checks.add(a.evidence_check)

        # Three plain answers, in this order. The order matters: a
        # report we could not READ must never be reported as a report
        # with no evidence, which would read as a finding about the
        # employee when it is a fact about our own sources.
        unreadable = day.eod_submitted in (
            SOURCE_UNAVAILABLE, IDENTITY_UNRESOLVED, NO_DASHBOARD_ACCOUNT)
        if unreadable:
            check = SOURCE_UNAVAILABLE_EVIDENCE
        elif day.evidence_urls or day.evidence_items:
            # A product id, a campaign name or a measured figure is
            # evidence. Requiring a URL here reported eight of the
            # sixteen members as having submitted nothing.
            check = EVIDENCE_SUBMITTED
        else:
            check = NO_EVIDENCE_SUBMITTED

        reasons = []
        if day.eod_submitted == NO_DASHBOARD_ACCOUNT:
            reasons.append("this member has no DM Dashboard account")
        elif day.eod_submitted == "NO":
            reasons.append("no EOD report filed for this work date")
        if day.held_excluded:
            reasons.append("%d task(s) held by a gate and never shown to "
                           "them - excluded, not their failure"
                           % day.held_excluded)
        if acts and not resolved and not day.evidence_items:
            reasons.append("reported work carries no product or collection "
                           "link we could resolve")
        elif acts and not resolved and day.evidence_items:
            reasons.append("%d evidence item(s) submitted, none of them a "
                           "resolvable product or collection link - this "
                           "is a limit of the link check, not a finding "
                           "about this employee" % len(day.evidence_items))
        # Never silent about the ceiling: a resolved link proves WHICH
        # page was referenced, never that it was changed or by whom.
        if resolved:
            reasons.append("%d of %d link(s) resolve to a real product or "
                           "collection (%s); this is NOT proof the change "
                           "was made or who made it"
                           % (len(resolved), len(day.evidence_urls),
                              ev.REFERENCE_RESOLVED))
        elif day.evidence_urls and not unreadable:
            # The technical state is kept rather than dropped: proof was
            # attached but nothing in it matched a Shopify record.
            reasons.append("proof attached but no link resolved to a "
                           "Shopify record (%s)" % ev.REFERENCE_UNRESOLVED)

        # The EOD's own numbered list, in full. Truncating it to four
        # answered "how many" when the question was "what".
        work = chr(10).join("%d. %s" % (a.index, a.description)
                            for a in acts)
        # Which activities the employee's own evidence lines up with.
        # `dm_evidence.associate` ties a URL to an activity only on the
        # employee's own words - the handle's words appearing in her
        # description - or on a host-and-count agreement it marks for
        # REVIEW. Never on position alone.
        tied = [a for a in acts if a.evidence]
        unsure = [a for a in tied if a.evidence_is_uncertain]
        if not acts:
            match = ""
        elif not day.evidence_urls:
            # The association in `dm_evidence` ties a LINK to an
            # activity. With no link there is nothing to tie, which
            # is a limit of the comparison and not a finding about
            # the employee - so it must not read as one.
            match = ("NOT_COMPARABLE (%d evidence item(s) submitted, "
                     "none of them a link to match on)"
                     % len(day.evidence_items)
                     if day.evidence_items else "NO_EVIDENCE")
        elif not tied:
            match = "NO_TASK_MATCHED (%d link(s) not tied to a task)"                 % len(day.evidence_urls)
        else:
            match = "%d of %d tasks have matching evidence" % (len(tied),
                                                               len(acts))
            if unsure:
                match += " - %d by inference, REVIEW" % len(unsure)

        cells = {
            "Work Date": day.work_date,
            "Employee": day.employee,
            "Staff ID": day.staff_id,
            "EOD Submitted": day.eod_submitted,
            "Submitted At": day.eod_submitted_at,
            "Activities Reported": len(acts),
            "Reported Work": work,
            # As she wrote them, tracking query and all: a reader pastes
            # these into a browser to check the work.
            "Evidence URLs": chr(10).join(day.evidence_urls),
            "Evidence Matches Task": match,
            "All Evidence Submitted": _all_evidence_cell(
                day.evidence_items),
            "Evidence Summary": _evidence_summary_cell(
                day.evidence_items),
            "Resolves To": _joined(resolved, limit=3),
            "Evidence Check": check,
            "Reason": "; ".join(reasons),
        }
        out.append([cells.get(h, "") for h in headers])
    return out


def summary_rows(headers: tuple, days: list, *, cutoff_at: str = "",
                 basis: str = "") -> list:
    """`DM EOD Summary`: Team 18's own EOD Summary columns.

    Imported rather than retyped, so a lead who reads one workbook reads
    the other. One row per employee per work date.
    """
    out = []
    for day in days:
        tasks = list(day.tasks)
        acts = list(day.activities)
        claimed = [t for t in tasks if t.mywork_status == "DONE"]
        blocked = [t for t in tasks
                   if t.mywork_status in ("BLOCKED", "PROGRESS")]
        verified = [t for t in tasks if t.verified_completed == "YES"]
        no_proof = [t for t in claimed if not t.proof_link]
        listings = []
        for a in acts:
            cell = a.identifier_cell()
            if cell:
                listings.append(cell)

        # The SAME identifier comparison the detailed rows use, so
        # the summary cannot claim a match the detail does not show.
        result, no_id_code = _match_state(day)
        paired = {ref for ref, _act in result.pairs}
        matched = [t for t in tasks if t.task_id in paired]
        if not tasks:
            state, result = "NO_TASK_IN_SCOPE", "REVIEW"
        elif not acts:
            state, result = "NO_EOD_TO_COMPARE", "REVIEW"
        elif matched:
            state, result = "MATCHED", "REVIEW"
        else:
            state, result = "NO_SHARED_IDENTIFIER", "REVIEW"

        reason = []
        if day.held_excluded:
            reason.append("%d assigned today were held by a gate and never "
                          "reached their sheet - excluded from the count, "
                          "not their failure" % day.held_excluded)
        if state == "NO_SHARED_IDENTIFIER":
            reason.append("neither side carries an identifier the other "
                          "does: the assigned text names no SKU and the "
                          "EOD names no task reference, so no row can be "
                          "paired without guessing")
        reason.append("no score, PASS or FAIL is issued")

        cells = {
            "Summary Key": "%s:%s" % (day.work_date, day.staff_id),
            "Work Date": day.work_date,
            "Employee": day.employee,
            "Staff ID": day.staff_id,
            "Assigned Actionable": len(tasks),
            "Delivered": len([t for t in tasks if t.delivered == "YES"]),
            "EOD Activities": len(acts),
            "EOD Submitted": day.eod_submitted,
            "Submitted At": day.eod_submitted_at,
            "EOD Cutoff At": cutoff_at,
            "Timeliness": NOT_VERIFIED,
            "Assigned Tasks": _joined([t.task_id for t in tasks], limit=4),
            "EOD Listings Reported": _joined(listings, limit=3),
            "Assigned vs Reported": "%d assigned / %d reported"
                                    % (len(tasks), len(acts)),
            "Match State": state,
            "Match Result": "%d of %d assigned matched an EOD line"
                            % (len(matched), len(tasks)) if tasks else "",
            "EOD Reported Work": _joined([a.description for a in acts],
                                         limit=4),
            "Claimed Done": len(claimed),
            "Verified Done": len(verified),
            "Pending / Blocked": len(blocked),
            "Missing Proof": len(no_proof),
            "Excluded Not Employee Fault": day.held_excluded,
            "Source Health": day.source_health,
            "Validated At": day.validated_at,
            "Snapshot Basis": basis,
            "Result": result,
            "Reason": "; ".join(reason),
        }
        out.append([cells.get(h, "") for h in headers])
    return out
