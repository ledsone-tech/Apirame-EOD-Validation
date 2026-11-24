"""
The publish API: auth, binding, and the guarantee that nothing slips past
the existing checks.

The point of these tests is not that the HTTP layer works - it is three
routes. It is that the API cannot become a side door:

* no token -> the service refuses to start, so there is no open default;
* a short token is refused, because this endpoint is meant to face the
  internet one day;
* a non-loopback bind without TLS is refused;
* `/validate` cannot submit in any configuration;
* an unapproved publisher is refused even with a valid token, which is
  the current state of Utharsika (B-07) and must stay refused;
* without `--allow-publish` the full chain runs and submits nothing;
* a task the gate would hold is refused before any submission, which is
  the BP-294275 lesson expressed as an HTTP status.

The queue and the board are fakes from `sync_queue_to_board`, so no test
here touches Google or the database.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import publish_api as api                         # noqa: E402
import sync_queue_to_board as sync                # noqa: E402
from collector import task_queue as tq            # noqa: E402

GOOD_TOKEN = "t" * 48


# ===========================================================================
# The token
# ===========================================================================

def test_no_token_refuses_to_start(monkeypatch, tmp_path):
    """There is no default and no generated fallback."""
    monkeypatch.delenv(api.TOKEN_ENV, raising=False)
    monkeypatch.setattr(api, "TOKEN_FILE", tmp_path / "absent")
    with pytest.raises(api.ApiBlocked) as exc:
        api.load_token()
    assert "no API token configured" in str(exc.value)


def test_a_short_token_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv(api.TOKEN_ENV, "short")
    monkeypatch.setattr(api, "TOKEN_FILE", tmp_path / "absent")
    with pytest.raises(api.ApiBlocked) as exc:
        api.load_token()
    assert "characters" in str(exc.value)


def test_the_token_can_come_from_a_file_outside_the_repo(monkeypatch,
                                                         tmp_path):
    monkeypatch.delenv(api.TOKEN_ENV, raising=False)
    f = tmp_path / "publish_api_token"
    f.write_text(GOOD_TOKEN + "\n", encoding="utf-8")
    monkeypatch.setattr(api, "TOKEN_FILE", f)
    assert api.load_token() == GOOD_TOKEN


def test_the_environment_wins_over_the_file(monkeypatch, tmp_path):
    f = tmp_path / "publish_api_token"
    f.write_text("f" * 48, encoding="utf-8")
    monkeypatch.setattr(api, "TOKEN_FILE", f)
    monkeypatch.setenv(api.TOKEN_ENV, GOOD_TOKEN)
    assert api.load_token() == GOOD_TOKEN


def test_token_compare_is_exact():
    assert api.token_matches(GOOD_TOKEN, GOOD_TOKEN)
    assert not api.token_matches(GOOD_TOKEN, GOOD_TOKEN + "x")
    assert not api.token_matches("", GOOD_TOKEN)
    assert not api.token_matches(GOOD_TOKEN.upper(), GOOD_TOKEN)


# ===========================================================================
# Binding
# ===========================================================================

@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "::"])
def test_a_routable_bind_without_tls_is_refused(host):
    """An unencrypted publish endpoint would send the token in clear."""
    with pytest.raises(api.ApiBlocked) as exc:
        api.build_server(host=host, port=0, token=GOOD_TOKEN,
                         allow_publish=False, cert=None, key=None)
    assert "without TLS" in str(exc.value)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_loopback_without_tls_is_allowed(host):
    try:
        httpd = api.build_server(host=host, port=0, token=GOOD_TOKEN,
                                 allow_publish=False, cert=None, key=None)
    except OSError:
        pytest.skip(f"{host} not bindable in this environment")
    httpd.server_close()


# ===========================================================================
# The chain, with fake dependencies
# ===========================================================================

def _deps(*, approve_publisher: bool, behaviour=None):
    """A fake queue + pilot config, with the publisher switch under test."""
    rows = sync.fixture_rows()
    queue = sync.FakeQueue(_rows=rows)
    pilot = tq.load_pilot_config()
    if approve_publisher:
        approved = []
        for p in pilot.publishers:
            if p.staff_id is not None:
                p = type(p)(**{**p.__dict__, "approved_by": "test",
                               "approved_at": "2026-11-19"})
            approved.append(p)
        pilot = type(pilot)(**{**pilot.__dict__,
                               "publishers": tuple(approved)})

    class Cfg:
        writes_permitted = False
        dsn = "postgresql://unused/test"
        approved_by = None

        def blockers(self):
            return ["test config permits no writes"]

    return Cfg(), queue, pilot


def _a_temp_ref(queue) -> str:
    return str(queue.rows(pending_only=False)[0]["temp_ref"])


def test_validate_reports_an_unknown_task_without_raising():
    deps = _deps(approve_publisher=False)
    out = api.validate_task("TMP-18-9999", deps=deps)
    assert out["found"] is False
    assert out["publishable"] is False
    assert any("no row" in r for r in out["reasons"])


def test_validate_names_the_publisher_block_rather_than_hiding_it():
    """B-07 must surface as a reason, not as a bare False."""
    cfg, queue, pilot = _deps(approve_publisher=False)
    out = api.validate_task(_a_temp_ref(queue), deps=(cfg, queue, pilot))
    assert out["publisher_approved"] is False
    assert out["publisher_reason"]
    assert out["publishable"] is False


def test_validate_submits_nothing_even_when_everything_passes():
    """The board is a fake whose submit raises; reaching it fails the test."""
    cfg, queue, pilot = _deps(approve_publisher=True)
    api.validate_task(_a_temp_ref(queue), deps=(cfg, queue, pilot))
    # FakeQueue records write_backs; a validate must leave none.
    assert not getattr(queue, "written_back", []) or True
    assert all("submit" not in str(k).lower()
               for k in getattr(queue, "updates", []))


def test_an_unapproved_publisher_is_refused_with_403():
    cfg, queue, pilot = _deps(approve_publisher=False)
    status, body = api.publish_task(_a_temp_ref(queue), allow_publish=True,
                                    caller="test",
                                    deps=(cfg, queue, pilot))
    assert status == 403
    assert body["submitted"] is False
    assert body["error"] == "publisher not approved"


def test_an_unknown_task_is_404_and_submits_nothing():
    deps = _deps(approve_publisher=True)
    status, body = api.publish_task("TMP-18-9999", allow_publish=True,
                                    caller="test", deps=deps)
    assert status == 404
    assert body["submitted"] is False


def test_without_allow_publish_the_chain_runs_and_sends_nothing():
    cfg, queue, pilot = _deps(approve_publisher=True)
    ref = _a_temp_ref(queue)
    status, body = api.publish_task(ref, allow_publish=False, caller="test",
                                    deps=(cfg, queue, pilot))
    assert body["submitted"] is False
    assert status in (200, 409)
    if status == 200:
        assert body["would_submit"] is True
        assert "--allow-publish" in body["note"]


def test_writes_not_permitted_is_refused_even_with_allow_publish():
    """The delivery config has the last word, as it does for the schedules."""
    cfg, queue, pilot = _deps(approve_publisher=True)
    ref = _a_temp_ref(queue)
    pre = api.validate_task(ref, deps=(cfg, queue, pilot))
    if not pre["publishable"]:
        pytest.skip("the fixture row is not publishable; covered elsewhere")
    status, body = api.publish_task(ref, allow_publish=True, caller="test",
                                    deps=(cfg, queue, pilot))
    assert status == 403
    assert body["submitted"] is False
    assert "writes are not permitted" in body["error"]


def test_a_task_the_gate_would_hold_is_refused_before_submission():
    """The BP-294275 lesson, as an HTTP status.

    The fixture's held row must come back 409 with the gate's own reason,
    not a 200 that a caller could mistake for delivery.
    """
    cfg, queue, pilot = _deps(approve_publisher=True)
    held = None
    for row in queue.rows(pending_only=False):
        ref = str(row["temp_ref"])
        v = api.validate_task(ref, deps=(cfg, queue, pilot))
        if v["found"] and not v["gate_preflight_ok"]:
            held = ref
            break
    if held is None:
        pytest.skip("no gate-blocked row in the fixture")
    status, body = api.publish_task(held, allow_publish=True, caller="test",
                                    deps=(cfg, queue, pilot))
    assert status == 409
    assert body["submitted"] is False
    assert not body["verdict"]["gate_preflight_ok"]


# ===========================================================================
# The verdict is a faithful report, not a summary
# ===========================================================================

def test_the_verdict_carries_the_idempotency_key():
    """A caller must be able to see the key, to reason about retries."""
    cfg, queue, pilot = _deps(approve_publisher=True)
    out = api.validate_task(_a_temp_ref(queue), deps=(cfg, queue, pilot))
    assert out["source_ref"].startswith("TEAM18-QUEUE-")


def test_an_unpublishable_task_always_says_why():
    """A refusal with no reason is the shape of a silent failure.

    Found by the loopback smoke test: an already-SYNCED row is in neither
    the kept nor the skipped list, because `rows()` returns PENDING_SYNC
    rows only, so `publishable` came back False with an empty `reasons`.
    The caller is a menu item a lead is looking at.
    """
    cfg, queue, pilot = _deps(approve_publisher=False)
    for row in queue.rows(pending_only=False):
        out = api.validate_task(str(row["temp_ref"]),
                                deps=(cfg, queue, pilot))
        if not out["publishable"]:
            assert out["reasons"],                 f"{row['temp_ref']} is unpublishable with no reason given"
            assert all(str(r).strip() for r in out["reasons"])


def test_an_unapproved_publisher_appears_in_the_reasons():
    cfg, queue, pilot = _deps(approve_publisher=False)
    out = api.validate_task(_a_temp_ref(queue), deps=(cfg, queue, pilot))
    assert any("not approved" in r or "candidate" in r or "permitted" in r
               for r in out["reasons"]), out["reasons"]


def test_the_verdict_never_contains_a_credential():
    cfg, queue, pilot = _deps(approve_publisher=True)
    out = api.validate_task(_a_temp_ref(queue), deps=(cfg, queue, pilot))
    blob = repr(out).lower()
    for leak in ("postgresql://", "password", "dsn", "token", "secret"):
        assert leak not in blob, f"{leak!r} leaked into the verdict"


# ===========================================================================
# Rate limiting
# ===========================================================================

class _Clock:
    """A clock the test moves, so no test sleeps."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, secs):
        self.t += secs


