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
