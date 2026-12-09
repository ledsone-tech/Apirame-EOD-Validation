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
