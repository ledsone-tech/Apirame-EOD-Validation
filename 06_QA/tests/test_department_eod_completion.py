"""Closure classification and proof verification.

The expensive mistake here is not a crash: it is counting a task the
employee never saw as something they achieved. These tests are mostly about
what `completion` REFUSES to count.

The `close_note` literals below were read out of
`staging_ai.person_board_post` on 2026-12-09 (60 days, all teams), with the
counts observed at the time recorded beside them. They are fixtures, not
guesses, and a future engine reason that does not match any of them must
land in UNCLASSIFIED rather than in somebody's completions.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import completion  # noqa: E402

#: (close_note, expected kind, count observed on 2026-12-09)
REAL_CLOSURES = (
    ("QUALITY_HOLD (MD-067): Q11 this task was challenged",
     completion.QUALITY_HOLD, 8254),
    ("QUALITY_HOLD (MD-094): Q19 no objective: say whether",
     completion.QUALITY_HOLD, 3939),
    ("HELD_BY_PRIME_GATE (trigger): listing content not from channel",
     completion.PRIME_GATE_HELD, 3394),
    ("HELD_BY_PRIME_GATE 26 Oct 06:10 SL: listing content",
     completion.PRIME_GATE_HELD, 2879),
    ("SUPERSEDED: decline-test CONTROL SKU (decline_split.)",
     completion.SUPERSEDED, 1062),
    ("REMOVED: expired - not started 7 days after the due date",
     completion.REMOVED, 1003),
    ("HELD_BY_PRIME_GATE 25 Oct run 3: GBP figure in staff",
     completion.PRIME_GATE_HELD, 225),
    ("WITHDRAWN_BY_PRIME 2 Nov 2026: stale - its deadline",
     completion.WITHDRAWN, 168),
    ("Replaced by today's gap list (fn_ph_lead_board_post)",
     completion.REGENERATED, 156),
    ("FRESH_START 2026-11-16 (Mani t11u): Nelliyadi pilot",
     completion.FRESH_START, 139),
    ("Withdrawn automatically (MDI-20261028-01): content 1",
     completion.WITHDRAWN, 118),
    ("Withdrawn automatically (protection gate, MDI-202611",
     completion.WITHDRAWN, 102),
    ("RESOLVED: draft closed", completion.ADMIN_RESOLVED, 94),
)


# --- every real closure reason is classified, none counted ------------------

@pytest.mark.parametrize("note,kind,_count", REAL_CLOSURES)
def test_every_observed_closure_reason_is_classified(note, kind, _count):
    assert completion.classify(
        note, closed_at=datetime(2026, 12, 8, 17, 0)).kind == kind


@pytest.mark.parametrize("note,kind,_count", REAL_CLOSURES)
def test_no_observed_system_closure_counts_as_a_completion(note, kind, _count):
    out = completion.classify(note, closed_at=datetime(2026, 12, 8, 17, 0))
    assert out.counts_as_completion is False
    assert out.is_system is True


def test_the_two_biggest_reasons_are_quality_gate_refusals():
    """8254 + 3939 closures the employee never saw. The single largest
    category in the database, and the one most costly to miscount."""
    top = [c for c in REAL_CLOSURES if c[2] >= 3939]
    assert all(k == completion.QUALITY_HOLD for _, k, _c in top)


# --- the rule that protects against the next new reason ---------------------

def test_an_unrecognised_closure_is_never_a_completion():
    out = completion.classify("ZZZ_BRAND_NEW_GATE 2027: something happened",
                              closed_at=datetime(2026, 12, 8, 17, 0))
    assert out.kind == completion.UNCLASSIFIED
    assert out.counts_as_completion is False
    assert out.needs_review is True


def test_an_unrecognised_closure_quotes_itself_for_a_human():
    out = completion.classify("ZZZ_BRAND_NEW_GATE: detail here",
                              closed_at=datetime(2026, 12, 8, 17, 0))
    assert "ZZZ_BRAND_NEW_GATE" in out.reason


@pytest.mark.parametrize("note", [None, "", "   ", "\t\n"])
def test_a_closure_with_no_reason_is_not_a_completion(note):
    out = completion.classify(note, closed_at=datetime(2026, 12, 8, 17, 0))
    assert out.kind == completion.UNCLASSIFIED
    assert out.counts_as_completion is False
    assert out.needs_review is True


# --- an open task is pending, not a data problem -----------------------------

def test_an_open_task_is_pending_not_an_unclassified_closure():
    """Found against real data: 4 of 13 task references came back
    `needs_review` only because they were still open. Work that is owed is
    not a data problem, and flagging it as one teaches leads to ignore the
    flag."""
    out = completion.classify(None, closed_at=None)
    assert out.kind == completion.PENDING
    assert out.needs_review is False
    assert out.counts_as_completion is False


def test_a_pending_task_is_not_a_system_closure():
    out = completion.classify(None, closed_at=None)
    assert out.is_system is False


def test_pending_tasks_are_counted_in_their_own_column():
    rows = [completion.classify(None, closed_at=None) for _ in range(3)]
    rows.append(completion.classify("QUALITY_HOLD (MD-094): Q19",
                                    closed_at=datetime(2026, 12, 8, 9, 0)))
    out = completion.summarise(rows, [])
    assert out["pending"] == 3
    assert out["system_closed"] == 1
    assert out["claimed"] == 0


# --- an employee closure with a link -----------------------------------------

def test_a_closure_carrying_a_link_counts_as_a_claim():
    out = completion.classify("https://1drv.ms/w/c/048b8bd702c2fac2/IQDY",
                              closed_at=datetime(2026, 12, 8, 17, 0))
    assert out.kind == completion.EMPLOYEE_CLOSED
    assert out.counts_as_completion is True
    assert out.is_system is False


def test_a_claim_is_a_claim_and_not_a_verification():
    out = completion.classify("https://example.com/proof",
                              closed_at=datetime(2026, 12, 8, 17, 0))
    assert "VERIFIED only once the proof itself is checked" in out.reason


def test_an_instant_closure_with_a_link_is_too_fast_to_be_work():
    """The engine closes in the same transaction that creates the post.
    A link does not make that employee work."""
    created = datetime(2026, 12, 8, 9, 0, 0)
    out = completion.classify("https://example.com/proof",
                              created_at=created,
                              closed_at=created + timedelta(seconds=3))
    assert out.counts_as_completion is False
    assert out.needs_review is True


def test_a_normal_employee_closure_is_not_penalised_for_timing():
    created = datetime(2026, 12, 8, 9, 0, 0)
    out = completion.classify("https://example.com/proof",
                              created_at=created,
                              closed_at=created + timedelta(hours=4))
    assert out.counts_as_completion is True


def test_a_system_closure_is_never_reclassified_by_timing():
    """Timing only ever flags a claim; it cannot rescue a refusal."""
    created = datetime(2026, 12, 8, 9, 0, 0)
    out = completion.classify("QUALITY_HOLD (MD-094): Q19",
                              created_at=created,
                              closed_at=created + timedelta(hours=9))
    assert out.kind == completion.QUALITY_HOLD
    assert out.counts_as_completion is False


# --- proof: what VERIFIED requires -------------------------------------------

def _full_proof(**over):
    row = {"proof_present": True, "proof_is_link": True,
           "proof_reachable": True, "proof_matches_task": True,
           "note_explains": True,
           "proof_checked_at": datetime(2026, 12, 8, 16, 0)}
    row.update(over)
    return row


def test_a_complete_inspected_proof_is_verified():
    assert completion.verify(_full_proof()).is_verified


def test_no_review_record_is_not_verified_and_says_why():
    out = completion.verify(None)
    assert out.state == completion.NOT_VERIFIED
    assert "nothing has been checked" in out.reason


@pytest.mark.parametrize("column", [c for c, _ in completion.PROOF_CONDITIONS])
def test_every_proof_condition_is_required_on_its_own(column):
    out = completion.verify(_full_proof(**{column: False}))
    assert not out.is_verified, f"{column} was not required"


def test_an_uninspected_proof_is_not_verified():
    """A link nobody opened is a claim, not evidence."""
    out = completion.verify(_full_proof(proof_checked_at=None))
    assert not out.is_verified
    assert any("never inspected" in m for m in out.missing)


def test_the_verdict_names_each_missing_thing():
    out = completion.verify(_full_proof(proof_present=False,
                                        proof_reachable=False))
    assert len(out.missing) >= 2
    assert "no proof was attached" in out.missing


def test_an_existing_score_is_not_treated_as_evidence():
    """`completion_review` carries score, verdict and human_verdict. No
    scoring policy is approved, so none of them may verify anything."""
    out = completion.verify({"score": 10, "verdict": "PASS",
                             "human_verdict": "PASS"})
    assert not out.is_verified


def test_proof_conditions_are_not_inferred_from_one_another():
    """Present but not a link must still fail, or a bare string passes."""
    out = completion.verify(_full_proof(proof_is_link=False))
    assert not out.is_verified


# --- the summary must keep the two figures apart -----------------------------

def test_system_closures_are_reported_separately_from_completions():
    at = datetime(2026, 12, 8, 17, 0)
    classifications = [completion.classify(n, closed_at=at)
                       for n, _k, _c in REAL_CLOSURES]
    classifications.append(
        completion.classify("https://example.com/p", closed_at=at))
    verdicts = [completion.verify(None)] * len(classifications)
    out = completion.summarise(classifications, verdicts)
    assert out["system_closed"] == len(REAL_CLOSURES)
    assert out["claimed"] == 1
    assert out["verified"] == 0


def test_a_summary_of_only_system_closures_claims_nothing():
    classifications = [
        completion.classify(n, closed_at=datetime(2026, 12, 8, 17, 0))
        for n, _k, _c in REAL_CLOSURES]
    out = completion.summarise(classifications, [])
    assert out["claimed"] == 0
    assert out["verified"] == 0
    assert out["system_closed"] == out["tasks"]
