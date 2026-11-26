"""Two defects found by actually running the 25 Nov validation on the 26th.

1. The read-back cried wolf. `_same` compared what we sent to what Google
   returned as strings, so a `1.0` we sent came back as `'1'` and the tab
   was reported `PARTIAL_WRITE` with exit 5 - on 7 cells of
   `Reported Hours` whose values were in fact exactly right. A read-back
   that fails every evening on correct data is worse than no read-back,
   because a real partial write is then indistinguishable from the noise.

2. The cutoff was anchored to today instead of to the work date, so a
   `--date 2026-11-25` run on the 26th stamped `2026-11-26T17:45` - a
   time in the future - on every row of a report about the 25th, and the
   early-run guard compared today's clock with today's cutoff, demanding
   `--force` to re-read a day that had ended fifteen hours earlier.
"""
from __future__ import annotations

import sys
from datetime import date, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for sub in ("04_Build", "automation"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

from collector import three_source_writer as tsw          # noqa: E402
from collector import checkpoints                          # noqa: E402


# --- 1. the read-back comparison ------------------------------------------

def test_a_whole_float_matches_googles_integer_text():
    """The exact regression: sent 1.0, Google returned '1'."""
    assert tsw._same([["1"]], [[1.0]])


def test_every_reported_hours_value_seen_on_2026_11_25():
    sent = [[1.0], [3.0], [1.0], [6.0], [5.0], [2.0], [6.75], [0.5]]
    got = [["1"], ["3"], ["1"], ["6"], ["5"], ["2"], ["6.75"], ["0.5"]]
    assert tsw._same(got, sent)


def test_a_real_numeric_difference_still_fails():
    """Tolerance must not become blindness."""
    assert not tsw._same([["2"]], [[1.0]])
    assert not tsw._same([["6.75"]], [[6.5]])


def test_a_real_text_difference_still_fails():
    assert not tsw._same([["CLAIMED_DONE"]], [["NOT_VERIFIABLE"]])


def test_text_is_not_compared_as_a_number():
    """A register key is text and must be compared as text."""
    assert not tsw._same([["2026-11-25:PHDR-4836"]],
                         [["2026-11-25:PHDR-4835"]])


def test_blank_against_a_number_is_a_difference():
    assert not tsw._same([[""]], [[0.0]])


def test_blanks_still_match_blanks():
    assert tsw._same([[""]], [[""]])
    assert tsw._same([[None]], [[""]])


def test_non_numeric_text_that_float_would_reject_is_safe():
    for s in ("NO_PROOF", "ON_TIME", "", "nan-ish", "1,000"):
        assert tsw._same([[s]], [[s]])


def test_nan_and_infinity_are_not_silently_equal():
    """float('nan') == float('nan') is False; don't let it match by text."""
    assert not tsw._same([["nan"]], [[2.0]])
    assert not tsw._same([["inf"]], [[1.0]])


# --- 2. the cutoff anchor -------------------------------------------------

def test_at_anchors_to_the_date_it_is_given():
    """The unit underneath the fix: `at()` takes the WORK date."""
    s = checkpoints.settings(team="team18", reload=True)
    got = s.at(date(2026, 11, 25), time(17, 45))
    assert got.date() == date(2026, 11, 25)
    assert (got.hour, got.minute) == (17, 45)


def test_a_past_work_date_produces_a_past_cutoff():
    """What the early-run guard then measures: the 25th's 17:45 is gone,
    so re-reading the 25th is not 'judging a day before it ended'."""
    s = checkpoints.settings(team="team18", reload=True)
    old = s.at(date(2026, 11, 25), time(17, 45))
    new = s.at(date(2026, 11, 26), time(17, 45))
    assert old < new


def test_the_runner_anchors_the_cutoff_to_the_work_date():
    """Guards the call site itself: `now.date()` there was the defect."""
    src = (ROOT / "automation" / "run_three_source_checkpoint.py").read_text(
        encoding="utf-8")
    assert "ccfg.at(date.fromisoformat(work_date), cutoff_time)" in src
    assert "ccfg.at(now.date(), cutoff_time)" not in src
