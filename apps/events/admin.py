from django.contrib import admin

from .models import SchoolEvent


@admin.register(SchoolEvent)
class SchoolEventAdmin(admin.ModelAdmin):
    list_display = ("title", "school", "event_date", "starts_at", "ends_at", "is_published")
    list_filter = ("school", "is_published", "event_date")
    search_fields = ("title", "description", "location", "school__name")
