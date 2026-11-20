from django.contrib import admin

from .models import AdmissionApplication, Enrollment, Guardian, Student, StudentGuardian, StudentStatusEvent


@admin.register(AdmissionApplication)
class AdmissionApplicationAdmin(admin.ModelAdmin):
    list_display = ("reference", "first_name", "last_name", "school", "desired_class", "status", "submitted_at")
    list_filter = ("school", "status", "submitted_at")
    search_fields = ("reference", "first_name", "last_name", "guardian_phone", "guardian_email")
    readonly_fields = ("reference", "submitted_at", "reviewed_at", "reviewed_by", "admitted_student")


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("admission_number", "first_name", "last_name", "school", "status")
    list_filter = ("school", "status")
    search_fields = ("admission_number", "first_name", "last_name")


@admin.register(Guardian)
class GuardianAdmin(admin.ModelAdmin):
    list_display = ("first_name", "last_name", "school", "phone", "email")
    list_filter = ("school",)
    search_fields = ("first_name", "last_name", "phone", "email")


@admin.register(StudentGuardian)
class StudentGuardianAdmin(admin.ModelAdmin):
    list_display = ("student", "guardian", "relationship", "is_primary")
    list_filter = ("relationship", "is_primary")


@admin.register(StudentStatusEvent)
class StudentStatusEventAdmin(admin.ModelAdmin):
    list_display = ("student", "previous_status", "new_status", "changed_by", "changed_at")
    list_filter = ("previous_status", "new_status", "changed_at")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "school_class", "stream", "start_date", "end_date", "status")
    list_filter = ("school_class__school", "school_class", "status")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")
