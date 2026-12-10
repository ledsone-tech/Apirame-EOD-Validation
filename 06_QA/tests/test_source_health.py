"""The PH source health check: what it reads, what it refuses, what it says.

No Google and no Django. Every probe here goes through an injected reader,
so the failure modes that matter - a 429, a 404, a credential that will not
authorise, a workbook that is behind - are exercised as themselves rather
than described in a comment.

Four of these tests exist because of a specific hazard rather than a
specific line of code, and they are the ones not to delete:

* the probe must never write the page cache (it would empty the workspace);
* no team may be probed with another team's workbook id;
* an unconfigured team must cost no network call at all;
* the working-day calendar must stay identical to the collector's.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "04_Build"
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))

from department_eod import (ph_sheet, ph_teams, sheet_registry,   # noqa: E402
                           source_health)


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------

def summary_rows(dates):
    """An `EOD Summary` tab holding one row per date, as the live tab is.

    The header is located by `Employee Key`, which is what
    `ph_report.available_dates` looks for - and which the live Team 18 tab
    renamed from `Summary Key` once already.
    """
    rows = [["Employee Key", "Work Date", "Employee"]]
    rows.extend([f"k{i}", d, "someone"] for i, d in enumerate(dates))
    return rows


def reader_for(dates, *, title="Team book"):
    """A reader that answers with those work dates, and records its calls."""
    calls = []

    def read(*, sheet_id, tabs):
        calls.append({"sheet_id": sheet_id, "tabs": tuple(tabs)})
        return ph_sheet.Reading(
            ph_sheet.FRESH, tabs={tabs[0]: summary_rows(dates)},
            read_at=1_700_000_000.0, title=title)

    read.calls = calls
    return read


def failing_reader(message):
    calls = []

    def read(*, sheet_id, tabs):
        calls.append({"sheet_id": sheet_id, "tabs": tuple(tabs)})
        return ph_sheet.Reading(ph_sheet.UNAVAILABLE, error=message)

    read.calls = calls
    return read


def team(team_id=18, key="team18", name="Utharsika Team"):
    return ph_teams.Team(team_id=team_id, key=key, name=name,
                         status=ph_teams.READY, sheet_configured=True)


def configured(key="team18", sheet_id="a" * 44):
    return sheet_registry.Entry(key, sheet_registry.CONFIGURED, "configured.",
                                origin=sheet_registry.FROM_CONFIG,
                                sheet_id=sheet_id)


@pytest.fixture(autouse=True)
def _live_source(monkeypatch):
    """Every test here is about the live path; synthetic has its own test."""
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "live")


@pytest.fixture(autouse=True)
def _leave_no_team_roster_cached():
    """`ph_teams.all_teams` is `lru_cache(maxsize=1)`. Clear it both ways.

    A test here that calls `check()` without supplying its own teams
    resolves the real roster against whatever `config/sheets.json` this
    machine happens to have, and then **leaves that answer cached for the
    rest of the pytest session**. Found the hard way: four of
    `test_ph_workspace_render.py`'s tests began failing when this file was
    added, because they set `DEPARTMENT_EOD_SHEETS_JSON` and then got a
    roster computed before that variable existed - every team
    `NOT_CONFIGURED`, the page rendering a "not configured" card, and the
    assertion looking for a filter form that was never drawn.

    Clearing on the way in as well as out, because the residue could just
    as easily arrive from another module.
    """
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


# --------------------------------------------------------------------------
# The vocabulary is borrowed, not coined
# --------------------------------------------------------------------------

def test_the_four_states_are_the_modules_own_states_not_new_words():
    assert source_health.FRESH is ph_sheet.FRESH
    assert source_health.STALE is ph_sheet.STALE
    assert source_health.UNAVAILABLE is ph_sheet.UNAVAILABLE
    assert source_health.NOT_CONFIGURED is sheet_registry.NOT_CONFIGURED
    assert len(set(source_health.STATES)) == 4


def test_the_exit_codes_are_contract_5_1s():
    assert (source_health.EXIT_OK, source_health.EXIT_SETUP,
            source_health.EXIT_ACTION_OWED,
            source_health.EXIT_SOURCE_UNAVAILABLE) == (0, 2, 3, 4)


def test_the_probed_tab_is_on_the_approved_allow_list():
    assert source_health.PROBE_TAB in ph_sheet.TABS
    assert ph_sheet.is_approved_tab(source_health.PROBE_TAB)


def test_only_one_tab_is_ever_asked_for():
    reader = reader_for(["2026-12-09"])
    source_health.probe_team(team(), entry=configured(), reader=reader,
                             reference_date="2026-12-10")
    assert len(reader.calls) == 1
    assert reader.calls[0]["tabs"] == (source_health.PROBE_TAB,)


# --------------------------------------------------------------------------
# Freshness
# --------------------------------------------------------------------------

def test_the_previous_working_day_is_fresh():
    # Thursday 2026-12-10; the previous working day is Wednesday the 9th.
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["2026-12-09"]),
        reference_date="2026-12-10")
    assert out.state == source_health.FRESH
    assert out.expected_work_date == "2026-12-09"
    assert out.newest_work_date == "2026-12-09"
    assert out.days_behind == 0
    assert out.probed is True


def test_today_already_written_is_still_fresh_not_an_error():
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["2026-12-10"]),
        reference_date="2026-12-10")
    assert out.state == source_health.FRESH
    assert out.days_behind == -1


def test_a_day_behind_is_stale_and_says_by_how_many():
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["2026-12-04"]),
        reference_date="2026-12-10")
    assert out.state == source_health.STALE
    assert out.days_behind == 5
    assert "2026-12-04" in out.reason and "2026-12-09" in out.reason


def test_stale_is_never_worded_as_a_judgement_on_the_team():
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["2026-12-01"]),
        reference_date="2026-12-10")
    assert "about the workbook, not about the team" in out.reason
    for banned in ("FAIL", "PASS", "score", "late"):
        assert banned not in out.reason


def test_monday_expects_friday_not_sunday():
    # 2026-12-14 is a Monday.
    assert date.fromisoformat("2026-12-14").weekday() == 0
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["2026-12-11"]),
        reference_date="2026-12-14")
    assert out.expected_work_date == "2026-12-11"      # the Friday
    assert out.state == source_health.FRESH


def test_the_newest_date_is_reported_exactly_as_the_sheet_spells_it():
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for(["09/12/2026"]),
        reference_date="2026-12-10")
    assert out.newest_work_date == "09/12/2026"
    assert out.state == source_health.STALE
    assert out.reason_kind == source_health.SHAPE
    assert out.days_behind is None                    # not zero


def test_a_readable_tab_with_no_work_date_is_shape_not_zero_days_behind():
    out = source_health.probe_team(
        team(), entry=configured(), reader=reader_for([]),
        reference_date="2026-12-10")
    assert out.state == source_health.STALE
    assert out.reason_kind == source_health.SHAPE
    assert out.days_behind is None
    assert out.newest_work_date == ""
    assert "Employee Key" in out.reason


def test_how_many_work_dates_the_source_holds_is_reported():
    out = source_health.probe_team(
        team(), entry=configured(),
        reader=reader_for(["2026-12-09", "2026-12-08", "2026-12-07"]),
        reference_date="2026-12-10")
    assert out.work_dates_seen == 3
    assert out.newest_work_date == "2026-12-09"


# --------------------------------------------------------------------------
# An unconfigured team costs no network call
# --------------------------------------------------------------------------

@pytest.mark.parametrize("status", [sheet_registry.NOT_CONFIGURED,
                                    sheet_registry.INVALID,
                                    sheet_registry.DUPLICATE])
def test_an_unusable_entry_is_not_configured_and_is_never_read(status):
    reader = reader_for(["2026-12-09"])
    entry = sheet_registry.Entry("team19", status, f"because {status}.")
    out = source_health.probe_team(team(19, "team19"), entry=entry,
                                   reader=reader,
                                   reference_date="2026-12-10")
    assert out.state == source_health.NOT_CONFIGURED
    assert out.probed is False
    assert reader.calls == []                     # not one request
    # The registry's own four-way verdict survives rather than collapsing.
    assert out.config_status == status
    assert out.config_reason == f"because {status}."


def test_an_unconfigured_team_carries_no_source_id_tail():
    out = source_health.probe_team(
        team(19, "team19"),
        entry=sheet_registry.Entry("team19", sheet_registry.NOT_CONFIGURED,
                                   "none."),
        reader=reader_for([]), reference_date="2026-12-10")
    assert out.source_id_tail == ""


# --------------------------------------------------------------------------
# Failure classification - a 429 is not a broken workbook
# --------------------------------------------------------------------------

@pytest.mark.parametrize("message,kind", [
    ("could not authorise a Google client: RefreshError: invalid_grant",
     source_health.AUTH),
    ("APIError: [429]: Quota exceeded for quota metric 'Read requests'",
     source_health.QUOTA),
    ("APIError: [429]: RESOURCE_EXHAUSTED", source_health.QUOTA),
    ("SpreadsheetNotFound: ", source_health.ACCESS),
    ("APIError: [403]: The caller does not have permission",
     source_health.ACCESS),
    ("APIError: [404]: Requested entity was not found",
     source_health.ACCESS),
    ("ConnectionError: [WinError 10054]", source_health.TRANSPORT),
    ("ReadTimeout: timed out", source_health.TRANSPORT),
    ("none of the requested tabs exists: EOD Summary",
     source_health.TAB_UNREADABLE),
    ("ValueError: something else entirely", source_health.UNKNOWN),
])
def test_errors_are_classified(message, kind):
    assert source_health.classify_error(message) == kind


# --- the production finding of 2026-12-10 ---------------------------------
#
# Minutes after the first deploy, teams 22 and 23 - the last two read -
# came back UNAVAILABLE saying "none of the requested tabs exists: EOD
# Summary", and the very next call read all five FRESH. The tab had not
# moved. `read_live` wraps its per-tab fetch in `except Exception` and
# appends the name to `missing`, so a rate-limited request and a deleted
# worksheet produce the identical sentence - and with ONE probed tab that
# sentence becomes "the tab does not exist".

def test_a_tab_the_reader_did_not_return_is_not_reported_as_a_missing_tab():
    out = source_health.probe_team(
        team(), entry=configured(),
        reader=failing_reader(
            "none of the requested tabs exists: EOD Summary"),
        reference_date="2026-12-10")
    assert out.state == source_health.UNAVAILABLE
    assert out.reason_kind == source_health.TAB_UNREADABLE
    assert out.reason_kind != source_health.SHAPE


def test_that_reason_says_the_two_causes_cannot_be_told_apart_here():
    meaning = source_health.REASON_MEANING[source_health.TAB_UNREADABLE]
    assert "ambiguous" in meaning
    assert "rate limit" in meaning
    # And it tells the operator what NOT to do, which is the whole point:
    # the misleading version sent them hunting for a deleted worksheet.
    assert "do not go looking for a deleted worksheet" in meaning


def test_the_report_carries_that_warning_when_any_team_hits_it(monkeypatch):
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    report = source_health.check(
        reader=failing_reader(
            "none of the requested tabs exists: EOD Summary"),
        reference_date="2026-12-10")
    assert report.exit_code == source_health.EXIT_SOURCE_UNAVAILABLE
    assert any("did not return" in n and "ambiguous" in n
               for n in report.notes)


def test_a_genuinely_absent_tab_and_a_failed_read_are_not_distinguishable():
    """Pinned as a limitation, not papered over.

    If `read_live` is ever changed to tell the two apart - the batched
    reader checks the worksheet listing first, which would - this test is
    the place to split `TAB_UNREADABLE` into the two real answers. Until
    then the honest report is "one of these two, and here is which is
    likelier".
    """
    text = (BUILD / "department_eod" / "ph_sheet.py").read_text(
        encoding="utf-8")
    assert "none of the requested tabs exists" in text, (
        "read_live no longer produces this message; revisit "
        "TAB_UNREADABLE and whether absence can now be reported as itself")


def test_classify_never_raises_on_junk():
    for junk in (None, "", 0, [], {"a": 1}):
        assert source_health.classify_error(junk) in source_health.REASON_KINDS


def test_a_quota_answer_is_unavailable_but_says_it_is_our_failure():
    out = source_health.probe_team(
        team(), entry=configured(),
        reader=failing_reader("APIError: [429]: Quota exceeded"),
        reference_date="2026-12-10")
    assert out.state == source_health.UNAVAILABLE
    assert out.reason_kind == source_health.QUOTA
    meaning = source_health.REASON_MEANING[source_health.QUOTA]
    assert "not evidence about the workbook" in meaning


def test_authorisation_failure_is_told_apart_from_a_missing_workbook():
    assert (source_health.REASON_MEANING[source_health.AUTH]
            != source_health.REASON_MEANING[source_health.ACCESS])
    assert "credential" in source_health.REASON_MEANING[source_health.AUTH]
    assert "shared" in source_health.REASON_MEANING[source_health.ACCESS]


def test_a_failed_read_never_becomes_a_work_date():
    out = source_health.probe_team(
        team(), entry=configured(),
        reader=failing_reader("APIError: [403]: no permission"),
        reference_date="2026-12-10")
    assert out.newest_work_date == ""
    assert out.days_behind is None
    assert out.work_dates_seen == 0


# --------------------------------------------------------------------------
# Five teams, five workbooks, no leakage
# --------------------------------------------------------------------------

def test_every_ph_team_is_checked_and_each_gets_its_own_id(monkeypatch):
    ids = {f"team{n}": (chr(ord('a') + i) * 44)
           for i, n in enumerate(ph_teams.PH_TEAM_IDS)}
    monkeypatch.setattr(
        sheet_registry, "for_group",
        lambda key: configured(key, ids[key]))
    reader = reader_for(["2026-12-09"])
    report = source_health.check(reader=reader, reference_date="2026-12-10")

    assert [t.team_id for t in report.teams] == list(ph_teams.PH_TEAM_IDS)
    asked = [c["sheet_id"] for c in reader.calls]
    assert asked == [ids[f"team{n}"] for n in ph_teams.PH_TEAM_IDS]
    # Five distinct workbooks: no team was read with another team's id.
    assert len(set(asked)) == 5


def test_no_roster_member_name_reaches_the_report(monkeypatch):
    member = ph_teams.Member(staff_id="99", name="Zzyzx Testperson")
    one = ph_teams.Team(team_id=18, key="team18", name="Utharsika Team",
                        members=(member,), status=ph_teams.READY,
                        sheet_configured=True)
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key))
    report = source_health.check(reader=reader_for(["2026-12-09"]),
                                 teams=(one,),
                                 reference_date="2026-12-10")
    blob = repr(source_health.as_dict(report))
    assert "Zzyzx" not in blob
    assert "Testperson" not in blob


def test_the_full_spreadsheet_id_never_leaves_the_module(monkeypatch):
    secret_id = "Z" * 40 + "WXYZ"
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, secret_id))
    report = source_health.check(reader=reader_for(["2026-12-09"]),
                                 teams=(team(),),
                                 reference_date="2026-12-10")
    blob = repr(source_health.as_dict(report))
    assert secret_id not in blob
    assert "WXYZ" in blob                     # the tail, and only the tail


# --------------------------------------------------------------------------
# It must not write anything, least of all the page cache
# --------------------------------------------------------------------------

def test_the_probe_never_goes_through_the_cache(monkeypatch):
    """Storing a one-tab reading would empty the PH Workspace.

    `ph_sheet.cached` saves whatever it reads under the team's cache key.
    A reading holding only `EOD Summary` would leave the workspace page
    rendering an empty KPI tile row, empty assignments and an empty queue
    for up to a day - a health check that breaks the page it checks.
    """
    def explode(*a, **k):                      # pragma: no cover
        raise AssertionError("source_health must not use the page cache")

    monkeypatch.setattr(ph_sheet, "cached", explode)
    monkeypatch.setattr(ph_sheet, "save_cache", explode)
    monkeypatch.setattr(ph_sheet, "FileStore", explode)
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key))
    report = source_health.check(reader=reader_for(["2026-12-09"]),
                                 teams=(team(),),
                                 reference_date="2026-12-10")
    assert report.status == source_health.OK


def test_the_module_reaches_no_writer():
    """Code only: the docstring names what must not be touched, on purpose.

    A plain substring search over the whole file would fail on the
    docstring and teach whoever hit it to weaken the test. `ast` keeps the
    statements and drops the prose.
    """
    import ast

    tree = ast.parse(
        (BUILD / "department_eod" / "source_health.py").read_text(
            encoding="utf-8"))
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
                and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    code = ast.unparse(tree)
    for forbidden in ("sheet_writer", "task_form", "cache_store",
                      "append_row", "batch_update", "update_cell",
                      "execute_sql", "psycopg"):
        assert forbidden not in code, forbidden


def test_a_write_method_name_is_still_refused_by_the_shared_guard():
    with pytest.raises(ph_sheet.SheetWriteAttempt):
        ph_sheet.assert_no_write("append_row")


# --------------------------------------------------------------------------
# The report as a whole
# --------------------------------------------------------------------------

def test_all_fresh_is_ok_and_exit_zero(monkeypatch):
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    report = source_health.check(reader=reader_for(["2026-12-09"]),
                                 reference_date="2026-12-10")
    assert report.status == source_health.OK
    assert report.exit_code == 0
    assert report.counts[source_health.FRESH] == 5


def test_one_unavailable_source_outranks_a_stale_one(monkeypatch):
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))

    def read(*, sheet_id, tabs):
        if sheet_id.startswith("team20"):
            return ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                    error="APIError: [429]: Quota exceeded")
        return ph_sheet.Reading(
            ph_sheet.FRESH, tabs={tabs[0]: summary_rows(["2026-11-02"])},
            read_at=1.0, title="t")

    report = source_health.check(reader=read, reference_date="2026-12-10")
    assert report.status == source_health.ATTENTION
    assert report.exit_code == source_health.EXIT_SOURCE_UNAVAILABLE
    assert report.counts[source_health.UNAVAILABLE] == 1
    assert report.counts[source_health.STALE] == 4


def test_stale_or_unconfigured_alone_is_exit_three(monkeypatch):
    monkeypatch.setattr(
        sheet_registry, "for_group",
        lambda key: sheet_registry.Entry(key, sheet_registry.NOT_CONFIGURED,
                                         "no id."))
    report = source_health.check(reader=reader_for([]),
                                 reference_date="2026-12-10")
    assert report.exit_code == source_health.EXIT_ACTION_OWED
    assert report.probed == 0
    assert any("none was borrowed" in n for n in report.notes)


def test_a_quota_note_is_added_when_any_team_hit_one(monkeypatch):
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    report = source_health.check(
        reader=failing_reader("APIError: [429]: Quota exceeded"),
        reference_date="2026-12-10")
    assert any("quota error" in n for n in report.notes)
    assert any("credential rather than at any workbook" not in n
               for n in report.notes)


def test_a_synthetic_deployment_checks_nothing_and_says_so(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "synthetic")
    reader = reader_for(["2026-12-09"])
    report = source_health.check(reader=reader, reference_date="2026-12-10")
    assert report.status == source_health.NOT_CHECKED
    assert report.exit_code == source_health.EXIT_SETUP
    assert report.teams == ()
    assert reader.calls == []
    assert "invented rows" in report.blocked_reason


def test_the_dict_says_http_200_is_not_a_health_claim(monkeypatch):
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    body = source_health.as_dict(
        source_health.check(reader=reader_for(["2026-12-09"]),
                            reference_date="2026-12-10"))
    assert "does NOT mean" in body["http_200_means"]
    assert body["probe_tab"] == source_health.PROBE_TAB
    assert body["teams_checked"] == 5
    assert body["workbooks_contacted"] == 5
    assert set(body["counts"]) == set(source_health.STATES)


def test_the_dict_is_json_serialisable(monkeypatch):
    import json

    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    body = source_health.as_dict(
        source_health.check(reader=reader_for(["2026-12-09"]),
                            reference_date="2026-12-10"))
    assert json.loads(json.dumps(body))["status"] == source_health.OK


def test_no_team_is_ever_given_a_score_a_rank_or_a_pass(monkeypatch):
    """The verdict words are checked on the TEAM entries, not the notes.

    The standing note deliberately contains the sentence "no score and no
    PASS", so a search over the whole body would match its own disclaimer.
    What must not happen is a team carrying one of these words as a
    finding, so that is what is asserted.
    """
    monkeypatch.setattr(sheet_registry, "for_group",
                        lambda key: configured(key, key.ljust(44, "x")))
    body = source_health.as_dict(
        source_health.check(reader=reader_for(["2026-11-02"]),
                            reference_date="2026-12-10"))
    assert "score" not in body and "rank" not in body
    for entry in body["teams"]:
        assert entry["state"] in source_health.STATES
        blob = repr(entry)
        for banned in ("PASS", "FAIL", "rank", "score", "late", "overdue"):
            assert banned not in blob, (banned, entry["key"])


# --------------------------------------------------------------------------
# The working-day calendar must not become a second opinion
# --------------------------------------------------------------------------

def test_the_calendar_matches_the_collectors_day_for_day():
    """Mirrored, not imported - and the mirror is checked.

    `readonly.py` explains the rule in full: this package is vendored into
    a Django application where `collector` does not exist, so a copy is
    the only option and a parity test is the price. Change
    `collector/eod_previous_day.py` first.
    """
    from collector import eod_previous_day as upstream

    assert source_health.HOLIDAYS == upstream.HOLIDAYS

    day = date(2026, 1, 1)
    checked = 0
    while day < date(2028, 1, 1):
        iso = day.isoformat()
        assert (source_health.is_working_day(iso)
                == upstream.is_working_day(iso)), iso
        assert (source_health.previous_business_date(iso)
                == upstream.previous_business_date(iso)), iso
        checked += 1
        day = date.fromordinal(day.toordinal() + 1)
    assert checked > 700


def test_a_calendar_with_no_working_day_raises_rather_than_guessing(
        monkeypatch):
    every_day = frozenset(
        date.fromordinal(d).isoformat()
        for d in range(date(2026, 11, 1).toordinal(),
                       date(2026, 12, 31).toordinal()))
    monkeypatch.setattr(source_health, "HOLIDAYS", every_day)
    with pytest.raises(ValueError, match="no working day"):
        source_health.previous_business_date("2026-12-10")


def test_the_business_date_is_colombo_not_utc(monkeypatch):
    """At 22:00 UTC the Colombo date is already tomorrow.

    Taking the reference date from UTC would ask for the wrong working day
    for five and a half hours out of every twenty-four.
    """
    from department_eod import service

    monkeypatch.setattr(service, "today", lambda: date(2026, 12, 11))
    assert source_health.business_today() == "2026-12-11"
    assert service.BUSINESS_TZ.key == "Asia/Colombo"
