from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "model_name", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("model_name", "details")
