#!/usr/bin/env python
"""Django's command-line utility, and Vercel's Django marker.

Vercel detects a Django project by finding this file at the root of the
deployment, then reads `DJANGO_SETTINGS_MODULE` from it to locate the
settings and, through them, the WSGI entrypoint.
"""

import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vercel_app.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Django could not be imported. Is it installed and is the "
            "virtual environment active?") from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
