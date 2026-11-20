"""Tests for the no-Claude scheduled run: capture_snapshot.py and run_scheduled.py.

The database and Google are faked. Nothing here touches the network or the real
03_Data folder.
"""
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import capture_snapshot as cap          # noqa: E402
import run_scheduled as rs              # noqa: E402
from collector import mcp_summary, sources, team_config   # noqa: E402

SL = cap.SL
GOOD_ID = "1FwZ0HVHEHzc_1EaswhQrUcK1oLdESbj8qdwmYiI27N0"
BRIDGE = [{"uid": 109, "staff_id": 136, "staff_name": "Someone", "match_basis": "NAME_EXACT",
           "confirmed": False, "event_rows": 3}]
GROUPS = ["136|DONE ALREADY|0|0|0|0|0|0|0|1|1|DONE|0|2",   # 14 fields
          "136||0|0|0|0|0|0|0|1||0|3"]                       # 13 fields (open)


class FakeSource:
    def __init__(self, bridge=BRIDGE, groups=GROUPS, total=5, links=None,
                 connects=True, blocker=None, fail_query=False):
        self.bridge, self.groups, self.total = bridge, groups, total
        self.links = links if links is not None else [{"uid": 109, "sheet_id": GOOD_ID}]
        self._connects, self.blocker, self.fail_query = connects, blocker, fail_query
        self.closed = False

    def connect(self, timeout=30):
        return self._connects

    def query(self, sql, params=None):
        sources.assert_read_only(sql)            # the real read-only guard must accept it
        if self.fail_query:
            raise RuntimeError("boom host=10.1.2.3")
        if "ph_sheet_link" in sql:
            return self.links
        if "concat_ws" in sql:
            return [{"g": g} for g in self.groups]
        return self.bridge

    def scalar(self, sql, params=None):
        sources.assert_read_only(sql)
        return self.total

    def close(self):
        self.closed = True


@pytest.fixture
def root(tmp_path):
    (tmp_path / "03_Data").mkdir()
    return tmp_path


def _now(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=SL)


# --- work date ---------------------------------------------------------------

def test_previous_workday_skips_weekends():
    assert cap.previous_workday(date(2026, 11, 16)) == date(2026, 11, 13)   # Mon -> Fri
    assert cap.previous_workday(date(2026, 11, 17)) == date(2026, 11, 16)   # Tue -> Mon
    assert cap.previous_workday(date(2026, 11, 14)) == date(2026, 11, 13)   # Sat -> Fri
    assert cap.previous_workday(date(2026, 11, 15)) == date(2026, 11, 13)   # Sun -> Fri


def test_auto_work_date_morning_is_yesterday_afternoon_is_today():
    assert cap.auto_work_date(_now(2026, 11, 16, 9, 30)) == date(2026, 11, 13)
    assert cap.auto_work_date(_now(2026, 11, 17, 9, 30)) == date(2026, 11, 16)
    assert cap.auto_work_date(_now(2026, 11, 16, 15, 30)) == date(2026, 11, 16)


# --- the queries -------------------------------------------------------------

def _squash(t):
    return re.sub(r"\s+", " ", t).strip()


def test_queries_match_the_documented_sql_file():
    text = (ROOT / "04_Build" / "collector" / "mcp_snapshot_queries.sql").read_text(
        encoding="utf-8")
    body = _squash("\n".join(l for l in text.splitlines()
                             if not l.lstrip().startswith("--")))
    for name in ("BRIDGE_SQL", "GROUPS_SQL", "COUNT_SQL", "LINKS_SQL"):
        assert _squash(getattr(cap, name)) in body, f"{name} drifted from the .sql file"


def test_filled_queries_are_read_only_and_fully_substituted():
    for sql in (cap.BRIDGE_SQL, cap.GROUPS_SQL, cap.COUNT_SQL, cap.LINKS_SQL):
        filled = cap.fill(sql, [3, 1, 2], "2026-11-10")
        assert "<STAFF_USER_IDS>" not in filled and "<WORK_DATE>" not in filled
        assert "{1,2,3}" in filled
        sources.assert_read_only(filled)


def test_fill_refuses_bad_values():
    with pytest.raises(cap.CaptureError):
        cap.fill(cap.BRIDGE_SQL, [1], "2026-11-10'; DROP TABLE x;--")
    with pytest.raises(cap.CaptureError):
        cap.fill(cap.BRIDGE_SQL, ["1) OR (1=1"], "2026-11-10")
    with pytest.raises(cap.CaptureError):
        cap.fill(cap.BRIDGE_SQL, [], "2026-11-10")


