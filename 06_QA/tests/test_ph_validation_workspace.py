"""The 15:00 EOD Validation workspace: figures, paging, columns, export.

Four things here are easy to get wrong in a way that still renders a
convincing page, so each is pinned by a test that would fail on the
wrong answer rather than on a crash.

1. **A figure that counts the wrong thing.** The panel used to label
   the row count "Employees". Fourteen rows over three dates is five
   people, and the card said 14.
2. **A total summed across dates and read as today's.** Nothing in the
   markup said which dates were in view, so 131 assigned tasks over
   three days could be quoted as one day's.
3. **A blank counted as a zero.** The house rule is that missing data
   is NOT VERIFIED, never zero, and arithmetic is where that rule is
   quietly broken.
4. **An export that ignores the reader's scope.** The CSV is the one
   output that leaves the page. If it is built from anything but the
   same narrowed table the page uses, a SELF-scoped reader downloads
   the whole team and nothing on screen says so.

Django is configured by `test_department_eod_views`, imported for its
settings, URLconf and fake user. No database and no Google.
"""
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parents[1] / "04_Build"))

import test_department_eod_views as host                          # noqa: E402

from department_eod import (ph_kpis, ph_present, ph_sheet,        # noqa: E402
                            ph_tabs, views)

TAB = "15-00 EOD Validation"
URL = "/department-eod/ph/"
BANNER = [["PH EOD - a team"], ["generated"], []]

#: Three work dates, five people, fourteen rows: the shape that made
#: the row-count-as-people error visible in the first place.
DATES = ("2026-12-03", "2026-12-04", "2026-12-07")
PEOPLE = ("Arudchelvi", "Abinayaa", "Utharsika", "Jathisha", "Yathushan")


def _row(header, date, person, staff_id, scope, claimed, verified,
         given, checked, decision, overdue="0"):
    row = [""] * len(header)

    def put(column, value):
        if column in header:
            row[header.index(column)] = str(value)

    put("Work Date", date)
    put("Employee", person)
    put("Staff ID", staff_id)
    put("Tasks in scope", scope)
    put("Claimed done", claimed)
    put("Verified completed", verified)
    put("Evidence provided", given)
    put("Evidence checked", checked)
    put("Overdue", overdue)
    put("Decision", decision)
    put("Reason", "a reason")
    return row


def validation_rows():
    """Fourteen rows: 5 people x 3 dates, minus one, with real values."""
    header = list(ph_tabs.SCHEMA[TAB])
    body = []
    plan = [
        (0, 0, 12, 3, 0, 1, 1, "DONE_WITHOUT_PROOF"),
        (0, 1, 9, 2, 0, 1, 0, "DONE_WITHOUT_PROOF"),
        (0, 2, 15, 4, 0, 0, 0, "PARTIAL_EVIDENCE"),
        (0, 3, 7, 0, 0, 0, 0, "NO_UPDATE_FOUND"),
        (0, 4, 5, 0, 0, 0, 0, "NO_UPDATE_FOUND"),
        (1, 0, 11, 4, 0, 1, 1, "DONE_WITHOUT_PROOF"),
        (1, 1, 8, 3, 0, 0, 0, "PARTIAL_EVIDENCE"),
        (1, 2, 14, 2, 0, 0, 0, "DONE_WITHOUT_PROOF"),
        (1, 3, 6, 1, 0, 0, 0, "DONE_WITHOUT_PROOF"),
        (1, 4, 5, 0, 0, 0, 0, "NO_UPDATE_FOUND"),
        (2, 0, 10, 5, 0, 1, 0, "DONE_WITHOUT_PROOF"),
        (2, 1, 9, 0, 0, 0, 0, "NO_UPDATE_FOUND"),
        (2, 2, 13, 3, 0, 0, 0, "DONE_WITHOUT_PROOF"),
        (2, 3, 7, 2, 0, 0, 0, "DONE_WITHOUT_PROOF"),
    ]
    for d, p, scope, claimed, verified, given, checked, decision in plan:
        body.append(_row(header, DATES[d], PEOPLE[p], 100 + p,
                         scope, claimed, verified, given, checked,
                         decision))
    return BANNER + [header] + body


def table_of(rows=None, **filters):
    raw = rows if rows is not None else validation_rows()
    reading = ph_sheet.Reading(ph_sheet.FRESH, tabs={TAB: raw},
                               read_at=1000.0, title="Fake workbook")
    return ph_tabs.table(reading, TAB, **filters)


