"""
The central task queue: who may publish, what a valid task is, what order
work comes in, and which status changes are allowed.

Covers requirements acceptance tests T01, T02, T03, T04, T07, T08, T09, T15.
"""

from __future__ import annotations

import random
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dev_fixture as fx          # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=SL)


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


@pytest.fixture
def approved(cfg):
    """A config in which Utharsika is an approved publisher (test only)."""
    return fx.approved_config(cfg)


def draft(**over):
    d = {
        "assignee_staff_id": fx.ARUDCHELVI,
        "created_by_staff_id": fx.UTHARSIKA,
        "task_title": "Check the listing images",
        "task_description": "Work through the SKU list and record outcomes.",
        "deliverable": "A yes or no recorded against every SKU",
        "acceptance_criteria": "Every SKU in the list has an outcome",
        "priority_code": "P2",
        "due_at": "2026-11-16T17:00:00+05:30",
        "assigned_at": "2026-11-16T08:30:00+05:30",
    }
    d.update(over)
    return d


# ===========================================================================
# Configuration
# ===========================================================================

def test_the_shipped_configuration_approves_nobody(cfg):
    """The guard that stops this going live by accident."""
    assert tq.authorised_publishers(cfg) == []
    assert cfg.priority_approved is False
    assert cfg.escalation["send_enabled"] is False


def test_the_roster_is_the_five_pilot_members(cfg):
    assert sorted(cfg.roster) == sorted(
        [fx.UTHARSIKA, fx.ARUDCHELVI, fx.ABINAYA, fx.JATHISHA, fx.YATHUSHAN])


def test_no_identity_mapping_claims_to_be_confirmed(cfg):
    """B-07 is unresolved; the config must not pretend otherwise."""
    assert all(not m["mapping_confirmed"]
               for m in cfg.raw["roster"]["members"])


# ===========================================================================
# T01 - publisher authorisation
# ===========================================================================

def test_an_unapproved_named_publisher_is_refused(cfg):
    d = tq.resolve_publisher(cfg, fx.UTHARSIKA)
    assert not d.allowed
    assert "not approved" in d.reason


def test_a_name_match_candidate_never_authorises_publishing(cfg):
    """Satheesvaran 153 is a candidate for 'Sathees', nothing more."""
    d = tq.resolve_publisher(cfg, 153)
    assert not d.allowed
    assert "candidate" in d.reason
    assert "name match does not authorise" in d.reason


def test_a_stranger_is_refused(cfg):
    d = tq.resolve_publisher(cfg, 999)
    assert not d.allowed
    assert "not one of the three permitted publishers" in d.reason


def test_no_identity_at_all_is_refused(cfg):
    assert not tq.resolve_publisher(cfg, None).allowed


def test_an_approved_publisher_is_allowed(approved):
    d = tq.resolve_publisher(approved, fx.UTHARSIKA)
    assert d.allowed
    assert d.publisher.label == "Utharsika"


def test_a_refusal_produces_an_audit_event(cfg):
    d = tq.resolve_publisher(cfg, 999)
    ev = d.audit_event(actor_staff_id=999, at=NOW.isoformat())
    assert ev["event_type"] == "PUBLISH_DENIED"
    assert ev["actor_staff_id"] == 999


def test_publishing_as_an_unapproved_publisher_is_rejected(cfg):
    result, event = tq.publish_task(draft(), cfg, now=NOW)
    assert not result.ok
    assert "created_by_staff_id" in result.error_codes()
    assert event["event_type"] == "PUBLISH_REJECTED"


# ===========================================================================
# T02 and T03 - structured validation
# ===========================================================================

def test_a_complete_task_from_an_approved_publisher_is_accepted(approved):
    result = tq.validate_task(draft(), approved, now=NOW)
    assert result.ok, result.message()
    assert result.normalised["current_status"] == tq.ASSIGNED
    assert result.normalised["priority_rank"] == 2


def test_an_assignee_outside_the_team_is_rejected(approved):
    result = tq.validate_task(draft(assignee_staff_id=999), approved, now=NOW)
    assert not result.ok
    assert "assignee_staff_id" in result.error_codes()


