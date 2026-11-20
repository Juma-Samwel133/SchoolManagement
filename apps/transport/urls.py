from django.urls import path

from . import views

app_name = "transport"

urlpatterns = [
    path("schools/<int:school_id>/transport/", views.transport_workspace_view, name="workspace"),
    path(
        "schools/<int:school_id>/transport/routes/new/",
        views.transport_route_create_view,
        name="route-create",
    ),
    path(
        "schools/<int:school_id>/transport/assignments/new/",
        views.transport_assignment_create_view,
        name="assignment-create",
    ),
    path(
        "schools/<int:school_id>/transport/assignments/<int:assignment_id>/end/",
        views.transport_assignment_end_view,
        name="assignment-end",
    ),
]
