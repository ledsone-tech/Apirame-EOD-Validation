"""TC01-TC20 for the single 09:00 scheduler change request.

The change makes one 09:00 run do two things for two different business
dates: yesterday's EOD and today's assignment QA. Almost every way that
can go wrong is a date bug, so most of these tests are about which date a
number belongs to.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for sub in ("04_Build", "automation"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

from collector import eod_previous_day as epd              # noqa: E402
from collector import three_source_report as tsr           # noqa: E402
from collector import late_arrivals as la                  # noqa: E402


# --- TC01 previous working-day calculation --------------------------------

def test_tc01_previous_working_day():
    assert epd.previous_business_date("2026-11-26") == "2026-11-25"
    assert epd.previous_business_date("2026-11-25") == "2026-11-24"


def test_tc01b_it_agrees_with_the_helper_already_in_the_tree():
    """Reuse, not a second opinion: `late_arrivals.previous_workday` has
    been in production since the 09:00 sweep was added."""
    for d in ("2026-11-23", "2026-11-24", "2026-11-26", "2026-11-30"):
        assert epd.previous_business_date(d) == la.previous_workday(d)


# --- TC02 holiday and weekend handling ------------------------------------

def test_tc02_monday_steps_back_to_friday():
    assert epd.previous_business_date("2026-11-30") == "2026-11-27"


def test_tc02b_saturday_and_sunday_are_not_working_days():
    assert not epd.is_working_day("2026-11-28")      # Saturday
    assert not epd.is_working_day("2026-11-29")      # Sunday
    assert epd.is_working_day("2026-11-27")          # Friday


def test_tc02c_no_holiday_calendar_is_invented():
    """The system has no approved holiday calendar. An empty set is the
    honest representation; a guessed list of Sri Lankan holidays would be
    a second, unapproved opinion about which days work is owed on."""
    assert epd.HOLIDAYS == frozenset()


def test_tc02d_a_configured_holiday_is_stepped_over(monkeypatch):
    """The mechanism works the day a calendar IS approved."""
    monkeypatch.setattr(epd, "HOLIDAYS", frozenset({"2026-11-25"}))
    assert epd.previous_business_date("2026-11-26") == "2026-11-24"


def test_tc02e_an_impossible_calendar_raises_instead_of_looping(monkeypatch):
    """A calendar that declares everything a holiday is a configuration
    bug, and must say so rather than spin."""
    from datetime import date as _d, timedelta as _td
    start = _d(2026, 11, 26)
    every_day = frozenset((start - _td(days=n)).isoformat()
                          for n in range(1, 60))
    monkeypatch.setattr(epd, "HOLIDAYS", every_day)
    with pytest.raises(ValueError, match="HOLIDAYS"):
        epd.previous_business_date("2026-11-26")


# --- TC03 / TC04 the two business dates in one run ------------------------

def test_tc03_tc04_one_run_two_dates():
    run_date = "2026-11-26"
    assert epd.previous_business_date(run_date) == "2026-11-25"
    # Operation B's date is the run date itself, unchanged.
    assert run_date == "2026-11-26"


def test_tc04b_a_task_created_at_0900_belongs_to_its_own_date():
    """From the brief: a task created 09:00 on the 25th is a 25 Nov
    assignment, and its EOD reconciliation appears in the 26th's run."""
    created = "2026-11-25T09:00:00+05:30"
    assert created[:10] == "2026-11-25"
    assert epd.previous_business_date("2026-11-26") == created[:10]


# --- TC05 cutoff date anchoring -------------------------------------------

