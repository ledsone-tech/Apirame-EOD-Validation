"""The team registry, and the isolation it is there to guarantee.

The point of these tests is not that `team_profile` returns dataclasses.
It is that adding Digital Marketing cannot reach the live Utharsika
checkpoints - not through a shared ledger, not through a shared run key,
not through a shared credential pointer, and not by quietly changing which
file Team 18 reads its 09:00 from.
"""

from __future__ import annotations

import pytest

from collector import checkpoints
from collector import team_profile as tp


# ---------------------------------------------------------------------------
# Team 18 must not move
# ---------------------------------------------------------------------------

def test_team18_profile_matches_the_shipped_literals():
    """The values copied out of the live modules are still those values.

    If someone edits a path here, the Team 18 checkpoints start reading a
    different ledger or writing a different log and nothing else complains.
    These are the strings the production jobs already use.
    """
    p = tp.get_profile("team18")
    assert p.config_file.name == "team18_pilot.json"
    assert p.sources_file.name == "team18_mywork_sources.json"
    assert p.ledger_file.name == "team18_live_runs.json"
    assert p.delivery_file.name == "team18_delivery.json"
    assert p.delivery_env == "EOD_TEAM18_DSN_FILE"
    assert p.log_name == "team18_live_checkpoint.log"
    assert p.assignment_task_name == "Team18_Assignment_QA_0900"
    assert p.eod_task_name == "Team18_EOD_Validation_1500"


def test_the_default_team_is_still_team18():
    """Every command line written before DM existed keeps its meaning."""
    assert tp.DEFAULT_TEAM_KEY == "team18"
    assert tp.get_profile().key == "team18"
    assert tp.get_profile(None).key == "team18"


def test_settings_without_a_team_still_reads_the_team18_file():
    """`checkpoints.settings()` is called at import time in several
    modules, always meaning Team 18. Adding a second team must not have
    changed what the no-argument call returns."""
    assert (checkpoints.settings(reload=True).source
            == checkpoints.CONFIG_PATH)
    assert checkpoints.CONFIG_PATH.name == "team18_pilot.json"


# ---------------------------------------------------------------------------
# Cross-team isolation
# ---------------------------------------------------------------------------

ISOLATED_FIELDS = ("config_file", "sources_file", "ledger_file",
                   "run_key_prefix", "delivery_file", "delivery_env",
                   "log_name", "assignment_task_name", "eod_task_name")


@pytest.mark.parametrize("field", ISOLATED_FIELDS)
def test_no_two_teams_share(field):
    values = [getattr(p, field) for p in tp.load_profiles().values()]
    assert len(set(values)) == len(values), (
        f"two teams share {field}; one team's run state would overwrite "
        f"the other's")


def test_run_keys_cannot_collide_across_teams():
    """The same checkpoint on the same day, for two teams, is two keys.

    A shared key would let the DM 09:00 run mark the Team 18 09:00 as
    already taken, and the Team 18 report would never be written.
    """
    a = tp.get_profile("team18").run_key("ASSIGNMENT_0900", "2026-11-23")
    b = tp.get_profile("dm").run_key("ASSIGNMENT_0900", "2026-11-23")
    assert a != b
    assert a.startswith("TEAM18:")
    assert b.startswith("DM:")


def test_a_registry_with_a_collision_is_refused_not_returned(monkeypatch):
    """The check runs at load time, not at the first silent collision."""
    from dataclasses import replace
    clash = replace(tp.DM, ledger_file=tp.TEAM18.ledger_file)
    monkeypatch.setattr(tp, "_PROFILES", (tp.TEAM18, clash))
    with pytest.raises(tp.TeamProfileError, match="ledger_file"):
        tp.load_profiles()


def test_an_unknown_team_is_an_error_not_a_default():
    with pytest.raises(tp.TeamProfileError, match="unknown team"):
        tp.get_profile("marketing")


# ---------------------------------------------------------------------------
# The DM profile
# ---------------------------------------------------------------------------

def test_dm_profile_points_at_its_own_everything():
    p = tp.get_profile("dm")
    assert p.config_file.name == "dm_pilot.json"
    assert p.sources_file.name == "dm_mywork_sources.json"
    assert p.run_key_prefix == "DM"
    assert p.sources_template.name == "dm_mywork_sources.example.json"
    assert p.sources_template.is_file(), (
        "the committed template is how a new machine learns the shape of "
        "the git-ignored file")


def test_dm_has_its_own_checkpoint_configuration_and_it_loads():
    cfg = checkpoints.settings(team="dm", reload=True)
    assert cfg.source.name == "dm_pilot.json"
    assert cfg.timezone_name == "Asia/Colombo"
    # The configured values are read, not assumed. Whether they are the
    # RIGHT values for DM is a management question, recorded in the file.
    assert cfg.assignment_cutoff < cfg.eod_deadline


def test_the_two_teams_settings_are_cached_separately():
    """One cache for two teams would serve Team 18's 09:00 to DM."""
    a = checkpoints.settings(team="team18", reload=True)
    b = checkpoints.settings(team="dm")
    assert a.source != b.source
    assert checkpoints.settings(team="team18").source == a.source
