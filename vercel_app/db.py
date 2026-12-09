"""Create the instance's own database, once per cold start.

Vercel gives each instance a filesystem it cannot write to, except the temp
directory, which starts empty. So there is no database until something makes
one - and `migrate` has to run inside the running process, not at build time,
because whatever the build wrote is not what this process sees.

Rebuilding a database per instance is only defensible because nothing of
value is in it. `department_eod` declares no model; the dashboard writes
nothing. What `migrate` creates is Django's own auth table, and the accounts
are restored into it from `PH_USERS` immediately afterwards. Losing it loses
a sign-in, not a record.

Never raises. A site that cannot build its database should still serve a page
that says so, rather than a stack trace.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("vercel_app.db")

_done = False


def ensure(*, force: bool = False) -> bool:
    """Make sure the auth tables exist. True if the database is usable."""
    global _done
    if _done and not force:
        return True

    from django.conf import settings
    from django.db import connection

    config = settings.DATABASES.get("default", {})
    if "sqlite3" not in config.get("ENGINE", ""):
        _done = True                      # a managed database needs nothing
        return True

    path = Path(str(config.get("NAME")))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.error("cannot create %s: %s", path.parent, type(exc).__name__)
        return False

    try:
        names = connection.introspection.table_names()
    except Exception:                                  # noqa: BLE001
        names = []

    if "auth_user" in names:
        _done = True
        return True

    try:
        from django.core.management import call_command

        call_command("migrate", run_syncdb=True, verbosity=0,
                     interactive=False)
        log.info("database created at %s", path)
        _done = True
        return True
    except Exception as exc:                           # noqa: BLE001
        log.error("migrate failed (%s): sign-in will not work on this "
                  "instance.", type(exc).__name__)
        return False
