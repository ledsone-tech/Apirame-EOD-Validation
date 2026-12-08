"""The two URL names the module's templates reference.

`department_eod`'s templates link to `dashboard:index` and the host's
`signed_in` redirects to `dashboard:login`. Providing exactly those two names
is what lets the module's templates render here unchanged - no fork, no
second copy to drift.
"""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("login/", auth_views.LoginView.as_view(
        template_name="dashboard/login.html",
        redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(next_page="dashboard:login"),
         name="logout"),
]
