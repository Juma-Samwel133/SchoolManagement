from django.contrib import admin

from .models import ClassSubject, SchoolClass, Stream, Subject, Teacher, TimetableSlot


@admin.register(Teacher)
class TeacherAdmin(admin.ModelAdmin):
    list_display = ("employee_id", "user", "school", "department", "is_active")
    list_filter = ("school", "department", "is_active")
    search_fields = ("employee_id", "user__first_name", "user__last_name", "user__email")


class StreamInline(admin.TabularInline):
    model = Stream
    extra = 0


@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "capacity", "class_teacher", "is_active")
    list_filter = ("school", "is_active")
    search_fields = ("name",)
    inlines = [StreamInline]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "school", "department", "is_active")
    list_filter = ("school", "department", "is_active")
    search_fields = ("name", "code", "department")


@admin.register(ClassSubject)
class ClassSubjectAdmin(admin.ModelAdmin):
    list_display = ("school_class", "subject", "teacher")
    list_filter = ("school_class__school", "school_class", "subject")


@admin.register(TimetableSlot)
class TimetableSlotAdmin(admin.ModelAdmin):
    list_display = ("weekday", "starts_at", "ends_at", "class_subject", "room")
    list_filter = ("class_subject__school_class__school", "weekday")
