from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.organizations.models import School
from apps.school_structure.models import SchoolClass, Subject
from apps.students.models import Student


class AcademicYear(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="academic_years")
    name = models.CharField(max_length=100)
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "name"]
        constraints = [
            models.UniqueConstraint(fields=("school", "name"), name="unique_school_academic_year"),
            models.CheckConstraint(condition=Q(start_date__lte=F("end_date")), name="academic_year_dates_valid"),
        ]

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date must be on or after the start date."})

    def __str__(self):
        return f"{self.name} — {self.school.code}"


class Term(models.Model):
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="terms")
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        ordering = ["start_date", "name"]
        constraints = [
            models.UniqueConstraint(fields=("academic_year", "name"), name="unique_academic_year_term"),
            models.CheckConstraint(condition=Q(start_date__lte=F("end_date")), name="term_dates_valid"),
        ]

    def clean(self):
        errors = {}
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "The end date must be on or after the start date."
        if self.academic_year_id and self.start_date and self.end_date:
            if self.start_date < self.academic_year.start_date or self.end_date > self.academic_year.end_date:
                errors["start_date"] = "Term dates must fall within the academic year."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.name} — {self.academic_year}"


class GradeBand(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="grade_bands")
    label = models.CharField(max_length=20)
    minimum_percentage = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["-minimum_percentage", "label"]
        constraints = [
            models.UniqueConstraint(fields=("school", "label"), name="unique_school_grade_label"),
            models.UniqueConstraint(fields=("school", "minimum_percentage"), name="unique_school_grade_threshold"),
            models.CheckConstraint(
                condition=Q(minimum_percentage__gte=0) & Q(minimum_percentage__lte=100),
                name="grade_threshold_in_percentage_range",
            ),
        ]

    def __str__(self):
        return f"{self.label} (≥{self.minimum_percentage}%)"


class Exam(models.Model):
    MARKS_STATUS_CHOICES = [
        ("draft", "Draft"),
        ("submitted", "Submitted for approval"),
        ("approved", "Approved"),
        ("revision", "Returned for revision"),
    ]

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="exams")
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="exams")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="exams")
    name = models.CharField(max_length=150)
    scheduled_date = models.DateField()
    maximum_score = models.DecimalField(max_digits=7, decimal_places=2, default=100)
    marks_status = models.CharField(max_length=20, choices=MARKS_STATUS_CHOICES, default="draft")
    marks_submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_exams",
    )
    marks_submitted_at = models.DateTimeField(null=True, blank=True)
    marks_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_exams",
    )
    marks_reviewed_at = models.DateTimeField(null=True, blank=True)
    marks_review_notes = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["scheduled_date", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=("term", "school_class", "subject", "name"),
                name="unique_term_class_subject_exam",
            ),
            models.CheckConstraint(condition=Q(maximum_score__gt=0), name="exam_maximum_score_positive"),
        ]

    @property
    def school(self):
        return self.term.academic_year.school

    def clean(self):
        errors = {}
        if self.term_id and self.school_class_id and self.school_class.school_id != self.term.academic_year.school_id:
            errors["school_class"] = "The class must belong to the academic year's school."
        if self.school_class_id and self.subject_id:
            if self.school_class.school_id != self.subject.school_id:
                errors["subject"] = "The subject and class must belong to the same school."
            elif not self.school_class.class_subjects.filter(subject=self.subject).exists():
                errors["subject"] = "Assign this subject to the class before scheduling an exam."
        if self.term_id and self.scheduled_date:
            if not self.term.start_date <= self.scheduled_date <= self.term.end_date:
                errors["scheduled_date"] = "The exam date must fall within the selected term."
        if self.maximum_score is not None and self.maximum_score <= 0:
            errors["maximum_score"] = "The maximum score must be greater than zero."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.name} — {self.school_class} — {self.subject}"


class Mark(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="marks")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="exam_marks")
    score = models.DecimalField(max_digits=7, decimal_places=2)
    remarks = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_marks",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student__last_name", "student__first_name"]
        constraints = [
            models.UniqueConstraint(fields=("exam", "student"), name="unique_exam_student_mark"),
            models.CheckConstraint(condition=Q(score__gte=0), name="mark_score_nonnegative"),
        ]

    def clean(self):
        errors = {}
        if self.exam_id and self.student_id:
            if self.student.school_id != self.exam.school_class.school_id:
                errors["student"] = "The student and exam must belong to the same school."
            else:
                enrollment = self.student.enrollments.filter(
                    school_class=self.exam.school_class,
                    start_date__lte=self.exam.scheduled_date,
                ).filter(
                    Q(end_date__gte=self.exam.scheduled_date) | Q(end_date__isnull=True),
                )
                if not enrollment.exists():
                    errors["student"] = "The student must be enrolled in this class on the exam date."
            if self.score is not None and self.score > self.exam.maximum_score:
                errors["score"] = f"The score cannot exceed {self.exam.maximum_score}."
        if errors:
            raise ValidationError(errors)

    @property
    def percentage(self):
        return self.score / self.exam.maximum_score * 100

    def __str__(self):
        return f"{self.student} — {self.score}/{self.exam.maximum_score}"


class ReportCardComment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="report_card_comments")
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="report_card_comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_card_comments",
    )
    comment = models.TextField(max_length=1500)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student__last_name", "student__first_name"]
        constraints = [
            models.UniqueConstraint(fields=("student", "term"), name="unique_student_term_report_comment"),
        ]

    def clean(self):
        errors = {}
        if self.student_id and self.term_id:
            if self.student.school_id != self.term.academic_year.school_id:
                errors["student"] = "The student and term must belong to the same school."
            elif not self.student.enrollments.filter(
                start_date__lte=self.term.end_date,
            ).filter(
                Q(end_date__gte=self.term.start_date) | Q(end_date__isnull=True),
            ).exists():
                errors["student"] = "The student must be enrolled during the selected term."
        if not self.comment or not self.comment.strip():
            errors["comment"] = "Enter a report comment."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Report comment — {self.student} — {self.term}"
