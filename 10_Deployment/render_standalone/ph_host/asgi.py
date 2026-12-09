"""ASGI entry point, for a server that wants one."""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ph_host.settings")

from django.core.asgi import get_asgi_application   # noqa: E402

application = get_asgi_application()

from ph_host import bootstrap                       # noqa: E402

bootstrap.run()
