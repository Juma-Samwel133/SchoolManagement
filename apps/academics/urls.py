from django.urls import path

from . import views

app_name = "academics"

urlpatterns = [
    path("schools/<int:school_id>/academics/", views.academic_workspace_view, name="workspace"),
    path(
        "schools/<int:school_id>/academics/analytics/",
        views.academic_analytics_view,
        name="analytics",
    ),
    path(
        "schools/<int:school_id>/academics/students/<int:student_id>/terms/<int:term_id>/report-card/",
        views.report_card_view,
        name="report-card",
    ),
    path("schools/<int:school_id>/academics/years/new/", views.academic_year_create_view, name="year-create"),
    path(
        "schools/<int:school_id>/academics/years/<int:year_id>/current/",
        views.academic_year_set_current_view,
        name="year-current",
    ),
    path("schools/<int:school_id>/academics/terms/new/", views.term_create_view, name="term-create"),
    path("schools/<int:school_id>/academics/exams/new/", views.exam_create_view, name="exam-create"),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/",
        views.exam_detail_view,
        name="exam-detail",
    ),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/report/",
        views.exam_report_view,
        name="exam-report",
    ),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/marks/submit/",
        views.marks_submit_view,
        name="marks-submit",
    ),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/marks/review/",
        views.marks_review_view,
        name="marks-review",
    ),
    path("schools/<int:school_id>/academics/grade-bands/", views.grade_band_list_view, name="grade-bands"),
    path(
        "schools/<int:school_id>/academics/grade-bands/new/",
        views.grade_band_create_view,
        name="grade-band-create",
    ),
    path(
        "schools/<int:school_id>/academics/grade-bands/<int:band_id>/edit/",
        views.grade_band_update_view,
        name="grade-band-edit",
    ),
    path(
        "schools/<int:school_id>/academics/grade-bands/<int:band_id>/delete/",
        views.grade_band_delete_view,
        name="grade-band-delete",
    ),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/marks/new/",
        views.mark_create_view,
        name="mark-create",
    ),
    path(
        "schools/<int:school_id>/academics/exams/<int:exam_id>/marks/<int:mark_id>/edit/",
        views.mark_update_view,
        name="mark-edit",
    ),
]
