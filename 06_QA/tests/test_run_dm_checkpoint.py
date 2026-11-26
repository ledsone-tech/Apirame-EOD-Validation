"""The DM runner: it has no way to write, and it names its own blockers.

Two properties matter more than the rest here.

The first: `--live` exists now, and **the flag alone cannot publish**.
Live writing is permitted by `live_reporting_enabled` in the credential
file outside the repository, so `--live` typed by accident - or left in
a scheduled job's arguments before anyone meant it - still runs dry.
The flag asks; the file permits. Both halves are asserted.

The second is that `--status` is the production-readiness review. A
review that quietly omits a blocker is worse than no review, so each
blocker it must raise has its own assertion.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

import automation.run_dm_checkpoint as rdm
from collector import team_profile as tp


# ---------------------------------------------------------------------------
# No write path exists
# ---------------------------------------------------------------------------

def test_the_runner_options_are_exactly_these():
    """Asserted against the real parser, not against a comment."""
    options = {s for action in rdm.build_parser()._actions
               for s in action.option_strings}
    # `--manual` added 2026-11-26: it labels the run on the Daily Archive
    # Index as a hand-run rather than the scheduled trigger. It changes no
    # figure and grants no permission - the lateness label is derived from
    # the clock either way.
    assert options == {"-h", "--help", "--status", "--preview", "--live",
                       "--force", "--only", "--checkpoint", "--out",
                       "--manual"}


def test_live_is_a_request_not_a_permission(tmp_path, monkeypatch):
    """The flag parses, and still cannot write on its own."""
    from dataclasses import replace as _replace
    from collector import dm_writer as dwr
    args = rdm.build_parser().parse_args(["--live", "--checkpoint", "1500"])
    assert args.live is True

    delivery = tmp_path / "dm_delivery.json"
    delivery.write_text('{"spreadsheet_id": "1-DM-X"}', encoding="utf-8")
    profile = _replace(tp.DM, delivery_file=delivery)
    monkeypatch.setattr(tp, "_PROFILES", (tp.TEAM18, profile))
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)
    enabled, why = dwr.is_activated(profile)
    assert enabled is False
    assert "live_reporting_enabled" in why


def _called_attributes(module):
    """Every `x.name(...)` actually called in a module's CODE."""
    import ast
    from pathlib import Path
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    return {n.func.attr for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}


def test_the_runner_never_writes_google_directly():
    """Every write goes through `dm_writer`, which carries the workbook
    guard, the input-tab refusal and the activation check. A direct
    gspread write in the runner would bypass all three."""
    called = _called_attributes(rdm)
    for verb in ("update_cells", "add_worksheet", "batch_update",
                 "append_row", "insert_row", "batch_clear",
                 "update_title", "resize"):
        assert verb not in called, (
            f"{verb}() in the runner would bypass dm_writer's guards")


def test_the_runner_destroys_nothing():
    """No delete path, anywhere."""
    assert not {"del_worksheet", "delete_rows", "delete_columns"} & \
        _called_attributes(rdm)


def test_the_local_output_is_written_under_the_ignored_prefix():
    """A preview holds real task text and real names, so the file it
    writes must be one git refuses to track. `.gitignore` ignores
    `03_Data/_*`, which is why the default name starts with an
    underscore."""
    from pathlib import Path
    src = Path(rdm.__file__).read_text(encoding="utf-8")
    assert '_dm_' in src
    ignored = (Path(rdm.ROOT) / ".gitignore").read_text(encoding="utf-8")
    assert "03_Data/_*" in ignored


# ---------------------------------------------------------------------------
# --status is the readiness review
# ---------------------------------------------------------------------------

@pytest.fixture
def dm_profile(tmp_path, monkeypatch):
    """A DM profile whose files all live in tmp_path."""
    cfg = json.loads(tp.DM.config_file.read_text(encoding="utf-8"))
    cfg_path = tmp_path / "dm_pilot.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    src_path = tmp_path / "dm_mywork_sources.json"
    src_path.write_text(json.dumps({"sources": [
        {"staff_id": m["staff_id"], "employee": f"P{m['staff_id']}",
         "sheet_id": f"SHEET-{m['staff_id']}"}
        for m in cfg["roster"]["members"]]}), encoding="utf-8")
    profile = replace(tp.DM, config_file=cfg_path, sources_file=src_path,
                      delivery_file=tmp_path / "dm_delivery.json")
    monkeypatch.setattr(tp, "_PROFILES", (tp.TEAM18, profile))
    monkeypatch.delenv(tp.DM.delivery_env, raising=False)
    return profile


def test_status_reports_sixteen_resolved_people(dm_profile):
    st = rdm.status(dm_profile)
    assert st["roster"]["people"] == 16
    assert st["roster"]["with_sheet"] == 16
    assert st["roster"]["unresolved"] == []
    assert st["roster"]["complete"] is True


def test_status_lists_every_tab_and_says_which_it_may_write(dm_profile):
    st = rdm.status(dm_profile)
    assert len(st["tabs"]) == 11
    assert "Source Health" in st["tabs"]
    assert "DM Sheet Links" in st["tabs"]
    assert st["input_tabs"] == ["Central Task Queue", "Publish Requests"]
    assert len(st["writable_tabs"]) == 9
    assert "Central Task Queue" not in st["writable_tabs"]


def test_status_says_the_dm_jobs_are_not_installed(dm_profile):
    st = rdm.status(dm_profile)
    assert st["scheduled_jobs"]["assignment"] == "DM_Assignment_QA_0900"
    assert "NOT INSTALLED" in st["scheduled_jobs"]["installed"]


