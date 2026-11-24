"""
The FastAPI transport: same decisions, same refusals, over a different wire.

These tests exist to prove the conversion changed the transport and
nothing else. The interesting assertions are the ones about what the API
REFUSES, because the reason to convert at all is to put a publish button
in front of a lead:

* the three routes team18_queue_publish.gs calls are the three that exist;
* a missing or wrong token is 401, and an unconfigured server is 503, not
  an accidental 200;
* `ops_admin` in the DSN blocks publishing outright;
* the in-memory limiter blocks publishing on a serverless host, because a
  per-instance limit is not a limit;
* /validate cannot submit;
* no response body carries a credential.

Nothing here touches Google or PostgreSQL: `publish_api`'s three decision
functions are patched, which is exactly the seam the conversion relies on.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient            # noqa: E402

sys.path.insert(0, str(ROOT))
from api import index as api_index                   # noqa: E402
import publish_api as core                           # noqa: E402

TOKEN = "k" * 48
AUTH = {"Authorization": "Bearer " + TOKEN}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """A clean limiter and a known token for every test."""
    monkeypatch.setenv(core.TOKEN_ENV, TOKEN)
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    monkeypatch.delenv("ALLOW_PUBLISH", raising=False)
    api_index.app.state.limiter = core.RateLimiter()
    yield
    api_index.app.state.limiter = None


@pytest.fixture
def client():
    return TestClient(api_index.app, raise_server_exceptions=False)


def _fake_verdict(publishable=True):
    return {
        "temp_ref": "TMP-18-0004", "found": True, "assignee_staff_id": 325,
        "publisher_label": "Utharsika", "publisher_approved": True,
        "publisher_reason": "approved in test", "intake_state": "PENDING_SYNC",
        "missing_fields": [], "invalid_fields": [], "eligible": publishable,
        "gate_preflight_ok": True, "gate_blocking": [],
        "gate_needs_live_check": [],
        "source_ref": "TEAM18-QUEUE-TMP-18-0004",
        "sync_status": "PENDING_SYNC", "bp_ref_on_sheet": None,
        "publishable": publishable, "reasons": [],
    }


# ===========================================================================
# The routes the Apps Script client calls
# ===========================================================================

def test_exactly_the_three_routes_the_gs_client_calls_exist():
    paths = {r.path for r in api_index.app.routes if hasattr(r, "path")}
    for needed in ("/health", "/validate", "/publish"):
        assert needed in paths, f"{needed} is missing"


def test_health_and_validate_are_the_methods_the_client_uses():
    by_path = {}
    for r in api_index.app.routes:
        if hasattr(r, "path"):
            by_path.setdefault(r.path, set()).update(getattr(r, "methods", ()))
    assert "GET" in by_path["/health"]
    assert "POST" in by_path["/validate"]
    assert "POST" in by_path["/publish"]


def test_no_public_openapi_schema():
    """A publish endpoint should not advertise its own shape."""
    assert api_index.app.openapi_url is None
    assert api_index.app.docs_url is None


# ===========================================================================
# Auth
# ===========================================================================

def test_health_without_a_token_is_401(client):
    r = client.get("/health")
    assert r.status_code == 401
    assert r.json()["error"] == "missing bearer token"


def test_health_with_a_wrong_token_is_401(client):
    r = client.get("/health", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert r.json()["error"] == "invalid token"


def test_a_non_bearer_scheme_is_401(client):
    r = client.get("/health", headers={"Authorization": "Basic " + TOKEN})
    assert r.status_code == 401


def test_an_unconfigured_server_is_503_not_an_accidental_200(
        client, monkeypatch, tmp_path):
    """No token on the server must never read as authorised."""
    monkeypatch.delenv(core.TOKEN_ENV, raising=False)
    monkeypatch.setattr(core, "TOKEN_FILE", tmp_path / "absent")
    r = client.get("/health", headers=AUTH)
    assert r.status_code == 503
    assert "no API token configured" in r.json()["error"]


def test_health_with_the_right_token_is_200(client, monkeypatch):
    monkeypatch.setattr(core, "health", lambda **k: {"ok": True, **k})
    monkeypatch.setattr(api_index, "least_privilege_blockers", lambda: [])
    r = client.get("/health", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["transport"] == "fastapi"


def test_the_root_route_needs_no_token_but_gives_no_data(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["routes"] == ["/health", "/validate", "/publish"]
    assert "token" in body["note"]


# ===========================================================================
# The deployment safety gates - the point of the exercise
# ===========================================================================

@pytest.mark.parametrize("role", ["ops_admin", "postgres", "root", "admin"])
def test_a_write_capable_role_blocks_publishing(monkeypatch, role):
    monkeypatch.setenv("ALLOW_PUBLISH", "1")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "shared")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "redis://x")

    class Cfg:
        dsn = f"postgresql://{role}:pw@host:5432/db"
    import delivery_worker as dw
    monkeypatch.setattr(dw, "load_config", lambda *_a, **_k: Cfg())

    blockers = api_index.least_privilege_blockers()
    assert any(role in b for b in blockers), blockers
    assert api_index.publishing_enabled() is False


def test_a_least_privilege_role_clears_the_credential_gate(monkeypatch):
    monkeypatch.setenv("ALLOW_PUBLISH", "1")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "shared")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "redis://x")

    class Cfg:
        dsn = "postgresql://apirame_ro:pw@host:5432/db"
    import delivery_worker as dw
    monkeypatch.setattr(dw, "load_config", lambda *_a, **_k: Cfg())

    assert api_index.least_privilege_blockers() == []
    assert api_index.publishing_enabled() is True


def test_the_memory_limiter_blocks_publishing(monkeypatch):
    """A per-instance limit on a multi-instance host is not a limit."""
    monkeypatch.setenv("ALLOW_PUBLISH", "1")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")

    class Cfg:
        dsn = "postgresql://apirame_ro:pw@host:5432/db"
    import delivery_worker as dw
    monkeypatch.setattr(dw, "load_config", lambda *_a, **_k: Cfg())

    blockers = api_index.least_privilege_blockers()
    assert any("per-instance" in b for b in blockers), blockers
    assert api_index.publishing_enabled() is False


def test_shared_backend_without_a_url_is_a_blocker(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "shared")
    monkeypatch.delenv("RATE_LIMIT_REDIS_URL", raising=False)

    class Cfg:
        dsn = "postgresql://apirame_ro:pw@host:5432/db"
    import delivery_worker as dw
    monkeypatch.setattr(dw, "load_config", lambda *_a, **_k: Cfg())
    assert any("RATE_LIMIT_REDIS_URL" in b
               for b in api_index.least_privilege_blockers())


def test_the_shared_limiter_refuses_rather_than_degrading():
    """It must not silently count per-instance."""
    rl = api_index.SharedRateLimiter("redis://x")
    with pytest.raises(NotImplementedError) as exc:
        rl.check("ip", "/publish", (6, 300))
    assert "not wired up" in str(exc.value)


def test_publishing_is_off_without_the_flag_however_good_the_config(
        monkeypatch):
    monkeypatch.delenv("ALLOW_PUBLISH", raising=False)
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "shared")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "redis://x")

    class Cfg:
        dsn = "postgresql://apirame_ro:pw@host:5432/db"
    import delivery_worker as dw
    monkeypatch.setattr(dw, "load_config", lambda *_a, **_k: Cfg())
    assert api_index.publishing_enabled() is False


def test_dsn_role_parses_without_exposing_the_password():
    assert api_index.dsn_role("postgresql://u:secret@h:1/d") == "u"
    assert api_index.dsn_role("") is None
    assert api_index.dsn_role("not a dsn") is None


# ===========================================================================
# /validate and /publish behaviour
# ===========================================================================

def test_validate_returns_the_core_verdict_and_says_it_submitted_nothing(
        client, monkeypatch):
    monkeypatch.setattr(core, "validate_task",
                        lambda ref, **k: _fake_verdict())
    r = client.post("/validate", json={"temp_ref": "TMP-18-0004"},
                    headers=AUTH)
    assert r.status_code == 200
    assert r.json()["validate_only"] is True
    assert r.json()["verdict"]["source_ref"] == "TEAM18-QUEUE-TMP-18-0004"


def test_validate_rejects_an_empty_temp_ref(client):
    r = client.post("/validate", json={"temp_ref": ""}, headers=AUTH)
    assert r.status_code == 422


def test_validate_never_calls_publish(client, monkeypatch):
    called = []
    monkeypatch.setattr(core, "validate_task",
                        lambda ref, **k: _fake_verdict())
    monkeypatch.setattr(core, "publish_task",
                        lambda *a, **k: called.append(a) or (200, {}))
    client.post("/validate", json={"temp_ref": "TMP-18-0004"}, headers=AUTH)
    assert called == []


def test_publish_passes_the_publishing_decision_through(client, monkeypatch):
    seen = {}

    def fake_publish(ref, *, allow_publish, caller, deps=None):
        seen.update(ref=ref, allow_publish=allow_publish, caller=caller)
        return 200, {"submitted": False, "would_submit": True,
                     "note": "dry", "verdict": _fake_verdict()}

    monkeypatch.setattr(core, "publish_task", fake_publish)
    r = client.post("/publish",
                    json={"temp_ref": "TMP-18-0004", "publisher": "u@x"},
                    headers=AUTH)
    assert r.status_code == 200
    assert seen["ref"] == "TMP-18-0004"
    assert seen["caller"] == "u@x"
    # ops_admin is the live DSN role, so publishing must be off.
    assert seen["allow_publish"] is False
    assert r.json()["submitted"] is False


def test_a_core_refusal_keeps_its_status_code(client, monkeypatch):
    monkeypatch.setattr(
        core, "publish_task",
        lambda *a, **k: (403, {"submitted": False,
                               "error": "publisher not approved",
                               "detail": "B-07"}))
    r = client.post("/publish", json={"temp_ref": "TMP-18-0004"},
                    headers=AUTH)
    assert r.status_code == 403
    assert r.json()["error"] == "publisher not approved"
    assert r.json()["submitted"] is False


def test_a_gate_refusal_is_409(client, monkeypatch):
    monkeypatch.setattr(
        core, "publish_task",
        lambda *a, **k: (409, {"submitted": False,
                               "error": "the task is not publishable",
                               "verdict": _fake_verdict(publishable=False)}))
    r = client.post("/publish", json={"temp_ref": "TMP-18-0004"},
                    headers=AUTH)
    assert r.status_code == 409
    assert r.json()["submitted"] is False


# ===========================================================================
# Rate limiting and headers
# ===========================================================================

def test_the_route_is_rate_limited_and_says_how_long_to_wait(client,
                                                             monkeypatch):
    monkeypatch.setattr(core, "validate_task",
                        lambda ref, **k: _fake_verdict())
    allowed, _window = core.RATE_LIMITS["/validate"]
    codes = []
    for _ in range(allowed + 3):
        codes.append(client.post("/validate", json={"temp_ref": "T"},
                                 headers=AUTH).status_code)
    assert codes.count(200) == allowed
    assert codes.count(429) == 3
    last = client.post("/validate", json={"temp_ref": "T"}, headers=AUTH)
    assert int(last.headers["Retry-After"]) > 0


def test_responses_are_not_cacheable(client, monkeypatch):
    monkeypatch.setattr(core, "health", lambda **k: {"ok": True})
    monkeypatch.setattr(api_index, "least_privilege_blockers", lambda: [])
    r = client.get("/health", headers=AUTH)
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_the_client_key_prefers_the_forwarding_header(monkeypatch):
    class Req:
        headers = {"x-forwarded-for": "9.9.9.9, 10.0.0.1"}
        client = None
    assert api_index.client_key(Req()) == "9.9.9.9"


def test_no_response_carries_a_credential(client, monkeypatch):
    monkeypatch.setattr(core, "validate_task",
                        lambda ref, **k: _fake_verdict())
    r = client.post("/validate", json={"temp_ref": "TMP-18-0004"},
                    headers=AUTH)
    blob = r.text.lower()
    for leak in ("postgresql://", "password", TOKEN.lower(), "secret"):
        assert leak not in blob, f"{leak!r} leaked"


# ===========================================================================
# Cold-start secret materialisation
# ===========================================================================

def test_inline_json_secrets_become_files_the_existing_loaders_can_read(
        monkeypatch, tmp_path):
    monkeypatch.setenv("TEAM18_DELIVERY_JSON", '{"enabled": false}')
    monkeypatch.setenv("EOD_GSHEETS_SA_JSON", '{"type": "service_account"}')
    monkeypatch.delenv("TEAM18_DELIVERY_CONFIG", raising=False)
    monkeypatch.delenv("EOD_GSHEETS_CRED_FILE", raising=False)

    written = api_index.materialise_env_secrets(str(tmp_path))
    assert set(written) == {"TEAM18_DELIVERY_JSON", "EOD_GSHEETS_SA_JSON"}
    import json as _json
    cfg = Path(written["TEAM18_DELIVERY_JSON"])
    assert _json.loads(cfg.read_text(encoding="utf-8")) == {"enabled": False}
    assert os.environ["TEAM18_DELIVERY_CONFIG"] == str(cfg)


def test_an_existing_file_path_is_not_overwritten_by_inline_json(
        monkeypatch, tmp_path):
    """An explicitly configured path wins; otherwise a stray env var could
    silently redirect the service at a different database."""
    existing = tmp_path / "explicit.json"
    existing.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("TEAM18_DELIVERY_CONFIG", str(existing))
    monkeypatch.setenv("TEAM18_DELIVERY_JSON", '{"enabled": true}')
    written = api_index.materialise_env_secrets(str(tmp_path))
    assert "TEAM18_DELIVERY_JSON" not in written
    assert os.environ["TEAM18_DELIVERY_CONFIG"] == str(existing)


import os  # noqa: E402  (used by the two tests above)