@pytest.mark.parametrize("field", [
    "task_title", "task_description", "deliverable", "acceptance_criteria",
    "priority_code", "due_at", "assigned_at", "assignee_staff_id"])
def test_every_mandatory_field_is_mandatory(approved, field):
    result = tq.validate_task(draft(**{field: None}), approved, now=NOW)
    assert not result.ok
    assert field in result.error_codes()


def test_a_rejection_names_every_missing_field_at_once(approved):
    """The assigner gets the whole list, not the first failure."""
    result = tq.validate_task(
        draft(deliverable=None, acceptance_criteria=None, priority_code=None),
        approved, now=NOW)
    assert result.status == tq.REJECTED_AS_UNSTRUCTURED
    for f in ("deliverable", "acceptance_criteria", "priority_code"):
        assert f in result.error_codes()


def test_whitespace_does_not_pass_as_content(approved):
    result = tq.validate_task(draft(acceptance_criteria="   "), approved,
                              now=NOW)
    assert not result.ok
    assert "acceptance_criteria" in result.error_codes()


def test_a_token_description_is_not_actionable(approved):
    result = tq.validate_task(draft(deliverable="ok"), approved, now=NOW)
    assert not result.ok


def test_an_unknown_priority_code_is_rejected(approved):
    result = tq.validate_task(draft(priority_code="P9"), approved, now=NOW)
    assert not result.ok
    assert "priority_code" in result.error_codes()


def test_p0_without_a_justification_is_rejected(approved):
    result = tq.validate_task(draft(priority_code="P0"), approved, now=NOW)
    assert not result.ok
    assert "priority_justification" in result.error_codes()


def test_p0_with_a_justification_is_accepted(approved):
    result = tq.validate_task(
        draft(priority_code="P0",
              priority_justification="Blocking the Monday despatch run"),
        approved, now=NOW)
    assert result.ok, result.message()


def test_a_deadline_before_the_assignment_is_rejected(approved):
    result = tq.validate_task(
        draft(due_at="2026-11-16T07:00:00+05:30"), approved, now=NOW)
    assert not result.ok
    assert "due_at" in result.error_codes()


def test_an_unreadable_timestamp_is_rejected(approved):
    result = tq.validate_task(draft(due_at="next Tuesday"), approved, now=NOW)
    assert not result.ok


def test_a_duplicate_bp_reference_is_rejected(approved):
    result = tq.validate_task(
        draft(external_bp_ref="BP-9001"), approved, now=NOW,
        existing_refs={"BP-9001"})
    assert not result.ok
    assert "external_bp_ref" in result.error_codes()


def test_a_rejected_draft_produces_no_normalised_task(approved):
    result = tq.validate_task(draft(deliverable=None), approved, now=NOW)
    assert result.normalised == {}


# ===========================================================================
# T04 - priority ordering
# ===========================================================================

def test_priority_beats_deadline(cfg):
    late_p0 = fx.task(1, fx.ARUDCHELVI, priority="P0", due="23:00")
    early_p3 = fx.task(2, fx.ARUDCHELVI, priority="P3", due="09:00")
    assert [t["post_id"] for t in tq.order_queue([early_p3, late_p0], cfg)] \
        == [1, 2]


def test_within_a_priority_the_earlier_deadline_comes_first(cfg):
    a = fx.task(1, fx.ARUDCHELVI, priority="P2", due="16:00")
    b = fx.task(2, fx.ARUDCHELVI, priority="P2", due="12:00")
    assert [t["post_id"] for t in tq.order_queue([a, b], cfg)] == [2, 1]


def test_an_equal_deadline_breaks_on_assignment_time(cfg):
    a = fx.task(1, fx.ARUDCHELVI, due="16:00", assigned="10:00")
    b = fx.task(2, fx.ARUDCHELVI, due="16:00", assigned="08:00")
    assert [t["post_id"] for t in tq.order_queue([a, b], cfg)] == [2, 1]


def test_the_final_tie_break_is_the_task_id(cfg):
    a = fx.task(2, fx.ARUDCHELVI, due="16:00", assigned="08:00")
    b = fx.task(1, fx.ARUDCHELVI, due="16:00", assigned="08:00")
    assert [t["post_id"] for t in tq.order_queue([a, b], cfg)] == [1, 2]


