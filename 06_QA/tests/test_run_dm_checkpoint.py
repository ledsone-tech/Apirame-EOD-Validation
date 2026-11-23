"""The DM runner: it has no way to write, and it names its own blockers.

Two properties matter more than the rest here.

The first is negative: there is no `--live` flag in this runner at all.
Publishing a Digital Marketing report needs a workbook, a confirmed
cutoff and management's approval, none of which exist, and a flag that
*could* write before they exist is a flag somebody uses before they
exist.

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

def test_the_runner_has_no_live_flag():
    """Asserted against the real parser, not against a comment."""
    options = {s for action in rdm.build_parser()._actions
               for s in action.option_strings}
    assert "--live" not in options
    assert options == {"-h", "--help", "--status", "--preview",
                       "--checkpoint", "--out"}


@pytest.mark.parametrize("argv", [["--live"], ["--status", "--live"],
                                  ["--preview", "--live"]])
def test_passing_live_is_rejected_rather_than_ignored(argv):
    """An operator who types it gets an error, not a silent dry run."""
    with pytest.raises(SystemExit):
        rdm.build_parser().parse_args(argv)


def test_the_runner_source_contains_no_write_call():
    """A belt-and-braces read of the shipped file: no Google write verb."""
    from pathlib import Path
    src = Path(rdm.__file__).read_text(encoding="utf-8")
    for verb in ("update_cells", "add_worksheet", "batch_update",
                 ".update(", "append_row", "insert_row", "del_worksheet"):
        assert verb not in src, (
            f"{verb} is a Google write and must not be in the DM runner "
            f"until the write path is approved")


def test_the_preview_writes_its_output_under_the_ignored_prefix():
    """A preview holds real task text and real names, so the file it
    writes must be one git refuses to track. `.gitignore` ignores
    `03_Data/_*`, which is why the default name starts with an
    underscore."""
    from pathlib import Path
    src = Path(rdm.__file__).read_text(encoding="utf-8")
    assert '_dm_preview_' in src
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


def test_status_lists_the_eight_required_tabs(dm_profile):
    st = rdm.status(dm_profile)
    assert len(st["tabs"]) == 8
    assert "Source Health" in st["tabs"]


def test_status_says_the_dm_jobs_are_not_installed(dm_profile):
    st = rdm.status(dm_profile)
    assert st["scheduled_jobs"]["assignment"] == "DM_Assignment_QA_0900"
    assert "NOT INSTALLED" in st["scheduled_jobs"]["installed"]


def test_status_reports_no_approved_publisher(dm_profile):
    """Phase J: DM already receives tasks from existing bots."""
    assert rdm.status(dm_profile)["publishers_approved"] == 0


def test_status_reports_the_cutoff_verification_states(dm_profile):
    st = rdm.status(dm_profile)
    assert st["cutoff_states"]["eod_checkpoint"] == "VERIFIED"
    assert st["cutoff_states"]["assignment_checkpoint"] == "PROPOSED"


def test_status_reports_the_lead_as_unverified(dm_profile):
    assert rdm.status(dm_profile)["lead"] == "NOT_VERIFIED"


def test_status_reports_the_classification_as_proposed(dm_profile):
    assert rdm.status(dm_profile)["task_classification_state"] == "PROPOSED"


# ---------------------------------------------------------------------------
# The blockers it must raise
# ---------------------------------------------------------------------------

def test_a_missing_workbook_is_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "no Digital Marketing workbook is configured" in blockers


def test_an_unconfirmed_morning_cutoff_is_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "morning assignment cutoff is PROPOSED" in blockers
    assert "spread across the whole day" in blockers


def test_an_unverified_lead_is_a_blocker(dm_profile):
    blockers = " ".join(rdm.status(dm_profile)["blockers"])
    assert "lead is not verified" in blockers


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
