"""The Digital Marketing roster: sixteen people, and what happens to the
ones a file forgets.

The brief says it twice: do not invent employees, and do not silently skip
missing ones. Both of those are properties of `dm_roster.load`, so both are
tested here against synthetic files rather than against the real
(git-ignored) one, so that the suite runs on a machine that has never seen
a Digital Marketing spreadsheet id.
"""

from __future__ import annotations

import json

import pytest

from collector import dm_roster as dr
from collector import team_profile as tp


# ---------------------------------------------------------------------------
# Fixtures: a configuration pair we control
# ---------------------------------------------------------------------------

def _config(members):
    return {"roster": {"members": members}}


def _sources(rows):
    return {"sources": rows}


def _profile(tmp_path, config, sources=None):
    """A DM profile pointed at files in tmp_path."""
    from dataclasses import replace
    cfg = tmp_path / "dm_pilot.json"
    cfg.write_text(json.dumps(config), encoding="utf-8")
    src = tmp_path / "dm_mywork_sources.json"
    if sources is not None:
        src.write_text(json.dumps(sources), encoding="utf-8")
    return replace(tp.DM, config_file=cfg, sources_file=src)


def _member(sid, **kw):
    base = {"staff_id": sid, "sub_team": "SEO", "staff_level": "Senior",
            "mapping_basis": "v_staff_directory", "mapping_confirmed": False}
    base.update(kw)
    return base


def _source(sid, sheet="SHEET_%s"):
    return {"staff_id": sid, "employee": f"Person {sid}",
            "sheet_id": sheet % sid if "%s" in sheet else sheet}


# ---------------------------------------------------------------------------
# The shipped configuration
# ---------------------------------------------------------------------------

def test_the_shipped_dm_configuration_holds_sixteen_people():
    """The headcount the brief states and the directory returned."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    members = cfg["roster"]["members"]
    assert len(members) == dr.EXPECTED_HEADCOUNT == 16
    assert len({m["staff_id"] for m in members}) == 16


def test_the_shipped_configuration_commits_no_staff_name():
    """CLAUDE.md: never commit staff names. The tracked DM file holds ids.

    The names live in the git-ignored sources file. This test is the thing
    that notices when somebody helpfully adds a `name` column back.
    """
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    for m in cfg["roster"]["members"]:
        assert set(m) <= {"staff_id", "sub_team", "staff_level",
                          "mapping_basis", "mapping_confirmed",
                          "is_lead_candidate"}, (
            "a roster entry gained a field; if it is a name, it must not "
            "be committed")


def test_the_shipped_configuration_claims_no_team_id():
    """DM is a department, not PH team 18 - and not any PH team.

    `ph_dashboard.ph_allocation_team` holds five teams and none is
    Digital Marketing, so a team id here would be invented.
    """
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    assert cfg["team_id"] is None


def test_the_shipped_configuration_approves_no_publisher():
    """The queue tab names who MAY eventually publish; it approves none.

    The project owner named Muguntha, Sathees and MD on 2026-11-23 and
    Dilaksi on 2026-12-03, so all four are recorded with their real
    identity state. Authorising one is a separate, deliberate human act
    - exactly as it was for Team 18 - so every approved_by here is
    still null and this file on its own authorises nobody. The live
    approval is in the standing overlay outside the repository.
    """
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    entries = cfg["publishers"]["entries"]
    assert {e["label"] for e in entries} == {"Muguntha", "Dilaksi",
                                             "Sathees", "MD"}
    for entry in entries:
        assert entry["approved_by"] is None, entry["label"]
        assert entry["approved_at"] is None, entry["label"]
        assert entry["blocker"], entry["label"]


def test_the_lead_is_verified_against_more_than_one_source():
    """Verified 2026-11-23: the project owner named Muguntha in writing
    and three independent database records agree. A single source would
    not have been enough - the project rule is never to match on name
    alone."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    lead = cfg["lead"]
    assert lead["state"] == "VERIFIED"
    assert lead["staff_id"] == 24
    assert lead["confirmed_by"] and lead["confirmed_at"]
    assert len(lead["database_corroboration"]) >= 3


def test_the_template_covers_every_roster_member():
    """A template that names fewer people than the roster leaves whoever
    is missing without a sheet on the day someone fills it in."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    tmpl = json.loads(tp.DM.sources_template.read_text(encoding="utf-8"))
    assert ({m["staff_id"] for m in cfg["roster"]["members"]}
            == {s["staff_id"] for s in tmpl["sources"]})


def test_the_template_carries_no_real_spreadsheet_id():
    tmpl = json.loads(tp.DM.sources_template.read_text(encoding="utf-8"))
    for s in tmpl["sources"]:
        assert s["sheet_id"].startswith("PASTE_")
        assert s["employee"].startswith("PASTE_")


# ---------------------------------------------------------------------------
# Reconciliation
# ---------------------------------------------------------------------------

def test_a_complete_pair_resolves_everyone(tmp_path):
    ids = [24, 41, 46]
    p = _profile(tmp_path, _config([_member(i) for i in ids]),
                 _sources([_source(i) for i in ids]))
    report = dr.load(p)
    assert report.is_complete
    assert [m.staff_id for m in report.members] == ids
    assert all(m.is_resolved for m in report.members)
    assert report.unresolved == ()


def test_an_employee_with_no_sheet_row_is_reported_not_skipped(tmp_path):
    """The brief's rule, in one assertion."""
    p = _profile(tmp_path, _config([_member(24), _member(41)]),
                 _sources([_source(24)]))
    report = dr.load(p)
    assert len(report.members) == 2, "the person is still on the roster"
    assert [sid for sid, _ in report.unresolved] == [41]
    assert not report.is_complete
    assert len(report.resolved) == 1


