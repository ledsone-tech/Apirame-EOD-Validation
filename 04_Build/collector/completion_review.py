"""Utharsika's employee-completion review, kept apart from escalation delivery.

Why this is a separate vocabulary
---------------------------------
`Escalation History` already has a `State` column, and it means something
else entirely: `RECORDED_NOT_SENT`, `SUPPRESSED_UNAPPROVED`,
`SUPPRESSED_DUPLICATE` - whether the escalation engine *delivered* a
notice. `SUPPRESSED_UNAPPROVED` is on every row today because Phase 0 Q9
has no approved recipients or SLAs, so nothing may be sent.

That is a fact about the notification chain. It says nothing about whether
the employee finished the work. Overloading that column with a human
verdict would destroy the delivery state the engine reads and make
"nothing was sent" indistinguishable from "the lead has not looked yet".
So the review lives in its own columns, with its own words, and the
delivery `State` is never written by this module.

Why a claim is not a verification
---------------------------------
`DONE_WITHOUT_PROOF` means the employee said DONE and attached no evidence.
That is **not** automatically a failure - the work may well be done - and it
is **not** a verification either. The whole project rule is that missing
data is `NOT VERIFIED`, never zero and never a pass. So:

* a reviewer may record `COMPLETED_NO_PROOF`, which says plainly "I accept
  this, and no evidence was checked";
* `COMPLETED_VERIFIED` is the only value that asserts evidence, and
  `verified_contradiction` flags it whenever the proof column does not
  actually say proof was seen. The sheet cannot *stop* a determined human
  from choosing it, but it can refuse to let the pair pass unremarked.

Nothing here changes an employee's My Work status. A review is a record of
what the lead concluded, not an instruction to the task system.
"""

from __future__ import annotations

from dataclasses import dataclass

# --- the review decision ---------------------------------------------------

PENDING_REVIEW = "PENDING_REVIEW"
COMPLETED_VERIFIED = "COMPLETED_VERIFIED"
COMPLETED_NO_PROOF = "COMPLETED_NO_PROOF"
NOT_COMPLETED = "NOT_COMPLETED"
IN_PROGRESS = "IN_PROGRESS"
BLOCKED = "BLOCKED"
NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"

#: The closed vocabulary, in the order it appears in the dropdown.
DECISIONS: tuple[str, ...] = (
    PENDING_REVIEW, COMPLETED_VERIFIED, COMPLETED_NO_PROOF,
    NOT_COMPLETED, IN_PROGRESS, BLOCKED, NEEDS_CLARIFICATION,
)

#: The only decision that asserts evidence was examined.
ASSERTS_EVIDENCE: tuple[str, ...] = (COMPLETED_VERIFIED,)

#: Decisions that accept the work as finished. `COMPLETED_NO_PROOF` is here
#: too: the lead accepted it. The difference from `COMPLETED_VERIFIED` is
#: what was checked, not what was concluded.
ACCEPTS_COMPLETION: tuple[str, ...] = (COMPLETED_VERIFIED, COMPLETED_NO_PROOF)


# --- the proof column ------------------------------------------------------

PROOF_NOT_CHECKED = "NOT_CHECKED"
PROOF_SEEN = "PROOF_SEEN"
PROOF_NOT_FOUND = "NO_PROOF_FOUND"
PROOF_NOT_APPLICABLE = "NOT_APPLICABLE"

PROOF_STATES: tuple[str, ...] = (
    PROOF_NOT_CHECKED, PROOF_SEEN, PROOF_NOT_FOUND, PROOF_NOT_APPLICABLE,
)

#: The only proof value that supports `COMPLETED_VERIFIED`.
PROOF_SUPPORTS_VERIFIED: tuple[str, ...] = (PROOF_SEEN,)


# --- the columns added to Escalation History -------------------------------
#
# Appended to the RIGHT of the existing thirteen. `append_escalations`
# writes columns A..M only and never clears, so a value here survives every
# checkpoint. That is the whole reason the review may live on this tab at
# all rather than needing a tab of its own.

REVIEW_COLUMNS: tuple[str, ...] = (
    "Employee Completion Review",
    "Proof Verified",
    "Reviewed By",
    "Reviewed At",
    "Review Note",
)

