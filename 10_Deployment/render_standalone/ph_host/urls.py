"""URLs for the standalone host.

Deliberately small: a landing page, sign-in, and the one section. There is no
public route - every view is behind `signed_in`, and `department_eod` applies
its own access rules on top.
"""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("dashboard.urls")),
    path("department-eod/", include("department_eod.urls")),
    path("admin/", admin.site.urls),
]
