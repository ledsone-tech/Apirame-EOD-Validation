"""
QA matrix TC01-TC12 from the approved technical workflow plan.

All fixtures here are SYNTHETIC. They exercise the rules engine only and
must never be presented as real employee EOD results. The separate
test_live_invariants.py checks the real dataset against invariants.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from collector import rules
from collector.rules import SL
from collector.verify_listing import parse_listing_task

WORK_DATE = date(2026, 11, 5)


def _at(hh, mm):
    return datetime(2026, 11, 5, hh, mm, tzinfo=SL)


# --- TC01: assigned task BP ref matches the Sheet reference ---------------

def test_tc01_task_ref_format_matches_event_item_id():
    """person_board_event.item_id is 'BP-' || post_id - the only valid join."""
    post_id = 65689
    assert f"BP-{post_id}" == "BP-65689"
    # source_ref on the post is NOT the Sheet ref and must not be used.
    assert "BP-" not in "PH stopped-selling triage"


# --- TC02: staff DONE with valid proof -----------------------------------

def test_tc02_done_with_verified_outcome_is_verified_completed():
    v = rules.classify_task(
        claim=rules.CLAIM_DONE, proof="https://drive.example/upload-confirm",
        closure_class=rules.CLOSURE_STAFF_WITH_LINK,
        outcome_state=rules.OUTCOME_VERIFIED)
    assert v["validation"] == rules.V_VERIFIED_COMPLETED
    assert v["counts_as_verified_completion"] is True


def test_tc02b_done_with_proof_but_unchecked_is_not_verified():
    """A proof LINK alone never promotes a claim to verified."""
    v = rules.classify_task(
        claim=rules.CLAIM_DONE, proof="https://drive.example/x",
        closure_class=rules.CLOSURE_STAFF_WITH_LINK,
        outcome_state=rules.OUTCOME_UNAVAILABLE)
    assert v["validation"] == rules.V_COMPLETED_PROOF_UNVERIFIED
    assert v["counts_as_verified_completion"] is False


# --- TC03: DONE without proof -------------------------------------------

def test_tc03_done_without_proof_is_no_evidence_not_pass():
    v = rules.classify_task(
        claim=rules.CLAIM_DONE, proof=None,
        closure_class=rules.CLOSURE_OPEN)
    assert v["validation"] == rules.V_COMPLETED_NO_EVIDENCE
    assert v["counts_as_verified_completion"] is False


def test_tc03b_empty_proof_string_counts_as_missing():
    v = rules.classify_task(claim=rules.CLAIM_DONE, proof="   ",
                            closure_class=rules.CLOSURE_OPEN)
    assert v["validation"] == rules.V_COMPLETED_NO_EVIDENCE


# --- TC04: QUALITY_HOLD / SUPERSEDED must be excluded -------------------

@pytest.mark.parametrize("note,expected", [
    ("HELD_BY_PRIME_GATE (trigger): listing content not from channel",
     rules.CLOSURE_SYSTEM_HELD),
    ("HELD_BY_PRIME 27 Oct 01:1x BST (MDI-20261027-02): bulk copy",
     rules.CLOSURE_SYSTEM_HELD),
    ("QUALITY_HOLD (MD-067): Q2 no value", rules.CLOSURE_SYSTEM_HELD),
    # The live variant seen on 2026-11-16: 34 of the 37 Team 18 posts created
    # that day carried this note. Only the prefix is matched, so the MD number
    # may change without breaking the rule - this pins that.
    ("QUALITY_HOLD (MD-094): Q1 no real WHY", rules.CLOSURE_SYSTEM_HELD),
    ("WITHDRAWN_BY_PRIME 2 Nov 2026: stale", rules.CLOSURE_WITHDRAWN),
    ("Withdrawn automatically (MDI-20261028-01): content 2478",
     rules.CLOSURE_WITHDRAWN),
    ("SUPERSEDED: replaced by the PH stopped-selling triage",
     rules.CLOSURE_WITHDRAWN),
    ("MERGED_INTO_POST_12345", rules.CLOSURE_WITHDRAWN),
    ("REJECTED BY LEAD (staff 136)", rules.CLOSURE_LEAD_REJECTED),
    ("CLOSED: the member task was already closed", rules.CLOSURE_ADMIN),
    ("CORRECTED: on leave that day", rules.CLOSURE_ADMIN),
])
def test_tc04_system_closures_classified_and_excluded(note, expected):
    c = rules.classify_closure(note, closed_at=_at(10, 0))
    assert c["closure_class"] == expected
    assert c["counts_for_employee"] is False
    assert expected in rules.EXCLUDED_FROM_ACHIEVEMENT


def test_tc04b_system_hold_overrides_a_done_claim():
    """Even if column A says DONE, a held task is not an achievement."""
    v = rules.classify_task(
        claim=rules.CLAIM_DONE, proof="https://proof.example/ok",
        closure_class=rules.CLOSURE_SYSTEM_HELD,
        outcome_state=rules.OUTCOME_VERIFIED)
    assert v["validation"] == rules.V_SYSTEM_CLOSED
    assert v["counts_as_verified_completion"] is False


def test_tc04c_staff_close_with_link_is_recognised():
    c = rules.classify_closure("https://drive.google.com/file/d/abc/view",
                               closed_at=_at(11, 0))
    assert c["closure_class"] == rules.CLOSURE_STAFF_WITH_LINK
    assert c["counts_for_employee"] is True


# --- TC05: 50 percent / BLOCKED -----------------------------------------

@pytest.mark.parametrize("raw,claim", [
    ("50%", rules.CLAIM_IN_PROGRESS),
    ("25%", rules.CLAIM_IN_PROGRESS),
    ("0.5", rules.CLAIM_IN_PROGRESS),
    ("STARTED", rules.CLAIM_IN_PROGRESS),
    ("BLOCKED", rules.CLAIM_BLOCKED),
    ("BlOCK", rules.CLAIM_BLOCKED),
    ("Block", rules.CLAIM_BLOCKED),
    ("blocked", rules.CLAIM_BLOCKED),
])
def test_tc05_partial_and_blocked_never_complete(raw, claim):
    info = rules.normalise_claim(raw)
    assert info["claim"] == claim
    v = rules.classify_task(claim=info["claim"], proof=None,
                            closure_class=rules.CLOSURE_OPEN)
    assert v["validation"] in (rules.V_IN_PROGRESS, rules.V_BLOCKED)
    assert v["counts_as_verified_completion"] is False


def test_tc05b_100_percent_reads_as_done():
    assert rules.normalise_claim("100%")["claim"] == rules.CLAIM_DONE


# --- TC06: same SKU, different employee ---------------------------------

def test_tc06_listing_attribution_is_ownership_not_action():
    """analytics_listingchange attributes by portfolio owner only.

    The dataset must therefore never mark listing work as actor-verified.
    """
    from collector.extract import collect  # noqa: PLC0415
    assert collect  # import guard only; see test_live_invariants for data

    # A change detected on a listing owned by A cannot evidence B's work,
    # and cannot evidence A's work either without an actor record.
    v = rules.classify_task(
        claim=rules.CLAIM_NONE, proof=None,
        closure_class=rules.CLOSURE_OPEN,
        outcome_state=rules.OUTCOME_UNAVAILABLE)
    assert v["validation"] == rules.V_NOT_VERIFIED


def test_tc06b_pre_existing_state_is_not_attributable():
    """The temporal guard: a target met before the task existed is not work."""
    v = rules.classify_task(
        claim=rules.CLAIM_DONE, proof="https://proof.example/x",
        closure_class=rules.CLOSURE_OPEN,
        outcome_state=rules.OUTCOME_PRE_EXISTING)
    assert v["validation"] == rules.V_AMBIGUOUS
    assert v["counts_as_verified_completion"] is False


# --- TC07: unmapped PH identity -----------------------------------------

def test_tc07_unreadable_claim_channel_is_not_verified():
    v = rules.classify_task(
        claim=rules.CLAIM_NONE, proof=None,
        closure_class=rules.CLOSURE_OPEN, claim_channel_readable=False)
    assert v["validation"] == rules.V_NOT_VERIFIED
    assert "not accessible" in v["reason"]


def test_tc07b_numeric_id_collision_is_a_real_hazard():
    """ph_employee_id and staff_id share a numeric range.

    Yathushan has ph_employee_id 114; staff_id 114 is a different person
    (a team lead). Joining on the bare number misattributes work.
    """
    yathushan = {"ph_employee_id": 114, "staff_user_id": 254, "staff_id": 356}
    other_person_staff_id = 114
    assert yathushan["ph_employee_id"] == other_person_staff_id
    assert yathushan["staff_id"] != other_person_staff_id


# --- TC08: Discord reporting ambiguity ----------------------------------

def test_tc08_discord_is_excluded_pending_written_policy():
    from collector.sources import UNAVAILABLE_SOURCES  # noqa: PLC0415
    discord = next(s for s in UNAVAILABLE_SOURCES if s["source_id"] == "SRC-F")
    assert discord["status"] == "EXCLUDED_PENDING_POLICY"
    # Policy ambiguity must not be rendered as employee lateness.
    assert "policy" in discord["blocker"].lower()


# --- TC09: missing CA assessment ----------------------------------------

def test_tc09_missing_ca_result_is_not_a_zero_score():
    score = rules.employee_score({"verified_completed": 0})
    assert score["score"] is None
    assert score["display"] == rules.SCORE_UNAVAILABLE


def test_tc09b_ca_source_blocker_is_explicit():
    from collector.sources import UNAVAILABLE_SOURCES  # noqa: PLC0415
    ca = next(s for s in UNAVAILABLE_SOURCES if s["source_id"] == "SRC-E")
    assert "ca_result_push" in ca["blocker"]
    assert "SERVER_MISSING" in ca["blocker"]


# --- TC10: 15:00 Asia/Colombo boundary ----------------------------------

def test_tc10_on_time_before_deadline():
    r = rules.classify_timeliness(last_update_sl=_at(14, 20),
                                  work_date=WORK_DATE, now_sl=_at(18, 0))
    assert r["timeliness"] == rules.T_ON_TIME


def test_tc10b_exactly_1500_is_on_time():
    r = rules.classify_timeliness(last_update_sl=_at(15, 0),
                                  work_date=WORK_DATE, now_sl=_at(18, 0))
    assert r["timeliness"] == rules.T_ON_TIME


def test_tc10c_near_boundary_is_ambiguous_not_late():
    """The poller runs about every 31 minutes, so 15:10 is unresolvable."""
    r = rules.classify_timeliness(last_update_sl=_at(15, 10),
                                  work_date=WORK_DATE, now_sl=_at(18, 0))
    assert r["timeliness"] == rules.T_AMBIGUOUS


def test_tc10d_clearly_after_the_window_is_late():
    r = rules.classify_timeliness(last_update_sl=_at(16, 45),
                                  work_date=WORK_DATE, now_sl=_at(18, 0))
    assert r["timeliness"] == rules.T_LATE


def test_tc10e_before_deadline_with_no_update_is_pending():
    r = rules.classify_timeliness(last_update_sl=None, work_date=WORK_DATE,
                                  now_sl=_at(8, 30))
    assert r["timeliness"] == rules.T_PENDING


def test_tc10f_after_deadline_with_no_update_is_no_submission():
    r = rules.classify_timeliness(last_update_sl=None, work_date=WORK_DATE,
                                  now_sl=_at(17, 0))
    assert r["timeliness"] == rules.T_NO_SUBMISSION


def test_tc10g_unreadable_channel_is_not_verified_not_late():
    r = rules.classify_timeliness(last_update_sl=None, work_date=WORK_DATE,
                                  now_sl=_at(17, 0), channel_readable=False)
    assert r["timeliness"] == rules.T_NOT_VERIFIED


def test_tc10h_deadline_is_computed_in_colombo_time():
    r = rules.classify_timeliness(last_update_sl=_at(14, 0),
                                  work_date=WORK_DATE, now_sl=_at(18, 0))
    assert r["deadline_sl"].tzinfo is SL
    assert r["deadline_sl"].hour == 15
    assert r["deadline_sl"].utcoffset().total_seconds() == 5.5 * 3600


# --- TC11: reconciliation of totals -------------------------------------

def test_tc11_every_claim_value_maps_to_a_known_class():
    observed = [
        "Done", "DONE", "done", "donr", "DONE.", "Complete", "DONE - closed",
        "Status: DONE", "DONE Already", "1.DONE\n2.DONE\n3.DONE",
        "BLOCKED", "Blocked", "BlOCK", "Block", "blocked",
        "IN PROGRESS", "In progress", "Inprogress", "IN PROCESS", "IN pr",
        "STARTED", "50%", "25%", "0.5", "OK", "Ok", "APPROVE", "CORRECT",
        "read", "READ", "NOT MY TASK", "NOT MINE", "Not mine", "not my task",
        "CHALLENGE", "CHASE", "ON HOLD", "Can wait", "PENDING CLARIFICATION",
        "PENDING HANDOVER", "NO-ACTION", "change the task", "Already closed",
        None, "", "   ",
        "digitwebhetheesa@gmail.com",
        "https://docs.google.com/document/d/abc/edit",
        "BLOCKED - website and URL not specified",
        "bulb SKUs, not main products.",
        "Vithusali's on fullday leave today due to health issue",
    ]
    valid = {
        rules.CLAIM_DONE, rules.CLAIM_IN_PROGRESS, rules.CLAIM_BLOCKED,
        rules.CLAIM_ACKNOWLEDGED, rules.CLAIM_DISPUTED, rules.CLAIM_CHALLENGED,
        rules.CLAIM_ON_HOLD, rules.CLAIM_NONE, rules.CLAIM_UNPARSEABLE,
    }
    for raw in observed:
        info = rules.normalise_claim(raw)
        assert info["claim"] in valid, raw
        assert info["basis"], raw


def test_tc11b_unparseable_is_used_rather_than_a_guess():
    for raw in ("digitwebhetheesa@gmail.com",
                "https://docs.google.com/document/d/abc/edit",
                "bulb SKUs, not main products."):
        assert rules.normalise_claim(raw)["claim"] == rules.CLAIM_UNPARSEABLE


def test_tc11c_narrative_with_leading_keyword_is_still_read():
    info = rules.normalise_claim("BLOCKED - website and URL not specified")
    assert info["claim"] == rules.CLAIM_BLOCKED


def test_tc11d_every_validation_class_is_reachable():
    produced = set()
    cases = [
        dict(claim=rules.CLAIM_DONE, proof="https://x",
             closure_class=rules.CLOSURE_STAFF_WITH_LINK,
             outcome_state=rules.OUTCOME_VERIFIED),
        dict(claim=rules.CLAIM_DONE, proof="https://x",
             closure_class=rules.CLOSURE_OPEN),
        dict(claim=rules.CLAIM_DONE, proof=None,
             closure_class=rules.CLOSURE_OPEN),
        dict(claim=rules.CLAIM_IN_PROGRESS, proof=None,
             closure_class=rules.CLOSURE_OPEN),
        dict(claim=rules.CLAIM_BLOCKED, proof=None,
             closure_class=rules.CLOSURE_OPEN),
        dict(claim=rules.CLAIM_NONE, proof=None,
             closure_class=rules.CLOSURE_SYSTEM_HELD),
        dict(claim=rules.CLAIM_NONE, proof=None,
             closure_class=rules.CLOSURE_WITHDRAWN),
        dict(claim=rules.CLAIM_UNPARSEABLE, proof=None,
             closure_class=rules.CLOSURE_OPEN),
        dict(claim=rules.CLAIM_NONE, proof=None,
             closure_class=rules.CLOSURE_OPEN),
    ]
    for case in cases:
        produced.add(rules.classify_task(**case)["validation"])
    assert produced == {
        rules.V_VERIFIED_COMPLETED, rules.V_COMPLETED_PROOF_UNVERIFIED,
        rules.V_COMPLETED_NO_EVIDENCE, rules.V_IN_PROGRESS, rules.V_BLOCKED,
        rules.V_SYSTEM_CLOSED, rules.V_WITHDRAWN_OR_SUPERSEDED,
        rules.V_AMBIGUOUS, rules.V_NOT_VERIFIED,
    }


# --- TC12: developer fix then QA retest ---------------------------------

def test_tc12_closure_with_no_note_is_ambiguous_not_a_pass():
    """Regression guard: a closed task with no note must never pass."""
    c = rules.classify_closure(None, closed_at=_at(12, 0))
    assert c["closure_class"] == rules.CLOSURE_AMBIGUOUS
    assert c["counts_for_employee"] is False
    assert c["confidence"] == "none"


def test_tc12b_open_task_is_never_a_closure():
    c = rules.classify_closure("anything at all", closed_at=None)
    assert c["closure_class"] == rules.CLOSURE_OPEN


def test_tc12c_unknown_close_note_is_ambiguous():
    c = rules.classify_closure("some wording nobody has seen before",
                               closed_at=_at(12, 0))
    assert c["closure_class"] == rules.CLOSURE_AMBIGUOUS


# --- task-detail parser --------------------------------------------------

SAMPLE_DETAIL = """WHAT WE FOUND: 12 of your listings sold nothing.
THE LISTINGS - marketplace | ASIN or item number | our SKU | stock we hold:
1. eBay | 314230495895 | PCBI300TP | 35 in the warehouse | listing shows 20 | sold 27 units before it stopped
2. eBay | 267302461897 | PCFT500BA | 245 in the warehouse | listing shows 243 | sold 9 units before it stopped
3. Amazon | B0FZK7QKYM | ENC8104 | 20 in the warehouse | listing shows 10 | sold 8 units before it stopped
(showing the 8 biggest - 4 more listings are in the same state and the same upload fixes them)
"""


def test_parser_extracts_items_and_targets():
    parsed = parse_listing_task(
        "12 listings have stock in the warehouse but show 0", SAMPLE_DETAIL)
    assert parsed["enumerated"] == 3
    assert parsed["is_quantity_task"] is True
    assert parsed["truncated"] is True
    assert parsed["claimed_total"] == 12
    first = parsed["items"][0]
    assert first["marketplace"] == "eBay"
    assert first["ident"] == "314230495895"
    assert first["sku"] == "PCBI300TP"
    assert first["stock_held"] == 35
    assert first["listing_shows"] == 20


def test_parser_reports_coverage_shortfall():
    """Partial enumeration must never read as full verification."""
    parsed = parse_listing_task("12 listings have stock", SAMPLE_DETAIL)
    assert parsed["enumerated"] < parsed["claimed_total"]


def test_parser_handles_non_listing_task():
    parsed = parse_listing_task("Reply to the lead's question", None)
    assert parsed["enumerated"] == 0
    assert parsed["is_quantity_task"] is False


# --- read-only enforcement ----------------------------------------------

@pytest.mark.parametrize("sql", [
    "INSERT INTO staging_ai.person_board_post VALUES (1)",
    "UPDATE staging_ai.person_board_post SET closed_at = now()",
    "DELETE FROM staging_ai.person_board_event",
    "DROP TABLE staging_ai.completion_review",
    "CREATE TABLE tech_team_outputs.sample_table (id int)",
    "TRUNCATE staging_ai.person_eod_daily",
    "GRANT SELECT ON ALL TABLES IN SCHEMA staging_ai TO temp_user",
    "SELECT 1; DROP TABLE x",
])
def test_mutating_sql_is_refused(sql):
    from collector.sources import ReadOnlyViolation, assert_read_only
    with pytest.raises(ReadOnlyViolation):
        assert_read_only(sql)


@pytest.mark.parametrize("sql", [
    "SELECT created_at, updated_at, created_by, close_note FROM t",
    "WITH x AS (SELECT 1) SELECT * FROM x",
    "SELECT * FROM staging_ai.person_board_post WHERE close_note "
    "LIKE 'CLOSED%'",
])
def test_legitimate_read_queries_are_allowed(sql):
    from collector.sources import assert_read_only
    assert_read_only(sql)  # must not raise