# --- capture -----------------------------------------------------------------

def test_capture_saves_a_snapshot_the_summary_can_read(root):
    src = FakeSource()
    out = cap.capture("2026-11-10", root, source=src, now=_now(2026, 11, 10, 15, 34),
                      uids=[109])
    assert out == root / "03_Data" / "mcp_snapshot_2026-11-10.json" and src.closed
    snap = mcp_summary.load_snapshot(out)
    assert snap["meta"]["work_date"] == "2026-11-10"
    assert snap["meta"]["captured_at_sl"].startswith("2026-11-10T15:34")
    assert any("closing picture" in l for l in snap["meta"]["limits"])
    assert sum(g["n"] for g in mcp_summary.parse_groups(snap)) == 5
    assert not list((root / "03_Data").glob("*.tmp"))
    assert cap.capture.last["links"] == 1
    links = json.loads((root / "03_Data" / "mywork_links.json").read_text(encoding="utf-8"))
    assert links["links"] == {"109": GOOD_ID}


def test_capture_before_the_deadline_and_for_an_earlier_day_say_so(root):
    out = cap.capture("2026-11-10", root, source=FakeSource(),
                      now=_now(2026, 11, 10, 14, 52), uids=[109])
    assert any("before the 15:00" in l for l in mcp_summary.load_snapshot(out)["meta"]["limits"])
    out = cap.capture("2026-11-09", root, source=FakeSource(),
                      now=_now(2026, 11, 10, 9, 30), uids=[109])
    assert any("earlier work date" in l for l in mcp_summary.load_snapshot(out)["meta"]["limits"])


def test_count_mismatch_saves_nothing_and_keeps_the_previous_file(root):
    keep = root / "03_Data" / "mcp_snapshot_2026-11-10.json"
    keep.write_text("previous good capture", encoding="utf-8")
    with pytest.raises(cap.CaptureError, match="do not add up"):
        cap.capture("2026-11-10", root, source=FakeSource(total=99), uids=[109])
    assert keep.read_text(encoding="utf-8") == "previous good capture"
    assert not list((root / "03_Data").glob("*.tmp"))


def test_empty_results_are_refused(root):
    with pytest.raises(cap.CaptureError, match="no people"):
        cap.capture("2026-11-10", root, source=FakeSource(bridge=[]), uids=[109])
    with pytest.raises(cap.CaptureError, match="no tasks"):
        cap.capture("2026-11-10", root, source=FakeSource(groups=[], total=0), uids=[109])
    assert not list((root / "03_Data").iterdir())


def test_connection_failures_give_plain_reasons_without_secrets(root):
    with pytest.raises(cap.CaptureError) as e:
        cap.capture("2026-11-10", root, uids=[109], source=FakeSource(
            connects=False, blocker="RuntimeError: credential file not found: C:\\Users\\x\\.eod"))
    assert str(e.value) == "Database credentials are not set up on this machine."
    with pytest.raises(cap.CaptureError) as e:
        cap.capture("2026-11-10", root, uids=[109], source=FakeSource(
            connects=False, blocker="OperationalError: could not connect host=10.1.2.3"))
    assert str(e.value) == "The task database could not be reached."
    assert "10.1" not in str(e.value)


def test_a_failing_query_is_a_plain_failure(root):
    with pytest.raises(cap.CaptureError) as e:
        cap.capture("2026-11-10", root, uids=[109], source=FakeSource(fail_query=True))
    assert "10.1.2.3" not in str(e.value) and "nothing was saved" in str(e.value)


def test_a_permission_denied_query_has_its_own_plain_reason(root):
    class Denied(FakeSource):
        def query(self, sql, params=None):
            raise RuntimeError("permission denied for table person_board_post host=10.1.2.3")
    with pytest.raises(cap.CaptureError) as e:
        cap.capture("2026-11-10", root, uids=[109], source=Denied())
    assert "not allowed to read" in str(e.value) and "10.1.2.3" not in str(e.value)
    assert not list((root / "03_Data").iterdir())


def _earlier_snapshot(root, day, uids):
    (root / "03_Data" / f"mcp_snapshot_{day}.json").write_text(
        json.dumps({"bridge": [{"uid": u} for u in uids]}), encoding="utf-8")