#: Which of them carry a dropdown, and of what.
DROPDOWNS: dict[str, tuple[str, ...]] = {
    "Employee Completion Review": DECISIONS,
    "Proof Verified": PROOF_STATES,
}

#: The delivery states this module must never write. Named so a test can
#: assert the two vocabularies stay disjoint.
DELIVERY_STATES: tuple[str, ...] = (
    "RECORDED_NOT_SENT", "SUPPRESSED_UNAPPROVED", "SUPPRESSED_DUPLICATE",
)


@dataclass(frozen=True)
class Review:
    """One lead's verdict on one escalated task."""

    escalation_id: str
    bp_ref: str
    employee: str
    decision: str
    proof: str = PROOF_NOT_CHECKED
    reviewed_by: str = ""
    reviewed_at: str = ""
    note: str = ""
    reason: str = ""

    @property
    def recorded(self) -> bool:
        """A blank cell is no decision, not `PENDING_REVIEW`.

        The distinction matters: nobody has looked, versus somebody looked
        and chose to defer. Prefilling the column would have erased it.
        """
        return bool(self.decision)

    @property
    def known_decision(self) -> bool:
        return self.decision in DECISIONS

    @property
    def claims_evidence(self) -> bool:
        return self.decision in ASSERTS_EVIDENCE

    @property
    def verified_contradiction(self) -> bool:
        """`COMPLETED_VERIFIED` recorded without proof actually seen.

        This is the one combination the sheet must never let pass quietly.
        It is how "done, no evidence" would otherwise be laundered into
        "verified complete" - the exact failure the project forbids.
        """
        return self.claims_evidence and self.proof not in PROOF_SUPPORTS_VERIFIED

    @property
    def unattributed(self) -> bool:
        """A decision with no reviewer named cannot be audited."""
        return self.recorded and not self.reviewed_by.strip()

    def blockers(self) -> list[str]:
        """Everything wrong with this review, in reader's words."""
        out: list[str] = []
        if not self.recorded:
            return out
        if not self.known_decision:
            out.append(
                f"{self.decision!r} is not one of the seven review "
                f"decisions; it will not be counted as a review")
        if self.verified_contradiction:
            out.append(
                f"COMPLETED_VERIFIED needs Proof Verified = {PROOF_SEEN}, "
                f"but it reads {self.proof or '(blank)'!r}. A DONE claim "
                f"with no evidence is not verified completion - record "
                f"{COMPLETED_NO_PROOF} instead, or check the proof first")
        if self.unattributed:
            out.append("no reviewer is named, so this decision cannot be "
                       "attributed to anyone")
        return out

    @property
    def ok(self) -> bool:
        return not self.blockers()


def from_row(row: dict) -> Review:
    """Build a `Review` from an Escalation History row dict."""
    def g(*names: str) -> str:
        for n in names:
            v = row.get(n)
            if v not in (None, ""):
                return str(v).strip()
        return ""

    return Review(
        escalation_id=g("Escalation ID"),
        bp_ref=g("Task ID", "BP Ref"),
        employee=g("Employee"),
        decision=g("Employee Completion Review"),
        proof=g("Proof Verified"),
        reviewed_by=g("Reviewed By"),
        reviewed_at=g("Reviewed At"),
        note=g("Review Note"),
        reason=g("Reason"),
    )


def review_rows(rows: list[dict]) -> list[Review]:
    return [from_row(r) for r in rows]


def contradictions(rows: list[dict]) -> list[Review]:
    """Reviews claiming verification without proof. The thing to chase."""
    return [r for r in review_rows(rows) if r.verified_contradiction]


def summary(rows: list[dict]) -> dict:
    """Counts a lead can act on. Unreviewed is reported, never assumed."""
    reviews = review_rows(rows)
    out = {
        "rows": len(reviews),
        "reviewed": sum(1 for r in reviews if r.recorded),
        "not_reviewed": sum(1 for r in reviews if not r.recorded),
        "contradictions": sum(1 for r in reviews if r.verified_contradiction),
        "unattributed": sum(1 for r in reviews if r.unattributed),
        "by_decision": {},
    }
    for r in reviews:
        if r.recorded:
            out["by_decision"][r.decision] = \
                out["by_decision"].get(r.decision, 0) + 1
    return out
