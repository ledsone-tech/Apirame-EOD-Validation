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

#: `declared_task_id_prefix`, not `task_id_prefix`: the approved-only
#: property RAISES for a team whose namespace is still PROPOSED, so one
#: such team would stop this check from covering any of the others. The
#: declaration is what must be unique; approval is enforced where an id is
#: issued.
ISOLATED = ("queue_ref_prefix", "bot", "declared_task_id_prefix", "log_name",
            "heartbeat_name", "log_env", "heartbeat_env")


@pytest.mark.parametrize("field", ISOLATED)
def test_no_two_teams_share(field):
    values = [getattr(p, field) for p in pp.load_profiles().values()]
    assert len(set(values)) == len(values)


def test_an_unapproved_namespace_does_not_blind_the_prefix_check(
        tmp_path, monkeypatch):
    """`task_id_prefix` raises for an unapproved namespace, so reading that
    property in the uniqueness check above would turn a seven-team check
    into an error that covers nobody. `declared_task_id_prefix` reads the
    declaration instead, and approval stays enforced where an id is issued.

    This used eBay, which was PROPOSED until it was approved on
    2026-12-04. It now forces a copy of a real config back to PROPOSED, so
    the property is tested rather than whichever team is unapproved today.
    """
    import json

    from collector import task_id_namespace as tin

    original = tin.tp.get_profile
    raw = json.loads(original("ebay").config_file.read_text("utf-8"))
    raw["task_id_prefix"]["state"] = "PROPOSED"
    raw["task_id_prefix"]["approved_by"] = None
    raw["task_id_prefix"]["approved_at"] = None
    copy = tmp_path / "pilot_proposed.json"
    copy.write_text(json.dumps(raw), encoding="utf-8")

    class _Stand:
        key = "ebay"
        config_file = copy

    monkeypatch.setattr(tin.tp, "get_profile", lambda k=None: _Stand)
    prof = pp.get_profile("ebay")
    with pytest.raises(Exception):
        tin.namespace("ebay", reload=True)
    assert prof.declared_task_id_prefix == "TMP-EBAY-"

    monkeypatch.setattr(tin.tp, "get_profile", original)
    tin.namespace("ebay", reload=True)
    assert prof.task_id_prefix == "TMP-EBAY-"


def test_every_profile_declares_a_prefix_the_check_can_read():
    for prof in pp.load_profiles().values():
        assert prof.declared_task_id_prefix.strip()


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
    assert pp.DM.config_file.name == "dm_pilot.json"


def test_the_task_id_prefix_comes_from_configuration():
    """Not a literal on the profile, and that is the whole fix.

    Held here as `DM-TSK-` it was one of three disagreeing opinions about
    the same value, and no code path ever issued one, so nothing failed.
    It now reads `config/<team>_pilot.json` through
    `collector.task_id_namespace`; `CONTRACT.md` 1.7 is the record.
    """
    assert pp.TEAM18.task_id_prefix == "TMP-18-"
    assert pp.DM.task_id_prefix == "TMP-DM-"
    assert pp.DM.task_id_prefix != pp.TEAM18.task_id_prefix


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
    # All four are NAMED - the project owner named Muguntha, Sathees and
    # MD on 2026-11-23, and Dilaksi on 2026-12-03 - and none is
    # authorised. Identity is verified; publishing rights are a
    # separate, deliberate grant that is never written into this file.
    assert {p.label for p in cfg.publishers} == {"Muguntha", "Dilaksi",
                                                 "Sathees", "MD"}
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


# ---------------------------------------------------------------------------
# The standing approval is PER TEAM
# ---------------------------------------------------------------------------

def test_each_team_has_its_own_overlay_path():
    """`_overlay_approvals` keys on LABEL, and both teams name a
    publisher "Sathees". One shared overlay approving Sathees would
    approve them for Utharsika and Digital Marketing at once, from a
    single line nobody wrote twice."""
    assert pp.TEAM18.overlay_name == "team18_publishers.json"
    assert pp.DM.overlay_name == "dm_publishers.json"
    assert pp.TEAM18.overlay_path != pp.DM.overlay_path


def test_both_teams_name_a_publisher_called_sathees():
    """The reason the overlay has to be per team, as a fact rather than
    an argument."""
    import json as _json
    labels = {}
    for key, profile in pp.load_profiles().items():
        raw = _json.loads(profile.config_file.read_text(encoding="utf-8"))
        labels[key] = {e["label"] for e in raw["publishers"]["entries"]}
    assert "Sathees" in labels["team18"]
    assert "Sathees" in labels["dm"]


