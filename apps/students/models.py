import uuid

from django.conf import settings
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import School, SchoolMembership


class Student(models.Model):
    GENDER_CHOICES = [
        ("female", "Female"),
        ("male", "Male"),
        ("other", "Other"),
        ("undisclosed", "Prefer not to say"),
    ]
    STATUS_CHOICES = [
        ("active", "Active"),
        ("transferred", "Transferred"),
        ("suspended", "Suspended"),
        ("graduated", "Graduated"),
    ]

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="students")
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student_profile",
    )
    admission_number = models.CharField(max_length=50)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    date_of_birth = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=20, choices=GENDER_CHOICES, blank=True)
    nationality = models.CharField(max_length=80, default="Kenyan")
    profile_photo = models.ImageField(upload_to="student_photos/", blank=True, null=True)
    address = models.TextField(blank=True)
    admission_date = models.DateField(default=timezone.localdate)
    previous_school = models.CharField(max_length=255, blank=True)
    medical_information = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "admission_number"), name="unique_school_admission_number"),
        ]
        indexes = [
            models.Index(fields=("school", "status"), name="student_school_status_idx"),
        ]

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def current_enrollment(self):
        return self.enrollments.filter(status="active").select_related(
            "school_class",
            "stream",
        ).first()

    def __str__(self):
        return f"{self.full_name} ({self.admission_number})"

    def clean(self):
        if self.user_id and self.school_id and not SchoolMembership.objects.filter(
            user=self.user,
            school=self.school,
            role="student",
            is_active=True,
        ).exists():
            raise ValidationError({"user": "Choose an active student account at this school."})


class Guardian(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="guardians")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="guardian_profiles",
    )
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    occupation = models.CharField(max_length=150, blank=True)
    emergency_contact = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["last_name", "first_name"]

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return self.full_name


class StudentGuardian(models.Model):
    RELATIONSHIP_CHOICES = [
        ("mother", "Mother"),
        ("father", "Father"),
        ("guardian", "Guardian"),
        ("relative", "Relative"),
        ("other", "Other"),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="guardian_links")
    guardian = models.ForeignKey(Guardian, on_delete=models.PROTECT, related_name="student_links")
    relationship = models.CharField(max_length=20, choices=RELATIONSHIP_CHOICES)
    is_primary = models.BooleanField(default=False)
    can_receive_updates = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("student", "guardian"), name="unique_student_guardian"),
            models.UniqueConstraint(
                fields=("student",),
                condition=Q(is_primary=True),
                name="uniq_primary_guardian_per_student",
            ),
        ]

    def clean(self):
        if self.student_id and self.guardian_id and self.student.school_id != self.guardian.school_id:
            raise ValidationError("A guardian and student must belong to the same school.")

    def __str__(self):
        return f"{self.guardian} — {self.student}"


class StudentStatusEvent(models.Model):
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="status_history")
    previous_status = models.CharField(max_length=20, choices=Student.STATUS_CHOICES)
    new_status = models.CharField(max_length=20, choices=Student.STATUS_CHOICES)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="student_status_changes",
    )
    notes = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]

    def __str__(self):
        return f"{self.student}: {self.previous_status} -> {self.new_status}"


class Enrollment(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("completed", "Completed"),
        ("withdrawn", "Withdrawn"),
    ]

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    school_class = models.ForeignKey(
        "school_structure.SchoolClass",
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    stream = models.ForeignKey(
        "school_structure.Stream",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="enrollments",
    )
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")

    class Meta:
        ordering = ["-start_date", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=("student",),
                condition=Q(status="active"),
                name="uniq_active_student_enrollment",
            ),
        ]
        indexes = [
            models.Index(fields=("school_class", "status"), name="enrollment_class_status_idx"),
        ]

    def clean(self):
        errors = {}
        if self.student_id and self.school_class_id:
            if self.student.school_id != self.school_class.school_id:
                errors["school_class"] = "Students can only be enrolled in classes at their school."
        if self.stream_id and self.school_class_id and self.stream.school_class_id != self.school_class_id:
            errors["stream"] = "The selected stream does not belong to this class."
        if self.end_date and self.start_date and self.end_date < self.start_date:
            errors["end_date"] = "The end date must be on or after the start date."
        if self.school_class_id and self.status == "active":
            active_enrollments = self.school_class.enrollments.filter(status="active")
            if self.pk:
                active_enrollments = active_enrollments.exclude(pk=self.pk)
            if active_enrollments.count() >= self.school_class.capacity:
                errors["school_class"] = "This class is at capacity."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.student} — {self.school_class}"


class AdmissionApplication(models.Model):
    STATUS_CHOICES = [
        ("submitted", "Submitted"),
        ("under_review", "Under review"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("withdrawn", "Withdrawn"),
    ]

    RELATIONSHIP_CHOICES = StudentGuardian.RELATIONSHIP_CHOICES

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="admission_applications")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    desired_class = models.ForeignKey(
        "school_structure.SchoolClass",
        on_delete=models.PROTECT,
        related_name="admission_applications",
    )
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    date_of_birth = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=20, choices=Student.GENDER_CHOICES, blank=True)
    nationality = models.CharField(max_length=80, default="Kenyan")
    address = models.TextField(blank=True)
    previous_school = models.CharField(max_length=255, blank=True)
    guardian_first_name = models.CharField(max_length=150)
    guardian_last_name = models.CharField(max_length=150)
    guardian_relationship = models.CharField(max_length=20, choices=RELATIONSHIP_CHOICES)
    guardian_phone = models.CharField(max_length=20)
    guardian_email = models.EmailField(blank=True)
    applicant_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="submitted")
    decision_notes = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(blank=True, null=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_admission_applications",
    )
    admitted_student = models.OneToOneField(
        Student,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admission_application",
    )

    class Meta:
        ordering = ["-submitted_at", "-pk"]
        indexes = [
            models.Index(fields=("school", "status", "submitted_at"), name="admission_school_status_idx"),
        ]

    def clean(self):
        if self.desired_class_id and self.school_id and self.desired_class.school_id != self.school_id:
            raise ValidationError({"desired_class": "Choose a class belonging to this school."})
        if self.admitted_student_id and self.school_id and self.admitted_student.school_id != self.school_id:
            raise ValidationError({"admitted_student": "The admitted student must belong to this school."})
        if self.status == "accepted" and not self.admitted_student_id:
            raise ValidationError({"status": "An accepted application must be linked to an admitted student."})

    def __str__(self):
        return f"{self.reference} — {self.first_name} {self.last_name}"
