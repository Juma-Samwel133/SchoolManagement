from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import School
from apps.students.models import Student


class Book(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="library_books")
    title = models.CharField(max_length=255)
    author = models.CharField(max_length=255)
    isbn = models.CharField(max_length=20, blank=True)
    category = models.CharField(max_length=100, blank=True)
    total_copies = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title", "author"]
        constraints = [
            models.UniqueConstraint(
                fields=("school", "isbn"),
                condition=~Q(isbn=""),
                name="unique_school_library_isbn",
            ),
            models.CheckConstraint(
                condition=Q(total_copies__gt=0),
                name="library_book_copies_positive",
            ),
        ]
        indexes = [
            models.Index(fields=("school", "is_active", "title"), name="library_book_school_idx"),
        ]

    @property
    def available_copies(self):
        on_loan = self.loans.filter(returned_on__isnull=True).count()
        return max(self.total_copies - on_loan, 0)

    def clean(self):
        if self.total_copies is not None and self.total_copies < 1:
            raise ValidationError({"total_copies": "A book must have at least one copy."})
        if self.pk and self.total_copies is not None:
            active_loan_count = self.loans.filter(returned_on__isnull=True).count()
            if self.total_copies < active_loan_count:
                raise ValidationError(
                    {"total_copies": "Copies cannot be reduced below the number currently on loan."}
                )

    def __str__(self):
        return f"{self.title} — {self.author}"


class BookLoan(models.Model):
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="loans")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="book_loans")
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="issued_book_loans",
    )
    issued_on = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    returned_on = models.DateField(blank=True, null=True)
    returned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="returned_book_loans",
    )

    class Meta:
        ordering = ["due_date", "book__title"]
        constraints = [
            models.UniqueConstraint(
                fields=("book", "student"),
                condition=Q(returned_on__isnull=True),
                name="unique_open_student_book_loan",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=models.F("issued_on")),
                name="library_loan_due_after_issue",
            ),
            models.CheckConstraint(
                condition=Q(returned_on__isnull=True) | Q(returned_on__gte=models.F("issued_on")),
                name="library_loan_return_after_issue",
            ),
        ]
        indexes = [
            models.Index(fields=("book", "returned_on"), name="library_loan_book_open_idx"),
            models.Index(fields=("student", "returned_on"), name="library_loan_student_open_idx"),
        ]

    @property
    def is_overdue(self):
        return self.returned_on is None and self.due_date < timezone.localdate()

    def clean(self):
        errors = {}
        if self.book_id and not self.book.is_active:
            errors["book"] = "Archived books cannot be issued."
        if self.book_id and self.student_id:
            if self.book.school_id != self.student.school_id:
                errors["student"] = "The student and book must belong to the same school."
            elif self.student.status != "active":
                errors["student"] = "Only active students may borrow library books."
        if self.issued_on and self.due_date and self.due_date < self.issued_on:
            errors["due_date"] = "The due date must be on or after the issue date."
        if self.issued_on and self.returned_on and self.returned_on < self.issued_on:
            errors["returned_on"] = "The return date must be on or after the issue date."
        if self.book_id and self.returned_on is None:
            open_loans = self.book.loans.filter(returned_on__isnull=True)
            if self.pk:
                open_loans = open_loans.exclude(pk=self.pk)
            if open_loans.count() >= self.book.total_copies:
                errors["book"] = "No copies of this book are currently available."
            if self.student_id and open_loans.filter(student_id=self.student_id).exists():
                errors["student"] = "This student already has an unreturned copy of this book."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.book} → {self.student} ({self.due_date})"