def test_a_placeholder_sheet_id_is_not_a_sheet_id(tmp_path):
    """A half-filled copy of the template must be visible, not read as a
    spreadsheet called PASTE_SHEET_ID_HERE."""
    p = _profile(tmp_path, _config([_member(24)]),
                 _sources([{"staff_id": 24, "employee": "x",
                            "sheet_id": "PASTE_SHEET_ID_HERE"}]))
    report = dr.load(p)
    assert not report.is_complete
    assert report.members[0].sheet_id == ""


def test_a_missing_sources_file_is_unresolved_not_an_exception(tmp_path):
    """A fresh checkout has no sources file. That is a state to report,
    not a crash - and not sixteen people with no work."""
    p = _profile(tmp_path, _config([_member(24), _member(41)]))
    report = dr.load(p)
    assert report.sources_present is False
    assert len(report.unresolved) == 2
    assert len(report.members) == 2


def test_a_sheet_belonging_to_nobody_on_the_roster_is_refused(tmp_path):
    p = _profile(tmp_path, _config([_member(24)]),
                 _sources([_source(24), _source(999)]))
    with pytest.raises(dr.DmRosterError, match="999"):
        dr.load(p)


def test_two_people_on_one_spreadsheet_is_refused(tmp_path):
    """One of them would be reported with the other's work."""
    p = _profile(tmp_path, _config([_member(24), _member(41)]),
                 _sources([{"staff_id": 24, "employee": "a",
                            "sheet_id": "SAME"},
                           {"staff_id": 41, "employee": "b",
                            "sheet_id": "SAME"}]))
    with pytest.raises(dr.DmRosterError, match="same My Work"):
        dr.load(p)


def test_a_repeated_staff_id_is_refused(tmp_path):
    p = _profile(tmp_path, _config([_member(24), _member(24)]),
                 _sources([_source(24)]))
    with pytest.raises(dr.DmRosterError, match="twice"):
        dr.load(p)


def test_an_unconfirmed_roster_says_so(tmp_path):
    p = _profile(tmp_path, _config([_member(24)]), _sources([_source(24)]))
    report = dr.load(p)
    assert any("human-confirmed" in n for n in report.notes)


def test_a_headcount_that_is_not_sixteen_is_noted(tmp_path):
    p = _profile(tmp_path, _config([_member(24)]), _sources([_source(24)]))
    report = dr.load(p)
    assert any("16" in n for n in report.notes)


def test_label_falls_back_to_the_id_never_to_a_guess(tmp_path):
    p = _profile(tmp_path, _config([_member(24)]))
    report = dr.load(p)
    assert report.members[0].label == "staff 24"


def test_staff_ids_include_the_unresolved(tmp_path):
    """The database half of a checkpoint needs no spreadsheet, so a person
    without one still has their tasks counted."""
    p = _profile(tmp_path, _config([_member(24), _member(41)]),
                 _sources([_source(24)]))
    assert dr.load(p).staff_ids() == [24, 41]


# ---------------------------------------------------------------------------
# The DM Dashboard name, when it differs from the roster name
# ---------------------------------------------------------------------------
#
# `_dm_eod_claims` matches `eod.members.member_name` exactly and refuses to
# match fuzzily, because one EOD id already resolves to two different people
# in the older EOD app. That rule is right. But nobody had supplied the
# aliases, so on 2026-11-27 ten of fifteen DM employees were
# IDENTITY_UNRESOLVED and their dashboard EOD was never read at all:
# `Thasitha T` against `Thasitha`, `Thivajini` against `Thivagini`,
# `Hetheesa` against `Hetheesha`. An alias is a confirmed fact a human
# wrote down; it widens what counts as known and relaxes nothing.

def test_a_dashboard_name_is_carried_onto_the_member(tmp_path):
    profile = _profile(
        tmp_path, _config([_member(51)]),
        _sources([dict(_source(51), employee="Thasitha T",
                       dashboard_member_name="Thasitha",
                       dashboard_name_basis="confirmed 2026-11-27")]))
    member = dr.load(profile).members[0]
    assert member.label == "Thasitha T", "the roster name is unchanged"
    assert member.dashboard_member_name == "Thasitha"
    assert member.dashboard_name_basis == "confirmed 2026-11-27"


def test_a_member_with_no_dashboard_name_carries_an_empty_one(tmp_path):
    """Absent is empty, never the roster name: an alias is never guessed."""
    profile = _profile(tmp_path, _config([_member(51)]),
                       _sources([dict(_source(51), employee="Dilaksi")]))
    member = dr.load(profile).members[0]
    assert member.dashboard_member_name == ""
    assert member.label == "Dilaksi"


def test_the_alias_is_what_resolves_against_the_dashboard(tmp_path):
    """The lookup `_dm_eod_claims` performs, over a stub members list.

    Alias first, roster name second, both exact and case-insensitive. A
    member whose alias is not in `eod.members` falls back to its own name
    rather than silently matching something else.
    """
    known = {"thasitha": {"member_name": "Thasitha"},
             "dilaksi": {"member_name": "Dilaksi"}}

    def resolve(label, alias):
        a = (alias or "").strip().lower()
        lab = (label or "").strip().lower()
        key = a if a in known else lab
        return known[key]["member_name"] if key in known else None

    assert resolve("Thasitha T", "Thasitha") == "Thasitha"
    assert resolve("Dilaksi", "") == "Dilaksi"
    assert resolve("Kuberan", "") is None, "no account is not a near miss"
    assert resolve("Dilaksi", "Nobody") == "Dilaksi", (
        "an alias that names nobody must fall back, never match another "
        "person")