def test_a_shared_overlay_is_refused_at_load(monkeypatch):
    clash = replace(pp.DM, overlay_name=pp.TEAM18.overlay_name)
    monkeypatch.setattr(pp, "_PROFILES", (pp.TEAM18, clash))
    with pytest.raises(pp.PublishProfileError, match="overlay_name"):
        pp.load_profiles()


def test_an_overlay_approves_only_for_its_own_team(tmp_path,
                                                   monkeypatch):
    """Written as the real DM overlay is: one label, approved_by and
    approved_at set. It must not reach the other team's config."""
    from collector import task_queue as tq
    overlay = tmp_path / "dm_publishers.json"
    overlay.write_text(json.dumps({"publishers": [
        {"label": "Sathees", "approved_by": "the account owner",
         "approved_at": "2026-11-23"}]}), encoding="utf-8")

    dm = tq.load_pilot_config(path=pp.DM.config_file, overlay=overlay)
    assert [p.label for p in tq.authorised_publishers(dm)] == ["Sathees"]

    # The same overlay is simply not consulted for Team 18, because the
    # Team 18 profile points somewhere else.
    t18 = tq.load_pilot_config(path=pp.TEAM18.config_file,
                               overlay=pp.TEAM18.overlay_path)
    assert "Sathees" not in [p.label
                             for p in tq.authorised_publishers(t18)]


def test_an_overlay_cannot_invent_a_publisher(tmp_path):
    """It fills approved_by and approved_at ONLY, and only for a label
    the shipped file already names."""
    from collector import task_queue as tq
    overlay = tmp_path / "dm_publishers.json"
    overlay.write_text(json.dumps({"publishers": [
        {"label": "Somebody Else", "staff_id": 999,
         "approved_by": "me", "approved_at": "2026-11-23"}]}),
        encoding="utf-8")
    cfg = tq.load_pilot_config(path=pp.DM.config_file, overlay=overlay)
    assert "Somebody Else" not in {p.label for p in cfg.publishers}
    assert list(tq.authorised_publishers(cfg)) == []


def test_an_overlay_cannot_approve_md(tmp_path):
    """MD has no staff_id in the shipped file, and `authorised` needs
    one - so an overlay naming MD still authorises nobody."""
    from collector import task_queue as tq
    overlay = tmp_path / "dm_publishers.json"
    overlay.write_text(json.dumps({"publishers": [
        {"label": "MD", "approved_by": "me", "approved_at": "2026-11-23"}]}),
        encoding="utf-8")
    cfg = tq.load_pilot_config(path=pp.DM.config_file, overlay=overlay)
    assert list(tq.authorised_publishers(cfg)) == []


def test_a_half_filled_overlay_approves_nobody(tmp_path):
    from collector import task_queue as tq
    overlay = tmp_path / "dm_publishers.json"
    overlay.write_text(json.dumps({"publishers": [
        {"label": "Muguntha", "approved_by": "me"}]}), encoding="utf-8")
    cfg = tq.load_pilot_config(path=pp.DM.config_file, overlay=overlay)
    assert list(tq.authorised_publishers(cfg)) == []


def test_the_tracked_dm_config_still_approves_nobody():
    """Whatever is on this machine, what is in the REPOSITORY must
    approve nobody - so a fresh checkout cannot publish."""
    from collector import task_queue as tq
    cfg = tq.load_pilot_config(path=pp.DM.config_file, use_overlay=False)
    assert list(tq.authorised_publishers(cfg)) == []


def test_the_delivery_config_checks_its_own_teams_publishers(tmp_path):
    """`blockers()` called `load_pilot_config()` with no path, so a DM
    worker asked whether TEAM 18 had an approved publisher and named
    team18_pilot.json in the answer. The same leak as in
    `print_status`, in the other place an operator looks."""
    import automation.delivery_worker as dwk
    cfg = dwk.WorkerConfig(spreadsheet_id="x", dsn="y",
                           approved_by="me", enabled=True,
                           pilot_path=str(pp.DM.config_file),
                           overlay_path=str(tmp_path / "absent.json"))
    blockers = " ".join(cfg.blockers())
    assert "dm_pilot.json" in blockers
    assert "team18_pilot.json" not in blockers


def test_the_delivery_config_defaults_to_team18():
    """Omitted, it means Team 18 - so every existing caller is
    unchanged."""
    import automation.delivery_worker as dwk
    cfg = dwk.WorkerConfig(spreadsheet_id="x", dsn="y", enabled=True)
    assert cfg.pilot_path is None
    assert "team18_pilot.json" in " ".join(cfg.blockers())
