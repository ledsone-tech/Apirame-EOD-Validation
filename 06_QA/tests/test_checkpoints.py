"""The checkpoint configuration: defaults, alternatives, and refusals.

The business rules that used to be literals in eight files now come from
`config/team18_pilot.json` through `collector.checkpoints`. Making a value
configurable is only safe if three things are true, and each has a section
below:

1. the shipped configuration reproduces exactly what the code did before,
   so no stored report changes meaning (`Defaults`);
2. a different valid value actually takes effect everywhere, rather than in
   the one place somebody remembered (`Alternatives`);
3. a wrong value is refused loudly instead of being guessed at, because a
   checkpoint that silently invented 09:00 would publish a snapshot nobody
   could reproduce (`Refusals`).

The last sections guard the rules this project exists to enforce: a source
that did not answer must not read as zero, and a task created after the
cutoff must not enter the cutoff's snapshot. Those are the two failures
that have actually happened here (2026-11-18 and BP-314501), and making the
cutoff configurable must not reopen either.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import assignment_facts as af      # noqa: E402
from collector import checkpoints as cp           # noqa: E402
from collector import feed_health as fh           # noqa: E402
from collector import late_arrivals as la         # noqa: E402
from collector import live_team18 as live         # noqa: E402
from collector import rules                       # noqa: E402
from collector import source_gate as sg           # noqa: E402
from collector import task_queue as tq            # noqa: E402

SHIPPED = ROOT / "config" / "team18_pilot.json"


def write_config(tmp_path: Path, **overrides) -> Path:
    """The shipped configuration with some values changed.

    Built from the real file rather than a hand-written stub, so a test
    cannot pass against a shape the production file does not have.
    """
    raw = json.loads(SHIPPED.read_text(encoding="utf-8"))
    windows = dict(raw["windows"])
    for key, value in overrides.items():
        if key in ("work_date_morning_cutoff", "task_history_lookback_days",
                   "recent_engine_output_lookback_days"):
            windows[key] = value
        else:
            raw[key] = value
    raw["windows"] = windows
    path = tmp_path / "team18_pilot.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


# ===========================================================================
# 1. Defaults: the shipped configuration preserves the current behaviour
# ===========================================================================

def test_the_shipped_configuration_is_the_approved_one():
    """09:00, 15:00, Asia/Colombo, 30 days. The values before this change."""
    cfg = cp.load()
    assert cfg.timezone_name == "Asia/Colombo"
    assert cfg.assignment_cutoff == time(9, 0)
    assert cfg.eod_deadline == time(15, 0)
    assert cfg.work_date_morning_cutoff == time(12, 0)
    assert cfg.task_history_lookback_days == 30
    assert cfg.recent_engine_output_lookback_days == 7


def test_every_module_that_held_a_literal_now_agrees_with_the_config():
    """One source of truth means one answer, in every module that reads it."""
    cfg = cp.load()
    assert rules.EOD_DEADLINE == cfg.eod_deadline
    assert rules.SL.key == cfg.timezone_name
    assert fh.SL.key == cfg.timezone_name
    assert live.SL.key == cfg.timezone_name
    assert tq.SL.key == cfg.timezone_name
    assert tq.load_pilot_config().windows.assignment_cutoff == \
        cfg.assignment_cutoff


def test_the_runners_take_their_checkpoint_times_from_the_config():
    """`--checkpoint 0900` must still mean 09:00, through the config."""
    import run_checkpoint
    import run_live_checkpoint

    cfg = cp.load()
    for module in (run_live_checkpoint, run_checkpoint):
        assert module.CHECKPOINTS["0900"][1] == cfg.assignment_cutoff
        assert module.CHECKPOINTS["1500"][1] == cfg.eod_deadline


def test_capture_snapshot_shares_the_deadline_and_the_morning_cutoff():
    import capture_snapshot as cap

    cfg = cp.load()
    assert cap.DEADLINE == cfg.eod_deadline
    assert cap.MORNING_CUTOFF == cfg.work_date_morning_cutoff
    assert cap.SL.key == cfg.timezone_name


# ===========================================================================
# 2. Alternatives: a different valid value genuinely takes effect
# ===========================================================================

def test_a_different_cutoff_is_read_and_used(tmp_path):
    path = write_config(tmp_path, assignment_checkpoint="09:30",
                        eod_checkpoint="16:45")
    cfg = cp.load(path)
    assert cfg.assignment_cutoff == time(9, 30)
    assert cfg.eod_deadline == time(16, 45)
    assert cfg.cutoff_for("0900") == time(9, 30)
    assert cfg.cutoff_for("1500") == time(16, 45)
    assert cfg.assignment_cutoff_hhmm == "09:30"


def test_a_different_zone_moves_the_cutoff_instant(tmp_path):
    """The cutoff is a wall-clock time in a zone, not an instant in UTC."""
    colombo = cp.load().assignment_cutoff_at(date(2026, 11, 20))
    path = write_config(tmp_path, timezone="Europe/London")
    london = cp.load(path).assignment_cutoff_at(date(2026, 11, 20))
    assert colombo.utcoffset() != london.utcoffset()
    assert colombo.timetuple()[:5] == london.timetuple()[:5]  # same 09:00
    assert colombo != london                                   # different moment


def test_a_different_lookback_reaches_the_sql(tmp_path):
    cfg = cp.load(write_config(tmp_path, task_history_lookback_days=14))
    sql = "WHERE e.at >= (DATE '2026-11-20' - INTERVAL '<LOOKBACK_DAYS> days')"
    assert cp.fill_windows(sql, cfg) == (
        "WHERE e.at >= (DATE '2026-11-20' - INTERVAL '14 days')")


def test_a_different_cutoff_and_zone_reach_the_sql(tmp_path):
    cfg = cp.load(write_config(tmp_path, assignment_checkpoint="09:30",
                               eod_checkpoint="16:00",
                               timezone="Europe/London"))
    sql = "TIME '<CUTOFF>' / TIME '<EOD_CUTOFF>' AT TIME ZONE '<TZ>'"
    assert cp.fill_windows(sql, cfg) == (
        "TIME '09:30' / TIME '16:00' AT TIME ZONE 'Europe/London'")


def test_the_generated_apps_script_follows_an_alternative_config(tmp_path,
                                                                monkeypatch):
    """Changing the JSON changes what the generator would write."""
    import generate_gs_checkpoint_config as gen

    path = write_config(tmp_path, assignment_checkpoint="10:15")
    monkeypatch.setattr(cp, "CONFIG_PATH", path)
    rendered = gen.render(cp.load(path), team_id=18)
    assert "cutoffHour: 10," in rendered
    assert "cutoffMin: 15" in rendered


# ===========================================================================
# 3. Refusals: an invalid configuration is rejected, never guessed at
# ===========================================================================

@pytest.mark.parametrize("overrides, expect", [
    ({"assignment_checkpoint": "9am"}, "HH:MM"),
    ({"assignment_checkpoint": "25:00"}, "HH:MM"),
    ({"assignment_checkpoint": "09:60"}, "HH:MM"),
    ({"assignment_checkpoint": "09:00:00"}, "HH:MM"),
    ({"assignment_checkpoint": 900}, "HH:MM"),
    ({"assignment_checkpoint": None}, "HH:MM"),
    ({"eod_checkpoint": ""}, "HH:MM"),
    ({"work_date_morning_cutoff": "noon"}, "HH:MM"),
    ({"timezone": "Mars/Olympus"}, "not a zone"),
    ({"timezone": ""}, "IANA zone"),
    ({"timezone": 5.5}, "IANA zone"),
    ({"task_history_lookback_days": 0}, "between"),
    ({"task_history_lookback_days": -1}, "between"),
    ({"task_history_lookback_days": 4000}, "between"),
    ({"task_history_lookback_days": "30"}, "whole number"),
    ({"task_history_lookback_days": 30.5}, "whole number"),
    ({"task_history_lookback_days": True}, "whole number"),
    ({"recent_engine_output_lookback_days": None}, "whole number"),
])
def test_an_invalid_value_is_refused_with_a_message_naming_it(
        tmp_path, overrides, expect):
    path = write_config(tmp_path, **overrides)
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(path)
    assert expect in str(exc.value)
    assert str(path) in str(exc.value)


def test_a_cutoff_at_or_after_the_deadline_is_refused(tmp_path):
    """The morning checkpoint reads what the EOD checkpoint then judges."""
    for assignment, eod in (("15:00", "15:00"), ("16:00", "15:00")):
        path = write_config(tmp_path, assignment_checkpoint=assignment,
                            eod_checkpoint=eod)
        with pytest.raises(cp.CheckpointConfigError) as exc:
            cp.load(path)
        assert "must be before" in str(exc.value)


@pytest.mark.parametrize("key", ["timezone", "assignment_checkpoint",
                                 "eod_checkpoint"])
def test_a_missing_top_level_key_is_refused(tmp_path, key):
    raw = json.loads(SHIPPED.read_text(encoding="utf-8"))
    raw.pop(key)
    path = tmp_path / "no_key.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(path)
    assert key in str(exc.value)


@pytest.mark.parametrize("key", ["work_date_morning_cutoff",
                                 "task_history_lookback_days",
                                 "recent_engine_output_lookback_days"])
def test_a_missing_window_key_is_refused(tmp_path, key):
    raw = json.loads(SHIPPED.read_text(encoding="utf-8"))
    raw["windows"].pop(key)
    path = tmp_path / "no_window.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(path)
    assert f"windows.{key}" in str(exc.value)


def test_a_missing_windows_block_is_refused(tmp_path):
    raw = json.loads(SHIPPED.read_text(encoding="utf-8"))
    raw.pop("windows")
    path = tmp_path / "no_windows.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(path)
    assert "`windows` block is missing" in str(exc.value)


def test_a_missing_or_unreadable_file_is_refused(tmp_path):
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(tmp_path / "absent.json")
    assert "not found" in str(exc.value)

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(broken)
    assert "unreadable" in str(exc.value)

    listy = tmp_path / "listy.json"
    listy.write_text("[]", encoding="utf-8")
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load(listy)
    assert "JSON object" in str(exc.value)


def test_an_unknown_checkpoint_name_is_refused():
    with pytest.raises(cp.CheckpointConfigError) as exc:
        cp.load().cutoff_for("1200")
    assert "unknown checkpoint" in str(exc.value)


def test_nothing_partially_valid_is_ever_returned(tmp_path):
    """A file with one bad value yields no object at all, not a half one."""
    path = write_config(tmp_path, task_history_lookback_days=0)
    with pytest.raises(cp.CheckpointConfigError):
        cp.load(path)


# ===========================================================================
# 4. SQL windows: validated substitution, and no injection path
# ===========================================================================

def test_fill_windows_leaves_no_placeholder_behind():
    sql = ("TIME '<CUTOFF>' TIME '<EOD_CUTOFF>' '<TZ>' "
           "INTERVAL '<LOOKBACK_DAYS> days'")
    out = cp.fill_windows(sql)
    for placeholder in cp.PLACEHOLDERS:
        assert placeholder not in out
    assert out == ("TIME '09:00' TIME '15:00' 'Asia/Colombo' "
                   "INTERVAL '30 days'")


def test_fill_windows_substitutes_nothing_a_caller_supplied():
    """Only values this module validated reach the statement text.

    There is no parameter through which a caller could put text into the
    SQL: `fill_windows` reads the configuration, re-validates it, and
    writes only what it produced itself. A quote in the zone name - the one
    field that is free text - is refused rather than escaped.
    """
    out = cp.fill_windows("'<TZ>'", cp.load())
    assert out == "'Asia/Colombo'"
    assert "'" not in cp.load().timezone_name


def test_the_documented_query_file_has_no_literal_window_left():
    """task_grain_queries.sql carried a 30-day literal; it must not again."""
    text = (ROOT / "04_Build" / "collector"
            / "task_grain_queries.sql").read_text(encoding="utf-8")
    assert "INTERVAL '30 days'" not in text
    assert "INTERVAL '<LOOKBACK_DAYS> days'" in text
    body = "\n".join(ln for ln in text.splitlines()
                     if not ln.lstrip().startswith("--"))
    assert "'Asia/Colombo'" not in body, (
        "the zone is configuration; it must not be a literal in the SQL")

    filled = cp.fill_windows(text)
    assert "INTERVAL '30 days'" in filled
    assert "AT TIME ZONE 'Asia/Colombo'" in filled


def test_the_capture_queries_fill_to_the_approved_window():
    import capture_snapshot as cap
    from collector import sources as src

    for name in ("BRIDGE_SQL", "GROUPS_SQL", "COUNT_SQL", "LINKS_SQL"):
        filled = cap.fill(getattr(cap, name), [85, 122], "2026-11-10")
        for placeholder in (*cp.PLACEHOLDERS, "<WORK_DATE>",
                            "<STAFF_USER_IDS>"):
            assert placeholder not in filled, (name, placeholder)
        src.assert_read_only(filled)


# ===========================================================================
# 5. The rule that cost a day: no answer is not zero
# ===========================================================================

def test_a_database_that_did_not_answer_still_reports_not_verifiable():
    """Configuring the cutoff must not turn an unknown into a measured 0.

    `unknown()` carries zeros in its count fields - it has to carry
    something - so the thing that matters is that the PUBLISHED column
    reads NOT_VERIFIABLE rather than that 0. Checked here on the real
    published row, not on the dataclass.
    """
    from collector import checks_0900_mywork as chk
    from collector import mywork_sheet as mw

    unknown = af.unknown(85)
    assert unknown.verification == af.NOT_VERIFIABLE

    header = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,"
              "🔗 Details,When,Status,✏️ MY NOTE,"
              "🔗 PROOF LINK,,,,,")
    lines = ["pre,,,,,,,,,,,,,,,"] * 3 + [header] + [""]
    feed = mw.parse_csv(chr(10).join(lines), staff_id=85, employee="X",
                        source_sheet_id="S")
    cutoff = cp.load().assignment_cutoff_at(date(2026, 11, 20))
    result = chk.check_employee(feed, snapshot_at=cutoff,
                                assignment_facts=None)

    assert result.assignment_verification == af.NOT_VERIFIABLE
    row = result.as_row("2026-11-20", "x")
    assert row["New Assignments Today"] == af.NOT_VERIFIABLE
    assert row["New Assignments Today"] != 0


def test_the_db_derived_tabs_are_still_held_when_the_source_fails():
    import run_live_checkpoint as rlc

    state = sg.task_source_state("UNAVAILABLE", "too many connections")
    assert not state.usable
    for tab in rlc.DB_DERIVED_TABS:
        assert not sg.may_write(tab, state, db_derived=rlc.DB_DERIVED_TABS)


def test_the_feed_verdict_for_an_unreadable_sheet_blocks_green():
    row = {"staff_id": 85, "read_state": "LOADING",
           "last_read_status": "LOADING 1/3 (retried)"}
    verdict = fh.classify_row(
        row, now=datetime(2026, 11, 20, 9, 0, tzinfo=cp.load().tz),
        stale_minutes=90)
    assert verdict.state == fh.SOURCE_UNAVAILABLE
    assert verdict.blocks_green()


# ===========================================================================
# 6. The rule BP-314501 broke: a late task is not a morning task
# ===========================================================================

def _post(created: datetime) -> dict:
    return {"post_id": 337896, "staff_id": 85, "created_at": created}


def test_a_task_created_after_the_configured_cutoff_is_late():
    cfg = cp.load()
    cutoff = cfg.assignment_cutoff_at(date(2026, 11, 20))
    assert la.is_late(_post(cutoff.replace(hour=9, minute=39)), cutoff)
    assert not la.is_late(_post(cutoff.replace(hour=8, minute=59)), cutoff)
    assert not la.is_late(_post(cutoff), cutoff)       # at the cutoff is in


def test_moving_the_cutoff_moves_what_counts_as_late(tmp_path):
    """The split follows the configuration, not a literal 09:00."""
    later = cp.load(write_config(tmp_path, assignment_checkpoint="10:00"))
    at_0939 = _post(datetime(2026, 11, 20, 9, 39, tzinfo=later.tz))
    assert not la.is_late(at_0939,
                          later.assignment_cutoff_at(date(2026, 11, 20)))
    assert la.is_late(at_0939,
                      cp.load().assignment_cutoff_at(date(2026, 11, 20)))


def test_an_undated_post_is_never_called_late():
    cutoff = cp.load().assignment_cutoff_at(date(2026, 11, 20))
    assert not la.is_late({"post_id": 1, "staff_id": 85}, cutoff)
    assert not la.is_late({"created_at": None}, cutoff)


def test_the_counts_query_splits_on_the_bound_cutoff_not_a_literal():
    """`new_before` / `new_after` must come from the bound parameter.

    This is the BP-314501 shape: a 09:11 task must be countable as "after"
    even when the report is built at 10:17. The split is in SQL, so what a
    unit test can prove is that the statement takes the cutoff as a
    parameter and that the one builder supplies the configured value.
    """
    sql = af.ASSIGNMENT_COUNTS_SQL
    assert "%(cutoff_time)s::time" in sql
    assert "created_at < cutoff" in sql        # before, exclusive
    assert "created_at >= cutoff" in sql       # after, no overlap
    assert "TIME '09:00'" not in sql

    params = live.query_params(staff_ids=[85], work_date="2026-11-20")
    assert params["cutoff_time"] == cp.load().assignment_cutoff_hhmm
    assert params["tz"] == cp.load().timezone_name


def test_an_explicit_cutoff_overrides_the_configured_one():
    """A 15:00 run can ask for the 15:00 split without editing the config."""
    cfg = cp.load()
    params = live.query_params(staff_ids=[85], work_date="2026-11-20",
                               cutoff=cfg.eod_deadline)
    assert params["cutoff_time"] == "15:00"


# ===========================================================================
# 7. Compatibility: the published contract did not move
# ===========================================================================

def test_the_run_keys_are_not_configurable():
    """A run key identifies a run. Every archived row already carries one.

    If the cutoff moved to 09:30 the morning run key must STILL read
    `ASSIGNMENT_0900`, or `--recover-archive`, the duplicate guard and
    every stored `Daily Archive Index` row would stop matching.
    """
    import run_live_checkpoint as rlc

    assert rlc.CHECKPOINTS["0900"][0] == "ASSIGNMENT_0900"
    assert rlc.CHECKPOINTS["1500"][0] == "EOD_1500"


def test_the_approved_column_headings_are_not_configurable():
    """The fifteen 09:00 columns are a published contract, not a setting.

    A historical report has to keep reading the way it read on the day, so
    `New By 09:00` stays `New By 09:00` even if the cutoff moves. Only the
    computation behind it follows the configuration.
    """
    import run_live_checkpoint as rlc

    assert "New Assignments Today" in rlc.QA_HEADERS
    assert "My Work - Assigned by 09:00" in rlc.QA_HEADERS
    assert "Minutes After 09:00" in la.LATE_HEADERS
    # Dropped from this tab on 2026-11-24 and still on the detail tab.
    # Named here so a future edit that "restores" one has to come past a
    # failing test and read why it went.
    assert "Updates Verified by 09:00" not in rlc.QA_HEADERS
    assert "Completed Rows" not in rlc.QA_HEADERS
    assert "Escalated To Them" not in rlc.QA_HEADERS


def test_the_scheduled_job_command_lines_still_parse():
    """The installed tasks pass `--checkpoint 0900` / `1500`; both resolve."""
    cfg = cp.load()
    for name in ("0900", "1500"):
        assert isinstance(cfg.cutoff_for(name), time)


def test_the_pilot_config_still_approves_nobody():
    """Adding a `windows` block must not have touched the publisher gate."""
    # No `use_overlay=` here on purpose: this test must run against both
    # the shipped loader and the overlay-aware one, and `conftest.py`
    # already redirects any standing approval on this PC away from the
    # whole test session.
    shipped = tq.load_pilot_config()
    assert not any(p.authorised for p in shipped.publishers)


# ===========================================================================
# 8. A fixture is not production hard-coding
# ===========================================================================

def test_the_development_fixture_keeps_its_own_literals():
    """`dev_fixture` is allowed its 09:00 strings, and must not be 'fixed'.

    It builds a synthetic day for the tests. Its times are the *data* of a
    test case, not a business rule a lead ever sees, and wiring them to the
    live configuration would make the fixtures change meaning whenever the
    configuration did - which is the opposite of what a fixture is for.
    This test exists so the next audit does not report it as a finding.
    """
    text = (ROOT / "04_Build" / "collector"
            / "dev_fixture.py").read_text(encoding="utf-8")
    assert "09:00" in text and "15:00" in text
    assert "collector.checkpoints" not in text


def test_the_production_paths_hold_no_checkpoint_literal_any_more():
    """The audit, as an assertion: no `time(9, 0)` left in a runner."""
    offenders = []
    for path in sorted((ROOT / "automation").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for needle in ("time(9, 0)", "time(15, 0)", "time(12, 0)"):
            if needle in text:
                offenders.append(f"{path.name}: {needle}")
    assert not offenders, offenders
