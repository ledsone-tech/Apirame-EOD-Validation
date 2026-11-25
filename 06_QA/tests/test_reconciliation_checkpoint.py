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
        cfg.cutoff_for("1750")


def test_unapproved_time_is_refused_not_assumed(tmp_path):
    """The whole point: the time is present, and still refused."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "approved_by": None, "approved_at": None}))
    assert cfg.reconciliation_cutoff == time(17, 45)
    assert cfg.reconciliation_approved is False
    with pytest.raises(checkpoints.CheckpointConfigError) as exc:
        cfg.cutoff_for("1750")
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
        cfg.cutoff_for("1750")


def test_approved_time_is_returned(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:50", "approved_by": "Suman",
        "approved_at": "2026-11-25"}))
    assert cfg.reconciliation_approved is True
    assert cfg.cutoff_for("1750") == time(17, 50)
    assert "Suman" in cfg.reconciliation_detail


def test_name_survives_a_moved_minute(tmp_path):
    """`1750` is the checkpoint's name, not its time - as with 0900/1500."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "18:15", "approved_by": "Suman",
        "approved_at": "2026-11-25"}))
    assert cfg.cutoff_for("1750") == time(18, 15)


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
    with pytest.raises(checkpoints.CheckpointConfigError, match="1750"):
        cfg.cutoff_for("2000")


def test_as_dict_carries_the_approval_state(tmp_path):
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:45", "approved_by": None, "approved_at": None}))
    d = cfg.as_dict()
    assert d["reconciliation_checkpoint"] == "17:45"
    assert d["reconciliation_approved"] is False


def test_the_live_repository_config_is_the_approved_1750():
    """Guards the shipped file against drift from the recorded approval.

    17:50 was approved by the account owner on 2026-11-25, in place of the
    requested 17:45, so that this run does not share a minute with
    Team18_Central_Queue_Publisher_1745. If somebody edits the time back to
    17:45 or clears an approval field, this fails.
    """
    cfg = checkpoints.load(
        Path(__file__).resolve().parents[2] / "config" / "team18_pilot.json")
    assert cfg.reconciliation_cutoff == time(17, 50)
    assert cfg.reconciliation_approved is True
    assert cfg.cutoff_for("1750") == time(17, 50)


def test_the_approved_time_does_not_collide_with_the_publisher():
    """17:45 is the Central Queue publisher's minute and must stay its own.

    Both jobs read Google Sheets, whose quota counts requests per minute
    per user, so sharing a minute is the contention that broke a 09:00
    checkpoint on 2026-11-19.
    """
    cfg = checkpoints.load(
        Path(__file__).resolve().parents[2] / "config" / "team18_pilot.json")
    assert cfg.reconciliation_cutoff != time(17, 45)


def test_clearing_an_approval_field_withdraws_it(tmp_path):
    """Withdrawal has to work, or the approval is not revocable."""
    cfg = checkpoints.load(_write(tmp_path, {
        "time": "17:50", "approved_by": "Account owner",
        "approved_at": ""}))
    assert cfg.reconciliation_approved is False
    with pytest.raises(checkpoints.CheckpointConfigError):
        cfg.cutoff_for("1750")
