"""Digital Marketing Escalation History: what escalates, and what must not.

All fixtures are synthetic - CLAUDE.md forbids committing staff names or
employee content. `MEMBER_X` stands in for a person.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_escalation as desc                 # noqa: E402
from collector import dm_workbook as dw                     # noqa: E402
from collector import escalation as esc                      # noqa: E402

HEADERS = list(dw.spec("Escalation History").headers)
IDX = {h: n for n, h in enumerate(HEADERS)}
WORK_DATE = "2026-01-02"
AT = "2026-01-02T15:00:00+05:30"


def facts(**kw) -> desc.EmployeeFacts:
    base = dict(staff_id=1, employee="MEMBER_X", feed="READ_OK")
    base.update(kw)
    return desc.EmployeeFacts(**base)


def triggers(rows) -> list:
    return [r[IDX["Trigger"]] for r in rows]


def only(rows, trigger):
    hit = [r for r in rows if r[IDX["Trigger"]] == trigger]
    assert len(hit) == 1, (trigger, triggers(rows))
    return hit[0]


# --------------------------------------------------------------------------
# the two hard prohibitions
# --------------------------------------------------------------------------

def test_a_missing_dm_dashboard_eod_never_escalates():
    """MD-064's 15:00 is the MY WORK deadline.

    No DM Dashboard submission deadline is approved by anybody, and these
    reports are observed arriving in the evening. Escalating this would
    invent a deadline and then report people for breaking it.
    """
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(tasks_in_scope=5, eod_state="NOT_SUBMITTED")])
    assert "MISSING_DM_DASHBOARD_EOD" not in triggers(rows)
    assert not any("deadline" in str(r[IDX["Reason"]]).lower() for r in rows)


def test_the_refusal_to_escalate_it_is_recorded_not_silent():
    """A reviewer must be able to see the decision was made."""
    out = desc.refusals([facts(eod_state="NOT_SUBMITTED")])
    assert [x["would_have_been"] for x in out] == ["MISSING_DM_DASHBOARD_EOD"]
    assert "no DM Dashboard EOD submission deadline is approved" \
        in out[0]["refused_because"]


def test_no_update_is_reported_as_absent_never_as_late():
    """No reliable per-task edit timestamp exists: column B is the feed's
    build stamp and person_board_event ingestion is stale. So the absence
    of an update is reportable; its lateness is not."""
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(tasks_in_scope=3, no_update=3)]),
               desc.T_NO_UPDATE)
    reason = str(row[IDX["Reason"]])
    assert "NOT VERIFIABLE" in reason
    assert "ABSENT" in reason
    assert "late" not in reason.lower() or "never a late one" in reason


# --------------------------------------------------------------------------
# a mapping gap is not a source failure
# --------------------------------------------------------------------------

def test_an_unconfigured_sheet_is_refused_not_escalated():
    """Fifteen unmapped employees would otherwise put fifteen rows on this
    tab every day and bury the exceptions that are about work."""
    rows = desc.rows(HEADERS, WORK_DATE, AT, [facts(feed="NO_SHEET")])
    assert rows == []
    out = desc.refusals([facts(feed="NO_SHEET")])
    assert [x["would_have_been"] for x in out] == ["NO_MY_WORK_SHEET"]


def test_a_sheet_that_exists_and_failed_to_read_does_escalate():
    """Distinct from the above: this person's sheet broke today."""
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(feed="READ_LOADING")]),
               desc.T_SOURCE_FAILURE)
    assert "never a finding about a person" in str(row[IDX["Reason"]])


def test_nothing_else_is_judged_from_a_sheet_that_did_not_read():
    """A failed read cannot support a claim about updates or proof."""
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(feed="LAYOUT_CHANGED", no_update=9, blocked=2,
                            claimed=5, with_proof=0)])
    assert triggers(rows) == [desc.T_SOURCE_FAILURE]


# --------------------------------------------------------------------------
# no recipient is ever invented
# --------------------------------------------------------------------------

def test_no_escalation_is_ever_addressed_to_a_person():
    """DM has send_enabled false, approved_by null and NO tiers. A real
    name here would be a judgement nobody approved sending."""
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(tasks_in_scope=9, blocked=1, no_update=1,
                            claimed=4, with_proof=1, held=3,
                            not_on_sheet=2)])
    assert rows
    for r in rows:
        assert r[IDX["Recipient"]] == "NOT_APPROVED"
        assert r[IDX["Tier"]] == 0
        assert r[IDX["State"]] == esc.SUPPRESSED_UNAPPROVED
        assert "send_enabled false" in str(r[IDX["Blocker"]])


