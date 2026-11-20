from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.organizations.models import School
from apps.students.models import Student


class TransportRoute(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="transport_routes")
    name = models.CharField(max_length=120)
    vehicle_registration = models.CharField(max_length=30, blank=True)
    driver_name = models.CharField(max_length=150, blank=True)
    driver_phone = models.CharField(max_length=20, blank=True)
    capacity = models.PositiveSmallIntegerField(default=20)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "name"), name="unique_school_transport_route"),
            models.CheckConstraint(condition=Q(capacity__gt=0), name="transport_route_capacity_positive"),
        ]

    def clean(self):
        if self.capacity is not None and self.capacity < 1:
            raise ValidationError({"capacity": "Route capacity must be at least one."})
        if self.pk and self.capacity is not None:
            active_count = self.assignments.filter(end_date__isnull=True).count()
            if self.capacity < active_count:
                raise ValidationError(
                    {"capacity": "Capacity cannot be lower than the number of students currently assigned."}
                )

    def __str__(self):
        return self.name


class TransportAssignment(models.Model):
    route = models.ForeignKey(TransportRoute, on_delete=models.PROTECT, related_name="assignments")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="transport_assignments")
    pickup_point = models.CharField(max_length=255)
    dropoff_point = models.CharField(max_length=255, blank=True)
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(blank=True, null=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transport_assignments_created",
    )

    class Meta:
        ordering = ["route__name", "student__last_name", "student__first_name"]
        constraints = [
            models.UniqueConstraint(
                fields=("student",),
                condition=Q(end_date__isnull=True),
                name="unique_current_student_transport",
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="transport_assignment_dates_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("route", "end_date"), name="transport_route_active_idx"),
        ]

    def clean(self):
        errors = {}
        if self.route_id and self.student_id:
            if self.route.school_id != self.student.school_id:
                errors["student"] = "The route and student must belong to the same school."
            elif self.end_date is None and self.student.status != "active":
                errors["student"] = "Only active students may be assigned to a transport route."
        if self.route_id and self.end_date is None:
            if not self.route.is_active:
                errors["route"] = "Students can only be assigned to active routes."
            active_assignments = self.route.assignments.filter(end_date__isnull=True)
            if self.pk:
                active_assignments = active_assignments.exclude(pk=self.pk)
            if active_assignments.count() >= self.route.capacity:
                errors["route"] = "This route is at capacity."
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "The end date must be on or after the start date."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.student} — {self.route}"
