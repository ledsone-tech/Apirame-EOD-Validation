"""ph_tabs: the sheet's own header, every column, and honest emptiness.

The failure this module exists to prevent is subtle: a tab that renders
"empty" while holding two hundred rows, because the reader assumed the
header was on row 1 when a two-row banner sits above it.
"""
import json
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "04_Build"))

from department_eod import ph_sheet, ph_tabs                    # noqa: E402

SCHEMAS = (REPO / "07_Evidence" / "ui_screenshots"
           / "2026-12-10_production_ph_workspace" / "tab_schemas.json")

BANNER = [["PH EOD - Utharsika Team"], ["generated 09:00"], []]


def reading_with(tab, rows, state=ph_sheet.FRESH):
    return ph_sheet.Reading(state, tabs={tab: rows}, read_at=1000.0)


def queue_rows(n=3, date="2026-12-10"):
    """A banner-topped Central Task Queue, header on row 4."""
    header = list(ph_tabs.SCHEMA["Central Task Queue"])
    out = list(BANNER) + [header]
    for i in range(n):
        row = [""] * len(header)
        row[header.index("Task ID")] = f"TMP-18-000{i}"
        row[header.index("Assigned To")] = ["Jathisha", "Abinayaa",
                                            "Utharsika"][i % 3]
        row[header.index("Task Title")] = f"Task number {i}"
        row[header.index("Assignment Date")] = date
        row[header.index("Sync Status")] = ["PENDING_SYNC", "SYNCED",
                                            "SYNC_FAILED"][i % 3]
        row[header.index("Current Status")] = "OPEN"
        row[header.index("Task Source")] = ["DISCORD_BOT", "TEAM_LEAD",
                                            "DASHBOARD"][i % 3]
        out.append(row)
    return out


# --- the header row is not always row 1 -------------------------------------

def test_a_banner_topped_tab_is_read_from_row_four():
    """The whole point. Assume row 1 and this tab reads empty."""
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue")
    assert t.header_row == 4
    assert t.state == ph_tabs.OK
    assert len(t.rows) == 3
    assert t.columns[0] == "Task ID"


def test_eod_summary_is_read_from_row_one():
    """It has no banner. Assume row 4 and its first three people vanish."""
    header = list(ph_tabs.SCHEMA["EOD Summary"])
    rows = [header] + [[f"K{i}"] + [""] * (len(header) - 1)
                       for i in range(3)]
    t = ph_tabs.table(reading_with("EOD Summary", rows), "EOD Summary")
    assert t.header_row == 1
    assert len(t.rows) == 3


def test_the_two_header_rows_really_differ_in_the_real_workbooks():
    """Pinned against the probe, so this is not an assumption."""
    if not SCHEMAS.exists():
        pytest.skip("schema probe evidence not present")
    data = json.loads(SCHEMAS.read_text(encoding="utf-8"))
    tabs = data["teams"]["team18"]["tabs"]
    assert tabs["EOD Summary"]["header_row"] == 1
    for tab in ("Central Task Queue", "09-00 Assignment QA",
                "Escalation History", "15-00 EOD Validation",
                "Today's Assignments"):
        assert tabs[tab]["header_row"] == 4, tab


@pytest.mark.parametrize("tab,row", [
    ("EOD Summary", 1), ("EOD Dashboard KPIs", 1),
    ("Central Task Queue", 4), ("09-00 Assignment QA", 4),
    ("Escalation History", 4), ("15-00 EOD Validation", 4),
    ("Today's Assignments", 4), ("Employee Task Updates", 4),
])
def test_header_row_for_knows_every_approved_tab(tab, row):
    assert ph_sheet.header_row_for(tab) == row


def test_an_archive_tab_inherits_its_live_tabs_header_row():
    assert ph_sheet.header_row_for(
        "Archive Today's Assignments 2026-12-09") == 4


# --- the schema is verified, not trusted ------------------------------------

def test_the_rendered_columns_come_from_the_sheet_not_from_the_schema():
    """A column inserted in the sheet must appear, in its real position."""
    header = list(ph_tabs.SCHEMA["Central Task Queue"])
    header.insert(2, "Brand New Column")
    rows = list(BANNER) + [header, ["x"] * len(header)]
    t = ph_tabs.table(reading_with("Central Task Queue", rows),
                      "Central Task Queue")
    assert t.columns[2] == "Brand New Column"
    assert "Brand New Column" in t.rows[0]
    assert t.state == ph_tabs.DRIFT
    assert "Brand New Column" in t.unexpected


