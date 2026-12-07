"""The 17:55 PH evening EOD run: today's date, A+A2 only, and survivability.

`run_all_teams_1755.py` validates every approved team's EOD the same
evening instead of the next morning. Requested 2026-12-03.

Its failure modes are not arithmetic:

* **the wrong work date** - validating yesterday again at 17:55 would look
  like a working run and tell a lead nothing about today;
* **running phase B** - B is the 09:00 assignment snapshot, and a 17:55
  reading of it is either mislabelled or an unapproved second snapshot;
* **a borrowed cutoff** - a team that has approved no 17:45 cutoff must be
  skipped, never measured against another team's approved time;
* **not surviving the evening** - the first live run was suspended by the
  PC going to sleep 30 seconds in, and the unhandled timeout took the
  remaining three teams down with it.

So every test here is written against one of those. No test opens a
database, writes a sheet or runs a real phase.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import run_all_teams_0900 as morning                    # noqa: E402
import run_all_teams_1755 as evening                    # noqa: E402


# -- the work date, which is the whole point of this run -----------------

def test_phase_a_with_a_date_asks_for_that_date_and_the_1745_checkpoint():
    cmd = " ".join(morning._phase_cmd("A", "team19", live=True,
                                      date="2026-12-03"))
    assert "run_three_source_checkpoint.py" in cmd
    assert "--checkpoint 1745" in cmd
    assert "--date 2026-12-03" in cmd
    assert "--team team19" in cmd


def test_phase_a2_with_a_date_writes_that_date():
    cmd = " ".join(morning._phase_cmd("A2", "team19", live=True,
                                      date="2026-12-03"))
    assert "write_eod_to_1500_tab.py" in cmd
    assert "--date 2026-12-03" in cmd


def test_a_date_never_travels_with_eod_previous_day():
    """`run_three_source_checkpoint` REFUSES both together - it derives the
    work date from one or states it in the other. Building both would turn
    every evening run into a usage error."""
    for phase in ("A", "A2"):
        cmd = morning._phase_cmd(phase, "team18", live=True,
                                 date="2026-12-03")
        assert not ("--eod-previous-day" in cmd and "--date" in cmd), cmd


@pytest.mark.parametrize("phase", ["B", "A", "A2"])
def test_the_morning_run_is_unchanged_when_no_date_is_given(phase):
    """THE regression pin. The 09:00 run must keep deriving the previous
    working day itself; adding the evening run must not have moved its
    work date by a day."""
    cmd = " ".join(morning._phase_cmd(phase, "team18", live=True))
    assert "--date" not in cmd
    if phase == "A":
        assert "--eod-previous-day" in cmd
    if phase == "B":
        assert "--checkpoint 0900" in cmd


# -- what the evening run does, and does not, run ------------------------

def _fake_runner(monkeypatch, rc_by, out_by=None):
    """Substitute run_phase and record what it was asked to run."""
    calls: list[tuple[str, str, str | None]] = []

    def fake(phase, team, *, live, pacing, log, date=None):
        calls.append((team, phase, date))
        rc = rc_by.get((team, phase), 0)
        now = datetime.now()
        return {"rc": rc, "out": (out_by or {}).get((team, phase), ""),
                "started": now, "ended": now, "attempt": 1}

    monkeypatch.setattr(morning, "run_phase", fake)
    monkeypatch.setattr(evening.time, "sleep", lambda s: None)
    return calls


def test_a_test_run_never_appends_to_the_production_summary_log(
        monkeypatch, tmp_path, capsys):
    """THE evidence pin, and it is here because it already went wrong.

    This file calls `main()` nine times with `run_phase` mocked. Until
    2026-12-04 each of those appended a block of fabricated `PASS` rows
    with `elapsed 0.0s` to `%LOCALAPPDATA%\\ph_all_teams_1755_summary.log`
    - the file a human reads to find out whether an evening run happened.
    Blocks stamped 16:47:29 and 17:15:42 that day claimed all five teams
    PASS while no run had taken place, and 17:15:42 landed inside a real
    run, so the two logs disagreed about the same evening.

    A fabricated PASS in an evidence file is worse than no file.
    """
    _fake_runner(monkeypatch, {})
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("PH_RUN_SUMMARY_DIR", raising=False)
    #: pytest sets this itself; asserted so the guard cannot be vacuous.
    assert os.environ.get("PYTEST_CURRENT_TEST")

    evening.main(["--allow-weekend"])

    assert not (tmp_path / "ph_all_teams_1755_summary.log").exists()
    assert "under pytest" in capsys.readouterr().out

    #: ...and a test that WANTS the file says so, so the writer itself is
    #: still covered rather than merely disabled.
    out = tmp_path / "captured"
    out.mkdir()
    monkeypatch.setenv("PH_RUN_SUMMARY_DIR", str(out))
    evening.main(["--allow-weekend"])
    written = (out / "ph_all_teams_1755_summary.log")
    assert written.exists()
    assert "CONSOLIDATED SUMMARY" in written.read_text(encoding="utf-8")


def test_phase_b_is_never_run_in_the_evening(monkeypatch):
    """B is the 09:00 assignment snapshot. Re-reading it in the evening
    would either relabel an evening reading as 09:00 or add a second
    snapshot nobody approved."""
    calls = _fake_runner(monkeypatch, {})
    rc = evening.main(["--allow-weekend"])
    assert rc == 0
    assert [p for _, p, _ in calls] and "B" not in [p for _, p, _ in calls], \
        calls


def test_every_approved_team_runs_a_then_a2(monkeypatch):
    calls = _fake_runner(monkeypatch, {})
    evening.main(["--allow-weekend"])
    want = [t["key"] for t in morning.load_config()["teams"]]
    assert [t for t, p, _ in calls if p == "A"] == want
    assert [t for t, p, _ in calls if p == "A2"] == want
    # A before A2, per team.
    for k in want:
        order = [p for t, p, _ in calls if t == k]
        assert order == ["A", "A2"], (k, order)


def test_the_default_work_date_is_today_not_the_previous_working_day(
        monkeypatch):
    """The reason this run exists. If it ever defaults to the previous
    working day it silently becomes a second copy of the 09:00 run."""
    calls = _fake_runner(monkeypatch, {})
    evening.main(["--allow-weekend"])
    tz = evening.checkpoints.settings(team="team18", reload=True).tz
    today = datetime.now(tz).date().isoformat()
    assert {d for _, _, d in calls} == {today}, calls


def test_an_explicit_date_is_honoured(monkeypatch):
    calls = _fake_runner(monkeypatch, {})
    evening.main(["--allow-weekend", "--date", "2026-11-25"])
    assert {d for _, _, d in calls} == {"2026-11-25"}


def test_a2_is_skipped_when_a_fails_but_the_run_continues(monkeypatch):
    calls = _fake_runner(monkeypatch, {("team19", "A"): 4})
    rc = evening.main(["--allow-weekend"])
    assert ("team19", "A2", None) not in [(t, p, None) for t, p, _ in calls]
    assert "team22" in {t for t, _, _ in calls}, "a later team was skipped"
    assert rc == 4


def test_a_team_with_no_approved_cutoff_is_skipped_not_borrowed(monkeypatch):
    """`cutoff_for('1745')` raises when a team records no approval. That
    refusal must skip the team, never fall back to another team's time."""
    real = evening.checkpoints.settings

    def fake_settings(team=None, reload=False):
        s = real(team=team, reload=reload)
        if team == "team23":
            raise evening.checkpoints.CheckpointConfigError(
                "checkpoint 1745 is not approved - test")
        return s

    calls = _fake_runner(monkeypatch, {})
    monkeypatch.setattr(evening.checkpoints, "settings", fake_settings)
    evening.main(["--allow-weekend"])
    assert "team23" not in {t for t, _, _ in calls}, calls
    assert "team22" in {t for t, _, _ in calls}, "the others must still run"


