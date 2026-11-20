from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.dashboard import api as dashboard_api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", dashboard_api.health_view, name="api-health"),
    path("api/v1/schools/", dashboard_api.schools_view, name="api-schools"),
    path("api/v1/auth/token/", dashboard_api.SchoolHubTokenView.as_view(), name="api-token-obtain"),
    path("api/v1/auth/token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("accounts/", include("apps.accounts.urls", namespace="accounts")),
    path("schools/", include("apps.organizations.urls", namespace="organizations")),
    path("", include("apps.students.urls", namespace="students")),
    path("", include("apps.school_structure.urls", namespace="school_structure")),
    path("", include("apps.academics.urls", namespace="academics")),
    path("", include("apps.attendance.urls", namespace="attendance")),
    path("", include("apps.fees.urls", namespace="fees")),
    path("", include("apps.library.urls", namespace="library")),
    path("", include("apps.communications.urls", namespace="communications")),
    path("", include("apps.transport.urls", namespace="transport")),
    path("", include("apps.events.urls", namespace="events")),
    path("", include("apps.learning.urls", namespace="learning")),
    path("", include("apps.dashboard.urls", namespace="dashboard")),
]