def test_a_renamed_column_is_reported_not_hidden():
    header = list(ph_tabs.SCHEMA["09-00 Assignment QA"])
    header[header.index("Feed Health")] = "Feed Health v2"
    rows = list(BANNER) + [header, ["x"] * len(header)]
    t = ph_tabs.table(reading_with("09-00 Assignment QA", rows),
                      "09-00 Assignment QA")
    assert t.state == ph_tabs.DRIFT
    assert "Feed Health" in t.missing
    assert "Feed Health v2" in t.unexpected
    assert t.rows, "drift must still render the rows it found"
    assert "renamed or dropped" in t.note


def test_a_clean_schema_reports_no_drift():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(1)),
                      "Central Task Queue")
    assert t.state == ph_tabs.OK
    assert not t.missing and not t.unexpected


@pytest.mark.parametrize("tab", sorted(ph_tabs.SCHEMA))
def test_the_schema_matches_the_probed_workbooks(tab):
    """SCHEMA is evidence, not a guess: it must equal what was probed."""
    if not SCHEMAS.exists():
        pytest.skip("schema probe evidence not present")
    data = json.loads(SCHEMAS.read_text(encoding="utf-8"))
    for key, rec in data["teams"].items():
        info = (rec.get("tabs") or {}).get(tab)
        if info is None:
            continue
        assert tuple(info["columns"]) == ph_tabs.SCHEMA[tab], key


@pytest.mark.parametrize("tab,count", [
    ("09-00 Assignment QA", 17),
    ("15-00 EOD Validation", 23),
    ("Central Task Queue", 20),
    ("Escalation History", 22),
    ("EOD Summary", 25),
])
def test_the_column_counts_are_the_ones_the_instruction_names(tab, count):
    assert len(ph_tabs.SCHEMA[tab]) == count


# --- no rows is not zero rows -----------------------------------------------

def test_a_failed_reading_is_source_unavailable_not_empty():
    bad = ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="429 from Google")
    t = ph_tabs.table(bad, "Central Task Queue")
    assert t.state == ph_tabs.UNAVAILABLE
    assert not t.rows
    assert "not zero rows" in t.note
    assert "429" in t.note


def test_a_tab_absent_from_the_workbook_says_so():
    t = ph_tabs.table(reading_with("EOD Summary", [["a"]]),
                      "Escalation History")
    assert t.state == ph_tabs.ABSENT
    assert "not in this workbook" in t.note


def test_a_tab_with_a_header_and_no_data_is_empty_not_unavailable():
    header = list(ph_tabs.SCHEMA["Escalation History"])
    t = ph_tabs.table(
        reading_with("Escalation History", list(BANNER) + [header]),
        "Escalation History")
    assert t.state == ph_tabs.EMPTY
    assert t.columns == tuple(header)
    assert "no data rows" in t.note


def test_a_filter_that_matches_nothing_says_how_many_exist():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(5)),
                      "Central Task Queue", work_date="1999-01-01")
    assert t.state == ph_tabs.EMPTY
    assert t.total_rows == 5
    assert "holds 5 row(s), none matching" in t.note


def test_a_missing_header_renders_nothing_rather_than_guessing():
    t = ph_tabs.table(reading_with("Central Task Queue", list(BANNER)),
                      "Central Task Queue")
    assert t.state == ph_tabs.ABSENT
    assert "guessing which column is which" in t.note


# --- filters -----------------------------------------------------------------

def test_the_queue_filters_on_assignment_date_not_work_date():
    """The queue has no Work Date column. Filtering on one matches
    nothing and the tab reads empty while holding every task."""
    assert ph_tabs.DATE_COLUMN["Central Task Queue"] == "Assignment Date"
    assert "Work Date" not in ph_tabs.SCHEMA["Central Task Queue"]
    t = ph_tabs.table(reading_with("Central Task Queue",
                                   queue_rows(3, date="2026-12-10")),
                      "Central Task Queue", work_date="2026-12-10")
    assert len(t.rows) == 3


def test_the_employee_filter_uses_each_tabs_own_person_column():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue", person="jathisha")
    assert t.person_column == "Assigned To"
    assert len(t.rows) == 1
    assert t.rows[0]["Assigned To"] == "Jathisha"


def test_the_status_filter_prefers_sync_status_on_the_queue():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue", status="PENDING_SYNC")
    assert len(t.rows) == 1
    assert t.rows[0]["Sync Status"] == "PENDING_SYNC"


def test_search_looks_across_every_column():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue", search="number 2")
    assert len(t.rows) == 1


def test_search_and_filters_combine():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue", person="Abinayaa",
                      search="number 1")
    assert len(t.rows) == 1


