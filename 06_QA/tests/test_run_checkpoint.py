"""
The checkpoint runner: working-day calendar, idempotent run keys, retries,
and the refusal to do anything live.

Covers requirements acceptance tests T10 and T13.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import run_checkpoint as rc                      # noqa: E402
from collector import checks_0900 as c09         # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
MONDAY = "2026-11-16"
SUNDAY = "2026-11-15"
NOW = datetime(2026, 11, 16, 15, 5, tzinfo=SL)


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


@pytest.fixture
def ledger(tmp_path):
    return tmp_path / "runs.json"


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Keep previews out of the real 03_Data during tests."""
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setattr(rc, "DATA", d)
    return d


def go(cfg, ledger, *, checkpoint="1500", day=MONDAY, now=NOW, **over):
    data = fx.build(cfg, day=day)
    return rc.run(checkpoint, cfg=cfg, work_date=day, now=now, data=data,
                  ledger_path=ledger, **over)


# --- the working-day calendar --------------------------------------------

def test_a_weekend_run_is_skipped(cfg, ledger):
    r = go(cfg, ledger, day=SUNDAY)
    assert r.status == rc.SKIPPED_NOT_WORKDAY
    assert "not a working day" in r.detail["reason"]


def test_a_weekday_run_proceeds(cfg, ledger):
    assert go(cfg, ledger).status == rc.OK


@pytest.mark.parametrize("day,expected", [
    (date(2026, 11, 16), True),   # Monday
    (date(2026, 11, 20), True),   # Friday
    (date(2026, 11, 21), False),  # Saturday
    (date(2026, 11, 22), False),  # Sunday
])
def test_the_calendar_knows_the_week(day, expected):
    assert rc.workday(day) is expected


def test_the_automatic_work_date_backs_off_a_weekend():
    sunday = datetime(2026, 11, 15, 9, 0, tzinfo=SL)
    assert rc.auto_work_date(sunday) == date(2026, 11, 13)


def test_the_automatic_work_date_uses_today_on_a_weekday():
    assert rc.auto_work_date(NOW) == date(2026, 11, 16)


# --- T10: idempotent run keys --------------------------------------------

def test_the_run_key_is_built_only_from_date_checkpoint_and_team():
    assert rc.run_key(MONDAY, "EOD_1500", 18) == "2026-11-16:EOD_1500:T18"


def test_the_key_does_not_change_between_runs(cfg, ledger):
    a = go(cfg, ledger)
    b = go(cfg, ledger)
    assert a.run_key == b.run_key


def test_a_repeated_run_raises_no_second_escalation(cfg, ledger):
    first = go(cfg, ledger)
    assert first.escalations_raised > 0
    second = go(cfg, ledger)
    assert second.escalations_raised == 0
    assert second.escalations_suppressed == first.escalations_raised


def test_a_repeated_run_is_counted_as_a_new_attempt(cfg, ledger):
    assert go(cfg, ledger).attempt == 1
    assert go(cfg, ledger).attempt == 2
    assert go(cfg, ledger).attempt == 3


def test_the_two_checkpoints_do_not_deduplicate_against_each_other(cfg,
                                                                   ledger):
    morning = go(cfg, ledger, checkpoint="0900")
    afternoon = go(cfg, ledger, checkpoint="1500")
    assert morning.run_key != afternoon.run_key
    assert afternoon.escalations_raised > 0


def test_a_new_day_starts_a_new_key(cfg, ledger):
    go(cfg, ledger, day=MONDAY)
    tuesday = go(cfg, ledger, day="2026-11-17")
    assert tuesday.escalations_raised > 0


# --- the ledger -----------------------------------------------------------

def test_the_ledger_is_written_and_reread(cfg, ledger):
    go(cfg, ledger)
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    key = rc.run_key(MONDAY, "EOD_1500", 18)
    assert key in saved["runs"]
    assert saved["runs"][key]["escalation_keys"]


def test_a_missing_ledger_is_not_an_error(tmp_path):
    assert rc.load_ledger(tmp_path / "nope.json") == {"runs": {}}


def test_a_corrupt_ledger_does_not_crash_the_run(cfg, ledger):
    ledger.write_text("{ not json", encoding="utf-8")
    assert go(cfg, ledger).status == rc.OK


