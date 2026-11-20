from django.contrib import admin

from .models import TransportAssignment, TransportRoute


@admin.register(TransportRoute)
class TransportRouteAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "vehicle_registration", "capacity", "is_active")
    list_filter = ("school", "is_active")
    search_fields = ("name", "vehicle_registration", "driver_name")


@admin.register(TransportAssignment)
class TransportAssignmentAdmin(admin.ModelAdmin):
    list_display = ("student", "route", "pickup_point", "start_date", "end_date", "assigned_by")
    list_filter = ("route__school", "route", "start_date", "end_date")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")
