"""All six tabs, rendered for real, for every team.

These are the tests that would have caught two things static checks
could not:

* a `{% load %}` of a template library that is not available in a host
  whose INSTALLED_APPS this module does not control - the page would
  have raised TemplateSyntaxError in production and rendered locally;
* a 25-column worksheet rendering as five counters, because nothing
  asserted that the columns reached the HTML.

Django is configured by `test_department_eod_views`, which is imported
for its settings, its URLconf and its fake user. No database and no
Google: the reading is injected.
"""
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parents[1] / "04_Build"))

# Configures Django (settings, ROOT_URLCONF, the host shell) on import.
import test_department_eod_views as host                          # noqa: E402

from django.test import Client                                    # noqa: E402

from department_eod import ph_sheet, ph_tabs, views, workspace     # noqa: E402

DAY = "2026-12-09"
BANNER = [["PH EOD - a team"], ["generated"], []]
URL = "/department-eod/ph/"


def rows_for(tab):
    """A banner-topped worksheet with its real header and two rows."""
    header = list(ph_tabs.SCHEMA[tab])
    body = []
    for index in range(2):
        row = [f"v{index}-{i}" for i in range(len(header))]
        if "Work Date" in header:
            row[header.index("Work Date")] = DAY
        if "Assignment Date" in header:
            row[header.index("Assignment Date")] = DAY
        for col in ("Employee", "Employee Name", "Assigned To"):
            if col in header:
                row[header.index(col)] = ["Utharsika", "Jathisha"][index]
        body.append(row)
    top = [] if ph_sheet.header_row_for(tab) == 1 else list(BANNER)
    return top + [header] + body


TEAMS = ("team18", "team19", "team20", "team22", "team23")


@pytest.fixture(autouse=True)
def all_five_configured(monkeypatch):
    """Four of the five read their workbook id from the environment.

    Without this, `can_open` is False for teams 19, 20, 22 and 23 and
    twenty-four of the thirty combinations render a "not configured"
    card - which would pass a weak assertion while testing nothing.
    The ids are fake and never reached: the reading is injected. They
    are still 40 characters of the real alphabet, because the registry
    rejects anything that is not the shape of a Google id - a fake that
    the registry refuses would leave every team unconfigured and the
    tests passing on a "not configured" card.
    """
    import json
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_JSON", json.dumps(
        {"teams": {number: {"spreadsheet_id": f"FAKE{number}"
                                              + "x" * 36}
                   for number in ("18", "19", "20", "22", "23")}}))


@pytest.fixture
def reading(monkeypatch):
    tabs = {name: rows_for(name) for name in ph_tabs.SCHEMA}
    answer = ph_sheet.Reading(ph_sheet.FRESH, tabs=tabs, read_at=1000.0,
                              title="Fake workbook")
    monkeypatch.setattr(views.ph_sheet, "cached", lambda **_k: answer)
    return answer


@pytest.fixture
def signed_in_manager(monkeypatch):
    monkeypatch.setattr(
        views.access, "load_config",
        lambda *a, **k: {"users": {"mgmt": {"scope": "ALL"}}})
    client = Client()
    client.force_login = None                     # no auth backend configured
    return client


def get(client, **params):
    """Fetch the workspace as a signed-in ALL-scope user."""
    request = host.RF.get(URL, params)
    request.user = host.User("mgmt")
    return views.ph_workspace(request)


def html(response):
    return response.content.decode("utf-8")


# --- every tab renders, for every team --------------------------------------

@pytest.mark.parametrize("tab", [t.key for t in workspace.TABS])
@pytest.mark.parametrize("team", TEAMS)
def test_every_tab_renders_for_every_team(reading, signed_in_manager,
                                          team, tab):
    """Thirty team/tab combinations, rendered, not just routed."""
    response = get(signed_in_manager, team=team, tab=tab)
    assert response.status_code == 200
    body = html(response)
    assert "<table" in body or "state-" in body, tab


@pytest.mark.parametrize("tab", [t.key for t in workspace.TABS])
def test_only_one_panel_is_rendered_at_a_time(reading, signed_in_manager,
                                              tab):
    """Horizontal tabs, not six sections stacked vertically."""
    body = html(get(signed_in_manager, team="team18", tab=tab))
    headings = [t.label for t in workspace.TABS
                if f"<h2>{escaped(t.label)}</h2>" in body]
    assert len(headings) <= 1, headings


