"""
Vercel-compatible FastAPI front end for the Team 18 publishing API.

    uvicorn api.index:app --host 127.0.0.1 --port 8787        # local
    (on Vercel this module is the function entry point: `app`)

WHAT THIS IS AND IS NOT
-----------------------
This is a *transport* swap, nothing more. `automation/publish_api.py`
already keeps its decisions in three transport-free functions -
`health()`, `validate_task()` and `publish_task()` - so converting to
FastAPI means re-exposing those three, not reimplementing them. Every
rule, gate, authorisation test and the `source_ref` idempotency lookup
stay exactly where they are, in `collector`.

If you find yourself adding a rule to this file, stop: it belongs in
`collector`, where the schedules and the stdlib server will also see it.

ROUTES - these are fixed by team18_queue_publish.gs, verified by
06_QA/tests/gs/test_queue_validation_gs.js:

    GET  /health      configuration only. Reads no task, submits nothing.
    POST /validate    the full verdict. Cannot submit, in any mode.
    POST /publish     the full chain, ending in fn_task_submit.

CONFIGURATION ON A SERVERLESS HOST
----------------------------------
Locally every secret is a file under `~/.eod_secrets/`. A Vercel function
has no persistent home directory, so each one must arrive as an
environment variable instead:

    EOD_PUBLISH_API_TOKEN      the bearer token (REQUIRED)
    TEAM18_DELIVERY_CONFIG     path to a delivery config, or...
    TEAM18_DELIVERY_JSON       ...the delivery config inline as JSON
    EOD_GSHEETS_SA_JSON        a Google **service account** key, inline
    RATE_LIMIT_BACKEND         "memory" (default) or "shared"
    RATE_LIMIT_REDIS_URL       required when the backend is "shared"

`TEAM18_DELIVERY_JSON` and `EOD_GSHEETS_SA_JSON` are materialised into
the function's writable temp directory at cold start and the paths handed
to the existing loaders, so `delivery_worker` and `google_credentials` are
not modified to understand a second configuration source.

WHY PUBLISHING IS STILL REFUSED HERE
------------------------------------
Two prerequisites are missing and this module will not pretend otherwise:

* the DSN available to this project is `ops_admin`, which holds
  INSERT/UPDATE/DELETE on all four tables. `require_least_privilege()`
  refuses to start a publish-enabled service with it, because a
  write-capable superuser on an internet-facing function is a worse risk
  than the endpoint it serves. Supply `apirame_ro` (SELECT plus EXECUTE
  on `fn_task_submit`) and the refusal lifts.
* `RATE_LIMIT_BACKEND=memory` is per-instance. Vercel runs many
  instances, so an in-memory limit is not a limit. Publishing with the
  memory backend is refused for the same reason.

Both are deliberate hard stops, not warnings. A deployment that cannot
rate-limit and runs as a write-capable role is not a deployment to put a
publish button in front of.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))


# ---------------------------------------------------------------------------
# Cold-start configuration: env -> the files the existing loaders expect
# ---------------------------------------------------------------------------

def materialise_env_secrets(tmpdir: str | None = None) -> dict[str, str]:
    """Write inline JSON secrets to temp files and point the loaders at them.

    Returns what it wrote, for the tests and for /health. Values are never
    returned, only the variable names and the paths.
    """
    written: dict[str, str] = {}
    base = Path(tmpdir or tempfile.mkdtemp(prefix="team18-cfg-"))
    base.mkdir(parents=True, exist_ok=True)

    inline = os.environ.get("TEAM18_DELIVERY_JSON")
    if inline and not os.environ.get("TEAM18_DELIVERY_CONFIG"):
        p = base / "team18_delivery.json"
        p.write_text(inline, encoding="utf-8")
        os.environ["TEAM18_DELIVERY_CONFIG"] = str(p)
        written["TEAM18_DELIVERY_JSON"] = str(p)

    sa = os.environ.get("EOD_GSHEETS_SA_JSON")
    if sa and not os.environ.get("EOD_GSHEETS_CRED_FILE"):
        p = base / "gsheets_service_account.json"
        p.write_text(sa, encoding="utf-8")
        os.environ["EOD_GSHEETS_CRED_FILE"] = str(p)
        written["EOD_GSHEETS_SA_JSON"] = str(p)

    return written


materialise_env_secrets()

import publish_api as core                        # noqa: E402


# ---------------------------------------------------------------------------
# Deployment safety gates
# ---------------------------------------------------------------------------

#: Roles that must never back a publish-enabled deployment.
FORBIDDEN_DSN_ROLES = ("ops_admin", "postgres", "root", "admin")


def dsn_role(dsn: str) -> str | None:
    """The role in a DSN, without parsing out anything secret."""
    import re
    m = re.match(r"^\w+://([^:/@?]+)", dsn or "")
    return m.group(1) if m else None


def least_privilege_blockers() -> list[str]:
    """Why this configuration must not publish. Empty means it may."""
    out: list[str] = []
    try:
        import delivery_worker as dw
        role = dsn_role(dw.load_config(None).dsn or "")
    except Exception as exc:                      # noqa: BLE001
        return [f"the delivery configuration could not be read: "
                f"{type(exc).__name__}"]
    if role is None:
        out.append("the DSN names no role, so least privilege cannot be "
                   "verified")
    elif role.lower() in FORBIDDEN_DSN_ROLES:
        out.append(
            f"the DSN role is {role!r}, which is write-capable on all four "
            f"tables. Supply a least-privilege role (SELECT plus EXECUTE on "
            f"fn_task_submit) before enabling publishing.")
    backend = os.environ.get("RATE_LIMIT_BACKEND", "memory").lower()
    if backend == "memory":
        out.append(
            "RATE_LIMIT_BACKEND is 'memory', which is per-instance. A "
            "serverless deployment needs RATE_LIMIT_BACKEND=shared with "
            "RATE_LIMIT_REDIS_URL, or the configured limits are not "
            "enforced.")
    elif backend == "shared" and not os.environ.get("RATE_LIMIT_REDIS_URL"):
        out.append("RATE_LIMIT_BACKEND is 'shared' but RATE_LIMIT_REDIS_URL "
                   "is not set.")
    return out


def publishing_enabled() -> bool:
    """Publishing requires the flag AND a configuration fit to publish from."""
    if os.environ.get("ALLOW_PUBLISH", "").lower() not in ("1", "true", "yes"):
        return False
    return not least_privilege_blockers()


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

class SharedRateLimiter:
    """The shared-state limiter a serverless deployment needs.

    Not implemented against a backend yet, and it says so rather than
    silently degrading to per-instance counting. `least_privilege_blockers`
    refuses to let a publish-enabled service start on the memory backend,
    so the only way to reach this class is to configure a backend - at
    which point this is the one place to wire it.
    """

    def __init__(self, url: str):
        self.url = url

    def check(self, key: str, bucket: str, limit):
        raise NotImplementedError(
            "the shared rate-limit backend is not wired up. Set "
            "RATE_LIMIT_BACKEND=memory for a single-instance host, or "
            "implement this against the configured store.")


def build_limiter():
    backend = os.environ.get("RATE_LIMIT_BACKEND", "memory").lower()
    if backend == "shared":
        url = os.environ.get("RATE_LIMIT_REDIS_URL", "")
        if not url:
            raise RuntimeError("RATE_LIMIT_BACKEND=shared needs "
                               "RATE_LIMIT_REDIS_URL")
        return SharedRateLimiter(url)
    return core.RateLimiter()


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

class TaskRef(BaseModel):
    temp_ref: str = Field(min_length=1, max_length=40)
    publisher: str | None = Field(default=None, max_length=120)


app = FastAPI(
    title="Team 18 Publishing API",
    description=__doc__,
    docs_url=None, redoc_url=None, openapi_url=None,   # no public schema
)
app.state.limiter = None


def limiter():
    if app.state.limiter is None:
        app.state.limiter = build_limiter()
    return app.state.limiter


def client_key(request: Request) -> str:
    """The caller's address, trusting only Vercel's own forwarding header."""
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce_limit(request: Request, bucket: str) -> None:
    limit = core.RATE_LIMITS.get(bucket)
    if not limit:
        return
    ok, retry = limiter().check(client_key(request), bucket, limit)
    if not ok:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate limited", "bucket": bucket,
                    "retry_after_seconds": retry},
            headers={"Retry-After": str(retry)})


async def require_token(request: Request,
                        authorization: str = Header(default="")) -> str:
    """Bearer auth, constant-time, with its own failure budget."""
    enforce_limit(request, "/health" if request.url.path == "/health"
                  else request.url.path)
    prefix = "Bearer "
    presented = (authorization[len(prefix):].strip()
                 if authorization.startswith(prefix) else "")
    try:
        expected = core.load_token()
    except core.ApiBlocked as exc:
        # No token configured is a server fault, not a client one, and it
        # must never read as "authorised".
        raise HTTPException(status_code=503,
                            detail={"error": str(exc)}) from exc
    if not presented or not core.token_matches(presented, expected):
        raise HTTPException(
            status_code=401,
            detail={"error": "missing bearer token" if not presented
                    else "invalid token"})
    return presented


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(HTTPException)
async def http_exception(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {
        "error": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail,
                        headers=exc.headers or {})


@app.get("/health")
async def get_health(_: str = Depends(require_token)):
    body = core.health(allow_publish=publishing_enabled(), tls=True,
                       host=os.environ.get("VERCEL_URL", "local"))
    body["transport"] = "fastapi"
    body["deployment_blockers"] = least_privilege_blockers()
    body["rate_limit_backend"] = os.environ.get("RATE_LIMIT_BACKEND",
                                                "memory")
    return body


@app.post("/validate")
async def post_validate(body: TaskRef, _: str = Depends(require_token)):
    return {"validate_only": True,
            "verdict": core.validate_task(body.temp_ref)}


@app.post("/publish")
async def post_publish(body: TaskRef, _: str = Depends(require_token)):
    status, out = core.publish_task(
        body.temp_ref,
        allow_publish=publishing_enabled(),
        caller=body.publisher or "unnamed")
    if status != 200:
        raise HTTPException(status_code=status, detail=out)
    return out


@app.get("/")
async def root():
    # No auth, no data: a bare liveness marker so a misconfigured
    # PH_PUBLISH_API_URL is diagnosable without a token.
    return {"service": "team18-publish-api",
            "routes": ["/health", "/validate", "/publish"],
            "note": "all routes require a bearer token"}
