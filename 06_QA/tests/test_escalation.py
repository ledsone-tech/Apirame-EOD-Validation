"""
The five-tier escalation chain.

Covers requirements acceptance tests T10 (a repeated run escalates nothing
twice) and T11 (advance only through approved recipients and SLAs).
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checks_0900 as c09         # noqa: E402
from collector import checks_1500 as c15         # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import escalation as esc          # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 16, 15, 5, tzinfo=SL)
DAY = "2026-11-16"


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


@pytest.fixture
def live(cfg):
    """A config whose chain is approved and whose tiers resolve (test only)."""
    return fx.approved_escalation(cfg)


def engine(cfg, **over):
    kw = {"work_date": DAY, "now": NOW}
    kw.update(over)
    return esc.EscalationEngine(cfg, **kw)


# --- the shipped configuration sends nothing ------------------------------

def test_the_chain_has_five_tiers_in_the_requested_order(cfg):
    tiers = esc.load_tiers(cfg)
    assert [tiers[i].label for i in sorted(tiers)] == [
        "Utharsika", "Bietrick", "HR / Arun", "Suman", "Rajiv"]


def test_three_of_five_tiers_have_no_confirmed_recipient(cfg):
    tiers = esc.load_tiers(cfg)
    assert [t.tier for t in tiers.values() if not t.resolved] == [2, 3, 4, 5]


def test_nothing_is_sent_while_the_chain_is_unapproved(cfg):
    e = engine(cfg)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    assert rec.state == esc.SUPPRESSED_UNAPPROVED
    assert e.summary()["by_state"] == {esc.SUPPRESSED_UNAPPROVED: 1}


def test_the_suppression_says_exactly_what_is_missing(cfg):
    rec = engine(cfg).raise_for(
        trigger=esc.T_NO_UPDATE, reason="x", tier=2,
        subject_staff_id=fx.ARUDCHELVI)
    assert "no confirmed recipient" in rec.blocker


def test_a_candidate_recipient_is_named_but_not_used(cfg):
    rec = engine(cfg).raise_for(
        trigger=esc.T_NO_UPDATE, reason="x", tier=3,
        subject_staff_id=fx.ARUDCHELVI)
    assert rec.recipient_staff_id is None
    assert "131" in rec.blocker


def test_an_approved_chain_records_but_still_does_not_transmit(live):
    """Even fully approved, this engine only records the decision."""
    rec = engine(live).raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                                 subject_staff_id=fx.ARUDCHELVI)
    assert rec.state == esc.RECORDED_NOT_SENT
    assert rec.sent_at is None


# --- T10: deduplication ---------------------------------------------------

def test_the_same_cause_twice_in_one_run_raises_once(cfg):
    e = engine(cfg)
    first = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                        subject_staff_id=fx.ARUDCHELVI, task_ref="BP-9001")
    second = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                         subject_staff_id=fx.ARUDCHELVI, task_ref="BP-9001")
    assert first is not None and second is None
    assert e.summary()["suppressed_duplicates"] == 1


def test_a_rerun_seeded_with_the_first_runs_keys_raises_nothing(cfg):
    first = engine(cfg)
    esc.route_eod_report(_eod(cfg), first)
    assert first.summary()["raised"] > 0

    second = engine(cfg, existing_keys={r.dedupe_key for r in first.records})
    esc.route_eod_report(_eod(cfg), second)
    assert second.summary()["raised"] == 0
    assert second.summary()["suppressed_duplicates"] > 0


def test_the_key_does_not_move_with_the_clock(cfg):
    a = esc.dedupe_key(work_date=DAY, trigger=esc.T_NO_UPDATE,
                       subject="BP-9001", tier=1)
    b = esc.dedupe_key(work_date=DAY, trigger=esc.T_NO_UPDATE,
                       subject="BP-9001", tier=1)
    assert a == b


def test_different_causes_get_different_keys(cfg):
    base = dict(work_date=DAY, trigger=esc.T_NO_UPDATE, subject="BP-9001",
                tier=1)
    assert esc.dedupe_key(**base) != esc.dedupe_key(**{**base, "tier": 2})
    assert esc.dedupe_key(**base) != esc.dedupe_key(
        **{**base, "subject": "BP-9002"})
    assert esc.dedupe_key(**base) != esc.dedupe_key(
        **{**base, "work_date": "2026-11-17"})


def test_the_same_cause_on_a_new_day_is_a_new_escalation(cfg):
    e1 = engine(cfg)
    e1.raise_for(trigger=esc.T_NO_UPDATE, reason="x", task_ref="BP-9001")
    e2 = esc.EscalationEngine(cfg, work_date="2026-11-17", now=NOW,
                              existing_keys={r.dedupe_key
                                             for r in e1.records})
    assert e2.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                        task_ref="BP-9001") is not None


# --- T11: advancing tiers -------------------------------------------------

def test_an_unapproved_sla_refuses_to_advance(cfg):
    e = engine(cfg)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    assert e.advance(rec) is None


def test_with_an_approved_sla_an_overdue_escalation_advances(live):
    e = esc.EscalationEngine(live, work_date=DAY, now=NOW)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    later = esc.EscalationEngine(
        live, work_date=DAY, now=NOW + timedelta(minutes=90),
        existing_keys={rec.dedupe_key})
    nxt = later.advance(rec)
    assert nxt is not None and nxt.tier == rec.tier + 1


def test_it_does_not_advance_before_the_sla_expires(live):
    e = esc.EscalationEngine(live, work_date=DAY, now=NOW)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    soon = esc.EscalationEngine(live, work_date=DAY,
                                now=NOW + timedelta(minutes=10),
                                existing_keys={rec.dedupe_key})
    assert soon.advance(rec) is None


def test_an_acknowledged_escalation_does_not_advance(live):
    e = esc.EscalationEngine(live, work_date=DAY, now=NOW)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    esc.acknowledge(rec, by_staff_id=1001, at=NOW)
    later = esc.EscalationEngine(live, work_date=DAY,
                                 now=NOW + timedelta(hours=4),
                                 existing_keys={rec.dedupe_key})
    assert later.advance(rec) is None


def test_the_chain_stops_at_the_last_tier(live):
    e = esc.EscalationEngine(live, work_date=DAY,
                             now=NOW + timedelta(hours=4))
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI, tier=5)
    assert e.advance(rec) is None


def test_acknowledging_and_resolving_record_who_and_when(live):
    e = esc.EscalationEngine(live, work_date=DAY, now=NOW)
    rec = e.raise_for(trigger=esc.T_NO_UPDATE, reason="x",
                      subject_staff_id=fx.ARUDCHELVI)
    esc.acknowledge(rec, by_staff_id=1001, at=NOW)
    assert rec.state == esc.ACKNOWLEDGED and rec.acknowledged_by == 1001
    esc.resolve(rec, at=NOW, resolution="employee updated the sheet")
    assert rec.state == esc.RESOLVED and rec.resolved_at == NOW.isoformat()


# --- routing --------------------------------------------------------------

def _eod(cfg):
    return c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date=DAY,
        cutoff=datetime(2026, 11, 16, 15, 0, tzinfo=SL),
        health=fx.health(cfg, at=datetime(2026, 11, 16, 15, 0, tzinfo=SL)))


def _assignment(cfg, **over):
    at = datetime(2026, 11, 16, 9, 0, tzinfo=SL)
    kw = dict(work_date=DAY, at=at, health=fx.health(cfg, at=at))
    kw.update(over)
    return c09.run_assignment_check(fx.tasks_by_staff(), cfg, **kw)


def test_a_broken_feed_escalates_to_the_technical_tier_not_the_subleader(cfg):
    e = engine(cfg)
    esc.route_assignment_report(_assignment(cfg), e)
    source = [r for r in e.records
              if r.trigger_code == esc.T_SOURCE_FAILURE]
    assert source
    assert all(r.tier == 4 for r in source)


def test_a_source_failure_never_names_the_employee_as_the_problem(cfg):
    e = engine(cfg)
    esc.route_eod_report(_eod(cfg), e)
    for r in e.records:
        if r.trigger_code == esc.T_SOURCE_FAILURE:
            assert "could not be read" in r.reason or "unavailable" in r.reason


def test_a_missing_assignment_is_not_escalated_while_the_rule_is_unapproved(
        cfg):
    e = engine(cfg)
    esc.route_assignment_report(
        _assignment(cfg, policy=c09.AssignmentPolicy(
            require_assignment_by_check_time=True)), e)
    assert not [r for r in e.records
                if r.trigger_code == esc.T_MISSING_ASSIGNMENT]


def test_with_the_rule_approved_it_is_escalated(cfg):
    e = engine(cfg)
    report = _assignment(cfg, policy=c09.AssignmentPolicy(
        require_assignment_by_check_time=True, approved_by="Suman"))
    # Give somebody an empty queue so the trigger can fire.
    report.results[0].result = c09.MISSING_ASSIGNMENT
    esc.route_assignment_report(report, e)
    assert [r for r in e.records
            if r.trigger_code == esc.T_MISSING_ASSIGNMENT]


def test_an_unstructured_task_escalates_to_the_subleader(cfg):
    e = engine(cfg)
    esc.route_assignment_report(_assignment(cfg), e)
    un = [r for r in e.records if r.trigger_code == esc.T_UNSTRUCTURED]
    assert un and all(r.tier == 1 for r in un)


def test_a_done_claim_without_proof_asks_for_proof_and_does_not_fail_anyone(
        cfg):
    e = engine(cfg)
    esc.route_eod_report(_eod(cfg), e)
    claims = [r for r in e.records
              if r.trigger_code == esc.T_DONE_NO_PROOF]
    assert claims
    for r in claims:
        assert "not a FAIL" in r.reason


def test_a_no_update_escalation_says_it_is_not_a_finding_of_no_work(cfg):
    e = engine(cfg)
    esc.route_eod_report(_eod(cfg), e)
    for r in e.records:
        if r.trigger_code == esc.T_NO_UPDATE:
            assert "not a finding that no work was done" in r.reason


def test_rows_are_renderable_and_carry_the_blocker(cfg):
    e = engine(cfg)
    esc.route_eod_report(_eod(cfg), e)
    rows = e.rows()
    assert rows
    assert all(r["State"] == esc.SUPPRESSED_UNAPPROVED for r in rows)
    assert all(r["Blocker"] for r in rows)


def test_every_trigger_has_a_starting_tier():
    """Structural: a new trigger must be given a tier, not default silently."""
    triggers = {v for k, v in vars(esc).items()
                if k.startswith("T_") and isinstance(v, str)}
    assert triggers <= set(esc._START_TIER)
