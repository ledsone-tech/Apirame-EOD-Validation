"""Copied verbatim from digitweb-eod prod (apps/dashboard/views.py).

Only `page_context` is reproduced: it is the only function this module uses.
"""


def page_context(request, section, title, **extra):
    """Return the context every workspace page starts from."""
    return {
        'section': section,
        'title': title,
        'site_title': 'Performance Measure',
        **extra,
    }


# --- added for the standalone host (not part of the verbatim copy) ---------

from django.shortcuts import render                               # noqa: E402

from .access import signed_in                                     # noqa: E402


@signed_in()
def index(request):
    """The landing page: a link into the one section this host carries."""
    return render(request, "dashboard/index.html",
                  page_context(request, "dashboard", "Dashboard"))
