"""Escalation History rows for Digital Marketing, and what must NOT escalate.

Nothing here transmits anything. Digital Marketing's `escalation` block has
`send_enabled: false`, `approved_by: null` and an EMPTY `tiers` list, so
there is no approved recipient for any DM exception. Every row is therefore
recorded at tier 0 with recipient `NOT_APPROVED` and state
`SUPPRESSED_UNAPPROVED`: an exception a human can read, addressed to nobody.
Inventing a recipient would be the one unrecoverable mistake here - a real
person's name against a judgement nobody approved sending.

The shared vocabulary (states, `dedupe_key`, the trigger codes Team 18
already uses) is imported from `collector.escalation` rather than restated.
Team 18's routing is untouched: nothing in this module runs for that team.

Two things deliberately do NOT escalate
---------------------------------------
**A missing DM Dashboard EOD.** MD-064 establishes a 15:00 deadline for the
MY WORK SHEET. No DM Dashboard submission deadline has been approved by
anybody, and the measured behaviour is that these reports arrive in the
evening - one was filed at 17:47 SL on 2026-11-25 and 17:49 SL the day
before. Escalating its absence at 15:00 would invent a deadline and then
report people for breaking it. `refusals()` records the refusal so the
decision is visible rather than merely absent.

**Lateness of a My Work update.** `person_board_event` ingestion is stale
and column B of a My Work sheet is the feed's BUILD stamp, not the
employee's edit time, so no reliable per-task update timestamp exists. The
ABSENCE of an update is a state the source does support, and that is what
`NO_UPDATE_1500` reports - never that it arrived late.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import escalation as esc

#: Digital Marketing exceptions that the sources actually support. The three
#: not already in `collector.escalation` are defined here rather than added
#: there, so Team 18's routing table is not widened by a DM requirement.
T_GATE_HELD = "GATE_HELD_NOT_DELIVERED"
T_IDENTITY_UNRESOLVED = "IDENTITY_UNRESOLVED"
T_SHEET_DB_DISAGREE = "SHEET_DB_DISAGREEMENT"

#: Reused unchanged from the Team 18 vocabulary.
T_NO_UPDATE = esc.T_NO_UPDATE
T_BLOCKED = esc.T_PARTIAL_BLOCKED
T_DONE_NO_PROOF = esc.T_DONE_NO_PROOF
T_SOURCE_FAILURE = esc.T_SOURCE_FAILURE

#: No approved tier or recipient exists for Digital Marketing.
DM_TIER = 0
NO_RECIPIENT = "NOT_APPROVED"
DM_STATE = esc.SUPPRESSED_UNAPPROVED

#: Why a DM escalation is never addressed to anyone.
NO_RECIPIENT_BLOCKER = (
    "config/dm_pilot.json escalation: send_enabled false, approved_by null, "
    "tiers empty. No approved recipient exists for Digital Marketing, so "
    "this is recorded for a human to read and nothing is transmitted."
)

#: Feed states that mean "this employee has no My Work sheet configured",
#: as distinct from "their sheet exists and failed to read today". The first
#: is a mapping gap already reported as a run blocker; the second is a
#: source fault worth a supervisor's attention.
NOT_CONFIGURED_STATES = frozenset({"NO_SHEET", "", None})

#: And why that gap is not escalated.
NO_SHEET_CONFIGURED = (
    "no My Work sheet is configured for this employee, so there is nothing "
    "to read and nothing to judge. Reported as a run blocker and on the DM "
    "Sheet Links tab; escalating it daily would bury the exceptions that "
    "are about work. Supplying the mapping is a human act - "
    "mapping_confirmed is false for every DM member."
)

#: The reason a missing DM Dashboard EOD is not an escalation.
NO_DASHBOARD_DEADLINE = (
    "no DM Dashboard EOD submission deadline is approved. MD-064's 15:00 is "
    "the MY WORK sheet deadline; these reports are observed arriving in the "
    "evening. Escalating this would invent a deadline."
)


@dataclass
class EmployeeFacts:
    """What the 15:00 computation already worked out for one employee.

    Passed in rather than recomputed so an escalation can never disagree
    with the row published beside it on `15-00 EOD Validation`.
    """

    staff_id: int
    employee: str
    feed: str
    tasks_in_scope: int = 0
    not_on_sheet: int = 0
    claimed: int = 0
    with_proof: int = 0
    blocked: int = 0
    no_update: int = 0
    held: int = 0
    eod_state: str = "NOT_READ"
    eod_source: str = ""
    held_refs: list = field(default_factory=list)
    not_on_sheet_refs: list = field(default_factory=list)


def _row(headers, work_date, collected_at, trigger, facts, reason,
         task_ref="") -> list:
    """One Escalation History row, in the tab's published column order."""
    key = esc.dedupe_key(work_date=work_date, trigger=trigger,
                         subject=str(facts.staff_id), tier=DM_TIER)
    by_name = {
        "Escalation ID": key,
        "Work Date": work_date,
        "Trigger": trigger,
        "Task ID": task_ref,
        "Employee": facts.employee,
        "Tier": DM_TIER,
        "Recipient": NO_RECIPIENT,
        "Reason": reason,
        "State": DM_STATE,
        "Created At": collected_at,
        "Acknowledged At": "",
        "Resolved At": "",
        "Blocker": NO_RECIPIENT_BLOCKER,
        # The completion-review columns belong to a reviewer, not to this
        # run. Left blank rather than filled with a guess.
        "Employee Completion Review": "",
        "Proof Verified": "",
        "Reviewed By": "",
        "Reviewed At": "",
        "Review Note": "",
    }
    return [by_name.get(h, "") for h in headers]