def test_fewer_mapped_people_than_the_previous_capture_saves_nothing(root):
    _earlier_snapshot(root, "2026-11-09", [109, 110])
    with pytest.raises(cap.CaptureError, match="1 people .* missing now"):
        cap.capture("2026-11-10", root, source=FakeSource(), uids=[109, 110])
    assert not (root / "03_Data" / "mcp_snapshot_2026-11-10.json").exists()


def test_people_removed_from_the_config_are_not_counted_as_lost(root):
    _earlier_snapshot(root, "2026-11-09", [109, 110])
    cap.capture("2026-11-10", root, source=FakeSource(), uids=[109])      # 110 no longer configured
    assert (root / "03_Data" / "mcp_snapshot_2026-11-10.json").exists()


def test_the_people_check_ignores_same_day_later_and_unreadable_files(root):
    _earlier_snapshot(root, "2026-11-10", [109, 110])                      # same day: being replaced
    _earlier_snapshot(root, "2026-11-12", [109, 110])                      # later: not "previous"
    (root / "03_Data" / "mcp_snapshot_2026-11-08.json").write_text("not json", encoding="utf-8")
    cap.capture("2026-11-10", root, source=FakeSource(), uids=[109, 110])


def test_an_empty_links_result_never_wipes_the_links_file(root):
    p = root / "03_Data" / "mywork_links.json"
    p.write_text('{"links": {"1": "keep"}}', encoding="utf-8")
    cap.capture("2026-11-10", root, source=FakeSource(links=[]), uids=[109])
    assert p.read_text(encoding="utf-8") == '{"links": {"1": "keep"}}'


def test_implausible_sheet_ids_are_not_saved(root):
    cap.capture("2026-11-10", root, uids=[109],
                source=FakeSource(links=[{"uid": 109, "sheet_id": 'x"),EVIL("'}]))
    assert not (root / "03_Data" / "mywork_links.json").exists()


# --- the scheduled run -------------------------------------------------------

class FakeClient:
    def __init__(self):
        self.calls = []

    def read_banner(self, sid):
        return None

    def write_team(self, sid, layout):
        self.calls.append(("team", sid, layout))

    def write_failure(self, sid, text):
        self.calls.append(("fail", sid, text))