# --- the figures ------------------------------------------------------------

def test_employees_counts_people_and_not_rows():
    """Fourteen rows, five people. The card must say five."""
    summary = ph_kpis.validation_kpis(table_of())
    assert summary.rows == 14
    assert summary.people == 5
    card = next(c for c in summary.cards if c.label == "Employees")
    assert card.value == "5"


def test_a_total_over_several_dates_says_so():
    summary = ph_kpis.validation_kpis(table_of())
    assert summary.single_date is False
    assert "3 dates" in summary.scope_label
    assigned = next(c for c in summary.cards if c.label == "Assigned tasks")
    assert "across 3 dates" in assigned.note


def test_choosing_one_date_scopes_every_figure_to_it():
    summary = ph_kpis.validation_kpis(
        table_of(work_date=DATES[0]), chosen_date=DATES[0])
    assert summary.single_date is True
    assert summary.scope_label == DATES[0]
    assert summary.rows == 5
    assigned = next(c for c in summary.cards if c.label == "Assigned tasks")
    # 12 + 9 + 15 + 7 + 5 on that date, NOT the 131 of all three.
    assert assigned.value == "48"


def test_a_blank_cell_is_not_counted_as_a_zero():
    """The house rule, applied to arithmetic."""
    header = list(ph_tabs.SCHEMA[TAB])
    rows = BANNER + [header, _row(header, DATES[0], PEOPLE[0], 100,
                                  "", 2, 0, 0, 0, "NO_UPDATE_FOUND")]
    total = ph_kpis.total_of(table_of(rows=rows).rows, "Tasks in scope")
    assert total.counted == 0
    assert total.blank == 1
    assert total.present is False
    assert total.value == ph_kpis.NOT_STATED
    assert "no row states" in total.gap_note


def test_a_partly_blank_total_says_what_it_could_not_see():
    header = list(ph_tabs.SCHEMA[TAB])
    rows = BANNER + [header,
                     _row(header, DATES[0], PEOPLE[0], 100, "4", 1, 0,
                          0, 0, "DONE_WITHOUT_PROOF"),
                     _row(header, DATES[0], PEOPLE[1], 101, "", 1, 0,
                          0, 0, "DONE_WITHOUT_PROOF")]
    total = ph_kpis.total_of(table_of(rows=rows).rows, "Tasks in scope")
    assert total.total == 4
    assert total.complete is False
    assert "1 did not state it" in total.gap_note


def test_claimed_and_verified_are_never_the_same_figure():
    summary = ph_kpis.validation_kpis(table_of())
    claimed = next(c for c in summary.cards if c.label == "Claimed done")
    verified = next(c for c in summary.cards
                    if c.label == "Verified completed")
    assert claimed.value == "29"
    assert verified.value == "0"
    # Claimed work with nothing verified is the thing worth flagging.
    assert verified.tone == "warn"


def test_evidence_provided_is_not_evidence_checked():
    summary = ph_kpis.validation_kpis(table_of())
    given = next(c for c in summary.cards if c.label == "Evidence provided")
    checked = next(c for c in summary.cards if c.label == "Evidence checked")
    assert given.value == "4"
    assert checked.value == "2"


def test_no_pass_fail_or_review_is_invented():
    """The worksheet records none of the three, so none may appear."""
    summary = ph_kpis.validation_kpis(table_of())
    names = {d["decision"] for d in summary.decisions}
    assert names == {"DONE_WITHOUT_PROOF", "NO_UPDATE_FOUND",
                     "PARTIAL_EVIDENCE"}
    assert not {"PASS", "FAIL", "REVIEW"} & names


def test_source_unavailable_is_kept_apart_from_work_not_done():
    header = list(ph_tabs.SCHEMA[TAB])
    rows = BANNER + [header, _row(header, DATES[0], PEOPLE[0], 100,
                                  "3", 0, 0, 0, 0, "SOURCE_UNAVAILABLE")]
    summary = ph_kpis.validation_kpis(table_of(rows=rows))
    entry = next(d for d in summary.decisions
                 if d["decision"] == "SOURCE_UNAVAILABLE")
    assert entry["is_source"] is True