# -- surviving the evening: the 2026-12-03 incident ----------------------

def test_a_timed_out_phase_does_not_propagate(monkeypatch):
    """2026-12-03 17:59: the PC slept 30s into team19's phase A, the
    1800-second timeout fired on resume, and because nothing caught
    TimeoutExpired it left main() as a traceback - team19 was never
    recorded and team22, team23 and team20 never ran at all."""
    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd=["python"], timeout=1800,
                                        output="partial output",
                                        stderr="")

    monkeypatch.setattr(morning.subprocess, "run", boom)
    r = morning.run_phase("A", "team19", live=False,
                          pacing={"max_attempts_per_phase": 3}, log=print,
                          date="2026-12-03")
    assert r["rc"] == morning.RC_TIMEOUT
    assert r["timed_out"] is True
    assert "partial output" in r["out"], "the phase's own output was dropped"


def test_a_timed_out_phase_is_not_retried(monkeypatch):
    """It has already held the run for its whole timeout; three attempts
    would spend an hour and a half to learn the same thing."""
    seen = []

    def boom(*a, **k):
        seen.append(1)
        raise subprocess.TimeoutExpired(cmd=["python"], timeout=1800)

    monkeypatch.setattr(morning.subprocess, "run", boom)
    morning.run_phase("A", "team19", live=False,
                      pacing={"max_attempts_per_phase": 3}, log=print)
    assert len(seen) == 1, "a timeout must not be retried"


