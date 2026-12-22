"""A baseline must be the board at its checkpoint, or say that it is not.

The incident: both eBay scheduled jobs carry `StartWhenAvailable: True`, so a
trigger missed while the PC is off fires when it next comes up. On 2026-12-07
the morning job ran at **08:34**, froze the "11:30" baseline from a board of 39
carried-over tasks with nothing assigned yet, and - correctly, by the
write-once rule - refused to let the real 11:30 run replace it. The evening
then reported 29 tasks as LATE ADDED, nine of which were on the board by 11:30.

Two guards are tested here: an early capture is not frozen at all, and a
baseline that is not its checkpoint's says so in every label it produces.
"""
from __future__ import annotations

import json

import pytest

from collector import baseline as bl
from collector import publish as pb

WORKDAY = "2026-12-07"


def snapshot(captured, tasks=(1, 2, 3)):
    return {
        "workday": WORKDAY,
        "captured_at_colombo": "%sT%s+05:30" % (WORKDAY, captured),
        "tasks": [{"id": t, "assignee_name": "Ada", "state": "NOT_STARTED",
                   "created_at": "2026-10-01T00:00:00Z",
                   "work_type": "OPTIMIZATION", "carry_count": 3,
                   "original_workday": "2026-10-01"} for t in tasks],
    }


# --- the configured checkpoint -----------------------------------------------------------------

def test_the_checkpoint_comes_from_the_approved_config():
    assert bl.checkpoint_time().strftime("%H:%M") == "11:30"


def test_an_unreadable_config_falls_back_rather_than_stopping_a_collection():
    """The snapshot is the irreplaceable part; a config problem must not lose it."""
    assert bl.checkpoint_time("no/such/config.json").strftime("%H:%M") == "11:30"


# --- drift, computed and not stored -------------------------------------------------------------

def test_the_real_incident_capture_is_measured_as_175_minutes_early():
    assert bl.drift_minutes(snapshot("08:34:14")) == pytest.approx(-175.8, abs=0.2)


def test_a_capture_at_the_checkpoint_has_no_drift_worth_naming():
    assert abs(bl.drift_minutes(snapshot("11:30:04"))) < 1
    assert not bl.is_off_checkpoint(snapshot("11:30:04"))


def test_a_few_minutes_either_way_is_still_the_checkpoints_own_run():
    for moment in ("11:18:00", "11:30:00", "11:42:00"):
        assert not bl.is_off_checkpoint(snapshot(moment)), moment


def test_well_outside_the_grace_is_off_checkpoint_in_both_directions():
    assert bl.is_off_checkpoint(snapshot("08:34:14"))      # the incident
    assert bl.is_off_checkpoint(snapshot("15:47:00"))      # a late catch-up


def test_a_capture_instant_that_cannot_be_read_is_not_guessed_at():
    """A guess here would decide whether a baseline gets frozen."""
    assert bl.drift_minutes({"workday": WORKDAY}) is None
    assert bl.drift_minutes({"workday": WORKDAY,
                             "captured_at_colombo": "not a timestamp"}) is None
    assert not bl.is_off_checkpoint({"workday": WORKDAY})


# --- freezing ------------------------------------------------------------------------------------

def test_an_early_capture_is_REFUSED_so_the_real_run_still_owns_the_baseline(tmp_path):
    with pytest.raises(bl.TooEarly) as caught:
        bl.freeze(tmp_path, snapshot("08:34:14"))
    message = str(caught.value)
    assert "08:34:14" in message and "175 minutes BEFORE" in message
    assert "late addition" in message            # says what the harm would be
    assert not bl.path(tmp_path).exists()        # and wrote nothing


def test_the_checkpoints_own_run_freezes_normally(tmp_path):
    record = bl.freeze(tmp_path, snapshot("11:30:04"))
    assert bl.path(tmp_path).exists()
    assert record["off_checkpoint"] is False
    assert record["checkpoint_time"] == "11:30"
    assert record["captured_minutes_from_checkpoint"] == pytest.approx(0.1, abs=0.2)