def test_the_order_is_total_so_shuffling_cannot_change_it(cfg):
    tasks = fx.tasks()
    baseline = [t["post_id"] for t in tq.order_queue(tasks, cfg)]
    for seed in range(8):
        shuffled = tasks[:]
        random.Random(seed).shuffle(shuffled)
        assert [t["post_id"] for t in tq.order_queue(shuffled, cfg)] \
            == baseline


def test_an_unranked_task_sorts_after_every_ranked_one(cfg):
    ranked = fx.task(1, fx.ARUDCHELVI, priority="P3")
    unranked = fx.task(2, fx.ARUDCHELVI, priority=None, priority_rank=None)
    assert [t["post_id"] for t in tq.order_queue([unranked, ranked], cfg)] \
        == [1, 2]


def test_a_task_with_no_deadline_sorts_last_within_its_priority(cfg):
    dated = fx.task(1, fx.ARUDCHELVI, priority="P2", due="16:00")
    undated = fx.task(2, fx.ARUDCHELVI, priority="P2", due=None)
    assert [t["post_id"] for t in tq.order_queue([undated, dated], cfg)] \
        == [1, 2]


def test_queue_ranks_are_per_person_and_start_at_one(cfg):
    ranks = tq.assign_queue_ranks(fx.tasks(), cfg)
    for sid in cfg.roster:
        own = sorted(r["queue_rank"] for r in ranks
                     if r["assignee_staff_id"] == sid)
        if own:
            assert own == list(range(1, len(own) + 1))


def test_the_employee_sees_which_task_to_do_first(cfg):
    q = tq.queue_for_person(fx.tasks(), cfg, fx.JATHISHA)
    assert q[0]["priority_code"] == "P1"
    assert q[0]["external_bp_ref"] == "BP-9009"


def test_a_priority_change_needs_an_authorised_actor(cfg):
    task = fx.task(1, fx.ARUDCHELVI)
    with pytest.raises(tq.NotAuthorised):
        tq.change_priority(task, new_code="P0",
                           actor_staff_id=fx.UTHARSIKA,
                           reason="urgent", cfg=cfg, now=NOW)


def test_a_priority_change_needs_a_written_reason(approved):
    task = fx.task(1, fx.ARUDCHELVI)
    with pytest.raises(ValueError):
        tq.change_priority(task, new_code="P0",
                           actor_staff_id=fx.UTHARSIKA, reason="  ",
                           cfg=approved, now=NOW)


def test_a_priority_change_is_audited_and_bumps_the_version(approved):
    task = fx.task(1, fx.ARUDCHELVI, priority="P2")
    updated, event = tq.change_priority(
        task, new_code="P0", actor_staff_id=fx.UTHARSIKA,
        reason="Blocking the despatch run", cfg=approved, now=NOW)
    assert updated["priority_code"] == "P0"
    assert updated["version"] == task["version"] + 1
    assert event["event_type"] == "PRIORITY_CHANGED"
    assert event["previous_status"] == "P2"
    assert event["note"] == "Blocking the despatch run"


# ===========================================================================
# Status transitions (T07, T08, T09, T15)
# ===========================================================================

def task_at(status, staff_id=fx.ARUDCHELVI, version=1):
    return fx.task(9001, staff_id, status=status, version=version)


def upd(**over):
    d = {"task_ref": "BP-9001", "staff_id": fx.ARUDCHELVI,
         "new_status": tq.IN_PROGRESS, "note": "", "evidence_url": "",
         "occurred_at": NOW.isoformat()}
    d.update(over)
    return tq.StatusUpdate(**d)


def test_an_employee_may_update_their_own_task(cfg):
    updated, event = tq.apply_status_update(
        task_at(tq.ASSIGNED), upd(), cfg, now=NOW)
    assert updated["current_status"] == tq.IN_PROGRESS
    assert event["event_type"] == "STATUS_UPDATED"
    assert event["previous_status"] == tq.ASSIGNED


def test_an_employee_may_not_update_somebody_elses_task(cfg):
    with pytest.raises(tq.NotAuthorised):
        tq.apply_status_update(
            task_at(tq.ASSIGNED, staff_id=fx.JATHISHA), upd(), cfg, now=NOW)


