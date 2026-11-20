from django.urls import path

from . import views

app_name = "communications"

urlpatterns = [
    path("portal/announcements/", views.parent_announcements_view, name="parent-announcements"),
    path(
        "schools/<int:school_id>/announcements/",
        views.announcement_workspace_view,
        name="workspace",
    ),
    path(
        "schools/<int:school_id>/announcements/new/",
        views.announcement_create_view,
        name="create",
    ),
    path(
        "schools/<int:school_id>/announcements/<int:announcement_id>/toggle/",
        views.announcement_toggle_view,
        name="toggle",
    ),
]
