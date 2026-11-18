"""Run the Apps Script validator and check what it decides.

`test_queue_rules_gs_parity.py` proves the two validators hold the same
*rules*. This proves the Apps Script *applies* them: it loads
`09_Documentation/team18_queue_validation.gs` into Node over the
in-memory sheet in `06_QA/tests/gs/fake_sheet.js` and asserts every
verdict, including the five cases the brief names.

Reading a script and believing it is not a test result, and the thing
being read is what a lead will trust before sending work to somebody. So
it is executed - against a fake sheet, never a real one, with invented
names and no real product id.

Node is not a dependency of this project, so the suite is skipped where
it is absent and says so rather than passing quietly. The rules
themselves are still compared in pure Python by the parity tests, which
never skip.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "06_QA" / "tests" / "gs" / "test_queue_validation_gs.js"

#: Every case the brief asks for by name, as the suite labels it. If a
#: heading is renamed or dropped, this fails rather than reporting a pass
#: for a case that no longer runs.
BRIEF_CASES = (
    "[BRIEF] 1. a valid task",
    "[BRIEF] 2. an incomplete task",
    "[BRIEF] 3. an invalid objective",
    "[BRIEF] 4. an invalid deadline",
    "[BRIEF] 5. a previously published task",
)


def node() -> str | None:
    return shutil.which("node")


@pytest.fixture(scope="module")
def suite_output() -> str:
    exe = node()
    if exe is None:
        pytest.skip("Node is not installed, so the Apps Script cannot be "
                    "executed here. The rules are still compared by "
                    "test_queue_rules_gs_parity.py.")
    run = subprocess.run([exe, str(SUITE)], capture_output=True, text=True,
                         encoding="utf-8", cwd=str(ROOT), timeout=120)
    assert run.returncode == 0, (
        f"the Apps Script suite failed:\n{run.stdout}\n{run.stderr}")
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
    assert count >= 80, f"only {count} checks ran: {line[-1]}"


@pytest.mark.parametrize("case", BRIEF_CASES)
def test_the_cases_the_brief_names_all_ran(case: str, suite_output: str):
    assert case in suite_output, (
        f"{case!r} is not in the suite output, so that case did not run")
