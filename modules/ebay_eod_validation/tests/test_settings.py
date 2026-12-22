"""The approved-configuration loader.

The point of these tests is D7 and requirement 6: the reporting cutoff is a
business value that decides whether somebody's work was reported in time, so it
must come from an approved file and the job must STOP rather than invent one.
A test here that merely checked "17:55" would miss the whole risk.
"""
from __future__ import annotations

import json
from datetime import time

import pytest

from collector import settings


def write(tmp_path, cfg) -> object:
    p = tmp_path / "ebay_pilot.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return p


def approved(value="17:55", **over):
    entry = {"value": value, "approved_by": "requesting user, 2026-12-04",
             "approved_at": "2026-12-04", "effective_from": "2026-12-04"}
    entry.update(over)
    return {"eod_reporting_cutoff": entry,
            "eod_submission_deadline": {"value": "15:00", "authority": "MD-064"}}


# --- the committed configuration ---------------------------------------------------------------

def test_the_committed_config_is_approved_and_reads_1755():
    assert settings.reporting_cutoff_time() == time(17, 55)


def test_the_committed_config_names_who_approved_it_and_when():
    d = settings.describe()
    assert d["reporting_cutoff"] == "17:55"
    assert d["approved_at"] == "2026-12-04"
    assert d["effective_from"] == "2026-12-04"
    assert d["approved_by"]


def test_the_committed_config_does_not_claim_to_own_the_task_deadline():
    """Requirement 3: the deadline is the task's, not ours."""
    assert settings.describe()["task_deadline_source"] == "each task's own due_at"


def test_the_15_00_submission_deadline_is_preserved_as_external():
    """Requirement 5: preserved and attributed, not restated as our own rule."""
    d = settings.describe()
    assert d["eod_submission_deadline"] == "15:00"
    assert d["eod_submission_authority"] == "MD-064"


# --- it refuses rather than guesses ------------------------------------------------------------

def test_a_missing_config_is_refused_not_defaulted(tmp_path):
    with pytest.raises(settings.ConfigError, match="will not guess"):
        settings.reporting_cutoff_time(tmp_path / "absent.json")


def test_an_unapproved_value_is_refused(tmp_path):
    """The exact failure that put 17:50 into production: a value nobody signed."""
    p = write(tmp_path, approved(value="17:50", approved_by=None))
    with pytest.raises(settings.ConfigError, match="not approved"):
        settings.reporting_cutoff_time(p)


def test_a_value_approved_by_nobody_at_no_date_is_refused(tmp_path):
    p = write(tmp_path, approved(approved_at=None))
    with pytest.raises(settings.ConfigError, match="not approved"):
        settings.reporting_cutoff_time(p)


def test_a_missing_block_is_refused(tmp_path):
    p = write(tmp_path, {"timezone": "Asia/Colombo"})
    with pytest.raises(settings.ConfigError, match="no 'eod_reporting_cutoff' block"):
        settings.reporting_cutoff_time(p)


@pytest.mark.parametrize("bad", ["", "7pm", "17:5:5", "1755", None, 1755])
def test_an_unparseable_time_is_refused(tmp_path, bad):
    p = write(tmp_path, approved(value=bad))
    with pytest.raises(settings.ConfigError):
        settings.reporting_cutoff_time(p)


def test_broken_json_is_refused_with_the_path_named(tmp_path):
    p = tmp_path / "ebay_pilot.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(settings.ConfigError, match="not valid JSON"):
        settings.reporting_cutoff_time(p)


# --- the cutoff is anchored to the workday, not to "now" ---------------------------------------

def test_the_cutoff_is_anchored_to_the_workday_being_reported():
    """This is what makes a rerun of an old workday reproducible: the line does
    not move to wherever the clock happens to be when the rerun happens."""
    at = settings.reporting_cutoff_at("2026-12-03")
    assert (at.year, at.month, at.day, at.hour, at.minute) == (2026, 12, 3, 17, 55)
    assert at.utcoffset().total_seconds() == 5.5 * 3600


def test_two_workdays_get_their_own_cutoffs():
    a = settings.reporting_cutoff_at("2026-12-03")
    b = settings.reporting_cutoff_at("2026-12-04")
    assert b - a == __import__("datetime").timedelta(days=1)
