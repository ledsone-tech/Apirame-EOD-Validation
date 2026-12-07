"""The 1750 reconciliation checkpoint: configured, and refused until approved.

TC11 asks that the checkpoint run at the right time in Asia/Colombo. The
prior question D7 asks is *whose* time it is. A management-controlled minute
must come from the approved configuration, so these tests pin the one
behaviour that makes that true: an unapproved time is refused, not assumed.
"""
from __future__ import annotations

import json
from datetime import time
from pathlib import Path

import pytest

from collector import checkpoints


BASE = {
    "timezone": "Asia/Colombo",
    "assignment_checkpoint": "09:00",
    "eod_checkpoint": "15:00",
    "windows": {
        "work_date_morning_cutoff": "12:00",
        "task_history_lookback_days": 30,
        "recent_engine_output_lookback_days": 7,
    },
}


def _write(tmp_path: Path, recon: dict | None) -> Path:
    raw = dict(BASE)
    if recon is not None:
        raw["reconciliation_checkpoint"] = recon
    p = tmp_path / "pilot.json"
    p.write_text(json.dumps(raw), encoding="utf-8")
    return p


def test_absent_block_is_not_an_error(tmp_path):
    """Every config predating this feature must still load."""
    cfg = checkpoints.load(_write(tmp_path, None))
    assert cfg.reconciliation_cutoff is None
    assert cfg.reconciliation_approved is False
    assert cfg.cutoff_for("0900") == time(9, 0)
    assert cfg.cutoff_for("1500") == time(15, 0)


def test_absent_block_refuses_1750(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, None))
    with pytest.raises(checkpoints.CheckpointConfigError, match="no "):
        cfg.cutoff_for("1745")


def test_unapproved_time_is_refused_not_assumed(tmp_path):
    """The whole point: the time is present, and still refused."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "approved_by": None, "approved_at": None}))
    assert cfg.reconciliation_cutoff == time(17, 45)
    assert cfg.reconciliation_approved is False
    with pytest.raises(checkpoints.CheckpointConfigError) as exc:
        cfg.cutoff_for("1745")
    # the refusal has to name what is missing, or nobody can fix it
    assert "approved_by" in str(exc.value)
    assert "17:45" in str(exc.value)


@pytest.mark.parametrize("by,at", [
    ("Suman", None), (None, "2026-11-25"), ("", ""), ("  ", "2026-11-25"),
])
def test_half_an_approval_is_no_approval(tmp_path, by, at):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:50", "approved_by": by, "approved_at": at}))
    assert cfg.reconciliation_approved is False
    with pytest.raises(checkpoints.CheckpointConfigError):
        cfg.cutoff_for("1745")


def test_approved_time_is_returned(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:50", "approved_by": "Suman",
        "approved_at": "2026-11-25"}))
    assert cfg.reconciliation_approved is True
    assert cfg.cutoff_for("1745") == time(17, 50)
    assert "Suman" in cfg.reconciliation_detail


def test_name_survives_a_moved_minute(tmp_path):
    """`1745` is the checkpoint's name, not its time - as with 0900/1500."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "18:15", "approved_by": "Suman",
        "approved_at": "2026-11-25"}))
    assert cfg.cutoff_for("1745") == time(18, 15)


def test_must_be_after_the_eod_deadline(tmp_path):
    """It reconciles what the EOD checkpoint already measured."""
    with pytest.raises(checkpoints.CheckpointConfigError, match="must be after"):
        checkpoints.load(_write(tmp_path, {
            "time": "14:00", "approved_by": "Suman",
            "approved_at": "2026-11-25"}))


def test_equal_to_the_eod_deadline_is_refused(tmp_path):
    with pytest.raises(checkpoints.CheckpointConfigError, match="must be after"):
        checkpoints.load(_write(tmp_path, {
            "time": "15:00", "approved_by": "Suman",
            "approved_at": "2026-11-25"}))


def test_bad_shape_is_refused(tmp_path):
    with pytest.raises(checkpoints.CheckpointConfigError, match="JSON object"):
        checkpoints.load(_write(tmp_path, "17:45"))


def test_missing_time_is_refused(tmp_path):
    with pytest.raises(checkpoints.CheckpointConfigError, match="time"):
        checkpoints.load(_write(tmp_path, {"approved_by": "Suman"}))


def test_unknown_checkpoint_names_the_three(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, None))
    with pytest.raises(checkpoints.CheckpointConfigError, match="1745"):
        cfg.cutoff_for("2000")


def test_as_dict_carries_the_approval_state(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "approved_by": None, "approved_at": None}))
    d = cfg.as_dict()
    assert d["reconciliation_checkpoint"] == "17:45"
    assert d["reconciliation_approved"] is False


