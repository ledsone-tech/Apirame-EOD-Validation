"""The publishing identity of a team, and the five values two teams must
never share.

The Team 18 pipeline is proven - `TMP-18-0007` became `BP-337896`, the
gate said `SENT`, and `person_sheet_position` showed it on the
employee's sheet 23 minutes later. So the first duty of these tests is
negative: adding Digital Marketing must not have moved anything Team 18
depends on.

Every publishing test here uses SYNTHETIC task ids and staff ids. None
of them calls `fn_task_submit`, and none of them needs a database.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from collector import publish_profile as pp
from collector import queue_reconcile as qr
from collector import team_profile as tp


# ---------------------------------------------------------------------------
# Team 18 must not move
# ---------------------------------------------------------------------------

def test_team18_profile_matches_the_live_pipeline():
    """These are the strings in `person_board_post` right now."""
    p = pp.TEAM18
    assert p.queue_ref_prefix == "TEAM18-QUEUE-"
    assert p.bot == "TEAM18_QUEUE"
    assert p.task_id_prefix == "TMP-18-"
    assert p.log_name == "team18_publish_worker.log"
    assert p.heartbeat_name == "team18_publish_worker_heartbeat.json"
    assert p.log_env == "EOD_PUBLISH_WORKER_LOG"
    assert p.heartbeat_env == "EOD_PUBLISH_WORKER_HEARTBEAT"


def test_team18_source_ref_is_unchanged():
    """The exact key the live rows carry.

    `TEAM18-QUEUE-TMP-18-0007` is in `person_board_post.source_ref` for
    post 337896. If this function ever returns anything else, the
    duplicate guard stops finding work that was already submitted and
    the next run submits it again.
    """
    assert qr.source_ref_for("TMP-18-0007") == "TEAM18-QUEUE-TMP-18-0007"
    assert qr.source_ref_for("TMP-18-0001") == "TEAM18-QUEUE-TMP-18-0001"


def test_omitting_the_team_means_team18():
    assert pp.DEFAULT_TEAM_KEY == "team18"
    assert pp.get_profile().team_key == "team18"
    assert (qr.source_ref_for("TMP-18-0006")
            == qr.source_ref_for("TMP-18-0006", team="team18"))


def test_source_ref_tolerates_an_empty_task_id():
    """A row a lead has just typed has no Task ID yet, and
    `queue_reconcile` calls this to CLASSIFY it as NEEDS_HUMAN. Raising
    here took the morning reconciliation down with a traceback - a
    stricter function that reported less."""
    assert qr.source_ref_for("") == "TEAM18-QUEUE-"
    assert pp.DM.source_ref_for("") == "DM-QUEUE-"


def test_the_dm_queue_builder_is_strict_where_it_matters():
    """At the point a SUBMISSION is built, an empty key would be used as
    an idempotency token - and one that matches every row guards none."""
    from collector import dm_queue as dq
    with pytest.raises(ValueError, match="empty"):
        dq.source_ref_for("  ")
    assert dq.source_ref_for("DM-TSK-0001") == "DM-QUEUE-DM-TSK-0001"


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------

ISOLATED = ("queue_ref_prefix", "bot", "task_id_prefix", "log_name",
            "heartbeat_name", "log_env", "heartbeat_env")


@pytest.mark.parametrize("field", ISOLATED)
def test_no_two_teams_share(field):
    values = [getattr(p, field) for p in pp.load_profiles().values()]
    assert len(set(values)) == len(values)


def test_no_prefix_is_a_prefix_of_another():
    """A `LIKE 'TEAM18-QUEUE-%'` lookup would match a longer prefix
    that started with it, and find the other team's posts."""
    prefixes = [p.queue_ref_prefix for p in pp.load_profiles().values()]
    for a in prefixes:
        for b in prefixes:
            if a is not b and a != b:
                assert not b.startswith(a)


def test_a_shared_prefix_is_refused_at_load(monkeypatch):
    clash = replace(pp.DM, queue_ref_prefix=pp.TEAM18.queue_ref_prefix)
    monkeypatch.setattr(pp, "_PROFILES", (pp.TEAM18, clash))
    with pytest.raises(pp.PublishProfileError, match="queue_ref_prefix"):
        pp.load_profiles()


