"""`collector.dm_writer.retry` against the Sheets read quota.

Why this file exists
--------------------
The DM 06:00 checkpoint died with an unhandled `APIError: [429]` on
2026-12-02, and so did both hand re-runs that day. The 429 was not the
defect: the retry was. It tried three times with waits of 2s and 4s, gave
up after six seconds, and let the exception out of `write_block` - where it
exits the process with code 1. The Sheets read quota resets on a
**sixty-second** boundary, so a schedule that spans six seconds cannot
clear it, and every attempt met the same wall.

These tests pin the two properties that make a 429 slow rather than fatal:
the schedule outlasts one quota window, and `Retry-After` is obeyed when
the server sends one. They also pin what must NOT be retried, because a
403 retried five times is a checkpoint that misses its cutoff to learn
what it already knew.

`sleep` is injected throughout, so the suite proves the schedule without
waiting it out.
"""

from __future__ import annotations

import sys
from pathlib import Path

import gspread
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_writer as dwr                 # noqa: E402

#: The real quota text, so a reader of a failure recognises it.
QUOTA = ("Quota exceeded for quota metric 'Read requests' and limit "
         "'Read requests per minute per user' of service "
         "'sheets.googleapis.com' for consumer 'project_number:260911389240'")


class StubResponse:
    def __init__(self, status, *, retry_after=None, message=QUOTA):
        self.status_code = status
        self.text = message
        self.headers = ({} if retry_after is None
                        else {"Retry-After": str(retry_after)})

    def json(self):
        return {"error": {"code": self.status_code, "message": self.text,
                          "status": "RESOURCE_EXHAUSTED"}}


def api_error(status=429, **kw):
    return gspread.exceptions.APIError(StubResponse(status, **kw))


def raiser(exc, *, fail_times):
    """A call that fails `fail_times` times, then returns 'ok'."""
    state = {"n": 0}

    def call():
        state["n"] += 1
        if state["n"] <= fail_times:
            raise exc
        return "ok"

    call.calls = state
    return call


# -- the regression: one quota window must be survivable ------------------

def test_the_backoff_outlasts_a_sixty_second_quota_window():
    """The 2026-12-02 defect, stated as an arithmetic fact.

    The quota resets per minute, so the sum of the waits the retry is
    willing to sit through has to exceed sixty seconds. At three attempts
    with a 2s base it was six, and that is why the checkpoint died.
    """
    waits: list[float] = []
    with pytest.raises(gspread.exceptions.APIError):
        dwr.retry(lambda: (_ for _ in ()).throw(api_error(429)),
                  sleep=waits.append)
    assert sum(waits) > 60.0, (
        "a schedule totalling %.0fs cannot clear a per-minute quota"
        % sum(waits))
    assert waits == [2.0, 4.0, 8.0, 16.0, 32.0]


def test_it_gives_up_eventually_rather_than_hanging_forever():
    """Bounded: an unattended job must not wait without limit."""
    waits: list[float] = []
    call = raiser(api_error(429), fail_times=99)
    with pytest.raises(gspread.exceptions.APIError):
        dwr.retry(call, sleep=waits.append)
    assert call.calls["n"] == 6, "six attempts, not an open-ended loop"
    assert len(waits) == 5, "five waits between six attempts"
    assert max(waits) <= 64.0, "each wait is capped"


def test_a_single_wait_is_capped():
    waits: list[float] = []
    with pytest.raises(gspread.exceptions.APIError):
        dwr.retry(lambda: (_ for _ in ()).throw(api_error(429)),
                  attempts=12, base=2.0, cap=64.0, sleep=waits.append)
    assert max(waits) == 64.0
    assert all(w <= 64.0 for w in waits)


# -- a 429 that clears is not a failure -----------------------------------

