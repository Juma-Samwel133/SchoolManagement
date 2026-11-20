from django.contrib import admin

from .models import AttendanceRecord, AttendanceSession


class AttendanceRecordInline(admin.TabularInline):
    model = AttendanceRecord
    extra = 0


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ("school_class", "date", "created_by", "updated_at")
    list_filter = ("school_class__school", "date")
    inlines = [AttendanceRecordInline]


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ("student", "session", "status", "marked_by", "updated_at")
    list_filter = ("session__school_class__school", "status", "session__date")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")
