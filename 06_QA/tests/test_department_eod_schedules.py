"""Schedule state: evidence, not registration.

Two mistakes this guards, both found in real data on 2026-12-09.

1. **A registered task is not a running task.** Two gate-recovery jobs are
   registered, enabled, and have never executed - Windows reports their last
   run as 30 November 1999. Read casually, two teams appear to have working
   gate recovery. They have none.

2. **Flattening exit codes makes a monitor useless.** The first version of
   this module called every non-zero result FAILED and produced nine
   undifferentiated reds, of which several were the system working as
   designed: exit 3 means a row is owed a human, exit 4 means a source was
   unavailable and the job correctly refused to invent a reading. A page that
   cries wolf nine times teaches its reader to ignore the colour. The exit
   vocabulary is CONTRACT.md §5.1 and is imported here, not invented.
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import schedules  # noqa: E402

NOW = datetime(2026, 12, 9, 11, 30, tzinfo=timezone.utc)


def entry(**over):
    row = {"name": "Job", "state": "Ready",
           "last_run": "2026-12-09T09:00:30+00:00", "last_result": 0}
    row.update(over)
    return row


# --- registration is not evidence -------------------------------------------

def test_the_windows_never_run_sentinel_is_absence_not_an_execution():
    """30/11/1999 is Windows saying 'never', not a 1999 run."""
    out = schedules.classify(entry(last_run="1999-11-30T00:00:30+00:00"))
    assert out.state == schedules.NEVER_RUN


@pytest.mark.parametrize("value", ["", None, "not a date", "garbage"])
def test_no_usable_last_run_is_never_run(value):
    assert schedules.classify(entry(last_run=value)).state == \
        schedules.NEVER_RUN


def test_a_never_run_job_reports_no_last_run_time():
    """Echoing 1999 would look like a real execution in the table."""
    out = schedules.classify(entry(last_run="1999-11-30T00:00:30+00:00"))
    assert out.last_run == ""


def test_a_never_run_job_says_its_schedule_is_not_cover():
    out = schedules.classify(entry(last_run="1999-11-30T00:00:30+00:00"))
    assert "not cover" in out.reason


def test_a_registered_enabled_job_is_not_reported_as_covered():
    out = schedules.classify(entry(last_run="1999-11-30T00:00:30+00:00"))
    assert out.is_covered is False


def test_a_disabled_job_is_disabled_even_if_it_also_never_ran():
    """Switching it on is the action. 'Never run' would send someone hunting
    for a failure that has not happened."""
    out = schedules.classify(entry(state="Disabled", last_run=""))
    assert out.state == schedules.DISABLED


def test_a_disabled_job_protects_nothing():
    out = schedules.classify(entry(state="Disabled"))
    assert out.is_covered is False
    assert "protects nothing" in out.reason


def test_running_is_taken_from_the_scheduler_not_inferred():
    assert schedules.classify(entry(state="Running")).state == \
        schedules.RUNNING


# --- the exit vocabulary, from CONTRACT.md §5.1 ------------------------------

@pytest.mark.parametrize("code,state", [
    (0, schedules.OK),
    (1, schedules.FAILED),
    (2, schedules.FAILED),
    (3, schedules.ATTENTION),
    (4, schedules.SOURCE_DOWN),
    (5, schedules.PARTIAL),
])
def test_each_documented_exit_code_gets_its_own_state(code, state):
    assert schedules.classify(entry(last_result=code)).state == state


def test_exit_three_is_the_system_working_not_a_fault():
    """'A row is owed a human' is a job doing exactly what it exists to do."""
    out = schedules.classify(entry(last_result=3))
    assert out.state == schedules.ATTENTION
    assert out.is_covered is True, "exit 3 must not read as broken cover"
    assert "not a fault" in out.reason


def test_exit_four_credits_the_job_for_refusing_to_invent_a_reading():
    out = schedules.classify(entry(last_result=4))
    assert "behaved correctly" in out.reason


def test_exit_five_names_the_recovery_and_warns_against_a_full_rerun():
    """Re-running a whole checkpoint to fix an owed archive row is how a
    later task enters an earlier snapshot."""
    out = schedules.classify(entry(last_result=5))
    assert "--recover-archive" in out.reason
    assert "do not re-run" in out.reason.lower()


def test_a_console_kill_is_not_read_as_a_code_failure():
    """0xC000013A is the process being terminated by a console close. It
    says nothing about the script and everything about the hosting."""
    out = schedules.classify(entry(last_result=schedules.KILLED_BY_CONSOLE))
    assert out.state == schedules.KILLED
    assert out.state != schedules.FAILED
    assert "0xC000013A" in out.reason


def test_an_undocumented_code_says_it_is_undocumented():
    out = schedules.classify(entry(last_result=99))
    assert out.state == schedules.FAILED
    assert "vocabulary" in out.reason


def test_the_exit_table_matches_the_contract():
    """If CONTRACT.md §5.1 gains a code, this table must gain it too."""
    assert set(schedules.EXIT_MEANING) == {0, 1, 2, 3, 4, 5}


def test_a_run_with_no_result_is_unknown_never_ok():
    """Absent information is not health. That is the whole project's rule."""
    out = schedules.classify(entry(last_result=None))
    assert out.state == schedules.UNKNOWN
    assert out.is_covered is False


