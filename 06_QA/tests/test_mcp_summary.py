"""MCP-snapshot summary and the HTML team report (no database)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from collector import mcp_summary as ms
from collector import rules, team_report
from collector.team_config import get_team, load_teams

ROOT = Path(__file__).resolve().parents[2]
REAL_SNAPSHOT = ROOT / "03_Data" / "mcp_snapshot_2026-11-09.json"


def _g(staff=1, note="", link=0, wd=0, rj=0, ap=0, closed=0, ct=0, mirror=0,
       asg=1, he=1, prog="", proof=0, n=1):
    """A 14-field group line (13 fields when the task is open, as the query)."""
    f = [staff, note, link, wd, rj, ap, closed, ct, mirror, asg, he, prog,
         proof, n]
    if not closed:
        del f[7]
    return "|".join(str(x) for x in f)


def _judge(**kw):
    return ms.judge_group(ms.parse_groups({"groups": [_g(**kw)]})[0])


# --- parsing ----------------------------------------------------------------

def test_open_task_line_has_closed_today_restored_as_zero():
    g = ms.parse_groups({"groups": [_g(closed=0)]})[0]
    assert g["closed"] == 0 and g["closed_today"] == 0 and len(g) == 14


def test_closed_task_line_keeps_its_closed_today_value():
    g = ms.parse_groups({"groups": [_g(closed=1, ct=1)]})[0]
    assert g["closed_today"] == 1


def test_a_13_field_line_that_is_not_open_is_refused():
    bad = "1||0|0|0|0|1|0|1|1||0|1"   # 13 fields, but closed=1
    with pytest.raises(ValueError):
        ms.parse_groups({"groups": [bad]})


def test_malformed_line_is_refused_not_guessed():
    with pytest.raises(ValueError):
        ms.parse_groups({"groups": ["1|only|three"]})


# --- the real rules engine decides ------------------------------------------

def test_quality_hold_is_system_closed():
    j = _judge(note="QUALITY_HOLD (MD-067): Q13", closed=1, ct=1, he=0)
    assert j["validation"] == rules.V_SYSTEM_CLOSED and not j["verified"]


def test_a_system_hold_overrides_a_done_claim():
    j = _judge(note="QUALITY_HOLD (MD-067): x", closed=1, ct=1, prog="DONE",
               proof=1)
    assert j["validation"] == rules.V_SYSTEM_CLOSED


def test_withdrawn_flag_is_read_even_when_the_text_was_truncated():
    j = _judge(note="Task closed because the", wd=1, closed=1, ct=1)
    assert j["closure"] == rules.CLOSURE_WITHDRAWN


def test_lead_rejection_flag_is_system_closed():
    j = _judge(note="Reviewed", rj=1, closed=1, ct=1)
    assert j["validation"] == rules.V_SYSTEM_CLOSED


def test_done_with_proof_is_unchecked_never_verified():
    j = _judge(prog="DONE", proof=1)
    assert j["validation"] == rules.V_COMPLETED_PROOF_UNVERIFIED
    assert not j["verified"]


def test_done_without_proof_is_no_evidence():
    assert _judge(prog="Done")["validation"] == rules.V_COMPLETED_NO_EVIDENCE


def test_no_own_event_means_not_verified_not_zero():
    assert _judge(he=0)["validation"] == rules.V_NOT_VERIFIED


def test_staff_close_with_link_and_no_claim_is_unchecked():
    j = _judge(note="https://example.test/p", link=1, closed=1, ct=1)
    assert j["validation"] == rules.V_COMPLETED_PROOF_UNVERIFIED


# --- per-person counts ------------------------------------------------------

def _staff(*lines):
    return ms.summarise_staff(ms.parse_groups({"groups": list(lines)}))


def test_lead_mirror_tasks_are_counted_apart_and_not_as_work():
    s = _staff(_g(n=3, mirror=1), _g(n=2))
    assert s["counts"]["lead_mirror_tasks"] == 3
    assert s["counts"]["tasks_in_scope"] == 2


def test_carried_forward_means_created_before_today_and_still_open():
    s = _staff(_g(asg=0, n=4), _g(asg=1, n=5),
               _g(asg=0, closed=1, ct=1, note="QUALITY_HOLD x", n=7))
    c = s["counts"]
    assert c["carried_forward_open"] == 4 and c["assigned_today"] == 5
    assert c["closed_today"] == 7


def test_breakdown_always_sums_to_tasks_in_scope():
    s = _staff(_g(n=3), _g(prog="DONE", n=2), _g(closed=1, ct=1,
                                                  note="SUPERSEDED: x", n=4))
    assert sum(s["validation_breakdown"].values()) == s["counts"][
        "tasks_in_scope"]


# --- the team summary -------------------------------------------------------

def _snap(bridge):
    return {"bridge": bridge, "groups": [_g(staff=10, n=2)]}


def test_unmapped_member_is_listed_and_flagged_not_dropped_or_zeroed():
    team = get_team(20)
    uid = team.members[0].staff_user_id
    out = ms.summarise_team(_snap([{"uid": uid, "staff_id": 10,
                                    "staff_name": "x", "match_basis": "N",
                                    "confirmed": False, "event_rows": 1}]),
                            team, ms.parse_groups(_snap([])))
    assert len(out["employees"]) == len(team.members)
    unmapped = [e for e in out["employees"] if e["mapping"] == "UNMAPPED"]
    assert len(unmapped) == len(team.members) - 1
    assert all(e["counts"] is None for e in unmapped)
    assert out["mapped"] == 1


@pytest.mark.skipif(not REAL_SNAPSHOT.exists(), reason="local snapshot absent")
def test_real_snapshot_reconciles_and_covers_every_team():
    snap = ms.load_snapshot(REAL_SNAPSHOT)
    groups = ms.parse_groups(snap)
    assert sum(g["n"] for g in groups) == 2197
    res = ms.summarise_all(snap, load_teams())
    assert [r["team_id"] for r in res] == sorted(load_teams())
    assert sum(len(r["employees"]) for r in res) == 23
    for r in res:
        assert sum(r["validation_breakdown"].values()) == r["totals"].get(
            "tasks_in_scope", 0)
        assert r["totals"].get("verified_completed", 0) == 0


# --- the HTML page ----------------------------------------------------------

def _page():
    snap = {"meta": {"work_date": "2026-11-09",
                     "captured_at_sl": "2026-11-09T11:55:00+05:30",
                     "limits": ["a </script> trap"]},
            "bridge": [], "groups": []}
    teams = load_teams()
    return team_report.build_html(ms.summarise_all(snap, teams), snap,
                                  next(iter(teams)))


def test_page_embeds_every_team_for_the_selector():
    html = _page()
    data = json.loads(re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html,
        re.S).group(1).replace("<\\/", "</"))
    assert [t["team_id"] for t in data["teams"]] == sorted(load_teams())


def test_embedded_data_cannot_close_the_script_tag():
    html = _page()
    body = re.search(r'<script id="data" type="application/json">(.*?)'
                     r'</script>', html, re.S).group(1)
    assert "</script>" not in body


def test_page_has_no_network_calls_or_credentials():
    html = _page().lower()
    for bad in ("fetch(", "xmlhttprequest", "http://", "https://", "password"):
        assert bad not in html


# --- anonymised page --------------------------------------------------------

def _all_names():
    teams = load_teams()
    names = {m.name for t in teams.values() for m in t.members}
    names |= {t.name for t in teams.values()}
    return names


def _anon_html(snap):
    teams = load_teams()
    return team_report.build_html(ms.summarise_all(snap, teams), snap,
                                  next(iter(teams)), anonymised=True)


def test_anonymised_page_contains_no_name_from_the_config():
    snap = {"meta": {"work_date": "2026-11-09",
                     "captured_at_sl": "2026-11-09T11:55:00+05:30",
                     "limits": []}, "bridge": [], "groups": []}
    html = _anon_html(snap).lower()
    leaked = [n for n in _all_names() if n.lower() in html]
    assert leaked == []


@pytest.mark.skipif(not REAL_SNAPSHOT.exists(), reason="local snapshot absent")
def test_anonymised_real_page_hides_names_and_staff_ids_but_keeps_figures():
    snap = ms.load_snapshot(REAL_SNAPSHOT)
    html = _anon_html(snap)
    low = html.lower()
    assert [n for n in _all_names() if n.lower() in low] == []
    data = json.loads(re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html,
        re.S).group(1).replace("<\\/", "</"))
    assert all(e["staff_id"] is None and e["staff_user_id"] is None
               for t in data["teams"] for e in t["employees"])
    named = ms.summarise_all(snap, load_teams())
    assert [t["totals"] for t in data["teams"]] == [t["totals"] for t in named]
    assert [t["team_name"] for t in data["teams"]] == [
        f"Team {t['team_id']}" for t in named]
