"""run_pilot.py and run_qa.py work for any configured team (no database)."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from test_collect_teams import FakeSource, _patch

from collector import extract
from collector.team_config import get_team, load_teams

ROOT = Path(__file__).resolve().parents[2]
TEAM_IDS = sorted(load_teams())


def _load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_qa = _load("run_qa_under_test", "06_QA/run_qa.py")
run_pilot = _load("run_pilot_under_test", "automation/run_pilot.py")


def _dataset(monkeypatch, team):
    _patch(monkeypatch, FakeSource("SRC-B"))
    return extract.collect(date(2026, 11, 5), team)


def _check(checks, test_id):
    return next(c for c in checks if c["test_id"] == test_id)


# --- run_pilot --------------------------------------------------------------

def test_all_teams_selects_every_configured_team():
    assert [t.team_id for t in run_pilot.select_teams(None, True)] == TEAM_IDS


def test_one_team_is_selected_by_id():
    assert [t.team_id for t in run_pilot.select_teams(19, False)] == [19]


def test_no_flag_runs_the_default_team_only():
    assert len(run_pilot.select_teams(None, False)) == 1


def test_unknown_team_is_refused():
    with pytest.raises(Exception, match="unknown team id"):
        run_pilot.select_teams(999, False)


# --- run_qa -----------------------------------------------------------------

@pytest.mark.parametrize("team_id", TEAM_IDS)
def test_l12_expects_the_configured_member_count(monkeypatch, team_id):
    team = get_team(team_id)
    ds = _dataset(monkeypatch, team)
    c = _check(run_qa.live_checks(ds, team), "L12")
    assert c["result"] == "PASS"
    assert c["expected"] == str(len(team.members))


def test_l12_fails_when_a_member_is_missing(monkeypatch):
    team = get_team(19)
    ds = _dataset(monkeypatch, team)
    ds["roster"] = ds["roster"][:-1]
    assert _check(run_qa.live_checks(ds, team), "L12")["result"] == "FAIL"


def test_l17_stays_strict_for_the_pilot_team(monkeypatch):
    team = get_team(18)
    ds = _dataset(monkeypatch, team)

    ds["config_provenance"]["pilot_lead_matches_roster"] = True
    assert _check(run_qa.live_checks(ds, team), "L17")["result"] == "PASS"

    ds["config_provenance"]["pilot_lead_matches_roster"] = False
    c = _check(run_qa.live_checks(ds, team), "L17")
    assert c["result"] == "FAIL" and c["severity"] == "CRITICAL"


@pytest.mark.parametrize("team_id", [t for t in TEAM_IDS if t != 18])
def test_l17_does_not_wrongly_fail_other_teams(monkeypatch, team_id):
    team = get_team(team_id)
    ds = _dataset(monkeypatch, team)
    ds["config_provenance"]["pilot_lead_matches_roster"] = False
    c = _check(run_qa.live_checks(ds, team), "L17")
    assert c["result"] == "PASS"
    assert "does not apply" in c["description"]


def test_no_team_literals_left_in_the_runners():
    for rel in ("06_QA/run_qa.py", "automation/run_pilot.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "Utharsika" not in text and "LED 222" not in text
