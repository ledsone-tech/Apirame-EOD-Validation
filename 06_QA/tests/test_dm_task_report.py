"""TC01-TC16 for the readable task-wise DM report.

All fixtures are synthetic - CLAUDE.md forbids committing staff names or
employee content. `MEMBER_X` stands in for a person and `ABC12345` for a
product identifier.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_sources as ds                    # noqa: E402
from collector import dm_task_report as dtr                # noqa: E402
from collector import dm_workbook as dw                    # noqa: E402
from collector import live_team18 as live                  # noqa: E402

H = list(dw.REPORT_HEADERS)
IDX = {h: n for n, h in enumerate(H)}
MATCH = "Assignment ↔ EOD Match"
WORK_DATE = "2026-11-24"


def cell(row, name):
    return str(row[IDX[name]])


def of_type(rows, record_type):
    return [r for r in rows if cell(r, "Record Type") == record_type]


def day(**kw) -> dtr.EmployeeDay:
    base = dict(work_date=WORK_DATE, employee="MEMBER_X", staff_id=51,
                validated_at="2026-11-26T10:00:00+05:30")
    base.update(kw)
    return dtr.EmployeeDay(**base)


def task(task_id="BP-1", desc="Publish ABC12345 on Shopify", **kw):
    base = dict(task_id=task_id, description=desc, assigned_at="2026-11-20",
                delivered="YES", mywork_status="DONE", proof_link="",
                verified_completed=dtr.NOT_VERIFIED)
    base.update(kw)
    return dtr.TaskFacts(**base)


def act(index=1, desc="Updated ABC12345 meta description", **kw):
    base = dict(index=index, description=desc, duration="0h 30m",
                tier="B Revenue-Support")
    base.update(kw)
    return dtr.ActivityFacts(**base)


# --------------------------------------------------------------------------
# TC01 - assignment task extraction
# --------------------------------------------------------------------------

def test_tc01_every_assigned_task_becomes_one_row():
    rows = dtr.rows(H, day(tasks=[task("BP-1"), task("BP-2"), task("BP-3")],
                           eod_submitted="NO"))
    b = of_type(rows, dtr.ASSIGNED_TASK)
    assert [cell(r, "Assigned Task ID") for r in b] == ["BP-1", "BP-2", "BP-3"]
    assert all(cell(r, "Assignment Date") == "2026-11-20" for r in b)


def test_tc01b_every_row_matches_the_published_column_count():
    rows = dtr.rows(H, day(tasks=[task()], activities=[act(1, "unrelated")]))
    assert rows and all(len(r) == len(H) for r in rows)


# --------------------------------------------------------------------------
# TC02 - My Work delivery confirmation
# --------------------------------------------------------------------------

def test_tc02_delivery_is_reported_from_the_sheet_not_assumed():
    rows = dtr.rows(H, day(tasks=[
        task("BP-1", delivered="YES"),
        task("BP-2", delivered="NO"),
        task("BP-3", delivered=dtr.NOT_VERIFIED)], eod_submitted="NO"))
    b = of_type(rows, dtr.ASSIGNED_TASK)
    assert [cell(r, "Delivered to My Work") for r in b] == [
        "YES", "NO", dtr.NOT_VERIFIED]


def test_tc02b_a_task_not_on_the_sheet_is_reasoned_as_such_first():
    """It cannot be judged on its update: the employee never saw it."""
    rows = dtr.rows(H, day(tasks=[task("BP-1", delivered="NO")],
                           eod_submitted="YES", activities=[act()]))
    row = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(row, "Exact Reason / Missing Evidence").startswith(
        dtr.R_NOT_ON_SHEET)


# --------------------------------------------------------------------------
# TC03 - held-task exclusion
# --------------------------------------------------------------------------

def test_tc03_held_tasks_are_excluded_and_counted_with_a_reason():
    rows = dtr.rows(H, day(tasks=[task("BP-1")], held_excluded=66,
                           held_reason="gate-held, never rendered",
                           eod_submitted="NO"))
    assert len(of_type(rows, dtr.ASSIGNED_TASK)) == 1
    summary = cell(of_type(rows, dtr.SUMMARY)[0], "Assigned Task Description")
    assert "EXCLUDED 66 held/undelivered" in summary
    assert "gate-held, never rendered" in summary


def test_tc03b_the_held_rule_is_the_shared_one():
    """One copy, used by the 09:00 QA rows, the 15:00 rows and this report."""
    assert ds.is_held_or_undelivered(
        {"close_note": "QUALITY_HOLD: MD-094"}) is True
    assert ds.is_held_or_undelivered({"close_note": None}) is False


# --------------------------------------------------------------------------
# TC04 - EOD parsing
# --------------------------------------------------------------------------

def test_tc04_eod_activity_duration_and_tier_are_carried_through():
    rows = dtr.rows(H, day(tasks=[], activities=[
        act(1, "wrote some copy", duration="3h 00m",
            tier="C Operational Necessity")], eod_submitted="YES"))
    c = of_type(rows, dtr.EOD_ACTIVITY)[0]
    assert cell(c, "EOD Task / Activity Description") == "wrote some copy"
    assert cell(c, "EOD Reported Duration") == "3h 00m"
    assert cell(c, "EOD Tier") == "C Operational Necessity"


# --------------------------------------------------------------------------
# TC05 / TC06 - exact identifier matching, and no forced matches
# --------------------------------------------------------------------------

def test_tc05_an_exact_identifier_matches_and_shows_the_token():
    rows = dtr.rows(H, day(tasks=[task("BP-1")], activities=[act()],
                           eod_submitted="YES"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(b, MATCH) == dtr.MATCHED
    assert cell(b, "Matching Identifier") == "ABC12345"
    assert cell(b, "EOD Task / Activity Description").startswith("Updated")


def test_tc06_similar_wording_is_never_forced_into_a_match():
    """The whole point. Both sides mention a meta description; nothing
    ties them to the same page, so this must NOT match."""
    rows = dtr.rows(H, day(
        tasks=[task("BP-1", desc="Update the meta description")],
        activities=[act(1, "Updated the meta description")],
        eod_submitted="YES"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(b, MATCH) == dtr.UNMATCHED_ASSIGNED
    assert cell(b, "Matching Identifier") == ""
    assert dtr.R_NO_ID_EITHER in cell(b, "Exact Reason / Missing Evidence")


def test_tc06b_prose_in_the_eod_is_named_as_the_reason_not_the_person():
    """The pilot's real shape: SKUs on the assigned side, prose in the EOD."""
    rows = dtr.rows(H, day(tasks=[task("BP-1")],
                           activities=[act(1, "optimised a collection page")],
                           eod_submitted="YES"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(b, MATCH) == dtr.UNMATCHED_ASSIGNED
    assert dtr.R_NO_ID_EOD in cell(b, "Exact Reason / Missing Evidence")


# --------------------------------------------------------------------------
# TC07 / TC08 - nothing disappears in either direction
# --------------------------------------------------------------------------

def test_tc07_an_unmatched_assigned_task_still_appears():
    rows = dtr.rows(H, day(tasks=[task("BP-1", desc="no identifier here")],
                           activities=[act(1, "also nothing")],
                           eod_submitted="YES"))
    b = of_type(rows, dtr.ASSIGNED_TASK)
    assert len(b) == 1
    assert cell(b[0], MATCH) == dtr.UNMATCHED_ASSIGNED


def test_tc08_an_unmatched_eod_activity_still_appears_and_is_not_blamed():
    rows = dtr.rows(H, day(tasks=[task("BP-1")],
                           activities=[act(1, "Updated ABC12345"),
                                       act(2, "did something else")],
                           eod_submitted="YES"))
    c = of_type(rows, dtr.EOD_ACTIVITY)
    assert len(c) == 1
    assert cell(c[0], MATCH) == dtr.UNMATCHED_EOD
    reason = cell(c[0], "Exact Reason / Missing Evidence")
    assert "NOT a finding that it was not done" in reason


def test_tc08b_a_claimed_activity_is_not_repeated_in_section_c():
    rows = dtr.rows(H, day(tasks=[task("BP-1")], activities=[act()],
                           eod_submitted="YES"))
    assert of_type(rows, dtr.EOD_ACTIVITY) == []


# --------------------------------------------------------------------------
# TC09 - employee / date grouping
# --------------------------------------------------------------------------

def test_tc09_rows_group_by_employee_and_date_in_section_order():
    days = [day(employee="MEMBER_X", staff_id=51, tasks=[task("BP-1")],
                activities=[act(1, "nothing")], eod_submitted="YES"),
            day(employee="MEMBER_Y", staff_id=52, tasks=[task("BP-9")],
                eod_submitted="NO")]
    rows = dtr.build(H, days)
    seen = [(cell(r, "Employee Name"), cell(r, "Record Type")) for r in rows]
    assert seen == [
        ("MEMBER_X", dtr.SUMMARY), ("MEMBER_X", dtr.ASSIGNED_TASK),
        ("MEMBER_X", dtr.EOD_ACTIVITY),
        ("MEMBER_Y", dtr.SUMMARY), ("MEMBER_Y", dtr.ASSIGNED_TASK)]
    assert all(cell(r, "Work Date") == WORK_DATE for r in rows)


def test_tc09b_every_row_carries_the_work_date_in_column_a():
    """The history merge groups on column A; a row without it would be
    treated as undated and piled at the bottom."""
    rows = dtr.build(H, [day(tasks=[task()], activities=[act(1, "x")])])
    assert all(r[0] == WORK_DATE for r in rows)


# --------------------------------------------------------------------------
# TC10 - proof verification classification
# --------------------------------------------------------------------------

def test_tc10_a_proof_link_is_reported_as_present_never_as_checked():
    rows = dtr.rows(H, day(tasks=[task("BP-1", proof_link="https://x/p/1")],
                           eod_submitted="NO"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(b, "My Work Proof Link") == "https://x/p/1"
    assert dtr.R_PROOF_UNCHECKED in cell(b, "Exact Reason / Missing Evidence")
    assert cell(b, "Evidence Check") == dtr.NOT_CHECKED


def test_tc10b_done_without_a_proof_link_is_named():
    rows = dtr.rows(H, day(tasks=[task("BP-1", mywork_status="DONE",
                                       proof_link="")], eod_submitted="NO"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert dtr.R_NO_PROOF in cell(b, "Exact Reason / Missing Evidence")


def test_tc10c_completion_is_verified_only_by_completion_review():
    """A matched identifier is not completion. Only the review says that."""
    rows = dtr.rows(H, day(tasks=[task("BP-1", verified_completed="NO")],
                           activities=[act()], eod_submitted="YES"))
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert cell(b, MATCH) == dtr.MATCHED
    assert cell(b, "Independently Verified Completion") == "NO"
    assert dtr.R_NO_REVIEW in cell(b, "Exact Reason / Missing Evidence")


# --------------------------------------------------------------------------
# TC11 - source unavailable
# --------------------------------------------------------------------------

def test_tc11_an_unavailable_eod_source_is_not_a_missing_eod():
    rows = dtr.rows(H, day(tasks=[task("BP-1")],
                           eod_submitted=dtr.SOURCE_UNAVAILABLE))
    s = of_type(rows, dtr.SUMMARY)[0]
    assert cell(s, "Task Validation Result") == dtr.NOT_VERIFIED
    assert cell(s, "Exact Reason / Missing Evidence") == dtr.R_EOD_UNREAD
    b = of_type(rows, dtr.ASSIGNED_TASK)[0]
    assert dtr.R_EOD_UNREAD in cell(b, "Exact Reason / Missing Evidence")


def test_tc11b_an_unresolved_identity_is_not_verified_and_says_so():
    rows = dtr.rows(H, day(tasks=[task("BP-1")],
                           eod_submitted=dtr.IDENTITY_UNRESOLVED,
                           identity_state=dtr.IDENTITY_UNRESOLVED))
    s = of_type(rows, dtr.SUMMARY)[0]
    assert cell(s, "Task Validation Result") == dtr.NOT_VERIFIED
    assert cell(s, "Exact Reason / Missing Evidence") == dtr.IDENTITY_UNRESOLVED


def test_tc11c_no_score_pass_or_fail_is_ever_issued():
    rows = dtr.build(H, [day(tasks=[task()], activities=[act()],
                             eod_submitted="YES")])
    blob = " ".join(str(c) for r in rows for c in r).upper()
    assert "PASS" not in blob
    assert "FAIL" not in blob


# --------------------------------------------------------------------------
# TC12 / TC13 / TC14 - the tab's history, idempotency and read-back
# --------------------------------------------------------------------------

def test_tc12_the_report_tab_accumulates_by_work_date():
    """Covered end-to-end in test_dm_history_preservation; asserted here
    so the new tab is known to be enrolled in that mechanism."""
    assert dw.REPORT_TAB in dw.HISTORY_TABS
    assert dw.spec(dw.REPORT_TAB).headers[0] == "Work Date"


def test_tc13_rebuilding_the_same_date_produces_identical_rows():
    """Idempotency at the row level: the merge replaces the date's block,
    and the block itself must not vary between two builds."""
    d = day(tasks=[task("BP-1"), task("BP-2")], activities=[act()],
            eod_submitted="YES")
    assert dtr.build(H, [d]) == dtr.build(H, [d])


def test_tc14_the_report_is_not_append_only_so_it_is_merged_not_appended():
    spec = dw.spec(dw.REPORT_TAB)
    assert spec.append_only is False
    assert dw.REPORT_TAB not in dw.DEDUPE_KEY_COLUMNS


# --------------------------------------------------------------------------
# TC15 / TC16 - the audit tab and the other team are untouched
# --------------------------------------------------------------------------

def test_tc15_the_audit_tab_is_team18s_23_columns_again():
    # Was 32: Team 18's 23 plus nine DM Dashboard columns bolted on
    # the right. The project owner asked on 2026-11-26 for this tab to
    # match the Team 18 sheet exactly, so the nine moved to the two tabs
    # that exist for the Dashboard side.
    assert len(dw.spec("15-00 EOD Validation").headers) == 23
    assert dw.spec("15-00 EOD Validation").headers == dw.EOD_HEADERS_TEAM18
    assert dw.spec("15-00 EOD Validation").headers[:23] == \
        dw.EOD_HEADERS_TEAM18


def test_tc16_the_report_is_a_dm_tab_only():
    """Utharsika Team isolation: the readable report is not declared for
    Team 18, whose tabs are defined in a different module."""
    from collector import sheets_team18 as s18

    titles = {v for k, v in vars(s18).items()
              if k.startswith("TAB_") and isinstance(v, str)}
    assert dw.REPORT_TAB not in titles


# --------------------------------------------------------------------------
# the de-duplication that made the pilot reconcile
# --------------------------------------------------------------------------

def test_the_sheet_position_join_cannot_multiply_a_post():
    """`person_sheet_position` holds one row per RENDER - four for one task
    in the live data - so joining it raw returned 92 rows for 76 distinct
    posts and counted 16 duplicates as real tasks. Both queries collapse
    it to one row per (staff, item) first.

    Asserted on the SQL text because the fault is structural: there is no
    input that makes a fanning join safe.
    """
    for sql in (live.POSTS_IN_SCOPE_SQL, live.POSTS_CREATED_SQL):
        assert "GROUP BY staff_id, item_id" in sql
        assert "LEFT JOIN staging_ai.person_sheet_position" not in sql
        assert "LEFT JOIN sp ON" in sql


# --------------------------------------------------------------------------
# the 17:55 DM Dashboard sweep
# --------------------------------------------------------------------------

def test_the_1755_time_is_approved_config_not_a_literal():
    """D7. A management-controlled time is never written in Python, and
    the reader refuses rather than assume one."""
    from collector import checkpoints

    cfg = checkpoints.settings(team="dm", reload=True)
    assert cfg.cutoff_for("1755").strftime("%H:%M") == "17:55"
    assert cfg.dashboard_eod_approved is True
    assert "approved by" in cfg.dashboard_eod_detail


def test_the_sweep_must_come_after_the_eod_deadline():
    """A sweep at or before 15:00 would report every evening submission as
    missing, so the loader refuses that configuration outright."""
    import json
    import tempfile

    from collector import checkpoints

    raw = json.loads((ROOT / "config" / "dm_pilot.json")
                     .read_text(encoding="utf-8"))
    raw["dashboard_eod_checkpoint"]["time"] = "14:30"
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "dm_pilot.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(checkpoints.CheckpointConfigError,
                           match="at or before the EOD deadline"):
            checkpoints.load(path)


def test_an_unapproved_sweep_time_is_refused_not_assumed():
    import json
    import tempfile

    from collector import checkpoints

    raw = json.loads((ROOT / "config" / "dm_pilot.json")
                     .read_text(encoding="utf-8"))
    raw["dashboard_eod_checkpoint"]["approved_by"] = ""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "dm_pilot.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        cfg = checkpoints.load(path)
        assert cfg.dashboard_eod_approved is False
        with pytest.raises(checkpoints.CheckpointConfigError,
                           match="not approved"):
            cfg.cutoff_for("1755")


def test_team18_is_unaffected_by_the_dm_sweep():
    """Utharsika Team isolation: Team 18's config carries no such block,
    and its own reconciliation keeps its own approved time.

    That checkpoint was renamed `1750` -> `1745` on main (commit 31788fc),
    which also moved the approved cutoff to 17:45 and split the scheduler
    trigger out into `run_at` (17:55). This branch was written before that
    landed, so the assertion below was asserting a key that no longer
    exists - git merged both sides cleanly and said nothing about it.
    """
    from collector import checkpoints

    t18 = checkpoints.settings(team="team18", reload=True)
    assert t18.dashboard_eod_cutoff is None
    assert t18.dashboard_eod_approved is False
    assert t18.cutoff_for("1745").strftime("%H:%M") == "17:15"
    # The DM sweep must not have disturbed the PH reconciliation. Both PH
    # values became 17:15 on 2026-12-04; the DM sweep stayed at 17:55,
    # which is what the two assertions above and this one together pin.
    assert t18.reconciliation_run_at.strftime("%H:%M") == "17:15"


def test_each_reader_facing_tab_has_its_own_shape():
    """Two tabs, one definition of what a task-and-its-EOD row means."""
    # They no longer share one contract, deliberately. One 25-column
    # table carrying summary rows, assigned tasks and reported
    # activities together is what could not be read. The any-date report
    # keeps the wide shape for audit; the two reader-facing tabs are
    # shaped for their own question.
    assert dw.spec(dw.REPORT_TAB).headers == dw.REPORT_HEADERS
    assert dw.spec(dw.DASHBOARD_TAB).headers == dw.DASHBOARD_HEADERS
    # 12 since 2026-11-26: `Evidence URLs` and `Evidence Matches
    # Task` were added so a lead can see the proof itself and
    # whether it lines up with a task, not just a count of links.
    # 13 since 2026-11-27: `Evidence URLs` became `All Evidence
    # Submitted` and `Evidence Summary` was added. The old column
    # only ever showed LINKS, and 87% of submitted evidence lines
    # carry no link - so eight of the sixteen members read as
    # having submitted no evidence at all when they had submitted
    # product ids and campaign data. Links and everything else now
    # share ONE column: a link is not a separate kind of proof,
    # and two cells meant reading one person's evidence twice.
    # 11 since 2026-11-27: `Evidence Matches Task` and `Resolves To`
    # came off at the lead's request - both described our own link
    # check and both now say it in `Reason` instead.
    assert len(dw.DASHBOARD_HEADERS) == 11
    assert dw.spec(dw.EOD_SUMMARY_TAB).headers == dw.EOD_SUMMARY_HEADERS
    assert dw.spec(dw.REPORT_TAB).headers == dw.REPORT_HEADERS
    assert dw.DASHBOARD_TAB in dw.HISTORY_TABS


def test_the_daily_tab_is_owned_by_the_1755_checkpoint_only():
    import run_dm_checkpoint as rc

    assert rc.SNAPSHOT_TAB_OWNER[dw.DASHBOARD_TAB] == "1755"
    assert rc.CHECKPOINT_LABELS["1755"] == "DASHBOARD_EOD_1755"


def test_assemble_days_reads_nothing_itself():
    """It takes what the caller already read, so the 17:55 checkpoint does
    not query the sources a second time - and so this is testable with no
    database, no sheet and no HTTP."""
    import inspect

    src = inspect.getsource(dtr.assemble_days)
    for forbidden in ("db.query", "authorize(", "requests.", "connect("):
        assert forbidden not in src, forbidden