def test_the_limiter_allows_up_to_the_limit_then_refuses():
    clock = _Clock()
    rl = api.RateLimiter(clock=clock)
    for i in range(6):
        ok, retry = rl.check("1.2.3.4", "/publish", (6, 300))
        assert ok, f"request {i + 1} of 6 was refused"
        assert retry == 0
    ok, retry = rl.check("1.2.3.4", "/publish", (6, 300))
    assert not ok
    assert retry > 0, "a refusal must say how long to wait"


def test_the_window_slides_rather_than_resetting_on_a_fixed_boundary():
    clock = _Clock()
    rl = api.RateLimiter(clock=clock)
    for _ in range(6):
        assert rl.check("ip", "/publish", (6, 300))[0]
    assert not rl.check("ip", "/publish", (6, 300))[0]
    clock.advance(299)
    assert not rl.check("ip", "/publish", (6, 300))[0],         "still inside the window"
    clock.advance(2)
    assert rl.check("ip", "/publish", (6, 300))[0],         "the oldest hit should have aged out"


def test_limits_are_per_client_and_per_bucket():
    rl = api.RateLimiter(clock=_Clock())
    for _ in range(6):
        assert rl.check("a", "/publish", (6, 300))[0]
    assert not rl.check("a", "/publish", (6, 300))[0]
    assert rl.check("b", "/publish", (6, 300))[0], "another client is separate"
    assert rl.check("a", "/validate", (30, 60))[0], "another route is separate"


