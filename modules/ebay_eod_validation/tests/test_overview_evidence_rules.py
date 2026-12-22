"""Daily Overview, Task Evidence Details, and the read-only Rules & Access check.

Each test here corresponds to a rule that was stated for this work, and most of
them exist because the live read-back caught the opposite behaviour first.
"""
from __future__ import annotations

import pytest

from collector import publish as pub
from collector import sheets_writer as sw
from tests.test_activity_and_headers import detail, frozen, WORKDAY


def recon(*pairs):
    """A reconciliation result: (task_id, completion) pairs."""
    return {"workday": WORKDAY,
            "rows": [{"task_id": tid, "completion": state, "moved": False,
                      "timing_basis": "", "presence": "PRESENT",
                      "completed_by_checkpoint": "YES" if state == "COMPLETED" else "NO",
                      "morning_state": "IN_PROGRESS", "evening_state": state,
                      "note": ""}
                     for tid, state in pairs]}


def task(tid, who="Jarsini", kind="OPTIMIZATION", account="LEDSone DE",
         market="Germany", due="2026-12-03T11:30:00Z"):
    return {"id": tid, "assignee_name": who, "work_type": kind,
            "account": account, "marketplace_name": market, "due_at": due}


# --- Daily Overview ---------------------------------------------------------------------------

def test_counts_cover_the_whole_workday_scope():
    """The scope is the Dashboard's Today view, carried work included.

    The bug this replaces: counts covered only newly created tasks, so
    Sharmilan's 13-task day showed as 1.
    """
    by_id = {1351: task(1351), 1352: task(1352), 1399: task(1399)}
    fr = frozen(1351, 1352, 1399)
    fr["classification"] = {"1351": "NEW_TODAY", "1352": "NEW_TODAY",
                            "1399": "CARRIED"}
    rows = pub.overview_rows(fr, recon((1351, "COMPLETED")), by_id)
    assert len(rows) == 1
    assert rows[0][4] == 3                    # all three, not just the new ones
    assert "2 new today" in rows[0][3] and "1 carried over" in rows[0][3]
    assert "Carried-over work is counted" in rows[0][15]


def test_one_row_per_employee_busiest_first():
    by_id = {1: task(1, "Jarsini"), 2: task(2, "Jarsini"), 3: task(3, "Kobiga")}
    rows = pub.overview_rows(frozen(1, 2, 3), recon(), by_id)
    assert [(r[1], r[4]) for r in rows] == [("Jarsini", 2), ("Kobiga", 1)]


def test_task_types_are_counted_in_their_own_columns():
    by_id = {1: task(1, kind="OPTIMIZATION"), 2: task(2, kind="NEW_LISTING"),
             3: task(3, kind="ADMIN_MANUAL_SKU")}
    row = pub.overview_rows(frozen(1, 2, 3), recon(), by_id)[0]
    assert (row[5], row[6], row[7]) == (1, 1, 1)
    assert row[4] == 3


def test_claimed_done_follows_the_source_status():
    """The bug: completion is COMPLETED, and the code looked for DONE."""
    by_id = {1: task(1), 2: task(2)}
    row = pub.overview_rows(frozen(1, 2),
                            recon((1, "COMPLETED"), (2, "NOT_STARTED")), by_id)[0]
    assert row[11] == 1


def test_evidence_verified_comes_from_the_diff_not_from_a_state_change():
    """The bug: `moved` only says the state changed since 11:30.

    A task can move IN_PROGRESS -> COMPLETED and carry no evidence at all, so
    counting `moved` as verified credited work nobody could see.
    """
    by_id = {1: task(1), 2: task(2)}
    evidence = {"1": {"evidence_state": "VERIFIED"},
                "2": {"evidence_state": "NOT_AUTOMATICALLY_VERIFIABLE"}}
    row = pub.overview_rows(frozen(1, 2),
                            recon((1, "COMPLETED"), (2, "COMPLETED")),
                            by_id, evidence)[0]
    assert row[11] == 2         # both claimed done
    assert row[12] == 1         # only one is backed by evidence
    assert row[13] == 1         # the other is pending review


def test_claimed_done_and_evidence_verified_are_allowed_to_disagree():
    """That disagreement is the report's main finding; it must not be smoothed."""
    by_id = {1: task(1)}
    row = pub.overview_rows(frozen(1), recon((1, "COMPLETED")), by_id,
                            {"1": {"evidence_state": "NOT_ASSESSED"}})[0]
    assert row[11] == 1 and row[12] == 0


