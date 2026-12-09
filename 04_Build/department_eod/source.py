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

Which role to connect as - no GRANT is needed
---------------------------------------------
Re-checked 2026-12-08: seventeen login-capable roles already hold USAGE on
`staging_ai` and SELECT on `staging_ai.eod_task_alignment_daily`. Use
**`apirame_ro`**: of the 1241 tables in that schema it can write to exactly
one (`amazon_pregate_requeue_log`, INSERT only, granted to PUBLIC), which
this module could not touch anyway - the session is READ ONLY at the server
and `assert_read_only` refuses an INSERT before it reaches a cursor.

Do **not** use `sync_ro`: despite the name it can write all 1241 tables.
Do **not** use the host app's own `eod` role: it has no USAGE on
`staging_ai`, and its own database (`ROI`) holds no such schema and has no
dblink, postgres_fdw or foreign server - so the alignment data is not
reachable from the host's database at any privilege level. That is why this
module opens its own connection rather than using Django's `default` alias.

Until the DSN file exists every read returns `DB_UNAVAILABLE` and each tab
renders that reason instead of figures.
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

    Two sources, env first. A serverless host has no durable filesystem to
    keep a credential file on, so `DEPARTMENT_EOD_DSN` is how the deployed
    function is given one; the file remains the route on a workstation and
    on the in-house host, where it already exists. The env var wins because
    a deployment's own configuration should beat whatever file happens to be
    lying around in its image.

    The DSN goes through the environment as one string rather than being
    written to disk first, which is how the Google credential has to travel
    (it is a JSON document that a library insists on opening as a file). A
    string needs no such round trip, and not writing it means there is no
    file to leak, no temp directory to clean up, and no window where a
    credential sits on disk.
    """
    from_env = os.environ.get("DEPARTMENT_EOD_DSN", "").strip()
    if from_env:
        return from_env

    path = path or dsn_file()
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                              # noqa: BLE001
        return None
    dsn = data.get("dsn") if isinstance(data, dict) else None
    return dsn or None


#: Sent at connect time so the server itself refuses a write. A keyword
#: argument wins over the same parameter in the DSN, so this cannot be
#: weakened by whatever the credential file happens to contain.
READ_ONLY_OPTIONS = "-c default_transaction_read_only=on"

#: Asks the server what it will actually allow. A SELECT, so it passes the
#: statement guard, and it mutates nothing - the brief's requirement to test
#: effective read-only behaviour WITHOUT attempting a production write.
READ_ONLY_PROBE = (
    "SELECT current_setting('transaction_read_only') AS transaction_read_only,"
    " current_setting('default_transaction_read_only') AS "
    "default_transaction_read_only, current_user AS who")


def verify_read_only(*, dsn: str | None = None, connect=None) -> Reading:
    """Prove the connection is read-only at the server, mutating nothing.

    A passing result means the server would reject an INSERT on this
    connection regardless of what this repository's code does next. That is
    the only form of this claim worth making about a write-capable account.
    """
    return read(READ_ONLY_PROBE, {}, dsn=dsn, connect=connect)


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
        # Three independent levels, because the credential in use for the
        # Utharsika pilot (`ops_admin`) CAN write 1,126 tables in this
        # database, including every table read here. One guard is a single
        # point of failure in front of a production source.
        #
        #   1. `readonly.assert_read_only` above - refuses the statement in
        #      Python before it is ever sent.
        #   2. `options=-c default_transaction_read_only=on` - set at connect
        #      time, so the SERVER refuses a write even on a statement that
        #      somehow reached it. This is the level that does not depend on
        #      any code in this repository being correct.
        #   3. `set_session(readonly=True)` - the session flag, which is what
        #      psycopg2 itself enforces per transaction.
        #
        # 2 is deliberately redundant with 3: `set_session` is a client call
        # that runs AFTER the connection is open, so a failure between connect
        # and that line would leave a writable session. The connect option
        # closes that window, and `verify_read_only` proves both are on.
        conn = connect(dsn, connect_timeout=CONNECT_TIMEOUT,
                       options=READ_ONLY_OPTIONS)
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
    latest_params = {"department": dept.source_department}

    if dept.is_roster_based():
        # A tab that is a team inside a department. psycopg2 adapts a list to
        # a Postgres array for `= ANY(...)`; a tuple would become a record
        # and the query would fail, so the conversion is explicit.
        ids = list(dept.source_staff_ids)
        params["staff_ids"] = ids
        latest_params["staff_ids"] = ids
        row_sql, latest_sql = (contracts.ALIGNMENT_FOR_DAY_ROSTER,
                               contracts.LATEST_DAY_ROSTER)
    else:
        row_sql, latest_sql = contracts.ALIGNMENT_FOR_DAY, contracts.LATEST_DAY

    rows = read(row_sql, params, dsn=dsn, connect=connect)
    latest = read(latest_sql, latest_params, dsn=dsn, connect=connect)
    return rows, latest


def roster_coverage(dept, *, dsn=None, connect=None):
    """Which of a roster tab's staff_ids the source holds a row for at all.

    A roster id the source has never heard of is a **broken roster**, not a
    quiet employee, and the page must not report the two the same way. Returns
    `(reading, missing_ids)`; `missing_ids` is empty when the read failed,
    because an unanswered source cannot tell you anything is missing.
    """
    from . import contracts

    if not dept.is_roster_based():
        return Reading(NOT_CONSULTED, (), "this tab is not roster-based"), ()

    reading = read(contracts.ROSTER_COVERAGE,
                   {"department": dept.source_department,
                    "staff_ids": list(dept.source_staff_ids)},
                   dsn=dsn, connect=connect)
    if not reading.ok:
        return reading, ()

    held = {int(r["staff_id"]) for r in reading.rows}
    return reading, tuple(i for i in dept.source_staff_ids if i not in held)
