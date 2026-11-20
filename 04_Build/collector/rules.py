"""
Yarl PH EOD Validation - classification rules.

Pure functions only: no database, no I/O, no clock. Everything here is
deterministic so that tests/ can pin the behaviour and Apirame can
reproduce any verdict by hand.

Design rules enforced here (from the approved technical workflow plan):
  * closed_at NEVER implies employee completion.
  * System-held / withdrawn / superseded / administrative closures are
    excluded from employee achievement but remain visible as events.
  * Missing data NEVER becomes a zero score - it becomes NOT_VERIFIED.
  * Column A is free text, not a controlled vocabulary. Anything we
    cannot map confidently becomes UNPARSEABLE, never a silent guess.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import checkpoints

#: Read once at import from `config/team18_pilot.json`, the one place the
#: zone and the deadline are written down. The functions below stay pure -
#: they take these as module constants exactly as they did when they were
#: literals, so every call site and every test reads the same way. A bad
#: configuration raises `CheckpointConfigError` here rather than letting a
#: checkpoint run against a deadline nobody approved.
_CFG = checkpoints.settings()
SL = _CFG.tz
EOD_DEADLINE = _CFG.eod_deadline

# The observed cadence of the My Work -> person_board_event poller.
# event.at is the instant the poller SAW a value, so it is an UPPER BOUND
# on the employee's edit; the true edit may be up to this much earlier.
POLL_UNCERTAINTY = timedelta(minutes=31)


# ---------------------------------------------------------------------------
# 1. Column A ("progress") normaliser
# ---------------------------------------------------------------------------

CLAIM_DONE = "DONE"
CLAIM_IN_PROGRESS = "IN_PROGRESS"
CLAIM_BLOCKED = "BLOCKED"
CLAIM_ACKNOWLEDGED = "ACKNOWLEDGED"
CLAIM_DISPUTED = "DISPUTED"
CLAIM_CHALLENGED = "CHALLENGED"
CLAIM_ON_HOLD = "ON_HOLD"
CLAIM_NONE = "NO_CLAIM"
CLAIM_UNPARSEABLE = "UNPARSEABLE"

# Exact-match lookup, applied to the squashed/upper-cased value.
_EXACT = {
    "DONE": CLAIM_DONE,
    "DONE.": CLAIM_DONE,
    "DONR": CLAIM_DONE,
    "DONE ALREADY": CLAIM_DONE,
    "ALREADY DONE": CLAIM_DONE,
    "ALREADY CLOSED": CLAIM_DONE,
    "COMPLETE": CLAIM_DONE,
    "COMPLETED": CLAIM_DONE,
    "STATUS: DONE": CLAIM_DONE,
    "DONE - CLOSED": CLAIM_DONE,
    "RESOLVED": CLAIM_DONE,
    "IN PROGRESS": CLAIM_IN_PROGRESS,
    "INPROGRESS": CLAIM_IN_PROGRESS,
    "IN PROCESS": CLAIM_IN_PROGRESS,
    "IN PR": CLAIM_IN_PROGRESS,
    "STARTED": CLAIM_IN_PROGRESS,
    "BLOCKED": CLAIM_BLOCKED,
    "BLOCK": CLAIM_BLOCKED,
    "BLOCKED.": CLAIM_BLOCKED,
    "OK": CLAIM_ACKNOWLEDGED,
    "VALIDATED": CLAIM_ACKNOWLEDGED,
    "APPROVE": CLAIM_ACKNOWLEDGED,
    "APPROVED": CLAIM_ACKNOWLEDGED,
    "CORRECT": CLAIM_ACKNOWLEDGED,
    "READ": CLAIM_ACKNOWLEDGED,
    "NO-ACTION": CLAIM_ACKNOWLEDGED,
    "NOT MY TASK": CLAIM_DISPUTED,
    "NOT MINE": CLAIM_DISPUTED,
    "CHALLENGE": CLAIM_CHALLENGED,
    "CHASE": CLAIM_CHALLENGED,
    "ON HOLD": CLAIM_ON_HOLD,
    "CAN WAIT": CLAIM_ON_HOLD,
    "PENDING CLARIFICATION": CLAIM_ON_HOLD,
    "PENDING HANDOVER": CLAIM_ON_HOLD,
    "CHANGE THE TASK": CLAIM_CHALLENGED,
}

# "BlOCK" / "BLOCK" style typos, caught after exact match fails.
_BLOCKED_TYPO = re.compile(r"^BL?[O0]C?K(ED)?\.?$")
_PERCENT = re.compile(r"^(\d{1,3})\s*%$")
_DECIMAL_FRACTION = re.compile(r"^0?\.(\d+)$")
# "1.DONE 2.DONE 3.DONE ..." checklists
_CHECKLIST_DONE = re.compile(r"^(\d+[.)]\s*DONE[\s,;]*)+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Z]{2,}$")
_URL = re.compile(r"^HTTPS?://")

# A free-text value longer than this is a narrative note pasted into
# column A, not a status. We refuse to guess at its meaning.
NARRATIVE_LENGTH = 40


def _squash(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().upper()


def normalise_claim(progress: str | None) -> dict:
    """Map a raw column-A value onto a canonical claim.

    Returns {claim, percent, raw, basis}. `claim` is one of the CLAIM_*
    constants. UNPARSEABLE means a human must read it - we never guess.
    """
    if progress is None or not progress.strip():
        return {"claim": CLAIM_NONE, "percent": None, "raw": progress,
                "basis": "column A empty"}

    squashed = _squash(progress)

    if squashed in _EXACT:
        return {"claim": _EXACT[squashed], "percent": None, "raw": progress,
                "basis": f"exact match {squashed!r}"}

    if _BLOCKED_TYPO.match(squashed):
        return {"claim": CLAIM_BLOCKED, "percent": None, "raw": progress,
                "basis": f"blocked spelling variant {squashed!r}"}

    if _CHECKLIST_DONE.match(squashed):
        return {"claim": CLAIM_DONE, "percent": None, "raw": progress,
                "basis": "numbered all-DONE checklist"}

    m = _PERCENT.match(squashed)
    if m:
        pct = int(m.group(1))
        claim = CLAIM_DONE if pct >= 100 else CLAIM_IN_PROGRESS
        return {"claim": claim, "percent": pct, "raw": progress,
                "basis": f"percentage {pct}%"}

    m = _DECIMAL_FRACTION.match(squashed)
    if m:
        pct = int(round(float("0." + m.group(1)) * 100))
        return {"claim": CLAIM_IN_PROGRESS, "percent": pct, "raw": progress,
                "basis": f"decimal fraction read as {pct}%"}

    if _EMAIL.match(squashed):
        return {"claim": CLAIM_UNPARSEABLE, "percent": None, "raw": progress,
                "basis": "an email address was pasted into column A"}

    if _URL.match(squashed):
        return {"claim": CLAIM_UNPARSEABLE, "percent": None, "raw": progress,
                "basis": "a URL was pasted into column A (proof belongs in K)"}

    # A status keyword followed by an explanation, e.g.
    # "BLOCKED - website and URL not specified". This applies at any
    # length: the keyword carries the status, the rest is commentary.
    if squashed.startswith("IN PROGRESS"):
        return {"claim": CLAIM_IN_PROGRESS, "percent": None, "raw": progress,
                "basis": "note opening with 'IN PROGRESS'"}

    head = re.split(r"[\s\-–—:,.]", squashed, maxsplit=1)[0]
    _HEAD_CLAIMS = {
        "DONE": CLAIM_DONE, "COMPLETE": CLAIM_DONE, "COMPLETED": CLAIM_DONE,
        "RESOLVED": CLAIM_DONE,
        "BLOCKED": CLAIM_BLOCKED, "BLOCK": CLAIM_BLOCKED,
        "STARTED": CLAIM_IN_PROGRESS, "INPROGRESS": CLAIM_IN_PROGRESS,
        "NOT": CLAIM_DISPUTED, "SUPERSEDED": CLAIM_DISPUTED,
        "CHALLENGE": CLAIM_CHALLENGED,
    }
    if head in _HEAD_CLAIMS and head != squashed:
        return {"claim": _HEAD_CLAIMS[head], "percent": None, "raw": progress,
                "basis": f"note opening with the status keyword {head!r}"}

    if len(squashed) > NARRATIVE_LENGTH:
        return {"claim": CLAIM_UNPARSEABLE, "percent": None, "raw": progress,
                "basis": f"narrative text of {len(progress)} chars in column A"}

    return {"claim": CLAIM_UNPARSEABLE, "percent": None, "raw": progress,
            "basis": f"unrecognised column A value {squashed!r}"}


# ---------------------------------------------------------------------------
# 2. Closure-cause classifier
# ---------------------------------------------------------------------------

CLOSURE_SYSTEM_HELD = "SYSTEM_HELD"
CLOSURE_WITHDRAWN = "WITHDRAWN_OR_SUPERSEDED"
CLOSURE_LEAD_REJECTED = "LEAD_REJECTED"
CLOSURE_ADMIN = "ADMIN_CLOSED"
CLOSURE_STAFF_WITH_LINK = "STAFF_CLOSE_WITH_LINK"
CLOSURE_STAFF_NOTE_ONLY = "STAFF_CLOSE_NOTE_ONLY"
CLOSURE_LEAD_APPROVED = "LEAD_APPROVED"
CLOSURE_AMBIGUOUS = "AMBIGUOUS_CLOSURE"
CLOSURE_OPEN = "OPEN"

# Closure classes that must never count toward employee achievement.
EXCLUDED_FROM_ACHIEVEMENT = frozenset({
    CLOSURE_SYSTEM_HELD,
    CLOSURE_WITHDRAWN,
    CLOSURE_LEAD_REJECTED,
    CLOSURE_ADMIN,
})

# Ordered: the first pattern that matches wins. Order matters - the
# PRIME gate / quality hold prefixes are checked before anything generic.
_CLOSURE_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"^\s*HELD_BY_PRIME", re.I), CLOSURE_SYSTEM_HELD,
     "Prime bot gate held the task"),
    (re.compile(r"^\s*QUALITY_HOLD", re.I), CLOSURE_SYSTEM_HELD,
     "quality gate (MD-067) held the task"),
    (re.compile(r"WITHDRAWN", re.I), CLOSURE_WITHDRAWN,
     "task withdrawn by the issuing system"),
    (re.compile(r"^\s*SUPERSEDED", re.I), CLOSURE_WITHDRAWN,
     "task superseded by a later task"),
    (re.compile(r"^\s*(MERGED|REPLACED BY|DUPLICATE OF|VOID|REMOVED)", re.I),
     CLOSURE_WITHDRAWN, "task merged, replaced or voided"),
    (re.compile(r"REJECTED BY LEAD|LEAD_DECIDED REJECTED", re.I),
     CLOSURE_LEAD_REJECTED, "lead rejected the submission"),
    (re.compile(r"^\s*CHALLENGED", re.I), CLOSURE_LEAD_REJECTED,
     "task challenged as not belonging to this employee"),
    (re.compile(r"LEAD_DECIDED APPROVED", re.I), CLOSURE_LEAD_APPROVED,
     "lead approved the submission"),
    (re.compile(r"^\s*(CORRECTED|CLEARED|REASSIGNED|EMAIL FILED)", re.I),
     CLOSURE_ADMIN, "administrative correction"),
    (re.compile(r"^\s*CLOSED\b", re.I), CLOSURE_ADMIN,
     "administratively closed"),
]

_LINK = re.compile(r"https?://", re.I)
# Notes that read as a real staff outcome rather than a system action.
_STAFF_OUTCOME = re.compile(
    r"^\s*(LISTING FIX PACK|PROOF\b|RESOLVED\b)", re.I)


def classify_closure(close_note: str | None, closed_at=None) -> dict:
    """Classify WHY a task closed.

    Returns {closure_class, reason, counts_for_employee, confidence}.
    """
    if closed_at is None:
        return {"closure_class": CLOSURE_OPEN, "reason": "task is still open",
                "counts_for_employee": False, "confidence": "certain"}

    note = (close_note or "").strip()

    if not note:
        return {"closure_class": CLOSURE_AMBIGUOUS,
                "reason": "closed with no close_note - cause unknown",
                "counts_for_employee": False, "confidence": "none"}

    for pattern, cls, reason in _CLOSURE_PATTERNS:
        if pattern.search(note):
            return {"closure_class": cls, "reason": reason,
                    "counts_for_employee": False, "confidence": "high"}

    if _LINK.search(note):
        return {"closure_class": CLOSURE_STAFF_WITH_LINK,
                "reason": "closed with a proof link in the close note",
                "counts_for_employee": True, "confidence": "high"}

    if _STAFF_OUTCOME.match(note):
        return {"closure_class": CLOSURE_STAFF_NOTE_ONLY,
                "reason": "closed with a staff outcome note but no link",
                "counts_for_employee": True, "confidence": "medium"}

    return {"closure_class": CLOSURE_AMBIGUOUS,
            "reason": f"close note does not match any known rule: {note[:80]!r}",
            "counts_for_employee": False, "confidence": "none"}


# ---------------------------------------------------------------------------
# 3. Task validation classifier
# ---------------------------------------------------------------------------

V_VERIFIED_COMPLETED = "VERIFIED_COMPLETED"
V_COMPLETED_PROOF_UNVERIFIED = "COMPLETED_PROOF_UNVERIFIED"
V_COMPLETED_NO_EVIDENCE = "COMPLETED_NO_EVIDENCE"
V_IN_PROGRESS = "IN_PROGRESS"
V_BLOCKED = "BLOCKED"
V_SYSTEM_CLOSED = "SYSTEM_CLOSED"
V_WITHDRAWN_OR_SUPERSEDED = "WITHDRAWN_OR_SUPERSEDED"
V_AMBIGUOUS = "AMBIGUOUS"
V_NOT_VERIFIED = "NOT_VERIFIED"

OUTCOME_VERIFIED = "OUTCOME_VERIFIED"
OUTCOME_NOT_MET = "OUTCOME_NOT_MET"
OUTCOME_PRE_EXISTING = "OUTCOME_PRE_EXISTING"
OUTCOME_UNAVAILABLE = "OUTCOME_UNAVAILABLE"


def classify_task(*, claim: str, proof: str | None, closure_class: str,
                  outcome_state: str = OUTCOME_UNAVAILABLE,
                  claim_channel_readable: bool = True) -> dict:
    """Decide the validation result for one task.

    `outcome_state` is the independent, task-defined outcome check (see
    verify_listing.py). It can promote a proof-bearing claim to VERIFIED,
    and it can contradict one.
    """
    has_proof = bool(proof and proof.strip())

    # System lifecycle always wins over any claim: a held or withdrawn task
    # is not an employee achievement regardless of what column A says.
    if closure_class == CLOSURE_SYSTEM_HELD:
        return _v(V_SYSTEM_CLOSED,
                  "closed by a system gate, not by the employee", False)
    if closure_class == CLOSURE_WITHDRAWN:
        return _v(V_WITHDRAWN_OR_SUPERSEDED,
                  "withdrawn or superseded before completion", False)
    if closure_class == CLOSURE_LEAD_REJECTED:
        return _v(V_SYSTEM_CLOSED, "lead rejected or re-routed the task", False)
    if closure_class == CLOSURE_ADMIN:
        return _v(V_SYSTEM_CLOSED, "administrative closure", False)

    # No readable claim channel at all (e.g. My Work Sheet not shared).
    if not claim_channel_readable:
        return _v(V_NOT_VERIFIED,
                  "employee claim channel is not accessible - cannot verify",
                  False)

    if claim == CLAIM_UNPARSEABLE:
        return _v(V_AMBIGUOUS,
                  "column A value could not be interpreted - needs a human",
                  False)

    if claim == CLAIM_DONE:
        if outcome_state == OUTCOME_VERIFIED:
            return _v(V_VERIFIED_COMPLETED,
                      "DONE claim confirmed by an independent outcome check",
                      True)
        if outcome_state == OUTCOME_PRE_EXISTING:
            return _v(V_AMBIGUOUS,
                      "target state already held before the task was issued - "
                      "cannot attribute to this employee", False)
        if outcome_state == OUTCOME_NOT_MET:
            return _v(V_COMPLETED_NO_EVIDENCE,
                      "DONE claimed but the task's own outcome test fails",
                      False)
        if has_proof:
            return _v(V_COMPLETED_PROOF_UNVERIFIED,
                      "DONE claimed with a proof link whose content is "
                      "not yet checked", False)
        return _v(V_COMPLETED_NO_EVIDENCE,
                  "DONE claimed with no proof in column K", False)

    if claim == CLAIM_BLOCKED:
        return _v(V_BLOCKED, "employee reported the task blocked", False)
    if claim == CLAIM_IN_PROGRESS:
        return _v(V_IN_PROGRESS, "employee reported partial progress", False)
    if claim in (CLAIM_DISPUTED, CLAIM_CHALLENGED):
        return _v(V_AMBIGUOUS,
                  "employee disputed or challenged ownership of the task",
                  False)
    if claim == CLAIM_ON_HOLD:
        return _v(V_IN_PROGRESS, "employee placed the task on hold", False)
    if claim == CLAIM_ACKNOWLEDGED:
        return _v(V_IN_PROGRESS,
                  "task acknowledged but no completion claimed", False)

    # CLAIM_NONE
    if closure_class in (CLOSURE_STAFF_WITH_LINK, CLOSURE_STAFF_NOTE_ONLY):
        if outcome_state == OUTCOME_VERIFIED:
            return _v(V_VERIFIED_COMPLETED,
                      "staff closure confirmed by an independent outcome check",
                      True)
        return _v(V_COMPLETED_PROOF_UNVERIFIED,
                  "staff closed the task but the proof is not yet checked",
                  False)
    if closure_class == CLOSURE_LEAD_APPROVED:
        return _v(V_COMPLETED_PROOF_UNVERIFIED,
                  "lead approved but no employee claim or checked proof", False)
    if closure_class == CLOSURE_AMBIGUOUS:
        return _v(V_AMBIGUOUS,
                  "task is closed but the closure cause is unknown", False)

    return _v(V_NOT_VERIFIED,
              "no employee update recorded against this task", False)


def _v(result: str, reason: str, counts: bool) -> dict:
    return {"validation": result, "reason": reason,
            "counts_as_verified_completion": counts}


# ---------------------------------------------------------------------------
# 4. EOD submission timeliness
# ---------------------------------------------------------------------------

T_ON_TIME = "ON_TIME"
T_LATE = "LATE"
T_AMBIGUOUS = "AMBIGUOUS_NEAR_BOUNDARY"
T_NO_SUBMISSION = "NO_SUBMISSION"
T_PENDING = "PENDING"
T_NOT_VERIFIED = "NOT_VERIFIED"


def classify_timeliness(*, last_update_sl: datetime | None, work_date,
                        now_sl: datetime, channel_readable: bool = True):
    """Compare the employee's last Sheet update against the 15:00 SL deadline.

    `last_update_sl` comes from person_board_event.at, which is a POLLER
    timestamp - an upper bound on the real edit. When the poll interval
    straddles 15:00 we report AMBIGUOUS_NEAR_BOUNDARY rather than guess.
    """
    deadline = datetime.combine(work_date, EOD_DEADLINE, tzinfo=SL)

    if not channel_readable:
        return {"timeliness": T_NOT_VERIFIED, "deadline_sl": deadline,
                "reason": "submission channel is not accessible"}

    if last_update_sl is None:
        if now_sl < deadline:
            return {"timeliness": T_PENDING, "deadline_sl": deadline,
                    "reason": "no update yet and the 15:00 deadline "
                              "has not passed"}
        return {"timeliness": T_NO_SUBMISSION, "deadline_sl": deadline,
                "reason": "no update recorded and the deadline has passed"}

    if last_update_sl <= deadline:
        return {"timeliness": T_ON_TIME, "deadline_sl": deadline,
                "reason": f"observed at {last_update_sl:%H:%M} on or before 15:00"}

    # The poller saw it after 15:00, but the real edit could predate the
    # deadline by up to one poll interval.
    if last_update_sl - POLL_UNCERTAINTY <= deadline:
        return {
            "timeliness": T_AMBIGUOUS, "deadline_sl": deadline,
            "reason": (
                f"poller observed {last_update_sl:%H:%M}, within one "
                f"{int(POLL_UNCERTAINTY.total_seconds() // 60)}-minute poll "
                f"interval of {EOD_DEADLINE:%H:%M} - the true edit time "
                "cannot be resolved"),
        }

    return {"timeliness": T_LATE, "deadline_sl": deadline,
            "reason": (f"observed at {last_update_sl:%H:%M}, after "
                       f"{EOD_DEADLINE:%H:%M}")}


# ---------------------------------------------------------------------------
# 5. Scoring gate
# ---------------------------------------------------------------------------

SCORING_POLICY_APPROVED = False
SCORE_UNAVAILABLE = "NOT AVAILABLE - Scoring policy not approved"


def employee_score(_metrics: dict) -> dict:
    """Scores stay closed until management approves a policy.

    Denominators, weights and thresholds are all undefined, so emitting a
    number here would be fabrication. See 11_Closure/BLOCKERS.md item B-05.
    """
    if not SCORING_POLICY_APPROVED:
        return {"score": None, "display": SCORE_UNAVAILABLE,
                "basis": "no approved denominator, weighting or threshold"}
    raise NotImplementedError(
        "Set SCORING_POLICY_APPROVED only once management has signed off "
        "the denominator, weights and thresholds, and implement them here.")