def escaped(text):
    """As Django renders it: the apostrophe in "Today's" is escaped."""
    return text.replace("&", "&amp;").replace("'", "&#x27;")


def test_the_tab_strip_offers_all_six(reading, signed_in_manager):
    body = html(get(signed_in_manager, team="team18"))
    for item in workspace.TABS:
        assert escaped(item.label) in body, item.label


# --- the columns actually reach the HTML ------------------------------------

@pytest.mark.parametrize("tab,sheet,count", [
    ("assignments", "Today's Assignments", 16),
    ("tasks", "Central Task Queue", 20),
    ("qa0900", "09-00 Assignment QA", 17),
    ("escalations", "Escalation History", 22),
    ("summary", "EOD Summary", 25),
    ("validation", "15-00 EOD Validation", 23),
])
def test_every_column_is_in_the_page(reading, signed_in_manager,
                                     tab, sheet, count):
    """The whole point: not five counters where the worksheet has 25."""
    body = html(get(signed_in_manager, team="team18", tab=tab,
                    cols="all"))
    assert len(ph_tabs.SCHEMA[sheet]) == count
    for column in ph_tabs.SCHEMA[sheet]:
        assert escaped(column) in body, f"{sheet}: {column}"


@pytest.mark.parametrize("tab,sheet", [
    ("tasks", "Central Task Queue"),
    ("qa0900", "09-00 Assignment QA"),
    ("summary", "EOD Summary"),
    ("validation", "15-00 EOD Validation"),
])
def test_the_lead_view_still_reaches_every_column_in_the_detail(
        reading, signed_in_manager, tab, sheet):
    body = html(get(signed_in_manager, team="team18", tab=tab))
    assert "<details>" in body
    for column in ph_tabs.SCHEMA[sheet]:
        assert escaped(column) in body, column


def test_the_page_names_the_worksheet_each_figure_came_from(
        reading, signed_in_manager):
    for item in workspace.TABS:
        body = html(get(signed_in_manager, team="team18", tab=item.key))
        assert escaped(workspace.SOURCE_TAB[item.key]) in body, item.key


# --- the new tab -------------------------------------------------------------

def test_todays_tasks_renders_the_central_task_queue(reading,
                                                     signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="tasks"))
    assert escaped("Central Task Queue") in body
    assert "PUBLISHED" in body and "PENDING_SYNC" in body
    assert "SAVED_TO_SHEET" in body and "FAILED" in body


def test_todays_tasks_reports_origin_without_guessing(reading,
                                                      signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="tasks"))
    assert "Task Source" in body
    assert "never guessed from its title" in body or "not evidence" in body


def test_a_blank_task_source_renders_as_unknown(signed_in_manager,
                                                monkeypatch):
    header = list(ph_tabs.SCHEMA["Central Task Queue"])
    row = [""] * len(header)
    row[header.index("Task ID")] = "TMP-18-1"
    row[header.index("Assignment Date")] = DAY
    row[header.index("Task Source")] = ""
    answer = ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1000.0,
        tabs={"Central Task Queue": list(BANNER) + [header, row]})
    monkeypatch.setattr(views.ph_sheet, "cached", lambda **_k: answer)
    body = html(get(signed_in_manager, team="team18", tab="tasks"))
    assert "UNKNOWN" in body


# --- filters and state -------------------------------------------------------

def test_the_filter_form_is_a_get_form_with_team_and_tab(reading,
                                                         signed_in_manager):
    body = html(get(signed_in_manager, team="team19", tab="tasks"))
    assert 'method="get"' in body
    assert 'name="team" value="team19"' in body
    assert 'name="tab" value="tasks"' in body


def test_a_date_filter_narrows_and_survives_in_the_form(reading,
                                                        signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="validation",
                    date=DAY))
    assert f'value="{DAY}" selected' in body


def test_an_impossible_filter_says_how_many_rows_exist(reading,
                                                       signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="tasks",
                    date="1999-01-01"))
    assert "No rows match" in body
    assert "Clear every filter" in body


def test_a_failed_reading_is_not_an_empty_table(signed_in_manager,
                                                monkeypatch):
    bad = ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="429 from Google")
    monkeypatch.setattr(views.ph_sheet, "cached", lambda **_k: bad)
    body = html(get(signed_in_manager, team="team18", tab="qa0900"))
    # The page-level guard catches it before the panel is reached, which
    # is the right place: one statement, on every tab.
    assert "The source did not answer" in body
    assert "would read as a quiet day" in body
    assert "429 from Google" in body
    assert "<table" not in body.split("state-error")[1]


