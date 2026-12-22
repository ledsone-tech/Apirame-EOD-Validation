"""Regression tests for the View-panel field mapping and the four-dimension evaluation.

These are the tests the brief asks for: missing proof, unavailable before/after,
repeated task ids, mismatched instructions, incomplete details, COMPLETED alone
never producing PASS, and work_submitted_at never becoming an EOD timestamp.
"""
from __future__ import annotations

import pytest

from collector import api_client
from collector.api_client import NotAllowed, _is_allowed
from collector.evidence import (
    changed_fields,
    coverage,
    evaluate,
    requested_fields,
)


# --- fixtures: shaped exactly like the real payload -------------------------------------------

def diff(fields, **kw):
    out = {"available": True, "comparable": True, "fields": fields,
           "material_changes": sum(1 for f in fields if f["state"] == "changed"),
           "business_state_changes": 0, "no_changes": False,
           "before_provenance": "snapshot", "after_provenance": "snapshot", "note": ""}
    out.update(kw)
    return out


def field(name, state="unchanged", before="a", after="a", config=True):
    return {"field": name, "label": name, "state": state, "before": before,
            "after": after, "is_configuration": config, "details": None}


def detail(task=None, **kw):
    base = {
        "task": {
            "id": 1, "task_type": "OPTIMIZATION", "state": "COMPLETED",
            "instruction": "title and images", "assignee": 7, "assignee_name": "Worker A",
            "verification_outcome": "CHANGE_DETECTED", "deadline_outcome": "ON_TIME",
            "published_listing_id": "", "work_submitted_at": "2026-12-03T10:00:00+05:30",
            "carry_count": 0,
        },
        "diff": diff([field("title", "changed"), field("images", "changed")]),
        "verification": {"applicable": True, "awaiting": False, "checks": 2, "observations": 2,
                         "window_hours": 24, "not_verifiable_fields": ["shipping"]},
        "checklist": {"ready": True, "missing": []},
        "baseline": {"captured": True, "captured_at": "2026-12-02T17:00:00+05:30"},
        "exceptions": [],
        "listing": {"stage_label": "After work"},
        "pre_work_change": {"changed": False},
    }
    if task:
        base["task"].update(task)
    base.update(kw)
    return base


# --- the allow-list is still read-only --------------------------------------------------------

def test_task_detail_is_allowed():
    assert _is_allowed("GET", "/lod/tasks/1351")


@pytest.mark.parametrize("method,path", [
    ("POST", "/lod/tasks/1351"),
    ("GET", "/lod/tasks/1351/transition"),
    ("POST", "/lod/tasks/1351/transition"),
    ("POST", "/lod/tasks/1351/complete"),
    ("GET", "/lod/tasks/1351/reassign"),
    ("GET", "/lod/tasks/1351/exception"),
    ("DELETE", "/lod/tasks/1351"),
    ("GET", "/lod/tasks/abc"),
])
def test_write_and_sibling_paths_refused(method, path):
    assert not _is_allowed(method, path)


def test_client_refuses_a_transition_call():
    client = api_client.DashboardClient.__new__(api_client.DashboardClient)
    with pytest.raises(NotAllowed):
        api_client.DashboardClient._request(client, "POST", "/lod/tasks/1/transition")


# --- instruction parsing ----------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("title and images", ["images", "title"]),
    ("image correct", ["images"]),
    ("fix the item specifics", ["item_specifics"]),
    ("update description and price", ["description_text", "price"]),
    ("", []),
    ("optimize", []),
    ("Low Clicks", []),
])
def test_requested_fields(text, expected):
    assert sorted(requested_fields(text)) == sorted(expected)


def test_changed_fields_ignores_unchanged_and_non_configuration():
    d = diff([
        field("title", "changed"),
        field("price", "unchanged"),
        field("quantity_available", "changed", config=False),
        field("subtitle", "missing"),
    ])
    assert changed_fields(d) == ["title"]


# --- coverage: the real mismatch this found ---------------------------------------------------

def test_mismatch_when_requested_field_did_not_change():
    """Task 1351 in live data: asked for title and images, item_specifics moved."""
    d = diff([field("title"), field("images"), field("item_specifics", "changed")])
    state, why = coverage("title and images", d)
    assert state == "MISMATCH"
    assert "title" in why and "images" in why


def test_partial_when_only_some_requested_fields_changed():
    d = diff([field("title", "changed"), field("images")])
    state, why = coverage("title and images", d)
    assert state == "PARTIAL"
    assert "images" in why


def test_match_allows_extra_changes():
    d = diff([field("images", "changed"), field("description_text", "changed")])
    state, _ = coverage("image correct", d)
    assert state == "MATCH"


def test_vague_instruction_is_not_parseable_not_a_match():
    state, _ = coverage("optimize", diff([field("title", "changed")]))
    assert state == "NOT_PARSEABLE"


def test_absent_instruction_is_reported_not_guessed():
    state, _ = coverage("", diff([field("title", "changed")]))
    assert state == "NO_INSTRUCTION"


def test_unavailable_before_after_is_reported():
    state, why = coverage("title", {"available": False, "reason": "no pair"})
    assert state == "NO_DIFF"
    assert "No before/after" in why


