"""
"New Assignments Today" - the ten cases.

The column used to be a hardcoded 0 (`checks_0900_mywork.py`, the line that
said "Reporting 0 would be a claim" and then reported 0). These tests pin
the corrected behaviour: the number comes from the database, and when the
database has not been consulted the column says NOT_VERIFIABLE rather than
printing a zero that reads as a measurement.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import assignment_facts as af      # noqa: E402
from collector import checks_0900_mywork as chk    # noqa: E402
from collector import mywork_sheet as mw           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
CUTOFF = datetime.combine(datetime(2026, 11, 16).date(), time(9, 0),
                          tzinfo=SL)

HEADER = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,🔗 Details,"
          "When,Status,✏️ MY NOTE,🔗 PROOF LINK,,,,,")


def sheet(*refs, staff_id=325, employee="Jathisha", loading=False,
          source="from the PH bot"):
    if loading:
        return mw.parse_csv("✏️ MY UPDATE,Loading...,", staff_id=staff_id,
                            employee=employee, source_sheet_id="S")
    body = [f",09:22 · 16 Nov,{r},YELLOW 🟡 NEEDS TO BE DONE,{source},"
            f"Do it,l,❗ TODAY,👉 YOUR TURN,,,,,,," for r in refs]
    text = "\n".join(["pre,,,,,,,,,,,,,,,"] * 3 + [HEADER]
                     + (body or [""]))
    return mw.parse_csv(text, staff_id=staff_id, employee=employee,
                        source_sheet_id="S")


def facts(**over):
    base = {"staff_id": 325, "created_today_raw": 0, "new_today": 0,
            "new_before_0900": 0, "new_after_0900": 0,
            "held_by_gate_today": 0, "open_from_earlier_days": 0}
    base.update(over)
    return af.from_rows([base])


def check(sh, f=None):
    return chk.check_employee(sh, snapshot_at=CUTOFF, assignment_facts=f)


# ===========================================================================
# The regression: a zero must never be invented
# ===========================================================================

def test_without_database_counts_the_column_says_not_verifiable():
    r = check(sheet("BP-1"))
    assert r.assignment_verification == af.NOT_VERIFIABLE
    assert r.as_row("2026-11-16", "x")["New Assignments Today"] \
        == af.NOT_VERIFIABLE
    assert r.as_detail_row("2026-11-16", "x")["New Assignments Today"] \
        == af.NOT_VERIFIABLE


def test_the_old_hardcoded_zero_is_gone():
    """A bare 0 in that column would be the original bug."""
    r = check(sheet("BP-1"))
    assert r.as_row("2026-11-16", "x")["New Assignments Today"] != 0
    assert r.as_detail_row("2026-11-16", "x")["New Assignments Today"] != 0


def test_with_database_counts_the_column_is_a_number():
    r = check(sheet("BP-1"), facts(new_today=2, new_before_0900=2))
    assert r.assignment_verification == af.VERIFIED
    assert r.as_row("2026-11-16", "x")["New Assignments Today"] == 2
    assert r.as_detail_row("2026-11-16", "x")["New Assignments Today"] == 2


# ===========================================================================
# 1. No genuinely new assignments
# ===========================================================================

def test_a_real_zero_is_reported_as_a_real_zero():
    r = check(sheet("BP-1", "BP-2"), facts(new_today=0))
    assert r.new_today == 0
    assert r.assignment_verification == af.VERIFIED
    assert r.simple_answer == "NO NEW TASK - has older work"
    assert "no new task today" in r.plain_english
    assert "2 open" in r.plain_english


def test_no_new_task_and_no_actionable_work_is_distinguished():
    """A feed that rendered but holds only notices: nothing of their own.

    A feed with no BP rows at all is treated as unreadable rather than as
    "no tasks", on purpose: an empty render is more often a broken feed
    than a genuinely empty workload, and over-caution never accuses anyone.
    """
    sh = sheet("BP-1", source="your team's tasks to check")
    r = check(sh, facts(new_today=0))
    assert r.result == chk.NO_ACTIONABLE_WORK
    assert r.simple_answer == "NO TASK AT ALL"
    assert "belong to their team members" in r.reason


def test_a_feed_with_no_bp_rows_is_unreadable_not_empty_handed():
    r = check(sheet(), facts(new_today=0))
    assert r.result == chk.SOURCE_UNAVAILABLE


# ===========================================================================
# 2 and 3. Before and after 09:00
# ===========================================================================

def test_a_new_task_before_0900_is_reported_as_such():
    r = check(sheet("BP-1"), facts(new_today=1, new_before_0900=1))
    assert r.simple_answer == "NEW TASK BY 09:00 (1)"
    assert "given before 09:00" in r.plain_english


def test_a_new_task_after_0900_does_not_count_as_by_0900():
    r = check(sheet("BP-1"), facts(new_today=1, new_after_0900=1))
    assert r.new_before_0900 == 0
    assert r.simple_answer != "NEW TASK BY 09:00 (1)"
    assert "after 09:00" in r.plain_english


def test_both_sides_of_the_cutoff_are_shown_separately():
    r = check(sheet("BP-1"),
              facts(new_today=3, new_before_0900=1, new_after_0900=2))
    assert r.as_row("2026-11-16", "x")["New Assignments Today"] == 3
    row = r.as_detail_row("2026-11-16", "x")
    assert row["New By 09:00"] == 1
    assert row["New After 09:00"] == 2
    assert row["New Assignments Today"] == 3


# ===========================================================================
# 4. Reassignment is not tracked
# ===========================================================================

def test_reassignment_is_always_not_verifiable():
    """person_board_event.action has no ASSIGNED or REASSIGNED value."""
    assert af.unknown(325).reassigned_today == af.NOT_VERIFIABLE
    assert af.AssignmentFacts(staff_id=1).reassigned_today \
        == af.NOT_VERIFIABLE


# ===========================================================================
# 5. A lead's oversight rows are not their own assignments
# ===========================================================================

def test_oversight_rows_do_not_inflate_the_open_count():
    own = sheet("BP-1", staff_id=136, employee="Utharsika")
    mixed = sheet("BP-1", "BP-2", staff_id=136, employee="Utharsika",
                  source="your team's tasks to check")
    assert check(own).open_actionable == 1
    assert check(mixed).open_actionable == 0
    assert check(mixed).team_oversight == 2


def test_the_database_count_is_per_owner_not_per_visible_row():
    """The lead sees members' tasks; the count is still hers alone."""
    sh = sheet("BP-1", "BP-2", staff_id=136, employee="Utharsika",
               source="your team's tasks to check")
    r = check(sh, facts(staff_id=136, new_today=0))
    assert r.new_today == 0
    assert r.assignment_verification == af.VERIFIED


