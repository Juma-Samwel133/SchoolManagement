from django.contrib import admin

from .models import Announcement


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "school", "is_published", "created_by", "created_at")
    list_filter = ("school", "is_published", "created_at")
    search_fields = ("title", "message", "school__name")
