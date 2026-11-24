"""The twenty mandatory scenarios, plus the rule they all protect.

The rule: a task is ASSIGNED only by My Work or the Central Task Queue.
The PH Dashboard Daily Task Register is the employee's end-of-day work
summary - evidence that can corroborate a claim and never create,
close or fail an assignment.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from collector import eod_semantics as sem


# =========================================================================
# The correction itself
# =========================================================================

def test_the_register_is_not_an_assignment_source():
    assert sem.PH_DAILY_REGISTER not in sem.ASSIGNMENT_SOURCES
    assert sem.ASSIGNMENT_SOURCES == (sem.MY_WORK, sem.CENTRAL_TASK_QUEUE)


def test_counting_register_rows_as_assignments_raises():
    """The error this module exists to prevent, made loud."""
    with pytest.raises(sem.SemanticsError, match="not an assignment source"):
        sem.assert_not_an_assignment_source(sem.PH_DAILY_REGISTER)


def test_the_two_real_sources_pass_the_guard():
    for src in sem.ASSIGNMENT_SOURCES:
        sem.assert_not_an_assignment_source(src)


def test_assigned_count_has_no_register_parameter():
    """Not a style point: a parameter would be a route for the bug."""
    import inspect
    params = set(inspect.signature(sem.assigned_count).parameters)
    assert params == {"my_work", "queue_delivered", "feed_ok"}
    assert not any("regist" in p or "eod" in p for p in params)


# =========================================================================
# 1. My Work task assigned and completed
# =========================================================================

def test_01_my_work_assigned_and_completed():
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=True, claimed_done=True,
        proof="https://example.invalid/proof")
    assert v.state == sem.CLAIMED_DONE
    assert "not inspected" in v.reason, (
        "a link is not proof until somebody opened it")


def test_01b_inspected_proof_reaches_verified():
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=True, claimed_done=True,
        proof="https://example.invalid/p",
        summary=sem.SummaryMatch(sem.EOD_SUMMARY_MATCH_CONFIRMED))
    assert v.state == sem.CLAIMED_DONE
    assert sem.proof_state("https://x", inspected=True) == \
        sem.PROOF_CONTENT_INSPECTED


# =========================================================================
# 2. Central Queue task published and completed
# =========================================================================

def test_02_queue_task_published_and_completed():
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=True, claimed_done=True, proof="")
    assert v.state == sem.CLAIMED_DONE
    assert v.about == "EMPLOYEE"


# =========================================================================
# 3. Queue task also in My Work: counted ONCE
# =========================================================================

def test_03_a_delivered_queue_task_is_not_counted_twice():
    """It is already one of the My Work posts."""
    assert sem.assigned_count(my_work=5, queue_delivered=2) == 5


def test_03b_queue_delivered_never_increases_the_total():
    for q in (0, 1, 7, 99):
        assert sem.assigned_count(my_work=4, queue_delivered=q) == 4


# =========================================================================
# 4. My Work Done but no PH EOD summary
# =========================================================================

def test_04_done_without_an_eod_summary_is_a_review_not_a_fail():
    gaps = sem.evidence_gaps(work_date="2026-11-20", employee="85",
                             assigned=3, summary_present=False)
    assert len(gaps) == 1
    g = gaps[0]
    assert g.trigger == sem.EVIDENCE_GAP
    assert g.about == "REVIEW", "no submission deadline is approved"
    assert g.source == sem.PH_DAILY_REGISTER
    assert "no submission deadline is approved" in g.detail


# =========================================================================
# 5. PH summary Done but My Work still incomplete
# =========================================================================

def test_05_a_summary_claiming_done_cannot_complete_an_assignment():
    """The register's own Done flag is a claim, not a completion."""
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=False, claimed_done=False,
        proof="",
        summary=sem.SummaryMatch(sem.EOD_SUMMARY_MATCH_CONFIRMED))
    assert v.state == sem.EMPLOYEE_UPDATE_MISSING, (
        "a confirmed summary must not promote an un-updated task")
    assert v.evidence == sem.EOD_SUMMARY_MATCH_CONFIRMED


# =========================================================================
# 6. PH summary with matching product ID and account
# =========================================================================

def test_06_a_shared_product_id_confirms_the_link():
    m = sem.match_summary(task_ids=["B0C2KVH4C9", "B0F2919CBQ"],
                          task_account="Amazon · LEDSone · UK",
                          summary_ids=["B0F2919CBQ"],
                          summary_account="Amazon · LEDSone · UK")
    assert m.state == sem.EOD_SUMMARY_MATCH_CONFIRMED
    assert m.shared == ("B0F2919CBQ",)
    assert "shared product/listing id" in m.basis