@pytest.fixture
def scheduled(tmp_path, monkeypatch):
    """A temp project folder, a sheets config for every team and a fake key file."""
    (tmp_path / "03_Data").mkdir()
    teams = team_config.load_teams()
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "sheets.json").write_text(json.dumps(
        {"teams": {str(t): {"spreadsheet_id": f"sheet{t}"} for t in teams}}),
        encoding="utf-8")
    key = tmp_path / "key.json"
    key.write_text("{}", encoding="utf-8")
    monkeypatch.setenv(rs.pub.CRED_ENV, str(key))
    monkeypatch.setattr(rs.pub, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(rs, "ROOT", tmp_path)
    return {"tmp": tmp_path, "log": tmp_path / "run.log", "client": FakeClient()}


def _fake_capture(tmp, calls):
    def capture(work_date, now=None):
        calls.append(work_date)
        (tmp / "03_Data" / f"mcp_snapshot_{work_date}.json").write_text(json.dumps({
            "meta": {"work_date": work_date, "captured_at_sl": now.isoformat(), "limits": []},
            "bridge": [{"uid": 109, "staff_id": 136, "staff_name": "x",
                        "match_basis": "NAME_EXACT", "confirmed": False, "event_rows": 1}],
            "groups": GROUPS}), encoding="utf-8")
    return capture


def test_weekend_run_does_nothing(scheduled):
    calls = []
    code = rs.run(["--log", str(scheduled["log"])], now=_now(2026, 11, 14, 9, 30),
                  capture=_fake_capture(scheduled["tmp"], calls),
                  client_factory=lambda *a: scheduled["client"])
    assert code == 0 and calls == [] and scheduled["client"].calls == []
    assert "not a working day" in scheduled["log"].read_text(encoding="utf-8")


def test_monday_morning_shows_friday_and_the_banner_says_so(scheduled):
    calls = []
    code = rs.run(["--log", str(scheduled["log"])], now=_now(2026, 11, 16, 9, 30),
                  capture=_fake_capture(scheduled["tmp"], calls),
                  client_factory=lambda *a: scheduled["client"])
    assert code == 0 and calls == ["2026-11-13"]
    teams = [c for c in scheduled["client"].calls if c[0] == "team"]
    assert len(teams) == len(team_config.load_teams())
    assert teams[0][2]["values"][0][0] == (
        "Data as of 2026-11-16 09:30 (Asia/Colombo) · work date 2026-11-13")
    log = scheduled["log"].read_text(encoding="utf-8")
    assert "work_date=2026-11-13" in log and "exit=0" in log


def test_afternoon_shows_today(scheduled):
    calls = []
    rs.run(["--log", str(scheduled["log"])], now=_now(2026, 11, 16, 15, 30),
           capture=_fake_capture(scheduled["tmp"], calls),
           client_factory=lambda *a: scheduled["client"])
    assert calls == ["2026-11-16"]


def test_capture_failure_turns_every_sheet_red_with_the_reason(scheduled):
    def boom(work_date, now=None):
        raise cap.CaptureError("The task database could not be reached.")
    code = rs.run(["--log", str(scheduled["log"])], now=_now(2026, 11, 16, 15, 30),
                  capture=boom, client_factory=lambda *a: scheduled["client"])
    assert code == 1
    fails = [c for c in scheduled["client"].calls if c[0] == "fail"]
    assert len(fails) == len(team_config.load_teams())
    assert all("The task database could not be reached." in f[2] for f in fails)
    assert not [c for c in scheduled["client"].calls if c[0] == "team"]
    log = scheduled["log"].read_text(encoding="utf-8")
    assert "exit=1" in log and "could not be reached" in log


def test_dry_run_never_calls_google(scheduled):
    def no_client(*a):
        raise AssertionError("Google must not be contacted in a dry run")
    calls = []
    code = rs.run(["--dry-run", "--log", str(scheduled["log"])],
                  now=_now(2026, 11, 16, 15, 30),
                  capture=_fake_capture(scheduled["tmp"], calls), client_factory=no_client)
    assert code == 0 and calls == ["2026-11-16"]


# ---------------------------------------------------------------------------
# F-02 / F-11 regression: the event lookup must be bounded to the work date's
# cutoff. Unbounded, the LATERAL join took the person's latest event of all
# time, so a report for a past date absorbed events created after it.
# ---------------------------------------------------------------------------

#: The bound as it is WRITTEN: the work date the caller asks for, and the
#: two configured windows as placeholders `fill` substitutes.
_EVENT_BOUND = ("e.at < (DATE '<WORK_DATE>' + TIME '<EOD_CUTOFF>') "
                "AT TIME ZONE '<TZ>'")

#: The same bound as it is RUN, with today's approved configuration. This is
#: the pair that matters: the first proves the statement is parameterised,
#: the second proves the parameters still resolve to the 15:00 Colombo rule
#: the historical snapshots were taken under.
_EVENT_BOUND_FILLED = ("e.at < (DATE '2026-11-10' + TIME '15:00') "
                       "AT TIME ZONE 'Asia/Colombo'")


def test_event_lookup_is_bounded_to_the_work_date_cutoff():
    assert _EVENT_BOUND in cap.GROUPS_SQL, (
        "the event LATERAL join lost its work-date bound; a historical "
        "snapshot would stop being reproducible")


def test_the_filled_event_bound_is_still_the_approved_cutoff_and_zone():
    """Parameterising the bound must not have moved it."""
    filled = cap.fill(cap.GROUPS_SQL, [85], "2026-11-10")
    assert _EVENT_BOUND_FILLED in filled, (
        "the configured EOD cutoff or zone no longer produces the 15:00 "
        "Colombo bound every stored snapshot was taken under")


def test_documented_sql_carries_the_same_event_bound():
    text = (ROOT / "04_Build" / "collector" / "mcp_snapshot_queries.sql").read_text(
        encoding="utf-8")
    assert _EVENT_BOUND in text, "the .sql file drifted from the capture"


def test_event_bound_uses_the_work_date_placeholder_not_today():
    """The bound must follow the requested work date, never the clock."""
    for sql in (cap.GROUPS_SQL,):
        bound_line = [l for l in sql.splitlines() if "e.at <" in l]
        assert len(bound_line) == 1, "expected exactly one event bound"
        assert "<WORK_DATE>" in bound_line[0]
        assert "now()" not in bound_line[0] and "current_date" not in bound_line[0].lower()
