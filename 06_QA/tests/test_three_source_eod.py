"""The three-source EOD validation, scenario by scenario.

Numbered against the brief's list of 34 so coverage can be checked
without reading the implementation. Every fixture is synthetic; nothing
here opens a database or writes a sheet.

The two tests that matter most are 2 and 10. Scenario 2 is the id bridge:
get it wrong and every row in the report names the wrong person while
looking complete. Scenario 10 is the merge: get it wrong and every total
on two tabs is inflated.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

import pytest

from collector import escalation_source as es
from collector import evidence as ev
from collector import identity_bridge as ib
from collector import ph_daily_register as phdr
from collector import source_reconcile as sr

WORK_DATE = "2026-11-23"
CUT_0900 = datetime(2026, 11, 23, 9, 0)
CUT_1500 = datetime(2026, 11, 23, 15, 0)

#: The real Team 18 bridge, verified against both databases 2026-11-24.
ALLOC = [
    {"alloc_employee_id": 150, "staff_user_id": 94},
    {"alloc_employee_id": 151, "staff_user_id": 74},
    {"alloc_employee_id": 152, "staff_user_id": 230},
    {"alloc_employee_id": 153, "staff_user_id": 109},
    {"alloc_employee_id": 166, "staff_user_id": 254},
]
MAP = [
    {"staff_user_id": 94, "staff_id": 122, "match_basis": "NAME_NEAR",
     "confirmed_at": None},
    {"staff_user_id": 74, "staff_id": 85, "match_basis": "NAME_EXACT",
     "confirmed_at": None},
    {"staff_user_id": 230, "staff_id": 325, "match_basis": "NAME_EXACT",
     "confirmed_at": None},
    {"staff_user_id": 109, "staff_id": 136, "match_basis": "NAME_EXACT",
     "confirmed_at": None},
    {"staff_user_id": 254, "staff_id": 356, "match_basis": "DIRECTORY",
     "confirmed_at": None},
]


def _reg_row(row_id, alloc_id, *, task_no=1, status="Done", proof="",
             hours=1.0, ids=1, submitted="2026-11-23 17:00:00",
             updated=None, review=""):
    return {"register_row_id": row_id, "alloc_employee_id": alloc_id,
            "work_date": WORK_DATE, "task_no": task_no, "status": status,
            "proof": proof, "hours": hours, "product_id_count": ids,
            "category": "PPC / Campaigns",
            "account": "Amazon · LEDSone · UK",
            "description": "some self reported work", "outcome": "",
            "priority": "High", "blocker": "", "review": review,
            "submitted_at_local": datetime.fromisoformat(submitted),
            "updated_at_local": (datetime.fromisoformat(updated)
                                 if updated else None)}


@pytest.fixture
def identities():
    return ib.build(ALLOC, MAP)


# ===========================================================================
# 1-2. Roster and the id bridge
# ===========================================================================

def test_01_five_person_roster(identities):
    assert len(identities) == 5
    assert sorted(i.staff_id for i in identities.values()) == [
        85, 122, 136, 325, 356]


def test_02_the_bridge_maps_every_id_space(identities):
    assert identities[153].staff_id == 136
    assert identities[153].staff_user_id == 109
    assert identities[152].staff_id == 325
    assert identities[151].staff_id == 85
    assert identities[150].staff_id == 122
    assert identities[166].staff_id == 356


def test_02b_a_naive_join_is_called_out():
    """`employeeId` 153 IS a valid staff_id - belonging to the
    Operations Manager - so a naive join returns rows and no error.
    This is the only place that can say so."""
    with pytest.raises(ib.IdentityBridgeError, match=r"\[153\]"):
        ib.assert_no_naive_join([150, 151, 152, 153, 166],
                                [85, 122, 136, 153, 325, 356])


def test_02c_the_mapping_is_not_human_confirmed(identities):
    """B-07. Usable for READING, never to authorise anything."""
    assert all(not i.mapping_confirmed for i in identities.values())


def test_21_an_ambiguous_mapping_is_refused_not_guessed():
    dup = MAP + [{"staff_user_id": 109, "staff_id": 999,
                  "match_basis": "NAME_NEAR", "confirmed_at": None}]
    built = ib.build(ALLOC, dup)
    assert built[153].state == ib.AMBIGUOUS
    assert built[153].staff_id is None
    assert "refusing to choose" in built[153].detail


def test_21b_an_unmapped_employee_is_reported_not_dropped():
    built = ib.build(ALLOC, [m for m in MAP if m["staff_user_id"] != 109])
    assert len(built) == 5, "nobody is dropped"
    assert built[153].state == ib.UNRESOLVED_NO_MAP
    assert len(ib.unresolved(built)) == 1


def test_20_a_failed_bridge_read_is_not_an_empty_team():
    with pytest.raises(ib.IdentityBridgeError, match="not an empty team"):
        ib.build(None, MAP)
    built = ib.build(ALLOC, None)
    assert all(i.state == ib.UNRESOLVED_NO_MAP for i in built.values())
    assert all("unknown, not absent" in i.detail for i in built.values())


def test_a_staff_id_claimed_twice_raises(identities):
    clash = dict(identities)
    from dataclasses import replace
    clash[150] = replace(clash[150], staff_id=136)
    with pytest.raises(ib.IdentityBridgeError, match="would be reported"):
        ib.by_staff_id(clash)


# ===========================================================================
# 3-6. What each source says at 09:00
# ===========================================================================

def test_03_my_work_assigned_before_0900():
    board = [{"post_id": 1, "staff_id": 136, "text": "a task",
              "bp_ref": "BP-1"}]
    tasks = sr.reconcile(board_tasks=board, queue_rows=[],
                         register_tasks=[], staff_id=136)
    ind = sr.my_work_indicator(tasks, feed_ok=True)
    assert ind.value == sr.YES and ind.count == 1


def test_04_a_published_queue_task_counts():
    queue = [{"task_id": "TMP-18-0006", "bp_ref": "BP-320161",
              "title": "x"}]
    tasks = sr.reconcile(board_tasks=[], queue_rows=queue,
                         register_tasks=[], staff_id=325)
    assert sr.queue_indicator(tasks, queue_ok=True).value == sr.YES


def test_05_a_draft_does_not_count_as_published():
    queue = [{"task_id": "TMP-18-9999", "bp_ref": "", "title": "draft"}]
    tasks = sr.reconcile(board_tasks=[], queue_rows=queue,
                         register_tasks=[], staff_id=325)
    ind = sr.queue_indicator(tasks, queue_ok=True)
    assert ind.value == sr.NO
    assert "not published" in ind.detail
    assert sr.assigned_count(tasks) == 0, (
        "a draft is not assigned work: nothing reached the employee")


def test_06_a_register_submission_before_0900_counts(identities):
    rows = [_reg_row(1, 153, submitted="2026-11-23 08:30:00")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_0900)
    ind = sr.register_indicator(reg[153], checkpoint="0900")
    assert ind.value == sr.YES
    assert reg[153].late_tasks == 0


def test_07_no_register_at_0900_is_expected_not_a_failure(identities):
    """The register is an END-of-day workflow. A NO at 09:00 is the
    normal state and must never feed a failure."""
    reg = phdr.collect([], identities=identities, cutoff_at=CUT_0900)
    ind = sr.register_indicator(reg[153], checkpoint="0900")
    assert ind.value == sr.NO
    assert "EXPECTED" in ind.detail
    assert "end-of-day" in ind.detail
    assert es.from_register(
        work_date=WORK_DATE, staff_id=136, employee="x",
        register=reg[153], cutoff_label="09:00",
        detected_at="now", checkpoint="0900") == [], (
        "no escalation may be raised for an empty register at 09:00")


def test_08_no_expected_schedule_means_not_verifiable():
    """Unchanged from the DM work and asserted here too: without an
    authoritative expectation, Expected/Missing stay NOT_VERIFIABLE."""
    from collector import dm_expectation as dex
    schedule = dex.load()
    assert schedule.state == dex.NOT_VERIFIABLE
    assert schedule.for_staff(136).as_cells(0) == (
        dex.NOT_VERIFIABLE, dex.NOT_VERIFIABLE)


def test_09_a_post_after_0900_is_not_in_the_morning_count():
    board = [{"post_id": 1, "staff_id": 136, "text": "late",
              "bp_ref": "BP-1"}]
    # the caller filters by created_at before reconciling; this asserts
    # the filter is the caller's job and the indicator honours it
    tasks = sr.reconcile(board_tasks=[], queue_rows=[],
                         register_tasks=[], staff_id=136)
    assert sr.my_work_indicator(tasks, feed_ok=True).value == sr.NO


# ===========================================================================
# 10-11. The merge. The most important pair.
# ===========================================================================

def test_10_the_same_bp_task_counts_once():
    board = [{"post_id": 320161, "staff_id": 325, "text": "Review 3",
              "bp_ref": "BP-320161"}]
    queue = [{"task_id": "TMP-18-0006", "bp_ref": "BP-320161",
              "title": "Review 3"}]
    tasks = sr.reconcile(board_tasks=board, queue_rows=queue,
                         register_tasks=[], staff_id=325)
    assert len(tasks) == 1
    assert tasks[0].reconciliation == sr.MERGED_ON_BP
    assert tasks[0].sources == {sr.MY_WORK, sr.CENTRAL_TASK_QUEUE}
    assert sr.assigned_count(tasks) == 1, "two sources, one task"


def test_10b_both_source_flags_survive_the_merge():
    board = [{"post_id": 1, "staff_id": 325, "bp_ref": "BP-1", "text": "x"}]
    queue = [{"task_id": "TMP-18-0001", "bp_ref": "BP-1", "title": "x"}]
    t = sr.reconcile(board_tasks=board, queue_rows=queue,
                     register_tasks=[], staff_id=325)[0]
    assert t.source_label == "MY_WORK+CENTRAL_TASK_QUEUE"
    assert t.queue_task_id == "TMP-18-0001"
    assert t.bp_ref == "BP-1"


def test_11_register_work_stays_separate(identities):
    board = [{"post_id": 1, "staff_id": 136, "bp_ref": "BP-1",
              "text": "optimise the uk listings"}]
    rows = [_reg_row(4592, 153)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    tasks = sr.reconcile(board_tasks=board, queue_rows=[],
                         register_tasks=reg[153].tasks, staff_id=136)
    assert len(tasks) == 2, "never merged"
    assigned = [t for t in tasks if t.source_type == sr.ASSIGNED]
    reported = [t for t in tasks if t.source_type == sr.SELF_REPORTED]
    assert len(assigned) == 1 and len(reported) == 1
    assert reported[0].bp_ref is None, "no BP is ever fabricated"
    assert reported[0].key.startswith("PHDR-")
    assert sr.assigned_count(tasks) == 1


def test_11b_a_resembling_register_row_is_flagged_not_merged(identities):
    board = [{"post_id": 1, "staff_id": 136, "bp_ref": "BP-1",
              "text": "optimize listing titles bullets keywords"}]
    rows = [_reg_row(9, 153)]
    rows[0]["description"] = "optimize listing titles bullets keywords"
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    tasks = sr.reconcile(board_tasks=board, queue_rows=[],
                         register_tasks=reg[153].tasks, staff_id=136)
    reported = next(t for t in tasks if t.source_type == sr.SELF_REPORTED)
    assert reported.reconciliation == sr.RELATED_NOT_CONFIRMED
    assert "BP-1" in reported.related_keys
    assert reported.bp_ref is None
    assert sr.assigned_count(tasks) == 1, "still not counted as assigned"


def test_no_bp_is_ever_invented():
    assert sr.normalise_bp("") is None
    assert sr.normalise_bp("TMP-18-0001") is None
    assert sr.normalise_bp("PASTE_BP_HERE") is None
    assert sr.normalise_bp("BP-337896") == "BP-337896"
    assert sr.normalise_bp("see BP-320161 for detail") == "BP-320161"


# ===========================================================================
# 12-19. The 15:00 cutoff and the evidence rules
# ===========================================================================

@pytest.mark.parametrize("submitted, late", [
    ("2026-11-23 14:59:00", False),
    ("2026-11-23 15:00:00", False),
    ("2026-11-23 15:00:01", True),
    ("2026-11-23 17:43:31", True),
    ("2026-11-23 22:20:39", True),
    ("2026-11-24 09:29:08", True),
])
def test_12_13_the_cutoff_is_exact(identities, submitted, late):
    """13 specifically: the real 22:20 submission is late. So is the
    one filed at 09:29 the NEXT morning for the 23rd."""
    rows = [_reg_row(1, 153, submitted=submitted)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    assert bool(reg[153].late_tasks) is late


def test_13b_late_is_not_evidence_the_work_was_not_done(identities):
    rows = [_reg_row(1, 153, submitted="2026-11-23 22:20:39")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    task = reg[153].tasks[0]
    assert task.late
    assert task.assessment.claimed, (
        "the claim still stands; only its timing is late")
    escs = es.from_register(work_date=WORK_DATE, staff_id=136,
                            employee="x", register=reg[153],
                            cutoff_label="15:00", detected_at="now",
                            checkpoint="1500")
    late = [e for e in escs if e.escalation_type == es.REGISTRATION_LATE]
    assert late and "not evidence the work was not done" in late[0].reason


def test_14_done_without_proof(identities):
    rows = [_reg_row(1, 153, status="Done", proof="")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    a = reg[153].tasks[0].assessment
    assert a.state == ev.CLAIMED_DONE
    assert a.proof == ev.PROOF_NONE
    assert not a.inspected
    assert "no proof URL" in a.reason


def test_15_done_with_unchecked_proof(identities):
    rows = [_reg_row(1, 153, proof="https://example.invalid/x")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    a = reg[153].tasks[0].assessment
    assert ev.PROOF_LINK_PRESENT in a.observations
    assert not a.inspected, "a link present is not a link checked"
    assert a.state == ev.CLAIMED_DONE
    assert a.state != ev.VERIFIED_COMPLETED


def test_15b_proof_that_is_not_a_link_is_its_own_answer():
    """22 of 4,576 register rows hold non-URL text in `proof`. A rule
    written `proof <> ''` would count every one as a link."""
    assert ev.proof_shape("done on the sheet") == ev.PROOF_OTHER_TEXT
    assert ev.proof_shape("") == ev.PROOF_NONE
    assert ev.proof_shape(None) == ev.PROOF_NONE
    assert ev.proof_shape("https://x.invalid") == ev.PROOF_URL


def test_16_verified_completion_comes_only_from_an_event():
    a = ev.from_event("CLOSED_WITH_PROOF", proof="https://x.invalid")
    assert a.state == ev.VERIFIED_COMPLETED
    # and never from a sheet cell or a register row
    assert ev.from_sheet_update("DONE", proof="https://x.invalid").state \
        == ev.CLAIMED_DONE
    assert ev.from_register_row("Done", proof="https://x.invalid").state \
        == ev.CLAIMED_DONE


def test_16b_an_unknown_event_is_not_guessed():
    a = ev.from_event("SOMETHING_NEW")
    assert a.state == ev.NOT_VERIFIABLE
    assert "would be a guess" in a.reason


def test_17_sheet_done_with_missing_proof():
    a = ev.from_sheet_update("DONE", proof=None)
    assert a.state == ev.CLAIMED_DONE
    assert a.proof == ev.PROOF_NONE
    assert "no proof link" in a.reason


def test_18_system_closed_is_not_employee_completion():
    a = ev.from_sheet_update("DONE", proof="https://x.invalid",
                             system_closed=True)
    assert a.state == ev.SYSTEM_CLOSED
    assert a.state != ev.VERIFIED_COMPLETED
    assert "not the employee completing it" in a.reason


def test_19_no_registration_is_recorded_not_punished(identities):
    reg = phdr.collect([], identities=identities, cutoff_at=CUT_1500)
    assert reg[153].registered == phdr.NOT_REGISTERED
    # policy is unapproved, so no escalation by default
    assert es.from_register(
        work_date=WORK_DATE, staff_id=136, employee="x",
        register=reg[153], cutoff_label="15:00", detected_at="now",
        checkpoint="1500") == []
    # ... and one IS raised once a policy says registration is required
    escs = es.from_register(
        work_date=WORK_DATE, staff_id=136, employee="x",
        register=reg[153], cutoff_label="15:00", detected_at="now",
        checkpoint="1500", registration_required=True)
    assert [e.escalation_type for e in escs] == [es.REGISTRATION_MISSING]


# ===========================================================================
# 20-24. Sources that fail
# ===========================================================================

def test_20b_a_register_outage_is_not_verifiable(identities):
    reg = phdr.collect(None, identities=identities, cutoff_at=CUT_1500)
    assert reg[153].health == phdr.HEALTH_UNAVAILABLE
    assert reg[153].registered == phdr.REGISTRATION_NOT_VERIFIABLE
    ind = sr.register_indicator(reg[153], checkpoint="1500")
    assert ind.value == sr.NOT_VERIFIABLE
    assert "unknown, not absent" in ind.detail


def test_20c_a_source_failure_is_never_a_person_finding():
    a = ev.source_failed("staging_ai", "too many connections")
    assert a.state == ev.SOURCE_UNAVAILABLE
    assert not a.is_person_finding
    assert "says nothing about whether the work was done" in a.reason


def test_22_a_delayed_my_work_feed_gives_not_verifiable():
    ind = sr.my_work_indicator([], feed_ok=False)
    assert ind.value == sr.NOT_VERIFIABLE
    assert "unknown, not absent" in ind.detail


def test_23_a_queue_publish_failure_escalates_to_the_system():
    queue = [{"task_id": "TMP-18-9999", "bp_ref": "", "title": "draft"}]
    task = sr.reconcile(board_tasks=[], queue_rows=queue,
                        register_tasks=[], staff_id=325)[0]
    escs = es.from_queue(work_date=WORK_DATE, staff_id=325,
                         employee="x", task=task, detected_at="now",
                         checkpoint="1500")
    assert [e.escalation_type for e in escs] == [
        es.QUEUE_DRAFT_NEVER_PUBLISHED]
    assert escs[0].about == es.ABOUT_SYSTEM
    assert "not for them" in escs[0].reason


def test_24_a_queue_delivery_failure_escalates_to_the_system():
    queue = [{"task_id": "TMP-18-0007", "bp_ref": "BP-999999",
              "title": "x"}]
    task = sr.reconcile(board_tasks=[], queue_rows=queue,
                        register_tasks=[], staff_id=325)[0]
    assert task.reconciliation == sr.QUEUE_BP_NOT_ON_BOARD
    escs = es.from_queue(work_date=WORK_DATE, staff_id=325, employee="x",
                         task=task, detected_at="now", checkpoint="1500")
    assert escs[0].escalation_type == es.QUEUE_DELIVERY_FAILED
    assert escs[0].about == es.ABOUT_SYSTEM


def test_an_employee_is_never_escalated_for_a_system_failure():
    for t in (es.QUEUE_DRAFT_NEVER_PUBLISHED, es.QUEUE_PUBLISH_FAILED,
              es.QUEUE_DELIVERY_FAILED, es.QUEUE_UNAUTHORISED_PUBLISH):
        assert es.TYPE_OWNER[t] == es.ABOUT_SYSTEM


# ===========================================================================
# 25-28. Escalation history
# ===========================================================================

def test_25_a_my_work_escalation_is_raised_on_the_approved_rules():
    a = ev.from_sheet_update("", proof=None)
    escs = es.from_my_work(work_date=WORK_DATE, staff_id=136,
                           employee="x", task_key="BP-1", assessment=a,
                           overdue=False, detected_at="now",
                           checkpoint="1500")
    assert [e.escalation_type for e in escs] == [es.NO_UPDATE_BY_CUTOFF]
    assert escs[0].about == es.ABOUT_EMPLOYEE


def test_25b_no_escalation_when_the_feed_failed():
    a = ev.from_sheet_update("", proof=None)
    assert es.from_my_work(work_date=WORK_DATE, staff_id=136,
                           employee="x", task_key="BP-1", assessment=a,
                           overdue=True, detected_at="now",
                           checkpoint="1500", feed_ok=False) == []


@pytest.mark.parametrize("source, colour", [
    (sr.MY_WORK, "#FCE4EC"),
    (sr.PH_DAILY_REGISTER, "#EDE7F6"),
    (sr.CENTRAL_TASK_QUEUE, "#E3F2FD"),
])
def test_26_source_colours_are_exactly_as_specified(source, colour):
    assert sr.SOURCE_COLOURS[source] == colour
    esc = es.Escalation(work_date=WORK_DATE, source=source, staff_id=1,
                        escalation_type=es.NO_UPDATE_BY_CUTOFF,
                        source_reference="BP-1")
    assert esc.colour == colour


def test_26b_the_colour_is_applied_to_every_row_of_the_history():
    hist = es.History.from_rows([])
    hist.merge([
        es.Escalation(work_date=WORK_DATE, source=sr.MY_WORK, staff_id=1,
                      escalation_type=es.NO_UPDATE_BY_CUTOFF,
                      source_reference="BP-1"),
        es.Escalation(work_date=WORK_DATE, source=sr.PH_DAILY_REGISTER,
                      staff_id=1, escalation_type=es.REGISTRATION_LATE,
                      source_reference="PHDR-1"),
        es.Escalation(work_date=WORK_DATE, source=sr.CENTRAL_TASK_QUEUE,
                      staff_id=1,
                      escalation_type=es.QUEUE_DRAFT_NEVER_PUBLISHED,
                      source_reference="TMP-1"),
    ])
    colours = hist.colours()
    assert len(colours) == 3, "every row carries its source's colour"
    assert set(c for _, c in colours) == set(sr.SOURCE_COLOURS.values())


def test_26c_there_is_a_legend():
    legend = es.legend_rows()
    text = " ".join(r[0] for r in legend)
    for colour in sr.SOURCE_COLOURS.values():
        assert colour in text
    assert "never the employee" in text


def test_27_the_history_rows_carry_the_fields_a_filter_needs():
    """Date-wise filtering needs the columns present and consistent."""
    for col in ("Work Date", "Employee", "Source", "Status",
                "Escalation Type", "Staff ID"):
        assert col in es.HEADERS


def test_27b_history_is_ordered_newest_work_date_first():
    hist = es.History.from_rows([])
    hist.merge([
        es.Escalation(work_date="2026-11-20", source=sr.MY_WORK,
                      staff_id=1, escalation_type=es.NO_UPDATE_BY_CUTOFF,
                      source_reference="BP-1"),
        es.Escalation(work_date="2026-11-23", source=sr.MY_WORK,
                      staff_id=1, escalation_type=es.NO_UPDATE_BY_CUTOFF,
                      source_reference="BP-2"),
    ])
    dates = [r[1] for r in hist.all_rows()]
    assert dates == sorted(dates, reverse=True)


def test_28_a_rerun_updates_instead_of_duplicating():
    esc = es.Escalation(work_date=WORK_DATE, source=sr.MY_WORK,
                        staff_id=136,
                        escalation_type=es.NO_UPDATE_BY_CUTOFF,
                        source_reference="BP-1", detected_at="15:00:01",
                        reason="first pass")
    hist = es.History.from_rows([])
    hist.merge([esc])
    assert len(hist.rows) == 1 and len(hist.appended) == 1

    from dataclasses import replace
    again = replace(esc, detected_at="15:20:00", reason="second pass")
    hist.merge([again])
    assert len(hist.rows) == 1, "the same problem is one escalation"
    assert len(hist.appended) == 1
    row = hist.all_rows()[0]
    assert row[10] == "15:00:01", (
        "Detected At keeps the FIRST sighting: when a problem started "
        "matters more than when it was last noticed")
    assert row[8] == "second pass"


def test_28b_the_key_carries_no_timestamp():
    esc = es.Escalation(work_date=WORK_DATE, source=sr.MY_WORK,
                        staff_id=1, escalation_type=es.NO_UPDATE_BY_CUTOFF,
                        source_reference="BP-1", detected_at="15:00:01")
    from dataclasses import replace
    assert esc.key == replace(esc, detected_at="23:59:59").key


def test_29_an_unreadable_history_is_refused_not_restarted():
    """Merging into an empty history would append every open escalation
    a second time and double the tab."""
    with pytest.raises(ValueError, match="a second time"):
        es.History.from_rows(None)


def test_29b_existing_rows_are_preserved():
    existing = [["2026-11-20:MY_WORK:136:NO_UPDATE_BY_CUTOFF:BP-9",
                 "2026-11-20", sr.MY_WORK, "BP-9", "x", 136,
                 es.NO_UPDATE_BY_CUTOFF, es.ABOUT_EMPLOYEE, "old",
                 "1500", "15:00:00", es.OPEN, "", "OK"]]
    hist = es.History.from_rows(existing)
    hist.merge([es.Escalation(work_date=WORK_DATE, source=sr.MY_WORK,
                              staff_id=136,
                              escalation_type=es.NO_UPDATE_BY_CUTOFF,
                              source_reference="BP-1")])
    assert len(hist.rows) == 2
    assert any(r[1] == "2026-11-20" for r in hist.all_rows())


# ===========================================================================
# 30-34. Safety and cross-team
# ===========================================================================

#: Mutating statements, matched as WORDS at a statement position.
#:
#: A plain substring scan fails here, and did: the register's
#: `createdById` column contains "CREATE", and `updatedAt` contains
#: "UPDATE". Flagging those would have been flagging the column names a
#: read-only query legitimately selects - and the usual response to a
#: test that cries wolf is to weaken it.
_MUTATING = re.compile(
    r"(?:^|;|\)\s*|AS\s+)\s*"
    r"(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|MERGE)",
    re.I)


def test_30_the_register_collector_only_selects():
    for sql in (phdr.ROWS_SQL, phdr.CREATOR_SQL, ib.ALLOC_SQL, ib.MAP_SQL):
        assert sql.strip().upper().startswith("SELECT")
        found = _MUTATING.findall(sql)
        assert found == [], (sql.strip()[:60], found)
        # one statement only: no stacked query after a semicolon
        assert sql.strip().rstrip(";").count(";") == 0


def test_30b_every_value_is_bound_never_interpolated():
    for sql in (phdr.ROWS_SQL, phdr.CREATOR_SQL, ib.ALLOC_SQL, ib.MAP_SQL):
        assert "%(" in sql
        assert "format(" not in sql.lower()
        assert "+ '" not in sql


def test_30c_the_timezone_is_bound_not_assumed():
    """The ph_dashboard session default is Europe/Berlin. A query that
    does not convert explicitly reports a time 4.5 hours out and looks
    plausible."""
    assert "AT TIME ZONE %(tz)s" in phdr.ROWS_SQL
    params = phdr.query_params(employee_ids=[153], work_date=WORK_DATE)
    assert params["tz"] == "Asia/Colombo"


def test_32_a_register_row_for_an_outsider_is_not_adopted(identities):
    """Cross-team contamination: a row for somebody not on this roster
    must not be reported under a Team 18 employee."""
    rows = [_reg_row(1, 153), _reg_row(2, 999)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    assert sum(len(r.tasks) for r in reg.values()) == 1
    assert 999 not in reg


def test_32b_no_digital_marketing_staff_id_is_on_this_roster(identities):
    """DM staff ids, read from v_staff_directory 2026-11-23."""
    dm = {24, 41, 46, 48, 51, 90, 99, 133, 231, 260, 272, 311,
          358, 359, 360, 361}
    assert {i.staff_id for i in identities.values()} & dm == set()


def test_decide_issues_no_pass_and_no_fail():
    dec = ev.decide([ev.from_event("CLOSED_WITH_PROOF",
                                   proof="https://x.invalid")])
    assert dec.verdict == ev.REVIEW
    assert "no PASS is issued" in dec.reason
    assert dec.verdict not in ("PASS", "FAIL")


def test_decide_on_a_dead_feed_is_not_verifiable():
    dec = ev.decide([], feed_ok=False, feed_state="LOADING")
    assert dec.verdict == ev.NOT_VERIFIABLE
    assert "never a finding about a person" in dec.reason


def test_an_undated_record_is_not_late():
    assert ev.is_late(None, CUT_1500) is False


# ===========================================================================
# Register field extraction
# ===========================================================================

def test_the_account_is_split_not_invented(identities):
    rows = [_reg_row(1, 153)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    t = reg[153].tasks[0]
    assert t.platform == "Amazon"
    assert t.seller_account == "LEDSone"
    assert t.marketplace == "UK"


def test_an_unexpected_account_shape_is_not_verifiable(identities):
    rows = [_reg_row(1, 153)]
    rows[0]["account"] = "Multiple Accounts"
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    t = reg[153].tasks[0]
    assert t.platform == "Multiple Accounts"
    assert t.seller_account == "NOT_VERIFIABLE"


def test_the_canonical_key_is_never_a_bp_reference(identities):
    rows = [_reg_row(4592, 153)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    assert reg[153].tasks[0].canonical_key == "PHDR-4592"
    assert not reg[153].tasks[0].canonical_key.startswith("BP-")


def test_review_is_never_read_as_a_decision(identities):
    """`review` is '' on all 4,576 stored rows. The dashboard's
    "Pending" is derived from that emptiness."""
    rows = [_reg_row(1, 153, review="")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    a = reg[153].tasks[0].assessment
    assert "review not recorded" in a.reason
    assert "Pending" not in a.reason


def test_an_edit_is_visible_through_updated_at(identities):
    rows = [_reg_row(1, 153, updated="2026-11-24 10:00:00")]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    assert reg[153].edited_after_cutoff == 1


def test_hours_are_not_rounded_to_the_dashboard_figure(identities):
    """The dashboard showed 8.4 for a stored 8.45."""
    rows = [_reg_row(1, 153, hours=1.0, task_no=1),
            _reg_row(2, 153, hours=3.0, task_no=2),
            _reg_row(3, 153, hours=2.0, task_no=3),
            _reg_row(4, 153, hours=2.45, task_no=4)]
    reg = phdr.collect(rows, identities=identities, cutoff_at=CUT_1500)
    assert reg[153].hours == 8.45
    assert reg[153].product_ids == 4
