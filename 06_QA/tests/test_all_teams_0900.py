"""The shared 09:00 orchestrator: ordering, pacing, isolation, retries.

`run_all_teams_0900.py` is the single scheduled job that processes four
teams. Its failure modes are not arithmetic - they are *ordering* (a
snapshot read too late), *pacing* (a Sheets 429 that takes out the rest of
the run), *isolation* (one team's state reaching another's workbook) and
*exit-code honesty* (a scheduler reporting 0 when a team failed).

So every test here is written against one of those, and each one fails if
the behaviour regresses. No test opens a database, writes a sheet or runs
a real phase: `run_phase` is substituted.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import run_all_teams_0900 as orch                      # noqa: E402
from collector import source_gate as sg                # noqa: E402
from collector import team_profile as tp               # noqa: E402

CONFIG = ROOT / "config" / "ph_morning_run.json"


# -- the approved configuration ------------------------------------------

def test_config_exists_and_is_approved():
    cfg = orch.load_config()
    assert str(cfg.get("approved_by") or "").strip()
    assert str(cfg.get("approved_at") or "").strip()


def test_load_config_refuses_without_an_approval(tmp_path, monkeypatch):
    """A multi-team scheduler is a business decision. Missing approval must
    refuse, not default to some team list."""
    bad = tmp_path / "ph_morning_run.json"
    bad.write_text(json.dumps({
        "teams": [{"key": "team18", "order": 1}],
        "approved_by": "", "approved_at": ""}), encoding="utf-8")
    monkeypatch.setattr(orch, "CONFIG", bad)
    with pytest.raises(orch.SetupError):
        orch.load_config()


def test_load_config_refuses_a_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "CONFIG", tmp_path / "nope.json")
    with pytest.raises(orch.SetupError):
        orch.load_config()


def test_load_config_refuses_an_unconfigured_team(tmp_path, monkeypatch):
    """A config naming a team with no profile must refuse, rather than
    report on a team nobody configured.

    This used to use `team20` as the example, because Renuha was out of
    scope. Renuha was integrated on 2026-12-02, so the example had to
    become a key that genuinely has no profile - otherwise the test
    passes by accident today and tests nothing.
    """
    bad = tmp_path / "ph_morning_run.json"
    bad.write_text(json.dumps({
        "teams": [{"key": "team21", "order": 1}],
        "approved_by": "x", "approved_at": "2026-11-30"}), encoding="utf-8")
    monkeypatch.setattr(orch, "CONFIG", bad)
    with pytest.raises(Exception):
        orch.load_config()


def test_every_approved_team_is_configured_and_listed_once():
    """What the pinned list was really protecting.

    The literal `["team18", "team19", "team22", "team23"]` failed the day
    Renuha was added, while nothing was wrong. The properties that matter
    and do not change with the roster: every approved key is a real
    profile, none is listed twice, and team 18 is read first.
    """
    cfg = orch.load_config()
    keys = [t["key"] for t in cfg["teams"]]
    profiles = tp.load_profiles()

    assert keys, "the approved team list is empty"
    assert len(keys) == len(set(keys)), f"a team is listed twice: {keys}"
    for key in keys:
        assert key in profiles, f"{key} is approved but has no profile"
    # Team 18 first: its lead reads the 09:00 report every morning, so it
    # gets the snapshot closest to the cutoff.
    assert keys[0] == "team18"
    # Renuha joined this one run rather than getting a second scheduler.
    assert "team20" in keys


def test_snapshot_first_is_on_and_pacing_is_configured():
    cfg = orch.load_config()
    assert cfg.get("snapshot_first") is True
    p = cfg.get("pacing") or {}
    assert int(p["min_seconds_between_team_phases"]) >= 15, (
        "pacing under ~15s risks the Sheets 60-reads/minute ceiling; one "
        "checkpoint makes about 50 reads")
    assert int(p["max_attempts_per_phase"]) >= 2
    assert int(p["backoff_base_seconds"]) >= 5
    assert int(p["backoff_max_seconds"]) >= int(p["backoff_base_seconds"])


def test_config_does_not_claim_blos_compliance():
    """D7 asks for business values from BLOS. BLOS has no config endpoint,
    so this file must say so rather than imply compliance."""
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    assert cfg.get("_blos_state") == "NOT_BLOS_BACKED"
    note = (cfg.get("_blos_note") or "").lower()
    assert "not blos compliance" in note or "not bloscompliance" in note


# -- per-team isolation ---------------------------------------------------

def test_each_phase_is_invoked_with_its_own_team_flag():
    """Isolation is by process. Every phase must carry --team <key>, or a
    run inherits the default team's config and workbook."""
    for phase in ("B", "A", "A2"):
        for key in [t["key"] for t in orch.load_config()["teams"]]:
            cmd = orch._phase_cmd(phase, key, live=True)
            assert "--team" in cmd, (phase, key)
            assert cmd[cmd.index("--team") + 1] == key
            assert "--live" in cmd


