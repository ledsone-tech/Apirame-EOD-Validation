"""Google Sheets publisher (no network: a fake client stands in for Google)."""

from __future__ import annotations

import importlib.util
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from collector import mcp_summary as ms
from collector import sheet_rows
from collector.team_config import load_teams

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "publish_to_sheets", ROOT / "automation" / "publish_to_sheets.py")
pub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pub)

REAL_SNAPSHOT = ROOT / "03_Data" / "mcp_snapshot_2026-11-09.json"
NOW_FRESH = datetime(2026, 11, 9, 12, 30, tzinfo=pub.SL)
NOW_STALE = datetime(2026, 11, 12, 9, 30, tzinfo=pub.SL)
FORBIDDEN = re.compile(r"\b(pass|passed|score|scores|grade|rank)\b", re.I)

_COUNTS = dict(tasks_in_scope=10, claimed_completed=0, proof_unverified=0,
               evidence_missing=0, ambiguous=0, blocked=0,
               system_closed_excluded=4)


def _emp(readable=True, mapping="DERIVED_NOT_CONFIRMED", **counts):
    return {"name": "Person", "is_lead": False, "mapping": mapping,
            "claim_channel_readable": readable,
            "counts": None if mapping == "UNMAPPED" else {**_COUNTS, **counts}}


def _snapshot(captured="2026-11-09T11:55:00+05:30"):
    """Team 18's lead (uid 109) has 2 open tasks claimed DONE with no proof."""
    return {"meta": {"work_date": "2026-11-09", "captured_at_sl": captured,
                     "limits": []},
            "bridge": [{"uid": 109, "staff_id": 136, "confirmed": False,
                        "match_basis": "x", "event_rows": 3}],
            "groups": ["136|DONE ALREADY|0|0|0|0|0|0|0|1|1|DONE|0|2"]}