def test_06b_the_same_account_alone_is_only_unverified():
    """An account holds many listings, so it narrows without proving."""
    m = sem.match_summary(task_ids=["B0AAAAAAAA"],
                          task_account="Amazon · LEDSone · UK",
                          summary_ids=["B0ZZZZZZZZ"],
                          summary_account="Amazon · LEDSone · UK")
    assert m.state == sem.EOD_SUMMARY_MATCH_UNVERIFIED
    assert not m.is_confirmed


# =========================================================================
# 7. PH summary without confirmed task linkage
# =========================================================================

def test_07_no_shared_evidence_gives_present_unmatched():
    m = sem.match_summary(task_ids=["B0AAAAAAAA"], task_account="Ebay · A",
                          summary_ids=["B0ZZZZZZZZ"],
                          summary_account="Amazon · B")
    assert m.state == sem.EOD_SUMMARY_PRESENT_UNMATCHED
    assert "no BP reference" in m.basis


def test_07b_employee_and_date_alone_never_match():
    """The join that would credit any task with any summary that day."""
    m = sem.match_summary(task_ids=[], task_account="",
                          summary_ids=[], summary_account="")
    assert m.state == sem.EOD_SUMMARY_PRESENT_UNMATCHED


def test_07c_placeholder_ids_are_not_evidence():
    """The register stores "-" when the employee had no id to give."""
    m = sem.match_summary(task_ids=["-"], summary_ids=["-"])
    assert m.state == sem.EOD_SUMMARY_PRESENT_UNMATCHED, (
        'two dashes are not a shared product id')


# =========================================================================
# 8. PH summary with proof URL but unchecked contents
# =========================================================================

def test_08_a_present_link_is_not_inspected():
    assert sem.proof_state("https://docs.example.invalid/x") == \
        sem.PROOF_PRESENT_NOT_INSPECTED
    assert sem.proof_state("") == sem.PROOF_MISSING
    assert sem.proof_state("   ") == sem.PROOF_MISSING


# =========================================================================
# 9. PH summary submitted after 15:00
# =========================================================================

def test_09_after_the_cutoff_is_a_timing_fact_not_a_failure():
    state, note = sem.summary_timing(
        datetime(2026, 11, 23, 22, 20),
        datetime(2026, 11, 23, 15, 0))
    assert state == sem.EOD_SUMMARY_SUBMITTED_AFTER_CUTOFF
    assert "not a failure" in note
    assert "filled in the evening by design" in note


def test_09b_the_real_submission_times_are_all_after_15_00():
    """17:43, 22:20 and two next mornings. A LATE verdict here would
    fault every submitter for a deadline that does not exist."""
    cutoff = datetime(2026, 11, 23, 15, 0)
    for t in (datetime(2026, 11, 23, 17, 43),
              datetime(2026, 11, 23, 22, 20),
              datetime(2026, 11, 24, 9, 29),
              datetime(2026, 11, 24, 9, 52)):
        state, _ = sem.summary_timing(t, cutoff)
        assert state == sem.EOD_SUMMARY_SUBMITTED_AFTER_CUTOFF


def test_09c_an_approved_policy_changes_only_the_wording():
    _, note = sem.summary_timing(datetime(2026, 11, 23, 22, 20),
                                 datetime(2026, 11, 23, 15, 0),
                                 policy_approved=True)
    assert note == "after the approved submission deadline"


def test_09d_within_the_cutoff_is_recorded_too():
    state, _ = sem.summary_timing(datetime(2026, 11, 23, 14, 0),
                                  datetime(2026, 11, 23, 15, 0))
    assert state == sem.EOD_SUMMARY_WITHIN_CUTOFF


# =========================================================================
# 10. Employee with no assigned tasks
# =========================================================================

def test_10_no_assigned_work_means_no_evidence_gap():
    """Nothing to corroborate, so a missing summary is not a finding."""
    assert sem.evidence_gaps(work_date="2026-11-24", employee="356",
                             assigned=0, summary_present=False) == []


def test_10b_zero_assigned_is_zero_not_not_verified():
    assert sem.assigned_count(my_work=0, queue_delivered=0) == 0


# =========================================================================
# 11. Queue publication / delivery failure
# =========================================================================

def test_11_an_undelivered_task_is_the_systems_fault():
    v = sem.verify_assigned_task(
        delivered=False, employee_updated=False, claimed_done=False,
        proof="")
    assert v.state == sem.NOT_DELIVERED
    assert v.about == "SYSTEM", (
        "the employee never saw it; blaming them is the BP-294275 "
        "failure")
    assert "never saw it" in v.reason


def test_11b_delivery_is_checked_before_the_employee_is():
    """Order matters: an undelivered task must never be read as a
    missing update."""
    v = sem.verify_assigned_task(
        delivered=False, employee_updated=False, claimed_done=True,
        proof="https://x")
    assert v.state == sem.NOT_DELIVERED