def test_the_filter_options_come_from_the_data():
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue")
    assert t.people == ("Abinayaa", "Jathisha", "Utharsika")
    assert set(t.statuses) == {"PENDING_SYNC", "SYNCED", "SYNC_FAILED"}
    assert t.work_dates == ("2026-12-10",)


def test_work_dates_are_newest_first():
    rows = queue_rows(1, date="2026-12-08")
    rows += queue_rows(1, date="2026-12-10")[4:]
    rows += queue_rows(1, date="2026-12-09")[4:]
    t = ph_tabs.table(reading_with("Central Task Queue", rows),
                      "Central Task Queue")
    assert t.work_dates == ("2026-12-10", "2026-12-09", "2026-12-08")


def test_the_default_date_comes_from_the_data_not_the_clock():
    """On a Monday the newest date in the Sheet is Friday's."""
    t = ph_tabs.table(reading_with("Central Task Queue",
                                   queue_rows(1, date="2026-12-05")),
                      "Central Task Queue")
    assert ph_tabs.latest_work_date(t) == "2026-12-05"


def test_latest_work_date_of_nothing_is_empty_not_today():
    assert ph_tabs.latest_work_date() == ""
    assert ph_tabs.latest_work_date(ph_tabs.Table("x")) == ""


# --- column presentation ----------------------------------------------------

def test_every_column_is_rendered_somewhere():
    """Lead columns are a scroll order, not a filter."""
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(1)),
                      "Central Task Queue")
    assert set(t.lead_columns) | set(t.rest_columns) == set(t.columns)
    assert not set(t.lead_columns) & set(t.rest_columns)
    assert len(t.columns) == 20


def test_lead_columns_never_name_a_column_the_sheet_lacks():
    header = [c for c in ph_tabs.SCHEMA["Central Task Queue"]
              if c != "Task Source"]
    rows = list(BANNER) + [header, ["x"] * len(header)]
    t = ph_tabs.table(reading_with("Central Task Queue", rows),
                      "Central Task Queue")
    assert "Task Source" not in t.lead_columns
    assert all(c in t.columns for c in t.lead_columns)


def test_a_tab_with_no_lead_list_falls_back_to_its_first_columns():
    header = ["A", "B", "C"]
    rows = list(BANNER) + [header, ["1", "2", "3"]]
    t = ph_tabs.table(reading_with("Today's Assignments", rows),
                      "Today's Assignments")
    assert t.lead_columns == ("A", "B", "C")


# --- task origin -------------------------------------------------------------

def test_task_origin_is_a_real_column_not_inferred_from_the_title():
    """The instruction is explicit: never guess a task's origin from its
    title. The workbook carries Task Source, so it is read."""
    assert "Task Source" in ph_tabs.SCHEMA["Central Task Queue"]
    t = ph_tabs.table(reading_with("Central Task Queue", queue_rows(3)),
                      "Central Task Queue")
    assert {r["Task Source"] for r in t.rows} == {
        "DISCORD_BOT", "TEAM_LEAD", "DASHBOARD"}


def test_a_blank_task_source_stays_blank():
    """It renders as UNKNOWN in the template; nothing is invented here."""
    rows = queue_rows(1)
    header = rows[3]
    rows[4][header.index("Task Source")] = ""
    t = ph_tabs.table(reading_with("Central Task Queue", rows),
                      "Central Task Queue")
    assert t.rows[0]["Task Source"] == ""


# --- role scope, on dict rows -----------------------------------------------

def _table(tab, rows):
    header = list(ph_tabs.SCHEMA[tab])
    top = [] if ph_sheet.header_row_for(tab) == 1 else [["banner"], [], []]
    body = []
    for row in rows:
        cells = [""] * len(header)
        for column, value in row.items():
            cells[header.index(column)] = value
        body.append(cells)
    reading = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                               tabs={tab: top + [header] + body})
    return ph_tabs.table(reading, tab)


def test_narrow_keeps_only_the_readers_own_rows_by_staff_id():
    item = _table("15-00 EOD Validation",
                  [{"Employee": "A", "Staff ID": "136"},
                   {"Employee": "B", "Staff ID": "229"}])
    mine = ph_tabs.narrow(item, staff_id="136", name="A")
    assert len(mine.rows) == 1
    assert mine.rows[0]["Staff ID"] == "136"


def test_narrow_tolerates_a_staff_id_sheets_turned_into_a_float():
    item = _table("15-00 EOD Validation",
                  [{"Employee": "A", "Staff ID": "136.0"}])
    assert len(ph_tabs.narrow(item, staff_id="136").rows) == 1