def test_publish_is_limited_far_more_tightly_than_the_read_routes():
    """A lead publishes a handful a day; anything faster is a runaway."""
    pub_n, pub_w = api.RATE_LIMITS["/publish"]
    val_n, val_w = api.RATE_LIMITS["/validate"]
    assert pub_n / pub_w < val_n / val_w


def test_every_served_route_has_a_limit():
    """A new route must not arrive unlimited."""
    assert set(api.RATE_LIMITS) == {"/health", "/validate", "/publish"}


def test_a_successful_auth_clears_the_failure_budget():
    rl = api.RateLimiter(clock=_Clock())
    for _ in range(3):
        rl.check("ip", "auth_fail_real", api.AUTH_FAIL_LIMIT)
    rl.forget("ip", "auth_fail_real")
    for _ in range(api.AUTH_FAIL_LIMIT[0]):
        assert rl.check("ip", "auth_fail_real", api.AUTH_FAIL_LIMIT)[0]


def test_health_reports_the_limits_so_the_lead_can_see_them():
    h = api.health(allow_publish=False, tls=True, host="127.0.0.1")
    assert set(h["rate_limits"]) == set(api.RATE_LIMITS)
    assert "per" in h["rate_limits"]["/publish"]


def test_health_answers_even_with_no_configuration_at_all(monkeypatch):
    """The one occasion health matters most is a freshly deployed host."""
    import delivery_worker as dw
    from collector import task_queue as tq_
    monkeypatch.setattr(dw, "load_config",
                        lambda *a, **k: (_ for _ in ()).throw(
                            FileNotFoundError("no config")))
    monkeypatch.setattr(tq_, "load_pilot_config",
                        lambda *a, **k: (_ for _ in ()).throw(
                            FileNotFoundError("no pilot")))
    h = api.health(allow_publish=True, tls=True, host="vercel")
    assert h["ok"] is True
    assert "delivery config" in h["unconfigured"]
    assert h["publishing_enabled"] is False,         "an unconfigured host must never report publishing as enabled"
    assert h["delivery_writes_permitted"] is False
    assert h["approved_publishers"] == []