def test_escalation_keys_accumulate_rather_than_being_replaced(cfg, ledger):
    go(cfg, ledger)
    first = json.loads(ledger.read_text(encoding="utf-8"))
    n = len(first["runs"][rc.run_key(MONDAY, "EOD_1500", 18)]
            ["escalation_keys"])
    go(cfg, ledger)
    second = json.loads(ledger.read_text(encoding="utf-8"))
    assert len(second["runs"][rc.run_key(MONDAY, "EOD_1500", 18)]
               ["escalation_keys"]) == n


# --- failures are recorded, not hidden ------------------------------------

def test_a_failing_run_is_recorded_as_failed(cfg, ledger, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("database went away")
    monkeypatch.setattr(rc, "build_reports", boom)
    r = go(cfg, ledger)
    assert r.status == rc.FAILED
    assert "database went away" in r.error


def test_a_failed_run_still_records_its_attempt(cfg, ledger, monkeypatch):
    monkeypatch.setattr(rc, "build_reports",
                        lambda *a, **k: (_ for _ in ()).throw(
                            RuntimeError("x")))
    go(cfg, ledger)
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    assert saved["runs"][rc.run_key(MONDAY, "EOD_1500", 18)]["status"] \
        == rc.FAILED


def test_a_failed_run_publishes_no_preview(cfg, ledger, monkeypatch,
                                           data_dir):
    monkeypatch.setattr(rc, "build_reports",
                        lambda *a, **k: (_ for _ in ()).throw(
                            RuntimeError("x")))
    go(cfg, ledger)
    assert list(data_dir.glob("*.html")) == []


def test_a_retry_after_a_failure_can_succeed(cfg, ledger, monkeypatch):
    calls = {"n": 0}
    real = rc.build_reports

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return real(*a, **k)

    monkeypatch.setattr(rc, "build_reports", flaky)
    assert go(cfg, ledger).status == rc.FAILED
    assert go(cfg, ledger).status == rc.OK


# --- nothing goes live ----------------------------------------------------

def test_live_is_refused(cfg, ledger):
    with pytest.raises(rc.RunError) as e:
        go(cfg, ledger, live=True)
    assert "refused" in str(e.value).lower() or "--live" in str(e.value)


def test_the_refusal_explains_what_is_missing(cfg, ledger):
    with pytest.raises(rc.RunError) as e:
        go(cfg, ledger, live=True)
    msg = str(e.value)
    assert "spreadsheet is not configured" in msg
    assert "Suman" in msg


def test_a_dry_run_writes_a_preview_and_nothing_else(cfg, ledger, data_dir):
    r = go(cfg, ledger)
    files = sorted(p.name for p in data_dir.iterdir())
    assert files == ["team18_1500_2026-11-16.html"]
    assert r.preview_path.endswith("team18_1500_2026-11-16.html")


def test_the_cli_refuses_to_invent_data_without_a_source(capsys):
    code = rc.main(["--checkpoint", "1500"])
    out = capsys.readouterr().out
    assert code == 2
    assert "Nothing was read and nothing was written" in out


# --- T13: a historical run is reproducible --------------------------------

def test_the_same_work_date_reproduces_the_same_report(cfg, ledger):
    a = go(cfg, ledger)
    b = go(cfg, ledger)
    assert a.detail["counts"] == b.detail["counts"]
    assert a.detail["totals"] == b.detail["totals"]


def test_the_report_is_pinned_to_the_work_date_not_the_clock(cfg, ledger):
    early = go(cfg, ledger, now=datetime(2026, 11, 16, 15, 1, tzinfo=SL))
    late = go(cfg, ledger, now=datetime(2026, 11, 18, 9, 0, tzinfo=SL))
    assert early.detail["counts"] == late.detail["counts"]


def test_the_09_00_run_reports_assignment_results(cfg, ledger):
    r = go(cfg, ledger, checkpoint="0900")
    assert set(r.detail["counts"]) <= {
        c09.ASSIGNED_OK, c09.MISSING_ASSIGNMENT, c09.UNSTRUCTURED,
        c09.SOURCE_UNAVAILABLE, c09.NO_TASK_DECLARED}


def test_the_run_reports_how_many_people_and_tasks_it_saw(cfg, ledger):
    r = go(cfg, ledger)
    assert r.people_checked == 5
    assert r.tasks_checked == len(fx.tasks())


def test_every_tab_is_described_in_the_result(cfg, ledger):
    r = go(cfg, ledger)
    assert len(r.detail["tabs"]) == 8