def test_the_account_name_is_not_lost():
    """`seller_account_name` is in no payload; the field is `account`."""
    row = pub.overview_rows(frozen(1), recon(), {1: task(1)})[0]
    assert row[2] == "LEDSone DE / Germany"


def test_the_eod_columns_stay_empty_and_say_no_source():
    row = pub.overview_rows(frozen(1), recon(), {1: task(1)})[0]
    assert row[9] == ""                     # EOD Submitted At
    assert row[10] == "NO SOURCE"           # EOD Status


def test_overall_qa_is_blank_because_no_rule_is_approved():
    row = pub.overview_rows(frozen(1), recon((1, "COMPLETED")), {1: task(1)})[0]
    assert row[14] == ""


def test_the_checkpoint_cell_carries_the_real_time_and_the_breakdown():
    row = pub.overview_rows(frozen(1), recon(), {1: task(1)})[0]
    assert row[3] == "seen 11:30 | 1 new today"


def test_the_overview_matches_its_destination_width():
    rows = pub.overview_rows(frozen(1), recon(), {1: task(1)})
    sw.check_values("Daily Overview", rows)
    assert len(rows[0]) == sw.TABS["Daily Overview"]


# --- Task Evidence Details --------------------------------------------------------------------

def test_evidence_covers_the_baseline_ids_only():
    details = {"1351": detail(1351), "1399": detail(1399)}
    rows = pub.evidence_rows(frozen(1351), details, {}, WORKDAY, "now")
    assert [r[1] for r in rows] == ["1351"]


def test_a_provisional_pass_never_reaches_the_sheet():
    """evaluate() emits PASS for some tasks. No QA rule has been approved."""
    evals = {"1351": {"qa_provisional": "PASS", "qa_reason": "coverage matched"}}
    row = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, evals,
                            WORKDAY, "now")[0]
    assert row[41] == ""
    assert row[42] == "coverage matched"        # the reasoning is kept


def test_a_provisional_fail_is_suppressed_too():
    evals = {"1351": {"qa_provisional": "FAIL"}}
    row = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, evals,
                            WORKDAY, "now")[0]
    assert row[41] == ""


@pytest.mark.parametrize("verdict", ["REVIEW", "NOT_ASSESSED"])
def test_review_and_not_assessed_are_kept(verdict):
    """These ask for a human; they do not stand in for one."""
    evals = {"1351": {"qa_provisional": verdict}}
    row = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, evals,
                            WORKDAY, "now")[0]
    assert row[41] == verdict


def test_a_missing_detail_is_not_fabricated():
    row = pub.evidence_rows(frozen(1351), {}, {}, WORKDAY, "now")[0]
    assert row[1] == "1351"
    assert row[37] == "NO SOURCE"
    assert "could not be retrieved" in row[38]
    assert row[41] == ""
    assert sum(1 for c in row if c == "") >= 35      # nothing invented


def test_evidence_matches_its_destination_width():
    rows = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, {}, WORKDAY, "now")
    sw.check_values("Task Evidence Details", rows)
    assert len(rows[0]) == 45


# --- Rules & Access: read, never written ------------------------------------------------------

class RulesApi:
    def __init__(self, r5):
        self.r5 = r5
        self.writes, self.clears = [], []

    def read_cell(self, tab, row, col):
        return self.r5 if (tab, row, col) == ("Rules & Access", 5, 4) else ""

    def values_update(self, a1, values):
        self.writes.append(a1)
        return {}

    def values_clear(self, a1):
        self.clears.append(a1)
        return {}

    def last_row(self, tab):
        return 33


LIVE = {"total": 38, "OPTIMIZATION": 26, "NEW_LISTING": 12, "MANUAL": 0}


def test_matching_figures_report_no_drift_and_write_nothing():
    api = RulesApi("38 tasks on 2026-12-03: 26 OPTIMIZATION, 12 NEW_LISTING, 0 MANUAL")
    assert pub.rules_drift(api, LIVE) == []
    assert api.writes == [] and api.clears == []