# ===========================================================================
# 6. Missing timestamps
# ===========================================================================

def test_a_person_absent_from_the_database_result_is_not_verifiable():
    r = check(sheet("BP-1"), facts(staff_id=999))      # a different person
    assert r.assignment_verification == af.NOT_VERIFIABLE
    assert r.simple_answer == "NOT CHECKED - no assignment record"


def test_the_feed_refresh_time_is_never_used_as_an_assignment_time():
    sh = sheet("BP-1")
    assert sh.feed_refreshed_raw == "09:22 · 16 Nov"
    for t in sh.tasks:
        assert t.update_at is None
        assert not t.update_time_verifiable


# ===========================================================================
# 7. Abinayaa's feed unavailable
# ===========================================================================

def test_a_down_feed_still_reports_what_the_database_gave_them():
    """The worst case: given work they cannot see."""
    r = check(sheet(loading=True, staff_id=122, employee="Abinayaa"),
              facts(staff_id=122, new_today=1, new_before_0900=1))
    assert r.result == chk.SOURCE_UNAVAILABLE
    assert r.simple_answer == "TASK GIVEN BUT UNSEEN (1)"
    assert "CANNOT SEE" in r.plain_english
    assert "ASSIGNED_BUT_UNSEEN" in [f["code"] for f in r.findings]


def test_a_down_feed_with_no_new_task_says_only_that():
    r = check(sheet(loading=True, staff_id=122, employee="Abinayaa"),
              facts(staff_id=122, new_today=0))
    assert r.simple_answer == "CANNOT CHECK - feed down"
    assert "Fix the feed, not the person" in r.plain_english


def test_a_down_feed_never_contributes_a_fake_zero_open_count():
    r = check(sheet(loading=True, staff_id=122), facts(staff_id=122))
    assert r.open_actionable == 0
    assert r.result == chk.SOURCE_UNAVAILABLE


# ===========================================================================
# 8. Several events for one BP reference
# ===========================================================================

def test_a_duplicate_reference_on_one_sheet_is_reported_once_as_a_finding():
    sh = sheet("BP-1", "BP-1")
    assert sh.duplicates() == ["BP-1"]
    r = check(sh, facts())
    assert chk.C_DUPLICATE in [f["code"] for f in r.findings]


def test_the_assignment_count_is_unaffected_by_feed_duplication():
    """The count comes from the database, which has one row per task."""
    r = check(sheet("BP-1", "BP-1"), facts(new_today=1, new_before_0900=1))
    assert r.new_today == 1


# ===========================================================================
# 9. The day boundary
# ===========================================================================

