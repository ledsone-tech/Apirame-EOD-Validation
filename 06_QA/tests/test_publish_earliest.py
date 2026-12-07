"""`publish_earliest`: the per-team publish cutoff, and its gate.

Added 2026-12-04 with the approved change for PH teams 22 and 23. The
value matters operationally - it decides whether an approved task reaches
an employee today or after the working day has ended - so it is pinned
the same way every other business-controlled value in `CONTRACT.md` §1
is: the approval fields are asserted, and the RESTRICTIVE fallback is
asserted too, because that is the direction a malformed value must fail
in.
"""

from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import run_queue_publisher as rqp                    # noqa: E402
from collector import team_profile as tp             # noqa: E402

CHANGED = ("team22", "team23")


def block(team: str) -> dict:
    return json.loads(
        (ROOT / "config" / f"{team}_pilot.json").read_text(encoding="utf-8")
    )["publish_earliest"]


@pytest.mark.parametrize("team", CHANGED)
def test_the_block_is_fully_approved_not_half_filled(team):
    b = block(team)
    assert b["state"] == "APPROVED"
    assert str(b["approved_by"]).strip(), "an approval needs a name"
    assert str(b["approved_at"]).strip(), "an approval needs a date"
    assert b["value"] == "09:00"


@pytest.mark.parametrize("team", CHANGED)
def test_the_resolver_returns_the_approved_time(team):
    assert rqp.earliest_for(rqp.PUBLISH, team) == dtime(9, 0)


def test_team18_is_untouched_at_1745():
    #: Team 18 never reaches the config read: its 17:45 is a literal, and
    #: nothing written for another team may move it.
    assert rqp.earliest_for(rqp.PUBLISH, tp.DEFAULT_TEAM_KEY) == dtime(17, 45)


def test_the_morning_pass_has_no_cutoff_at_all():
    #: Reconciling early is read-only and harmless, so it is not gated.
    for team in CHANGED + (tp.DEFAULT_TEAM_KEY,):
        assert rqp.earliest_for(rqp.RECONCILE, team) is None


@pytest.mark.parametrize("team", CHANGED)
def test_the_eod_reporting_cutoff_was_not_touched(team):
    #: Requirement 9 of the 2026-12-04 approval: the EOD REPORTING snapshot
    #: and its trigger are a different thing from when a task may be
    #: published. Changing one must never move the other, so the pair is
    #: pinned here beside the change that could.
    #: Both became 17:15 on 2026-12-04 at the requesting user's written
    #: instruction (17:45/17:55 before that); the publish schedules did
    #: not move, which is the whole point of this test.
    raw = json.loads(
        (ROOT / "config" / f"{team}_pilot.json").read_text(encoding="utf-8"))
    rc = raw["reconciliation_checkpoint"]
    assert rc["time"] == "17:15"
    assert rc["run_at"] == "17:15"


@pytest.mark.parametrize("bad", [
    {"value": "09:00", "state": "PROPOSED",
     "approved_by": "x", "approved_at": "2026-12-04"},
    {"value": "09:00", "state": "APPROVED",
     "approved_by": "", "approved_at": "2026-12-04"},
    {"value": "09:00", "state": "APPROVED",
     "approved_by": "x", "approved_at": ""},
    {"value": "not a time", "state": "APPROVED",
     "approved_by": "x", "approved_at": "2026-12-04"},
    {"state": "APPROVED", "approved_by": "x", "approved_at": "2026-12-04"},
    "09:00",
])
def test_anything_short_of_a_full_approval_falls_back_to_1745(bad, tmp_path,
                                                              monkeypatch):
    """The fallback is deliberately the restrictive direction.

    An unapproved, withdrawn or unparseable value must never be the one
    that OPENS this gate - it has to leave the 17:45 refusal standing.
    """
    cfg = tmp_path / "fake_pilot.json"
    cfg.write_text(json.dumps({"publish_earliest": bad}), encoding="utf-8")

    class FakeProfile:
        config_file = cfg

    monkeypatch.setattr(rqp.tp, "get_profile", lambda _t: FakeProfile())
    assert rqp.earliest_for(rqp.PUBLISH, "team22") == dtime(17, 45)


def test_an_unreadable_config_also_falls_back(tmp_path, monkeypatch):
    class FakeProfile:
        config_file = tmp_path / "does_not_exist.json"

    monkeypatch.setattr(rqp.tp, "get_profile", lambda _t: FakeProfile())
    assert rqp.earliest_for(rqp.PUBLISH, "team22") == dtime(17, 45)
