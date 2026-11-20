from django.contrib import admin

from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("username", "email", "role", "is_verified", "is_staff")
    search_fields = ("username", "email", "phone")
    list_filter = ("role", "is_verified", "is_staff")
