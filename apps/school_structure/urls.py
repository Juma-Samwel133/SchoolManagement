from django.urls import path

from . import views

app_name = "school_structure"

urlpatterns = [
    path("schools/<int:school_id>/staff/teachers/", views.teacher_list_view, name="teachers"),
    path("schools/<int:school_id>/staff/teachers/new/", views.teacher_create_view, name="teacher-create"),
    path("schools/<int:school_id>/classes/", views.class_list_view, name="classes"),
    path("schools/<int:school_id>/classes/new/", views.class_create_view, name="class-create"),
    path("schools/<int:school_id>/streams/new/", views.stream_create_view, name="stream-create"),
    path("schools/<int:school_id>/subjects/", views.subject_list_view, name="subjects"),
    path("schools/<int:school_id>/subjects/new/", views.subject_create_view, name="subject-create"),
    path("schools/<int:school_id>/class-subjects/new/", views.class_subject_create_view, name="class-subject-create"),
    path("schools/<int:school_id>/timetable/", views.timetable_view, name="timetable"),
    path("schools/<int:school_id>/timetable/new/", views.timetable_slot_create_view, name="timetable-slot-create"),
    path(
        "schools/<int:school_id>/timetable/<int:slot_id>/edit/",
        views.timetable_slot_update_view,
        name="timetable-slot-edit",
    ),
    path(
        "schools/<int:school_id>/timetable/<int:slot_id>/delete/",
        views.timetable_slot_delete_view,
        name="timetable-slot-delete",
    ),
]
