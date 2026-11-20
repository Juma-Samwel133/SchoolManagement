from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.school_structure.models import ClassSubject
from apps.students.models import Enrollment, Student


def validate_pdf_size(upload):
    if upload.size > 10 * 1024 * 1024:
        raise ValidationError("PDF files must be 10 MB or smaller.")


class Course(models.Model):
    class_subject = models.OneToOneField(
        ClassSubject,
        on_delete=models.CASCADE,
        related_name="learning_course",
    )
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["class_subject__school_class__name", "class_subject__subject__name"]

    @property
    def school(self):
        return self.class_subject.school_class.school

    @property
    def teacher(self):
        return self.class_subject.teacher

    def __str__(self):
        return f"{self.title} — {self.class_subject}"


class Lesson(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=180)
    content = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=1)
    resource_file = models.FileField(
        upload_to="learning/resources/",
        blank=True,
        validators=[FileExtensionValidator(["pdf"]), validate_pdf_size],
    )
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=("course", "position"), name="unique_course_lesson_position"),
            models.CheckConstraint(condition=Q(position__gte=1), name="lesson_position_positive"),
        ]

    def __str__(self):
        return f"{self.course.title}: {self.title}"


class Assignment(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="assignments")
    title = models.CharField(max_length=180)
    instructions = models.TextField()
    due_at = models.DateTimeField(null=True, blank=True)
    maximum_score = models.DecimalField(max_digits=7, decimal_places=2, default=100)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at", "created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(maximum_score__gt=0), name="assignment_maximum_score_positive"),
        ]

    def clean(self):
        if self.maximum_score is not None and self.maximum_score <= 0:
            raise ValidationError({"maximum_score": "The maximum score must be greater than zero."})

    def __str__(self):
        return f"{self.title} — {self.course}"


class AssignmentSubmission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="assignment_submissions")
    answer_text = models.TextField(blank=True)
    attachment = models.FileField(
        upload_to="learning/submissions/",
        blank=True,
        validators=[FileExtensionValidator(["pdf"]), validate_pdf_size],
    )
    submitted_at = models.DateTimeField(auto_now=True)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    feedback = models.TextField(blank=True)
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="graded_assignment_submissions",
    )
    graded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=("assignment", "student"),
                name="unique_assignment_student_submission",
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__gte=0),
                name="assignment_submission_score_nonnegative",
            ),
        ]

    def clean(self):
        errors = {}
        if not (self.answer_text.strip() or self.attachment):
            errors["answer_text"] = "Provide written work or attach a PDF."
        if self.assignment_id and self.student_id:
            school_class = self.assignment.course.class_subject.school_class
            if self.student.school_id != school_class.school_id:
                errors["student"] = "The student and assignment must belong to the same school."
            elif not Enrollment.objects.filter(
                student=self.student,
                school_class=school_class,
                status="active",
                start_date__lte=timezone.localdate(),
            ).filter(
                Q(end_date__gte=timezone.localdate()) | Q(end_date__isnull=True),
            ).exists():
                errors["student"] = "The student must be currently enrolled in the course class."
        if (
            self.assignment_id
            and self.score is not None
            and self.score > self.assignment.maximum_score
        ):
            errors["score"] = f"The score cannot exceed {self.assignment.maximum_score}."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.student} — {self.assignment}"


class OnlineExam(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="online_exams")
    title = models.CharField(max_length=180)
    instructions = models.TextField(blank=True)
    opens_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if self.opens_at and self.closes_at and self.closes_at <= self.opens_at:
            raise ValidationError({"closes_at": "The closing time must be after the opening time."})

    def __str__(self):
        return f"{self.title} — {self.course}"

    @property
    def maximum_score(self):
        return sum(self.questions.values_list("points", flat=True))


class OnlineExamQuestion(models.Model):
    CHOICE_CHOICES = [
        ("a", "A"),
        ("b", "B"),
        ("c", "C"),
        ("d", "D"),
    ]

    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name="questions")
    prompt = models.TextField()
    choice_a = models.CharField(max_length=300)
    choice_b = models.CharField(max_length=300)
    choice_c = models.CharField(max_length=300)
    choice_d = models.CharField(max_length=300)
    correct_choice = models.CharField(max_length=1, choices=CHOICE_CHOICES)
    points = models.DecimalField(max_digits=6, decimal_places=2, default=1)
    position = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=("exam", "position"), name="unique_online_exam_question_position"),
            models.CheckConstraint(condition=Q(points__gt=0), name="online_exam_question_points_positive"),
            models.CheckConstraint(condition=Q(position__gte=1), name="online_exam_question_position_positive"),
        ]

    def clean(self):
        errors = {}
        if self.points is not None and self.points <= 0:
            errors["points"] = "Question points must be greater than zero."
        for field in ("choice_a", "choice_b", "choice_c", "choice_d"):
            if not getattr(self, field, "").strip():
                errors[field] = "Enter all four answer choices."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.exam.title} · Question {self.position}"


class OnlineExamAttempt(models.Model):
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="online_exam_attempts")
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    answers = models.JSONField(default=dict, blank=True)
    score = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(fields=("exam", "student"), name="one_attempt_per_exam_student"),
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__gte=0),
                name="online_exam_attempt_score_nonnegative",
            ),
        ]

    def clean(self):
        if self.exam_id and self.student_id:
            school_class = self.exam.course.class_subject.school_class
            if self.student.school_id != school_class.school_id:
                raise ValidationError({"student": "The student and exam must belong to the same school."})
            if not Enrollment.objects.filter(
                student=self.student,
                school_class=school_class,
                status="active",
                start_date__lte=timezone.localdate(),
            ).filter(
                Q(end_date__gte=timezone.localdate()) | Q(end_date__isnull=True),
            ).exists():
                raise ValidationError({"student": "The student must be currently enrolled in the course class."})
            if self.score is not None and self.score > self.exam.maximum_score:
                raise ValidationError({"score": "The exam score cannot exceed the maximum score."})

    def __str__(self):
        return f"{self.student} — {self.exam}"