def test_dry_run_never_passes_live():
    for phase in ("B", "A", "A2"):
        assert "--live" not in orch._phase_cmd(phase, "team19", live=False)


def test_each_phase_targets_the_right_runner():
    b = " ".join(orch._phase_cmd("B", "team19", live=False))
    a = " ".join(orch._phase_cmd("A", "team19", live=False))
    a2 = " ".join(orch._phase_cmd("A2", "team19", live=False))
    assert "run_live_checkpoint.py" in b and "--checkpoint 0900" in b
    assert "run_three_source_checkpoint.py" in a and "--eod-previous-day" in a
    assert "write_eod_to_1500_tab.py" in a2


def test_every_approved_team_has_its_own_workbook_and_ledger():
    """The destination check, at orchestrator level: four teams, four
    workbooks, four ledgers, four run-key prefixes."""
    cfg = orch.load_config()
    books, ledgers, prefixes = {}, set(), set()
    for t in cfg["teams"]:
        p = tp.get_profile(t["key"])
        ledgers.add(p.ledger_file)
        prefixes.add(p.run_key_prefix)
        if p.delivery_file.is_file():
            sid = json.loads(p.delivery_file.read_text(encoding="utf-8")
                             ).get("spreadsheet_id")
            assert sid not in books, (
                f"{t['key']} shares a workbook with {books.get(sid)}")
            books[sid] = t["key"]
    n = len(cfg["teams"])
    assert len(ledgers) == n, "two teams share a run ledger"
    assert len(prefixes) == n, "two teams share a run-key prefix"
    assert len(books) == n, f"expected {n} distinct workbooks, got {len(books)}"


# -- retry classification -------------------------------------------------

@pytest.mark.parametrize("text", [
    "APIError: [429]: Quota exceeded for quota metric 'Read requests'",
    "RESOURCE_EXHAUSTED",
    "HTTP 503 Service Unavailable",
    "returned 500",
])
def test_transient_errors_are_retryable(text):
    assert orch.RETRYABLE.search(text), text


@pytest.mark.parametrize("text", [
    "FATAL: password authentication failed for user",
    "PermissionError: [Errno 13] Permission denied",
    "REFUSED_MISSING_TAB",
    "blocked: unknown team 'team99'",
    "could not translate host name",
])
def test_permanent_errors_are_not_retried(text):
    """Retrying a rejected password just burns the quota window and hides
    the real cause."""
    assert not orch.RETRYABLE.search(text), text


# -- a source outage is retryable too (the 2026-12-01 loss) --------------
#
# Phase A returns rc=4 when `ph_dashboard` will not answer, and that text
# matches none of the Google patterns above. On 2026-12-01 the database was
# unreachable from 09:04 to 09:08; every team's phase A was abandoned after
# one attempt and four leads' `EOD Summary` tabs kept the previous day's
# block with nothing saying so.

