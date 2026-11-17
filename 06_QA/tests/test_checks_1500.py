"""
The 15:00 EOD validation.

Covers requirements acceptance tests T06, T07, T08, T09, T14 and the rule
that the seven reporting categories stay apart.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checks_1500 as c15         # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import feed_health as fh          # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
CUTOFF = datetime(2026, 11, 16, 15, 0, tzinfo=SL)


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


def ok_feed(staff_id=fx.ARUDCHELVI):
    return fh.FeedHealth(staff_id, fh.OK, "OK")


def bad_feed(staff_id=fx.ABINAYA):
    return fh.FeedHealth(staff_id, fh.SOURCE_UNAVAILABLE, "LOADING 1/3")


def classify(task, feed=None, checked=None):
    return c15.classify_task(task, cutoff=CUTOFF,
                             feed=feed or ok_feed(), checked_refs=checked)


# --- evidence is a separate axis from the claim ---------------------------

def test_no_link_is_no_evidence():
    assert c15.classify_evidence(fx.task(1, fx.ARUDCHELVI, evidence=None)) \
        == c15.EVIDENCE_NONE


def test_a_link_is_provided_not_checked():
    """The pipeline can see a link exists. It cannot open it."""
    t = fx.task(1, fx.ARUDCHELVI, evidence="https://example.invalid/p")
    assert c15.classify_evidence(t) == c15.EVIDENCE_PROVIDED


def test_only_an_explicit_list_can_promote_a_link_to_checked():
    t = fx.task(9001, fx.ARUDCHELVI, evidence="https://example.invalid/p")
    assert c15.classify_evidence(t, checked_refs={"BP-9001"}) \
        == c15.EVIDENCE_CHECKED


def test_whitespace_is_not_a_proof_link():
    assert c15.classify_evidence(fx.task(1, fx.ARUDCHELVI, evidence="   ")) \
        == c15.EVIDENCE_NONE


# --- T08: a claim is only ever a claim ------------------------------------

def test_a_done_claim_with_no_proof_is_never_credited():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.DONE_CLAIMED,
                         evidence=None))
    assert o.category == c15.DONE_CLAIMED
    assert not o.credited
    assert "never credited automatically" in o.detail


def test_a_done_claim_with_an_unchecked_link_is_still_not_credited():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.DONE_CLAIMED,
                         evidence="https://example.invalid/p"))
    assert o.evidence == c15.EVIDENCE_PROVIDED
    assert not o.credited


def test_even_a_checked_link_does_not_let_this_job_verify():
    o = classify(fx.task(9001, fx.ARUDCHELVI, status=tq.DONE_CLAIMED,
                         evidence="https://example.invalid/p"),
                 checked={"BP-9001"})
    assert o.category == c15.DONE_CLAIMED
    assert not o.credited
    assert "which this job may not make" in o.detail


def test_only_a_verifier_set_status_is_credited():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.VERIFIED_COMPLETED))
    assert o.category == c15.VERIFIED_COMPLETED
    assert o.credited


# --- T09: system closures ------------------------------------------------

@pytest.mark.parametrize("status", [tq.SYSTEM_CLOSED, tq.CANCELLED])
def test_a_system_closure_is_never_the_employees_achievement(status):
    o = classify(fx.task(1, fx.ARUDCHELVI, status=status))
    assert o.category == c15.SYSTEM_CLOSED
    assert not o.credited
    assert not o.unresolved


def test_a_system_closure_is_decided_before_anything_else():
    """Even with a proof link, it must not read as a claim."""
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.SYSTEM_CLOSED,
                         evidence="https://example.invalid/p"))
    assert o.category == c15.SYSTEM_CLOSED


# --- T07: partial and blocked --------------------------------------------

@pytest.mark.parametrize("status,category", [
    (tq.PARTIAL, c15.PARTIAL), (tq.BLOCKED, c15.BLOCKED),
    (tq.NOT_DONE, c15.NOT_DONE)])
def test_partial_blocked_and_not_done_keep_their_own_category(status,
                                                              category):
    o = classify(fx.task(1, fx.ARUDCHELVI, status=status,
                         note="Supplier has not replied."))
    assert o.category == category
    assert not o.credited
    assert o.unresolved


def test_a_reason_is_carried_into_the_detail():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.BLOCKED,
                         note="Waiting for replacement codes."))
    assert "replacement codes" in o.detail


def test_a_missing_explanation_is_flagged():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.PARTIAL, note=""))
    assert o.explanation_missing
    assert "without the required explanation" in o.detail


# --- T06: no update ------------------------------------------------------

def test_an_untouched_task_is_no_update_and_says_so_carefully():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.ASSIGNED))
    assert o.category == c15.NO_UPDATE
    assert "not evidence that no work was done" in o.detail


def test_acknowledged_without_progress_is_still_no_update():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.ACKNOWLEDGED))
    assert o.category == c15.NO_UPDATE


# --- T14: a broken feed is not employee silence --------------------------

def test_an_untouched_task_behind_a_broken_feed_is_source_unavailable():
    o = classify(fx.task(1, fx.ABINAYA, status=tq.ASSIGNED),
                 feed=bad_feed())
    assert o.category == c15.SOURCE_UNAVAILABLE
    assert o.category != c15.NO_UPDATE


def test_a_real_update_still_counts_even_if_the_feed_later_broke():
    """We read the update; the feed breaking afterwards does not erase it."""
    o = classify(fx.task(1, fx.ABINAYA, status=tq.PARTIAL, note="half done"),
                 feed=bad_feed())
    assert o.category == c15.PARTIAL


# --- timestamps ----------------------------------------------------------

def test_an_update_after_the_cutoff_is_marked_late():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.IN_PROGRESS,
                         last_update="16:30"))
    assert o.late


def test_an_update_before_the_cutoff_is_not_late():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.IN_PROGRESS,
                         last_update="14:30"))
    assert not o.late


def test_the_age_of_a_carried_forward_claim_is_shown():
    o = classify(fx.task(1, fx.ARUDCHELVI, status=tq.IN_PROGRESS,
                         day="2026-11-12", last_update="14:00"))
    assert o.event_age_days == 4


# --- person level --------------------------------------------------------

def person(outcomes, cfg, feed=None):
    return c15.decide_person(fx.ARUDCHELVI, outcomes, cfg,
                             feed or ok_feed())


def test_a_clean_person_is_nothing_to_review_and_says_it_is_not_approval(cfg):
    o = [classify(fx.task(1, fx.ARUDCHELVI, status=tq.VERIFIED_COMPLETED))]
    r = person(o, cfg)
    assert r.decision == c15.D_NOTHING
    assert "not an approval" in r.reason


def test_a_done_claim_without_checked_proof_forces_a_review(cfg):
    o = [classify(fx.task(1, fx.ARUDCHELVI, status=tq.DONE_CLAIMED))]
    assert person(o, cfg).decision == c15.D_REVIEW


def test_only_missing_updates_reads_as_no_update_found(cfg):
    o = [classify(fx.task(1, fx.ARUDCHELVI, status=tq.ASSIGNED))]
    assert person(o, cfg).decision == c15.D_NO_UPDATE


def test_a_broken_feed_decides_the_person_before_any_task(cfg):
    r = person([], cfg, feed=bad_feed())
    assert r.decision == c15.D_SOURCE
    assert "No conclusion about this person's work" in r.reason


def test_no_tasks_is_not_the_same_as_no_work(cfg):
    r = person([], cfg)
    assert r.decision == c15.D_NO_UPDATE
    assert "not the same as no work" in r.reason


def test_unresolved_critical_tasks_are_listed(cfg):
    o = [classify(fx.task(9001, fx.ARUDCHELVI, priority="P0",
                          status=tq.ASSIGNED)),
         classify(fx.task(9002, fx.ARUDCHELVI, priority="P3",
                          status=tq.ASSIGNED))]
    r = person(o, cfg)
    assert r.unresolved_priority == ["BP-9001"]


def test_a_verified_critical_task_is_not_unresolved(cfg):
    o = [classify(fx.task(9001, fx.ARUDCHELVI, priority="P0",
                          status=tq.VERIFIED_COMPLETED))]
    assert person(o, cfg).unresolved_priority == []


def test_the_seven_categories_are_counted_separately(cfg):
    o = [
        classify(fx.task(1, fx.ARUDCHELVI, status=tq.DONE_CLAIMED)),
        classify(fx.task(2, fx.ARUDCHELVI, status=tq.PARTIAL, note="x")),
        classify(fx.task(3, fx.ARUDCHELVI, status=tq.BLOCKED, note="x")),
        classify(fx.task(4, fx.ARUDCHELVI, status=tq.NOT_DONE, note="x")),
        classify(fx.task(5, fx.ARUDCHELVI, status=tq.ASSIGNED)),
        classify(fx.task(6, fx.ARUDCHELVI, status=tq.SYSTEM_CLOSED)),
        classify(fx.task(7, fx.ARUDCHELVI, status=tq.VERIFIED_COMPLETED)),
    ]
    r = person(o, cfg)
    for category in (c15.DONE_CLAIMED, c15.PARTIAL, c15.BLOCKED,
                     c15.NOT_DONE, c15.NO_UPDATE, c15.SYSTEM_CLOSED,
                     c15.VERIFIED_COMPLETED):
        assert r.bucket(category) == 1, category


def test_no_score_or_pass_is_ever_issued(cfg):
    o = [classify(fx.task(1, fx.ARUDCHELVI, status=tq.VERIFIED_COMPLETED))]
    row = person(o, cfg).as_row()
    text = " ".join(str(v) for v in row.values()).upper()
    assert "PASS" not in text
    assert "SCORE" not in text
    assert "FAIL" not in text


# --- the whole team ------------------------------------------------------

def test_the_report_covers_every_member(cfg):
    report = c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", cutoff=CUTOFF,
        health=fx.health(cfg, at=CUTOFF))
    assert sorted(r.staff_id for r in report.results) == sorted(cfg.roster)


def test_the_fixture_gives_the_expected_decisions(cfg):
    report = c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", cutoff=CUTOFF,
        health=fx.health(cfg, at=CUTOFF))
    counts = report.counts()
    assert counts[c15.D_SOURCE] == 2
    assert counts[c15.D_REVIEW] == 3


def test_tasks_are_reconciled_by_reference_not_position(cfg):
    """Reversing the input must not change any task's outcome."""
    by_staff = fx.tasks_by_staff()
    forward = c15.reconcile(by_staff, cfg, work_date="2026-11-16",
                            cutoff=CUTOFF, health=fx.health(cfg, at=CUTOFF))
    reversed_ = {k: list(reversed(v)) for k, v in by_staff.items()}
    backward = c15.reconcile(reversed_, cfg, work_date="2026-11-16",
                             cutoff=CUTOFF, health=fx.health(cfg, at=CUTOFF))

    def outcomes(rep):
        return {o.bp_ref: o.category for r in rep.results for o in r.outcomes}

    assert outcomes(forward) == outcomes(backward)


def test_a_task_listed_under_the_wrong_person_is_not_counted_for_them(cfg):
    by_staff = {fx.ARUDCHELVI: [fx.task(1, fx.JATHISHA)]}
    report = c15.reconcile(by_staff, cfg, work_date="2026-11-16",
                           cutoff=CUTOFF, health=fx.health(cfg, at=CUTOFF))
    r = next(x for x in report.results if x.staff_id == fx.ARUDCHELVI)
    assert r.tasks_in_scope == 0


def test_totals_name_every_category(cfg):
    report = c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", cutoff=CUTOFF,
        health=fx.health(cfg, at=CUTOFF))
    assert set(report.totals()) == {
        c15.DONE_CLAIMED, c15.PARTIAL, c15.BLOCKED, c15.NOT_DONE,
        c15.NO_UPDATE, c15.SOURCE_UNAVAILABLE, c15.SYSTEM_CLOSED,
        c15.VERIFIED_COMPLETED}


def test_task_rows_each_carry_their_bp_reference(cfg):
    report = c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date="2026-11-16", cutoff=CUTOFF,
        health=fx.health(cfg, at=CUTOFF))
    rows = report.task_rows()
    assert rows
    assert all(r["Task ID"].startswith("BP-") for r in rows)
