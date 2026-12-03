"""The bounded sweep-back for late PH Dashboard work cards.

Why it exists, measured read-only on 2026-12-01 over all 4,839 register
rows: 44 cards were filed the day AFTER their work date and **41 of those
after 09:00**, so the single morning read missed them and nothing ever
looked at a closed date again. Theepana's four cards for 2026-11-30 were
filed at 10:07 on 12-01, 24 minutes after the run that judged that date.

These tests pin the four ways a sweep could do harm: writing an older
date's rows into tabs that report one date, blanking a date when its
sources fail, changing the 15-00 tab's scope, and appending a second copy
of a card it has already seen.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import run_three_source_checkpoint as runner            # noqa: E402
from collector import three_source_report as tsr        # noqa: E402

TAB = tsr.EOD_SUMMARY.title


def _args(checkpoint="1745"):
    return types.SimpleNamespace(checkpoint=checkpoint, date=None,
                                 force=False)


def _row(work_date, staff, rid):
    r = [""] * len(tsr.EOD_SUMMARY_CARD_HEADERS)
    r[0] = tsr.eod_card_key(work_date, staff, rid)
    r[1] = work_date
    return r


def _fake_older(monkeypatch, by_date, fatal_dates=(), raises=()):
    """Substitute collect/build_blocks so no source is touched."""
    seen = []

    def fake_collect(cfg, checkpoint, *, work_date=None, force=False):
        seen.append(work_date)
        if work_date in raises:
            raise RuntimeError("connection to server failed")
        if work_date in fatal_dates:
            return {"work_date": work_date, "fatal": "register down"}
        return {"work_date": work_date}

    def fake_build(collected):
        d = collected["work_date"]
        return {TAB: list(by_date.get(d, [])),
                runner.EOD_PER_EMPLOYEE: [["per-employee", d]]}

    monkeypatch.setattr(runner, "collect", fake_collect)
    monkeypatch.setattr(runner, "build_blocks", fake_build)
    return seen


# -- the happy path ------------------------------------------------------

def test_a_late_card_from_an_older_date_reaches_the_tab(monkeypatch):
    older = [_row("2026-11-27", 79, 5131), _row("2026-11-27", 79, 5132)]
    _fake_older(monkeypatch, {"2026-11-27": older})
    blocks = {TAB: [_row("2026-11-30", 136, 5200)]}
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"}, blocks)
    keys = [r[0] for r in out[TAB]]
    assert "2026-11-27:79:5131" in keys
    assert "2026-11-30:136:5200" in keys, "the primary date must survive"
    assert len(keys) == 3


def test_the_depth_is_configuration_not_a_constant(monkeypatch):
    """D7: no new hard-coded business value. Two configured days must
    reach two older dates."""
    seen = _fake_older(monkeypatch, {})
    runner._sweep_back({"eod_sweep_back_days": 2}, _args(),
                       {"work_date": "2026-12-01"}, {TAB: []})
    assert len(seen) == 2, seen
    assert seen[0] != seen[1]


def test_zero_days_disables_it(monkeypatch):
    seen = _fake_older(monkeypatch, {})
    runner._sweep_back({"eod_sweep_back_days": 0}, _args(),
                       {"work_date": "2026-12-01"}, {TAB: []})
    assert seen == []


def test_only_the_1745_checkpoint_sweeps(monkeypatch):
    """The 09:00 assignment snapshot is a reading of one moment; sweeping
    older dates into it would be meaningless."""
    seen = _fake_older(monkeypatch, {})
    runner._sweep_back({"eod_sweep_back_days": 1}, _args("0900"),
                       {"work_date": "2026-12-01"}, {TAB: []})
    assert seen == []


# -- the four ways it could do harm -------------------------------------

def test_only_the_eod_summary_block_is_extended(monkeypatch):
    """The other tabs report ONE date. An older date's rows in the task
    detail or escalations tab would be a wrong answer, not extra data."""
    _fake_older(monkeypatch, {"2026-11-27": [_row("2026-11-27", 79, 1)]})
    blocks = {TAB: [], "Three-Source Task Detail": ["kept"],
              "Three-Source Escalations": ["kept too"]}
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"}, blocks)
    assert out["Three-Source Task Detail"] == ["kept"]
    assert out["Three-Source Escalations"] == ["kept too"]


def test_the_1500_tabs_scope_is_not_widened(monkeypatch):
    """`write_eod_to_1500_tab` merges one work date and asserts every
    other date it held is unchanged. Handing it a second date would
    change that tab's behaviour, which is out of scope."""
    _fake_older(monkeypatch, {"2026-11-27": [_row("2026-11-27", 79, 1)]})
    primary = [["per-employee", "2026-11-30"]]
    blocks = {TAB: [], runner.EOD_PER_EMPLOYEE: list(primary)}
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"}, blocks)
    assert out[runner.EOD_PER_EMPLOYEE] == primary


def test_a_failed_older_read_contributes_nothing_and_blanks_nothing(
        monkeypatch):
    """A source that did not answer has no rows, and no rows is not zero
    rows. The tab must keep what it already had for that date."""
    _fake_older(monkeypatch, {"2026-11-27": [_row("2026-11-27", 79, 1)]},
                fatal_dates=("2026-11-27",))
    primary = [_row("2026-11-30", 136, 5200)]
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"},
                             {TAB: list(primary)})
    assert out[TAB] == primary


def test_an_exception_in_an_older_read_does_not_lose_the_primary_date(
        monkeypatch):
    _fake_older(monkeypatch, {}, raises=("2026-11-27",))
    primary = [_row("2026-11-30", 136, 5200)]
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"},
                             {TAB: list(primary)})
    assert out[TAB] == primary


def test_a_card_already_on_the_tab_is_upserted_not_duplicated(monkeypatch):
    """The sweep re-reads a date it has already reported, so the same
    cards come back every morning. `Card Key` carries the register's row
    id, so `merge_rows` updates them in place - this test pins that the
    keys collide rather than the rows multiplying."""
    from collector import three_source_writer as tsw
    older = [_row("2026-11-27", 79, 5131)]
    _fake_older(monkeypatch, {"2026-11-27": older})
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"}, {TAB: []})
    existing = list(out[TAB])

    # a second morning: the same swept row arrives again
    merged, appended, updated = tsw.merge_rows(
        existing, list(out[TAB]), tsr.EOD_SUMMARY.key_index,
        sort_index=tsr.EOD_SUMMARY.newest_first_index)
    assert appended == 0, "a re-swept card was appended a second time"
    assert len(merged) == len(existing)


def test_the_work_date_on_a_swept_row_is_its_own(monkeypatch):
    """Preserve original work dates: a card swept from an older date must
    not be restamped with the date of the run that found it."""
    _fake_older(monkeypatch, {"2026-11-27": [_row("2026-11-27", 79, 5131)]})
    out = runner._sweep_back({"eod_sweep_back_days": 1}, _args(),
                             {"work_date": "2026-11-30"}, {TAB: []})
    swept = [r for r in out[TAB] if r[0].endswith(":5131")][0]
    assert swept[1] == "2026-11-27"
