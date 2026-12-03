"""TC01-TC15: assigned task vs the employee's own EOD submission.

The numbering follows the brief of 2026-12-03 so each case can be found
by name. Everything here is pure: no database, no Google, no network.

The case that shaped the module is TC07. A task closed by the system as
"not started" had, in the register, work recorded against **all three**
of the item IDs the assignment named. A validation that reported that as
a failure would be worse than no validation at all.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import eod_task_validation as v          # noqa: E402
from collector import three_source_report as tsr        # noqa: E402


def task(**kw):
    base = dict(bp_ref="BP-900001", staff_id=10, work_date="2026-12-02")
    base.update(kw)
    return v.AssignedTask(**base)


def card(**kw):
    base = dict(row_id=1, staff_id=10, work_date="2026-12-02")
    base.update(kw)
    return v.EodCard(**base)


# ---------------------------------------------------------------------------
# TC01 - exact BP Ref, same employee, consistent work
# ---------------------------------------------------------------------------

def test_tc01_exact_bp_ref_same_employee_is_a_match():
    t = task()
    c = card(description="Worked BP-900001, optimised the listing",
             has_proof=True)
    out = v.classify(t, [c])
    assert out.status == v.MATCH
    assert out.cards == (c,)
    assert out.cell.startswith("MATCH - ")


def test_tc01_the_bp_ref_must_be_the_right_one():
    """A card citing a different task is not evidence for this one."""
    out = v.classify(task(), [card(description="Worked BP-900002")])
    assert out.status != v.MATCH


# ---------------------------------------------------------------------------
# TC02 - same BP Ref, wrong employee
# ---------------------------------------------------------------------------

def test_tc02_same_bp_ref_under_another_employee_is_a_mismatch():
    t = task(staff_id=10)
    other = card(row_id=7, staff_id=99,
                 description="Did BP-900001 for them")
    out = v.classify(t, [other])
    assert out.status == v.MISMATCH
    assert "another employee" in out.reason
    assert "99" in out.reason


def test_tc02_a_foreign_card_is_never_resolved_in_the_assignees_favour():
    """Even when the assignee also has a card, the wrong-employee finding
    wins - it is the one thing that must not be averaged away."""
    t = task(staff_id=10)
    cards = [card(row_id=1, staff_id=10, description="BP-900001 done"),
             card(row_id=7, staff_id=99, description="BP-900001 done")]
    assert v.classify(t, cards).status == v.MISMATCH


# ---------------------------------------------------------------------------
# TC03 - same employee, different work
# ---------------------------------------------------------------------------

def test_tc03_same_employee_listing_different_ids_is_a_mismatch():
    """A confirmed scope conflict: the employee DID list what they worked
    on, and none of it was assigned."""
    t = task(detail="313160284749\n313959795509")
    c = card(description="Optimised something else",
             item_ids=("999888777666",))
    out = v.classify(t, [c])
    assert out.status == v.MISMATCH
    assert "differs" in out.reason
    assert out.unmatched_ids == frozenset({"313160284749", "313959795509"})


def test_tc03_an_eod_listing_no_ids_at_all_is_review_not_mismatch():
    """The distinction that keeps a false accusation out of a lead's
    sheet. The register's `ids` field is frequently left empty, so
    "none of the assigned ids appear" would otherwise measure how
    diligently somebody fills a form and call the result a conflict.

    Found on real data: a 2026-12-02 team22 run produced one MISMATCH on
    exactly this basis before the rule was tightened."""
    t = task(detail="313160284749\n313959795509")
    out = v.classify(t, [card(description="Did some listing work",
                              item_ids=())])
    assert out.status == v.REVIEW
    assert out.status != v.MISMATCH
    assert "lists no item IDs" in out.reason
    #: the assigned ids are still carried, so the log keeps the evidence
    assert out.unmatched_ids == frozenset({"313160284749", "313959795509"})


# ---------------------------------------------------------------------------
# TC04 - matching work, missing proof
# ---------------------------------------------------------------------------

def test_tc04_missing_proof_does_not_by_itself_break_alignment():
    """Policy default: alignment is about task vs EOD, and evidence
    verification is a separate question the column does not answer."""
    t = task()
    out = v.classify(t, [card(description="BP-900001 done", has_proof=False)])
    assert out.status == v.MATCH


def test_tc04_proof_can_be_required_when_policy_says_so():
    t = task()
    out = v.classify(t, [card(description="BP-900001 done", has_proof=False)],
                     proof_required=True)
    assert out.status == v.REVIEW
    assert "no proof" in out.reason


# ---------------------------------------------------------------------------
# TC05 / TC06 - absence versus failure to look
# ---------------------------------------------------------------------------

def test_tc05_no_eod_after_a_full_check_is_not_submitted():
    out = v.classify(task(), [])
    assert out.status == v.NOT_SUBMITTED
    assert out.reason == "No matching EOD found"


def test_tc05_but_an_open_window_is_review_not_absence():
    """These employees file the next morning, so a same-day NOT
    SUBMITTED would frequently be a false accusation."""
    out = v.classify(task(), [], window_open=True)
    assert out.status == v.REVIEW
    assert "window still open" in out.reason


def test_tc06_an_unavailable_source_is_a_source_error():
    out = v.classify(task(), [], register_health="DB_UNAVAILABLE")
    assert out.status == v.SOURCE_ERROR
    assert "DB_UNAVAILABLE" in out.reason


def test_tc06_a_source_failure_is_never_reported_as_non_submission():
    """The 2026-11-18 rule, restated for this column: a source that did
    not answer has no rows, and no rows is not zero rows."""
    for health in ("DB_UNAVAILABLE", "COLLECTION_FAILED", "TIMEOUT"):
        out = v.classify(task(), [], register_health=health)
        assert out.status == v.SOURCE_ERROR, health
        assert out.status != v.NOT_SUBMITTED


def test_tc06_source_error_outranks_even_an_open_window():
    out = v.classify(task(), [], register_health="DB_UNAVAILABLE",
                     window_open=True)
    assert out.status == v.SOURCE_ERROR


# ---------------------------------------------------------------------------
# TC07 - the expired task that was actually worked. BP-479516.
# ---------------------------------------------------------------------------

def test_tc07_a_system_expired_task_with_real_historical_work_is_not_a_failure():
    """The live case. BP-479516 was closed 2026-12-03 as "REMOVED:
    expired - not started 7 days after the due date", yet the register
    carries Listing Optimization work against ALL THREE assigned item
    IDs, on the due date and the day after."""
    t = task(bp_ref="BP-479516", staff_id=356, work_date="2026-11-25",
             due_on="2026-11-25",
             title="Sunsone eBay - Review & Optimize 3 No-Sales Listings",
             detail="313160284749\n313959795509\n313989958835",
             status="REMOVED",
             close_note="REMOVED: expired - not started 7 days after the "
                        "due date.")
    cards = [
        card(row_id=4864, staff_id=356, work_date="2026-11-25",
             category="Listing Optimization", account="Ebay . Sunsone . UK",
             description="Researched competitors on eBay",
             item_ids=("313160284749",)),
        card(row_id=4863, staff_id=356, work_date="2026-11-25",
             category="Listing Optimization", account="Ebay . Sunsone . UK",
             description="Researched competitors, reviewed listing",
             item_ids=("313959795509",)),
        card(row_id=4977, staff_id=356, work_date="2026-11-26",
             category="Listing Optimization", account="Ebay . Sunsone . UK",
             description="Found competitors on eBay",
             item_ids=("313989958835",)),
    ]
    out = v.classify(t, cards)

    #: Not a failure, and not an unqualified pass either.
    assert out.status == v.REVIEW
    assert out.status != v.NOT_SUBMITTED
    assert out.status != v.MISMATCH
    #: all three named ids accounted for, deterministically
    assert out.matched_ids == frozenset(
        {"313160284749", "313959795509", "313989958835"})
    assert not out.unmatched_ids
    assert "no BP Ref in the register" in out.reason


def test_tc07_full_id_coverage_becomes_a_match_only_once_approved():
    """The item-ID key is deterministic but is not an approved key yet.
    Until somebody with the authority says so, full coverage reports
    REVIEW - this flag is the record of that decision."""
    t = task(detail="313160284749\n313959795509\n313989958835")
    cards = [card(row_id=i, item_ids=(x,)) for i, x in enumerate(
        ("313160284749", "313959795509", "313989958835"), start=1)]
    assert v.classify(t, cards).status == v.REVIEW
    approved = v.classify(t, cards, substitute_key_approved=True)
    assert approved.status == v.MATCH
    assert "item-ID key" in approved.reason


# ---------------------------------------------------------------------------
# TC08 - partial work
# ---------------------------------------------------------------------------

def test_tc08_partial_coverage_is_review_with_the_count_stated():
    t = task(detail="111111111111\n222222222222\n333333333333")
    out = v.classify(t, [card(item_ids=("111111111111",))])
    assert out.status == v.REVIEW
    assert "1 of 3" in out.reason
    assert out.unmatched_ids == frozenset({"222222222222", "333333333333"})


def test_tc08_partial_stays_review_even_when_the_key_is_approved():
    """Approving the substitute key must not turn partial work into a
    MATCH; it only speaks to FULL coverage."""
    t = task(detail="111111111111\n222222222222")
    out = v.classify(t, [card(item_ids=("111111111111",))],
                     substitute_key_approved=True)
    assert out.status == v.REVIEW


# ---------------------------------------------------------------------------
# TC09 / TC10 - several cards, and late arrivals
# ---------------------------------------------------------------------------

def test_tc09_several_cards_for_one_bp_ref_give_one_verdict():
    t = task()
    cards = [card(row_id=1, description="BP-900001 part one"),
             card(row_id=2, description="BP-900001 part two"),
             card(row_id=3, description="BP-900001 part three")]
    out = v.classify(t, cards)
    assert out.status == v.MATCH
    #: one verdict, every supporting row kept for the log
    assert [c.row_id for c in out.cards] == [1, 2, 3]
    assert isinstance(out.cell, str) and "\n" not in out.cell


def test_tc10_a_late_eod_changes_the_verdict_on_recomputation():
    """Idempotent by construction: the verdict is a pure function of the
    rows available, so the next reconciliation updates the existing
    result rather than appending a second one."""
    t = task()
    before = v.classify(t, [])
    assert before.status == v.NOT_SUBMITTED
    after = v.classify(t, [card(description="BP-900001 done, late")])
    assert after.status == v.MATCH
    #: and running it again on the same rows gives the same answer
    assert v.classify(t, [card(description="BP-900001 done, late")]) == after


# ---------------------------------------------------------------------------
# TC11 - routing
# ---------------------------------------------------------------------------

def test_tc11_another_employees_cards_are_never_counted_as_this_task():
    t = task(staff_id=10, detail="111111111111")
    #: right ids, wrong person, and no bp ref to make it explicit
    out = v.classify(t, [card(staff_id=77, item_ids=("111111111111",))])
    assert out.status in (v.NOT_SUBMITTED, v.REVIEW)
    assert out.status != v.MATCH


# ---------------------------------------------------------------------------
# TC12 - the existing report must be untouched apart from one column
# ---------------------------------------------------------------------------

def test_tc12_exactly_one_column_was_added_and_it_is_last():
    assert tsr.DETAIL_HEADERS[-1] == "Assigned Task vs EOD Validation"
    assert tsr.DETAIL_HEADERS.count("Assigned Task vs EOD Validation") == 1


def test_tc12_every_previously_existing_column_keeps_its_position():
    """The tab is append-only and the archive keys off column order, so a
    column that moved would silently corrupt old rows."""
    before = (
        "Task Key", "Work Date", "Employee", "Staff ID",
        "Source", "Source Type",
        "BP Ref", "Queue Task ID", "PH Register Row ID",
        "Task Description", "Assigned/Registered At", "Priority",
        "Deadline", "Task Status", "Proof State", "Verification Outcome",
        "Reconciliation", "Related Keys", "Source Health", "Note",
    )
    assert tsr.DETAIL_HEADERS[:len(before)] == before
    assert len(tsr.DETAIL_HEADERS) == len(before) + 1


def test_tc12_no_other_tab_gained_a_column():
    """Only the assigned-task report changes. No new tab either."""
    assert "Assigned Task vs EOD Validation" not in tsr.REGISTER_HEADERS
    assert "Assigned Task vs EOD Validation" not in tsr.QA_0900_HEADERS
    assert "Assigned Task vs EOD Validation" not in tsr.QA_1500_HEADERS
    assert "Assigned Task vs EOD Validation" not in tsr.EOD_SUMMARY_HEADERS
    titles = [t.title for t in tsr.TABS]
    assert titles.count("Three-Source Task Detail") == 1
    assert len(titles) == len(set(titles))


def test_tc12_an_uncomputed_verdict_reads_as_not_verifiable():
    """A caller that did not run the comparison must not produce a cell
    that looks like a cleared employee."""
    from types import SimpleNamespace
    t = SimpleNamespace(
        key="K", staff_id=10, source_label="queue", source_type="QUEUE",
        bp_ref="BP-1", queue_task_id="TMP-18-0001", register_row_id=None,
        description="d", assigned_at="", priority="", deadline="",
        status="OPEN", assessment=None, reconciliation="", related_keys=(),
        note="")
    row = tsr.detail_row(task=t, work_date="2026-12-02", employee="X")
    assert len(row) == len(tsr.DETAIL_HEADERS)
    assert row[-1] == tsr.NV
    assert row[-1] not in v.STATUSES


# ---------------------------------------------------------------------------
# TC13 / TC14 - all five teams, and the scheduler
# ---------------------------------------------------------------------------

def test_tc13_the_logic_is_team_agnostic():
    """There is no team parameter, so the same code necessarily serves
    teams 18, 19, 20, 22 and 23."""
    import inspect
    params = inspect.signature(v.classify).parameters
    assert "team" not in params and "team_key" not in params
    #: and the tab it writes to is defined once, for every team
    assert tsr.DETAIL in tsr.TABS


def test_tc14_the_0900_scheduler_keeps_its_trigger():
    """The column rides the existing run; it must not add a schedule."""
    import re as _re
    ps = (ROOT / "automation" /
          "install_live_checkpoint_tasks.ps1").read_text(encoding="utf-8")
    times = set(_re.findall(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b", ps))
    assert "09:00" in times
    assert "15:00" in times
    #: no third checkpoint time crept in
    assert times <= {"09:00", "15:00"}, times


# ---------------------------------------------------------------------------
# TC15 - no invented thresholds
# ---------------------------------------------------------------------------

def test_tc15_the_module_invents_no_threshold_or_score():
    """No pass mark, no percentage, no minimum hours. The only numbers it
    produces are counts of ids it actually compared.

    Checked against the module's **code**, not its prose: the docstring
    legitimately uses the word "threshold" to say there is none, and a
    test that tripped on that would be testing the wrong thing.
    """
    import ast
    path = ROOT / "04_Build" / "collector" / "eod_task_validation.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))

    #: no float literal anywhere - a cutoff is almost always a float
    floats = [n.value for n in ast.walk(tree)
              if isinstance(n, ast.Constant) and isinstance(n.value, float)]
    assert floats == [], floats

    #: no module-level constant whose name suggests a cutoff or a score
    names = [t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
             for t in n.targets if isinstance(t, ast.Name)]
    for name in names:
        upper = name.upper()
        for banned in ("THRESHOLD", "MIN_", "MAX_", "PASS", "SCORE",
                       "WEIGHT", "CUTOFF", "LIMIT"):
            assert banned not in upper, (name, banned)


def test_tc15_there_are_five_statuses_and_no_pass_or_fail_among_them():
    assert v.STATUSES == (v.MATCH, v.MISMATCH, v.NOT_SUBMITTED,
                          v.REVIEW, v.SOURCE_ERROR)
    assert len(set(v.STATUSES)) == 5
    for bad in ("PASS", "FAIL", "COMPLETE", "VERIFIED"):
        assert bad not in v.STATUSES


def test_match_is_documented_as_alignment_not_proof_of_completion():
    doc = v.__doc__ or ""
    assert "not** independent proof" in doc or "not independent proof" in doc


# ---------------------------------------------------------------------------
# the register has no BP Ref field: the finding the module is built around
# ---------------------------------------------------------------------------

def test_the_bp_ref_and_id_extractors_are_strict():
    assert v.bp_refs_in("ref BP-479516 here") == frozenset({"BP-479516"})
    assert v.bp_refs_in("bp-479516") == frozenset({"BP-479516"})
    assert v.bp_refs_in("no ref at all") == frozenset()
    assert v.bp_refs_in(None) == frozenset()
    #: ids: long digit runs and ASINs, not short numbers like hours
    assert v.ids_in("313160284749 and B0HTJ3V4SM") == frozenset(
        {"313160284749", "B0HTJ3V4SM"})
    assert v.ids_in("worked 2.75 hours on 3 listings") == frozenset()


def test_a_task_with_no_ids_and_no_ref_is_review_never_match():
    """The systemic case: the register cannot carry a BP Ref, so a task
    that also names no ids has nothing deterministic to compare."""
    out = v.classify(task(detail="Do the weekly report"),
                     [card(description="Did the weekly report")])
    assert out.status == v.REVIEW
    assert "manual comparison required" in out.reason


def test_the_log_record_carries_the_evidence_the_sheet_must_not():
    t = task(detail="111111111111\n222222222222")
    out = v.classify(t, [card(row_id=55, item_ids=("111111111111",))])
    rec = v.log_record(t, out)
    assert rec["register_rows"] == [55]
    assert rec["matched_ids"] == ["111111111111"]
    assert rec["unmatched_ids"] == ["222222222222"]
    assert rec["status"] == v.REVIEW
    #: the cell itself stays short
    assert len(out.cell) < 160


# ---------------------------------------------------------------------------
# the submission window, as the 09:00 run applies it
# ---------------------------------------------------------------------------

def _window():
    sys.path.insert(0, str(ROOT / "automation"))
    import run_three_source_checkpoint as rc
    return rc.eod_window_open


def test_the_window_closes_at_the_next_working_days_0900():
    """A 2026-12-02 work date is closed by the 09:00 run of any later
    day; that run is the authorised moment to say NOT SUBMITTED."""
    w = _window()
    assert w("2026-12-02", "0900") is False


def test_the_window_is_open_during_the_work_date_itself():
    """At 15:00 on the work date the day is not over, and these people
    file the next morning anyway."""
    w = _window()
    from datetime import date
    today = date.today().isoformat()
    assert w(today, "0900") is True
    assert w(today, "1500") is True
    assert w("2026-12-02", "1500") is True


def test_an_unreadable_work_date_keeps_the_window_open():
    """Fail safe: a date we cannot parse is not evidence that somebody
    failed to submit."""
    w = _window()
    for bad in ("not-a-date", "", None, "2026-13-45"):
        assert w(bad, "0900") is True, bad


# ---------------------------------------------------------------------------
# the header-adding script: one cell, and it refuses anything unexpected
# ---------------------------------------------------------------------------

def _adder():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "add_eod_validation_column",
        ROOT / "automation" / "add_eod_validation_column.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_adder_targets_column_21_as_u1():
    a = _adder()
    assert a.a1_column(1) == "A"
    assert a.a1_column(20) == "T"
    assert a.a1_column(21) == "U"
    assert a.a1_column(26) == "Z"
    assert a.a1_column(27) == "AA"


def test_the_adder_knows_the_twenty_it_must_not_disturb():
    """Spelled out in the script rather than sliced from the spec, so a
    future reordering of the spec cannot make the check vacuous."""
    a = _adder()
    assert len(a.EXPECTED_20) == 20
    assert a.EXPECTED_20 == tuple(tsr.DETAIL_HEADERS[:20])
    assert a.NEW == tsr.DETAIL_HEADERS[-1]
    assert a.NEW not in a.EXPECTED_20


def test_the_adder_covers_all_five_teams_and_only_the_detail_tab():
    a = _adder()
    assert set(a.TEAMS) == {"team18", "team19", "team20", "team22",
                            "team23"}
    src = (ROOT / "automation"
           / "add_eod_validation_column.py").read_text(encoding="utf-8")
    #: it must name exactly one tab, the assigned-task report
    assert "tsr.DETAIL.title" in src
    for other in ("REGISTER", "QA_0900", "QA_1500", "EOD_SUMMARY",
                  "EOD_KPI", "ESCALATIONS"):
        assert f"tsr.{other}" not in src, other


def test_the_adder_writes_one_cell_and_clears_nothing():
    src = (ROOT / "automation"
           / "add_eod_validation_column.py").read_text(encoding="utf-8")
    assert src.count("update_acell(") == 1
    for forbidden in ("batch_clear", "clear(", "delete_rows",
                      "delete_columns", "del_worksheet", "resize(",
                      "update('", 'update("'):
        assert forbidden not in src, forbidden
    #: widening adds an empty column; it must not be a resize that could
    #: shrink the grid
    assert "add_cols(" in src


def test_the_adder_reads_back_what_it_wrote():
    src = (ROOT / "automation"
           / "add_eod_validation_column.py").read_text(encoding="utf-8")
    assert "acell(cell).value" in src
    assert "read back" in src


def test_the_adder_needs_live_and_is_idempotent():
    src = (ROOT / "automation"
           / "add_eod_validation_column.py").read_text(encoding="utf-8")
    assert '"--live"' in src
    assert "already" in src