@pytest.mark.parametrize("status", [tq.PARTIAL, tq.BLOCKED, tq.NOT_DONE])
def test_partial_blocked_and_not_done_require_an_explanation(cfg, status):
    with pytest.raises(tq.TransitionError):
        tq.apply_status_update(
            task_at(tq.IN_PROGRESS), upd(new_status=status, note=""), cfg,
            now=NOW)


@pytest.mark.parametrize("status", [tq.PARTIAL, tq.BLOCKED, tq.NOT_DONE])
def test_they_are_accepted_with_one(cfg, status):
    updated, _ = tq.apply_status_update(
        task_at(tq.IN_PROGRESS),
        upd(new_status=status, note="Waiting on the supplier."), cfg, now=NOW)
    assert updated["current_status"] == status


def test_a_done_claim_cannot_be_self_verified(cfg):
    """T08: the assignee may never certify their own work."""
    with pytest.raises(tq.NotAuthorised):
        tq.apply_status_update(
            task_at(tq.DONE_CLAIMED),
            upd(new_status=tq.VERIFIED_COMPLETED, actor_is_verifier=True),
            cfg, now=NOW)


def test_verification_needs_a_verifier_role(cfg):
    with pytest.raises(tq.NotAuthorised):
        tq.apply_status_update(
            task_at(tq.DONE_CLAIMED),
            upd(new_status=tq.VERIFIED_COMPLETED, staff_id=999,
                actor_is_verifier=False), cfg, now=NOW)


def test_a_different_authorised_verifier_may_verify(cfg):
    updated, event = tq.apply_status_update(
        task_at(tq.DONE_CLAIMED),
        upd(new_status=tq.VERIFIED_COMPLETED, staff_id=fx.UTHARSIKA,
            actor_is_verifier=True), cfg, now=NOW)
    assert updated["current_status"] == tq.VERIFIED_COMPLETED
    assert event["actor_role"] == "VERIFIER"


def test_there_is_no_direct_path_from_assigned_to_verified(cfg):
    with pytest.raises(tq.TransitionError):
        tq.apply_status_update(
            task_at(tq.ASSIGNED),
            upd(new_status=tq.VERIFIED_COMPLETED, staff_id=fx.UTHARSIKA,
                actor_is_verifier=True), cfg, now=NOW)


def test_a_closed_task_accepts_nothing_further(cfg):
    for closed in (tq.CANCELLED, tq.SYSTEM_CLOSED):
        assert tq.allowed_transitions(closed) == frozenset()
        with pytest.raises(tq.TransitionError):
            tq.apply_status_update(
                task_at(closed), upd(new_status=tq.IN_PROGRESS), cfg,
                now=NOW)


def test_an_unknown_status_is_refused(cfg):
    with pytest.raises(tq.TransitionError):
        tq.apply_status_update(
            task_at(tq.ASSIGNED), upd(new_status="FINISHED"), cfg, now=NOW)


def test_only_verified_completion_is_credited():
    """T09: a system closure is never the employee's achievement."""
    assert tq.is_credited(tq.VERIFIED_COMPLETED)
    for status in (tq.DONE_CLAIMED, tq.SYSTEM_CLOSED, tq.CANCELLED,
                   tq.PARTIAL, tq.NOT_DONE, tq.REVIEW_REQUIRED):
        assert not tq.is_credited(status)


def test_every_status_the_machine_knows_has_a_transition_rule():
    """Structural: adding a status without wiring it must fail here."""
    assert tq.ALL_STATUSES == frozenset(tq._TRANSITIONS)
    for status, targets in tq._TRANSITIONS.items():
        assert targets <= tq.ALL_STATUSES, status


def test_no_transition_leads_to_a_status_outside_the_machine():
    reachable = set().union(*tq._TRANSITIONS.values())
    assert reachable <= tq.ALL_STATUSES


# --- T15 concurrency ------------------------------------------------------

def test_a_stale_version_is_refused(cfg):
    task = task_at(tq.ASSIGNED, version=3)
    with pytest.raises(tq.TransitionError) as e:
        tq.apply_status_update(task, upd(expected_version=2), cfg, now=NOW)
    assert "version conflict" in str(e.value)


