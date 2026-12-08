"""The business day, and the notes that keep a reader from over-reading.

Two things are easy to get wrong here and neither fails loudly:

* taking "today" from the host's clock. The host is `TIME_ZONE = 'UTC'` and
  the business day is Asia/Colombo, 5h30m ahead - so for the first five and a
  half hours of every Colombo day a UTC "today" is yesterday, and the page
  would quietly show the wrong day's figures.
* letting a narrowed, unmapped or unreachable department look like a quiet
  one. Each gets its own reason, and the reasons are asserted here because
  they are the only thing standing between a reader and a wrong conclusion.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from department_eod import access, alignment, contracts, service, source

DAY = date(2026, 12, 7)
UTC = ZoneInfo("UTC")


def rows(department="Amazon", n=2):
    return [{
        "day_sl": DAY, "staff_id": f"S{i}", "name": f"Fixture {i}",
        "department": department, "tasks_allocated": 10,
        "completed_with_proof": 2, "done_no_proof": 3, "progressed": 1,
        "blocked": 0, "not_updated": 4, "due_today_not_updated": 2,
        "snapshot_at": None,
    } for i in range(1, n + 1)]


@pytest.fixture
def answering(monkeypatch):
    def fake(dept, day, **_kw):
        return (source.Reading(source.COLLECTED, rows(dept.source_department)),
                source.Reading(source.COLLECTED,
                               [{"max_day": DAY, "max_snapshot": None}]))
    monkeypatch.setattr(source, "read_department", fake)


def scope_all():
    return access.resolve_scope("m", {"users": {"m": {"scope": "ALL"}}})


# --- the business day -------------------------------------------------------

def test_the_business_timezone_is_asia_colombo_and_not_inherited():
    assert str(service.BUSINESS_TZ) == "Asia/Colombo"


def test_the_business_day_is_colombos_not_utcs():
    """18:45 UTC is already the next day in Colombo. The page must agree."""
    moment = datetime(2026, 12, 7, 18, 45, tzinfo=UTC)

    assert moment.astimezone(service.BUSINESS_TZ).date() == date(2026, 12, 8)
    assert moment.date() == date(2026, 12, 7)        # what UTC would have said


def test_today_is_a_date_in_the_business_timezone():
    assert service.today() == datetime.now(service.BUSINESS_TZ).date()


@pytest.mark.parametrize("raw,expected", [
    ("2026-12-01", date(2026, 12, 1)),
    (" 2026-12-01 ", date(2026, 12, 1)),
])
def test_a_good_day_is_parsed(raw, expected):
    day, note = service.parse_day(raw, fallback=DAY)

    assert day == expected
    assert note == ""


@pytest.mark.parametrize("raw", ["not-a-date", "2026-13-45", "01/12/2026",
                                 "2026-12-01T09:00", "yesterday"])
def test_a_bad_day_falls_back_and_says_so(raw):
    day, note = service.parse_day(raw, fallback=DAY)

    assert day == DAY
    assert raw in note and "YYYY-MM-DD" in note


def test_an_absent_day_falls_back_silently():
    day, note = service.parse_day(None, fallback=DAY)

    assert day == DAY
    assert note == ""


def test_a_day_before_the_snapshot_hour_is_recognised():
    morning = datetime(2026, 12, 8, 9, 0, tzinfo=service.BUSINESS_TZ)

    assert service.before_todays_snapshot(date(2026, 12, 8), morning) is True
    assert service.before_todays_snapshot(date(2026, 12, 7), morning) is False


def test_after_the_snapshot_hour_todays_row_is_expected_to_exist():
    evening = datetime(2026, 12, 8, 16, 0, tzinfo=service.BUSINESS_TZ)

    assert service.before_todays_snapshot(date(2026, 12, 8), evening) is False


def test_the_day_picker_offers_the_day_and_the_days_before_it():
    days = service.recent_days(DAY, 3)

    assert days == [DAY, date(2026, 12, 6), date(2026, 12, 5)]


# --- the notes --------------------------------------------------------------

def test_the_overview_always_says_no_pass_is_issued(answering):
    _reports, notes = service.overview(scope_all(), DAY)

    assert any("No PASS, score or rank" in n for n in notes)


def test_no_shipped_tab_is_unmapped_so_that_note_is_absent(answering):
    """PH gained a roster on 2026-12-08, so nothing is UNMAPPED today."""
    _reports, notes = service.overview(scope_all(), DAY)

    assert not any("No source is mapped for" in n for n in notes)
    assert all(d.mapping_status != contracts.UNMAPPED
               for d in contracts.DEPARTMENTS)


def test_an_unmapped_tab_would_still_be_named(answering, monkeypatch):
    """The note itself is not dead code: a new tab reaches it immediately."""
    orphan = contracts.Department(
        slug="fixture-unmapped", label="Fixture Unmapped",
        source_department=None, mapping_status=contracts.UNMAPPED,
        mapping_note="none yet.", mapping_owed="a source")
    monkeypatch.setattr(contracts, "DEPARTMENTS",
                        contracts.DEPARTMENTS + (orphan,))

    scope = access.Scope(access.ALL,
                         tuple(d.slug for d in contracts.DEPARTMENTS))
    _reports, notes = service.overview(scope, DAY)

    assert any("No source is mapped for" in n and "Fixture Unmapped" in n
               for n in notes)


def test_the_overview_names_the_provisional_mappings(answering):
    _reports, notes = service.overview(scope_all(), DAY)

    note = next(n for n in notes if "Provisional mapping" in n)
    for label in ("Amazon AH", "eBay", "Graphic Designing"):
        assert label in note


def test_the_overview_names_the_departments_that_did_not_answer(monkeypatch):
    def silent(dept, day, **_kw):
        return (source.Reading(source.DB_UNAVAILABLE, (),
                               "permission denied for schema staging_ai"),
                source.Reading(source.DB_UNAVAILABLE))
    monkeypatch.setattr(source, "read_department", silent)

    _reports, notes = service.overview(scope_all(), DAY)

    note = next(n for n in notes if "did not answer" in n)
    # All four tabs are mapped now, so all four are blamed on the database.
    for label in ("PH / Utharsika", "Amazon AH", "eBay", "Graphic Designing"):
        assert label in note


def test_a_stale_source_is_reported_in_days(monkeypatch):
    def stale(dept, day, **_kw):
        return (source.Reading(source.COLLECTED, rows(dept.source_department)),
                source.Reading(source.COLLECTED,
                               [{"max_day": date(2026, 12, 1),
                                 "max_snapshot": None}]))
    monkeypatch.setattr(source, "read_department", stale)

    _reports, notes = service.overview(scope_all(), DAY)

    assert any("6d behind" in n for n in notes)


def test_a_user_with_no_access_is_told_so_rather_than_shown_an_empty_page():
    scope = access.resolve_scope("nobody", {})

    reports, notes = service.overview(scope, DAY)

    assert reports == []
    assert any("access to no department" in n for n in notes)


def test_no_note_is_ever_blank(answering):
    _reports, notes = service.overview(scope_all(), DAY)

    assert notes and all(n.strip() for n in notes)


# --- narrowing --------------------------------------------------------------

def test_a_self_scope_narrows_to_that_person(answering):
    scope = access.resolve_scope(
        "e", {"users": {"e": {"scope": "SELF", "departments": ["amazon-ah"],
                              "staff_id": "S2"}}})
    report = service.department_report(
        contracts.department("amazon-ah"), DAY, scope=scope)

    assert [r.staff_id for r in report.rows] == ["S2"]
    assert report.is_available


def test_narrowing_to_nothing_is_an_access_limit_not_an_empty_day(answering):
    """The distinction a reader needs: 'you cannot see it' vs 'it is empty'."""
    scope = access.resolve_scope(
        "e", {"users": {"e": {"scope": "SELF", "departments": ["amazon-ah"],
                              "staff_id": "NOBODY"}}})
    report = service.department_report(
        contracts.department("amazon-ah"), DAY, scope=scope)

    assert report.rows == ()
    assert not report.is_available
    assert "access limit" in report.unavailable_reason
    assert "not a statement about the work" in report.unavailable_reason


def test_an_unmapped_department_is_not_read_at_all():
    orphan = contracts.Department(
        slug="fixture-unmapped", label="Fixture Unmapped",
        source_department=None, mapping_status=contracts.UNMAPPED,
        mapping_note="none yet.", mapping_owed="a source")

    rows, latest = source.read_department(orphan, DAY, dsn="x")

    assert rows.state == source.NOT_CONSULTED
    assert latest.state == source.NOT_CONSULTED


def test_the_freshness_read_can_fail_without_taking_the_tab_down(monkeypatch):
    def half(dept, day, **_kw):
        return (source.Reading(source.COLLECTED, rows(dept.source_department)),
                source.Reading(source.DB_UNAVAILABLE, (), "timeout"))
    monkeypatch.setattr(source, "read_department", half)

    report = service.department_report(
        contracts.department("amazon-ah"), DAY, scope=scope_all())

    assert report.is_available
    assert len(report.rows) == 2
    assert report.source_max_day is None
    assert str(alignment.staleness_days(DAY, report.source_max_day)) == \
        alignment.NOT_VERIFIED
