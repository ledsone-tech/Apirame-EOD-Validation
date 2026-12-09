"""WSGI entry point. Gunicorn serves `ph_host.wsgi:application`.

`bootstrap.run()` happens here rather than in a build step because Render
Free's filesystem is ephemeral: the accounts and credential files have to be
put back on every cold start, not once at build time.
"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ph_host.settings")

from django.core.wsgi import get_wsgi_application   # noqa: E402

application = get_wsgi_application()

from ph_host import bootstrap                       # noqa: E402

bootstrap.run()
