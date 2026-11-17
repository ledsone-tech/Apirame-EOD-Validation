"""The collector runs for any configured team, using a fake database.

No real database is contacted: `sources.order_management_copy` and
`sources.ledsone` are replaced by an in-memory stand-in that answers each
query by table name.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from collector import extract, sources
from collector.team_config import get_team, load_teams

TEAM_IDS = sorted(load_teams())
WORK_DATE = date(2026, 11, 5)


class FakeSource:
    """Answers collector queries from a staff_user_id -> staff_id mapping."""

    def __init__(self, source_id, staff_id_of=None, subteam_rows=None):
        self.source_id = source_id
        self.name = f"fake {source_id}"
        self.status = "CONNECTED"
        self.blocker = None
        self.queries = []
        self._staff_id_of = staff_id_of or (lambda uid: 1000 + uid)
        self._subteam_rows = subteam_rows or []

    def connect(self, timeout=30):
        return True

    def close(self):
        pass

    def provenance(self):
        return {"source_id": self.source_id, "name": self.name,
                "status": self.status, "blocker": None, "queries_run": 0}

    def query(self, sql, params=None):
        self.queries.append((sql, params))
        if "ph_holder_staff_map" in sql:
            return [{"ph_employee_id": uid, "ph_employee_name": f"n{uid}",
                     "ph_staff_user_id": uid,
                     "staff_id": self._staff_id_of(uid),
                     "staff_name": f"s{uid}", "phase_id": 1,
                     "match_basis": "DIRECT", "confirmed_by": None,
                     "confirmed_at": None}
                    for uid in params["staff_user_ids"]]
        if "sub_team_member" in sql:
            return self._subteam_rows
        return []

    def scalar(self, sql, params=None):
        self.queries.append((sql, params))
        return 0


def _patch(monkeypatch, omc, led=None):
    monkeypatch.setattr(sources, "order_management_copy", lambda: omc)
    monkeypatch.setattr(sources, "ledsone",
                        lambda: led or FakeSource("SRC-L"))


@pytest.mark.parametrize("team_id", TEAM_IDS)
def test_roster_matches_the_selected_team(monkeypatch, team_id):
    team = get_team(team_id)
    omc = FakeSource("SRC-B")
    _patch(monkeypatch, omc)

    ds = extract.collect(WORK_DATE, team)

    assert [e["name"] for e in ds["roster"]] == [m.name for m in team.members]
    assert sum(1 for e in ds["roster"] if e["is_lead"]) == 1
    assert ds["meta"]["team"] == team.name
    assert ds["meta"]["team_id"] == team_id
    assert ds["team_summary"]["ph_team_id"] == team_id
    ident_calls = [p for s, p in omc.queries if "ph_holder_staff_map" in s]
    assert ident_calls[0]["staff_user_ids"] == team.staff_user_ids


@pytest.mark.parametrize("team_id", TEAM_IDS)
def test_audit_scope_follows_the_team_lead_not_a_fixed_staff(monkeypatch, team_id):
    team = get_team(team_id)
    omc = FakeSource("SRC-B")
    _patch(monkeypatch, omc)

    extract.collect(WORK_DATE, team)

    lead_staff_id = 1000 + team.lead.staff_user_id
    scopes = [p["scopes"] for s, p in omc.queries if "eod_bot_audit_result" in s]
    assert scopes == [[f"LIST:{lead_staff_id}", f"SUBTEAM:{lead_staff_id}"]]


def test_team_without_slice_capture_is_not_verified_never_zero(monkeypatch):
    team = get_team(19)
    _patch(monkeypatch, FakeSource("SRC-B"))

    ds = extract.collect(WORK_DATE, team)

    assert ds["coverage"]["listing_optimisation"] == "NOT_VERIFIED"
    for e in ds["roster"]:
        la = e["listing_activity"]
        assert la["verification"] == "NOT_VERIFIED"
        assert la["content_changes_detected"] is None
    assert ds["listing_change_slice"]["aggregates"] == []
    assert ds["listing_evidence_samples"]["rows"] == []


def test_team_with_slice_capture_keeps_only_its_own_rows(monkeypatch):
    team = get_team(18)
    _patch(monkeypatch, FakeSource("SRC-B"))

    ds = extract.collect(WORK_DATE, team)

    uids = set(team.staff_user_ids)
    assert ds["coverage"]["listing_optimisation"] == "PARTIAL"
    assert ds["listing_change_slice"]["aggregates"]
    assert all(a["staff_user_id"] in uids
               for a in ds["listing_change_slice"]["aggregates"])
    assert all(e["listing_activity"]["verification"] == "PARTIAL"
               for e in ds["roster"])


def test_sub_team_not_configured_is_reported_not_queried(monkeypatch):
    omc = FakeSource("SRC-B")
    _patch(monkeypatch, omc)

    ds = extract.collect(WORK_DATE, get_team(20))

    assert not [s for s, _ in omc.queries if "sub_team_member" in s]
    assert {e["team_membership"] for e in ds["roster"]} == {
        "SUB_TEAM_NOT_CONFIGURED"}


def test_configured_sub_team_name_comes_from_the_team(monkeypatch):
    omc = FakeSource("SRC-B")
    _patch(monkeypatch, omc)

    extract.collect(WORK_DATE, get_team(18))

    names = [p["team_name"] for s, p in omc.queries if "sub_team_member" in s]
    assert names == [get_team(18).sub_team]


def test_handover_ids_are_checked_only_when_the_team_has_them(monkeypatch):
    team18 = get_team(18)
    mapping = {94: 122, 74: 85, 230: 325, 109: 136, 254: 356}
    _patch(monkeypatch, FakeSource("SRC-B", staff_id_of=mapping.__getitem__))
    ds18 = extract.collect(WORK_DATE, team18)
    assert all(e["handover_id_agrees"] is True for e in ds18["roster"])

    _patch(monkeypatch, FakeSource("SRC-B"))
    ds19 = extract.collect(WORK_DATE, get_team(19))
    assert all(e["handover_id_agrees"] is None for e in ds19["roster"])


def test_extract_has_no_team_or_staff_literals():
    src = (Path(extract.__file__)).read_text(encoding="utf-8")
    code = "\n".join(re.sub(r"#.*", "", ln) for ln in src.splitlines())
    assert "Utharsika" not in code
    assert "PH_TEAM_ID" not in code and "HANDOVER_ROSTER" not in code
    assert not re.search(r"\b(136|18)\b", code)