class FakeClient:
    def __init__(self, banner=None):
        self.banner, self.calls = banner, []

    def read_banner(self, sid):
        self.calls.append(("read", sid))
        return self.banner

    def write_team(self, sid, layout):
        self.calls.append(("team", sid, layout))

    def write_failure(self, sid, text):
        self.calls.append(("fail", sid, text))

    def writes(self, kind):
        return [c for c in self.calls if c[0] == kind]


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A snapshot, a sheets config for team 18 and a fake credential file."""
    snap = tmp_path / "mcp_snapshot_2026-11-09.json"
    snap.write_text(json.dumps(_snapshot()), encoding="utf-8")
    cfg = tmp_path / "sheets.json"
    cfg.write_text(json.dumps({"teams": {"18": {"spreadsheet_id": "sheet18"}}}),
                   encoding="utf-8")
    cred = tmp_path / "key.json"
    cred.write_text("{}", encoding="utf-8")
    monkeypatch.setenv(pub.CRED_ENV, str(cred))
    return {"snap": snap, "cfg": cfg, "tmp": tmp_path}


def _run(env, argv, **kw):
    kw.setdefault("now", NOW_FRESH)
    return pub.run(argv + ["--snapshot", str(env["snap"]),
                           "--config", str(env["cfg"])],
                   out_dir=env["tmp"], **kw)


# --- labels and wording ------------------------------------------------------

def test_labels_are_plain_language():
    assert pub.LABELS == {
        "NOT VERIFIED": "We couldn't check this",
        "REVIEW": "Needs a look",
        "NOTHING TO REVIEW": "No issues found",
        "COMPLETED_PROOF_UNVERIFIED": "Link provided, not yet checked",
        "SYSTEM_CLOSED": "Closed automatically, not credited",
        "UNMAPPED": "Not linked to a staff record"}


def test_status_comes_from_the_engine_and_is_shown_as_a_label():
    assert pub.person_row(_emp(evidence_missing=3))["status"] == "Needs a look"
    assert pub.person_row(_emp(readable=False))["status"] == \
        "We couldn't check this"
    assert pub.person_row(_emp())["status"] == "No issues found"


def test_unmapped_person_says_not_zero_and_how_to_fix():
    r = pub.person_row(_emp(mapping="UNMAPPED"))
    assert r["status"] == "We couldn't check this"
    assert "Not linked to a staff record" in r["reason"]
    assert "not the same as no work" in r["reason"]
    assert "link this person" in r["next"]
    assert r["tasks"] == ""            # missing data is blank, never zero


def test_review_reason_and_next_step_are_actionable():
    r = pub.person_row(_emp(evidence_missing=3, proof_unverified=1, blocked=2))
    assert "3 tasks marked DONE with no proof link" in r["reason"]
    assert "Link provided, not yet checked: 1 task" in r["reason"]
    assert "2 tasks reported blocked" in r["reason"]
    assert "Closed automatically, not credited: 4 of 10 tasks." in r["reason"]
    assert "add proof links in column K" in r["next"]


def test_unreadable_status_wording_is_singular_aware():
    r = pub.person_row(_emp(ambiguous=1))
    assert "1 status entry in column A couldn't be read" in r["reason"]


# --- layout ------------------------------------------------------------------

def test_layout_banner_note_summary_header_and_attention_order():
    snap = _snapshot()
    teams = {18: load_teams()[18]}
    layout = pub.build_layout(ms.summarise_all(snap, teams)[0], snap["meta"])
    v = layout["values"]
    assert v[0][0] == "Data as of 2026-11-09 11:55 (Asia/Colombo)"
    assert v[1][0] == pub.NOTE and "does not mean the person did nothing" in v[1][0]
    assert v[2][:3] == ["Needs a look: 1", "We couldn't check this: 4",
                        "No issues found: 0"]
    assert v[3] == pub.HEADER
    statuses = [row[1] for row in v[4:]]
    assert statuses[0] == "Needs a look"               # attention first
    assert statuses[1:] == ["We couldn't check this"] * 4


def test_no_pass_or_score_wording_anywhere():
    snap = _snapshot()
    for team in load_teams().values():
        layout = pub.build_layout(
            ms.summarise_all(snap, {team.team_id: team})[0], snap["meta"])
        text = " ".join(str(c) for row in layout["values"] for c in row)
        text += pub.render_preview(layout)
        assert not FORBIDDEN.search(text), FORBIDDEN.search(text).group(0)


@pytest.mark.skipif(not REAL_SNAPSHOT.exists(), reason="local snapshot absent")
def test_counts_match_sheet_rows_for_the_real_snapshot():
    snap = ms.load_snapshot(REAL_SNAPSHOT)
    for s in ms.summarise_all(snap, load_teams()):
        layout = pub.build_layout(s, snap["meta"])
        expected = Counter(sheet_rows.person_verdict(e)[0]
                           for e in s["employees"])
        assert layout["counts"] == {k: expected.get(k, 0)
                                    for k in pub.STATUS_ORDER}
        assert len(layout["rows"]) == len(s["employees"])


def test_sheet_requests_freeze_header_and_status_rules():
    reqs = pub.sheet_requests(7, existing_rules=2)
    assert sum("deleteConditionalFormatRule" in r for r in reqs) == 2
    adds = [r["addConditionalFormatRule"]["rule"] for r in reqs
            if "addConditionalFormatRule" in r]
    assert [a["booleanRule"]["condition"]["values"][0]["userEnteredValue"]
            for a in adds] == ["Needs a look", "We couldn't check this",
                               "No issues found"]
    assert all(a["ranges"][0]["sheetId"] == 7 for a in adds)
    freeze = next(r for r in reqs if "updateSheetProperties" in r)
    assert freeze["updateSheetProperties"]["properties"]["gridProperties"][
        "frozenRowCount"] == 4


# --- failure banner ----------------------------------------------------------

def test_previous_data_time_reads_both_banner_forms():
    ok = "Data as of 2026-11-09 11:55 (Asia/Colombo)"
    bad = pub.failure_banner(NOW_STALE, "Reason here.", "2026-11-09 11:55")
    assert pub.previous_data_time(ok) == "2026-11-09 11:55"
    assert pub.previous_data_time(bad) == "2026-11-09 11:55"
    assert pub.previous_data_time(None) is None
    assert "No earlier data" in pub.failure_banner(NOW_STALE, "R.", None)


def test_stale_data_writes_only_a_banner_and_keeps_the_time(env):
    client = FakeClient(banner="Data as of 2026-11-09 11:55 (Asia/Colombo)")
    code = _run(env, ["--team", "18", "--live"], now=NOW_STALE,
                client_factory=lambda *a: client)
    assert code == 1
    assert client.writes("team") == []                 # data rows untouched
    (_, sid, text), = client.writes("fail")
    assert sid == "sheet18"
    assert text.startswith("Update failed at 2026-11-12 09:30:")
    assert "out of date" in text
    assert text.endswith("Showing data from 2026-11-09 11:55.")


def test_engine_failure_writes_banner_and_no_data(env):
    client = FakeClient()
    code = _run(env, ["--team", "18", "--live", "--run-engine"],
                client_factory=lambda *a: client,
                engine_runner=lambda args: "The task database could not be reached.")
    assert code == 1 and client.writes("team") == []
    assert "task database could not be reached" in client.writes("fail")[0][2]


def test_missing_data_file_is_a_failure_not_a_crash(env):
    env["snap"].unlink()
    client = FakeClient()
    assert _run(env, ["--team", "18", "--live"],
                client_factory=lambda *a: client) == 1
    assert "No data file" in client.writes("fail")[0][2]


def test_explain_engine_failure_is_plain_and_leaks_nothing():
    stale = "ABORTED: PH Dashboard slice is 5 days old, older than the 3-day limit"
    assert "more than 3 days old" in pub.explain_engine_failure(stale)
    assert "credentials" in pub.explain_engine_failure(
        "credential file not found: C:\\Users\\X\\omc.py")
    assert "ask the system owner" in pub.explain_engine_failure(
        "Traceback ... Utharsika ...").lower()
    assert "Utharsika" not in pub.explain_engine_failure("Utharsika blew up")


# --- dry run and live --------------------------------------------------------

def test_dry_run_is_the_default_and_never_builds_a_google_client(env, monkeypatch):
    monkeypatch.delenv(pub.CRED_ENV)

    def forbidden(*a):
        raise AssertionError("a Google client must not be built in a dry run")

    assert _run(env, ["--team", "18"], client_factory=forbidden) == 0
    assert _run(env, ["--team", "18", "--dry-run"], client_factory=forbidden) == 0
    out = env["tmp"] / "sheets_preview_t18_2026-11-09.html"
    html = out.read_text(encoding="utf-8")
    assert "Needs a look" in html and "Data as of 2026-11-09 11:55" in html


def test_dry_run_failure_prints_and_touches_nothing(env, capsys):
    def forbidden(*a):
        raise AssertionError("no client in a dry run")

    assert _run(env, ["--team", "18"], now=NOW_STALE,
                client_factory=forbidden) == 1
    assert "would show banner" in capsys.readouterr().out
    assert not list(env["tmp"].glob("sheets_preview_*"))


def test_live_publishes_each_team_to_its_own_spreadsheet(env):
    client = FakeClient()
    assert _run(env, ["--team", "18", "--live"],
                client_factory=lambda *a: client) == 0
    (_, sid, layout), = client.writes("team")
    assert sid == "sheet18" and layout["team_id"] == 18
    assert client.writes("fail") == []


def test_team_without_a_spreadsheet_is_skipped_and_reported(env):
    client = FakeClient()
    env["cfg"].write_text(json.dumps(
        {"teams": {"18": {"spreadsheet_id": "PASTE_ID_HERE"}}}),
        encoding="utf-8")
    assert _run(env, ["--team", "18", "--live"],
                client_factory=lambda *a: client) == 1
    assert client.calls == []


def test_logs_name_teams_by_id_never_people(env, capsys):
    _run(env, ["--team", "18"])
    out = capsys.readouterr().out
    for member in load_teams()[18].members:
        assert member.name not in out


def test_setup_errors_return_2(env, monkeypatch):
    assert pub.run(["--team", "18", "--all-teams"]) == 2
    assert pub.run(["--live", "--dry-run"]) == 2
    monkeypatch.delenv(pub.CRED_ENV)
    assert _run(env, ["--team", "18", "--live"]) == 2