def test_the_reviewer_columns_are_left_blank_not_guessed():
    row = only(desc.rows(HEADERS, WORK_DATE, AT, [facts(blocked=1)]),
               desc.T_BLOCKED)
    for h in ("Employee Completion Review", "Proof Verified", "Reviewed By",
              "Reviewed At", "Review Note", "Acknowledged At", "Resolved At"):
        assert row[IDX[h]] == "", h


def test_every_row_matches_the_published_column_count():
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(held=1, blocked=1, claimed=2, with_proof=0)])
    assert rows
    assert all(len(r) == len(HEADERS) for r in rows)


# --------------------------------------------------------------------------
# the duplicate guard
# --------------------------------------------------------------------------

def test_a_rerun_produces_the_same_escalation_id():
    """The guard the spec asks for. The id is built only from the CAUSE -
    work date, trigger, subject, tier - so a second 15:00 pass on the same
    day cannot double the tab. A timestamp in the key would break this."""
    a = desc.rows(HEADERS, WORK_DATE, "2026-01-02T15:00:00+05:30",
                  [facts(blocked=2)])
    b = desc.rows(HEADERS, WORK_DATE, "2026-01-02T15:31:07+05:30",
                  [facts(blocked=2)])
    assert a[0][IDX["Escalation ID"]] == b[0][IDX["Escalation ID"]]
    assert a[0][IDX["Created At"]] != b[0][IDX["Created At"]]


def test_a_different_trigger_or_person_gets_a_different_id():
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(staff_id=1, blocked=1, claimed=3, with_proof=0),
                      facts(staff_id=2, employee="MEMBER_Y", blocked=1)])
    ids = [r[IDX["Escalation ID"]] for r in rows]
    assert len(ids) == len(set(ids))


def test_a_different_work_date_gets_a_different_id():
    a = desc.rows(HEADERS, "2026-01-02", AT, [facts(blocked=1)])
    b = desc.rows(HEADERS, "2026-01-03", AT, [facts(blocked=1)])
    assert a[0][IDX["Escalation ID"]] != b[0][IDX["Escalation ID"]]


# --------------------------------------------------------------------------
# the supported exceptions
# --------------------------------------------------------------------------

def test_gate_held_tasks_escalate_as_a_delivery_failure_not_a_workload():
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(held=65, held_refs=["BP-1", "BP-2"])]),
               desc.T_GATE_HELD)
    reason = str(row[IDX["Reason"]])
    assert "65 task(s)" in reason
    assert "NOT the employee's workload" in reason
    assert "BP-1" in str(row[IDX["Task ID"]])


def test_a_db_and_sheet_disagreement_escalates_without_blaming_either():
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(not_on_sheet=2,
                                not_on_sheet_refs=["BP-9"])]),
               desc.T_SHEET_DB_DISAGREE)
    assert "neither alone settles it" in str(row[IDX["Reason"]])


def test_done_without_proof_counts_only_the_unproven():
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(claimed=22, with_proof=10)]),
               desc.T_DONE_NO_PROOF)
    assert "12 task(s)" in str(row[IDX["Reason"]])
    assert "not a disproved claim" in str(row[IDX["Reason"]])


def test_fully_proven_claims_raise_nothing():
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(claimed=5, with_proof=5)])
    assert desc.T_DONE_NO_PROOF not in triggers(rows)


def test_an_unresolved_identity_escalates_and_names_why_not_fuzzy():
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(eod_source="IDENTITY_UNRESOLVED")]),
               desc.T_IDENTITY_UNRESOLVED)
    assert "two different people" in str(row[IDX["Reason"]])


def test_an_unavailable_dashboard_is_a_source_fault_not_a_missing_eod():
    row = only(desc.rows(HEADERS, WORK_DATE, AT,
                         [facts(eod_state="SOURCE_UNAVAILABLE")]),
               desc.T_SOURCE_FAILURE)
    assert "not a report that they filed nothing" in str(row[IDX["Reason"]])


def test_a_clean_day_raises_nothing():
    rows = desc.rows(HEADERS, WORK_DATE, AT,
                     [facts(tasks_in_scope=4, claimed=4, with_proof=4,
                            eod_state="SUBMITTED")])
    assert rows == []