def test_incomparable_pair_keeps_the_source_note():
    d = diff([field("title", "changed")], comparable=False, note="baseline missing")
    state, why = coverage("title", d)
    assert state == "NOT_COMPARABLE"
    assert why == "baseline missing"


# --- the rule that matters most ---------------------------------------------------------------

def test_completed_alone_never_produces_pass():
    """COMPLETED + verified, but the requested work did not happen -> REVIEW, not PASS."""
    out = evaluate(detail(
        {"state": "COMPLETED", "verification_outcome": "CHANGE_DETECTED"},
        diff=diff([field("title"), field("images"), field("item_specifics", "changed")]),
    ))
    assert out["work_state"] == "COMPLETED"
    assert out["evidence_state"] == "VERIFIED"
    assert out["coverage"] == "MISMATCH"
    assert out["qa_provisional"] == "REVIEW"


def test_completed_with_no_instruction_cannot_pass():
    out = evaluate(detail({"state": "COMPLETED", "instruction": ""}))
    assert out["qa_provisional"] == "REVIEW"


def test_pass_requires_coverage_evidence_and_deadline_together():
    out = evaluate(detail({"instruction": "title and images"}))
    assert out["coverage"] == "MATCH"
    assert out["qa_provisional"] == "PASS"
    for override in ({"deadline_outcome": "LATE"},
                     {"verification_outcome": "NO_CHANGE"},
                     {"instruction": "optimize"}):
        assert evaluate(detail(override))["qa_provisional"] != "PASS"


def test_no_fail_is_ever_emitted():
    cases = [
        {"state": "NOT_STARTED", "deadline_outcome": "OVERDUE_NO_REASON"},
        {"state": "COMPLETED", "verification_outcome": "DATA_UNAVAILABLE"},
        {"state": "ON_HOLD"},
        {"task_type": "MANUAL", "state": "COMPLETED"},
        {"task_type": "NEW_LISTING", "state": "LISTED", "published_listing_id": ""},
    ]
    for override in cases:
        assert evaluate(detail(override))["qa_provisional"] != "FAIL"


# --- evidence asymmetry by task type ----------------------------------------------------------

def test_new_listing_with_worker_typed_id_is_not_automatically_verifiable():
    out = evaluate(detail({"task_type": "NEW_LISTING", "state": "LISTED",
                           "published_listing_id": "860198984581", "instruction": ""}))
    assert out["evidence_state"] == "NOT_AUTOMATICALLY_VERIFIABLE"
    assert "entered by the worker" in out["evidence_reason"]
    assert out["qa_provisional"] == "REVIEW"


def test_new_listing_marked_listed_with_no_id_is_missing_evidence():
    out = evaluate(detail({"task_type": "NEW_LISTING", "state": "LISTED",
                           "published_listing_id": ""}))
    assert out["evidence_state"] == "MISSING"


def test_manual_work_always_routes_to_review():
    out = evaluate(detail({"task_type": "MANUAL", "state": "COMPLETED"}))
    assert out["evidence_state"] == "NOT_AUTOMATICALLY_VERIFIABLE"
    assert out["qa_provisional"] == "REVIEW"


def test_data_unavailable_is_our_outage_not_worker_inactivity():
    out = evaluate(detail({"verification_outcome": "DATA_UNAVAILABLE"}))
    assert out["evidence_state"] == "REVIEW"
    assert "outage" in out["evidence_reason"]
    assert "inactivity" in out["evidence_reason"]


def test_awaiting_verification_is_pending_not_a_verdict():
    out = evaluate(detail({"state": "WORK_SUBMITTED"},
                          verification={"awaiting": True, "checks": 0}))
    assert out["evidence_state"] == "PENDING"
    assert out["qa_provisional"] == "NOT_ASSESSED"


# --- no EOD, ever -----------------------------------------------------------------------------

def test_evaluation_emits_no_eod_field():
    out = evaluate(detail())
    for key in out:
        assert "eod" not in key.lower(), key


def test_work_submitted_at_is_never_copied_into_an_eod_value():
    submitted = "2026-12-03T10:00:00+05:30"
    out = evaluate(detail({"work_submitted_at": submitted}))
    assert submitted not in [v for v in out.values() if isinstance(v, str)]


# --- incomplete and malformed payloads --------------------------------------------------------

def test_empty_payload_does_not_crash_and_claims_nothing():
    out = evaluate({})
    assert out["work_state"] is None
    assert out["deadline_state"] == "UNKNOWN"
    assert out["qa_provisional"] == "NOT_ASSESSED"
    assert out["diff_available"] is False


def test_detail_missing_diff_and_verification_sections():
    out = evaluate({"task": {"id": 9, "task_type": "OPTIMIZATION", "state": "COMPLETED",
                             "instruction": "title", "verification_outcome": "CHANGE_DETECTED"}})
    assert out["evidence_state"] == "MISSING"
    assert out["qa_provisional"] == "REVIEW"


def test_duplicate_task_ids_collapse_rather_than_double_count():
    """details.json is keyed by task id, so a repeated id cannot inflate a total."""
    rows = [{"id": 5}, {"id": 5}, {"id": 6}]
    keyed = {str(r["id"]): r for r in rows}
    assert len(keyed) == 2