def test_status_counts_approved_publishers_not_merely_configured(
        dm_profile):
    """Three are named; none is authorised. Counting entries would
    report three authorised publishers when the answer is none."""
    st = rdm.status(dm_profile)
    assert st["publishers_configured"] == 3
    assert st["publishers_approved"] == 0


def test_status_reports_the_cutoff_verification_states(dm_profile):
    st = rdm.status(dm_profile)
    assert st["cutoff_states"]["eod_checkpoint"] == "VERIFIED"
    assert st["cutoff_states"]["assignment_checkpoint"] == "APPROVED"
    assert st["checkpoints"]["assignment_checkpoint"] == "09:00"
    assert st["checkpoints"]["timezone"] == "Asia/Colombo"


def test_status_reports_the_lead_as_verified(dm_profile):
    assert rdm.status(dm_profile)["lead"] == "VERIFIED"


def test_status_reports_the_classification_as_proposed(dm_profile):
    assert rdm.status(dm_profile)["task_classification_state"] == "PROPOSED"


# ---------------------------------------------------------------------------
# The blockers it must raise
# ---------------------------------------------------------------------------

def test_a_missing_workbook_is_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "no Digital Marketing workbook is configured" in blockers


def test_an_unapproved_morning_cutoff_would_be_a_blocker(dm_profile):
    """It is approved now, so the blocker is gone - but the check that
    raised it must still work, or approving one cutoff would quietly
    disable the guard for the next team."""
    import json as _json
    cfg = _json.loads(dm_profile.config_file.read_text(encoding="utf-8"))
    cfg["_checkpoint_verification"]["assignment_checkpoint"]["state"] = \
        "PROPOSED"
    dm_profile.config_file.write_text(_json.dumps(cfg), encoding="utf-8")
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "cutoff is not approved" in blockers
    assert "spread across the whole day" in blockers


def test_an_approved_cutoff_is_no_longer_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "cutoff is not approved" not in blockers


def test_the_missing_expectation_source_is_a_blocker(dm_profile):
    """The 09:00 checkpoint is approved; what nobody has supplied is
    what was EXPECTED by 09:00, and that gap is stated rather than
    filled in."""
    st = rdm.status(dm_profile)
    assert st["expectation_state"] == "NOT_VERIFIABLE"
    assert any("expected pre-09:00 task schedule" in b
               for b in st["blockers"])


def test_live_reporting_being_off_is_a_blocker(dm_profile):
    """Off because the credential file does not say otherwise - and
    equally off when there is no credential file at all. An unknown
    answer is never read as permission."""
    st = rdm.status(dm_profile)
    assert st["live_reporting_enabled"] is False
    assert any("live_reporting_enabled" in b or "never been turned on" in b
               for b in st["blockers"])


def test_live_reporting_on_clears_that_blocker(dm_profile):
    import json as _json
    from collector import dm_writer as dwr
    dm_profile.delivery_file.write_text(_json.dumps({
        "dsn": "postgresql://x", "spreadsheet_id": "1-DM-BOOK-000000",
        dwr.ACTIVATION_KEY: True}), encoding="utf-8")
    st = rdm.status(dm_profile)
    assert st["live_reporting_enabled"] is True
    assert not any("live_reporting_enabled" in b for b in st["blockers"])


def test_the_unverified_notification_channel_is_a_blocker(dm_profile):
    """Identity verified is not destination verified."""
    st = rdm.status(dm_profile)
    assert st["notification_state"] == "NOT_VERIFIED"
    assert any("notification channel" in b for b in st["blockers"])


def test_an_unreachable_database_is_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "task database not reachable" in blockers


def test_an_employee_without_a_sheet_becomes_a_blocker(dm_profile,
                                                       tmp_path):
    """Requirement 7: the sixteen sheets are the read-only sources. One
    missing must not pass the readiness review quietly."""
    src = json.loads(dm_profile.sources_file.read_text(encoding="utf-8"))
    src["sources"] = src["sources"][:-1]
    dm_profile.sources_file.write_text(json.dumps(src), encoding="utf-8")
    st = rdm.status(dm_profile)
    assert st["roster"]["people"] == 16
    assert st["roster"]["with_sheet"] == 15
    assert any("have no My Work sheet" in b for b in st["blockers"])


def test_isolation_is_checked_by_status(dm_profile):
    assert rdm.status(dm_profile)["cross_team_isolation"] == "OK"


def test_a_configured_workbook_clears_that_blocker(dm_profile):
    dm_profile.delivery_file.write_text(
        json.dumps({"dsn": "postgresql://x",
                    "spreadsheet_id": "1-DM-BOOK-0000000000000000000"}),
        encoding="utf-8")
    st = rdm.status(dm_profile)
    assert st["workbook"]["configured"] is True
    assert not any("no Digital Marketing workbook" in b
                   for b in st["blockers"])
    assert st["workbook"]["id_tail"] and len(st["workbook"]["id_tail"]) == 6


# ---------------------------------------------------------------------------
# Run keys
# ---------------------------------------------------------------------------

def test_the_run_key_labels_are_identifiers_not_clocks():
    """`ASSIGNMENT_0900` keeps naming the morning checkpoint after its
    cutoff moves, exactly as it does for Team 18."""
    assert rdm.CHECKPOINT_LABELS == {"0900": "ASSIGNMENT_0900",
                                     "1500": "EOD_1500"}


def test_dm_run_keys_cannot_be_mistaken_for_team18_keys(dm_profile):
    key = dm_profile.run_key(rdm.CHECKPOINT_LABELS["0900"], "2026-11-23")
    assert key == "DM:ASSIGNMENT_0900:2026-11-23"
    assert not key.startswith(tp.TEAM18.run_key_prefix)
