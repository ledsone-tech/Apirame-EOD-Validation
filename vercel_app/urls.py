"""URLs for the Vercel deployment.

The same map the Render host serves, so a page verified on one is the same
page on the other - plus the scheduled endpoints, which are Vercel's alone.
A Vercel Cron Job is an HTTP GET to this deployment's production URL, so
the schedule's `path` in `vercel.json` and the pattern here are one fact
written in two files; `06_QA/tests/test_cron_ph_source_health.py` fails if
they ever disagree.

The no-slash spelling is registered beside the canonical one deliberately.
With `APPEND_SLASH`, a request to the bare path answers `301` to the
slashed one, and an `Authorization` header is not something to gamble on a
redirect carrying - a scheduled call that lost its bearer token would come
back as a daily `401` and look like a secret problem.
"""

from django.contrib import admin
from django.urls import include, path

from . import cron

#: Declared in `cron.py` so a test can import it without the host app.
PH_SOURCE_HEALTH_PATH = cron.PH_SOURCE_HEALTH_PATH

urlpatterns = [
    path(PH_SOURCE_HEALTH_PATH, cron.ph_source_health,
         name="cron_ph_source_health"),
    path(PH_SOURCE_HEALTH_PATH.rstrip("/"), cron.ph_source_health,
         name="cron_ph_source_health_noslash"),
    path("", include("dashboard.urls")),
    path("department-eod/", include("department_eod.urls")),
    path("admin/", admin.site.urls),
]
