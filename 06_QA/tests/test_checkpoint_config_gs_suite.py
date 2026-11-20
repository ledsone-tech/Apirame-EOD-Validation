"""Run the Apps Script cutoff calculation and check what it computes.

`test_gs_checkpoint_config.py` proves the generated configuration holds the
approved values, in pure Python, and never skips. This proves the scripts
USE them: it loads `team18_0900_checkpoint.gs` and `team18_1500_eod.gs` into
Node over a stub `Utilities.formatDate` and asserts the cutoff each one
builds - the hour, the minute, the work date and the zone - and that all
four move when the configuration moves.

Node is not a dependency of this project, so the suite is skipped where it
is absent and says so rather than passing quietly. Same arrangement as
`test_queue_validation_gs_suite.py`.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "06_QA" / "tests" / "gs" / "test_checkpoint_config_gs.js"

#: The cases this file exists to prove ran. A renamed or deleted heading
#: fails here instead of reporting a pass for a case that no longer runs.
BRIEF_CASES = (
    "[BRIEF] TZ is the configured zone",
    "[BRIEF] cutoffFor_ returned a Date",
    "[BRIEF] it formatted in the CONFIGURED zone",
    "[BRIEF] eodCutoffFor_ returned a Date",
    "[BRIEF] the 09:00 calculation moved to 09:30",
    "[BRIEF] the zone argument followed the config",
    "[BRIEF] logicalWorkDate_ uses the configured zone",
)


def node() -> str | None:
    return shutil.which("node")


@pytest.fixture(scope="module")
def suite_output() -> str:
    exe = node()
    if exe is None:
        pytest.skip("Node is not installed, so the Apps Script cutoff "
                    "calculation cannot be executed here. The configured "
                    "values are still compared by "
                    "test_gs_checkpoint_config.py.")
    run = subprocess.run([exe, str(SUITE)], capture_output=True, text=True,
                         encoding="utf-8", cwd=str(ROOT), timeout=120)
    assert run.returncode == 0, (
        f"the Apps Script cutoff suite failed:\n{run.stdout}\n{run.stderr}")
    return run.stdout


def test_the_suite_exists_even_where_node_does_not():
    assert SUITE.is_file()


def test_every_check_passes(suite_output: str):
    assert ", 0 failed" in suite_output, suite_output[-2000:]
    assert "FAIL" not in suite_output, suite_output[-2000:]


def test_it_ran_a_real_number_of_checks(suite_output: str):
    """A suite that silently stopped running would otherwise read clean."""
    line = [ln for ln in suite_output.splitlines() if "checks passed" in ln]
    assert line, suite_output[-500:]
    count = int(line[-1].split()[0])
    assert count >= 25, f"only {count} checks ran: {line[-1]}"


@pytest.mark.parametrize("case", BRIEF_CASES)
def test_the_cases_that_matter_all_ran(case: str, suite_output: str):
    assert case in suite_output, (
        f"{case!r} is not in the suite output, so that case did not run")
