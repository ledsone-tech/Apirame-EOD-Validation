"""Activity & EOD rows, and the three approved header renames.

What these guard, in order of how much damage each would do if it broke:

* a carried-over task must never reach the Activity tab (requirement 7)
* EOD Submitted At must stay empty, because no such event exists anywhere
  in the Dashboard (requirement 6)
* a COMPLETED source status must not become a PASS by itself (requirement 4)
* attribution, timestamps and proof references must survive (requirement 5)
* only the three approved header cells may change (requirements 9 and 10)
"""
from __future__ import annotations

import pytest

from collector import publish as pub
from collector import sheets_writer as sw

WORKDAY = "2026-12-03"


def frozen(*ids, **morning):
    return {
        "workday": WORKDAY,
        "task_ids": list(ids),
        "captured_at_colombo": "2026-12-03T11:30:00+05:30",
        "morning_state": {str(i): morning.get(str(i), {}) for i in ids},
        "classification": {str(i): "NEW_TODAY" for i in ids},
        "assignment_reasons": {str(i): {"reason": "carry_count 0"} for i in ids},
        "excluded": {"carried": [], "unknown": []},
    }


def detail(tid, *, fields=None, available=True, **task):
    base = {"id": tid, "assignee_name": "Jarsini", "work_type": "OPTIMIZATION",
            "state": "COMPLETED", "completion_summary": "Title and bullets rewritten",
            "completed_at": "2026-12-03T03:39:00Z",
            "work_submitted_at": "2026-12-03T03:30:00Z",
            "verification_outcome": "CHANGE_DETECTED",
            "verified_at": "2026-12-03T03:40:00Z",
            "listing_url": "https://www.ebay.co.uk/itm/1234"}
    base.update(task)
    return {"task": base,
            "diff": {"available": available, "fields": fields or []}}


# --- requirement 7: today's assignments only -------------------------------------------------

def test_a_carried_over_task_never_reaches_the_activity_tab():
    details = {"1351": detail(1351), "1399": detail(1399)}      # 1399 is carried
    rows = pub.activity_rows(frozen(1351), details, {}, WORKDAY)
    assert [r[1] for r in rows] == ["1351"]


def test_every_baseline_task_appears_even_with_no_evidence():
    """Silence is a finding. A task with an empty diff is still reported."""
    rows = pub.activity_rows(frozen(1351, 1352),
                             {"1351": detail(1351), "1352": detail(1352)},
                             {}, WORKDAY)
    assert sorted(r[1] for r in rows) == ["1351", "1352"]
    assert all(r[7] == "NONE" for r in rows)


def test_a_task_whose_detail_could_not_be_fetched_says_no_source():
    rows = pub.activity_rows(frozen(1351), {}, {}, WORKDAY)
    assert len(rows) == 1
    assert rows[0][6] == "NO SOURCE"
    assert rows[0][16] == "NO EVIDENCE"
    assert "could not be retrieved" in rows[0][17]


# --- requirement 6: no invented EOD submission ------------------------------------------------

def test_eod_submitted_at_is_always_empty():
    """The Dashboard records no end-of-day submission: no table, no field."""
    details = {"1351": detail(1351, fields=[
        {"field": "title", "state": "changed", "before": "old", "after": "new"}])}
    rows = pub.activity_rows(frozen(1351), details, {}, WORKDAY)
    assert rows and all(r[13] == "" for r in rows)


def test_a_completed_timestamp_is_not_borrowed_into_the_eod_column():
    details = {"1351": detail(1351, completed_at="2026-12-03T03:39:00Z")}
    row = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0]
    assert row[9] == "09:09"        # Action At carries it
    assert row[13] == ""            # EOD Submitted At does not


# --- requirement 4: COMPLETED is not a PASS ---------------------------------------------------