def test_a_matching_version_is_accepted_and_incremented(cfg):
    task = task_at(tq.ASSIGNED, version=3)
    updated, _ = tq.apply_status_update(
        task, upd(expected_version=3), cfg, now=NOW)
    assert updated["version"] == 4


def test_the_second_of_two_concurrent_writers_loses(cfg):
    """Both read version 1; the first wins, the second must re-read."""
    task = task_at(tq.ASSIGNED, version=1)
    first, _ = tq.apply_status_update(
        task, upd(expected_version=1), cfg, now=NOW)
    with pytest.raises(tq.TransitionError):
        tq.apply_status_update(
            first, upd(new_status=tq.BLOCKED, note="blocked",
                       expected_version=1), cfg, now=NOW)


def test_an_update_without_an_expected_version_does_not_check_it(cfg):
    task = task_at(tq.ASSIGNED, version=5)
    updated, _ = tq.apply_status_update(task, upd(), cfg, now=NOW)
    assert updated["version"] == 6


# ===========================================================================
# Reading legacy data without rewriting it
# ===========================================================================

@pytest.mark.parametrize("claim,expected", [
    ("DONE", tq.DONE_CLAIMED),
    ("IN_PROGRESS", tq.IN_PROGRESS),
    ("BLOCKED", tq.BLOCKED),
    ("ACKNOWLEDGED", tq.ACKNOWLEDGED),
    ("ON_HOLD", tq.BLOCKED),
    ("NO_CLAIM", tq.ASSIGNED),
    ("UNPARSEABLE", tq.ASSIGNED),
    (None, tq.ASSIGNED),
])
def test_a_legacy_claim_reads_as_a_new_status(claim, expected):
    assert tq.status_from_legacy_claim(claim) == expected


def test_a_legacy_done_claim_never_reads_as_verified():
    """The whole point: reading must not promote a claim."""
    assert tq.status_from_legacy_claim("DONE") != tq.VERIFIED_COMPLETED


def test_a_system_closure_wins_over_any_claim():
    assert tq.status_from_legacy_claim(
        "DONE", system_closed=True) == tq.SYSTEM_CLOSED


def test_structure_errors_name_the_missing_fields(cfg):
    task = fx.task(1, fx.ARUDCHELVI, deliverable="", acceptance="")
    missing = tq.structure_errors(task, cfg)
    assert "deliverable" in missing and "acceptance criteria" in missing


def test_a_complete_task_has_no_structure_errors(cfg):
    assert tq.structure_errors(fx.task(1, fx.ARUDCHELVI), cfg) == []


# ===========================================================================
# The standing publisher approval overlay
# ===========================================================================
#
# Publishing one task used to mean editing the tracked config, running the
# publisher, and editing it back. That withdrawal was the per-task friction,
# and it was never a requirement - the shipped file must approve nobody, but
# the operator's own PC may carry a standing approval. These tests pin down
# what the overlay may and may not do, because it is the one thing in this
# project that can turn publishing on.

def _overlay(tmp_path, payload):
    import json as _json
    f = tmp_path / "team18_publishers.json"
    f.write_text(_json.dumps(payload), encoding="utf-8")
    return f


def test_a_standing_approval_authorises_without_touching_the_shipped_file(
        tmp_path):
    """The whole point: no edit-publish-revert cycle, and nothing committed."""
    f = _overlay(tmp_path, {"publishers": [
        {"label": "Utharsika", "approved_by": "Account owner",
         "approved_at": "2026-11-19"}]})
    cfg = tq.load_pilot_config(overlay=f)
    pubs = tq.authorised_publishers(cfg)
    assert [p.label for p in pubs] == ["Utharsika"]
    assert tq.resolve_publisher(cfg, fx.UTHARSIKA).allowed is True

    # ... and the file on disk still approves nobody.
    shipped = tq.load_pilot_config(use_overlay=False)
    assert tq.authorised_publishers(shipped) == []


