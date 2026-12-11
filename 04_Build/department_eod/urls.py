"""Two routes, namespaced like every other section in the host app.

The host mounts this with one line in `Django_ROI_App/urls.py`:

    path('department-eod/', include('apps.department_eod.urls')),

The namespace is flat and matches the app label, which is the host's own
convention (`apps/dashboard/urls.py`), so `{% url 'department_eod:index' %}`
reads the same as `{% url 'eod_format:index' %}` beside it.
"""

from django.urls import path

from . import views

app_name = 'department_eod'

urlpatterns = [
    path('', views.index, name='index'),
    # Before the slug route, which would otherwise swallow it.
    path('groups/', views.group_overview, name='groups'),
    path('schedules/', views.schedule_monitor, name='schedules'),
    path('ph/', views.ph_workspace, name='ph_workspace'),
    path('ph/add-task/', views.ph_add_task, name='ph_add_task'),
    path('ph/export.csv', views.ph_export_csv,
         name='ph_export_csv'),
    path('<slug:slug>/', views.department, name='department'),
]
