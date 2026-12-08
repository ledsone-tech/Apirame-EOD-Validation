"""Reading the alignment source, and never letting a failure look like a zero.

Why psycopg2 here and not Django's ORM
--------------------------------------
Tamilselvan's `settings.py` declares one `DATABASES['default']` and no
routers. Adding a second alias for `order_management_copy` would mean editing
his settings, running his app's checks against a database it has never
opened, and trusting the ORM not to write - and the ORM offers no way to say
"this connection may not write". A psycopg2 connection opened with
``set_session(readonly=True)`` does, at the server. So this module:

* changes nothing in the host project's settings;
* opens its own connection, READ ONLY, autocommit, with a short timeout;
* screens every statement through `readonly.assert_read_only` first;
* **never raises into a view**. A failure is returned as a state, because a
  traceback on the page and an empty table on the page are the same bug: the
  reader cannot tell a broken source from a quiet day.

Credentials
-----------
Read at call time from a file **outside the repository**, default
``~/.eod_secrets/department_eod_dsn.json`` (override with
``DEPARTMENT_EOD_DSN_FILE``), shape ``{"dsn": "postgresql://..."}``. The
value is never logged, echoed, put in a template context or included in an
error message: on failure only the exception type and its text are kept, and
`psycopg2` does not put the password in either.

The grant this needs, which does not exist yet
----------------------------------------------
Verified on 2026-12-08: the `eod` role has **no** USAGE on schema
`staging_ai` and **no** SELECT on the alignment table, so every read here
currently returns `DB_UNAVAILABLE` and every tab renders its reason. The
least-privilege grant an owner would have to run is in
``09_Documentation/DEPARTMENT_EOD_MODULE.md``. Until it is run and approved,
this module is wired but not fed - which is the honest state, and the tabs
say so rather than showing zeros.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import readonly

#: Mirrors `collector.source_gate`'s vocabulary.
COLLECTED = "COLLECTED"
DB_UNAVAILABLE = "DB_UNAVAILABLE"
COLLECTION_FAILED = "COLLECTION_FAILED"
NOT_CONSULTED = "NOT_CONSULTED"

DEFAULT_DSN_FILE = Path.home() / ".eod_secrets" / "department_eod_dsn.json"

#: Short on purpose. A page that hangs for 30s is a page nobody loads twice.
CONNECT_TIMEOUT = 8


class Reading:
    """What one read returned, and what state the source was left in."""

    def __init__(self, state=NOT_CONSULTED, rows=(), error=""):
        self.state = state
        self.rows = tuple(rows)
        self.error = error

    @property
    def ok(self) -> bool:
        return self.state == COLLECTED

    def __repr__(self) -> str:        # never includes a DSN
        return (f"Reading(state={self.state!r}, rows={len(self.rows)}, "
                f"error={self.error!r})")


def dsn_file() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_DSN_FILE")
    return Path(override) if override else DEFAULT_DSN_FILE


def load_dsn(path: Path | None = None) -> str | None:
    """Return the DSN, or None when it is not configured.

    None is not an error state of its own: the caller turns it into
    `DB_UNAVAILABLE` with a reason that names the **variable**, never a value.
    """
    path = path or dsn_file()
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                              # noqa: BLE001
        return None
    dsn = data.get("dsn") if isinstance(data, dict) else None
    return dsn or None


def read(sql: str, params: dict, *, dsn: str | None = None,
         connect=None) -> Reading:
    """Run one read-only statement and return a `Reading`.

    `connect` is injectable so the tests can exercise every failure path
    without a database; in production it is `psycopg2.connect`.
    """
    try:
        readonly.assert_read_only(sql)
    except readonly.ReadOnlyViolation as exc:
        # A bug in this module, not a source failure. Refuse loudly in the
        # state rather than sending it to the server.
        return Reading(COLLECTION_FAILED, (), f"refused by the guard: {exc}")

    if connect is None:
        if dsn is None:
            dsn = load_dsn()
        if not dsn:
            return Reading(DB_UNAVAILABLE, (), (
                "no connection is configured: create the file named by "
                "DEPARTMENT_EOD_DSN_FILE (see the module documentation)"))
        try:
            import psycopg2
            import psycopg2.extras
        except Exception as exc:                   # noqa: BLE001
            return Reading(COLLECTION_FAILED, (),
                           f"psycopg2 is not installed: {type(exc).__name__}")
        connect = psycopg2.connect

    conn = None
    try:
        conn = connect(dsn, connect_timeout=CONNECT_TIMEOUT)
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute(sql, params)
            names = [c[0] for c in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
        return Reading(COLLECTED, rows)
    except Exception as exc:                       # noqa: BLE001
        # Type and message only. psycopg2 keeps the password out of both, and
        # nothing here adds it back.
        return Reading(DB_UNAVAILABLE, (),
                       f"{type(exc).__name__}: {str(exc).strip()[:200]}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:                      # noqa: BLE001
                pass


def read_department(dept, day, *, dsn=None, connect=None):
    """The two reads one department tab needs: its rows, and its freshness.

    Returns `(rows_reading, latest_reading)`. The freshness read is allowed
    to fail on its own without taking the tab down - a missing freshness line
    renders as NOT VERIFIED, which is true and harmless.
    """
    from . import contracts

    if not dept.is_readable():
        return (Reading(NOT_CONSULTED, (), "this tab has no mapped source"),
                Reading(NOT_CONSULTED))

    params = {"department": dept.source_department, "day": day}
    rows = read(contracts.ALIGNMENT_FOR_DAY, params, dsn=dsn, connect=connect)
    latest = read(contracts.LATEST_DAY,
                  {"department": dept.source_department},
                  dsn=dsn, connect=connect)
    return rows, latest
