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


@pytest.fixture(autouse=True, scope="session")
def _no_test_sees_this_pc_standing_approval():
    """Every test reads the SHIPPED publisher configuration, nothing else.

    `task_queue.PUBLISHER_OVERLAY` lets an operator record a standing
    publisher approval in a protected file on their own PC, so that
    publishing a task does not need a human to edit a tracked file and edit
    it back. That file is exactly what must not leak into the suite.

    Without this, the meaning of a whole class of tests silently inverts on
    whichever machine happens to have the overlay installed:
    `test_the_shipped_configuration_approves_nobody` would fail, and - far
    worse - the many tests that assert a publish is REFUSED because nobody
    is approved would start exercising the approved path and still pass,
    reporting green while testing the opposite of their name.

    So the overlay is pointed at a path that does not exist, for the whole
    session, before any test runs. A test that wants an approved publisher
    builds one explicitly (`fx.approved_config`) or passes `overlay=` to
    `load_pilot_config`.
    """
    from collector import task_queue as tq
    mp = pytest.MonkeyPatch()
    missing = Path(tempfile.mkdtemp(prefix="eod_no_overlay_")) / "absent.json"
    mp.setattr(tq, "PUBLISHER_OVERLAY", missing)
    yield missing
    mp.undo()