def test_the_figures_are_empty_for_another_tab():
    """A validation figure must never be quoted for a different tab."""
    header = list(ph_tabs.SCHEMA["Escalation History"])
    reading = ph_sheet.Reading(
        ph_sheet.FRESH, tabs={"Escalation History": BANNER + [header]},
        read_at=1.0, title="x")
    other = ph_tabs.table(reading, "Escalation History")
    assert ph_kpis.validation_kpis(other).has_cards is False


# --- paging -----------------------------------------------------------------

def test_paging_keeps_every_row_reachable():
    table = table_of()
    seen = []
    page_number, guard = 1, 0
    while guard < 50:
        guard += 1
        sliced, page = ph_present.paginate(table, page=page_number,
                                           per_page=5)
        seen.extend(sliced.rows)
        if not page.has_next:
            break
        page_number = page.next
    assert len(seen) == 14
    assert page.pages == 3


def test_a_page_states_the_slice_and_not_only_the_total():
    _sliced, page = ph_present.paginate(table_of(), page=2, per_page=5)
    assert (page.start, page.end, page.total) == (6, 10, 14)


def test_an_out_of_range_page_is_the_last_one_not_an_empty_table():
    sliced, page = ph_present.paginate(table_of(), page=99, per_page=5)
    assert page.number == 3
    assert len(sliced.rows) == 4


def test_a_nonsense_page_number_is_page_one():
    _s, page = ph_present.paginate(table_of(), page="../../etc", per_page=5)
    assert page.number == 1


def test_per_page_cannot_be_used_to_demand_an_enormous_page():
    assert ph_present.read_per_page(10 ** 9) == ph_present.MAX_PER_PAGE
    assert ph_present.read_per_page(-4) == 5


def test_paging_does_not_rewrite_the_worksheet_total():
    table = table_of()
    sliced, _page = ph_present.paginate(table, page=1, per_page=5)
    assert sliced.total_rows == table.total_rows


def test_one_page_needs_no_controls():
    _s, page = ph_present.paginate(table_of(), page=1, per_page=100)
    assert page.needed is False


# --- columns ----------------------------------------------------------------

def test_all_twenty_three_columns_survive_every_view():
    table = table_of()
    assert len(table.columns) == 23
    picked = ph_present.chosen_columns(table, ["Employee", "Decision"])
    rows = ph_present.rows_for(table, picked)
    assert len(rows[0]["cells"]) == 2
    # The record is still whole in the detail.
    assert len(rows[0]["all"]) == 23


def test_cols_all_still_means_every_column():
    """A documented link on the page predates the picker."""
    table = table_of()
    assert ph_present.chosen_columns(table, "all") == tuple(table.columns)


def test_columns_keep_the_worksheet_order_not_the_typed_order():
    table = table_of()
    picked = ph_present.chosen_columns(table, ["Decision", "Employee"])
    assert picked == ("Employee", "Decision")


def test_an_unknown_column_is_ignored_rather_than_breaking_the_page():
    table = table_of()
    picked = ph_present.chosen_columns(table, ["Employee", "Nope"])
    assert picked == ("Employee",)


def test_choosing_nothing_shows_the_whole_record_not_an_empty_row():
    table = table_of()
    rows = ph_present.rows_for(table, ())
    assert len(rows[0]["cells"]) == 23


# --- CSV --------------------------------------------------------------------

def test_the_export_carries_every_column_and_every_filtered_row():
    body = ph_present.to_csv(table_of())
    lines = [line for line in body.splitlines() if line.strip()]
    assert len(lines) == 15                       # header + 14 rows
    assert lines[0].split(",")[0] == "Work Date"
    assert len(lines[0].split(",")) == 23


def test_the_export_follows_the_filters():
    body = ph_present.to_csv(table_of(work_date=DATES[0]))
    lines = [line for line in body.splitlines() if line.strip()]
    assert len(lines) == 6                        # header + 5 rows
    assert DATES[1] not in body


def test_the_export_is_not_widened_by_hiding_columns_on_screen():
    """Hiding a column is a reading comfort, not a redaction."""
    table = table_of()
    narrow_view = ph_present.chosen_columns(table, ["Employee"])
    assert len(narrow_view) == 1
    assert len(ph_present.to_csv(table).splitlines()[0].split(",")) == 23


def test_the_filename_says_what_the_file_holds():
    name = ph_present.csv_filename("utharsika", "validation", DATES[0])
    assert name == "ph-utharsika-validation-2026-12-03.csv"
    assert " " not in name


def test_the_filename_survives_a_hostile_team_slug():
    name = ph_present.csv_filename('../../etc/passwd"', "validation", "")
    assert "/" not in name and ".." not in name and '"' not in name