def test_narrow_falls_back_to_the_name_where_there_is_no_staff_id_column():
    """The queue identifies a person by name only."""
    assert "Staff ID" not in ph_tabs.SCHEMA["Central Task Queue"]
    item = _table("Central Task Queue",
                  [{"Assigned To": "Utharsika", "Task Title": "x"},
                   {"Assigned To": "Jathisha", "Task Title": "y"}])
    mine = ph_tabs.narrow(item, staff_id="136", name="Jathisha")
    assert [r["Assigned To"] for r in mine.rows] == ["Jathisha"]


def test_narrow_shows_NOTHING_when_it_cannot_identify_the_reader():
    """It fails closed. Showing everyone's figures to someone scoped to
    their own is the failure that renders perfectly."""
    item = _table("Central Task Queue",
                  [{"Assigned To": "Utharsika"}, {"Assigned To": "X"}])
    out = ph_tabs.narrow(item, staff_id="136", name="")
    assert out.rows == ()
    assert "no rows are shown" in out.note.casefold()


def test_narrow_says_in_its_note_what_it_narrowed_on():
    item = _table("EOD Summary", [{"Employee Name": "A",
                                   "Canonical Staff ID": "136"}])
    out = ph_tabs.narrow(item, staff_id="136", name="A")
    assert "Canonical Staff ID == 136" in out.note


def test_narrow_leaves_an_unavailable_table_alone():
    reading = ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="429")
    item = ph_tabs.table(reading, "EOD Summary")
    assert ph_tabs.narrow(item, staff_id="136").state == ph_tabs.UNAVAILABLE


# --- queue states ------------------------------------------------------------

def test_a_published_row_is_the_one_with_a_bp_reference():
    item = _table("Central Task Queue", [
        {"Task ID": "TMP-18-1", "BP Ref (Phase 2)": "BP-1",
         "Sync Status": "SYNCED"},
        {"Task ID": "TMP-18-2", "Sync Status": "PENDING_SYNC"},
    ])
    states = ph_tabs.queue_states(item)
    assert states.published == 1
    assert states.pending_sync == 1


def test_a_sync_status_claiming_success_without_a_reference_is_not_published():
    """The cell is written by the same code that would be wrong about it."""
    item = _table("Central Task Queue",
                  [{"Task ID": "TMP-18-1", "Sync Status": "SYNCED"}])
    assert ph_tabs.queue_states(item).published == 0


def test_a_row_with_no_task_id_is_counted_not_skipped():
    """An id-less row is the shape of one a lead has just typed; skipping
    it hid an URGENT task for a whole day."""
    item = _table("Central Task Queue", [{"Task Title": "just typed"}])
    states = ph_tabs.queue_states(item)
    assert states.awaiting_id == 1
    assert states.total == 1


def test_cancelled_and_system_closed_rows_are_never_completions():
    item = _table("Central Task Queue", [
        {"Task ID": "T1", "Current Status": "CANCELLED"},
        {"Task ID": "T2", "Current Status": "QUALITY_HOLD"},
        {"Task ID": "T3", "BP Ref (Phase 2)": "BP-3"},
    ])
    states = ph_tabs.queue_states(item)
    assert states.system_closed == 2
    assert states.published == 1


def test_a_blank_task_source_is_reported_as_unknown():
    item = _table("Central Task Queue", [
        {"Task ID": "T1", "Task Source": ""},
        {"Task ID": "T2", "Task Source": "DISCORD_BOT"},
    ])
    assert ph_tabs.queue_states(item).by_source == {"UNKNOWN": 1,
                                                    "DISCORD_BOT": 1}


def test_queue_states_is_empty_for_any_other_worksheet():
    """So a count can never be quoted for a tab it was not computed on."""
    item = _table("EOD Summary", [{"Employee Name": "A"}])
    assert ph_tabs.queue_states(item).total == 0


# --- display rows ------------------------------------------------------------

def test_display_rows_pair_every_column_with_its_value():
    item = _table("09-00 Assignment QA",
                  [{"Employee": "A", "Staff ID": "136"}])
    row = item.display_rows[0]
    assert dict(row["all"])["Employee"] == "A"
    assert len(row["all"]) == len(item.columns)
    assert len(row["lead"]) == len(item.lead_columns)


def test_display_rows_keep_the_worksheets_own_column_order():
    item = _table("15-00 EOD Validation", [{"Employee": "A"}])
    assert [c for c, _v in item.display_rows[0]["all"]] == list(item.columns)