def test_a_quota_error_that_clears_returns_the_value():
    waits: list[float] = []
    call = raiser(api_error(429), fail_times=3)
    assert dwr.retry(call, sleep=waits.append) == "ok"
    assert call.calls["n"] == 4
    assert waits == [2.0, 4.0, 8.0]


def test_a_5xx_is_retried_too():
    call = raiser(api_error(503, message="backend error"), fail_times=1)
    assert dwr.retry(call, sleep=lambda _s: None) == "ok"


# -- the server's own answer wins -----------------------------------------

def test_a_retry_after_header_wins_over_the_computed_backoff():
    waits: list[float] = []
    call = raiser(api_error(429, retry_after=17), fail_times=1)
    assert dwr.retry(call, sleep=waits.append) == "ok"
    assert waits == [17.0], "the API said 17 seconds, so wait 17"


def test_a_retry_after_longer_than_the_cap_is_still_capped():
    waits: list[float] = []
    call = raiser(api_error(429, retry_after=600), fail_times=1)
    assert dwr.retry(call, sleep=waits.append) == "ok"
    assert waits == [64.0], "a server asking for ten minutes is still bounded"


def test_an_unparseable_retry_after_falls_back_to_the_backoff():
    waits: list[float] = []
    call = raiser(api_error(429, retry_after="soon"), fail_times=1)
    assert dwr.retry(call, sleep=waits.append) == "ok"
    assert waits == [2.0]


def test_retry_after_seconds_reads_either_header_case():
    assert dwr.retry_after_seconds(api_error(429, retry_after=5)) == 5.0
    assert dwr.retry_after_seconds(api_error(429)) is None
    assert dwr.retry_after_seconds(RuntimeError("no response")) is None


# -- what must NOT be retried --------------------------------------------

@pytest.mark.parametrize("status", [401, 403])
def test_a_permission_error_is_refused_at_once(status):
    """A 403 will be refused identically in five seconds."""
    waits: list[float] = []
    call = raiser(api_error(status, message="PERMISSION_DENIED"),
                  fail_times=99)
    with pytest.raises(gspread.exceptions.APIError):
        dwr.retry(call, sleep=waits.append)
    assert call.calls["n"] == 1, "tried once"
    assert waits == [], "and never slept"


def test_the_read_back_failure_is_not_retried_into_a_false_pass():
    """`DmWriteError` means the values did not land. Retrying the read
    would not make them land, and a later read could pick up somebody
    else's write and call it ours."""
    call = raiser(dwr.DmWriteError("read-back failed"), fail_times=1)
    with pytest.raises(dwr.DmWriteError):
        dwr.retry(call, attempts=1, sleep=lambda _s: None)
    assert call.calls["n"] == 1


# -- the defaults are the contract ---------------------------------------

def test_no_dm_runner_opens_the_workbook_outside_retry():
    """`open_by_key` fetches workbook metadata, so it spends read quota and
    429s like any tab read. It sat outside `retry` in both DM runners, and
    on 2026-12-02 a quota-exhausted minute killed the 09:00 recovery there
    - before a single tab was touched, so none of the write-path hardening
    could help. Structural, because the alternative is faking an
    authorised Google client for a call made at module import depth."""
    for name in ("run_dm_checkpoint.py", "run_dm_task_report.py"):
        text = (ROOT / "automation" / name).read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), 1):
            if "open_by_key" not in line or line.lstrip().startswith("#"):
                continue
            window = "\n".join(text.splitlines()[max(0, line_no - 3):line_no])
            assert "dwr.retry" in window or "retry(" in window, (
                "%s:%d calls open_by_key outside retry" % (name, line_no))


def test_the_defaults_are_the_ones_the_quota_needs():
    """A later edit that lowers these re-opens the 2026-12-02 failure, so
    the numbers are asserted rather than left to the signature."""
    import inspect
    sig = inspect.signature(dwr.retry)
    assert sig.parameters["attempts"].default == 6
    assert sig.parameters["base"].default == 2.0
    assert sig.parameters["cap"].default == 64.0
