from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path(
        "schools/<int:school_id>/attendance/report/export.csv",
        views.attendance_export_view,
        name="export",
    ),
    path(
        "schools/<int:school_id>/attendance/report/",
        views.attendance_report_view,
        name="report",
    ),
    path(
        "schools/<int:school_id>/classes/<int:class_id>/attendance/",
        views.class_attendance_view,
        name="class-register",
    ),
]