def test_a_LATE_capture_is_still_frozen_because_no_later_run_is_coming(tmp_path):
    """Refusing here would cost the day its report; marking it keeps it honest."""
    record = bl.freeze(tmp_path, snapshot("15:47:00"))
    assert bl.path(tmp_path).exists()
    assert record["off_checkpoint"] is True
    assert record["captured_minutes_from_checkpoint"] == pytest.approx(257.0, abs=0.2)


def test_the_write_once_rule_is_untouched(tmp_path):
    bl.freeze(tmp_path, snapshot("11:30:04"))
    with pytest.raises(FileExistsError, match="never overwritten"):
        bl.freeze(tmp_path, snapshot("11:35:00"))


def test_the_early_refusal_happens_before_the_overwrite_check(tmp_path):
    """An early rerun must not report 'already frozen' and hide the real reason."""
    bl.freeze(tmp_path, snapshot("11:30:04"))
    with pytest.raises(FileExistsError):
        bl.freeze(tmp_path, snapshot("08:34:00"))
    # ... but with no baseline present, the early capture names its own problem
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(bl.TooEarly):
        bl.freeze(other, snapshot("08:34:00"))


def test_a_file_frozen_before_this_rule_existed_is_read_without_being_rewritten(tmp_path):
    """Historical evidence is not edited: the fact is computed on read."""
    old = {"workday": WORKDAY, "checkpoint": "1130",
           "captured_at_colombo": "2026-12-07T08:34:14.550858+05:30",
           "frozen_at_colombo": "2026-12-07T08:34:19.242155+05:30",
           "task_ids": [1], "classification": {"1": "CARRIED"},
           "morning_state": {}, "assignment_reasons": {}}
    bl.path(tmp_path).write_text(json.dumps(old), encoding="utf-8")
    loaded = bl.load(tmp_path)
    assert "off_checkpoint" not in loaded          # untouched on disk
    assert bl.is_off_checkpoint(loaded)            # and still read honestly
    assert json.loads(bl.path(tmp_path).read_text(encoding="utf-8")) == old


def test_a_record_that_states_its_own_verdict_is_believed():
    assert not bl.is_off_checkpoint(
        {"workday": WORKDAY, "captured_at_colombo": "2026-12-07T08:34:14+05:30",
         "off_checkpoint": False})


# --- what the sheet is told ---------------------------------------------------------------------

def frozen_at(captured):
    return {"workday": WORKDAY,
            "captured_at_colombo": "%sT%s+05:30" % (WORKDAY, captured),
            "task_ids": [1], "classification": {"1": "CARRIED"},
            "morning_state": {}, "assignment_reasons": {}}


def test_an_on_checkpoint_baseline_still_says_LATE_ADDED():
    assert pb.labels(frozen_at("11:30:04"))["LATE_ADDED"] == "LATE ADDED"


def test_an_off_checkpoint_baseline_names_the_instant_tasks_are_late_against():
    """"LATE ADDED" is a claim about 11:30. Against an 08:34 board it is false."""
    assert pb.labels(frozen_at("08:34:14"))["LATE_ADDED"] == (
        "ADDED AFTER THE 08:34 BASELINE")


def test_relabelling_changes_no_count_and_no_other_label():
    on = pb.labels(frozen_at("11:30:04"))
    off = pb.labels(frozen_at("08:34:14"))
    assert on["CARRIED"] == off["CARRIED"] == "CARRIED OVER"
    assert on["NEW_TODAY"] == off["NEW_TODAY"] == "NEW TODAY"
    assert set(on) == set(off)


def test_the_note_explains_the_drift_in_one_sentence_for_the_sheet():
    note = bl.checkpoint_note(frozen_at("08:34:14"))
    assert "BASELINE TAKEN AT 08:34, NOT 11:30" in note
    assert "early by 175 minutes" in note
    assert "not the same as being late for 11:30" in note


def test_an_on_checkpoint_baseline_adds_no_note_at_all():
    assert bl.checkpoint_note(frozen_at("11:30:04")) == ""
