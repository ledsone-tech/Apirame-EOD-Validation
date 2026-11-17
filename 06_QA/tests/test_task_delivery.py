"""
Delivering a Central Task Queue task into the right employee's My Work sheet.

The rules under test are the live Prime gate's own, read read-only from
`staging_ai.fn_task_submit`, `fn_person_board_content_gate` and
`fn_board_post_two_objectives` on 2026-11-16.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import mywork_sheet as mw         # noqa: E402
from collector import task_delivery as td        # noqa: E402

ROSTER = {85: "Arudchelvi", 122: "Abinayaa", 136: "Utharsika",
          325: "Jathisha", 356: "SATHIYASIVAM YATHUSHAN"}

GOOD_DETAIL = (
    "Five SKUs in your portfolio have titles that do not match the current "
    "product data, so shoppers see the wrong wattage. Fixing them should "
    "recover the clicks those listings lose. You hold these SKUs.")


def draft(**over):
    d = {
        "staff_id": 325,
        "text": "Check the five flagged SKU titles and correct any wrong ones",
        "detail": GOOD_DETAIL,
        "priority": "TASK",
        "due_on": "2026-11-17",
        "value_gbp_week": 45,
        "objective": "OBJ-2",
        "objective_how": "Correct titles raise conversion on traffic we "
                         "already pay for",
        "bot": "TEAM18_QUEUE",
    }
    d.update(over)
    return d


def pf(**over):
    return td.preflight(draft(**over), roster=ROSTER)


# ===========================================================================
# The gate's thresholds
# ===========================================================================

def test_the_recorded_thresholds_match_what_the_database_held():
    """Read from engine_config on 2026-11-16."""
    assert td.GATE_DEFAULTS["quality_min_why_chars"] == 80
    assert td.GATE_DEFAULTS["quality_max_same_text_people"] == 3
    assert td.GATE_DEFAULTS["two_objectives_gate"] == "HOLD"


def test_the_priority_vocabulary_is_the_existing_one_not_p0_to_p3():
    assert td.VALID_PRIORITIES == ("TASK", "URGENT", "NOTICE", "INFO")
    assert td.GATED_PRIORITIES == ("TASK", "URGENT")


# ===========================================================================
# Preflight: routing
# ===========================================================================

def test_a_well_formed_task_passes():
    r = pf()
    assert r.ok, r.message()
    assert r.submission is not None


def test_an_assignee_outside_the_team_is_blocked():
    r = pf(staff_id=999)
    assert not r.ok
    assert any(f.rule == "ROUTING" for f in r.blocking())


def test_no_assignee_is_blocked():
    r = pf(staff_id=None)
    assert not r.ok
    assert any(f.rule == "ROUTING" for f in r.blocking())


# ===========================================================================
# Preflight: Q1, Q2, Q19
# ===========================================================================

def test_a_short_detail_is_held_by_q1():
    r = pf(detail="too short")
    assert not r.ok
    f = next(f for f in r.blocking() if f.rule == "Q1")
    assert "at least 80" in f.detail


def test_a_detail_of_exactly_eighty_characters_passes_q1():
    r = pf(detail="x" * 80)
    assert not any(f.rule == "Q1" for f in r.blocking())


def test_no_value_at_all_is_held_by_q2():
    r = pf(value_gbp_week=None)
    assert not r.ok
    assert any(f.rule == "Q2" for f in r.blocking())


def test_a_gbp_value_satisfies_q2():
    assert not any(f.rule == "Q2" for f in pf(value_gbp_week=10).blocking())


@pytest.mark.parametrize("phrase", [
    "NOT_MEASURED", "not measured", "saves 30 minutes", "saves 2 hours",
    "time saving", "saves you a trip",
])
def test_the_documented_q2_escape_hatches_are_accepted(phrase):
    r = pf(value_gbp_week=None, detail=GOOD_DETAIL + " " + phrase)
    assert not any(f.rule == "Q2" for f in r.blocking()), phrase


def test_zero_value_is_not_a_value():
    r = pf(value_gbp_week=0)
    assert any(f.rule == "Q2" for f in r.blocking())


@pytest.mark.parametrize("obj", ["OBJ-1", "OBJ-2", "BOTH"])
def test_the_three_valid_objectives_pass(obj):
    assert not any(f.rule == "Q19" for f in pf(objective=obj).blocking())


@pytest.mark.parametrize("obj", ["", "OBJ-3", "MAYBE", "UNSTATED"])
def test_any_other_objective_is_held_by_q19(obj):
    assert any(f.rule == "Q19" for f in pf(objective=obj).blocking())


def test_a_short_objective_how_is_held_by_q19():
    r = pf(objective_how="dunno")
    assert any(f.rule == "Q19" for f in r.blocking())


def test_an_objective_how_of_exactly_twenty_characters_passes():
    r = pf(objective_how="x" * 20)
    assert not any(f.rule == "Q19" for f in r.blocking())


# ===========================================================================
# Preflight: the task line
# ===========================================================================

def test_an_empty_task_line_is_blocked():
    assert not pf(text="").ok


def test_internal_wording_is_blocked():
    r = pf(text="Fix the staging_ai.person_board_post rows")
    assert any(f.rule == "SYSTEM_LANGUAGE" for f in r.blocking())


def test_an_md_reference_is_blocked():
    r = pf(text="Check the titles per MDI-20261031-16")
    assert any(f.rule == "SYSTEM_LANGUAGE" for f in r.blocking())


def test_a_task_line_with_no_verb_warns_but_does_not_block():
    r = pf(text="the five flagged SKU titles")
    assert r.ok
    assert any(f.rule == "ACTION" and not f.blocking for f in r.findings)


def test_an_invalid_priority_is_blocked():
    r = pf(priority="P0")
    assert not r.ok
    assert any(f.rule == "PRIORITY" for f in r.blocking())


def test_an_ungated_priority_skips_the_quality_rules():
    """The gate applies MD-067 and MD-094 only to TASK and URGENT."""
    r = pf(priority="NOTICE", detail="short", value_gbp_week=None,
           objective="", objective_how="")
    assert r.ok


# ===========================================================================
# Preflight: what it refuses to decide offline
# ===========================================================================

def test_the_two_database_rules_are_reported_not_guessed():
    r = pf()
    joined = " ".join(r.needs_live_check)
    assert "Q3" in joined and "Q20" in joined


def test_an_ungated_priority_needs_no_live_check():
    assert pf(priority="INFO").needs_live_check == []


# ===========================================================================
# The submission contract
# ===========================================================================

def test_the_call_uses_fn_task_submit_with_bound_parameters():
    sub = pf().submission
    sql = sub.call_sql()
    assert "staging_ai.fn_task_submit" in sql
    assert "%(staff_id)s" in sql
    # Nothing is interpolated into the statement.
    assert "325" not in sql
    assert GOOD_DETAIL[:20] not in sql


def test_every_parameter_the_function_takes_is_supplied():
    params = pf().submission.params()
    for name in ("staff_id", "text", "detail", "priority", "due_on",
                 "value_gbp_week", "bot", "author_llm", "source_ref",
                 "objective", "objective_how"):
        assert name in params, name


# ===========================================================================
# Reading fn_task_submit's answer
# ===========================================================================

def test_a_refused_staff_id_is_a_failure():
    o = td.read_submit_result({"outcome": "REFUSED",
                               "reason": "not in v_person_canonical"})
    assert o.state == td.FAILED
    assert o.post_id is None


def test_a_guard_refusal_is_a_failure():
    o = td.read_submit_result({"outcome": "NOT_WRITTEN",
                               "reason": "a guard trigger refused the row"})
    assert o.state == td.FAILED


def test_no_result_at_all_is_a_failure():
    assert td.read_submit_result(None).state == td.FAILED


def test_a_post_id_gives_saved_and_the_bp_reference():
    o = td.read_submit_result({"post_id": 17002, "outcome": "SENT"})
    assert o.state == td.SAVED
    assert o.bp_ref == "BP-17002"


# ===========================================================================
# SAVED is not DELIVERED
# ===========================================================================

def saved_row(**over):
    row = {"post_id": 17002, "staff_id": 325, "still_open": True,
           "close_note": "", "held": False, "priority": "TASK"}
    row.update(over)
    return row


def test_a_saved_open_correctly_routed_task_is_saved():
    c = td.verify_saved(saved_row(), intended_staff_id=325,
                        bp_ref="BP-17002")
    assert c.state == td.SAVED


def test_a_quality_hold_is_a_failed_delivery_despite_having_a_post_id():
    """The failure mode that matters: a held task looks saved."""
    c = td.verify_saved(
        saved_row(held=True, still_open=False,
                  close_note="QUALITY_HOLD (MD-067): Q1 no real WHY"),
        intended_staff_id=325, bp_ref="BP-17002")
    assert c.state == td.FAILED
    assert "never reach the employee" in c.reason
    assert "HELD_BY_GATE" in [f["code"] for f in c.findings]


def test_a_prime_gate_hold_is_also_a_failed_delivery():
    c = td.verify_saved(
        saved_row(held=True, still_open=False,
                  close_note="HELD_BY_PRIME_GATE (MDI-20261028-01): x"),
        intended_staff_id=325, bp_ref="BP-17002")
    assert c.state == td.FAILED


def test_routing_to_the_wrong_employee_is_detected():
    c = td.verify_saved(saved_row(staff_id=85), intended_staff_id=325,
                        bp_ref="BP-17002")
    assert c.state == td.FAILED
    assert "WRONG_EMPLOYEE_ROUTING" in [f["code"] for f in c.findings]


def test_a_missing_row_is_detected():
    c = td.verify_saved(None, intended_staff_id=325, bp_ref="BP-17002")
    assert c.state == td.FAILED
    assert "ROW_MISSING" in [f["code"] for f in c.findings]


def test_a_task_closed_before_delivery_is_detected():
    c = td.verify_saved(saved_row(still_open=False, close_note="done early"),
                        intended_staff_id=325, bp_ref="BP-17002")
    assert c.state == td.FAILED


def test_the_verify_statement_only_reads():
    sql = td.VERIFY_SAVED_SQL.strip().upper()
    assert sql.startswith("SELECT")
    for word in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER"):
        assert word not in sql


# ===========================================================================
# SHEET_VISIBLE is the only basis for an acknowledgement
# ===========================================================================

HEADER = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,🔗 Details,"
          "When,Status,✏️ MY NOTE,🔗 PROOF LINK,,,,,")


def sheet_with(ref: str, staff_id: int = 325, employee: str = "Jathisha"):
    text = "\n".join([
        "pre,,,,,,,,,,,,,,,"] * 3 + [HEADER,
        f",09:22 · 16 Nov,{ref},YELLOW 🟡 NEEDS TO BE DONE,,Do it,l,"
        f"❗ TODAY,👉 YOUR TURN,,,,,,,"])
    return mw.parse_csv(text, staff_id=staff_id, employee=employee,
                        source_sheet_id="SHEET_X")


def test_a_task_on_the_right_sheet_is_sheet_visible():
    c = td.verify_sheet_visible(sheet_with("BP-17002"), bp_ref="BP-17002",
                                intended_staff_id=325)
    assert c.state == td.SHEET_VISIBLE
    assert "own My Work sheet" in c.reason


def test_a_task_absent_from_the_sheet_is_not_yet_visible_not_failed():
    c = td.verify_sheet_visible(sheet_with("BP-1"), bp_ref="BP-17002",
                                intended_staff_id=325)
    assert c.state == td.FEED_PUBLISHED
    assert c.state != td.FAILED
    assert "re-check" in c.reason


def test_an_unreadable_feed_is_never_a_failed_delivery():
    loading = mw.parse_csv("✏️ MY UPDATE,Loading...,", staff_id=122,
                           employee="Abinayaa", source_sheet_id="S")
    c = td.verify_sheet_visible(loading, bp_ref="BP-17002",
                                intended_staff_id=122)
    assert c.state == td.FEED_PUBLISHED
    assert "source fault, not a failed delivery" in c.reason


def test_checking_the_wrong_persons_sheet_fails_loudly():
    c = td.verify_sheet_visible(sheet_with("BP-17002", staff_id=85),
                                bp_ref="BP-17002", intended_staff_id=325)
    assert c.state == td.FAILED
    assert "WRONG_SHEET" in [f["code"] for f in c.findings]


def test_no_sheet_at_all_is_a_failure():
    c = td.verify_sheet_visible(None, bp_ref="BP-17002",
                                intended_staff_id=325)
    assert c.state == td.FAILED


# ===========================================================================
# The delivery matrix
# ===========================================================================

def test_only_a_sheet_visible_row_may_be_acknowledged():
    m = td.DeliveryMatrix()
    m.add(staff_id=85, employee="A", bp_ref="BP-1", state=td.SAVED,
          reason="saved")
    m.add(staff_id=122, employee="B", bp_ref="BP-2",
          state=td.FEED_PUBLISHED, reason="published")
    m.add(staff_id=136, employee="C", bp_ref="BP-3",
          state=td.SHEET_VISIBLE, reason="seen")
    m.add(staff_id=325, employee="D", bp_ref="BP-4", state=td.FAILED,
          reason="held")
    assert m.acknowledged() == ["BP-3"]


def test_the_matrix_marks_every_state_it_passed_through():
    m = td.DeliveryMatrix()
    m.add(staff_id=136, employee="C", bp_ref="BP-3",
          state=td.SHEET_VISIBLE, reason="seen")
    row = m.rows[0]
    assert row["SAVED"] == "yes"
    assert row["FEED_PUBLISHED"] == "yes"
    assert row["SHEET_VISIBLE"] == "yes"
    assert row["FAILED"] == ""


def test_a_failed_row_claims_no_earlier_success():
    m = td.DeliveryMatrix()
    m.add(staff_id=85, employee="A", bp_ref="BP-1", state=td.FAILED,
          reason="held by the gate")
    row = m.rows[0]
    assert row["FAILED"] == "yes"
    assert row["SAVED"] == ""
    assert row["SHEET_VISIBLE"] == ""


def test_the_five_states_are_the_ones_the_brief_asked_for():
    assert td.STATES == ("CREATED", "SAVED", "FEED_PUBLISHED",
                         "SHEET_VISIBLE", "FAILED")
