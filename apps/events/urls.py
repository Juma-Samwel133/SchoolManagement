from django.urls import path

from . import views

app_name = "events"

urlpatterns = [
    path("portal/events/", views.parent_event_calendar_view, name="parent-calendar"),
    path("schools/<int:school_id>/events/", views.event_workspace_view, name="workspace"),
    path("schools/<int:school_id>/events/new/", views.event_create_view, name="create"),
    path(
        "schools/<int:school_id>/events/<int:event_id>/toggle/",
        views.event_toggle_view,
        name="toggle",
    ),
]