#: The real shape of a failing phase A, warning banner and all.
_RC4_OUT = """team              team18  (team_id 18, 5 member(s))
eod-previous-day  run date 2026-12-01 -> EOD work date 2026-11-30
WARNING: ph_dashboard is being read as the privileged role 'ph_pgsql' - \
authorised by Account owner (Yarl PH Team 18 operator), explicitly and \
repeatedly. The session is still opened read-only, but this role holds \
write grants.
source failure: ph_allocation_employee could not be read, so no identity \
can be resolved and nothing can be attributed to a person
  ph_dashboard               UNAVAILABLE: OperationalError: %s
  order_management_copy      OK
  MY_WORK                    UNAVAILABLE
  CENTRAL_TASK_QUEUE         UNAVAILABLE
  PH_DAILY_REGISTER          UNAVAILABLE
"""


@pytest.mark.parametrize("blocker", [
    'connection to server at "a-test-host.invalid", port 5432 failed: Connection timed out',
    "connection to server failed: Connection refused",
    "server closed the connection unexpectedly",
    "the database system is starting up",
])
def test_source_outage_at_rc4_is_retried(blocker):
    assert orch.worth_retrying(4, _RC4_OUT % blocker), blocker


@pytest.mark.parametrize("blocker", [
    'FATAL: password authentication failed for user "ph_pgsql"',
    'FATAL: role "ph_pgsql" does not exist',
    "FATAL: no pg_hba.conf entry for host",
    "FATAL: too many connections for role",
])
def test_permanent_source_failure_at_rc4_is_not_retried(blocker):
    """Three attempts at a rejected password spend ~2 minutes per team of
    a run that has a cutoff, and report the cause two minutes later."""
    assert not orch.worth_retrying(4, _RC4_OUT % blocker), blocker


def test_only_the_blocker_is_classified_not_the_whole_output():
    """The regression guard for the trap this fix walked into first.

    `source_gate.is_transient` reads the bare word "role " as a permanent
    failure, and the run's OWN warning banner says "the privileged role
    'ph_pgsql'". Classifying the full output would therefore call a plain
    socket timeout permanent and retry nothing, which is exactly the bug
    being fixed.
    """
    out = _RC4_OUT % "connection to server failed: Connection timed out"
    assert "role " in out.lower()
    assert not sg.is_transient(out), "precondition: the banner trips it"
    assert orch.worth_retrying(4, out)


def test_rc4_without_a_named_blocker_is_not_retried():
    """An rc=4 whose cause is not in the output is not assumed transient:
    retrying a failure nothing describes is guessing."""
    assert not orch.worth_retrying(4, "source failure: something else")


def test_a_quota_answer_is_retried_at_any_exit_code():
    assert orch.worth_retrying(1, "APIError: [429]: Quota exceeded")
    assert orch.worth_retrying(5, "RESOURCE_EXHAUSTED")


def test_a_plain_failure_is_not_retried():
    assert not orch.worth_retrying(1, "REFUSED_MISSING_TAB")
    assert not orch.worth_retrying(2, "blocked: unknown team 'team99'")


# -- exit-code honesty ----------------------------------------------------
def test_rc_meaning_covers_every_documented_exit_code():
    for rc in (0, 1, 2, 3, 4, 5):
        assert rc in orch.RC_MEANING, rc
    assert orch.RC_MEANING[0][0] == orch.PASS
    assert orch.RC_MEANING[1][0] == orch.FAIL
    assert orch.RC_MEANING[2][0] == orch.BLOCKED
    assert orch.RC_MEANING[4][0] == orch.BLOCKED
    assert orch.RC_MEANING[5][0] == orch.REVIEW


# -- the behaviours that need a substituted run_phase --------------------

