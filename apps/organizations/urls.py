from django.urls import path

from . import views

app_name = "organizations"

urlpatterns = [
    path("register/", views.school_registration_view, name="register"),
    path("dashboard/", views.school_dashboard_view, name="dashboard"),
    path("list/", views.school_list_view, name="list"),
    path("<int:school_id>/settings/", views.school_profile_view, name="profile"),
]