def test_a_completed_source_status_issues_no_pass_anywhere():
    details = {"1351": detail(1351, state="COMPLETED",
                              verification_outcome="CHANGE_DETECTED")}
    row = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0]
    assert "PASS" not in [str(c).upper() for c in row]


# --- requirement 5: attribution, timestamps, proof, verification ------------------------------

def test_attribution_timestamps_and_proof_are_preserved():
    details = {"1351": detail(1351, assignee_name="Powsteena", fields=[
        {"field": "item_specifics", "label": "Item specifics",
         "state": "changed", "before": "3 filled", "after": "9 filled"}])}
    row = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0]
    assert row[2] == "Powsteena"                       # employee
    assert row[7] == "Item specifics"                  # field changed
    assert row[8] == "3 filled -> 9 filled"            # before/after evidence
    assert row[10] == "09:00"                          # work submitted at
    assert row[11] == "CHANGE_DETECTED"                # verification outcome
    assert row[14] == "https://www.ebay.co.uk/itm/1234"
    assert row[15] == "YES"                            # proof checked


def test_one_row_per_changed_field():
    details = {"1351": detail(1351, fields=[
        {"field": "title", "state": "changed", "before": "a", "after": "b"},
        {"field": "bullets", "state": "changed", "before": "c", "after": "d"},
        {"field": "brand", "state": "unchanged", "before": "x", "after": "x"},
    ])}
    rows = pub.activity_rows(frozen(1351), details, {}, WORKDAY)
    assert [r[7] for r in rows] == ["title", "bullets"]      # unchanged is dropped


def test_long_evidence_is_truncated_but_reports_the_real_lengths():
    details = {"1351": detail(1351, fields=[
        {"field": "description", "state": "changed",
         "before": "x" * 400, "after": "y" * 900}])}
    cell = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0][8]
    assert "[400 -> 900 characters]" in cell
    assert len(cell) < 250


def test_rows_with_real_evidence_sort_above_silent_ones():
    details = {"1351": detail(1351),                                  # silent
               "1352": detail(1352, fields=[{"field": "title", "state": "changed",
                                             "before": "a", "after": "b"}])}
    rows = pub.activity_rows(frozen(1351, 1352), details, {}, WORKDAY)
    assert rows[0][1] == "1352"


def test_the_activity_tab_has_the_width_the_sheet_expects():
    details = {"1351": detail(1351)}
    rows = pub.activity_rows(frozen(1351), details, {}, WORKDAY)
    sw.check_values("Activity & EOD", rows)        # raises if a row is the wrong width
    assert len(rows[0]) == sw.TABS["Activity & EOD"]


# --- requirements 9 and 10: only three header cells change ------------------------------------

class HeaderApi:
    """Records writes and serves whatever the test says the cells hold."""

    def __init__(self, cells=None):
        self.cells = cells or {}
        self.writes = []

    def read_cell(self, tab, row, col):
        return self.cells.get((tab, row, col),
                              next((o for t, r, c, o, _ in sw.HEADER_FIXES
                                    if (t, r, c) == (tab, row, col)), ""))

    def values_update(self, a1_range, values):
        self.writes.append((a1_range, values))
        return {}

    def values_clear(self, a1_range):
        raise AssertionError("fix_headers must never clear anything")


def test_exactly_the_four_approved_cells_are_renamed():
    api = HeaderApi()
    sw.fix_headers(api)
    assert api.writes == [
        ("'Assigned Tasks'!K4", [["Task State at 11:30"]]),
        ("'Assigned Tasks'!L4", [["11:30 Snapshot At"]]),
        ("'Task Reconciliation'!G4", [["11:30 Assigned?"]]),
        ("'Task Reconciliation'!J4", [["Submitted by 17:55?"]]),
    ]


def test_the_cutoff_header_states_the_approved_cutoff():
    """The label and config/ebay_pilot.json must not drift apart."""
    from collector import settings
    cutoff = settings.reporting_cutoff_time().strftime("%H:%M")
    new = next(n for t, _r, c, _o, n in sw.HEADER_FIXES
               if t == "Task Reconciliation" and c == 10)
    assert cutoff in new, (new, cutoff)