def _fake_runner(monkeypatch, rc_by, out_by=None):
    """Substitute run_phase and record the order it was called in."""
    calls: list[tuple[str, str]] = []
    from datetime import datetime

    def fake(phase, team, *, live, pacing, log):
        calls.append((team, phase))
        rc = rc_by.get((team, phase), 0)
        now = datetime.now()
        return {"rc": rc, "out": (out_by or {}).get((team, phase), ""),
                "started": now, "ended": now, "attempt": 1}

    monkeypatch.setattr(orch, "run_phase", fake)
    monkeypatch.setattr(orch.time, "sleep", lambda s: None)   # no real pacing
    monkeypatch.setattr(orch, "_read_time_from",
                        lambda out, team, work_date: None)
    return calls


def test_snapshot_first_runs_every_B_before_any_A(monkeypatch, capsys):
    """THE ordering guarantee. If any A runs before the last B, a team's
    09:00 snapshot was delayed by another team's retrospective work."""
    calls = _fake_runner(monkeypatch, {})
    rc = orch.main(["--allow-weekend"])
    assert rc == 0
    phases = [p for _, p in calls]
    last_b = max(i for i, p in enumerate(phases) if p == "B")
    first_a = min(i for i, p in enumerate(phases) if p == "A")
    assert last_b < first_a, (
        "an A phase ran before the final B: snapshot-first is broken\n%s"
        % calls)
    #: Every approved team's B ran, in the approved order. Taken from the
    #: config rather than restated, so adding a team cannot fail this.
    assert [t for t, p in calls if p == "B"] == \
        [t["key"] for t in orch.load_config()["teams"]]


def test_one_teams_failure_does_not_stop_the_others(monkeypatch):
    """team19's B fails. Every other team must still be processed."""
    calls = _fake_runner(monkeypatch, {("team19", "B"): 1})
    rc = orch.main(["--allow-weekend"])
    done = {t for t, _ in calls}
    assert done == {t["key"] for t in orch.load_config()["teams"]}, done
    # and the run still reports the failure
    assert rc == 1, "a failed team must not be reported as rc=0"


def test_a2_is_skipped_when_a_fails_but_the_run_continues(monkeypatch):
    """A2 derives its rows from A's collection. Writing a block built from
    a failed read would put a confident wrong row on the lead's tab."""
    calls = _fake_runner(monkeypatch, {("team22", "A"): 4})
    rc = orch.main(["--allow-weekend"])
    assert ("team22", "A2") not in calls, "A2 ran after A failed"
    assert ("team23", "A") in calls, "a later team was skipped"
    assert rc == 4


def test_a_failed_phase_puts_its_own_reason_in_the_log(monkeypatch, capsys):
    """The log must name the source and the error, not just the category.

    On 2026-12-01 the log said "a required source was unavailable" four
    times and nothing else: the phase's own output was captured and then
    dropped, so the cause had to be re-derived from the source code the
    next day. A scheduled job that cannot say why it failed is the whole
    failure.
    """
    blocker = 'connection to server at "a-test-host.invalid", port 5432 failed'
    out = _RC4_OUT % blocker
    _fake_runner(monkeypatch, {("team18", "A"): 4}, {("team18", "A"): out})
    orch.main(["--allow-weekend"])
    printed = capsys.readouterr().out
    assert "ph_dashboard" in printed, "the failing source is not named"
    assert blocker in printed, "the error itself is not in the log"


def test_a_passing_phase_does_not_dump_its_output(monkeypatch, capsys):
    """Only failures are expanded. A full checkpoint's output on every
    PASS would bury the one block that matters."""
    _fake_runner(monkeypatch, {}, {("team18", "A"): "health ph_dashboard OK"})
    orch.main(["--allow-weekend"])
    assert "      | " not in capsys.readouterr().out


def test_the_worst_outcome_wins_the_exit_code(monkeypatch):
    """A later success must never mask an earlier failure."""
    calls = _fake_runner(monkeypatch, {("team18", "B"): 5, ("team19", "A"): 1})
    rc = orch.main(["--allow-weekend"])
    assert rc != 0
    assert rc in (1, 5)
    assert len(calls) >= 8


