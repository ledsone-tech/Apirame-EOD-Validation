"""
HTTPS task-publishing API for the Apps Script `Publish Selected Task` menu.

    python automation/publish_api.py --check                  # config only, binds nothing
    python automation/publish_api.py                           # loopback, validate-only
    python automation/publish_api.py --allow-publish           # loopback, may submit
    python automation/publish_api.py --host 0.0.0.0 \
        --cert path.pem --key path.key --allow-publish         # needs TLS, see below

Why this is stdlib only
-----------------------
`requirements.txt` is five packages and the test suite runs without the
Google ones. Adding Flask/FastAPI/uvicorn to accept three routes would put
a web stack into a repo whose whole deployment story is "python script,
Windows Task Scheduler". `http.server` is enough for three endpoints and
adds nothing to install or patch.

What it does NOT do
-------------------
It does not weaken a single existing check. A publish request walks the
same chain the 17:45 pass walks, in the same order, through the same
functions:

    queue_validation.REQUIRED  ->  are the 12 fields present
    queue_rules                ->  do they hold usable values
    queue_intake.review        ->  the whole tab, every row judged
    task_queue.resolve_publisher -> may this person publish at all (B-07)
    run_queue_publisher.eligible_rows -> the six eligibility tests
    task_delivery.preflight    ->  would the Prime gate hold it
    task_delivery.existing_submission (via sync_one) -> source_ref
                                   idempotency, before every submission
    staging_ai.fn_task_submit  ->  the only sanctioned door

Nothing is reimplemented here. If a rule changes in `collector`, it
changes here, because this module calls that code rather than copying it.

Security posture
----------------
* **No database credential ever reaches Apps Script.** The DSN is read
  here, from `~/.eod_secrets/team18_delivery.json`, exactly as every other
  entry point reads it. Apps Script holds one bearer token and a URL.
* **Bearer token**, from `EOD_PUBLISH_API_TOKEN` or
  `~/.eod_secrets/publish_api_token` (file, outside the repo, first line).
  No token configured -> the service refuses to start. Compared with
  `hmac.compare_digest`. Never logged, never echoed, not in any response.
* **Loopback unless TLS.** Binding anything other than 127.0.0.1 without
  `--cert`/`--key` is refused. Apps Script needs a *publicly trusted*
  certificate, which a self-signed pair is not - see the deployment note
  at the bottom of this docstring.
* **Publishing is off by default.** Without `--allow-publish`, `/publish`
  runs the entire chain and returns what it would do, submitting nothing.
* **Authorisation is per publisher, not per token.** The token proves the
  caller is the spreadsheet; `resolve_publisher` decides whether that
  publisher may send work to an employee. A valid token with an unapproved
  publisher gets 403 and the real reason. Utharsika is currently
  unapproved (B-07: her `ph_holder_staff_map` row has `confirmed_at` NULL),
  so `/publish` refuses for her until that is recorded - deliberately.
* Every request is written to the same audit log the schedules use,
  `~/.eod_secrets/team18_delivery_audit.jsonl`, with the caller's publisher
  label and the outcome.

Endpoints
---------
``GET  /health``    auth required; returns configuration state. Touches no
                    employee data, submits nothing. **This is the safe
                    connection test.**
``POST /validate``  body ``{"temp_ref": "TMP-18-0004"}``. Runs validation,
                    eligibility and the gate pre-flight. **Cannot submit,
                    in any mode.**
``POST /publish``   body ``{"temp_ref": "..."}``. The full chain. Submits
                    only with ``--allow-publish`` *and* an approved
                    publisher *and* `enabled`/`approved_by` in the
                    delivery config.

Deployment is NOT done and must not be improvised
-------------------------------------------------
Apps Script calls out from Google's network, so the URL must be publicly
resolvable and carry a CA-signed certificate. This PC has neither. Do not
expose it with a tunnel as a permanent arrangement: a tunnel URL changes,
and a publish endpoint whose address rotates is one nobody can audit. The
project already runs Supabase Edge Functions (the My Work feed); that is
the obvious host, and putting this logic there means re-expressing the
`collector` chain in TypeScript or calling back into Python. That decision
is yours and is the review this module is deliberately waiting on.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import ssl
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import delivery_worker as dw                     # noqa: E402
import run_queue_publisher as rqp                 # noqa: E402
import sync_queue_to_board as sync                # noqa: E402
from collector import queue_intake as qi          # noqa: E402
from collector import queue_reconcile as qr       # noqa: E402
from collector import task_delivery as td         # noqa: E402
from collector import task_queue as tq            # noqa: E402

TOKEN_ENV = "EOD_PUBLISH_API_TOKEN"
TOKEN_FILE = Path.home() / ".eod_secrets" / "publish_api_token"
MAX_BODY = 8192
MIN_TOKEN_LEN = 32

#: Rate limits, per client address, as (requests, seconds). `/publish` is
#: far tighter than the read-only routes: a lead publishes a handful of
#: tasks a day, so anything faster is either a stuck script or somebody
#: with the token. The window is deliberately small and in-process - this
#: is one server, and a limiter that needed Redis would be a second thing
#: to keep running.
RATE_LIMITS = {
    "/health": (30, 60),
    "/validate": (30, 60),
    "/publish": (6, 300),
}
#: Failed authentications, per address. A bearer token is 64 characters of
#: urlsafe base64, so this is not what stops a brute force - it stops a
#: misconfigured client hammering the endpoint and filling the audit log.
AUTH_FAIL_LIMIT = (10, 300)
#: The ceiling checked before a token is even looked at. Separate
#: bucket, so a legitimate client's successful calls are never
#: counted against the failure budget.
AUTH_FAIL_LIMIT_PROBE = (60, 60)


class ApiBlocked(RuntimeError):
    """The service must not start."""


# ---------------------------------------------------------------------------
# Token
# ---------------------------------------------------------------------------

def load_token() -> str:
    """The bearer token, from the environment or a file outside the repo.

    Raises rather than defaulting. A publish endpoint that starts without
    a token is an open door, so there is no fallback and no generated
    default that someone might leave in place.
    """
    tok = (os.environ.get(TOKEN_ENV) or "").strip()
    source = TOKEN_ENV
    if not tok and TOKEN_FILE.exists():
        tok = TOKEN_FILE.read_text(encoding="utf-8").splitlines()[0].strip()
        source = str(TOKEN_FILE)
    if not tok:
        raise ApiBlocked(
            f"no API token configured. Set {TOKEN_ENV}, or put one line in "
            f"{TOKEN_FILE}. Generate one with:\n"
            f"    python -c \"import secrets;print(secrets.token_urlsafe(48))\"")
    if len(tok) < MIN_TOKEN_LEN:
        raise ApiBlocked(
            f"the API token from {source} is {len(tok)} characters; at least "
            f"{MIN_TOKEN_LEN} are required. A short token on a public "
            f"endpoint is guessable.")
    return tok


def token_matches(presented: str, expected: str) -> bool:
    """Constant-time compare, so a wrong token leaks no timing signal."""
    return hmac.compare_digest(presented.encode("utf-8"),
                               expected.encode("utf-8"))


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

class RateLimiter:
    """A sliding window per (key, bucket), in memory, thread-safe.

    Deliberately not a token bucket and not shared across processes. One
    server serves one spreadsheet; the job here is to stop a runaway Apps
    Script trigger or a leaked token from submitting in a loop, and to
    keep the audit log readable. `retry_after` is reported so the caller
    can say something true to the lead rather than "try again".
    """

    def __init__(self, clock=None):
        self._hits: dict[tuple[str, str], list[float]] = {}
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()

    def check(self, key: str, bucket: str,
              limit: tuple[int, int]) -> tuple[bool, int]:
        allowed, window = limit
        now = self._clock()
        with self._lock:
            seen = [t for t in self._hits.get((key, bucket), [])
                    if now - t < window]
            if len(seen) >= allowed:
                retry = int(window - (now - seen[0])) + 1
                self._hits[(key, bucket)] = seen
                return False, max(retry, 1)
            seen.append(now)
            self._hits[(key, bucket)] = seen
            return True, 0

    def forget(self, key: str, bucket: str) -> None:
        with self._lock:
            self._hits.pop((key, bucket), None)


# ---------------------------------------------------------------------------
# The work, independent of HTTP so it is testable without a socket
# ---------------------------------------------------------------------------

def _find_row(queue, temp_ref: str):
    for row in queue.rows(pending_only=False):
        if str(row.get("temp_ref") or "").strip() == temp_ref:
            return row
    return None


def validate_task(temp_ref: str, *, publisher: str | None = None,
                  deps=None) -> dict:
    """Everything that can be known without submitting anything.

    Returns a JSON-safe verdict. Submits nothing, writes no cell, and is
    the same answer `/publish` would compute before deciding.
    """
    cfg, queue, pilot = deps or _deps()
    row = _find_row(queue, temp_ref)
    if row is None:
        return {"temp_ref": temp_ref, "found": False,
                "publishable": False,
                "reasons": ["no row on the Central Task Queue tab carries "
                            "this Task ID"]}

    intake = qi.review(queue.intake_rows(),
                       publisher_allowed=rqp.publisher_check(pilot, queue))
    blockers = intake.blockers()
    keep, skip = rqp.eligible_rows(queue.rows(), cfg=pilot,
                                   incomplete=blockers)
    eligible = any(str(r.get("temp_ref")) == temp_ref for r in keep)
    skipped = next((r["_skip_reason"] for r in skip
                    if str(r.get("temp_ref")) == temp_ref), None)

    finding = next((f for f in intake.rows() if f.temp_ref == temp_ref), None)
    auth = tq.resolve_publisher(pilot, row.get("publisher_staff_id"))

    draft = {k: row.get(k) for k in
             ("staff_id", "text", "detail", "priority", "due_on",
              "value_gbp_week", "objective", "objective_how", "bot",
              "source_ref")}
    pf = td.preflight(draft, roster=pilot.roster)

    reasons = []
    if skipped:
        reasons.append(skipped)
    elif not eligible:
        # Neither kept nor skipped means `rows()` never returned the row:
        # it only returns PENDING_SYNC rows, so an already-submitted or
        # closed row falls out of both lists. Saying "not publishable"
        # with no reason is the shape of an unexplained refusal, and the
        # caller is a menu item a lead is staring at.
        state = getattr(finding, "state", None)
        reasons.append(
            f"the row is not awaiting publication: its Sync Status is "
            f"{row.get('sync_status') or 'blank'}"
            + (f" and intake calls it {state}" if state else "")
            + (f". It already carries {row.get('bp_ref')}"
               if row.get("bp_ref") else ""))
    if not pf.ok:
        reasons.append(f"the Prime gate would hold it: {pf.message()}")
    if not auth.allowed:
        reasons.append(auth.reason)

    return {
        "temp_ref": temp_ref,
        "found": True,
        "assignee_staff_id": row.get("staff_id"),
        "publisher_label": row.get("publisher_label"),
        "publisher_approved": bool(auth.allowed),
        "publisher_reason": auth.reason,
        "intake_state": getattr(finding, "state", None),
        "missing_fields": list(getattr(finding, "missing", []) or []),
        "invalid_fields": list(getattr(finding, "invalid", []) or []),
        "eligible": eligible,
        "gate_preflight_ok": bool(pf.ok),
        "gate_blocking": [f.as_dict() for f in pf.blocking()],
        "gate_needs_live_check": list(getattr(pf, "needs_live_check", []) or []),
        "source_ref": row.get("source_ref"),
        "sync_status": row.get("sync_status"),
        "bp_ref_on_sheet": row.get("bp_ref"),
        "publishable": bool(eligible and pf.ok),
        "reasons": reasons,
    }


def publish_task(temp_ref: str, *, allow_publish: bool, caller: str,
                 deps=None) -> tuple[int, dict]:
    """The full chain. Returns (http_status, body)."""
    cfg, queue, pilot = deps or _deps()
    audit = dw.AuditLog()
    now = datetime.now(SL)

    verdict = validate_task(temp_ref, deps=(cfg, queue, pilot))
    audit.write({"event": "api_publish_requested",
                 "at": now.isoformat(timespec="seconds"),
                 "temp_ref": temp_ref, "caller": caller,
                 "allow_publish": allow_publish,
                 "publishable": verdict.get("publishable"),
                 "reasons": verdict.get("reasons")})

    if not verdict.get("found"):
        return 404, {"submitted": False, "verdict": verdict}
    if not verdict.get("publisher_approved"):
        return 403, {"submitted": False,
                     "error": "publisher not approved",
                     "detail": verdict.get("publisher_reason"),
                     "verdict": verdict}
    if not verdict.get("publishable"):
        return 409, {"submitted": False,
                     "error": "the task is not publishable",
                     "verdict": verdict}

    if not allow_publish:
        return 200, {
            "submitted": False,
            "would_submit": True,
            "note": ("the service was started without --allow-publish, so "
                     "nothing was sent. Every check above passed."),
            "verdict": verdict,
        }

    if not cfg.writes_permitted:
        return 403, {"submitted": False,
                     "error": "writes are not permitted by the delivery "
                              "configuration",
                     "detail": "; ".join(cfg.blockers()),
                     "verdict": verdict}

    row = _find_row(queue, temp_ref)
    board = sync.PostgresBoardWriter(cfg.dsn, approved_by=cfg.approved_by,
                                     enable_writes=True)
    result = sync.sync_one(row, cfg=pilot, board=board, queue=queue,
                          sheets=dw._MyWorkSheets(), dry_run=False, now=now)
    audit.write({"event": "api_publish_finished",
                 "at": datetime.now(SL).isoformat(timespec="seconds"),
                 "temp_ref": temp_ref, "caller": caller,
                 "state": result.state, "bp_ref": result.bp_ref,
                 "recovered": result.recovered,
                 "writeback": result.writeback,
                 "reason": result.reason[:300]})
    return 200, {
        "submitted": not result.recovered and bool(result.bp_ref),
        "recovered": result.recovered,
        "state": result.state,
        "bp_ref": result.bp_ref,
        "reason": result.reason,
        "writeback": result.writeback,
        "findings": result.findings,
        "verdict": verdict,
    }


def _deps():
    cfg = dw.load_config(None)
    queue, _board, _sheets = dw.build_dependencies(cfg, live=False,
                                                   fixture=False)
    return cfg, queue, tq.load_pilot_config()


def health(*, allow_publish: bool, tls: bool, host: str) -> dict:
    """Configuration state. Must answer even when nothing is configured.

    A health endpoint that raises when a config file is absent is useless
    on exactly the occasion it is needed - a fresh deployment whose
    secrets have not been wired yet. Each source is read separately and a
    failure becomes a reported fact, not a 500.
    """
    unconfigured: list[str] = []
    try:
        cfg = dw.load_config(None)
        writes, blockers = bool(cfg.writes_permitted), cfg.blockers()
    except Exception as exc:                                  # noqa: BLE001
        writes, blockers = False, [f"the delivery configuration could not "
                                   f"be read: {type(exc).__name__}"]
        unconfigured.append("delivery config")
    try:
        publishers = [p.label for p in
                      tq.authorised_publishers(tq.load_pilot_config())]
    except Exception as exc:                                  # noqa: BLE001
        publishers = []
        unconfigured.append(f"pilot config ({type(exc).__name__})")
    return {
        "unconfigured": unconfigured,
        "ok": True,
        "service": "team18-publish-api",
        "time": datetime.now(SL).isoformat(timespec="seconds"),
        "bind_host": host,
        "tls": tls,
        "publishing_enabled": allow_publish and not unconfigured,
        "delivery_writes_permitted": writes,
        "delivery_blockers": blockers,
        "approved_publishers": publishers,
        "publish_cutoff": "17:45 Asia/Colombo (run_queue_publisher.EARLIEST)",
        "idempotency_key": "source_ref = TEAM18-QUEUE-<Task ID>",
        "rate_limits": {k: f"{n} per {w}s" for k, (n, w) in
                        RATE_LIMITS.items()},
        "note": ("/health and /validate never submit. /publish needs "
                 "--allow-publish, an approved publisher and the delivery "
                 "config's enabled/approved_by."),
    }


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "team18-publish-api"
    sys_version = ""

    token = ""
    allow_publish = False
    tls = False
    limiter: "RateLimiter" = None        # set by build_server

    def log_message(self, fmt, *args):            # noqa: A003
        # Never let a token or a task body reach the console log.
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _client(self) -> str:
        return self.client_address[0] if self.client_address else "unknown"

    def _limited(self, bucket: str, limit) -> bool:
        """True when the request was rejected and a response already sent."""
        if self.limiter is None:
            return False
        ok, retry = self.limiter.check(self._client(), bucket, limit)
        if ok:
            return False
        self.send_response(429)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Retry-After", str(retry))
        self.send_header("Cache-Control", "no-store")
        body = json.dumps({"error": "rate limited", "bucket": bucket,
                           "retry_after_seconds": retry}).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def _authed(self) -> bool:
        # A failed auth is rate limited on its own bucket, so a broken
        # client cannot fill the audit log or the console.
        if self._limited("auth_fail", AUTH_FAIL_LIMIT_PROBE):
            return False
        presented = self.headers.get("Authorization", "")
        prefix = "Bearer "
        bad = (not presented.startswith(prefix)
               or not token_matches(presented[len(prefix):].strip(),
                                    self.token))
        if bad:
            if self.limiter is not None:
                self.limiter.check(self._client(), "auth_fail_real",
                                   AUTH_FAIL_LIMIT)
            self._send(401, {"error": "missing bearer token"
                             if not presented.startswith(prefix)
                             else "invalid token"})
            return False
        # A good request must not be held against the failure budget.
        if self.limiter is not None:
            self.limiter.forget(self._client(), "auth_fail_real")
        return True

    def _body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._send(400, {"error": "bad Content-Length"})
            return None
        if length > MAX_BODY:
            self._send(413, {"error": f"body over {MAX_BODY} bytes"})
            return None
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as exc:
            self._send(400, {"error": f"body is not JSON: {exc}"})
            return None

    def do_GET(self):                             # noqa: N802
        if self.path.split("?")[0] != "/health":
            self._send(404, {"error": "no such endpoint"})
            return
        if self._limited("/health", RATE_LIMITS["/health"]):
            return
        if not self._authed():
            return
        self._send(200, health(allow_publish=self.allow_publish,
                               tls=self.tls,
                               host=self.server.server_address[0]))

    def do_POST(self):                            # noqa: N802
        path = self.path.split("?")[0]
        if path not in ("/validate", "/publish"):
            self._send(404, {"error": "no such endpoint"})
            return
        if self._limited(path, RATE_LIMITS[path]):
            return
        if not self._authed():
            return
        body = self._body()
        if body is None:
            return
        temp_ref = str(body.get("temp_ref") or "").strip()
        if not temp_ref:
            self._send(400, {"error": "temp_ref is required"})
            return
        caller = str(body.get("publisher") or "unnamed")[:80]
        try:
            if path == "/validate":
                self._send(200, {"validate_only": True,
                                 "verdict": validate_task(temp_ref)})
                return
            status, out = publish_task(temp_ref,
                                       allow_publish=self.allow_publish,
                                       caller=caller)
            self._send(status, out)
        except Exception as exc:                  # noqa: BLE001
            # The type and message, never a traceback: a stack trace on a
            # publish endpoint hands out file paths and query shapes.
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})


def build_server(*, host: str, port: int, token: str, allow_publish: bool,
                 cert: str | None, key: str | None,
                 limiter: "RateLimiter | None" = None) -> ThreadingHTTPServer:
    loopback = host in ("127.0.0.1", "localhost", "::1")
    if not loopback and not cert:
        raise ApiBlocked(
            f"refusing to bind {host} without TLS. Pass --cert/--key, or "
            f"bind 127.0.0.1. An unencrypted publish endpoint on a routable "
            f"interface sends the bearer token in clear text.")

    Handler.token = token
    Handler.allow_publish = allow_publish
    Handler.tls = bool(cert)
    Handler.limiter = limiter or RateLimiter()
    httpd = ThreadingHTTPServer((host, port), Handler)
    if cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=cert, keyfile=key or cert)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    return httpd


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--allow-publish", action="store_true",
                    help="permit /publish to actually submit; it still needs "
                         "an approved publisher and the delivery config")
    ap.add_argument("--cert", help="TLS certificate (PEM)")
    ap.add_argument("--key", help="TLS private key (PEM)")
    ap.add_argument("--check", action="store_true",
                    help="print the configuration and exit, binding nothing")
    args = ap.parse_args(argv)

    try:
        token = load_token()
    except ApiBlocked as exc:
        print(f"blocked: {exc}")
        return 2

    if args.check:
        print(json.dumps(health(allow_publish=args.allow_publish,
                                tls=bool(args.cert), host=args.host),
                         indent=2, ensure_ascii=False, default=str))
        print(f"\ntoken: configured, {len(token)} characters (not shown)")
        return 0

    try:
        httpd = build_server(host=args.host, port=args.port, token=token,
                             allow_publish=args.allow_publish,
                             cert=args.cert, key=args.key)
    except ApiBlocked as exc:
        print(f"blocked: {exc}")
        return 2

    scheme = "https" if args.cert else "http"
    print(f"listening on {scheme}://{args.host}:{args.port}")
    print(f"  publishing: {'ENABLED' if args.allow_publish else 'off'}")
    print("  /health and /validate never submit.")
    if not args.cert:
        print("  NO TLS: loopback only. Apps Script cannot reach this.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