def rows(headers, work_date: str, collected_at: str,
         facts: list[EmployeeFacts]) -> list:
    """Escalation rows for every supported exception, deduplicated.

    The `Escalation ID` is `escalation.dedupe_key`, which is built only from
    the CAUSE - work date, trigger, subject, tier - and carries nothing
    about the run. So a second 15:00 pass on the same day produces the same
    id for the same exception and the writer's append guard recognises it,
    which is what keeps a re-run from doubling the tab.
    """
    out = []
    for f in facts:
        # A person with no sheet CONFIGURED is a mapping gap, not a source
        # failure. It is already reported as a run blocker and on the
        # `DM Sheet Links` tab, and escalating it would put one row per
        # unmapped employee on this tab every single day - fifteen of them
        # while only the pilot employee is mapped - burying the exceptions
        # that are about work. `refusals()` records it instead.
        if f.feed in NOT_CONFIGURED_STATES:
            continue

        # A sheet that EXISTS and did not read is a genuine source fault,
        # and it is never a finding about the person.
        if f.feed and f.feed not in ("READ_OK", "OK"):
            out.append(_row(headers, work_date, collected_at,
                            T_SOURCE_FAILURE, f,
                            f"the employee's My Work sheet reported "
                            f"{f.feed}. A source fault is never a finding "
                            f"about a person; their figures are held, not "
                            f"zeroed."))
            # Nothing below can be judged from a sheet that did not read.
            continue

        if f.eod_source and "IDENTITY_UNRESOLVED" in f.eod_source:
            out.append(_row(headers, work_date, collected_at,
                            T_IDENTITY_UNRESOLVED, f,
                            "this employee did not resolve to exactly one "
                            "DM Dashboard member by exact name. Not matched "
                            "on a near name: one EOD id already resolves to "
                            "two different people in the older EOD app."))

        if f.eod_state == "SOURCE_UNAVAILABLE":
            out.append(_row(headers, work_date, collected_at,
                            T_SOURCE_FAILURE, f,
                            "the DM Dashboard EOD source did not answer, so "
                            "this employee's submission state is NOT "
                            "VERIFIED. It is not a report that they filed "
                            "nothing."))

        if f.held:
            out.append(_row(headers, work_date, collected_at,
                            T_GATE_HELD, f,
                            f"{f.held} task(s) were accepted and closed in "
                            f"the same instant by a task gate and never "
                            f"reached this employee's sheet. A delivery "
                            f"failure for a supervisor, NOT the employee's "
                            f"workload - they are excluded from every count "
                            f"and reported under System closed.",
                            task_ref=", ".join(str(r) for r
                                               in f.held_refs[:20])))

        if f.not_on_sheet:
            out.append(_row(headers, work_date, collected_at,
                            T_SHEET_DB_DISAGREE, f,
                            f"{f.not_on_sheet} actionable task(s) are open "
                            f"in person_board_post but absent from this "
                            f"employee's own My Work sheet. The database and "
                            f"the sheet disagree; neither alone settles it.",
                            task_ref=", ".join(str(r) for r
                                               in f.not_on_sheet_refs[:20])))

        if f.blocked:
            out.append(_row(headers, work_date, collected_at, T_BLOCKED, f,
                            f"{f.blocked} task(s) marked BLOCKED by the "
                            f"employee on their own sheet. Raised so someone "
                            f"unblocks them; a block is a request for help, "
                            f"not a failure."))

        unproven = max(0, f.claimed - f.with_proof)
        if unproven:
            out.append(_row(headers, work_date, collected_at,
                            T_DONE_NO_PROOF, f,
                            f"{unproven} task(s) claimed done with no proof "
                            f"link on the sheet. Proof CONTENT was not "
                            f"inspected either way, so this is a missing "
                            f"link, not a disproved claim."))

        if f.no_update:
            out.append(_row(headers, work_date, collected_at, T_NO_UPDATE, f,
                            f"{f.no_update} task(s) in scope carry no "
                            f"employee update in column A. Timeliness is "
                            f"NOT VERIFIABLE: column B is the feed's build "
                            f"stamp, not an edit time, and person_board_event "
                            f"ingestion is stale - so this reports an ABSENT "
                            f"update, never a late one."))

    return out


def refusals(facts: list[EmployeeFacts]) -> list[dict]:
    """Exceptions deliberately NOT escalated, with the reason.

    Recorded so a reviewer can see that the decision was made rather than
    find a silent gap. These are not written to the tab; the run reports
    them so the refusal is auditable.
    """
    out = []
    for f in facts:
        if f.feed in NOT_CONFIGURED_STATES:
            out.append({"staff_id": f.staff_id, "employee": f.employee,
                        "would_have_been": "NO_MY_WORK_SHEET",
                        "refused_because": NO_SHEET_CONFIGURED})
            continue
        if f.eod_state in ("NOT_SUBMITTED", "NOT_READ"):
            out.append({"staff_id": f.staff_id, "employee": f.employee,
                        "would_have_been": "MISSING_DM_DASHBOARD_EOD",
                        "refused_because": NO_DASHBOARD_DEADLINE})
    return out
