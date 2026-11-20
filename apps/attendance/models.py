from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.school_structure.models import SchoolClass
from apps.students.models import Enrollment, Student


class AttendanceSession(models.Model):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="attendance_sessions")
    date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_attendance_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "school_class__name"]
        constraints = [
            models.UniqueConstraint(fields=("school_class", "date"), name="unique_class_attendance_date"),
        ]

    def __str__(self):
        return f"{self.school_class} — {self.date}"


class AttendanceRecord(models.Model):
    STATUS_CHOICES = [
        ("present", "Present"),
        ("absent", "Absent"),
        ("late", "Late"),
        ("excused", "Excused"),
    ]

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="attendance_records")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    remarks = models.CharField(max_length=255, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="marked_attendance_records",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student__last_name", "student__first_name"]
        constraints = [
            models.UniqueConstraint(fields=("session", "student"), name="unique_session_student_attendance"),
            models.CheckConstraint(
                condition=Q(status__in=("present", "absent", "late", "excused")),
                name="attendance_status_valid",
            ),
        ]

    def clean(self):
        errors = {}
        if self.session_id and self.student_id:
            if self.student.school_id != self.session.school_class.school_id:
                errors["student"] = "The student and attendance class must belong to the same school."
            elif not Enrollment.objects.filter(
                student=self.student,
                school_class=self.session.school_class,
                start_date__lte=self.session.date,
            ).filter(
                Q(end_date__gte=self.session.date) | Q(end_date__isnull=True),
            ).exists():
                errors["student"] = "The student must be enrolled in this class on the attendance date."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.student} — {self.get_status_display()} ({self.session.date})"