def test_tc05_cutoff_is_anchored_to_the_eod_work_date():
    """Not to the morning the run happens. This was a real defect: a run
    on the 26th stamped 2026-11-26T17:45 on a report about the 25th."""
    v, _ = epd.classify_timeliness(
        activities=4, submitted_at="2026-11-25 18:18:41",
        cutoff_at="2026-11-25T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.LATE


def test_tc05b_the_wrong_anchor_would_have_called_it_on_time():
    """Proof the anchor matters: against the 26th's cutoff, Yathushan's
    18:18 submission on the 25th looks early."""
    v, _ = epd.classify_timeliness(
        activities=4, submitted_at="2026-11-25 18:18:41",
        cutoff_at="2026-11-26T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.ON_TIME          # the bug's verdict, pinned deliberately


# --- TC06 a late EOD is still submitted -----------------------------------

def test_tc06_late_is_not_not_submitted():
    v, reason = epd.classify_timeliness(
        activities=4, submitted_at="2026-11-25 18:18:41",
        cutoff_at="2026-11-25T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.LATE
    assert v != epd.NOT_SUBMITTED
    assert "33 min" in reason


def test_tc06b_next_morning_backfill_is_late_not_absent():
    """staff 136 filed the 25th's EOD at 08:14 on the 26th."""
    v, reason = epd.classify_timeliness(
        activities=3, submitted_at="2026-11-26 08:14:36",
        cutoff_at="2026-11-25T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.LATE
    assert "later calendar day" in reason


def test_tc06c_an_outcome_with_a_late_eod_still_reports_submitted_yes():
    o = epd.EodOutcome(work_date="2026-11-25", employee="staff 356",
                       staff_id=356, activities=4, timeliness=epd.LATE)
    assert o.submitted == "YES"


def test_tc06d_on_time_is_on_time():
    v, _ = epd.classify_timeliness(
        activities=3, submitted_at="2026-11-25 17:34:07",
        cutoff_at="2026-11-25T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.ON_TIME


def test_tc06e_exactly_at_the_cutoff_is_on_time():
    v, _ = epd.classify_timeliness(
        activities=1, submitted_at="2026-11-25 17:45:00",
        cutoff_at="2026-11-25T17:45:00", now="2026-11-26T09:00:00")
    assert v == epd.ON_TIME


# --- TC07 missing EOD only after the cutoff -------------------------------

def test_tc07_an_empty_register_before_the_cutoff_is_not_a_finding():
    v, reason = epd.classify_timeliness(
        activities=0, submitted_at="", cutoff_at="2026-11-26T17:45:00",
        now="2026-11-26T09:00:00")
    assert v == epd.NOT_VERIFIABLE
    assert "has not passed" in reason


def test_tc07b_after_the_cutoff_an_empty_register_is_not_submitted():
    v, _ = epd.classify_timeliness(
        activities=0, submitted_at="", cutoff_at="2026-11-25T17:45:00",
        now="2026-11-26T09:00:00")
    assert v == epd.NOT_SUBMITTED


def test_tc07c_this_is_the_0_row_employee_on_2026_11_25():
    """staff 122 filed nothing for the 25th. Judged on the 26th that is a
    real NOT_SUBMITTED; judged at 09:00 on the 25th it would not be."""
    after, _ = epd.classify_timeliness(
        activities=0, cutoff_at="2026-11-25T17:45:00",
        submitted_at="", now="2026-11-26T09:00:00")
    during, _ = epd.classify_timeliness(
        activities=0, cutoff_at="2026-11-25T17:45:00",
        submitted_at="", now="2026-11-25T09:00:00")
    assert (after, during) == (epd.NOT_SUBMITTED, epd.NOT_VERIFIABLE)


# --- TC08 system-held task exclusion --------------------------------------

def test_tc08_a_system_closed_task_is_never_a_completion():
    assert epd.verified_completion(
        claim=False, proof_state="URL", proof_inspected="YES",
        review_stored="ok") == epd.REVIEW


def test_tc08c_a_held_task_is_not_the_employees_to_answer_for():
    """BP-444742 was accepted and closed by SEND_PERMIT in the same
    instant; Yathushan never saw it. It must not count against him."""
    skip, why = epd.excluded_from_employee(
        delivered=False, status="QUALITY_HOLD",
        note="send_permit KIND:GENERAL closed")
    assert skip and "quality hold" in why


def test_tc08d_an_undelivered_task_is_excluded_with_that_reason():
    skip, why = epd.excluded_from_employee(delivered=False, status="OPEN")
    assert skip and "never delivered" in why


def test_tc08e_a_delivered_open_task_is_the_employees_work():
    skip, why = epd.excluded_from_employee(delivered=True, status="OPEN")
    assert not skip and why == ""


@pytest.mark.parametrize("token", ["REJECTED", "WITHDRAWN", "SUPERSEDED",
                                   "SYNC_FAILED", "HELD"])
def test_tc08f_every_system_closure_token_excludes(token):
    skip, _ = epd.excluded_from_employee(delivered=True, status=token)
    assert skip


def test_tc08b_excluded_tasks_are_reported_not_counted_as_failures():
    o = epd.EodOutcome(work_date="2026-11-25", employee="x", staff_id=1,
                       assigned_actionable=15, excluded_not_employee_fault=3,
                       activities=4, timeliness=epd.LATE)
    assert "excluded as never delivered, held, rejected" in o.reason


# --- TC09 / TC10 the two lists, and no claimed match --------------------
#
# The brief originally asked for identifier-based assignment/EOD matching.
# It was built, run against the real 2026-11-25 data, and returned
# NO_IDENTIFIER for all twelve activities - because `daily_task` has no
# task reference column and not one employee typed a BP reference. The
# requester then said plainly that BP matching was not wanted: show the
# assigned tasks and the submitted EOD, and let a person judge.
#
# So the matcher was REMOVED rather than left returning zeroes that look
# like findings. These tests hold that decision in place.

def test_tc09_tc10_no_matching_api_remains_to_be_misread():
    assert not hasattr(epd, "match_activity")
    assert not hasattr(epd, "refs_in_text")
    assert not hasattr(epd, "MATCHED")


def test_tc10b_the_summary_carries_both_lists_instead():
    h = list(tsr.EOD_SUMMARY_HEADERS)
    assert "Assigned Tasks" in h
    assert "EOD Reported Work" in h
    assert "Assigned vs Reported" in h
    for gone in ("Matched", "Unmatched", "No Identifier"):
        assert gone not in h


def test_tc10c_assigned_tasks_lists_the_references_assigned():
    o = epd.EodOutcome(
        work_date="2026-11-25", employee="staff 356", staff_id=356,
        assigned_refs=["BP-479516", "BP-491390", "BP-479516"])
    assert o.assigned_tasks_cell == "BP-479516, BP-491390"


def test_tc10d_reported_work_is_numbered_as_the_employee_filed_it():
    o = epd.EodOutcome(
        work_date="2026-11-25", employee="staff 356", staff_id=356,
        reported_work=["changed images", "sent dimensions"])
    assert o.reported_work_cell == "1. changed images | 2. sent dimensions"


def test_tc10e_the_comparison_is_a_count_and_never_claims_a_match():
    o = epd.EodOutcome(
        work_date="2026-11-25", employee="staff 356", staff_id=356,
        assigned_actionable=15, activities=4)
    cell = o.assigned_vs_reported
    assert cell == "4 EOD line(s) for 15 assigned task(s)"
    assert "match" not in cell.lower()


def test_tc10f_nothing_filed_still_states_the_comparison():
    o = epd.EodOutcome(
        work_date="2026-11-25", employee="staff 122", staff_id=122,
        assigned_actionable=15, activities=0)
    assert o.assigned_vs_reported == "0 EOD line(s) for 15 assigned task(s)"


def test_tc10g_an_unavailable_register_is_not_comparable():
    o = epd.EodOutcome(
        work_date="2026-11-25", employee="staff 356", staff_id=356,
        assigned_actionable=15, activities=0,
        source_health="SOURCE_UNAVAILABLE")
    assert "NOT COMPARABLE" in o.assigned_vs_reported


# --- TC11 no unsupported verified-completion claims -----------------------

def test_tc11_a_claim_without_inspected_proof_stays_claimed():
    assert epd.verified_completion(
        claim=True, proof_state="NO_PROOF", proof_inspected="NO",
        review_stored="NOT_VERIFIABLE") == epd.CLAIMED


def test_tc11b_a_proof_link_alone_is_not_verification():
    assert epd.verified_completion(
        claim=True, proof_state="URL", proof_inspected="NO",
        review_stored="NOT_VERIFIABLE") == epd.CLAIMED


def test_tc11c_verified_needs_proof_inspected_and_review_stored():
    assert epd.verified_completion(
        claim=True, proof_state="URL", proof_inspected="YES",
        review_stored="reviewed by lead") == epd.VERIFIED


def test_tc11d_done_is_a_claim_not_evidence():
    assert epd.is_completion_claim("Done")
    assert not epd.is_completion_claim("In Progress")


def test_tc11e_no_score_pass_or_fail_is_ever_issued():
    for t in epd.TIMELINESS:
        o = epd.EodOutcome(work_date="d", employee="e", staff_id=1,
                           timeliness=t, activities=1)
        assert o.result in ("REVIEW", "BLOCKED")
    assert "PASS" not in tsr.EOD_SUMMARY.purpose.replace("no PASS", "")


# --- TC12 / TC13 / TC15 sheet history and idempotency ---------------------

def test_tc12_tc13_the_summary_key_is_one_row_per_employee_per_date():
    a = tsr.eod_summary_key("2026-11-25", 356)
    b = tsr.eod_summary_key("2026-11-25", 356)
    assert a == b == "2026-11-25:356"


def test_tc13b_different_dates_and_people_never_collide():
    keys = {tsr.eod_summary_key(d, s)
            for d in ("2026-11-24", "2026-11-25")
            for s in (85, 122, 136, 325, 356)}
    assert len(keys) == 10


def test_tc12b_the_summary_tab_keeps_every_work_date():
    assert tsr.EOD_SUMMARY.append_only is True


def test_tc15_the_summary_key_cannot_overwrite_a_0900_snapshot():
    """Different tabs, different key shapes. The 09:00 QA key carries its
    checkpoint; the EOD summary key carries only date and person."""
    assert tsr.QA_0900.key_column == "Snapshot Key"
    #: Since 2026-12-02 the EOD tab is one row per EMPLOYEE, so its key is
    #: date and person again; the per-card key moved to `EOD Card Detail`
    #: with the cards. The point of this test is unchanged: no two of the
    #: three tabs can key onto each other.
    assert tsr.EOD_SUMMARY.key_column == "Employee Key"
    assert tsr.EOD_CARD_DETAIL.key_column == "Card Key"
    assert len({tsr.QA_0900.key_column, tsr.EOD_SUMMARY.key_column,
                tsr.EOD_CARD_DETAIL.key_column}) == 3
    assert tsr.eod_card_key("2026-11-25", 356, 5131) != "2026-11-25:0900:356"
    assert tsr.eod_summary_key("2026-11-25", 356) != "2026-11-25:0900:356"


def test_tc15b_the_eod_summary_is_a_sixth_tab_not_a_replacement():
    assert tsr.TAB_TITLES[:5] == (
        "Three-Source 09-00 QA", "Three-Source 15-00 QA",
        "Three-Source Task Detail", "PH Daily Register Validation",
        "Three-Source Escalations")
    assert tsr.TAB_TITLES[5] == "EOD Summary"


# --- TC14 / TC20 summary accuracy, five employees -------------------------

def _the_real_25_nov_team():
    """The five employees as the sources actually reported 2026-11-25."""
    cut = "2026-11-25T17:45:00"
    rows = [
        ("staff 122", 122, 15, 0, ""),              # filed nothing
        ("staff 85", 85, 26, 3, "2026-11-25 17:34:07"),
        ("staff 325", 325, 19, 2, "2026-11-25 17:43:10"),
        ("staff 136", 136, 49, 3, "2026-11-26 08:14:36"),
        ("staff 356", 356, 15, 4, "2026-11-25 18:18:41"),
    ]
    out = []
    for name, sid, assigned, acts, sub in rows:
        v, why = epd.classify_timeliness(
            activities=acts, submitted_at=sub, cutoff_at=cut,
            now="2026-11-26T09:00:00")
        out.append(epd.EodOutcome(
            work_date="2026-11-25", employee=name, staff_id=sid,
            assigned_actionable=assigned, activities=acts, submitted_at=sub,
            cutoff_at=cut, timeliness=v, timeliness_reason=why,
            claimed_done=acts, verified_done=0,
            missing_proof=acts if sid != 325 else 0,
            assigned_refs=[f"BP-{sid}000{n}" for n in range(assigned)],
            reported_work=[f"line {n}" for n in range(1, acts + 1)]))
    return out


def test_tc14_tc20_the_five_employee_summary_is_accurate():
    t = epd.team_totals(_the_real_25_nov_team())
    assert t["employees"] == 5
    assert t["submitted"] == 4
    assert t["not_submitted"] == 1
    assert t["on_time"] == 2                 # 17:34 and 17:43
    assert t["late"] == 2                    # 18:18 and next-morning 08:14
    assert t["not_verifiable"] == 0
    assert t["activities"] == 12
    assert "matched" not in t, "no match counter should survive"
    assert t["claimed_done"] == 12
    assert t["verified_done"] == 0
    assert t["missing_proof"] == 10           # only staff 325's 2 had proof


def test_tc20b_every_employee_gets_a_row_even_with_nothing_filed():
    rows = [tsr.eod_summary_row(o, validated_at="2026-11-26T09:00:00",
                                basis="RETROSPECTIVE")
            for o in _the_real_25_nov_team()]
    assert len(rows) == 5
    assert all(len(r) == len(tsr.EOD_SUMMARY_HEADERS) for r in rows)
    absent = [r for r in rows if r[3] == 122][0]
    i = list(tsr.EOD_SUMMARY_HEADERS)
    assert absent[i.index("EOD Submitted")] == "NO"
    assert absent[i.index("Timeliness")] == epd.NOT_SUBMITTED


def test_tc20c_yathushan_is_submitted_late_and_unverified():
    y = [o for o in _the_real_25_nov_team() if o.staff_id == 356][0]
    assert y.submitted == "YES"               # never NOT_SUBMITTED
    assert y.timeliness == epd.LATE
    assert y.verified_done == 0
    assert y.activities == 4


# --- TC17 source unavailable ---------------------------------------------

def test_tc17_an_unavailable_register_is_not_a_non_submission():
    v, reason = epd.classify_timeliness(
        activities=0, submitted_at="", cutoff_at="2026-11-25T17:45:00",
        source_ok=False, now="2026-11-26T09:00:00")
    assert v == epd.NOT_VERIFIABLE
    assert "did not answer" in reason


def test_tc17b_an_unhealthy_source_blocks_the_result():
    o = epd.EodOutcome(work_date="d", employee="e", staff_id=1,
                       activities=3, timeliness=epd.ON_TIME,
                       source_health="SOURCE_UNAVAILABLE")
    assert o.result == "BLOCKED"


# --- TC16 one scheduler, no duplicate 09:00 execution --------------------

LAUNCHER = ROOT / "automation" / "run_daily_0900_validation.cmd"
INSTALLER = ROOT / "automation" / "install_daily_0900_validation_task.ps1"
PILOT = ROOT / "config" / "team18_pilot.json"


def test_tc16_the_launcher_runs_both_operations_in_one_task():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert "run_live_checkpoint_hidden.vbs\" 0900" in src      # operation B
    assert "--eod-previous-day" in src                          # operation A
    assert "--live" in src


def test_tc16b_the_launcher_runs_them_sequentially_b_then_a():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert src.index("run_live_checkpoint_hidden.vbs") < \
        src.index("--eod-previous-day"), "B must be read closest to 09:00"


def test_tc16c_the_launcher_does_not_force():
    """--force must not be the normal scheduled path. The cutoff is
    anchored to the work date, so yesterday needs no forcing.

    Comments are allowed to mention it - and do, to say why it is absent -
    so this looks at the executable lines only."""
    commands = [ln for ln in LAUNCHER.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.strip().upper().startswith("REM")]
    assert commands, "the launcher has no executable lines"
    assert not any("--force" in ln for ln in commands)


def test_tc16d_both_exit_codes_are_logged_and_propagated():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert "RC_B" in src and "RC_A" in src
    assert "exit /b %RC%" in src


def test_tc16e_the_installer_refuses_a_second_0900_writer():
    src = INSTALLER.read_text(encoding="utf-8")
    assert "Team18_Assignment_QA_0900" in src
    assert "DisableOldQa0900" in src
    assert "Team18_EOD_Reconciliation" in src


def test_tc16e2_the_1755_job_may_coexist_but_not_in_the_same_minute():
    """The owner reversed the retire-it instruction on 2026-11-26, so the
    17:55 job being active is no longer a refusal. The hazard it was
    guarding stays guarded: two writers in one minute against a per-minute
    per-user quota."""
    src = INSTALLER.read_text(encoding="utf-8")
    assert "$eodAt -contains $block.run_at" in src,         "the same-minute check is the whole remaining gate"
    assert "coexistence OK" in src
    assert "fires in the same minute" in src


def test_tc16e3_the_overwrite_between_the_two_jobs_is_stated_not_hidden():
    """Both jobs assess the same work date and EOD Summary has no
    checkpoint in its key, so the morning row replaces the evening one.
    That is a choice, and a choice has to be written down."""
    src = INSTALLER.read_text(encoding="utf-8")
    assert "REPLACES" in src
    cfg = json.loads(PILOT.read_text(encoding="utf-8"))
    note = cfg["daily_0900_validation"]["_coexists_with"]
    assert "REPLACES" in note and "Timeliness" in note
    assert "_replaces" not in cfg["daily_0900_validation"],         "it no longer replaces the 17:55 job; the key would lie"


def test_tc16f_activation_is_gated_on_a_recorded_approval():
    src = INSTALLER.read_text(encoding="utf-8")
    assert "approved_by" in src and "approved_at" in src
    assert "ACTIVATION BLOCKED" in src


def test_tc16g_the_schedule_now_carries_a_recorded_approval():
    """Updated deliberately on 2026-11-26, as the previous version of this
    test asked. It used to pin `approved_by == ""` because activation was
    blocked; the account owner has since named Apirame as approver, so what
    is pinned now is that the trail is REAL - a name and a parseable
    timestamp, not a placeholder that would let the gate pass on nothing."""
    from datetime import datetime
    cfg = json.loads(PILOT.read_text(encoding="utf-8"))
    block = cfg["daily_0900_validation"]
    assert block["run_at"] == "09:00"
    assert block["approved_by"].strip(), "a blank approver is not approval"
    assert block["approved_by"].lower() not in (
        "tbd", "pending", "n/a", "none", "unknown", "someone")
    stamp = datetime.fromisoformat(block["approved_at"])
    assert stamp.tzinfo is not None, "an approval time without a zone is not a time"


def test_tc16g2_approving_the_0900_job_did_not_grant_the_pending_signoff():
    """Two different approvals. The 09:00 scheduling is recorded; Suman's
    management sign-off on the 17:45/17:55 reconciliation is not, and one
    must never be quietly read as the other."""
    cfg = json.loads(PILOT.read_text(encoding="utf-8"))
    assert cfg["reconciliation_checkpoint"]["management_signoff"] == "PENDING"
    assert "PENDING" in cfg["daily_0900_validation"]["_approval_status"]


def test_tc16h_the_privileged_role_exception_is_not_hidden():
    src = INSTALLER.read_text(encoding="utf-8")
    assert "PRIVILEGED ROLE" in src
    assert "ph_pgsql" in src


# --- TC19 DM isolation ----------------------------------------------------

def test_tc19_this_change_touches_no_dm_module():
    src = (ROOT / "04_Build" / "collector" / "eod_previous_day.py").read_text(
        encoding="utf-8")
    assert "dm_" not in src and "dilaksi" not in src.lower()


def test_tc19b_the_new_tab_is_not_in_the_dm_workbook():
    from collector import dm_workbook as dw                # noqa: E402
    assert "EOD Summary" not in [t.title for t in dw.TABS]
    assert "EOD Summary" not in dw.TAB_TITLES


# --- date/time parsing robustness ----------------------------------------

@pytest.mark.parametrize("bad", ["", None, "not a date", "2026-13-45"])
def test_unparseable_times_never_crash_the_classifier(bad):
    v, _ = epd.classify_timeliness(
        activities=2, submitted_at=bad, cutoff_at="2026-11-25T17:45:00",
        now="2026-11-26T09:00:00")
    assert v == epd.NOT_VERIFIABLE


def test_a_tz_aware_submission_compares_with_a_naive_cutoff():
    """The sources disagree: daily_task gives naive timestamps, the
    checkpoint config gives tz-aware ones. Mixing them raised TypeError."""
    v, _ = epd.classify_timeliness(
        activities=4, submitted_at="2026-11-25T18:18:41+05:30",
        cutoff_at="2026-11-25T17:45:00+05:30",
        now=datetime(2026, 11, 26, 9, 0))
    assert v == epd.LATE


# --- the EOD Summary tab's placement and formatting ----------------------

STYLER = ROOT / "automation" / "style_eod_summary_tab.py"


def test_the_summary_sits_beside_the_eod_tab_not_at_the_far_right():
    """A lead opens 15-00 EOD Validation for EOD; a summary of the
    previous day's EOD belongs next to it, not behind 30 archive tabs."""
    src = STYLER.read_text(encoding="utf-8")
    assert 'NEIGHBOUR = "15-00 EOD Validation"' in src
    assert 'sheets[NEIGHBOUR]["properties"]["index"] + 1' in src


def _styler():
    import importlib.util
    spec = importlib.util.spec_from_file_location("styler", STYLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_styler_deletes_before_it_adds():
    """Conditional formats and bands are additive, so applying twice must
    replace rather than stack - stacked rules are invisible in the UI and
    impossible to reason about later.

    Checked on the generated request list, not on the source text: the
    helper that builds an add-rule is defined above the function that
    emits the deletes, so textual order proves nothing.
    """
    mod = _styler()
    reqs = mod.build_requests(sheet_id=1, index_now=34, want_index=4,
                              rows=500, n_rules=7, n_bands=1)
    kinds = [next(iter(r)) for r in reqs]
    assert kinds.count("deleteConditionalFormatRule") == 7, \
        "one delete per existing rule, or the old ones survive"
    first_add = kinds.index("addConditionalFormatRule")
    last_delete = max(i for i, k in enumerate(kinds)
                      if k == "deleteConditionalFormatRule")
    assert last_delete < first_add


def test_a_second_run_leaves_the_same_number_of_rules():
    """Seven value-colour rules, however many times it is applied."""
    mod = _styler()
    fresh = mod.build_requests(sheet_id=1, index_now=34, want_index=4,
                               rows=500, n_rules=0, n_bands=0)
    again = mod.build_requests(sheet_id=1, index_now=4, want_index=4,
                               rows=500, n_rules=7, n_bands=1)
    adds = lambda rs: sum(1 for r in rs                    # noqa: E731
                          if "addConditionalFormatRule" in r)
    #: 13 since the 2026-12-02 employee-wise layout: 4 timeliness
    #: + 3 submission + 3 evidence + 2 validation result + 1 missing
    #: proof. Pinned deliberately, so adding a rule without meaning to
    #: fails here.
    assert adds(fresh) == adds(again) == 13


def test_moving_is_skipped_when_it_is_already_in_place():
    """No pointless index write on a tab that has not moved."""
    mod = _styler()
    settled = mod.build_requests(sheet_id=1, index_now=4, want_index=4,
                                 rows=500, n_rules=0, n_bands=0)
    assert not any(r.get("updateSheetProperties", {})
                   .get("fields") == "index" for r in settled)


def test_the_styler_only_ever_touches_its_own_tab():
    src = STYLER.read_text(encoding="utf-8")
    assert "TAB = tsr.EOD_SUMMARY.title" in src
    # every range is built from the one sheet_id it looked up by title
    assert src.count('sheets[TAB]') >= 1


def test_the_header_uses_the_workbooks_own_palette():
    """#37474F on white is what style_three_source_columns already uses
    for row 4 of the live tabs."""
    src = STYLER.read_text(encoding="utf-8")
    assert 'HEADER_BG = "#37474F"' in src
    assert 'HEADER_FG = "#FFFFFF"' in src


def test_the_meaningful_columns_are_coloured_by_value():
    """Every state the tab can show has a colour rule, and the rules are
    built from the vocabulary module - not from strings retyped here.

    Asserted on the generated REQUESTS, not on the source text. The old
    version of this test searched the file for `"ON_TIME"` and passed on
    a stale docstring for the layout that had just been replaced, so it
    was green while four of the five columns it names were gone.
    """
    import importlib.util
    from collector import eod_employee_summary as ees

    spec = importlib.util.spec_from_file_location("styler", STYLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    reqs = mod.build_requests(sheet_id=1, index_now=4, want_index=4,
                              rows=500, n_rules=0, n_bands=0)

    col = {h: i for i, h in enumerate(tsr.EOD_SUMMARY.headers)}
    coloured: dict = {}
    for r in reqs:
        rule = r.get("addConditionalFormatRule", {}).get("rule")
        if not rule:
            continue
        c = rule["ranges"][0]["startColumnIndex"]
        cond = rule["booleanRule"]["condition"]
        coloured.setdefault(c, set()).add(
            cond["values"][0]["userEnteredValue"])

    assert coloured[col["Timeliness"]] == set(ees.TIMELINESS)
    assert coloured[col["EOD Submission Status"]] == set(ees.SUBMISSION_STATES)
    assert coloured[col["Evidence Verification"]] == set(ees.EVIDENCE_STATES)
    #: REVIEW and NOT VERIFIED only. PASS and FAIL are unreachable, so
    #: colouring them would promise a verdict this system cannot issue.
    assert coloured[col["Validation Result"]] == {ees.REVIEW,
                                                 ees.NOT_VERIFIED}
    assert ees.PASS not in coloured[col["Validation Result"]]
    assert ees.FAIL not in coloured[col["Validation Result"]]
    #: A count column is coloured by number, never by listing its values.
    assert coloured[col["Missing Proof Count"]] == {"0"}


def test_every_width_names_a_real_column():
    """A typo in a width key would silently format nothing."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("styler", STYLER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert set(mod.WIDTHS) <= set(tsr.EOD_SUMMARY.headers)
    assert set(mod.WIDTHS) == set(tsr.EOD_SUMMARY.headers), \
        "every column should get a deliberate width"
    widest = max(mod.WIDTHS, key=lambda k: mod.WIDTHS[k])
    assert widest == "Work Summary", (
        "the employee's own answer to 'what did you do?' is what the tab "
        "exists to show, so it gets the most room - every card they "
        "filed, aggregated, since the 2026-12-02 layout")


# --- matching on listing ids, which is what both systems carry -----------
#
# Found 2026-11-26 by looking at the data instead of the schema:
# `daily_task.ids` is a jsonb array of listing ids, and the queue row's
# Instructions field lists the listings a task covers. Yathushan's EOD
# carried 313959795509 and 313160284749; his assigned BP-479516 named
# both. That is an exact join - no prose, no guessing.

def test_listing_ids_finds_ebay_items_and_asins():
    assert epd.listing_ids("reviewed 313959795509") == {"313959795509"}
    assert epd.listing_ids("B0GR9445PS") == {"B0GR9445PS"}
    assert epd.listing_ids("a 5056756302160 and B08THGV6L8") == {
        "5056756302160", "B08THGV6L8"}, "13-digit EANs are real ids too"
    assert epd.listing_ids("14872957157754") == {"14872957157754"}


def test_listing_ids_ignores_short_numbers_and_prose():
    assert epd.listing_ids("3 listings, 2026-11-25, 17:45") == set()
    assert epd.listing_ids("6.75 hours, 4 tasks, 153") == set()
    assert epd.listing_ids("") == set()
    assert epd.listing_ids(None) == set()


def test_listing_ids_walks_lists():
    assert epd.listing_ids(["313959795509", "B0GR9445PS"]) == {
        "313959795509", "B0GR9445PS"}


def test_yathushans_real_eod_matches_his_real_assigned_task():
    """The exact 2026-11-25 case, end to end."""
    assigned = {"BP-479516": "Sunsone eBay - Review 3 listings "
                             "313160284749 313959795509 313989958835"}
    covers = epd.coverage(assigned, ["313959795509", "313160284749",
                                     "162824277222", "B0GR9445PS"])
    assert len(covers) == 1
    c = covers[0]
    assert c.reported == {"313959795509", "313160284749"}
    assert c.missing == {"313989958835"}
    assert c.state == epd.PARTIAL


def test_a_fully_reported_task_is_covered():
    assigned = {"BP-1": "do 111111111111 and 222222222222"}
    covers = epd.coverage(assigned, ["111111111111", "222222222222"])
    assert covers[0].state == epd.COVERED
    assert "all 2 listing(s) reported" in covers[0].describe()


def test_a_task_with_no_listing_id_is_skipped_not_failed():
    """Nothing to match on is not evidence of nothing done."""
    assert epd.coverage({"BP-1": "Review the account"}, ["313959795509"]) == []


def test_spare_eod_listings_are_reported_separately():
    covers = epd.coverage({"BP-1": "do 111111111111"}, ["111111111111",
                                                        "999999999999"])
    v = epd.match_verdict(covers, ["111111111111", "999999999999"],
                          covers[0].reported)
    assert "1 EOD listing(s) match no assigned task: 999999999999" in v


# --- the scope the queue row states, versus the ids pasted into it -------

def test_stated_scope_reads_the_tasks_own_wording():
    assert epd.stated_scope("Review all 3 listings with no sales") == 3
    assert epd.stated_scope("3/3 listings reviewed") == 3
    assert epd.stated_scope("Sunsone eBay - Optimize 3 No-Sales Listings") == 3
    assert epd.stated_scope("no number here") is None


def test_the_real_queue_row_disagrees_with_itself_and_says_so():
    """BP-479516's Instructions paste eleven candidate ids while its
    title and acceptance criteria both say three. Reporting '2 of 10'
    would look precise and be wrong, so the row is called unclear."""
    text = ("Sunsone eBay - Review & Optimize 3 No-Sales Listings "
            "313160284749 313959795509 313989958835 314364198291 "
            "314419061257 314761589232 314788375821 314850178592 "
            "318027679589 318362675124 Review all 3 listings")
    c = epd.coverage({"BP-479516": text},
                     ["313959795509", "313160284749"])[0]
    assert c.scope_is_ambiguous
    d = c.describe()
    assert "SCOPE UNCLEAR IN THE QUEUE ROW" in d
    assert "313160284749, 313959795509" in d
    assert "2 of 10" not in d, "never assert a denominator we cannot defend"


def test_an_unambiguous_task_reports_a_plain_fraction():
    text = "Review all 2 listings 111111111111 222222222222"
    c = epd.coverage({"BP-1": text}, ["111111111111"])[0]
    assert not c.scope_is_ambiguous
    assert "1 of 2 listing(s) reported" in c.describe()
    assert "missing 222222222222" in c.describe()


# --- the per-person match state ------------------------------------------

def test_match_state_tokens_are_the_four_we_colour():
    o = epd.EodOutcome(work_date="d", employee="e", staff_id=1, activities=0,
                       assigned_actionable=15)
    assert o.match_state == epd.NOT_REPORTED
    o2 = epd.EodOutcome(work_date="d", employee="e", staff_id=1,
                        activities=2, source_health="SOURCE_UNAVAILABLE")
    assert o2.match_state == epd.NOT_VERIFIABLE


def test_nothing_filed_states_it_plainly():
    o = epd.EodOutcome(work_date="d", employee="e", staff_id=1,
                       activities=0, assigned_actionable=15)
    assert o.match_result == ("nothing filed, so none of 15 assigned "
                              "task(s) is evidenced")


def test_the_runner_reads_the_queue_columns_the_ids_live_in():
    """The defect: _read_queue never read Instructions, Deliverable or
    Acceptance Criteria, so every task looked like it named no listing."""
    src = (ROOT / "automation" / "run_three_source_checkpoint.py").read_text(
        encoding="utf-8")
    for col in ('idx("Instructions")', 'idx("Deliverable")',
                'idx("Acceptance Criteria")'):
        assert col in src
    assert '"instructions": cell(i_inst)' in src