def test_only_team_limits_the_run_for_a_controlled_test(monkeypatch):
    calls = _fake_runner(monkeypatch, {})
    rc = orch.main(["--allow-weekend", "--only-team", "team22"])
    assert rc == 0
    assert {t for t, _ in calls} == {"team22"}


def test_only_team_refuses_a_team_not_in_the_approved_list(monkeypatch):
    """`team20` was the example until it became an approved team on
    2026-12-02. The example must be a key the list does not hold, or the
    test proves nothing."""
    _fake_runner(monkeypatch, {})
    approved = {t["key"] for t in orch.load_config()["teams"]}
    assert "team21" not in approved
    assert orch.main(["--allow-weekend", "--only-team", "team21"]) == 2


def test_only_team_accepts_renuha_now_that_it_is_approved(monkeypatch):
    """The other half of the pair above: team20 must actually be runnable,
    or the integration added a config entry the runner still rejects."""
    calls = _fake_runner(monkeypatch, {})
    rc = orch.main(["--allow-weekend", "--only-team", "team20"])
    assert rc == 0
    assert {t for t, _ in calls} == {"team20"}


def test_a_weekend_run_does_nothing_without_allow_weekend(monkeypatch):
    """Saturday and Sunday are not working days and no approved holiday
    calendar exists.

    Only TODAY is forced non-working. Patching every date False would make
    `previous_business_date` walk 30 days and raise - on a real Saturday it
    resolves to Friday perfectly well, so a blanket patch would be testing
    the harness rather than the runner.
    """
    from datetime import datetime

    calls = _fake_runner(monkeypatch, {})
    tz = orch.checkpoints.settings(team="team18", reload=True).tz
    today = datetime.now(tz).date().isoformat()
    real = orch.epd.is_working_day
    monkeypatch.setattr(orch.epd, "is_working_day",
                        lambda d: False if d == today else real(d))
    assert orch.main([]) == 3
    assert calls == [], "a phase ran on a non-working day"


def test_status_runs_no_phase(monkeypatch):
    calls = _fake_runner(monkeypatch, {})
    assert orch.main(["--status", "--allow-weekend"]) == 0
    assert calls == [], "--status executed a phase"


def test_the_eod_date_is_the_previous_working_day(monkeypatch, capsys):
    _fake_runner(monkeypatch, {})
    orch.main(["--status", "--allow-weekend"])
    out = capsys.readouterr().out
    assert "previous working day" in out
    # Monday must resolve to Friday wherever this runs
    assert orch.epd.previous_business_date("2026-11-30") == "2026-11-27"


def test_pacing_is_actually_applied_between_phases(monkeypatch):
    """The pacing sleep is what keeps the run under the Sheets quota. If it
    stops being called, the run goes back to raising 429."""
    slept: list[int] = []
    from datetime import datetime

    def fake(phase, team, *, live, pacing, log):
        now = datetime.now()
        return {"rc": 0, "out": "", "started": now, "ended": now,
                "attempt": 1}

    monkeypatch.setattr(orch, "run_phase", fake)
    monkeypatch.setattr(orch.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(orch, "_read_time_from",
                        lambda out, team, work_date: None)
    orch.main(["--allow-weekend"])
    assert slept, "no pacing sleep happened at all"
    gap = int((orch.load_config().get("pacing") or {})
              ["min_seconds_between_team_phases"])
    assert all(s == gap for s in slept), set(slept)
    # 4 teams x 3 phases = 12 phases, all but the first are paced
    #: One gap BETWEEN every pair of consecutive phase runs, and none
    #: before the first: teams x 3 phases - 1. The literal was 11, correct
    #: for four teams; a fifth team made it 14 and failed a test whose
    #: subject is "a gap is taken between phases", which was still true.
    phases_run = len(orch.load_config()["teams"]) * 3
    assert len(slept) == phases_run - 1, (len(slept), phases_run)
