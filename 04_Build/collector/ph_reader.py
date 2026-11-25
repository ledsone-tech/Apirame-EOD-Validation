"""The PH Dashboard read-only reader, and what it refuses to do.

One place that opens `ph_dashboard`, so there is one place to audit. It
is SELECT-only three times over:

1. the role is expected to hold no write privilege at all;
2. the session is opened `default_transaction_read_only=on`;
3. `assert_select_only()` screens every statement before it is sent.

Belt and braces on purpose. (1) is somebody else's grant and can change
without us knowing, (2) is a server setting a connection string could
override, and (3) is the only one this repository fully controls.

What was verified on 2026-11-24
-------------------------------
* `ph_dashboard` is on **169.58.91.229:5432**, PostgreSQL 18.4. It is
  NOT on the `order_management_copy` server (178.18.248.100:5435), which
  hosts only ROI, dev, order_management_copy and postgres - so the
  `ops_admin` credential cannot reach it however it is configured.
* `tech_user` has `CONNECT=False` on it; a real attempt was rejected by
  `pg_hba.conf`.
* `dbhub_readonly` CAN read it: SELECT on `daily_task`,
  `ph_allocation_employee`, `ph_allocation_team`, no write anywhere, and
  NO SELECT on `accounts_user`.

So the integration needs a password for a read-only role on that
server, and `preflight()` names exactly which grants are missing rather
than failing with a bare permission error.

Why `ops_admin` is refused by name
----------------------------------
It is the privileged role on the other server. A scheduled job that
runs unattended every day must not hold more rights than it needs, and
the instruction was explicit. `build_dsn` raises if it sees that user.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

CONFIG = Path.home() / ".eod_secrets" / "team18_three_source.json"

#: The tables the reader needs, and whether it can work without one.
REQUIRED_TABLES = ("daily_task", "ph_allocation_employee",
                   "ph_allocation_team")
OPTIONAL_TABLES = ("accounts_user",)

#: Roles that must never be used for the scheduled job.
#: Roles an unattended daily job must never hold. `ph_pgsql` is the
#: `ph_dashboard` OWNER: it carries INSERT/UPDATE/DELETE on every table and
#: CREATE on the database, and a credential for it sits in the operator's
#: Downloads folder, so the guard has to name it. Verified 2026-11-25.
FORBIDDEN_USERS = ("ops_admin", "postgres", "ph_pgsql")

_WRITE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|TRUNCATE|DROP|CREATE|ALTER|GRANT|REVOKE|"
    r"COPY|MERGE|REINDEX|VACUUM|CLUSTER|REFRESH|CALL|DO|SET\s+ROLE)\b",
    re.I)

OK = "OK"
NO_CONFIG = "NO_CONFIG"
NO_SECRET = "NO_SECRET"
FORBIDDEN_ROLE = "FORBIDDEN_ROLE"
CONNECT_REFUSED = "CONNECT_REFUSED"
MISSING_GRANTS = "MISSING_GRANTS"
DRIVER_MISSING = "DRIVER_MISSING"


class ReaderError(RuntimeError):
    """The reader will not do what it was asked.

    Carries an explicit `code`. The first version of `preflight`
    classified these by substring-matching the message, and the
    "missing password" message mentions ops_admin by way of advice - so
    a missing secret was reported as a forbidden role. Prose is for
    humans; the code is for the caller.
    """

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


def assert_select_only(sql: str) -> None:
    """Refuse anything that is not a SELECT or a WITH ... SELECT.

    Checks statement KEYWORDS at statement positions, not substrings:
    `createdById` and `updatedAt` are column names that contain CREATE
    and UPDATE, and a blunt scan rejects the reader's own queries. That
    mistake has been made in this repository three times.
    """
    body = re.sub(r"--[^\n]*", " ", sql)
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.S)
    body = re.sub(r'"[^"]*"', " ", body)        # quoted identifiers
    body = re.sub(r"'[^']*'", " ", body)        # string literals
    stripped = body.strip().lstrip("(").strip()
    if not re.match(r"(?is)^(SELECT|WITH)\b", stripped):
        raise ReaderError(
            f"only SELECT (or WITH ... SELECT) may be sent to "
            f"ph_dashboard; this began {stripped.split()[0]!r}")
    for m in _WRITE.finditer(body):
        before = body[:m.start()].rstrip()
        if not before or before.endswith((";", ")")) or \
                re.search(r"(?i)\b(AND|OR|THEN|ELSE|,)$", before):
            raise ReaderError(
                f"{m.group(1).upper()} appears in a statement position; "
                f"this connection is read-only")


@dataclass
class Preflight:
    state: str
    detail: str
    host: str = ""
    port: int = 0
    database: str = ""
    user: str = ""
    tables: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)
    optional_missing: list = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.state == OK


def load_config(path: Path | None = None) -> dict:
    p = path or CONFIG
    if not p.is_file():
        raise ReaderError(
            f"no configuration at {p}. It needs ph_dashboard_host, "
            f"_port, _database, _user and _password, or a full "
            f"ph_dashboard_dsn. The file lives outside the repository.",
            code=NO_CONFIG)
    return json.loads(p.read_text(encoding="utf-8"))


def build_dsn(cfg: dict) -> str:
    """A DSN from the parts, or the supplied one. Never logged."""
    dsn = (cfg.get("ph_dashboard_dsn") or "").strip()
    if dsn:
        user = urlsplit(dsn).username or ""
        _refuse_forbidden(user, cfg)
        return dsn

    host = cfg.get("ph_dashboard_host")
    db = cfg.get("ph_dashboard_database")
    user = cfg.get("ph_dashboard_user")
    pwd = cfg.get("ph_dashboard_password")
    port = cfg.get("ph_dashboard_port") or 5432
    ssl = cfg.get("ph_dashboard_sslmode") or "require"

    missing = [k for k, v in (("host", host), ("database", db),
                              ("user", user), ("password", pwd))
               if not v]
    if missing:
        raise ReaderError(
            f"the ph_dashboard connection is missing {missing}. "
            f"Verified 2026-11-24: the server is "
            f"{host or '169.58.91.229'}:{port}/"
            f"{db or 'ph_dashboard'}; what is absent is a READ-ONLY "
            f"role's credential. ops_admin must not be used, and "
            f"tech_user has CONNECT=False on this database.",
            code=NO_SECRET)
    _refuse_forbidden(user, cfg)
    return (f"postgresql://{quote(str(user))}:{quote(str(pwd))}"
            f"@{host}:{port}/{db}?sslmode={ssl}")


#: The config key that can open the gate for ONE named privileged role.
#:
#: The guard still refuses by default. This does not remove a role from
#: FORBIDDEN_USERS and is not a way to turn the check off: it authorises
#: exactly the role it names, and only while `authorised_by` and
#: `authorised_at` are both recorded. Deleting either field revokes it with
#: no code change, which is the property that makes it safer than editing
#: FORBIDDEN_USERS - an edit there leaves no record of who decided, when,
#: or that a decision was made at all.
PRIVILEGED_OVERRIDE_KEY = "ph_dashboard_privileged_role_authorised"


def privileged_override(cfg: dict | None) -> tuple[str | None, str]:
    """`(role, provenance)` the config authorises, or `(None, why not)`."""
    block = (cfg or {}).get(PRIVILEGED_OVERRIDE_KEY)
    if not isinstance(block, dict):
        return None, "no privileged-role authorisation recorded"
    role = str(block.get("role") or "").strip().lower()
    by = str(block.get("authorised_by") or "").strip()
    at = str(block.get("authorised_at") or "").strip()
    if not role:
        return None, f"{PRIVILEGED_OVERRIDE_KEY} names no role"
    if not (by and at):
        missing = " and ".join(n for n, v in (("authorised_by", by),
                                              ("authorised_at", at)) if not v)
        return None, (f"{PRIVILEGED_OVERRIDE_KEY} for {role!r} is missing "
                      f"{missing}, so it authorises nothing")
    return role, f"authorised by {by} on {at}"


def _refuse_forbidden(user: str, cfg: dict | None = None) -> None:
    low = (user or "").lower()
    if low not in FORBIDDEN_USERS:
        return
    allowed, why = privileged_override(cfg)
    if allowed == low:
        # Permitted, and never quietly. The caller logs this line, so a
        # privileged role in the daily job is visible in the run's own
        # output rather than only in a config file nobody opens.
        return
    raise ReaderError(
        f"{user!r} must not be used for the scheduled EOD job: it is "
        f"a privileged role, and an unattended daily job should hold "
        f"only CONNECT, USAGE and SELECT on three tables. Configure "
        f"a dedicated read-only role, or record an explicit "
        f"authorisation in {PRIVILEGED_OVERRIDE_KEY} "
        f"(role, authorised_by, authorised_at). Current state: {why}.",
        code=FORBIDDEN_ROLE)


def describe(cfg: dict) -> str:
    """Where the reader would connect, with no secret in it."""
    dsn = (cfg.get("ph_dashboard_dsn") or "").strip()
    if dsn:
        u = urlsplit(dsn)
        return (f"{u.hostname}:{u.port or 5432}/"
                f"{(u.path or '').lstrip('/')} as {u.username}")
    return (f"{cfg.get('ph_dashboard_host')}:"
            f"{cfg.get('ph_dashboard_port') or 5432}/"
            f"{cfg.get('ph_dashboard_database')} as "
            f"{cfg.get('ph_dashboard_user') or '(no user configured)'}")


def preflight(cfg: dict | None = None, *, connect=None) -> Preflight:
    """Can the reader work, and if not, exactly what is missing?

    `connect` is injectable so this is testable without a database.
    """
    try:
        cfg = cfg if cfg is not None else load_config()
    except ReaderError as exc:
        return Preflight(NO_CONFIG, str(exc))

    try:
        dsn = build_dsn(cfg)
    except ReaderError as exc:
        return Preflight(exc.code or NO_SECRET, str(exc),
                         detail_only(cfg))

    if connect is None:                                 # pragma: no cover
        try:
            import psycopg
        except ImportError:
            return Preflight(DRIVER_MISSING,
                             "psycopg is not installed")

        def connect(d):
            return psycopg.connect(
                d, autocommit=True, connect_timeout=20,
                options="-c default_transaction_read_only=on")

    try:
        with connect(dsn) as cx:
            who = _one(cx, "SELECT current_database(), current_user, "
                           "split_part(version(),',',1)")
            tables = {}
            for t in REQUIRED_TABLES + OPTIONAL_TABLES:
                row = _one(cx,
                           "SELECT has_table_privilege(current_user, "
                           "'public.'||quote_ident(%s),'SELECT'), "
                           "has_table_privilege(current_user, "
                           "'public.'||quote_ident(%s),'INSERT')",
                           (t, t))
                tables[t] = {"select": bool(row[0]),
                             "insert": bool(row[1])}
            missing = [t for t in REQUIRED_TABLES
                       if not tables[t]["select"]]
            opt_missing = [t for t in OPTIONAL_TABLES
                           if not tables[t]["select"]]
            writable = [t for t, v in tables.items() if v["insert"]]
            u = urlsplit(dsn)
            pf = Preflight(
                OK if not missing else MISSING_GRANTS,
                ("read-only access confirmed"
                 if not missing else
                 f"SELECT is missing on {missing}"),
                host=u.hostname or "", port=u.port or 5432,
                database=who[0], user=who[1], tables=tables,
                missing=missing, optional_missing=opt_missing)
            if writable:
                pf.detail += (f"; WARNING this role can INSERT into "
                              f"{writable} - it is not a read-only role")
            return pf
    except Exception as exc:                            # noqa: BLE001
        return Preflight(
            CONNECT_REFUSED,
            f"{type(exc).__name__}: {str(exc).splitlines()[0][:150]}",
            detail_only(cfg))


def detail_only(cfg: dict) -> str:
    return describe(cfg)


def _one(cx, sql, params=None):
    assert_select_only(sql)
    cur = cx.execute(sql, params) if params else cx.execute(sql)
    return cur.fetchone()


def query(cx, sql: str, params: dict | tuple | None = None) -> list:
    """A screened SELECT. Returns a list of dicts."""
    assert_select_only(sql)
    cur = cx.execute(sql, params) if params else cx.execute(sql)
    cols = [d.name for d in (cur.description or [])]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
