from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.organizations.models import School


class Teacher(models.Model):
    GENDER_CHOICES = [
        ("female", "Female"),
        ("male", "Male"),
        ("other", "Other"),
        ("undisclosed", "Prefer not to say"),
    ]

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="teachers")
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="teacher_profiles",
    )
    employee_id = models.CharField(max_length=50)
    profile_photo = models.ImageField(upload_to="teacher_photos/", blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=20, choices=GENDER_CHOICES, blank=True)
    address = models.TextField(blank=True)
    qualifications = models.TextField(blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    employment_date = models.DateField()
    department = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__last_name", "user__first_name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "employee_id"), name="unique_school_employee_id"),
            models.UniqueConstraint(fields=("school", "user"), name="unique_school_teacher_user"),
        ]
        indexes = [
            models.Index(fields=("school", "is_active"), name="teacher_school_active_idx"),
        ]

    def clean(self):
        if self.user_id and self.user.role not in {"teacher", "school_admin", "principal", "deputy_principal"}:
            raise ValidationError({"user": "Choose a user account with a staff role."})

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.employee_id})"


class SchoolClass(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="classes")
    name = models.CharField(max_length=100)
    capacity = models.PositiveSmallIntegerField(default=40)
    class_teacher = models.ForeignKey(
        Teacher,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="homeroom_classes",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "name"), name="unique_school_class_name"),
            models.CheckConstraint(condition=Q(capacity__gt=0), name="class_capacity_positive"),
        ]

    def clean(self):
        if self.class_teacher_id and self.school_id != self.class_teacher.school_id:
            raise ValidationError({"class_teacher": "The class teacher must belong to the same school."})

    def __str__(self):
        return self.name


class Stream(models.Model):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="streams")
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("school_class", "name"), name="unique_class_stream_name"),
        ]

    def __str__(self):
        return f"{self.school_class.name} {self.name}"


class Subject(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="subjects")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30)
    department = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "code"), name="unique_school_subject_code"),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class ClassSubject(models.Model):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="class_subjects")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="class_assignments")
    teacher = models.ForeignKey(
        Teacher,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subject_assignments",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("school_class", "subject"), name="uniq_class_subject_assignment"),
        ]

    def clean(self):
        if self.school_class_id and self.subject_id:
            if self.school_class.school_id != self.subject.school_id:
                raise ValidationError({"subject": "The subject and class must belong to the same school."})
        if self.teacher_id and self.school_class_id:
            if self.teacher.school_id != self.school_class.school_id:
                raise ValidationError({"teacher": "The teacher and class must belong to the same school."})

    def __str__(self):
        return f"{self.school_class} — {self.subject}"


class TimetableSlot(models.Model):
    WEEKDAY_CHOICES = [
        (0, "Monday"),
        (1, "Tuesday"),
        (2, "Wednesday"),
        (3, "Thursday"),
        (4, "Friday"),
        (5, "Saturday"),
        (6, "Sunday"),
    ]

    class_subject = models.ForeignKey(
        ClassSubject,
        on_delete=models.CASCADE,
        related_name="timetable_slots",
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAY_CHOICES)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    room = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["weekday", "starts_at", "class_subject__school_class__name"]
        constraints = [
            models.CheckConstraint(condition=Q(weekday__gte=0) & Q(weekday__lte=6), name="timetable_weekday_valid"),
            models.CheckConstraint(condition=Q(starts_at__lt=F("ends_at")), name="timetable_times_valid"),
            models.UniqueConstraint(
                fields=("class_subject", "weekday", "starts_at"),
                name="unique_subject_class_weekday_start",
            ),
        ]

    def clean(self):
        errors = {}
        if self.starts_at and self.ends_at and self.starts_at >= self.ends_at:
            errors["ends_at"] = "The lesson end time must be after its start time."
        if self.weekday is not None and not 0 <= self.weekday <= 6:
            errors["weekday"] = "Choose a valid weekday."
        if self.class_subject_id and self.weekday is not None and self.starts_at and self.ends_at:
            overlapping_slots = TimetableSlot.objects.filter(
                weekday=self.weekday,
                starts_at__lt=self.ends_at,
                ends_at__gt=self.starts_at,
            )
            if self.pk:
                overlapping_slots = overlapping_slots.exclude(pk=self.pk)
            class_conflict = overlapping_slots.filter(
                class_subject__school_class_id=self.class_subject.school_class_id,
            ).exists()
            if class_conflict:
                errors["starts_at"] = "This class already has a lesson during that time."
            teacher_id = self.class_subject.teacher_id
            if not teacher_id:
                errors["class_subject"] = "Assign a teacher to this class subject before scheduling it."
            elif overlapping_slots.filter(class_subject__teacher_id=teacher_id).exists():
                errors["class_subject"] = "This teacher already has a lesson during that time."
            if self.room.strip() and overlapping_slots.filter(
                class_subject__school_class__school_id=self.class_subject.school_class.school_id,
                room__iexact=self.room.strip(),
            ).exists():
                errors["room"] = "This room is already booked during that time."
        if errors:
            raise ValidationError(errors)

    @property
    def school(self):
        return self.class_subject.school_class.school

    def __str__(self):
        return f"{self.class_subject} — {self.get_weekday_display()} {self.starts_at}-{self.ends_at}"
