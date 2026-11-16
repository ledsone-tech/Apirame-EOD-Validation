"""F-10: a source failure must never be reported as employee silence."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import feed_health as fh           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=SL)


def row(**over):
    base = {
        "staff_id": 136, "read_state": "OK",
        "last_read_status": "OK UPDATE@A REF@C RIGHT@O",
        "last_read_at": (NOW - timedelta(minutes=5)).isoformat(),
        "last_ok_at": (NOW - timedelta(minutes=5)).isoformat(),
        "down_since": None, "key_ok": True,
    }
    base.update(over)
    return base


def classify(**over):
    return fh.classify_row(row(**over), now=NOW, stale_minutes=90)


# --- the states -----------------------------------------------------------

def test_a_recently_read_feed_is_ok():
    h = classify()
    assert h.state == fh.OK
    assert not h.blocks_green()


def test_loading_is_a_source_failure_not_an_employee_one():
    """The exact live symptom: read_state LOADING with a retry count."""
    h = classify(read_state="LOADING",
                 last_read_status="LOADING 1/3 (retried)")
    assert h.state == fh.SOURCE_UNAVAILABLE
    assert h.blocks_green()


def test_the_upstream_message_is_preserved_verbatim():
    """The message is the evidence that this was a source fault."""
    h = classify(read_state="LOADING",
                 last_read_status="LOADING 2/3 (retried)")
    assert "LOADING 2/3 (retried)" in h.detail


@pytest.mark.parametrize("state", ["ERROR", "DOWN", "DENIED", "FAILED"])
def test_every_unreadable_state_blocks_green(state):
    assert classify(read_state=state).blocks_green()


def test_a_rejected_feed_key_is_unavailable_whatever_the_read_state():
    h = classify(key_ok=False)
    assert h.state == fh.SOURCE_UNAVAILABLE
    assert "key rejected" in h.detail


def test_an_unknown_read_state_is_not_quietly_treated_as_ok():
    h = classify(read_state="SOMETHING_NEW")
    assert h.state == fh.SOURCE_UNKNOWN
    assert h.blocks_green()


def test_ok_without_a_successful_read_is_not_ok():
    """mywork_sheet_state said OK but has never actually read the sheet."""
    h = classify(last_ok_at=None)
    assert h.state == fh.SOURCE_UNKNOWN


# --- staleness ------------------------------------------------------------

def test_a_feed_whose_last_good_read_is_old_is_unavailable():
    h = classify(last_ok_at=(NOW - timedelta(minutes=400)).isoformat())
    assert h.state == fh.SOURCE_UNAVAILABLE
    assert "400 minutes ago" in h.detail


def test_a_feed_just_inside_the_threshold_is_still_ok():
    h = classify(last_ok_at=(NOW - timedelta(minutes=89)).isoformat())
    assert h.state == fh.OK


def test_the_threshold_is_exclusive_at_its_own_value():
    h = classify(last_ok_at=(NOW - timedelta(minutes=90)).isoformat())
    assert h.state == fh.OK


# --- the whole team -------------------------------------------------------

def test_a_person_the_monitor_has_never_seen_is_unknown_not_ok():
    """Silence from the monitor is not evidence of a healthy feed."""
    out = fh.classify_all([], [136, 85], now=NOW, stale_minutes=90)
    assert out[136].state == fh.SOURCE_UNKNOWN
    assert out[85].blocks_green()


def test_every_expected_person_gets_a_verdict():
    out = fh.classify_all([row(staff_id=136)], [136, 85, 122],
                          now=NOW, stale_minutes=90)
    assert sorted(out) == [85, 122, 136]


def test_loading_can_be_tolerated_when_configured():
    out = fh.classify_all(
        [row(read_state="LOADING")], [136], now=NOW, stale_minutes=90,
        treat_loading_as_unavailable=False)
    assert out[136].state == fh.OK


# --- recovery keeps its history ------------------------------------------

def test_recovery_does_not_erase_that_the_feed_was_down():
    """A snapshot keeps down_since and observed_at, so a report rebuilt
    later still shows the feed was unavailable when it was taken."""
    down = (NOW - timedelta(minutes=30)).isoformat()
    h = classify(read_state="LOADING", down_since=down)
    section = fh.snapshot_section({136: h})
    restored = fh.load_section(section)
    assert restored[136].down_since == down
    assert restored[136].observed_at == NOW.isoformat()
    assert restored[136].blocks_green()


def test_a_snapshot_with_no_feed_block_cannot_certify_a_feed_as_healthy():
    """An old snapshot predates this module. It must not imply OK."""
    restored = fh.load_section(None)
    assert restored == {}
    assert fh.unknown(136).state == fh.SOURCE_UNKNOWN
    assert fh.unknown(136).blocks_green()


# --- incidents are addressed to the technical owner -----------------------

def test_incidents_list_only_broken_feeds_and_tag_them_as_source_faults():
    health = {
        136: fh.FeedHealth(136, fh.OK, "fine"),
        122: fh.FeedHealth(122, fh.SOURCE_UNAVAILABLE, "LOADING 1/3"),
    }
    out = fh.incidents(health, {136: "Utharsika", 122: "Abinaya"})
    assert [i.staff_id for i in out] == [122]
    assert out[0].person == "Abinaya"
    assert "SOURCE_NOT_EMPLOYEE" in out[0].tags
    assert "F-10" in out[0].tags


def test_the_sql_in_this_module_matches_the_documented_query_file():
    """The module's SQL and task_grain_queries.sql must not drift."""
    doc = (ROOT / "04_Build" / "collector"
           / "task_grain_queries.sql").read_text(encoding="utf-8")

    def norm(s):
        lines = [ln.split("--")[0].rstrip() for ln in s.splitlines()]
        return " ".join(" ".join(lines).split())

    assert norm(fh.FEED_HEALTH_SQL) in norm(doc)
