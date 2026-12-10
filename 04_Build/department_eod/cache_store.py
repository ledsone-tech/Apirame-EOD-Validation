"""A cache that survives the instance that wrote it.

The problem, measured
---------------------
`ph_sheet.FileStore` keeps the reading on local disk, which is right
wherever the process owns that disk. A serverless host does not work that
way: every instance starts with an empty filesystem, so the cache is always
cold. Measured on this codebase, five page views across five cold instances
cost five full source reads - twenty-five Google Sheets API calls, because a
reading is five tabs. One warm instance costs one.

That is not a theoretical limit. A 429 from the Sheets read quota has
already cost this project a scheduled run, and the recovery work for it is
written up in the incident notes. A dashboard that re-reads the source on
every page view will find that quota.

The fix
-------
`DjangoCacheStore` keeps the reading in Django's cache framework instead of
on disk. Which backend that is remains a deployment decision - a database
table, Redis, Memcached - and none of it reaches this module: the one thing
that matters here is that the store is shared between instances rather than
private to one.

Two properties are deliberate:

* **Django is imported inside the methods, not at module scope.** The rest
  of this package is plain Python that `views.py` alone makes Django-aware,
  and importing Django here would quietly end that. It also means the
  module can be imported, and its payload shape tested, with no settings
  configured at all.
* **A failing cache is never a failing page.** Every method catches and
  reports rather than raises. A store that cannot be reached leaves exactly
  the behaviour that existed before there was one: read the source, show
  the reading. Slower, and correct.
"""

from __future__ import annotations

import logging
import os

from . import ph_sheet

log = logging.getLogger("department_eod.cache_store")

#: One key, because a reading is one object. Versioned so that a change to
#: the stored shape cannot be read back as the old shape by an instance
#: still running the previous build.
DEFAULT_KEY = "department_eod:ph_sheet:v1"

#: How long the backend may keep it. Deliberately longer than the read TTL
#: in `ph_sheet`: the TTL decides when a reading is refreshed, and this
#: decides when it is forgotten. If this were the shorter of the two, the
#: store would evict readings that were still perfectly serviceable as the
#: STALE fallback when a refresh fails.
DEFAULT_TIMEOUT_SECONDS = 24 * 60 * 60


class DjangoCacheStore:
    """A `ph_sheet` store backed by `django.core.cache`."""

    def __init__(self, *, key: str = DEFAULT_KEY, alias: str = "default",
                 timeout: int = DEFAULT_TIMEOUT_SECONDS):
        self.key = key
        self.alias = alias
        self.timeout = timeout

    def _cache(self):
        from django.core.cache import caches

        return caches[self.alias]

    def load(self) -> ph_sheet.Reading:
        try:
            payload = self._cache().get(self.key)
        except Exception as exc:                       # noqa: BLE001
            log.warning("cache read failed (%s); treating as empty.",
                        type(exc).__name__)
            return ph_sheet.Reading(
                ph_sheet.UNAVAILABLE,
                error=f"shared cache unreadable: {type(exc).__name__}")
        if payload is None:
            return ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                    error="no cached reading yet")
        return ph_sheet.from_payload(payload)

    def save(self, reading: ph_sheet.Reading) -> bool:
        if not reading.ok:
            return False
        try:
            self._cache().set(self.key, ph_sheet.to_payload(reading),
                              self.timeout)
            return True
        except Exception as exc:                       # noqa: BLE001
            log.warning("cache write failed (%s); the next request will "
                        "read the source again.", type(exc).__name__)
            return False

    def describe(self) -> str:
        return f"django cache {self.alias!r} key {self.key!r}"


def is_shared_cache_configured() -> bool:
    """True when the configured cache can actually outlive one instance.

    Django's default is `LocMemCache`, which is per-process. On a serverless
    host that is indistinguishable from having no cache at all, and worse
    than the file store, because it looks configured. Saying so plainly is
    the point: a deployment that thinks it has a shared cache and does not
    will meet the quota rather than an error.
    """
    try:
        from django.conf import settings
    except Exception:                                  # noqa: BLE001
        return False
    if not getattr(settings, "configured", False):
        return False
    backend = (settings.CACHES or {}).get("default", {}).get("BACKEND", "")
    return bool(backend) and "locmem" not in backend.lower() \
        and "dummy" not in backend.lower()


#: Environment markers for a host that does not keep its filesystem, set by
#: the platform rather than by us. A file cache on one of these is private
#: to an instance that may not exist for the next request.
EPHEMERAL_HOST_MARKERS = ("VERCEL", "AWS_LAMBDA_FUNCTION_NAME",
                          "FUNCTIONS_WORKER_RUNTIME", "K_SERVICE")


def is_ephemeral_host() -> bool:
    """True where the filesystem does not outlive the request."""
    return any(os.environ.get(marker) for marker in EPHEMERAL_HOST_MARKERS)


def namespaced_key(namespace: str = "") -> str:
    """The shared-cache key for one team's workbook.

    Without this every team would read and write the same key, and the
    five PH teams would overwrite each other's readings in turn - the
    same leak the file cache avoids with one file per team.
    """
    safe = "".join(c for c in str(namespace) if c.isalnum() or c in "-_")
    return f"{DEFAULT_KEY}:{safe}" if safe else DEFAULT_KEY


def active_store(namespace: str = ""):
    """The store this deployment should use, and why.

    `namespace` separates one workbook's cached reading from another's.

    Returns ``(store, reason)``. The reason is non-empty only when the
    choice is genuinely weak, and that depends on the host rather than on
    the settings alone: a file cache is exactly right on a long-running
    process that owns its disk - the in-house host - and exactly wrong on a
    serverless one. Warning in both places would put a false note on a
    production page, and a note nobody should act on teaches readers to
    skip the ones they should.
    """
    if is_shared_cache_configured():
        return DjangoCacheStore(key=namespaced_key(namespace)), ""
    if not is_ephemeral_host():
        return ph_sheet.FileStore(namespace=namespace), ""
    return ph_sheet.FileStore(namespace=namespace), (
        "No shared cache is configured on a host that does not keep its "
        "filesystem, so the reading is cached per instance and the source "
        "is read again on every cold start. That is how a read-quota "
        "failure happens. Configure CACHES['default'] with a shared "
        "backend before enabling live data here.")
