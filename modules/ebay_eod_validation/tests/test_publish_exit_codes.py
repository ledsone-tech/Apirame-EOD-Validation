"""The scheduler's contract with the publisher: what each exit code means.

An exit code the runner does not recognise becomes an unexplained scheduler
failure, which is exactly how the 2026-12-07 429 looked from the outside -
`eBay_EOD_Validation_1745` showed "Last Result: 1" and nothing said the sheet
had been left untouched on purpose. These tests keep `collector/publish.py`
and `automation/run_checkpoint.ps1` saying the same thing.
"""
from __future__ import annotations

import re
from pathlib import Path

from collector import publish as pb

RUNNER = Path(__file__).resolve().parent.parent / "automation" / "run_checkpoint.ps1"


def runner_text() -> str:
    return RUNNER.read_text(encoding="utf-8")


def test_every_code_is_distinct():
    codes = {name: getattr(pb, name) for name in dir(pb) if name.startswith("RC_")}
    assert len(set(codes.values())) == len(codes), codes


def test_the_quota_refusal_has_its_own_code_and_is_not_confused_with_a_bad_row():
    """rc=1 means 'a row was wrong'; a quota refusal is nobody's row being wrong."""
    assert pb.RC_QUOTA != pb.RC_REFUSED
    assert pb.RC_QUOTA == 5


def test_written_but_unverified_is_not_reported_as_success():
    assert pb.RC_UNVERIFIED not in (pb.RC_OK,)
    assert pb.RC_UNVERIFIED == 6


def test_an_overlapping_run_has_its_own_code():
    assert pb.RC_BUSY == 7


def test_running_before_the_checkpoint_is_not_a_missing_snapshot():
    """rc=3 means the baseline is gone; rc=8 means it is not due yet."""
    assert pb.RC_TOO_EARLY == 8
    assert pb.RC_TOO_EARLY != pb.RC_NO_SNAPSHOT


def test_the_checkpoint_clock_is_anchored_to_the_workday_being_published():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sl = ZoneInfo("Asia/Colombo")
    assert pb.before_checkpoint(
        "2026-12-08", now=datetime(2026, 12, 8, 8, 34, tzinfo=sl))
    assert not pb.before_checkpoint(
        "2026-12-08", now=datetime(2026, 12, 8, 11, 30, tzinfo=sl))
    # republishing an old workday is never "too early"
    assert not pb.before_checkpoint(
        "2026-12-07", now=datetime(2026, 12, 8, 8, 34, tzinfo=sl))
    assert not pb.before_checkpoint("not-a-date")


def test_the_runner_handles_every_code_the_publisher_can_return():
    text = runner_text()
    for code in (pb.RC_QUOTA, pb.RC_UNVERIFIED, pb.RC_BUSY, pb.RC_TOO_EARLY):
        assert re.search(r"\$publishCode -eq %d\b" % code, text), code


def test_the_runner_explains_the_quota_failure_in_operator_language():
    text = runner_text()
    assert "NOTHING was written" in text
    assert "60 reads a minute" in text
    assert "collector.publish --workday" in text        # the recovery command


def test_a_deliberate_skip_is_not_reported_to_the_scheduler_as_a_failure():
    """rc=7 is the lock doing its job. A red task in the scheduler would train
    an operator to ignore red tasks."""
    text = runner_text()
    busy = text.split("$publishCode -eq 7")[1]
    assert busy.split("}")[0].strip().endswith("exit 0")


def test_a_quota_failure_IS_reported_to_the_scheduler_as_a_failure():
    """The opposite case: losing a day's report must show up as red."""
    text = runner_text()
    block = text.split("$publishCode -eq 5")[1].split("$publishCode -eq 6")[0]
    assert "exit 5" in block


def test_the_runner_stays_ascii_for_powershell_51():
    """A non-ASCII byte in a BOM-less .ps1 is a parse error on 5.1."""
    RUNNER.read_bytes().decode("ascii")