def test_a_timeout_in_one_team_still_runs_the_rest(monkeypatch):
    """The guarantee the incident broke: one team's failure does not stop
    the others. It was true for a non-zero exit and false for a hang."""
    calls = _fake_runner(monkeypatch, {("team19", "A"): morning.RC_TIMEOUT})
    rc = evening.main(["--allow-weekend"])
    done = {t for t, _, _ in calls}
    assert done == {t["key"] for t in morning.load_config()["teams"]}, done
    assert rc == 1, "a timed-out team must not be reported as rc=0"


def test_the_timeout_code_can_never_collide_with_a_real_exit_code():
    assert morning.RC_TIMEOUT < 0
    assert morning.RC_TIMEOUT in morning.RC_MEANING
    assert morning.RC_MEANING[morning.RC_TIMEOUT][0] == morning.FAIL


def test_the_scheduler_never_sees_a_negative_exit_code():
    """Windows would report 0xFFFFFFFF and nobody would know a phase hung."""
    assert morning.exit_code_for(morning.RC_TIMEOUT) == 1
    for rc in (0, 1, 2, 3, 4, 5):
        assert morning.exit_code_for(rc) == rc


def test_the_phase_timeout_is_a_named_ceiling_not_a_deadline():
    """A measured phase is 10-35s. The ceiling exists so a phase that will
    never answer cannot hold the run forever, so it must be far above the
    real time and not near it."""
    assert morning.PHASE_TIMEOUT_SECONDS >= 600


def test_keep_system_awake_never_fails_the_run(monkeypatch):
    """A run that cannot hold off sleep is still worth attempting."""
    import ctypes
    monkeypatch.setattr(
        ctypes, "windll",
        property(lambda self: (_ for _ in ()).throw(OSError("no windll"))),
        raising=False)
    said: list[str] = []
    with morning.keep_system_awake(said.append) as held:
        assert held in (True, False)
    assert said, "it must say what it did either way"


def test_the_run_is_held_awake_across_the_whole_loop(monkeypatch):
    """The 22-second gap BETWEEN phases is exactly when an idle timer that
    is already counting down fires, so the request must span the loop and
    not each phase."""
    spans: list[str] = []
    real = morning.keep_system_awake

    import contextlib

    @contextlib.contextmanager
    def watched(log):
        spans.append("enter")
        with real(log) as held:
            yield held
        spans.append("exit")

    calls = _fake_runner(monkeypatch, {})
    monkeypatch.setattr(morning, "keep_system_awake", watched)
    evening.main(["--allow-weekend"])
    assert spans == ["enter", "exit"], spans
    assert calls, "no phase ran, so the span proves nothing"
