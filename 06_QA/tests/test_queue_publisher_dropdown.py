"""The Publisher dropdown must say what the publish gate says.

Team 23's Central Task Queue offered one value, `SYSTEM`, with the help
text "No human publisher is approved for this team ... publishers.entries
is empty". Both sentences had stopped being true: Jasmini is in
`config/team23_pilot.json` with staff_id 139 and the standing approval in
`~/.eod_secrets/team23_publishers.json` makes her `authorised`. The queue
owner typed a task, had no name to pick, and the Apps Script failed the
row on `Publisher is empty`.

The trap underneath it is the one these tests are really about:
`task_queue.PUBLISHER_OVERLAY` names TEAM 18's overlay file, so a caller
that omits `overlay=` reads Team 18's approvals whatever team it asked
for - and every other team then looks unapproved, with no error. That is
why `approved_labels` goes through the team's own publish profile.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from collector import publish_profile as pp
from collector import task_queue as tq

#: `06_QA/conftest.py` puts 04_Build on the path; the scripts under test
#: live in automation/, which no conftest adds.
AUTOMATION = Path(__file__).resolve().parents[2] / "automation"
if str(AUTOMATION) not in sys.path:
    sys.path.insert(0, str(AUTOMATION))

import set_queue_publisher_dropdown as mod          # noqa: E402

TEAMS = ("team19", "team22", "team23")


def _overlay(tmp_path, label, *, approved=True):
    """A standing-approval file in the overlay's own shape."""
    entry = {"label": label,
             "approved_by": "test" if approved else None,
             "approved_at": "2026-12-01" if approved else None}
    p = tmp_path / f"{label}_publishers.json"
    p.write_text(json.dumps({"publishers": [entry]}), encoding="utf-8")
    return p


@pytest.mark.parametrize("team", TEAMS)
def test_the_teams_own_overlay_is_what_authorises(tmp_path, monkeypatch,
                                                  team):
    """THE defect. Point the team at an overlay approving its own
    publisher and the label must appear."""
    prof = pp.get_profile(team)
    label = json.loads(prof.config_file.read_text(encoding="utf-8"))[
        "publishers"]["entries"][0]["label"]
    monkeypatch.setenv(prof.overlay_env,
                       str(_overlay(tmp_path, label)))
    ok, refused = mod.approved_labels(team)
    assert ok == [label], (ok, refused)


@pytest.mark.parametrize("team", TEAMS)
def test_team_18s_overlay_cannot_approve_another_team(tmp_path, monkeypatch,
                                                      team):
    """The failure mode that hid for days: reading the wrong file
    approves nobody and raises nothing. If `approved_labels` is ever
    'simplified' to drop the overlay argument, this fails."""
    prof = pp.get_profile(team)
    #: An overlay that approves Team 18's publisher, not this team's.
    monkeypatch.setenv(prof.overlay_env,
                       str(_overlay(tmp_path, "Utharsika")))
    ok, refused = mod.approved_labels(team)
    assert ok == [], "another team's approval authorised this team"
    assert refused, "the real publisher should be reported as unapproved"


@pytest.mark.parametrize("team", TEAMS)
def test_an_unapproved_publisher_is_never_offered(tmp_path, monkeypatch,
                                                  team):
    """A name in the shipped file is a candidate, not a permission. With
    approved_by/approved_at missing, the sheet must not offer it."""
    prof = pp.get_profile(team)
    label = json.loads(prof.config_file.read_text(encoding="utf-8"))[
        "publishers"]["entries"][0]["label"]
    monkeypatch.setenv(prof.overlay_env,
                       str(_overlay(tmp_path, label, approved=False)))
    ok, refused = mod.approved_labels(team)
    assert ok == []
    assert label in refused


@pytest.mark.parametrize("team", TEAMS)
def test_a_missing_overlay_approves_nobody(tmp_path, monkeypatch, team):
    """Deleting the overlay withdraws the approval. Re-running the
    script then has no name to offer, which is the documented way to
    revoke publishing."""
    prof = pp.get_profile(team)
    monkeypatch.setenv(prof.overlay_env, str(tmp_path / "absent.json"))
    ok, _ = mod.approved_labels(team)
    assert ok == []


def test_the_committed_files_still_approve_nobody():
    """The repository must never carry an approval. This is the same
    guarantee the other publisher guards assert, restated here because
    this script is a new reader of those files."""
    for team in TEAMS:
        cfg = tq.load_pilot_config(pp.get_profile(team).config_file,
                                   use_overlay=False)
        assert [p.authorised for p in cfg.publishers] == [False], team


def test_system_stays_on_the_list_and_stays_last():
    """`queue_refresh` writes SYSTEM into the Publisher column of every
    mirrored row. Dropping it would make each imported row invalid."""
    assert mod.options_for(["Jasmini"]) == ["Jasmini", "SYSTEM"]
    assert mod.options_for([]) == ["SYSTEM"]
    assert mod.SYSTEM == "SYSTEM"


def test_every_approved_name_is_offered_in_order():
    assert mod.options_for(["A", "B"]) == ["A", "B", "SYSTEM"]


def test_the_help_text_names_the_file_the_approval_lives_in(tmp_path,
                                                            monkeypatch):
    """The old message asserted a fact about configuration that had gone
    stale. The new one points at the file that decides, so a reader can
    check it rather than believe it."""
    prof = pp.get_profile("team23")
    msg = mod.input_message("team23", ["Jasmini"])
    assert "Jasmini" in msg
    assert prof.overlay_path.name in msg
    #: It must not claim the dropdown IS the permission.
    assert "re-checks" in msg


def test_sheet_id_comes_from_the_teams_own_delivery_file(tmp_path):
    """Three workbooks, three ids. An override is still honoured."""
    assert mod.sheet_id_for("team23", "EXPLICIT") == "EXPLICIT"
    ids = {t: mod.sheet_id_for(t) for t in TEAMS}
    assert len(set(ids.values())) == len(TEAMS), ids
