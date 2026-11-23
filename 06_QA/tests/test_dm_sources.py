"""DM's sources: the shared readers, its own pointer, and the one rule
that is genuinely different.

The classification tests carry the weight here. Counting the EOD alarm as
an assignment is the kind of mistake that makes a report look fine while
saying the opposite of the truth - the team's numbers improve the worse
the day went - so each property of the classifier gets its own assertion.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from collector import dm_roster as dr
from collector import dm_sources as ds
from collector import live_team18 as live
from collector import team_profile as tp


def _profile(tmp_path, cfg: dict):
    path = tmp_path / "dm_pilot.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return replace(tp.DM, config_file=path)


def _post(pid, creator):
    return {"post_id": pid, "created_by": creator, "staff_id": 24}


# ---------------------------------------------------------------------------
# The shipped classification
# ---------------------------------------------------------------------------

def test_the_shipped_rules_load_and_are_marked_proposed():
    rules = ds.load_rules()
    assert rules.state == "PROPOSED", (
        "an approved state here would be a claim nobody made")
    assert rules.by_creator


def test_the_eod_alarm_is_not_an_assignment():
    """102 posts in 21 days say 'EOD not delivered by 15:00 today'.

    An EOD checker that counts its own alarm as work rewards a bad day.
    """
    rules = ds.load_rules()
    verdict = rules.classify(_post(1, "EOD sheet deadline (MD-064)"))
    assert verdict.post_class == ds.EOD_PROCESS_NOTICE
    assert not verdict.is_work


def test_a_sheet_fault_notice_is_not_an_assignment():
    rules = ds.load_rules()
    verdict = rules.classify(
        _post(2, "Sheet redirect (MD 28 Oct) from Prime Bot"))
    assert verdict.post_class == ds.SHEET_FAULT_NOTICE


def test_real_work_creators_stay_work():
    """The bots that actually hand DM its work."""
    rules = ds.load_rules()
    for creator in ("PG job CONTENT_DELIVERY v2",
                    "Website daily work (WEBSITE_ITEMS_TO_BOARD)",
                    "Organic Bot (TSK-001 sheet only)",
                    "PPC Bot (PMAX daily, MDI-20261028-60)",
                    "Prime router (COM-023)",
                    "Tech"):
        assert rules.classify(_post(3, creator)).is_work, creator


def test_an_unknown_creator_is_work_not_a_notice():
    """The safe default. Treating an unknown creator as a notice would
    remove real assignments from the report and show a person as having
    nothing to do."""
    assert ds.load_rules().classify(
        _post(4, "Some Bot Nobody Has Seen")).is_work


def test_a_post_with_no_creator_is_not_verifiable():
    """Not work, not a notice: a row we cannot classify."""
    verdict = ds.load_rules().classify(_post(5, None))
    assert verdict.post_class == ds.UNCLASSIFIABLE
    assert not verdict.is_work and not verdict.is_notice


# ---------------------------------------------------------------------------
# split_posts loses nothing
# ---------------------------------------------------------------------------

def test_split_posts_keeps_every_row_and_says_why():
    rows = [_post(1, "EOD sheet deadline (MD-064)"),
            _post(2, "PG job CONTENT_DELIVERY v2"),
            _post(3, "Sheet redirect (MD 28 Oct) from Prime Bot"),
            _post(4, "")]
    work, notices, unknown = ds.split_posts(rows)
    assert len(work) + len(notices) + len(unknown) == len(rows)
    assert [r["post_id"] for r in work] == [2]
    assert {r["post_id"] for r in notices} == {1, 3}
    assert [r["post_id"] for r in unknown] == [4]
    for row in notices:
        assert row["class_decided_by"], (
            "a reviewer must be able to see which created_by decided it")
        assert row["class_state"] == "PROPOSED"


def test_split_posts_does_not_mutate_its_input():
    rows = [_post(1, "EOD sheet deadline (MD-064)")]
    ds.split_posts(rows)
    assert "post_class" not in rows[0]


# ---------------------------------------------------------------------------
# Configuration faults are refused, not guessed past
# ---------------------------------------------------------------------------

def test_a_configuration_with_no_classification_counts_everything(tmp_path):
    """Visible over-counting beats invisible under-counting."""
    p = _profile(tmp_path, {})
    rules = ds.load_rules(p)
    assert rules.by_creator == {}
    assert rules.state == "NOT_CONFIGURED"
    assert rules.classify(_post(1, "EOD sheet deadline (MD-064)")).is_work


def test_an_empty_creator_in_the_list_is_refused(tmp_path):
    """An empty string would match every unattributed row."""
    p = _profile(tmp_path, {"task_classification": {
        "state": "PROPOSED", ds.EOD_PROCESS_NOTICE: [""]}})
    with pytest.raises(ds.DmSourceError, match="empty"):
        ds.load_rules(p)


def test_one_creator_in_two_classes_is_refused(tmp_path):
    p = _profile(tmp_path, {"task_classification": {
        "state": "PROPOSED",
        ds.EOD_PROCESS_NOTICE: ["X Bot"],
        ds.SHEET_FAULT_NOTICE: ["X Bot"]}})
    with pytest.raises(ds.DmSourceError, match="classified both"):
        ds.load_rules(p)


def test_a_class_that_is_not_a_list_is_refused(tmp_path):
    p = _profile(tmp_path, {"task_classification": {
        "state": "PROPOSED", ds.EOD_PROCESS_NOTICE: "X Bot"}})
    with pytest.raises(ds.DmSourceError, match="must be a list"):
        ds.load_rules(p)


# ---------------------------------------------------------------------------
# Pointers and reuse
# ---------------------------------------------------------------------------

def test_dm_and_team18_never_read_the_same_delivery_file():
    """That file carries the operational workbook id. One shared file is
    how the DM report ends up written into the Utharsika workbook."""
    assert ds.delivery_file(tp.DM) != tp.TEAM18.delivery_file


def test_the_delivery_env_var_overrides_the_default(monkeypatch, tmp_path):
    target = tmp_path / "elsewhere.json"
    monkeypatch.setenv(tp.DM.delivery_env, str(target))
    assert ds.delivery_file(tp.DM) == target


def test_a_missing_delivery_file_names_what_it_needs(monkeypatch, tmp_path):
    monkeypatch.setenv(tp.DM.delivery_env, str(tmp_path / "absent.json"))
    with pytest.raises(ds.DmSourceError) as exc:
        ds.read_dsn(tp.DM)
    assert "spreadsheet_id" in str(exc.value)
    assert "must NOT be the Team 18 workbook" in str(exc.value)


def test_sources_for_produces_what_the_shared_reader_already_reads(tmp_path):
    """DM reuses `live_team18.read_mywork_live` rather than copying it, so
    the bridge must emit exactly the three keys that reader indexes."""
    report = dr.RosterReport(members=(
        dr.DmMember(staff_id=24, sub_team="SEO", staff_level="Senior",
                    employee="A", sheet_id="SHEET-A"),
        dr.DmMember(staff_id=41, sub_team="SEO", staff_level="Senior"),
    ), unresolved=((41, "no row"),))
    rows = ds.sources_for(report)
    assert rows == [{"staff_id": 24, "employee": "A",
                     "sheet_id": "SHEET-A"}]

    # And that reader really does open exactly those sheet ids.
    opened = []

    class _Client:
        def open_by_key(self, key):
            opened.append(key)
            raise RuntimeError("no network in a test")

    sheets = live.read_mywork_live(_Client(), rows)
    assert opened == ["SHEET-A"]
    assert sheets[0].read_state != "OK"
    assert sheets[0].staff_id == 24
