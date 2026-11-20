from django.db import models

from apps.accounts.models import User


class School(models.Model):
    SCHOOL_TYPE_CHOICES = [
        ("primary", "Primary"),
        ("secondary", "Secondary"),
        ("mixed", "Primary and Secondary"),
        ("college", "College"),
        ("university", "University"),
        ("other", "Other"),
    ]

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    registration_number = models.CharField(max_length=100, blank=True)
    school_type = models.CharField(max_length=50, choices=SCHOOL_TYPE_CHOICES, default="secondary")
    is_private = models.BooleanField(default=False)
    curriculum = models.CharField(max_length=100, default="CBC")
    county = models.CharField(max_length=100, blank=True)
    sub_county = models.CharField(max_length=120, blank=True)
    region = models.CharField(max_length=120, blank=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)
    logo = models.ImageField(upload_to="school_logos/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class SchoolMembership(models.Model):
    MANAGER_ROLES = {"super_admin", "school_admin", "principal"}

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="school_memberships")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="members")
    role = models.CharField(max_length=40, choices=User.ROLE_CHOICES, default="student")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "school"), name="unique_user_school_membership"),
        ]

    def __str__(self):
        return f"{self.user} @ {self.school}"
