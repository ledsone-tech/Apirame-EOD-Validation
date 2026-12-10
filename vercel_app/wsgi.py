"""The WSGI entrypoint Vercel calls.

Vercel finds `manage.py`, reads `DJANGO_SETTINGS_MODULE` from it, and takes
the callable named by `WSGI_APPLICATION`. That is this module's
`application`.

`bootstrap.run()` is called once per process rather than once per build,
because a serverless instance starts from the image with no accounts and no
credential: whatever the filesystem held at build time is not what this
process sees. It never raises - a bootstrap that crashes takes the whole
site down, and a site that is down explains nothing.
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vercel_app.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()

# --- a request is never served with an invented signing key ------------------
#
# `ph_host.settings` is imported twice in a deployment's life: once by
# Vercel's builder, which has no Sensitive environment variable and so no
# `DJANGO_SECRET_KEY`, and once here, in the process that answers requests,
# which does. The settings module lets the first case through with a
# throwaway key so the build can finish, and marks it.
#
# This is where that mark is fatal. Refusing here rather than at import is
# the stricter of the two: it is checked in the process that would do the
# serving, so no build-time condition can satisfy it on a request's behalf.
from django.conf import settings as _settings  # noqa: E402

if getattr(_settings, "SECRET_KEY_IS_THROWAWAY", False):
    raise RuntimeError(
        "DJANGO_SECRET_KEY is not set in this environment. Refusing to serve: "
        "the key in use is the build-time throwaway, which would sign session "
        "cookies nobody can rely on. Set DJANGO_SECRET_KEY for this "
        "environment and redeploy.")

try:
    # The database must exist before accounts can be restored into it.
    from vercel_app import db

    db.ensure()

    from ph_host import bootstrap

    bootstrap.run()
except Exception:                                      # noqa: BLE001
    # Never fatal. The pages themselves say what is missing.
    import logging

    logging.getLogger("vercel_app").exception("bootstrap did not complete")
