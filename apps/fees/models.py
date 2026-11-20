import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

from apps.academics.models import Term
from apps.school_structure.models import SchoolClass
from apps.students.models import Enrollment, Student


def generate_receipt_number():
    return uuid.uuid4().hex


class FeeItem(models.Model):
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="fee_items")
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="fee_items")
    name = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=("term", "school_class", "name"), name="unique_term_class_fee_item"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="fee_item_amount_positive"),
        ]

    def clean(self):
        if self.term_id and self.school_class_id:
            if self.term.academic_year.school_id != self.school_class.school_id:
                raise ValidationError({"school_class": "The term and class must belong to the same school."})
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({"amount": "The fee amount must be greater than zero."})

    def __str__(self):
        return f"{self.name} — {self.school_class} — {self.term}"


class FeeInvoice(models.Model):
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="fee_invoices")
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="fee_invoices")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="fee_invoices")
    due_date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_fee_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student__last_name", "student__first_name"]
        constraints = [
            models.UniqueConstraint(fields=("term", "student"), name="unique_term_student_fee_invoice"),
        ]

    def clean(self):
        errors = {}
        if self.term_id and self.school_class_id:
            if self.term.academic_year.school_id != self.school_class.school_id:
                errors["school_class"] = "The term and class must belong to the same school."
        if self.student_id and self.school_class_id:
            if self.student.school_id != self.school_class.school_id:
                errors["student"] = "The student and class must belong to the same school."
            elif self.term_id and not Enrollment.objects.filter(
                student=self.student,
                school_class=self.school_class,
                start_date__lte=self.term.end_date,
            ).filter(
                Q(end_date__gte=self.term.start_date) | Q(end_date__isnull=True),
            ).exists():
                errors["student"] = "The student must be enrolled in this class during the selected term."
        if errors:
            raise ValidationError(errors)

    @property
    def total_amount(self):
        total = self.lines.aggregate(total=Sum("amount"))["total"]
        return total or 0

    @property
    def paid_amount(self):
        paid = self.payments.aggregate(total=Sum("amount"))["total"]
        return paid or 0

    @property
    def balance(self):
        return self.total_amount - self.paid_amount

    @property
    def status(self):
        if self.balance <= 0:
            return "paid"
        if self.paid_amount > 0:
            return "partial"
        return "overdue" if self.due_date < timezone.localdate() else "unpaid"

    @property
    def school(self):
        return self.term.academic_year.school

    def __str__(self):
        return f"Invoice {self.pk or 'new'} — {self.student}"


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(FeeInvoice, on_delete=models.CASCADE, related_name="lines")
    fee_item = models.ForeignKey(FeeItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoice_lines")
    description = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["description", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="invoice_line_amount_positive"),
        ]

    def __str__(self):
        return f"{self.description} — {self.amount}"


class FeePayment(models.Model):
    CHANNEL_CHOICES = [
        ("cash", "Cash"),
        ("bank_transfer", "Bank transfer"),
        ("mobile_money", "Mobile money"),
        ("cheque", "Cheque"),
    ]

    invoice = models.ForeignKey(FeeInvoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    channel = models.CharField(max_length=30, choices=CHANNEL_CHOICES)
    reference = models.CharField(max_length=100, blank=True)
    receipt_number = models.CharField(max_length=32, unique=True, default=generate_receipt_number, editable=False)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_fee_payments",
    )
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="fee_payment_amount_positive"),
        ]

    def clean(self):
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({"amount": "The payment must be greater than zero."})
        if self.invoice_id and self.amount is not None:
            prior_payments = self.invoice.payments.all()
            if self.pk:
                prior_payments = prior_payments.exclude(pk=self.pk)
            already_paid = prior_payments.aggregate(total=Sum("amount"))["total"] or 0
            if already_paid + self.amount > self.invoice.total_amount:
                raise ValidationError({"amount": "The payment cannot exceed the invoice balance."})

    def __str__(self):
        return f"{self.receipt_number} — {self.amount}"
