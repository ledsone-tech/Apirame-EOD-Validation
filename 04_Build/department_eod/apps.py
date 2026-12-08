"""App config.

`name` is the dotted path the module has **inside the host project**, which
is `apps.department_eod` - the host keeps its apps under `apps/` and lists
them that way in `INSTALLED_APPS`. `label` is set explicitly so it stays
`department_eod` whatever the package is nested under.

This app declares no model, so installing it creates no table, no content
type and no permission, and `manage.py migrate` has nothing to do for it.
That is deliberate: see `09_Documentation/DEPARTMENT_EOD_MODULE.md`.
"""

from django.apps import AppConfig


class DepartmentEodConfig(AppConfig):
    name = 'apps.department_eod'
    label = 'department_eod'
    verbose_name = 'Department EOD Validation'