def test_drift_is_reported_without_rewriting_the_prose():
    api = RulesApi("37 tasks on 2026-12-03: 26 OPTIMIZATION, 11 NEW_LISTING, 0 MANUAL")
    notes = pub.rules_drift(api, LIVE)
    assert notes and "NOT rewritten" in notes[-1]
    assert "38 tasks" in notes[1] and "12 NEW_LISTING" in notes[1]
    assert api.writes == [] and api.clears == []


def test_an_unreadable_rules_cell_is_reported_not_guessed():
    assert "not checked" in pub.rules_drift(RulesApi(""), LIVE)[0]


def test_rules_and_access_is_not_in_the_writable_tabs():
    """A plan that included it would clear a human-authored register."""
    assert "Rules & Access" not in pub.WRITABLE_TABS


# --- the partial-write bug the live run caught ------------------------------------------------

@pytest.mark.parametrize("bad", [["images", "title"], {"a": 1}, {1, 2}])
def test_a_non_scalar_cell_is_refused_before_anything_is_sent(bad):
    """The bug: a list cell passed validation and the API rejected it mid-run,
    after three tabs had already been written."""
    rows = [["2026-12-03", "1351"] + [bad] + [""] * 42]
    with pytest.raises(sw.WriteRefused) as exc:
        sw.check_values("Task Evidence Details", rows)
    assert "not a value a cell can hold" in str(exc.value)


def test_nothing_is_written_when_one_row_is_invalid():
    api = sw.FakeSheets(rows_present={"Task Evidence Details": 41})
    writer = sw.SheetWriter(api)
    rows = [["2026-12-03", "1351"] + [["a", "b"]] + [""] * 42]
    with pytest.raises(sw.WriteRefused):
        writer.write_tab("Task Evidence Details", rows, previous_last_row=41)
    assert api.updates == [] and api.clears == []


def test_structured_evaluation_fields_are_flattened_to_text():
    evals = {"1351": {"requested_fields": ["images", "title"],
                      "checklist_missing": [], "material_changes": 3}}
    row = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, evals,
                            WORKDAY, "now")[0]
    assert row[9] == "images, title"
    sw.check_values("Task Evidence Details", [row])


def test_every_evidence_cell_is_a_scalar_on_real_shaped_input():
    evals = {"1351": {"requested_fields": ["a"], "changed_fields": ["b", "c"],
                      "verification_checks": {"x": "y"},
                      "not_verifiable_fields": ["d"], "coverage_detail": ["e"]}}
    row = pub.evidence_rows(frozen(1351), {"1351": detail(1351)}, evals,
                            WORKDAY, "now")[0]
    assert all(isinstance(c, (str, int, float, bool)) or c is None for c in row)


# --- the stale saved filter that hid nine correct rows ----------------------------------------

def test_dead_filter_values_are_dropped():
    """The bug: the tab's filter still hid carry-age strings from an earlier
    build, so nine correctly written rows of today's tasks were invisible."""
    api = sw.FakeSheets()
    api.criteria = {"Assigned Tasks":
                    {"14": {"hiddenValues": ["26 days", "36 days", "1 days"]}}}
    rows = [[""] * 14 + ["NEW TODAY"] + [""]]
    notes = sw.prune_dead_filters(api, "Assigned Tasks", rows)
    assert api.filter_writes == [("Assigned Tasks", {})]
    assert "no longer appear" in notes[0]


def test_a_value_still_present_is_left_hidden():
    """Somebody may have hidden it on purpose; that decision is theirs."""
    api = sw.FakeSheets()
    api.criteria = {"Assigned Tasks":
                    {"14": {"hiddenValues": ["CARRIED", "26 days"]}}}
    rows = [[""] * 14 + ["NEW TODAY"] + [""],
            [""] * 14 + ["CARRIED"] + [""]]
    notes = sw.prune_dead_filters(api, "Assigned Tasks", rows)
    assert api.filter_writes == [("Assigned Tasks", {14: ["CARRIED"]})]
    assert any("kept 1 deliberately hidden" in n for n in notes)


def test_a_tab_with_no_criteria_is_not_touched():
    api = sw.FakeSheets()
    assert sw.prune_dead_filters(api, "Daily Overview", [["a"]]) == []
    assert api.filter_writes == []


def test_an_empty_criteria_spec_is_not_treated_as_hiding_anything():
    api = sw.FakeSheets()
    api.criteria = {"Assigned Tasks": {"4": {}}}
    assert sw.prune_dead_filters(api, "Assigned Tasks", [["a"] * 16]) == []
    assert api.filter_writes == []
