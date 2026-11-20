from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import School


class SchoolEvent(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="events")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    event_date = models.DateField()
    starts_at = models.TimeField(blank=True, null=True)
    ends_at = models.TimeField(blank=True, null=True)
    location = models.CharField(max_length=255, blank=True)
    is_published = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="school_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_date", "starts_at", "title"]
        constraints = [
            models.CheckConstraint(condition=~Q(title=""), name="school_event_title_nonempty"),
        ]
        indexes = [
            models.Index(
                fields=("school", "is_published", "event_date"),
                name="school_event_date_idx",
            ),
        ]

    def clean(self):
        errors = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "The event end time must be after its start time."
        if bool(self.starts_at) != bool(self.ends_at):
            errors["ends_at"] = "Enter both a start and end time, or leave both blank for an all-day event."
        if errors:
            raise ValidationError(errors)

    @property
    def is_upcoming(self):
        return self.event_date >= timezone.localdate()

    def __str__(self):
        return f"{self.title} — {self.school.code} ({self.event_date})"
