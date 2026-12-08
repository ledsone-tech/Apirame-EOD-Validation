"""App config.

`name` is derived from where the package actually is, so one copy of this
module can be mounted under whatever a host calls it:

* `apps.department_eod` in the digitweb-eod Performance Measure app, which
  keeps its apps under `apps/` and lists them that way in `INSTALLED_APPS`;
* `department_eod` in the standalone Render host, which puts `04_Build` on
  the path and imports the package directly.

Django requires `name` to match the import path exactly, so hard-coding one
of those two made the other fail at startup. Deriving it keeps a single copy
of the module and no second branch to drift. `label` is set explicitly so it
stays `department_eod` whatever the package is nested under.

This app declares no model, so installing it creates no table, no content
type and no permission, and `manage.py migrate` has nothing to do for it.
That is deliberate: see `09_Documentation/DEPARTMENT_EOD_MODULE.md`.
"""

from django.apps import AppConfig


class DepartmentEodConfig(AppConfig):
    #: 'apps.department_eod' or 'department_eod', whichever this really is.
    name = __name__.rsplit(".", 1)[0]
    label = 'department_eod'
    verbose_name = 'Department EOD Validation'