# --- no JavaScript, no CSS ---------------------------------------------------

@pytest.mark.parametrize("tab", [t.key for t in workspace.TABS])
def test_no_panel_ships_script_or_inline_style(reading, signed_in_manager,
                                               tab):
    """The module's contract: it ships no JS and no CSS, in any form."""
    body = html(get(signed_in_manager, team="team18", tab=tab))
    start = body.find("<main")
    panel = body[start:] if start >= 0 else body
    assert "<script" not in panel.lower(), tab
    assert "onclick=" not in panel.lower(), tab
    assert "style=" not in panel.lower(), tab


def test_wide_tables_use_the_hosts_scroll_wrapper(reading,
                                                  signed_in_manager):
    """25 columns must scroll inside the card, not reflow."""
    body = html(get(signed_in_manager, team="team18", tab="summary"))
    assert 'class="table-scroll"' in body


def test_the_expandable_detail_is_a_native_details_element(
        reading, signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="summary"))
    assert "<details>" in body and "<summary>" in body


# --- cross-team isolation ----------------------------------------------------

@pytest.mark.parametrize("tab", [t.key for t in workspace.TABS])
def test_a_teams_page_names_only_its_own_lead(reading, signed_in_manager,
                                              tab):
    """The team strip names all five by design; the data region must not."""
    body = html(get(signed_in_manager, team="team20", tab=tab))
    start = body.find("</nav>")
    data = body[start:] if start >= 0 else body
    for other in ("Thuwaraga", "Jubista", "Jasmini"):
        assert other not in data, f"{tab} leaked {other}"


# --- the selected team and work date survive a tab change -------------------

def test_the_work_date_travels_with_every_tab_link(reading,
                                                   signed_in_manager):
    """Choosing a date and changing tab must not reset to every date."""
    body = html(get(signed_in_manager, team="team18", tab="validation",
                    date=DAY))
    for item in workspace.TABS:
        assert (f'tab={item.key}&amp;date={DAY}' in body), item.key


def test_the_work_date_travels_with_every_team_link(reading,
                                                    signed_in_manager):
    body = html(get(signed_in_manager, team="team18", tab="summary",
                    date=DAY))
    for team in TEAMS:
        assert f'team={team}&amp;tab=summary&amp;date={DAY}' in body, team


def test_no_date_means_no_date_parameter_on_the_links(reading,
                                                      signed_in_manager):
    """An empty date must not become ?date= on every link."""
    body = html(get(signed_in_manager, team="team18", tab="summary"))
    assert "&amp;date=" not in body


def test_the_selected_tab_is_the_only_one_marked_current(reading,
                                                         signed_in_manager):
    for item in workspace.TABS:
        body = html(get(signed_in_manager, team="team18", tab=item.key))
        assert body.count('aria-selected="true"') == 1, item.key


def test_the_selected_team_survives_a_tab_change(reading,
                                                 signed_in_manager):
    body = html(get(signed_in_manager, team="team22", tab="tasks"))
    for item in workspace.TABS:
        assert f'href="?team=team22&amp;tab={item.key}' in body, item.key


# --- the worksheet's table is identifiable ----------------------------------

@pytest.mark.parametrize("tab,sheet", [
    ("assignments", "Today's Assignments"),
    ("tasks", "Central Task Queue"),
    ("qa0900", "09-00 Assignment QA"),
    ("escalations", "Escalation History"),
    ("summary", "EOD Summary"),
    ("validation", "15-00 EOD Validation"),
])
def test_the_worksheet_table_names_its_source_in_the_markup(
        reading, signed_in_manager, tab, sheet):
    """So a reader - and a production check - can tell this table apart
    from a panel's own summary table on the same page."""
    body = html(get(signed_in_manager, team="team18", tab=tab))
    assert f'data-source-tab="{escaped(sheet)}"' in body


def test_exactly_one_worksheet_table_per_panel(reading, signed_in_manager):
    """Two would mean a panel is reading a second worksheet."""
    for item in workspace.TABS:
        body = html(get(signed_in_manager, team="team18", tab=item.key))
        assert body.count("data-source-tab=") == 1, item.key


# --- the publishing chain, rendered ------------------------------------------

