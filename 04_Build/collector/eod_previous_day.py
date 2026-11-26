"""The previous working day's EOD, assessed on the next working morning.

Why this module exists
----------------------
The 17:45 EOD cutoff is after the last checkpoint of the day, so a
submission made at 18:18 - or the next morning at 08:14, both of which
happened on 2026-11-25 - is invisible to every run of that day. The only
honest place to judge a day's EOD is the following working morning, once
the day is closed and nothing more can arrive.

That is a *retrospective reconstruction*, not a snapshot taken at 17:45,
and this module never lets the two be confused: every outcome carries the
cutoff it was measured against and the time the reading was taken.

Three rules this module exists to enforce
-----------------------------------------
1. **A late EOD is submitted.** `NOT_SUBMITTED` means nothing arrived at
   all. 2026-11-25 produced two late submissions and one genuine absence,
   and reporting all three the same way would have been false in both
   directions.
2. **A system-closed task is not an employee completion.** Gate holds set
   `closed_at` in the same microsecond as `created_at` for tasks no human
   ever saw; on this system that is the *most common* kind of closure.
3. **A match is found, never made.** `daily_task` has no canonical BP
   reference column, so a match exists only where an identifier is
   literally present in what the employee typed. Everything else is
   `UNMATCHED`, which is an absence of evidence and not a finding.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

# --------------------------------------------------------------------------
# Working-day calendar
# --------------------------------------------------------------------------

#: Monday-Friday. **No approved holiday calendar exists in this system.**
#: `run_live_checkpoint.is_working_day` and `capture_snapshot` already say
#: so in those words, and inventing a holiday list here would create a
#: second, unapproved opinion about which days are working days. When a
#: calendar is approved it belongs in `config/team18_pilot.json` behind the
#: same `approved_by`/`approved_at` gate as the checkpoint times, and
#: `HOLIDAYS` is the one place that would read it.
HOLIDAYS: frozenset[str] = frozenset()


def is_working_day(iso_date: str) -> bool:
    """Monday-Friday, minus any approved holiday. See `HOLIDAYS`."""
    if iso_date in HOLIDAYS:
        return False
    return date.fromisoformat(iso_date).weekday() < 5


def previous_business_date(iso_date: str) -> str:
    """The approved working day before `iso_date`.

    Monday steps back to Friday, never to Sunday. A configured holiday is
    stepped over too, which is why this is not `date - 1 day`.
    """
    d = date.fromisoformat(iso_date) - timedelta(days=1)
    guard = 0
    while not is_working_day(d.isoformat()):
        d -= timedelta(days=1)
        guard += 1
        if guard > 30:                      # a calendar this wrong is a bug
            raise ValueError(
                f"no working day found in the 30 days before {iso_date}; "
                f"check HOLIDAYS")
    return d.isoformat()


# --------------------------------------------------------------------------
# Timeliness
# --------------------------------------------------------------------------

ON_TIME = "ON_TIME"
LATE = "LATE"
NOT_SUBMITTED = "NOT_SUBMITTED"
NOT_VERIFIABLE = "NOT_VERIFIABLE"

TIMELINESS = (ON_TIME, LATE, NOT_SUBMITTED, NOT_VERIFIABLE)


def _as_dt(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).strip().replace(" ", "T"))
    except ValueError:
        return None


def _naive(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=None) if dt is not None and dt.tzinfo else dt


def classify_timeliness(*, activities: int, submitted_at, cutoff_at,
                        source_ok: bool = True, now=None) -> tuple[str, str]:
    """`(verdict, reason)` for one employee's EOD on one work date.

    `activities` is how many register rows that employee filed for the
    date. `submitted_at` is when they filed, `cutoff_at` the approved EOD
    cutoff **anchored to the work date being judged**.
    """
    if not source_ok:
        return NOT_VERIFIABLE, ("the PH Daily Register did not answer, so "
                                "absence cannot be distinguished from "
                                "non-submission")

    cutoff = _naive(_as_dt(cutoff_at))
    sub = _naive(_as_dt(submitted_at))

    if activities <= 0:
        if cutoff is None:
            return NOT_VERIFIABLE, "no cutoff is configured for this date"
        reference = _naive(_as_dt(now)) or datetime.now()
        if reference < cutoff:
            #: TC07. Before the cutoff an empty register is simply a day
            #: still in progress. Calling it NOT_SUBMITTED would manufacture
            #: a finding out of the clock.
            return NOT_VERIFIABLE, (
                f"the {cutoff:%H:%M} cutoff for this work date has not "
                f"passed, so nothing is owed yet")
        return NOT_SUBMITTED, "no register row exists for this work date"

    if sub is None:
        return NOT_VERIFIABLE, (f"{activities} register row(s) exist but "
                                f"carry no submission time")
    if cutoff is None:
        return NOT_VERIFIABLE, "no cutoff is configured for this date"

    if sub <= cutoff:
        return ON_TIME, f"submitted {sub:%H:%M:%S}, at or before {cutoff:%H:%M}"

    mins = int((sub - cutoff).total_seconds() // 60)
    if sub.date() > cutoff.date():
        return LATE, (f"submitted {sub:%Y-%m-%d %H:%M:%S}, "
                      f"{mins} min after the {cutoff:%H:%M} cutoff - on a "
                      f"later calendar day")
    return LATE, (f"submitted {sub:%H:%M:%S}, {mins} min after the "
                  f"{cutoff:%H:%M} cutoff")


# --------------------------------------------------------------------------
# Matching EOD activities to assigned tasks
# --------------------------------------------------------------------------

#: A BP reference as it appears in free text the employee typed.
BP_IN_TEXT = re.compile(r"\bBP[-\s]?(\d{2,})\b", re.IGNORECASE)

MATCHED = "MATCHED"
UNMATCHED = "UNMATCHED"
NO_IDENTIFIER = "NO_IDENTIFIER"


def refs_in_text(text: str) -> list[str]:
    """Every BP reference literally present in `text`, normalised."""
    return [f"BP-{m.group(1)}" for m in BP_IN_TEXT.finditer(str(text or ""))]


def match_activity(text: str, assigned_refs) -> tuple[str, str]:
    """`(state, detail)` for one register row against the assigned set.

    `daily_task` has no task-reference column, so the only identifier
    available is one the employee happened to type. No match is inferred
    from wording, category, hours or order - a reference is present or it
    is not.
    """
    assigned = {str(r).strip().upper() for r in (assigned_refs or ())}
    found = refs_in_text(text)
    if not found:
        return NO_IDENTIFIER, ("the register row names no BP reference, so "
                               "it cannot be matched to an assigned task")
    hits = [r for r in found if r.upper() in assigned]
    if hits:
        return MATCHED, "matches assigned " + ", ".join(sorted(set(hits)))
    return UNMATCHED, ("names " + ", ".join(sorted(set(found)))
                       + ", which is not in this employee's assigned set")


# --------------------------------------------------------------------------
# Completion claims
# --------------------------------------------------------------------------

CLAIMED = "CLAIMED"
VERIFIED = "VERIFIED"
REVIEW = "REVIEW"

#: Register statuses that are a claim of completion. `status` is `Done` on
#: 99.87% of all rows ever stored, which is why a claim is never evidence.
DONE_CLAIMS = frozenset({"done", "completed", "complete", "finished"})


def is_completion_claim(status: str) -> bool:
    return str(status or "").strip().lower() in DONE_CLAIMS


def verified_completion(*, claim: bool, proof_state: str,
                        proof_inspected: str, review_stored: str) -> str:
    """Whether a claimed completion is independently verified.

    It never is, on this system: proof links are recorded as provided and
    never fetched, and `daily_task.review` is empty on every row ever
    stored. So this returns `VERIFIED` only if both of those change, and
    `CLAIMED` otherwise - which is the honest answer, not a pessimistic one.
    """
    if not claim:
        return REVIEW
    inspected = str(proof_inspected or "").strip().upper() in ("YES", "TRUE")
    reviewed = str(review_stored or "").strip().upper() not in (
        "", "NOT_VERIFIABLE", "NONE", "NO")
    has_proof = str(proof_state or "").strip().upper() not in (
        "", "NO_PROOF", "NONE")
    if inspected and reviewed and has_proof:
        return VERIFIED
    return CLAIMED


# --------------------------------------------------------------------------
# Tasks that are not the employee's to answer for
# --------------------------------------------------------------------------

#: Close notes and statuses that mean the task never became anybody's work.
#: On this system a gate hold sets `closed_at` in the same microsecond as
#: `created_at`, so the task has a real id, appears assigned, and was never
#: visible to the person it names. Counting that against them would be the
#: single most unfair thing this report could do.
NOT_EMPLOYEE_WORK = (
    "QUALITY_HOLD", "HOLD", "HELD", "REJECTED", "WITHDRAWN", "SUPERSEDED",
    "SEND_PERMIT", "CLOSED_BEFORE_DELIVERY", "SYNC_FAILED",
)


def excluded_from_employee(*, delivered: bool, status: str = "",
                           note: str = "") -> tuple[bool, str]:
    """`(excluded, why)` - is this assigned task the employee's to answer for?

    Two ways it is not: it never reached their sheet, or it carries a
    status that says the system closed it rather than the person.
    """
    haystack = f"{status} {note}".upper()
    for token in NOT_EMPLOYEE_WORK:
        if token in haystack:
            return True, f"{token.lower().replace('_', ' ')}"
    if not delivered:
        return True, "never delivered to the employee's My Work sheet"
    return False, ""


# --------------------------------------------------------------------------
# One employee's previous-day outcome
# --------------------------------------------------------------------------

@dataclass
class EodOutcome:
    """Everything the report needs about one employee on one work date."""
    work_date: str
    employee: str
    staff_id: int | str
    assigned_actionable: int = 0
    delivered: int = 0
    activities: int = 0
    submitted_at: str = ""
    cutoff_at: str = ""
    timeliness: str = NOT_VERIFIABLE
    timeliness_reason: str = ""
    matched: int = 0
    unmatched: int = 0
    no_identifier: int = 0
    claimed_done: int = 0
    verified_done: int = 0
    pending_blocked: int = 0
    missing_proof: int = 0
    source_health: str = "OK"
    excluded_not_employee_fault: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def submitted(self) -> str:
        return "YES" if self.activities > 0 else "NO"

    @property
    def result(self) -> str:
        """REVIEW or BLOCKED. Never PASS, never FAIL, never a score."""
        if self.source_health != "OK" or self.timeliness == NOT_VERIFIABLE:
            return "BLOCKED"
        return "REVIEW"

    @property
    def reason(self) -> str:
        bits = [self.timeliness_reason] if self.timeliness_reason else []
        if self.activities and not self.verified_done:
            bits.append(f"{self.claimed_done} claimed done, "
                        f"0 independently verified")
        if self.missing_proof:
            bits.append(f"{self.missing_proof} of {self.activities} "
                        f"activities carry no proof")
        if self.no_identifier:
            bits.append(f"{self.no_identifier} activity(ies) name no BP "
                        f"reference, so they cannot be matched")
        if self.excluded_not_employee_fault:
            bits.append(f"{self.excluded_not_employee_fault} assigned "
                        f"task(s) excluded as never delivered, held, "
                        f"rejected, withdrawn or superseded")
        bits.extend(self.notes)
        return "; ".join(bits)


def team_totals(outcomes) -> dict:
    """The five-employee daily aggregate. Counts only - no score."""
    out = {
        "employees": len(outcomes),
        "submitted": 0, "not_submitted": 0,
        "on_time": 0, "late": 0, "not_verifiable": 0,
        "assigned_actionable": 0, "activities": 0,
        "matched": 0, "unmatched": 0, "no_identifier": 0,
        "claimed_done": 0, "verified_done": 0,
        "missing_proof": 0, "pending_blocked": 0,
        "blocked_results": 0,
    }
    for o in outcomes:
        out["submitted"] += 1 if o.activities > 0 else 0
        out["not_submitted"] += 1 if o.timeliness == NOT_SUBMITTED else 0
        out["on_time"] += 1 if o.timeliness == ON_TIME else 0
        out["late"] += 1 if o.timeliness == LATE else 0
        out["not_verifiable"] += 1 if o.timeliness == NOT_VERIFIABLE else 0
        out["assigned_actionable"] += int(o.assigned_actionable or 0)
        out["activities"] += int(o.activities or 0)
        out["matched"] += int(o.matched or 0)
        out["unmatched"] += int(o.unmatched or 0)
        out["no_identifier"] += int(o.no_identifier or 0)
        out["claimed_done"] += int(o.claimed_done or 0)
        out["verified_done"] += int(o.verified_done or 0)
        out["missing_proof"] += int(o.missing_proof or 0)
        out["pending_blocked"] += int(o.pending_blocked or 0)
        out["blocked_results"] += 1 if o.result == "BLOCKED" else 0
    return out
