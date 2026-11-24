"""Two assignment sources, one evidence source.

The correction this module exists to encode
-------------------------------------------
A task can only be ASSIGNED by:

* **My Work** - `staging_ai.person_board_post`
* **the Central Task Queue** - published, given a BP reference, and
  delivered into My Work

The **PH Dashboard Daily Task Register** (`ph_dashboard.public.daily_task`)
assigns nothing. It is what the employee writes at the END of the day
about work they already did: category, seller account, description,
product ids, hours, outcome, a proof link, and a claimed status.

The earlier pass treated it as a third assignment source. That was
wrong, and the wrongness was not cosmetic:

* it counted self-reported EOD rows towards "assigned", so a person who
  wrote up four tasks looked like they had been given four;
* it asked whether the register was "registered by 09:00", which no
  employee is expected to do - the register is filled in the evening;
* it was one approval away from raising LATE against 7 of 7 submissions
  for missing a 15:00 deadline that does not apply to it.

So the vocabulary below keeps two questions apart, permanently:

    was the assigned work DONE?        <- My Work + Central Queue
    is there EOD EVIDENCE for it?      <- the register

A verdict on the first may never be derived from the second alone.

Why matching is deliberately hard
---------------------------------
The register stores **no BP task reference**. There is therefore no key
that joins a register row to an assigned task, and the temptation is to
join on (employee, work date) - which would silently credit any
assigned task with any summary the same person wrote that day.

`match_summary()` refuses that. It matches only on evidence a human
could check - a shared product id, a shared account, a shared listing
id - and when it cannot, it returns
`EOD_SUMMARY_PRESENT_UNMATCHED` rather than a guess.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- the two real assignment sources -------------------------------------
MY_WORK = "MY_WORK"
CENTRAL_TASK_QUEUE = "CENTRAL_TASK_QUEUE"
ASSIGNMENT_SOURCES = (MY_WORK, CENTRAL_TASK_QUEUE)

# --- the evidence source. NOT an assignment source. ----------------------
PH_DAILY_REGISTER = "PH_DAILY_REGISTER"

#: The label the brief requires wherever register content is shown, so a
#: reader can never mistake it for work somebody was given.
SELF_REPORTED = "SELF_REPORTED_EOD"

SOURCE_COLOURS = {
    MY_WORK: "#FCE4EC",             # light pink
    CENTRAL_TASK_QUEUE: "#E3F2FD",  # light blue
    PH_DAILY_REGISTER: "#EDE7F6",   # light purple, evidence issues only
}

# --- assigned-task verification -----------------------------------------
ASSIGNED_AND_DELIVERED = "ASSIGNED_AND_DELIVERED"
CLAIMED_DONE = "CLAIMED_DONE"
EMPLOYEE_UPDATE_MISSING = "EMPLOYEE_UPDATE_MISSING"
VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
INCOMPLETE = "INCOMPLETE"
BLOCKED = "BLOCKED"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
NOT_DELIVERED = "NOT_DELIVERED"

# --- EOD summary presence, timing and linkage ----------------------------
EOD_SUMMARY_PRESENT = "EOD_SUMMARY_PRESENT"
EOD_SUMMARY_MISSING = "EOD_SUMMARY_MISSING"
EOD_SUMMARY_PRESENT_UNMATCHED = "EOD_SUMMARY_PRESENT_UNMATCHED"
EOD_SUMMARY_MATCH_CONFIRMED = "EOD_SUMMARY_MATCH_CONFIRMED"
EOD_SUMMARY_MATCH_UNVERIFIED = "EOD_SUMMARY_MATCH_UNVERIFIED"
EOD_SUMMARY_SUBMITTED_AFTER_CUTOFF = "EOD_SUMMARY_SUBMITTED_AFTER_CUTOFF"
EOD_SUMMARY_WITHIN_CUTOFF = "EOD_SUMMARY_WITHIN_CUTOFF"

# --- proof ---------------------------------------------------------------
PROOF_MISSING = "PROOF_MISSING"
PROOF_PRESENT_NOT_INSPECTED = "PROOF_PRESENT_NOT_INSPECTED"
PROOF_CONTENT_INSPECTED = "PROOF_CONTENT_INSPECTED"

NV = "NOT VERIFIED"


class SemanticsError(RuntimeError):
    """A caller tried to treat evidence as an assignment."""


def assert_not_an_assignment_source(source: str) -> None:
    """The guard that keeps the correction from eroding.

    Called by anything that counts assignments. It is cheap, and it
    turns the mistake this module was written to fix into a loud
    failure rather than a plausible number.
    """
    if source == PH_DAILY_REGISTER:
        raise SemanticsError(
            "the PH Dashboard Daily Task Register is the employee's "
            "end-of-day work summary, not an assignment source. Counting "
            "its rows as assigned tasks is the error this module exists "
            "to prevent: it credits a person with having been GIVEN the "
            "work they reported DOING. Use it as corroborating evidence "
            "for a task assigned by My Work or the Central Task Queue.")


def assigned_count(*, my_work: int | None, queue_delivered: int | None,
                   feed_ok: bool = True) -> int | str:
    """How many tasks the person was actually given.

    The register is not a term in this sum and there is no parameter
    for it. A queue task delivered into My Work is already one of
    `my_work`, so it is NOT added again - the double count the brief
    asks us to avoid.
    """
    if not feed_ok or my_work is None:
        return NV
    return int(my_work)


# -------------------------------------------------------------------------
# Matching an EOD summary to an assigned task
# -------------------------------------------------------------------------

@dataclass
class SummaryMatch:
    state: str
    basis: str = ""
    shared: tuple = ()

    @property
    def is_confirmed(self) -> bool:
        return self.state == EOD_SUMMARY_MATCH_CONFIRMED


def _ids(value) -> set:
    if value is None:
        return set()
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace(",", " ").split()]
    else:
        parts = [str(p).strip() for p in value]
    return {p for p in parts if p and p not in {"-", "--", "n/a", "N/A"}}


def match_summary(*, task_ids=None, task_account: str = "",
                  summary_ids=None, summary_account: str = "",
                  summary_present: bool = True) -> SummaryMatch:
    """Can this summary be tied to this assigned task by real evidence?

    NEVER matches on (employee, date). That pair is shared by every
    task and every summary the person touched that day, so a join on it
    would credit an assigned task with an unrelated write-up and read
    as confirmation.

    Matching is on a shared product/listing id first, because that is
    checkable by a human. A shared account alone is weaker evidence and
    returns `MATCH_UNVERIFIED`, not a confirmation.
    """
    if not summary_present:
        return SummaryMatch(EOD_SUMMARY_MISSING)

    shared = _ids(task_ids) & _ids(summary_ids)
    if shared:
        return SummaryMatch(EOD_SUMMARY_MATCH_CONFIRMED,
                            basis="shared product/listing id",
                            shared=tuple(sorted(shared)))

    a1 = (task_account or "").strip().lower()
    a2 = (summary_account or "").strip().lower()
    if a1 and a2 and a1 == a2:
        return SummaryMatch(
            EOD_SUMMARY_MATCH_UNVERIFIED,
            basis="same seller account, no shared id - an account holds "
                  "many listings, so this narrows but does not confirm")

    return SummaryMatch(
        EOD_SUMMARY_PRESENT_UNMATCHED,
        basis="a summary exists for this employee and date but carries "
              "no id or account linking it to this assigned task. The "
              "register stores no BP reference, so no join is possible "
              "without inventing one.")


def summary_timing(submitted_at, cutoff_at, *,
                   policy_approved: bool = False) -> tuple:
    """`(state, note)` for when the summary arrived.

    Records the FACT and refuses the verdict. A register submitted at
    22:20 is after a 15:00 cutoff, which is a timing observation; it is
    only LATE if a submission deadline has been approved, and none has.
    Real submission times are 17:43, 22:20, and the next morning.
    """
    if submitted_at is None:
        return EOD_SUMMARY_MISSING, ""
    if cutoff_at is None:
        return EOD_SUMMARY_PRESENT, "no cutoff supplied"
    after = submitted_at > cutoff_at
    if not after:
        return EOD_SUMMARY_WITHIN_CUTOFF, ""
    note = ("recorded as a timing fact, not a failure: no EOD submission "
            "deadline has been approved, and the register is filled in "
            "the evening by design")
    if policy_approved:
        note = "after the approved submission deadline"
    return EOD_SUMMARY_SUBMITTED_AFTER_CUTOFF, note


def proof_state(url: str | None, *, inspected: bool = False) -> str:
    """A link is not proof until somebody opened it."""
    if not (url or "").strip():
        return PROOF_MISSING
    return PROOF_CONTENT_INSPECTED if inspected \
        else PROOF_PRESENT_NOT_INSPECTED


# -------------------------------------------------------------------------
# The verdict on an assigned task
# -------------------------------------------------------------------------

@dataclass
class Verdict:
    state: str
    reason: str = ""
    evidence: str = ""
    about: str = "EMPLOYEE"


def verify_assigned_task(*, delivered: bool, employee_updated: bool,
                         claimed_done: bool, proof: str,
                         blocked: bool = False,
                         summary: SummaryMatch | None = None,
                         feed_ok: bool = True) -> Verdict:
    """Was the assigned work done? Evidence corroborates; it never decides.

    Order matters. Delivery is checked FIRST, because a task that never
    reached the person cannot be their failure - that is the lost
    BP-294275 shape, and calling it NOT_DONE would blame somebody for a
    publishing fault.
    """
    if not feed_ok:
        return Verdict(SOURCE_UNAVAILABLE,
                       reason="the assignment source did not answer, so "
                              "nothing is known about this task",
                       about="SYSTEM")
    if not delivered:
        return Verdict(
            NOT_DELIVERED,
            reason="published but never delivered to the employee's My "
                   "Work, so they never saw it",
            about="SYSTEM")
    if blocked:
        return Verdict(BLOCKED, reason="the employee reported a blocker")
    if not employee_updated:
        return Verdict(
            EMPLOYEE_UPDATE_MISSING,
            reason="delivered, but no status update by the cutoff",
            evidence=_corroboration(summary))
    if not claimed_done:
        return Verdict(INCOMPLETE, reason="updated but not reported done",
                       evidence=_corroboration(summary))

    # Claimed done. What raises that to verified?
    ps = proof_state(proof)
    if ps == PROOF_CONTENT_INSPECTED:
        return Verdict(VERIFIED_COMPLETED,
                       reason="claimed done and the proof was inspected",
                       evidence=_corroboration(summary))
    if summary is not None and summary.is_confirmed:
        return Verdict(
            CLAIMED_DONE,
            reason="claimed done, and an EOD summary matching this task "
                   "by product id corroborates it. Not VERIFIED: the "
                   "register's own Done flag is a claim too, and no "
                   "proof content has been inspected.",
            evidence=_corroboration(summary))
    return Verdict(
        CLAIMED_DONE,
        reason=("claimed done; proof link present but not inspected"
                if ps == PROOF_PRESENT_NOT_INSPECTED
                else "claimed done with no proof"),
        evidence=_corroboration(summary))


def _corroboration(summary: SummaryMatch | None) -> str:
    if summary is None:
        return EOD_SUMMARY_MISSING
    return summary.state


# -------------------------------------------------------------------------
# Evidence gaps - reviews, not assignment escalations
# -------------------------------------------------------------------------

EVIDENCE_GAP = "EOD_EVIDENCE_GAP"


@dataclass
class EvidenceGap:
    work_date: str
    employee: str
    assigned: int
    detail: str
    source: str = PH_DAILY_REGISTER
    trigger: str = EVIDENCE_GAP
    about: str = "REVIEW"
    tier: str = "REVIEW"
    recipient: str = "TEAM_LEAD"

    @property
    def key(self) -> str:
        """Stable, so a rerun updates rather than appends."""
        return f"{self.work_date}:{self.trigger}:{self.employee}"


def evidence_gaps(*, work_date: str, employee: str, assigned: int,
                  summary_present: bool, unmatched: int = 0,
                  source_ok: bool = True) -> list:
    """Where assigned work has no EOD evidence behind it.

    Raised only when the person HAS assigned work. No assigned task
    means nothing to corroborate, so a missing summary is not a gap -
    which is why a person with no tasks never appears here.

    These are REVIEW records, never a FAIL: no submission policy has
    been approved. `About = REVIEW` keeps them out of the employee-fault
    reading of the tab.
    """
    if not source_ok:
        return [EvidenceGap(
            work_date=work_date, employee=employee, assigned=assigned,
            trigger="EOD_EVIDENCE_SOURCE_UNAVAILABLE", about="SYSTEM",
            detail="the register could not be read, so no corroboration "
                   "is available. Not a finding about the employee.")]
    if assigned <= 0:
        return []
    out = []
    if not summary_present:
        out.append(EvidenceGap(
            work_date=work_date, employee=employee, assigned=assigned,
            detail=f"{assigned} assigned task(s) and no EOD summary for "
                   f"this date, so completion cannot be corroborated. "
                   f"Review - no submission deadline is approved."))
    elif unmatched:
        out.append(EvidenceGap(
            work_date=work_date, employee=employee, assigned=assigned,
            trigger="EOD_SUMMARY_UNMATCHED", detail=(
                f"an EOD summary exists but {unmatched} assigned task(s) "
                f"could not be linked to it by product id or account. "
                f"The register carries no BP reference, so this is a "
                f"linkage limit, not evidence of anything undone.")))
    return out