def test_a_prefix_that_extends_another_is_refused(monkeypatch):
    clash = replace(pp.DM, queue_ref_prefix="TEAM18-QUEUE-DM-")
    monkeypatch.setattr(pp, "_PROFILES", (pp.TEAM18, clash))
    with pytest.raises(pp.PublishProfileError, match="starts with"):
        pp.load_profiles()


def test_a_shared_bot_is_refused(monkeypatch):
    """`task_objective_map` can hold a live gate block against a bot.
    One bot for two teams means a hold on one silently stops the other."""
    clash = replace(pp.DM, bot=pp.TEAM18.bot)
    monkeypatch.setattr(pp, "_PROFILES", (pp.TEAM18, clash))
    with pytest.raises(pp.PublishProfileError, match="bot"):
        pp.load_profiles()


def test_dm_namespaces_are_distinct_on_sight():
    assert pp.DM.queue_ref_prefix == "DM-QUEUE-"
    assert pp.DM.bot == "DM_QUEUE"
    assert pp.DM.task_id_prefix == "DM-TSK-"
    assert pp.DM.config_file.name == "dm_pilot.json"


def test_each_team_reads_its_own_publisher_approvals():
    """One configuration file for two teams would mean approving a
    publisher for one approves them for both."""
    assert pp.DM.config_file != pp.TEAM18.config_file


def test_an_unknown_team_is_an_error_not_a_default():
    with pytest.raises(pp.PublishProfileError, match="unknown team"):
        pp.get_profile("marketing")


# ---------------------------------------------------------------------------
# The roster check: who a team may publish to
# ---------------------------------------------------------------------------

def test_the_dm_roster_is_the_sixteen():
    ids = pp.roster_staff_ids(pp.DM)
    assert len(ids) == 16
    assert 24 in ids                     # Muguntha


@pytest.mark.parametrize("staff_id", [24, 51, 361])
def test_a_dm_employee_passes_the_roster_check(staff_id):
    assert pp.assert_on_roster(staff_id, pp.DM) == staff_id


@pytest.mark.parametrize("staff_id", [325, 85, 136])
def test_a_team18_employee_is_refused_by_name_for_dm(staff_id):
    """The cross-team guard at the publishing layer.

    Without it a DM request could name staff 325 - an Utharsika
    employee - and the submission would succeed, putting a Digital
    Marketing task on a Team 18 board with a `DM-QUEUE-` reference
    nobody would think to look for.
    """
    with pytest.raises(pp.PublishProfileError, match="team18"):
        pp.assert_on_roster(staff_id, pp.DM)


def test_a_dm_employee_is_refused_for_team18():
    """Both directions, or it is not isolation."""
    with pytest.raises(pp.PublishProfileError, match="'dm'"):
        pp.assert_on_roster(51, pp.TEAM18)


def test_a_stranger_is_refused_without_naming_a_team():
    with pytest.raises(pp.PublishProfileError, match="not on the"):
        pp.assert_on_roster(999999, pp.DM)


def test_no_staff_id_is_refused_rather_than_defaulted():
    with pytest.raises(pp.PublishProfileError, match="no staff id"):
        pp.assert_on_roster(None, pp.DM)


def test_a_missing_configuration_is_refused_not_treated_as_empty(
        tmp_path, monkeypatch):
    """An empty roster would make every assignee invalid, which looks
    like a safe failure and is really an unreadable one."""
    profile = replace(pp.DM, team_key="dm")
    monkeypatch.setattr(tp, "_PROFILES",
                        (tp.TEAM18,
                         replace(tp.DM, config_file=tmp_path / "absent")))
    with pytest.raises(pp.PublishProfileError, match="no configuration"):
        pp.roster_staff_ids(profile)


# ---------------------------------------------------------------------------
# Delivery is not submission
# ---------------------------------------------------------------------------

def test_a_post_on_the_sheet_is_delivered():
    state, why = pp.delivery_state(
        [{"pos": 9, "first_shown_at": "2026-11-20 10:12:35+05:30"}],
        post_id=337896, staff_id=85)
    assert state == pp.DELIVERED
    assert "10:12:35" in why and "position 9" in why