def test_the_sql_takes_its_boundaries_as_bound_parameters():
    """The zone and the cutoff are parameters, and they still mean 09:00 SL.

    Both were literals - `AT TIME ZONE 'Asia/Colombo'` and `TIME '09:00'`.
    Pinning the literals would now pass a statement that ignored the
    configuration, so the assertion moved: the statement must BIND them,
    must not carry either as a literal, and `assignment_facts_live` must
    bind the approved values.
    """
    sql = af.ASSIGNMENT_COUNTS_SQL
    assert "AT TIME ZONE %(tz)s" in sql
    assert "%(cutoff_time)s::time" in sql
    assert "'Asia/Colombo'" not in sql
    assert "TIME '09:00'" not in sql
    assert "created_at >= day_start" in sql
    assert "created_at < day_end" in sql


def test_the_sql_splits_strictly_on_the_cutoff():
    sql = af.ASSIGNMENT_COUNTS_SQL
    assert "created_at < cutoff" in sql       # before
    assert "created_at >= cutoff" in sql      # after, no overlap


def test_the_sql_excludes_held_mirror_and_non_task_rows():
    sql = af.ASSIGNMENT_COUNTS_SQL
    assert "QUALITY_HOLD" in sql
    assert "HELD_BY_PRIME_GATE" in sql
    assert "LEAD_REVIEW_MIRROR" in sql
    assert "'TASK','URGENT'" in sql


def test_the_sql_only_reads():
    sql = af.ASSIGNMENT_COUNTS_SQL.strip().upper()
    assert sql.startswith("WITH")
    for word in ("INSERT", "UPDATE ", "DELETE", "DROP", "ALTER", "TRUNCATE"):
        assert word not in sql


# ===========================================================================
# 10. Database count versus what the sheet shows
# ===========================================================================

def test_a_task_in_the_database_but_not_the_feed_is_visible_as_a_gap():
    """Created 2, delivered 1 - the difference must not vanish."""
    r = check(sheet("BP-1"), facts(created_today_raw=2, new_today=1,
                                   new_before_0900=1,
                                   held_by_gate_today=1))
    assert r.held_by_gate_today == 1
    assert "blocked before reaching them" in r.plain_english
    assert r.as_detail_row("2026-11-16", "x")["Blocked Before Delivery"] == 1


def test_a_held_task_is_not_counted_as_an_assignment():
    r = check(sheet("BP-1"), facts(created_today_raw=1, new_today=0,
                                   held_by_gate_today=1))
    assert r.new_today == 0
    assert r.simple_answer != "NEW TASK BY 09:00 (1)"


# ===========================================================================
# Loading the saved facts
# ===========================================================================

def test_facts_load_from_a_saved_query_result(tmp_path):
    p = tmp_path / "facts.json"
    p.write_text(json.dumps({"work_date": "2026-11-16", "rows": [
        {"staff_id": 325, "new_today": 1, "new_before_0900": 1}]}),
        encoding="utf-8")
    loaded = af.load(p)
    assert loaded[325].new_today == 1
    assert loaded[325].verification == af.VERIFIED


def test_a_missing_facts_file_is_not_an_error(tmp_path):
    assert af.load(tmp_path / "nope.json") == {}
    assert af.load(None) == {}


def test_an_unconsulted_person_defaults_to_not_verifiable():
    assert af.facts_for({}, 325).verification == af.NOT_VERIFIABLE
    assert af.facts_for({}, 325).new_today == 0


# ===========================================================================
# The real 2026-11-16 figures
# ===========================================================================

REAL = ROOT / "03_Data" / "assignment_facts_2026-11-16.json"


@pytest.mark.skipif(not REAL.exists(), reason="captured facts not present")
def test_the_captured_2026_11_16_figures_match_what_was_verified():
    f = af.load(REAL)
    assert f[85].new_today == 0 and f[85].held_by_gate_today == 1
    assert f[122].new_today == 1 and f[122].new_before_0900 == 1
    assert f[136].new_today == 0 and f[136].held_by_gate_today == 3
    assert f[325].new_today == 1 and f[325].new_before_0900 == 1
    assert f[356].created_today_raw == 0
    # Nothing arrived after the cutoff anywhere.
    assert all(v.new_after_0900 == 0 for v in f.values())


# ===========================================================================
# The 09:00 tab stays short
# ===========================================================================

def test_the_qa_tab_has_exactly_the_seventeen_approved_columns():
    """The approved 09:00 Assignment QA layout, in order.

    Seventeen since 2026-11-24. The three dropped columns - Completed
    Rows, Escalated To Them, Updates Verified by 09:00 - all describe
    what the employee DID, and this checkpoint verifies what they were
    GIVEN. They remain on the detail tab, so nothing was lost.
    """
    row = check(sheet("BP-1"), facts()).as_row("2026-11-16", "x")
    assert list(row) == [
        "Work Date", "Snapshot At", "Employee", "Staff ID",
        "Total Tasks in Scope", "New Assignments Today",
        "Open Actionable Tasks", "Overdue Tasks", "Highest Priority",
        "Work on First Task ID", "My Work - Assigned by 09:00",
        "My Work Count", "Central Queue - Published by 09:00",
        "Central Queue Count", "Feed Health", "Assignment QA Result",
        "Snapshot Basis"]
    assert len(row) == 17


