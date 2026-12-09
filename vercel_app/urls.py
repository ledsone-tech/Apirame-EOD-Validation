"""URLs for the Vercel deployment.

The same map the Render host serves, so a page verified on one is the same
page on the other.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("dashboard.urls")),
    path("department-eod/", include("department_eod.urls")),
    path("admin/", admin.site.urls),
]