def test_the_live_repository_config_is_the_approved_1745():
    """Guards the shipped file against drift from the recorded approval.

    History, because each value here was approved by somebody and the
    file is the only record: the account owner approved 17:50 on
    2026-11-25 (superseded); Apirame approved cutoff 17:45 with the
    trigger at 17:55 later the same day (superseded); the requesting user
    instructed 17:15 on 2026-12-04, and because `load` refuses a trigger
    earlier than its cutoff, BOTH moved to 17:15. If somebody edits
    either value or clears an approval field, this fails.
    """
    cfg = checkpoints.load(
        Path(__file__).resolve().parents[2] / "config" / "team18_pilot.json")
    assert cfg.reconciliation_cutoff == time(17, 15)
    assert cfg.reconciliation_run_at == time(17, 15)
    assert cfg.reconciliation_approved is True
    assert cfg.cutoff_for("1745") == time(17, 15)
    #: Apirame approved 17:45 and was never asked about 17:15, so the
    #: detail must NOT still credit them with this time.
    assert "2026-12-04" in cfg.reconciliation_detail
    assert "Apirame" not in cfg.reconciliation_detail


def test_the_trigger_avoids_the_publisher_minute():
    """The trigger must not SHARE A MINUTE with another Sheets job.

    Measured on this machine 2026-12-04: Team18_Central_Queue_Publisher_1745
    triggers at 17:45 AND 17:25, DM_Dashboard_EOD_1755 at 17:55 and 17:25,
    eBay_EOD_Validation_1745 at 17:55. The Sheets quota counts requests per
    minute per user - the contention that broke a 09:00 checkpoint on
    2026-11-19 - so this trigger is kept clear of all of them.

    What this does NOT assert: that the run never OVERLAPS them. Measured
    on the first 17:15 run, five teams of A+A2 took 6m37s (17:15:01 ->
    17:21:38), finishing about three minutes clear of 17:25 - but the
    margin is thin, and one more team or one retrying phase puts the tail
    inside it. That cost is recorded in team18_pilot.json
    `_cost_of_the_earlier_cutoff` and absorbed by the bounded backoff in
    config/ph_morning_run.json; a test cannot fix a schedule.
    """
    cfg = checkpoints.load(
        Path(__file__).resolve().parents[2] / "config" / "team18_pilot.json")
    assert cfg.reconciliation_run_at not in (
        time(17, 25), time(17, 45), time(17, 55))
    #: Equal is allowed and is the current value; EARLIER is refused by
    #: `load` itself (test_a_trigger_before_the_cutoff_is_refused).
    assert cfg.reconciliation_run_at >= cfg.reconciliation_cutoff


def test_a_trigger_before_the_cutoff_is_refused(tmp_path):
    with pytest.raises(checkpoints.CheckpointConfigError,
                       match="before its cutoff"):
        checkpoints.load(_write(tmp_path, {
            "time": "17:45", "run_at": "17:30",
            "approved_by": "Apirame", "approved_at": "2026-11-25"}))


def test_run_at_may_equal_the_cutoff(tmp_path):
    """Allowed: the collision guard is advisory, the ordering is not."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "run_at": "17:45",
        "approved_by": "Apirame", "approved_at": "2026-11-25"}))
    assert cfg.reconciliation_run_at == time(17, 45)


def test_run_at_is_optional_and_falls_back_to_the_cutoff(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "approved_by": "Apirame",
        "approved_at": "2026-11-25"}))
    assert cfg.reconciliation_run_at is None
    assert cfg.cutoff_for("1745") == time(17, 45)


def test_management_signoff_is_recorded_as_pending():
    """The requester authorised the operational change; Suman has not
    signed off, and the brief said not to represent one as the other.

    Apirame authorised 17:45/17:55 on 2026-11-25; the requesting user
    authorised 17:15 on 2026-12-04. Whoever the current approver is, two
    things must hold: the field names a real person who asked for the
    current value, and management sign-off is still PENDING.
    """
    import json
    raw = json.loads((Path(__file__).resolve().parents[2] / "config"
                      / "team18_pilot.json").read_text(encoding="utf-8"))
    recon = raw["reconciliation_checkpoint"]
    assert recon["approved_by"].strip()
    assert recon["approved_at"].strip()
    assert recon["management_signoff"] == "PENDING"
    #: The named approver must not be someone who approved a DIFFERENT
    #: time. Apirame approved 17:45; crediting them with 17:15 would be
    #: the one thing the brief forbade.
    if recon["time"] != "17:45":
        assert "Apirame" not in recon["approved_by"]
    #: Every superseded value stays on the record.
    assert "17:45" in recon["_approval_history"]
    assert "17:50" in recon["_approval_history"]


def test_clearing_an_approval_field_withdraws_it(tmp_path):
    """Withdrawal has to work, or the approval is not revocable."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:50", "approved_by": "Account owner",
        "approved_at": ""}))
    assert cfg.reconciliation_approved is False
    with pytest.raises(checkpoints.CheckpointConfigError):
        cfg.cutoff_for("1745")
