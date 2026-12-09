"""The group registry: does it describe the eight groups truthfully?

The risk this file guards is a specific one. A pilot file is cheap to write,
and eight of them sitting in `config/` look exactly like eight working
dashboards in a status report. The registry exists to keep those two things
apart, so these tests are mostly about what it REFUSES to claim.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import groups  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_cache():
    groups.all_groups.cache_clear()
    yield
    groups.all_groups.cache_clear()


# --- the eight groups --------------------------------------------------------

def test_all_eight_configured_groups_are_found():
    assert len(groups.all_groups()) == 8


def test_the_five_ph_teams_carry_a_numeric_team_id():
    ph = [g for g in groups.all_groups() if g.is_ph_team]
    assert sorted(g.team_id for g in ph) == [18, 19, 20, 22, 23]


def test_the_three_departments_carry_no_team_id():
    """dm, ebay and ah are keyed by name, not number.

    Code that assumed an integer team id would silently mis-handle these
    three, which is the defect this property exists to make visible.
    """
    departments = {g.key for g in groups.all_groups() if not g.is_ph_team}
    assert departments == {"dm", "ebay", "ah"}


def test_ebay_and_amazon_are_separate_groups():
    """The brief asked whether they were one group. They are not."""
    assert groups.group("ebay").key != groups.group("ah").key
    assert groups.group("ebay").name != groups.group("ah").name


# --- readiness, which is the whole point -------------------------------------

def test_only_team18_is_dashboard_ready():
    ready = groups.ready_groups()
    assert [g.key for g in ready] == ["team18"]


def test_a_group_cannot_promote_itself_by_editing_its_config():
    """Readiness is decided here, not read from the group's own file."""
    assert groups.BUILT_DASHBOARDS == ("team18",)
    for item in groups.all_groups():
        if item.key not in groups.BUILT_DASHBOARDS:
            assert item.readiness != groups.DASHBOARD_READY


def test_every_group_without_a_dashboard_has_no_link():
    for item in groups.all_groups():
        if not item.has_dashboard:
            assert item.slug is None or item.readiness != groups.DASHBOARD_READY


def test_config_only_groups_say_so_in_their_notes():
    for item in groups.all_groups():
        if item.readiness == groups.CONFIG_ONLY:
            assert any("Configuration only" in n for n in item.notes)


# --- Amazon: the source is not the sheet -------------------------------------

def test_amazon_is_source_blocked_not_merely_unbuilt():
    ah = groups.group("ah")
    assert ah.readiness == groups.SOURCE_BLOCKED
    assert ah.source_kind == "GOOGLE_FIRESTORE"


def test_amazon_notes_name_the_missing_credential():
    notes = " ".join(groups.group("ah").notes)
    assert "no service credential" in notes


def test_amazon_notes_say_a_blocked_count_does_not_exist():
    """AH employees cannot record BLOCKED, so 0 would be a false figure."""
    notes = " ".join(groups.group("ah").notes)
    assert "never be reported as zero" in notes


def test_amazon_notes_say_submission_time_cannot_be_read():
    notes = " ".join(groups.group("ah").notes)
    assert "cannot be read from any layer" in notes


# --- disagreements are reported, not resolved --------------------------------

def test_the_thuwaraga_roster_disagreement_is_reported():
    found = {d[0]: d for d in groups.roster_disagreements()}
    assert "team19" in found
    _, _, in_teams_json, in_pilot = found["team19"]
    assert in_teams_json != in_pilot


def test_a_disagreement_keeps_both_numbers():
    for key, name, in_teams_json, in_pilot in groups.roster_disagreements():
        assert isinstance(in_teams_json, int) and isinstance(in_pilot, int)
        assert in_teams_json != in_pilot


def test_inherited_cutoffs_are_flagged_as_not_independently_justified():
    """19, 20, 22 and 23 took Team 18's cutoff without measuring their own."""
    flagged = [g.key for g in groups.all_groups()
               if any("not independently justified" in n for n in g.notes)]
    assert set(flagged) >= {"team19", "team20", "team22", "team23"}


def test_pending_management_signoff_is_surfaced():
    flagged = [g.key for g in groups.all_groups()
               if any("sign-off" in n and "PENDING" in n for n in g.notes)]
    assert flagged, "no group reports its pending management sign-off"


# --- the summary must not flatter --------------------------------------------

def test_summary_counts_dashboards_not_config_files():
    s = groups.summary()
    assert s["groups"] == 8
    assert s["dashboards_ready"] == 1
    assert s["config_only"] + s["source_blocked"] == 7


def test_summary_people_is_configuration_not_evidence():
    """49 people are configured. That says nothing about anyone's work."""
    s = groups.summary()
    assert s["people_configured"] == sum(
        g.roster_size for g in groups.all_groups())


def test_summary_reports_the_disagreement_count():
    assert groups.summary()["roster_disagreements"] == len(
        groups.roster_disagreements())


# --- robustness --------------------------------------------------------------

def test_a_missing_config_directory_is_not_a_crash(monkeypatch, tmp_path):
    monkeypatch.setenv("DEPARTMENT_EOD_CONFIG_DIR", str(tmp_path / "gone"))
    groups.all_groups.cache_clear()
    found = groups.all_groups()
    assert len(found) == 8
    assert all(g.readiness == groups.NOT_CONFIGURED for g in found)


def test_an_unreadable_pilot_file_is_not_configured(monkeypatch, tmp_path):
    (tmp_path / "team18_pilot.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("DEPARTMENT_EOD_CONFIG_DIR", str(tmp_path))
    groups.all_groups.cache_clear()
    assert groups.group("team18").readiness == groups.NOT_CONFIGURED


def test_no_group_reports_a_score_or_a_verdict():
    """Nothing here may emit PASS, FAIL or a number that reads as a score."""
    for item in groups.all_groups():
        blob = " ".join([item.readiness, *item.notes])
        assert "PASS" not in blob
        assert "FAIL" not in blob