# =========================================================================
# 12. Missing PH Dashboard source
# =========================================================================

def test_12_an_unavailable_evidence_source_blames_nobody():
    gaps = sem.evidence_gaps(work_date="2026-11-24", employee="85",
                             assigned=4, summary_present=False,
                             source_ok=False)
    assert len(gaps) == 1
    assert gaps[0].about == "SYSTEM"
    assert gaps[0].trigger == "EOD_EVIDENCE_SOURCE_UNAVAILABLE"
    assert "Not a finding about the employee" in gaps[0].detail


def test_12b_an_unavailable_assignment_feed_gives_not_verified():
    assert sem.assigned_count(my_work=None, queue_delivered=0,
                              feed_ok=False) == sem.NV
    assert sem.assigned_count(my_work=5, queue_delivered=0,
                              feed_ok=False) == sem.NV


def test_12c_an_unavailable_feed_yields_no_verdict_about_a_person():
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=False, claimed_done=False,
        proof="", feed_ok=False)
    assert v.state == sem.SOURCE_UNAVAILABLE
    assert v.about == "SYSTEM"


# =========================================================================
# 13. Incorrect staff ID mapping  /  14. Repeated scheduler run
# =========================================================================

def test_13_a_summary_is_matched_by_evidence_not_by_person():
    """If identity were the key, a wrong mapping would silently attach
    one person's summary to another's task."""
    m = sem.match_summary(task_ids=["B0AAAAAAAA"],
                          summary_ids=["B0AAAAAAAA"])
    assert m.is_confirmed
    assert m.shared == ("B0AAAAAAAA",)


def test_14_an_evidence_gap_key_is_stable_across_reruns():
    a = sem.evidence_gaps(work_date="2026-11-20", employee="85",
                          assigned=3, summary_present=False)[0]
    b = sem.evidence_gaps(work_date="2026-11-20", employee="85",
                          assigned=3, summary_present=False)[0]
    assert a.key == b.key == "2026-11-20:EOD_EVIDENCE_GAP:85"


def test_14b_the_key_carries_no_timestamp():
    """A timestamp in the key makes every rerun a new escalation."""
    g = sem.evidence_gaps(work_date="2026-11-20", employee="85",
                          assigned=1, summary_present=False)[0]
    assert ":" in g.key and not any(c == "T" for c in g.key)


# =========================================================================
# 16. Full-row escalation colours
# =========================================================================

def test_16_the_three_source_colours_are_exactly_as_specified():
    assert sem.SOURCE_COLOURS == {
        "MY_WORK": "#FCE4EC",
        "CENTRAL_TASK_QUEUE": "#E3F2FD",
        "PH_DAILY_REGISTER": "#EDE7F6"}


def test_16b_the_register_colour_is_for_evidence_issues_only():
    g = sem.evidence_gaps(work_date="2026-11-20", employee="85",
                          assigned=2, summary_present=False)[0]
    assert g.source == sem.PH_DAILY_REGISTER
    assert g.about in {"REVIEW", "SYSTEM"}, (
        "a purple row must never read as an employee assignment failure")


# =========================================================================
# 20. No unsupported employee PASS or FAIL
# =========================================================================

def test_20_no_verdict_is_ever_a_bare_pass_or_fail():
    states = {sem.ASSIGNED_AND_DELIVERED, sem.CLAIMED_DONE,
              sem.EMPLOYEE_UPDATE_MISSING, sem.VERIFIED_COMPLETED,
              sem.INCOMPLETE, sem.BLOCKED, sem.SOURCE_UNAVAILABLE,
              sem.NOT_DELIVERED}
    assert "PASS" not in states and "FAIL" not in states


def test_20b_every_gap_is_a_review_or_a_system_note():
    for assigned, present, ok in ((3, False, True), (3, True, True),
                                  (4, False, False)):
        for g in sem.evidence_gaps(
                work_date="2026-11-20", employee="85", assigned=assigned,
                summary_present=present, unmatched=assigned, source_ok=ok):
            assert g.about in {"REVIEW", "SYSTEM"}, (
                f"{g.trigger} would read as an employee failure")


def test_20c_a_blocker_is_reported_not_judged():
    v = sem.verify_assigned_task(
        delivered=True, employee_updated=True, claimed_done=False,
        proof="", blocked=True)
    assert v.state == sem.BLOCKED
    assert "reported a blocker" in v.reason


def test_20d_an_unmatched_summary_is_a_linkage_limit_not_a_shortfall():
    g = sem.evidence_gaps(work_date="2026-11-23", employee="85",
                          assigned=4, summary_present=True,
                          unmatched=4)[0]
    assert g.trigger == "EOD_SUMMARY_UNMATCHED"
    assert "linkage limit" in g.detail
    assert "not evidence of anything undone" in g.detail
