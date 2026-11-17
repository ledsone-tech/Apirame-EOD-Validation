"""Make the collector package importable from the Mini-AIOS 04_Build folder."""

import sys
import tempfile
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[1] / "04_Build"
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))


@pytest.fixture(autouse=True, scope="session")
def _keep_tests_out_of_the_real_audit_log():
    """No test may write the operational delivery audit log or lock.

    `~/.eod_secrets/team18_delivery_audit.jsonl` is the evidence trail for
    the two Central Task Queue schedules: what was submitted, to whom, and
    when. A test that calls a runner's `main()` used to get that path by
    default and wrote real timestamps into it - including a frozen-clock
    test's line claiming a Tuesday was "not a working day". Anyone reading
    the log afterwards cannot tell that from a real pass.

    So both paths are redirected for the whole test session, before any
    test runs. This is autouse and session-scoped on purpose: a future test
    cannot forget to opt in.
    """
    import os
    tmp = Path(tempfile.mkdtemp(prefix="eod_test_audit_"))
    os.environ["TEAM18_DELIVERY_AUDIT"] = str(tmp / "audit.jsonl")
    os.environ["TEAM18_DELIVERY_LOCK"] = str(tmp / "delivery.lock")
    yield tmp