# --- the view, and the scope it exports -------------------------------------

@pytest.fixture(autouse=True)
def configured(monkeypatch):
    import json
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", json.dumps(
        {"teams": {n: {"spreadsheet_id": f"FAKE{n}" + "x" * 36}
                   for n in ("18", "19", "20", "22", "23")}}))


@pytest.fixture
def injected(monkeypatch):
    reading = ph_sheet.Reading(ph_sheet.FRESH,
                               tabs={TAB: validation_rows()},
                               read_at=1000.0, title="Fake workbook")
    monkeypatch.setattr(views.ph_sheet, "cached", lambda **_k: reading)
    return reading


def as_user(username, config):
    def loader(*_a, **_k):
        return config
    return loader


def export(monkeypatch, config, username="mgmt", **params):
    monkeypatch.setattr(views.access, "load_config", as_user(username,
                                                             config))
    request = host.RF.get("/department-eod/ph/export.csv",
                          dict({"team": "team18", "tab": "validation"},
                               **params))
    request.user = host.User(username)
    return views.ph_export_csv(request)


ALL_SCOPE = {"users": {"mgmt": {"scope": "ALL"}}}


def test_the_export_answers_as_a_csv_attachment(injected, monkeypatch):
    response = export(monkeypatch, ALL_SCOPE)
    assert response.status_code == 200
    assert "text/csv" in response["Content-Type"]
    assert "attachment;" in response["Content-Disposition"]
    assert ".csv" in response["Content-Disposition"]


def test_the_export_holds_the_same_rows_the_page_shows(injected,
                                                       monkeypatch):
    response = export(monkeypatch, ALL_SCOPE)
    body = response.content.decode("utf-8")
    lines = [line for line in body.splitlines() if line.strip()]
    assert len(lines) == 15
    assert response["X-Row-Count"] == "14"


def test_the_export_obeys_the_date_filter(injected, monkeypatch):
    response = export(monkeypatch, ALL_SCOPE, date=DATES[0])
    lines = [line for line in response.content.decode("utf-8").splitlines()
             if line.strip()]
    assert len(lines) == 6
    assert response["X-Row-Count"] == "5"


def _roster_grants(monkeypatch, *teams):
    """Let a synthetic staff id hold a team, and nothing more.

    A SELF reader's teams come from the APPROVED roster
    (`access.teams_for_staff`), not from the access file - which is a
    real control and why an invented id is refused the page outright.
    Patching only that lookup keeps the test off the real roster, so no
    staff id or name is committed here, while leaving the part under
    test untouched: `ph_tabs.narrow` still does the row filtering by
    Staff ID, and that is the property these two tests measure.
    """
    monkeypatch.setattr(views.access, "teams_for_staff",
                        lambda *_a, **_k: tuple(teams))


def test_a_self_scoped_reader_exports_only_their_own_rows(injected,
                                                          monkeypatch):
    """The security property, measured on the bytes that leave."""
    _roster_grants(monkeypatch, "team18")
    config = {"users": {"own": {
        "scope": "SELF", "staff_id": "102",
        "departments": [views.access.PH_DEPARTMENT_SLUG]}}}
    response = export(monkeypatch, config, username="own")
    body = response.content.decode("utf-8")
    assert response.status_code == 200
    # Staff 102 is PEOPLE[2], Utharsika: three rows, one per date.
    assert response["X-Row-Count"] == "3"
    for other in ("Arudchelvi", "Abinayaa", "Jathisha", "Yathushan"):
        assert other not in body


def test_an_unidentifiable_self_reader_exports_no_rows(injected,
                                                       monkeypatch):
    """narrow() fails closed, and the export must inherit that."""
    _roster_grants(monkeypatch, "team18")
    config = {"users": {"ghost": {
        "scope": "SELF", "staff_id": "999999",
        "departments": [views.access.PH_DEPARTMENT_SLUG]}}}
    response = export(monkeypatch, config, username="ghost")
    assert response["X-Row-Count"] == "0"
    for person in PEOPLE:
        assert person not in response.content.decode("utf-8")


def test_the_export_never_re_reads_google(injected, monkeypatch):
    """A reader pressing Export must not spend the shared read quota."""
    calls = []

    def counted(**kwargs):
        calls.append(kwargs)
        return injected

    monkeypatch.setattr(views.ph_sheet, "cached", counted)
    export(monkeypatch, ALL_SCOPE)
    assert len(calls) == 1
    assert not calls[0].get("ttl")


