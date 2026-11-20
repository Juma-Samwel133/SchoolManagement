from django.contrib.auth.models import AbstractUser, Group, Permission
from django.db import models


class User(AbstractUser):
    groups = models.ManyToManyField(
        Group,
        related_name="custom_user_set",
        blank=True,
        help_text="The groups this user belongs to. A user will get all permissions granted to each of their groups.",
        verbose_name="groups",
    )
    user_permissions = models.ManyToManyField(
        Permission,
        related_name="custom_user_set",
        blank=True,
        help_text="Specific permissions for this user.",
        verbose_name="user permissions",
    )

    ROLE_CHOICES = [
        ("super_admin", "Super Administrator"),
        ("school_admin", "School Administrator"),
        ("principal", "Principal / Head Teacher"),
        ("deputy_principal", "Deputy Principal"),
        ("teacher", "Teacher"),
        ("student", "Student"),
        ("parent", "Parent / Guardian"),
        ("accountant", "Accountant"),
        ("librarian", "Librarian"),
        ("support_staff", "Support Staff"),
    ]

    role = models.CharField(max_length=40, choices=ROLE_CHOICES, default="student")
    phone = models.CharField(max_length=20, blank=True, null=True)
    is_verified = models.BooleanField(default=False)
    last_login_ip = models.GenericIPAddressField(blank=True, null=True)

    @property
    def role_label(self):
        return self.get_role_display()

    def __str__(self):
        return self.get_full_name() or self.username