# --- the snapshot ------------------------------------------------------------

#: A sentinel, because `taken_at=""` is a case under test and `or` would
#: quietly turn it back into a timestamp - which is how the first version of
#: this helper made the no-timestamp test pass for the wrong reason.
_DEFAULT = object()


def write(tmp_path, jobs, taken_at=_DEFAULT):
    path = tmp_path / "schedules.json"
    path.write_text(json.dumps({
        "taken_at": NOW.isoformat() if taken_at is _DEFAULT else taken_at,
        "host": "OPS-DESKTOP", "jobs": jobs}), encoding="utf-8")
    return path


def test_a_missing_snapshot_explains_why_not_what(tmp_path):
    out = schedules.load(tmp_path / "absent.json")
    assert not out.ok
    assert "operator workstation" in out.error
    assert "export_schedule_snapshot" in out.error


def test_a_broken_snapshot_is_an_absence_not_a_crash(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json", encoding="utf-8")
    assert not schedules.load(path).ok


@pytest.mark.parametrize("payload", ['[]', '{"jobs": "nope"}', '"text"'])
def test_a_snapshot_of_the_wrong_shape_is_refused(tmp_path, payload):
    path = tmp_path / "s.json"
    path.write_text(payload, encoding="utf-8")
    assert not schedules.load(path).ok


def test_a_fresh_snapshot_is_fresh(tmp_path):
    path = write(tmp_path, [entry()])
    out = schedules.load(path, now=NOW + timedelta(minutes=5))
    assert out.is_fresh


def test_a_stale_snapshot_is_not_presented_as_current(tmp_path):
    """The shortest cadence here is 15 minutes, so an hour-old snapshot has
    already missed three runs."""
    path = write(tmp_path, [entry()])
    out = schedules.load(path, now=NOW + timedelta(hours=3))
    assert not out.is_fresh


def test_a_snapshot_with_no_timestamp_is_never_fresh(tmp_path):
    path = write(tmp_path, [entry()], taken_at="")
    assert not schedules.load(path).is_fresh


def test_the_host_is_recorded_because_it_is_the_single_point_of_failure(tmp_path):
    out = schedules.load(write(tmp_path, [entry()]), now=NOW)
    assert out.host == "OPS-DESKTOP"


def test_not_covered_collects_every_state_that_is_not_protection(tmp_path):
    jobs = [
        entry(name="ok", last_result=0),
        entry(name="attention", last_result=3),
        entry(name="never", last_run="1999-11-30T00:00:30+00:00"),
        entry(name="off", state="Disabled"),
        entry(name="killed", last_result=schedules.KILLED_BY_CONSOLE),
    ]
    out = schedules.load(write(tmp_path, jobs), now=NOW)
    names = {j.name for j in out.not_covered}
    assert names == {"never", "off", "killed"}


def test_attention_is_reported_in_its_own_column(tmp_path):
    out = schedules.load(write(tmp_path, [entry(last_result=3)]), now=NOW)
    assert len(out.needing_attention) == 1
    assert not out.not_covered


def test_counts_cover_every_state_so_none_is_hidden(tmp_path):
    out = schedules.load(write(tmp_path, [entry()]), now=NOW)
    counts = out.counts()
    for state in (schedules.OK, schedules.RUNNING, schedules.ATTENTION,
                  schedules.NEVER_RUN, schedules.DISABLED, schedules.FAILED,
                  schedules.KILLED, schedules.SOURCE_DOWN, schedules.PARTIAL,
                  schedules.UNKNOWN):
        assert state in counts
    assert counts["total"] == 1


def test_a_job_without_a_name_is_still_listed(tmp_path):
    """Dropping it would under-report the number of jobs."""
    out = schedules.load(write(tmp_path, [entry(name="")]), now=NOW)
    assert len(out.jobs) == 1


def test_non_dict_entries_are_skipped_without_losing_the_rest(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"taken_at": NOW.isoformat(),
                                "jobs": [entry(), "junk", 7]}),
                    encoding="utf-8")
    assert len(schedules.load(path, now=NOW).jobs) == 1


# --- every state has a pill, or the page renders unstyled -------------------

@pytest.mark.parametrize("state", [
    schedules.OK, schedules.RUNNING, schedules.ATTENTION, schedules.NEVER_RUN,
    schedules.DISABLED, schedules.FAILED, schedules.KILLED,
    schedules.SOURCE_DOWN, schedules.PARTIAL, schedules.UNKNOWN])
def test_every_state_maps_to_a_pill_class(state):
    job = schedules.Job(name="x", state=state, reason="")
    assert job.pill.startswith("pill-")


def test_no_state_emits_a_verdict_about_a_person():
    """These are machines. Nothing here may read as a judgement of work."""
    for code in list(schedules.EXIT_MEANING) + [schedules.KILLED_BY_CONSOLE]:
        reason = schedules.classify(entry(last_result=code)).reason
        assert "PASS" not in reason and "FAIL" not in reason