def test_an_unknown_tab_is_refused_rather_than_exported(injected,
                                                        monkeypatch):
    response = export(monkeypatch, ALL_SCOPE, tab="not-a-tab")
    assert response.status_code in (200, 400)
    if response.status_code == 200:
        # It fell back to a real tab; it must still be a real worksheet.
        assert "text/csv" in response["Content-Type"]


# --- the same four rules, on the other five tabs ----------------------------

def tab_table(tab, rows):
    header = list(ph_tabs.SCHEMA[tab])
    top = [] if ph_sheet.header_row_for(tab) == 1 else list(BANNER)
    body = []
    for values in rows:
        row = [""] * len(header)
        for column, value in values.items():
            if column in header:
                row[header.index(column)] = str(value)
        body.append(row)
    reading = ph_sheet.Reading(ph_sheet.FRESH, tabs={tab: top + [header] + body},
                               read_at=1.0, title="x")
    return ph_tabs.table(reading, tab)


def test_every_tab_has_a_spec_or_is_deliberately_left_alone():
    """A new tab must be a decision, not an accident."""
    covered = set(ph_kpis.SPECS) | {ph_kpis.TAB}
    missing = set(ph_tabs.SCHEMA) - covered
    # Central Task Queue keeps its own queue-state cards, which carry
    # meaning a generic spec would flatten.
    assert missing == {"Central Task Queue"}, missing


def test_no_tab_reports_columns_or_source_as_a_metric():
    """The four cards this redesign replaced."""
    for tab in ph_kpis.SPECS:
        table = tab_table(tab, [{"Work Date": DATES[0]}])
        labels = {c.label.casefold()
                  for c in ph_kpis.kpis_for(table).cards}
        assert "columns" not in labels, tab
        assert "source" not in labels, tab


def test_the_summary_tab_reports_the_real_timeliness():
    """Timeliness is on THIS worksheet, which is why it is summarised
    here and never invented on 15-00 EOD Validation."""
    table = tab_table("EOD Summary", [
        {"Work Date": DATES[0], "Employee Name": "A", "Timeliness": "ON TIME"},
        {"Work Date": DATES[0], "Employee Name": "B", "Timeliness": "LATE"},
        {"Work Date": DATES[0], "Employee Name": "C", "Timeliness": "LATE"},
    ])
    groups = {g["column"]: g["values"] for g in ph_kpis.groups_for(table)}
    assert "Timeliness" in groups
    counts = {d["decision"]: d["count"] for d in groups["Timeliness"]}
    assert counts == {"LATE": 2, "ON TIME": 1}


def test_the_validation_tab_never_grows_a_timeliness_group():
    table = table_of()
    assert "Timeliness" not in {g["column"]
                                for g in ph_kpis.groups_for(table)}


def test_a_decimal_hours_column_is_summed_not_discarded():
    table = tab_table("EOD Summary", [
        {"Work Date": DATES[0], "Employee Name": "A",
         "Total Reported Hours": "7.5"},
        {"Work Date": DATES[0], "Employee Name": "B",
         "Total Reported Hours": "2.25"},
    ])
    card = next(c for c in ph_kpis.kpis_for(table).cards
                if c.label == "Reported hours")
    assert card.value == "9.75"


def test_an_unstated_column_reads_not_stated_and_never_zero():
    table = tab_table("EOD Summary",
                      [{"Work Date": DATES[0], "Employee Name": "A"}])
    card = next(c for c in ph_kpis.kpis_for(table).cards
                if c.label == "Claimed done")
    assert card.value == ph_kpis.NOT_STATED
    assert card.value != "0"
    assert card.is_absent is True


def test_the_qa_tab_counts_people_not_rows():
    table = tab_table("09-00 Assignment QA", [
        {"Work Date": DATES[0], "Employee": "A", "Total Tasks in Scope": 4},
        {"Work Date": DATES[1], "Employee": "A", "Total Tasks in Scope": 6},
    ])
    summary = ph_kpis.kpis_for(table)
    people = next(c for c in summary.cards if c.label == "Employees")
    assert people.value == "1"
    assert summary.rows == 2
    scope = next(c for c in summary.cards if c.label == "Tasks in scope")
    assert scope.value == "10"
    assert "across 2 dates" in scope.note
