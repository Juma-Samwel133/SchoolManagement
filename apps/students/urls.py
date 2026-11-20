from django.urls import path

from . import views

app_name = "students"

urlpatterns = [
    path("portal/", views.guardian_portal_view, name="guardian-portal"),
    path(
        "portal/students/<int:student_id>/",
        views.guardian_portal_student_view,
        name="guardian-portal-student",
    ),
    path("schools/<int:school_id>/apply/", views.admission_application_create_view, name="admission-apply"),
    path(
        "admissions/<uuid:reference>/status/",
        views.admission_application_status_view,
        name="admission-status",
    ),
    path(
        "schools/<int:school_id>/admissions/",
        views.admission_application_list_view,
        name="admission-list",
    ),
    path(
        "schools/<int:school_id>/admissions/<int:application_id>/",
        views.admission_application_review_view,
        name="admission-review",
    ),
    path("schools/<int:school_id>/students/", views.student_list_view, name="list"),
    path("schools/<int:school_id>/students/new/", views.student_create_view, name="create"),
    path(
        "schools/<int:school_id>/students/<int:student_id>/",
        views.student_detail_view,
        name="detail",
    ),
    path(
        "schools/<int:school_id>/students/<int:student_id>/edit/",
        views.student_update_view,
        name="edit",
    ),
    path(
        "schools/<int:school_id>/students/<int:student_id>/guardians/add/",
        views.guardian_link_view,
        name="guardian-link",
    ),
    path("schools/<int:school_id>/guardians/", views.guardian_list_view, name="guardians"),
    path(
        "schools/<int:school_id>/guardians/<int:guardian_id>/portal-account/",
        views.guardian_portal_account_view,
        name="guardian-portal-account",
    ),
    path("schools/<int:school_id>/guardians/new/", views.guardian_create_view, name="guardian-create"),
]