def test_a_post_not_yet_on_the_sheet_is_not_called_undelivered():
    """It took 7 and 23 minutes on the two Team 18 tasks traced, so
    shortly after a submission this is normal."""
    state, why = pp.delivery_state([], post_id=337896, staff_id=85)
    assert state == pp.NOT_YET_DELIVERED
    assert "7-23 minutes" in why


def test_a_failed_lookup_is_not_verifiable_never_undelivered():
    """A source that did not answer is not a sheet without the task on
    it. Reporting an employee as not having been given their work, on
    the strength of a query that failed, is the 2026-11-18 mistake in
    another costume."""
    state, why = pp.delivery_state(None, post_id=337896, staff_id=85)
    assert state == pp.DELIVERY_UNKNOWN
    assert "did not answer" in why


def test_no_post_id_means_nothing_to_look_for():
    state, _ = pp.delivery_state([], post_id=None, staff_id=85)
    assert state == pp.DELIVERY_UNKNOWN


def test_submitted_and_delivered_are_different_words():
    assert pp.SUBMITTED != pp.DELIVERED
    assert pp.NOT_YET_DELIVERED != pp.DELIVERY_UNKNOWN


def test_the_delivery_query_reads_only_person_sheet_position():
    sql = pp.DELIVERY_SQL.upper()
    assert "PERSON_SHEET_POSITION" in sql
    assert sql.strip().startswith("SELECT")
    for verb in ("INSERT", "UPDATE", "DELETE", "DROP"):
        assert verb not in sql


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def test_each_team_writes_its_own_log_and_heartbeat(monkeypatch):
    monkeypatch.delenv(pp.TEAM18.log_env, raising=False)
    monkeypatch.delenv(pp.DM.log_env, raising=False)
    monkeypatch.delenv(pp.TEAM18.heartbeat_env, raising=False)
    monkeypatch.delenv(pp.DM.heartbeat_env, raising=False)
    assert pp.TEAM18.log_path != pp.DM.log_path
    assert pp.TEAM18.heartbeat_path != pp.DM.heartbeat_path


def test_the_env_override_still_wins(monkeypatch, tmp_path):
    """The suite relies on this: a test run must never write the
    operational log an operator reads."""
    monkeypatch.setenv(pp.DM.log_env, str(tmp_path / "x.log"))
    assert pp.DM.log_path == tmp_path / "x.log"


# ---------------------------------------------------------------------------
# The configuration the worker reads
# ---------------------------------------------------------------------------

def test_the_dm_configuration_loads_through_the_shared_loader():
    """`load_pilot_config` required a `label` on every roster member and
    a `priority` block, and raised `KeyError` on the DM file - on
    `--status`, the one command an operator runs to find out whether
    publishing is safe. DM carries no names by design."""
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(path=pp.DM.config_file, use_overlay=False)
    assert len(cfg.roster) == 16
    assert cfg.team_id is None, (
        "DM is a department; ph_allocation_team has no row for it")
    assert cfg.roster[24].startswith("staff ") or cfg.roster[24]


def test_the_dm_configuration_approves_nobody():
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(path=pp.DM.config_file, use_overlay=False)
    assert list(tq.authorised_publishers(cfg)) == []
    # All three are NAMED - the project owner named them - and none is
    # authorised. Identity is verified; publishing rights are a
    # separate, deliberate grant.
    assert {p.label for p in cfg.publishers} == {"Muguntha", "Sathees", "MD"}
    assert all(p.approved_by is None for p in cfg.publishers)


def test_team18_still_has_its_team_id():
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(use_overlay=False)
    assert cfg.team_id == 18
    assert len(cfg.roster) == 5


def test_the_dm_roster_commits_no_name():
    """CLAUDE.md forbids committing staff names, which is why the
    loader had to stop requiring a label."""
    raw = json.loads(pp.DM.config_file.read_text(encoding="utf-8"))
    for m in raw["roster"]["members"]:
        assert "label" not in m
        assert "name" not in m
