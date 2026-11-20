from django.urls import path

from . import views

app_name = "learning"

urlpatterns = [
    path("schools/<int:school_id>/learning/", views.learning_workspace_view, name="workspace"),
    path(
        "schools/<int:school_id>/learning/courses/new/",
        views.course_form_view,
        name="course-create",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/edit/",
        views.course_form_view,
        name="course-edit",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/lessons/new/",
        views.lesson_form_view,
        name="lesson-create",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/lessons/<int:lesson_id>/edit/",
        views.lesson_form_view,
        name="lesson-edit",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/assignments/new/",
        views.assignment_form_view,
        name="assignment-create",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/assignments/<int:assignment_id>/edit/",
        views.assignment_form_view,
        name="assignment-edit",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/exams/new/",
        views.exam_manage_view,
        name="exam-create",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/exams/<int:exam_id>/manage/",
        views.exam_manage_view,
        name="exam-manage",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/exams/<int:exam_id>/questions/<int:question_id>/edit/",
        views.exam_question_edit_view,
        name="question-edit",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/exams/<int:exam_id>/questions/<int:question_id>/delete/",
        views.exam_question_delete_view,
        name="question-delete",
    ),
    path(
        "schools/<int:school_id>/learning/courses/<int:course_id>/",
        views.course_detail_view,
        name="course-detail",
    ),
    path(
        "schools/<int:school_id>/learning/lessons/<int:lesson_id>/",
        views.lesson_detail_view,
        name="lesson-detail",
    ),
    path(
        "schools/<int:school_id>/learning/assignments/<int:assignment_id>/",
        views.assignment_detail_view,
        name="assignment-detail",
    ),
    path(
        "schools/<int:school_id>/learning/assignments/<int:assignment_id>/submissions/<int:submission_id>/grade/",
        views.assignment_submission_grade_view,
        name="submission-grade",
    ),
    path(
        "schools/<int:school_id>/learning/exams/<int:exam_id>/attempt/",
        views.online_exam_attempt_view,
        name="online-exam-attempt",
    ),
]
