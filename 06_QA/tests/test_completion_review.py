"""The employee-completion review, and the line it must not cross.

The one rule worth more than all the others here: a DONE claim with no
evidence must never become "verified complete". `DONE_WITHOUT_PROOF` is not
a failure and not a pass - it is unverified, and the review vocabulary has
to keep saying so.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import completion_review as cr      # noqa: E402
from collector import escalation as esc            # noqa: E402


def row(**over) -> dict:
    base = {
        "Escalation ID": "2026-11-19:DONE_WITHOUT_PROOF:T1:5e0d544d26b1b820",
        "Work Date": "2026-11-19",
        "Trigger": "DONE_WITHOUT_PROOF",
        "Task ID": "BP-312794",
        "Employee": "Jathisha",
        "Tier": "1",
        "Recipient": "Utharsika - Subleader",
        "Reason": "Done claimed, evidence NONE.",
        "State": "SUPPRESSED_UNAPPROVED",
    }
    base.update(over)
    return base


# ===========================================================================
# The two vocabularies must never touch
# ===========================================================================

def test_review_decisions_and_delivery_states_share_no_word():
    """If one word meant both, the engine and the lead would disagree."""
    assert not set(cr.DECISIONS) & set(cr.DELIVERY_STATES)


def test_the_delivery_states_are_the_ones_the_engine_actually_uses():
    """Pinned against escalation.py, not retyped from memory."""
    assert set(cr.DELIVERY_STATES) == {
        esc.RECORDED_NOT_SENT, esc.SUPPRESSED_UNAPPROVED,
        esc.SUPPRESSED_DUPLICATE}


def test_the_review_columns_do_not_collide_with_the_escalation_header():
    """They are appended to the right; none may shadow an existing name."""
    from collector import sheets_team18 as st
    existing = set(st.HEADERS[st.TAB_ESCALATION])
    assert not existing & set(cr.REVIEW_COLUMNS)


def test_reading_a_row_never_touches_the_delivery_state():
    r = cr.from_row(row(**{"Employee Completion Review": cr.NOT_COMPLETED}))
    assert r.decision == cr.NOT_COMPLETED
    # The State column is simply not part of the Review at all.
    assert not hasattr(r, "state")
    assert "SUPPRESSED_UNAPPROVED" not in str(r)


# ===========================================================================
# A claim is not a verification
# ===========================================================================

def test_done_without_proof_is_not_automatically_a_failure():
    """The work may well be done. The lead is allowed to say so."""
    r = cr.from_row(row(**{"Employee Completion Review": cr.COMPLETED_NO_PROOF,
                           "Reviewed By": "Utharsika"}))
    assert r.ok
    assert r.decision in cr.ACCEPTS_COMPLETION
    assert not r.claims_evidence


def test_completed_verified_without_proof_seen_is_flagged():
    """The exact laundering this column exists to prevent."""
    r = cr.from_row(row(**{"Employee Completion Review": cr.COMPLETED_VERIFIED,
                           "Proof Verified": cr.PROOF_NOT_CHECKED,
                           "Reviewed By": "Utharsika"}))
    assert r.verified_contradiction
    assert not r.ok
    why = " ".join(r.blockers())
    assert "COMPLETED_VERIFIED" in why and cr.PROOF_SEEN in why
    assert cr.COMPLETED_NO_PROOF in why, "it must name the honest alternative"


def test_completed_verified_with_no_proof_found_is_also_flagged():
    """Looking and finding nothing is not evidence either."""
    r = cr.from_row(row(**{"Employee Completion Review": cr.COMPLETED_VERIFIED,
                           "Proof Verified": cr.PROOF_NOT_FOUND,
                           "Reviewed By": "Utharsika"}))
    assert r.verified_contradiction


def test_completed_verified_with_proof_seen_is_accepted():
    r = cr.from_row(row(**{"Employee Completion Review": cr.COMPLETED_VERIFIED,
                           "Proof Verified": cr.PROOF_SEEN,
                           "Reviewed By": "Utharsika"}))
    assert not r.verified_contradiction
    assert r.ok


def test_not_applicable_does_not_count_as_proof():
    """'No proof was required' is a reason to skip, not evidence seen."""
    r = cr.from_row(row(**{"Employee Completion Review": cr.COMPLETED_VERIFIED,
                           "Proof Verified": cr.PROOF_NOT_APPLICABLE,
                           "Reviewed By": "Utharsika"}))
    assert r.verified_contradiction


# ===========================================================================
# Attribution and blank cells
# ===========================================================================

def test_a_blank_cell_is_no_decision_not_pending_review():
    """Nobody looked, versus somebody looked and deferred. Not the same."""
    r = cr.from_row(row())
    assert not r.recorded
    assert r.decision == ""
    assert r.decision != cr.PENDING_REVIEW
    assert r.blockers() == [], "an unreviewed row is not an error"


def test_pending_review_is_a_real_recorded_decision():
    r = cr.from_row(row(**{"Employee Completion Review": cr.PENDING_REVIEW,
                           "Reviewed By": "Utharsika"}))
    assert r.recorded and r.ok


def test_a_decision_with_no_reviewer_cannot_be_audited():
    r = cr.from_row(row(**{"Employee Completion Review": cr.NOT_COMPLETED}))
    assert r.unattributed
    assert "cannot be attributed" in " ".join(r.blockers())


def test_an_unknown_decision_is_reported_not_silently_counted():
    r = cr.from_row(row(**{"Employee Completion Review": "LOOKS_FINE",
                           "Reviewed By": "Utharsika"}))
    assert not r.known_decision
    assert "not one of the seven" in " ".join(r.blockers())


# ===========================================================================
# The two live rows from today
# ===========================================================================

def test_the_two_real_escalations_start_unreviewed():
    rows = [row(**{"Task ID": "BP-312794"}),
            row(**{"Task ID": "BP-314501",
                   "Escalation ID":
                   "2026-11-19:DONE_WITHOUT_PROOF:T1:f557f5c481b8cdda"})]
    s = cr.summary(rows)
    assert s == {"rows": 2, "reviewed": 0, "not_reviewed": 2,
                 "contradictions": 0, "unattributed": 0, "by_decision": {}}


def test_summary_counts_contradictions_separately():
    rows = [
        row(**{"Employee Completion Review": cr.COMPLETED_NO_PROOF,
               "Reviewed By": "U"}),
        row(**{"Task ID": "BP-314501",
               "Employee Completion Review": cr.COMPLETED_VERIFIED,
               "Proof Verified": cr.PROOF_NOT_CHECKED, "Reviewed By": "U"}),
    ]
    s = cr.summary(rows)
    assert s["reviewed"] == 2
    assert s["contradictions"] == 1
    assert s["by_decision"] == {cr.COMPLETED_NO_PROOF: 1,
                                cr.COMPLETED_VERIFIED: 1}
    assert [r.bp_ref for r in cr.contradictions(rows)] == ["BP-314501"]


# ===========================================================================
# The dropdown contract the sheet is built from
# ===========================================================================

def test_every_requested_decision_is_offered():
    for want in ("PENDING_REVIEW", "COMPLETED_VERIFIED", "COMPLETED_NO_PROOF",
                 "NOT_COMPLETED", "IN_PROGRESS", "BLOCKED",
                 "NEEDS_CLARIFICATION"):
        assert want in cr.DECISIONS
    assert len(cr.DECISIONS) == 7


def test_the_dropdowns_only_offer_known_values():
    assert set(cr.DROPDOWNS["Employee Completion Review"]) == set(cr.DECISIONS)
    assert set(cr.DROPDOWNS["Proof Verified"]) == set(cr.PROOF_STATES)
    for col in cr.DROPDOWNS:
        assert col in cr.REVIEW_COLUMNS


def test_only_one_decision_ever_asserts_evidence():
    """If a second one did, the contradiction check would have a hole."""
    assert cr.ASSERTS_EVIDENCE == (cr.COMPLETED_VERIFIED,)