def test_the_three_removed_columns_are_gone_from_the_09_00_tab_only():
    """Removed from the report, kept on the detail tab."""
    r = check(sheet("BP-1"), facts())
    gone = ["Completed Rows", "Escalated To Them",
            "Updates Verified by 09:00"]
    row = r.as_row("2026-11-16", "x")
    detail = r.as_detail_row("2026-11-16", "x")
    for name in gone:
        assert name not in row, f"{name} still on the 09:00 tab"
        assert name in detail, f"{name} was lost, not relocated"


def test_the_register_is_not_a_column_on_the_assignment_tab():
    """It holds end-of-day summaries, so it cannot answer a 09:00
    question about what somebody was assigned."""
    row = check(sheet("BP-1"), facts()).as_row("2026-11-16", "x")
    for name in row:
        assert "EOD Summary" not in name
        assert "PH Register" not in name


def test_my_work_count_means_assigned_by_the_cutoff():
    """Stated, not implied. It is `new_before_0900`, so a task that
    arrived at 09:27 counts in New Assignments Today and NOT here."""
    r = check(sheet("BP-1"), facts(new_today=3, new_before_0900=1))
    row = r.as_row("2026-11-16", "x")
    assert row["My Work Count"] == 1
    assert row["New Assignments Today"] == 3
    assert row["My Work - Assigned by 09:00"] == "YES"


def test_my_work_indicator_is_not_verifiable_without_db_evidence():
    row = check(sheet("BP-1"), None).as_row("2026-11-16", "x")
    assert row["My Work - Assigned by 09:00"] == "NOT_VERIFIABLE"
    assert row["My Work Count"] == "NOT_VERIFIABLE"
    assert row["Central Queue - Published by 09:00"] == "NOT_VERIFIABLE"
    assert row["Central Queue Count"] == "NOT_VERIFIABLE"


def test_a_queue_task_delivered_to_my_work_is_counted_once_in_scope():
    """Total Tasks in Scope comes from the My Work sheet, where a
    delivered queue task already sits - so adding the queue count to it
    would double it."""
    r = check(sheet("BP-1"), facts(new_before_0900=1))
    row = r.as_row("2026-11-16", "x")
    assert row["Total Tasks in Scope"] == 1
    assert row["My Work Count"] == 1


def test_snapshot_at_is_the_read_time_not_the_cutoff():
    """A report rebuilt at 10:46 must not look like a 09:00 one."""
    r = check(sheet("BP-1"), facts())
    row = r.as_row("2026-11-16", "2026-11-16T09:00:00+05:30",
                   "2026-11-16T10:46:27+05:30")
    assert row["Snapshot At"] == "2026-11-16T10:46:27+05:30"
    assert r.as_detail_row("2026-11-16",
                           "2026-11-16T09:00:00+05:30")["Cutoff At"] \
        == "2026-11-16T09:00:00+05:30"


def test_snapshot_at_falls_back_to_the_cutoff_for_a_nine_oclock_run():
    row = check(sheet("BP-1"), facts()).as_row(
        "2026-11-16", "2026-11-16T09:00:00+05:30")
    assert row["Snapshot At"] == "2026-11-16T09:00:00+05:30"


def test_the_verdict_is_only_ever_yes_no_or_not_checked():
    for f, expected in ((facts(new_before_0900=1), "YES"),
                        (facts(new_today=0), "NO"),
                        (None, "NOT CHECKED")):
        r = check(sheet("BP-1"), f)
        assert r.given_by_9am == expected


def test_a_person_given_a_task_they_cannot_see_still_reads_yes():
    r = check(sheet(loading=True, staff_id=122, employee="Abinayaa"),
              facts(staff_id=122, new_today=1, new_before_0900=1))
    assert r.given_by_9am == "YES"
    assert "cannot see it" in r.short_note


def test_nothing_to_act_on_leaves_the_note_empty():
    r = check(sheet("BP-1"), facts(new_today=1, new_before_0900=1))
    assert r.short_note == ""


def test_the_detail_row_still_carries_everything():
    row = check(sheet("BP-1"), facts()).as_detail_row("2026-11-16", "x")
    for col in ("Staff ID", "Total Tasks in Scope", "Open Tasks",
                "Overdue", "Feed", "Assignment Evidence",
                "Assignment QA Result", "Exact Error / Reason"):
        assert col in row, col