def test_the_overlay_cannot_invent_an_identity(tmp_path):
    """This is the actual content of B-07, and it must stay impossible.

    'MD' has no staff record at all and 'Sathees' is a name-near candidate
    only. An overlay that could approve either would be the fabrication the
    whole configuration exists to prevent. `Publisher.authorised` demands a
    staff_id, and the overlay is never allowed to supply one.
    """
    f = _overlay(tmp_path, {"publishers": [
        {"label": "MD", "approved_by": "someone", "approved_at": "2026-11-19",
         "staff_id": 999},
        {"label": "Sathees", "approved_by": "someone",
         "approved_at": "2026-11-19", "staff_id": 153},
    ]})
    cfg = tq.load_pilot_config(overlay=f)
    assert tq.authorised_publishers(cfg) == []
    for p in cfg.publishers:
        if p.label == "MD":
            assert p.staff_id is None
        if p.label == "Sathees":
            assert p.staff_id is None
            assert p.candidate_staff_id == 153


def test_the_overlay_cannot_promote_a_candidate(tmp_path):
    """A candidate staff id never authorises, approved or not."""
    f = _overlay(tmp_path, {"publishers": [
        {"label": "Sathees", "approved_by": "x", "approved_at": "2026-11-19"}]})
    cfg = tq.load_pilot_config(overlay=f)
    d = tq.resolve_publisher(cfg, 153)
    assert d.allowed is False
    assert "candidate" in d.reason


def test_the_overlay_cannot_add_a_publisher_the_config_does_not_name(tmp_path):
    """Only Sathees, Utharsika and MD may publish (requirements section 3)."""
    f = _overlay(tmp_path, {"publishers": [
        {"label": "Someone Else", "approved_by": "x",
         "approved_at": "2026-11-19"}]})
    cfg = tq.load_pilot_config(overlay=f)
    assert [p.label for p in cfg.publishers] == ["Utharsika", "Sathees", "MD"]
    assert tq.authorised_publishers(cfg) == []


def test_half_an_approval_is_no_approval(tmp_path):
    """approved_by without approved_at records nothing usable."""
    for payload in ({"label": "Utharsika", "approved_by": "x"},
                    {"label": "Utharsika", "approved_at": "2026-11-19"},
                    {"label": "Utharsika", "approved_by": "",
                     "approved_at": "2026-11-19"}):
        f = _overlay(tmp_path, {"publishers": [payload]})
        cfg = tq.load_pilot_config(overlay=f)
        assert tq.authorised_publishers(cfg) == [], payload


def test_a_missing_or_corrupt_overlay_falls_back_to_approving_nobody(tmp_path):
    """The safe direction. An unreadable file must never mean 'go ahead'."""
    absent = tmp_path / "nope.json"
    assert tq.authorised_publishers(tq.load_pilot_config(overlay=absent)) == []

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert tq.authorised_publishers(tq.load_pilot_config(overlay=broken)) == []

    empty = tmp_path / "empty.json"
    empty.write_text("{}", encoding="utf-8")
    assert tq.authorised_publishers(tq.load_pilot_config(overlay=empty)) == []


#: The real default, captured at import time. conftest redirects
#: `tq.PUBLISHER_OVERLAY` to a temp path once the session starts, so the
#: attribute itself cannot answer "where does this live in production?".
#: Module import happens at collection, before that fixture runs.
REAL_OVERLAY_DEFAULT = tq.PUBLISHER_OVERLAY


def test_the_overlay_does_not_live_in_the_repository():
    """If it ever did, cloning this repo would hand out publishing rights."""
    assert ".eod_secrets" in str(REAL_OVERLAY_DEFAULT)
    repo = Path(tq.__file__).resolve().parents[2]
    assert repo not in REAL_OVERLAY_DEFAULT.resolve().parents


def test_the_overlay_leaves_the_identity_blocker_visible(tmp_path):
    """An approval is not a confirmation, and the record must keep saying so.

    B-07 is not checked by `authorised` - it never was, which is why the
    earlier one-off publishes worked. That makes it all the more important
    that approving a publisher does not quietly erase the note saying their
    identity mapping is unconfirmed.
    """
    f = _overlay(tmp_path, {"publishers": [
        {"label": "Utharsika", "approved_by": "Account owner",
         "approved_at": "2026-11-19"}]})
    cfg = tq.load_pilot_config(overlay=f)
    u = next(p for p in cfg.publishers if p.label == "Utharsika")
    assert u.authorised is True
    assert u.blocker and "B-07" in u.blocker