def test_a_header_already_renamed_is_left_alone():
    api = HeaderApi({("Assigned Tasks", 4, 11): "Task State at 11:30"})
    report = sw.fix_headers(api)
    assert len(api.writes) == 3
    assert "already reads" in report[0]


def test_a_header_someone_else_edited_is_skipped_not_overwritten():
    api = HeaderApi({("Assigned Tasks", 4, 11): "State at the morning check"})
    report = sw.fix_headers(api)
    assert len(api.writes) == 3
    assert "SKIPPED" in report[0]
    assert "State at the morning check" in report[0]


def test_no_other_header_is_in_the_approved_list():
    """Four approved renames: three 09:00 -> 11:30 cells, plus the 17:45 -> 17:55
    cutoff label approved on 2026-12-04. Nothing else may be rewritten."""
    assert len(sw.HEADER_FIXES) == 4
    assert {t for t, _r, _c, _o, _n in sw.HEADER_FIXES} == {
        "Assigned Tasks", "Task Reconciliation"}
    assert all(row == 4 for _t, row, _c, _o, _n in sw.HEADER_FIXES)


# --- the two bugs the live read-back caught ---------------------------------------------------

def test_structured_values_are_summarised_not_dumped_as_python():
    """`item_specifics` is a list of dicts. str() on it writes a repr."""
    details = {"1351": detail(1351, fields=[
        {"field": "item_specifics", "state": "changed",
         "before": [{"name": "Pattern & Size", "values": ["A"]}],
         "after": [{"name": "Pattern & Size", "values": ["B"]},
                   {"name": "Watts", "values": ["5"]}]}])}
    cell = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0][8]
    assert cell == "1 item(s): Pattern & Size -> 2 item(s): Pattern & Size, Watts"
    assert "{" not in cell and "'" not in cell


def test_a_list_of_urls_is_reported_as_a_count_of_images():
    details = {"1351": detail(1351, fields=[
        {"field": "images", "state": "changed",
         "before": ["https://x/1.jpg"],
         "after": ["https://x/1.jpg", "https://x/2.jpg"]}])}
    assert pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0][8] == \
        "1 image(s) -> 2 image(s)"


def test_a_multiline_description_is_collapsed_to_one_line():
    details = {"1351": detail(1351, fields=[
        {"field": "description", "state": "changed",
         "before": "line one\n\nline two", "after": "changed\ntext"}])}
    cell = pub.activity_rows(frozen(1351), details, {}, WORKDAY)[0][8]
    assert "\n" not in cell
    assert cell == "line one line two -> changed text"


def test_a_shorter_write_clears_every_row_the_tab_already_held():
    """The bug: a tab holding 42 rows, written with 16, kept rows 17-42.

    They were real rows from an earlier build, so they read as today's work.
    The clear must reach the tab's ACTUAL last row, never a hardcoded guess.
    """
    api = sw.FakeSheets(rows_present={"Activity & EOD": 46})
    writer = sw.SheetWriter(api)
    rows = pub.activity_rows(frozen(1351), {"1351": detail(1351)}, {}, WORKDAY)
    writer.write_tab("Activity & EOD", rows, previous_last_row=api.last_row("Activity & EOD"))
    assert api.clears == ["'Activity & EOD'!A6:R46"]


def test_nothing_is_cleared_when_the_tab_was_already_empty():
    api = sw.FakeSheets(rows_present={"Activity & EOD": 4})
    writer = sw.SheetWriter(api)
    rows = pub.activity_rows(frozen(1351), {"1351": detail(1351)}, {}, WORKDAY)
    writer.write_tab("Activity & EOD", rows, previous_last_row=api.last_row("Activity & EOD"))
    assert api.clears == []
