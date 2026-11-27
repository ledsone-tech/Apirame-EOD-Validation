"""The Apps Script and the Python checkpoints must never drift.

`team18_checkpoint_config.gs` is generated from `config/team18_pilot.json`
by `automation/generate_gs_checkpoint_config.py`. Generating it is only
worth anything if something fails when the generated copy is stale, so that
is the first test here, and it is the one that catches a hand edit.

The rest parse the two checkpoint scripts and assert that the literals this
change removed have not crept back. Parsing rather than executing, for the
reason `test_queue_rules_gs_parity.py` already gives: a test that needed
Node installed would be skipped on the machine where it mattered. The
Apps Script's *behaviour* - that it computes the cutoff from these values
in the configured zone - is executed in
`06_QA/tests/gs/test_checkpoint_config_gs.js`.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import generate_gs_checkpoint_config as gen       # noqa: E402
from collector import checkpoints as cp           # noqa: E402
from collector import task_queue as tq            # noqa: E402

GS_DIR = ROOT / "09_Documentation"
CONFIG_GS = GS_DIR / "team18_checkpoint_config.gs"
CHECKPOINT_0900 = GS_DIR / "team18_0900_checkpoint.gs"
CHECKPOINT_1500 = GS_DIR / "team18_1500_eod.gs"
SHEET_SETUP = GS_DIR / "team18_sheet_setup.gs"
PILOT_JSON = ROOT / "config" / "team18_pilot.json"


def gs(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def code_only(text: str) -> str:
    """The script with block and line comments stripped.

    The comments in these files quote `09:00` and `Asia/Colombo` on purpose,
    explaining what the configuration means. Asserting "no literal" against
    the raw text would therefore fail on prose, so the assertions below run
    against the code.
    """
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(ln.split("//")[0] for ln in text.splitlines())


# ===========================================================================
# 1. The generated file is current
# ===========================================================================

def test_the_generated_config_exists():
    assert CONFIG_GS.is_file(), (
        "run python automation/generate_gs_checkpoint_config.py --write")


def test_the_generated_config_is_not_stale():
    """A hand edit, or a changed JSON with no regeneration, fails here."""
    assert gs(CONFIG_GS) == gen.expected(), (
        "team18_checkpoint_config.gs does not match "
        "config/team18_pilot.json. Run "
        "python automation/generate_gs_checkpoint_config.py --write")


def test_the_generator_check_mode_agrees():
    run = subprocess.run(
        [sys.executable, str(ROOT / "automation"
                             / "generate_gs_checkpoint_config.py"), "--check"],
        capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT),
        timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr


def test_the_generated_file_says_not_to_edit_it():
    assert "DO NOT EDIT" in gs(CONFIG_GS)
    assert "generate_gs_checkpoint_config.py" in gs(CONFIG_GS)


# ===========================================================================
# 2. The generated values are the configured values
# ===========================================================================

def gs_config_values() -> dict:
    """The object literal inside `TEAM18_CHECKPOINT_CONFIG_()`, parsed."""
    text = gs(CONFIG_GS)
    body = text[text.index("return {"):text.index("};")]
    out: dict = {}
    for name, value in re.findall(r"^\s*(\w+):\s*(.+?),?\s*$",
                                  body, flags=re.M):
        value = value.rstrip(",")
        out[name] = json.loads(value) if value.startswith('"') else int(value)
    return out


def test_the_apps_script_carries_the_configured_times_and_zone():
    cfg = cp.load()
    values = gs_config_values()
    assert values["tz"] == cfg.timezone_name
    assert values["cutoffHour"] == cfg.assignment_cutoff.hour
    assert values["cutoffMin"] == cfg.assignment_cutoff.minute
    assert values["eodHour"] == cfg.eod_deadline.hour
    assert values["eodMin"] == cfg.eod_deadline.minute
    assert values["taskHistoryLookbackDays"] == \
        cfg.task_history_lookback_days


def test_the_apps_script_carries_the_configured_team_id():
    assert gs_config_values()["teamId"] == tq.load_pilot_config().team_id


def test_the_apps_script_carries_the_configured_task_id_namespace():
    """The validator reads these to judge a Task ID cell.

    Team 18's values, unchanged: `TMP-18-` is the namespace the live
    pipeline already uses - `TMP-18-0007` became `BP-337896` - and
    AUTOMATIC is P1, the lead never typing an id. Both now come from
    `config/team18_pilot.json` instead of being literals, so this asserts
    the generated file against that file rather than against a constant.
    """
    from collector import task_id_namespace as tin
    ns = tin.namespace("team18", reload=True)
    values = gs_config_values()
    assert values["taskIdPrefix"] == ns.prefix == "TMP-18-"
    assert values["taskIdIssuing"] == ns.issuing == tin.AUTOMATIC


def test_every_generated_key_is_asserted_above():
    """A value added to the generator without a test fails here.

    The same completeness check `test_queue_rules_gs_parity.py` makes, for
    the same reason: a new key nobody compares is the drift this file
    exists to catch.
    """
    assert set(gs_config_values()) == {
        "teamId", "taskIdPrefix", "taskIdIssuing", "tz", "cutoffHour",
        "cutoffMin", "eodHour", "eodMin", "taskHistoryLookbackDays"}


# ===========================================================================
# 3. The literals are gone from the checkpoint scripts
# ===========================================================================

@pytest.mark.parametrize("path", [CHECKPOINT_0900, CHECKPOINT_1500,
                                  SHEET_SETUP])
def test_no_checkpoint_script_hard_codes_the_zone(path):
    assert "'Asia/Colombo'" not in code_only(gs(path)), (
        f"{path.name} has a literal zone again; it must read "
        f"TEAM18_CHECKPOINT_CONFIG_().tz")


def test_the_0900_script_takes_its_cutoff_from_the_config():
    code = code_only(gs(CHECKPOINT_0900))
    assert "var CUTOFF_HOUR = TEAM18_CFG.cutoffHour;" in code
    assert "var CUTOFF_MIN = TEAM18_CFG.cutoffMin;" in code
    assert "var CUTOFF_HOUR = 9;" not in code
    assert "var CUTOFF_MIN = 0;" not in code


def test_the_1500_script_takes_its_deadline_from_the_config():
    code = code_only(gs(CHECKPOINT_1500))
    assert "TEAM18_CHECKPOINT_CONFIG_().eodHour" in code
    assert "TEAM18_CHECKPOINT_CONFIG_().eodMin" in code
    assert "var EOD_HOUR = 15;" not in code
    assert "var EOD_MIN = 0;" not in code


def test_both_scripts_compute_their_cutoff_through_one_named_function():
    """`cutoffFor_` and `eodCutoffFor_`, so a test can call them.

    The 15:00 script used to build its cutoff inline inside `executeEod_`,
    which cannot be called without a spreadsheet. Pulling it out is what
    makes the Node suite able to prove the calculation.
    """
    assert "function cutoffFor_(isoDate)" in gs(CHECKPOINT_0900)
    assert "function eodCutoffFor_(isoDate)" in gs(CHECKPOINT_1500)
    assert "var cutoff = eodCutoffFor_(workDate);" in gs(CHECKPOINT_1500)


def test_the_trigger_messages_name_the_configured_time():
    """They used to say "~09:00" and "~15:00" whatever was configured."""
    assert "cutoffLabel_()" in gs(CHECKPOINT_0900)
    assert "eodLabel_()" in gs(CHECKPOINT_1500)
    assert "'Daily trigger installed for ~09:00 '" not in gs(CHECKPOINT_0900)
    assert "'Daily trigger installed for ~15:00 '" not in gs(CHECKPOINT_1500)


# ===========================================================================
# 4. The roster is one list, in the JSON
# ===========================================================================

def test_the_apps_script_roster_is_the_configured_roster():
    """The `.gs` ROSTER keeps its own display labels, but not its own people.

    The labels differ from the JSON on purpose and are left alone - they
    are what a lead reads on the published tab, and renaming a column value
    would change a historical report. The STAFF IDS are the business fact,
    and they must be the configured five, so a person added to or removed
    from `config/team18_pilot.json` cannot be silently missing from the
    spreadsheet's own checkpoint.
    """
    ids_in_gs = {int(m) for m in re.findall(
        r"\{\s*staffId:\s*(\d+)", gs(CHECKPOINT_0900))}
    configured = set(tq.load_pilot_config().roster)
    assert ids_in_gs == configured, (
        f"the Apps Script roster {sorted(ids_in_gs)} is not the configured "
        f"roster {sorted(configured)}")


def test_the_pilot_json_is_still_the_only_place_the_values_are_decided():
    """No second JSON, no environment variable, no hard-coded default."""
    raw = json.loads(PILOT_JSON.read_text(encoding="utf-8"))
    assert raw["timezone"] == "Asia/Colombo"
    assert raw["assignment_checkpoint"] == "09:00"
    assert raw["eod_checkpoint"] == "15:00"
    assert raw["windows"]["task_history_lookback_days"] == 30
    assert cp.load().source == PILOT_JSON