def _queue_with(requests_rows=None, **queue_cells):
    """A reading whose queue holds one row and whose request tab holds
    whatever the test needs."""
    from collector import publish_requests as pr
    qh = list(ph_tabs.SCHEMA["Central Task Queue"])
    qrow = [""] * len(qh)
    qrow[qh.index("Assignment Date")] = DAY
    qrow[qh.index("Assigned To")] = "Utharsika"
    qrow[qh.index("Task Title")] = "a task"
    for column, value in queue_cells.items():
        qrow[qh.index(column)] = value
    tabs = {"Central Task Queue": list(BANNER) + [qh, qrow]}
    if requests_rows is not None:
        tabs[pr.TAB] = [list(pr.COLUMNS)] + [list(r) for r in requests_rows]
    return ph_sheet.Reading(ph_sheet.FRESH, tabs=tabs, read_at=1000.0)


def _render(monkeypatch, client, reading_obj, **params):
    monkeypatch.setattr(views.ph_sheet, "cached", lambda **_k: reading_obj)
    return html(get(client, team="team18", tab="tasks", **params))


def test_a_queued_request_renders_PUBLISH_REQUESTED(signed_in_manager,
                                                    monkeypatch):
    from collector import publish_requests as pr
    req = pr.Request(request_id=f"{DAY}:REQ:TMP-18-0001:1",
                     temp_ref="TMP-18-0001",
                     state=pr.PUBLISH_REQUESTED).as_row()
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([req], **{"Task ID": "TMP-18-0001"}))
    assert "PUBLISH_REQUESTED" in body
    assert f"{DAY}:REQ:TMP-18-0001:1" in body


def test_a_claimed_request_renders_PUBLISHING_not_PUBLISHED(
        signed_in_manager, monkeypatch):
    from collector import publish_requests as pr
    req = pr.Request(request_id=f"{DAY}:REQ:TMP-18-0002:1",
                     temp_ref="TMP-18-0002", state=pr.PROCESSING,
                     worker_run="run-9").as_row()
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([req], **{"Task ID": "TMP-18-0002"}))
    assert "PUBLISHING" in body
    assert "Claimed is not published" in body


def test_a_failed_request_shows_the_exact_error(signed_in_manager,
                                                monkeypatch):
    from collector import publish_requests as pr
    req = pr.Request(request_id=f"{DAY}:REQ:TMP-18-0003:1",
                     temp_ref="TMP-18-0003", state=pr.FAILED, attempts=1,
                     detail="fn_task_submit refused: 42501").as_row()
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([req], **{"Task ID": "TMP-18-0003"}))
    assert "Exact error" in body
    assert "42501" in body


def test_published_is_shown_only_with_a_reference(signed_in_manager,
                                                  monkeypatch):
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([], **{"Task ID": "TMP-18-0004",
                                      "BP Ref (Phase 2)": "BP-254178"}))
    assert "PUBLISHED" in body
    assert "BP-254178" in body


def test_a_synced_cell_without_a_reference_is_not_rendered_as_published(
        signed_in_manager, monkeypatch):
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([], **{"Task ID": "TMP-18-0005",
                                      "Sync Status": "SYNCED"}))
    region = body[body.find("Publishing state, per task"):]
    region = region[:region.find("</table>", region.find("<tbody>"))]
    assert "PENDING_SYNC" in region or "SAVED_TO_SHEET" in region


def test_a_cancelled_task_renders_CLOSED(signed_in_manager, monkeypatch):
    """Requirement 8, on the page."""
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([], **{"Task ID": "TMP-18-0010",
                                      "Current Status": "CANCELLED"}))
    assert "CLOSED" in body


def test_an_unread_request_tab_says_so_rather_than_implying_no_requests(
        signed_in_manager, monkeypatch):
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with(None, **{"Task ID": "TMP-18-0006"}))
    assert "was not read" in body
    assert "not the same as no requests existing" in body


def test_every_state_appears_in_the_summary_including_the_zeroes(
        signed_in_manager, monkeypatch):
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([], **{"Task ID": "TMP-18-0007"}))
    for state in ph_tabs.DASHBOARD_STATES:
        assert state in body, state


def test_the_publishing_panel_never_claims_a_reference_it_lacks(
        signed_in_manager, monkeypatch):
    from collector import publish_requests as pr
    req = pr.Request(request_id=f"{DAY}:REQ:TMP-18-0008:1",
                     temp_ref="TMP-18-0008",
                     state=pr.WRITEBACK_PENDING).as_row()
    body = _render(monkeypatch, signed_in_manager,
                   _queue_with([req], **{"Task ID": "TMP-18-0008"}))
    assert "task exists" in body
    assert "BP-" not in body.split("Publishing state, per task")[1][:4000]
