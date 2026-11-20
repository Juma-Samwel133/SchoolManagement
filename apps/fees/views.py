import csv
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.organizations.models import School
from apps.school_structure.models import SchoolClass
from apps.students.models import Student

from .forms import FeeItemForm, FeePaymentForm, FeeReportFilterForm, InvoiceGenerationForm
from .models import FeeInvoice, FeeItem, FeePayment, InvoiceLine

MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


def _manager_or_forbidden(user, membership):
    return None if can_manage_school(user, membership) else HttpResponseForbidden(
        "You do not have permission to manage this school's fees."
    )


def _invoice_students(school_class, term):
    return Student.objects.filter(
        school=school_class.school,
        enrollments__school_class=school_class,
        enrollments__start_date__lte=term.end_date,
    ).filter(
        Q(enrollments__end_date__gte=term.start_date) | Q(enrollments__end_date__isnull=True),
    ).distinct().order_by("last_name", "first_name")


def _annotate_invoice_balances(invoices):
    line_totals = InvoiceLine.objects.filter(invoice_id=OuterRef("pk")).order_by().values(
        "invoice_id"
    ).annotate(total=Sum("amount")).values("total")[:1]
    payment_totals = FeePayment.objects.filter(invoice_id=OuterRef("pk")).order_by().values(
        "invoice_id"
    ).annotate(total=Sum("amount")).values("total")[:1]
    return invoices.annotate(
        billed_amount=Coalesce(
            Subquery(line_totals, output_field=MONEY_FIELD),
            Value(0, output_field=MONEY_FIELD),
            output_field=MONEY_FIELD,
        ),
        collected_amount=Coalesce(
            Subquery(payment_totals, output_field=MONEY_FIELD),
            Value(0, output_field=MONEY_FIELD),
            output_field=MONEY_FIELD,
        ),
    ).annotate(outstanding_balance=F("billed_amount") - F("collected_amount"))


@login_required
def fee_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    fee_items = FeeItem.objects.filter(term__academic_year__school=school).select_related(
        "term__academic_year",
        "school_class",
    )
    invoices = FeeInvoice.objects.filter(term__academic_year__school=school).select_related(
        "student",
        "term",
        "school_class",
    )[:50]
    school_invoices = FeeInvoice.objects.filter(term__academic_year__school=school)
    invoice_balances = _annotate_invoice_balances(school_invoices)
    totals = invoice_balances.aggregate(
        billed=Sum("billed_amount"),
        collected=Sum("collected_amount"),
        outstanding=Sum("outstanding_balance"),
    )
    overdue_totals = invoice_balances.filter(
        due_date__lt=timezone.localdate(),
        outstanding_balance__gt=0,
    ).aggregate(balance=Sum("outstanding_balance"), invoice_count=Count("pk"))
    overdue_invoices = invoice_balances.filter(
        due_date__lt=timezone.localdate(),
        outstanding_balance__gt=0,
    ).select_related(
        "student",
        "term__academic_year",
        "school_class",
    ).order_by("due_date", "student__last_name", "student__first_name")[:10]
    return render(
        request,
        "fees/workspace.html",
        {
            "school": school,
            "fee_items": fee_items,
            "invoices": invoices,
            "generation_form": InvoiceGenerationForm(school=school),
            "collection_summary": {
                "billed": totals["billed"] or 0,
                "collected": totals["collected"] or 0,
                "outstanding": totals["outstanding"] or 0,
                "overdue_balance": overdue_totals["balance"] or 0,
                "overdue_count": overdue_totals["invoice_count"],
            },
            "overdue_invoices": overdue_invoices,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def fee_item_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = FeeItemForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        fee_item = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="FeeItem",
            object_id=fee_item.pk,
            details=f"Created fee item {fee_item.name} for {fee_item.school_class.name}/{fee_item.term.name}",
        )
        messages.success(request, f"Fee item {fee_item.name} has been added.")
        return redirect("fees:workspace", school_id=school.pk)
    return render(request, "fees/fee_item_form.html", {"school": school, "form": form})


@login_required
@require_POST
def invoice_generate_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = InvoiceGenerationForm(request.POST, school=school)
    if not form.is_valid():
        messages.error(request, "Choose a valid term and class in this school.")
        return redirect("fees:workspace", school_id=school.pk)

    term = form.cleaned_data["term"]
    school_class = form.cleaned_data["school_class"]
    if term.academic_year.school_id != school.pk or school_class.school_id != school.pk:
        return HttpResponseForbidden("The selected term and class must belong to this school.")
    fee_items = list(FeeItem.objects.filter(term=term, school_class=school_class))
    if not fee_items:
        messages.error(request, "Add at least one fee item for this class and term before generating invoices.")
        return redirect("fees:workspace", school_id=school.pk)

    created_count = 0
    with transaction.atomic():
        SchoolClass.objects.select_for_update().get(pk=school_class.pk)
        for student in _invoice_students(school_class, term):
            invoice, created = FeeInvoice.objects.get_or_create(
                term=term,
                student=student,
                defaults={
                    "school_class": school_class,
                    "due_date": term.start_date,
                    "created_by": request.user,
                },
            )
            if not created:
                continue
            invoice.full_clean()
            invoice.save()
            InvoiceLine.objects.bulk_create(
                [
                    InvoiceLine(
                        invoice=invoice,
                        fee_item=item,
                        description=item.name,
                        amount=item.amount,
                    )
                    for item in fee_items
                ]
            )
            created_count += 1
    record_audit_event(
        actor=request.user,
        action="create",
        request=request,
        model_name="FeeInvoice",
        object_id="",
        details=f"Generated {created_count} invoices for {school_class.name}/{term.name} at {school.code}",
    )
    messages.success(request, f"Generated {created_count} new invoice(s). Existing invoices were left unchanged.")
    return redirect("fees:workspace", school_id=school.pk)


@login_required
def invoice_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    invoices = FeeInvoice.objects.filter(term__academic_year__school=school).select_related(
        "student",
        "term__academic_year",
        "school_class",
    )
    selected_term = request.GET.get("term", "").strip()
    if selected_term:
        invoices = invoices.filter(term_id=selected_term)
    return render(
        request,
        "fees/invoice_list.html",
        {
            "school": school,
            "invoices": invoices,
            "terms": school.academic_years.prefetch_related("terms"),
            "selected_term": selected_term,
        },
    )


@login_required
@require_http_methods(["GET"])
def invoice_export_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden

    invoices = FeeInvoice.objects.filter(
        term__academic_year__school=school,
        school_class__school=school,
        student__school=school,
    ).select_related(
        "student",
        "school_class",
        "term__academic_year",
    ).prefetch_related(
        "lines",
        "payments",
    )
    selected_term = request.GET.get("term", "").strip()
    if selected_term:
        if not selected_term.isascii() or not selected_term.isdecimal():
            return HttpResponseBadRequest("The selected term is invalid.")
        invoices = invoices.filter(term_id=selected_term)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="school-{school.pk}-fee-invoices.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Student",
            "Admission number",
            "Class",
            "Academic year",
            "Term",
            "Due date",
            "Total",
            "Paid",
            "Balance",
            "Status",
        ]
    )

    today = timezone.localdate()
    for invoice in invoices:
        total = sum((line.amount for line in invoice.lines.all()), Decimal("0.00"))
        paid = sum((payment.amount for payment in invoice.payments.all()), Decimal("0.00"))
        balance = total - paid
        if balance <= 0:
            status = "Paid"
        elif paid > 0:
            status = "Partial"
        elif invoice.due_date < today:
            status = "Overdue"
        else:
            status = "Unpaid"

        writer.writerow(
            [
                _spreadsheet_safe(invoice.student.full_name),
                _spreadsheet_safe(invoice.student.admission_number),
                _spreadsheet_safe(invoice.school_class.name),
                _spreadsheet_safe(invoice.term.academic_year.name),
                _spreadsheet_safe(invoice.term.name),
                invoice.due_date.isoformat(),
                total,
                paid,
                balance,
                status,
            ]
        )
    return response


@login_required
def financial_report_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden

    filter_form = FeeReportFilterForm(
        request.GET or None,
        school=school,
    )
    if not filter_form.is_valid():
        if request.GET.get("format") == "csv":
            return HttpResponseBadRequest("The financial report filters are invalid.")
        return render(
            request,
            "fees/financial_report.html",
            {
                "school": school,
                "filter_form": filter_form,
                "filters_valid": False,
            },
        )

    filters = filter_form.cleaned_data
    invoice_balances = _annotate_invoice_balances(
        FeeInvoice.objects.filter(
            term__academic_year__school=school,
            school_class__school=school,
            student__school=school,
        )
    )
    payments = FeePayment.objects.filter(
        invoice__term__academic_year__school=school,
        invoice__school_class__school=school,
        invoice__student__school=school,
    )
    if filters["term"]:
        invoice_balances = invoice_balances.filter(term=filters["term"])
        payments = payments.filter(invoice__term=filters["term"])
    if filters["school_class"]:
        invoice_balances = invoice_balances.filter(school_class=filters["school_class"])
        payments = payments.filter(invoice__school_class=filters["school_class"])
    if filters["start_date"]:
        payments = payments.filter(received_at__date__gte=filters["start_date"])
    if filters["end_date"]:
        payments = payments.filter(received_at__date__lte=filters["end_date"])
    if filters["channel"]:
        payments = payments.filter(channel=filters["channel"])

    invoice_summary = invoice_balances.aggregate(
        billed=Sum("billed_amount"),
        current_paid=Sum("collected_amount"),
        outstanding=Sum("outstanding_balance"),
        invoice_count=Count("pk"),
    )
    overdue_summary = invoice_balances.filter(
        due_date__lt=timezone.localdate(),
        outstanding_balance__gt=0,
    ).aggregate(balance=Sum("outstanding_balance"), invoice_count=Count("pk"))
    payment_summary = payments.aggregate(
        collected=Sum("amount"),
        payment_count=Count("pk"),
        average_payment=Avg("amount"),
    )
    channel_rows = list(
        payments.values("channel").annotate(
            amount=Sum("amount"),
            payment_count=Count("pk"),
        ).order_by("channel")
    )
    for row in channel_rows:
        row["channel_label"] = dict(FeePayment.CHANNEL_CHOICES)[row["channel"]]
    class_rows = list(
        invoice_balances.values("school_class__name").annotate(
            billed=Sum("billed_amount"),
            paid=Sum("collected_amount"),
            outstanding=Sum("outstanding_balance"),
            invoice_count=Count("pk"),
        ).order_by("school_class__name")
    )
    recent_payments = payments.select_related(
        "invoice__student",
        "invoice__school_class",
        "invoice__term__academic_year",
        "received_by",
    ).order_by("-received_at", "-pk")

    summary = {
        "billed": invoice_summary["billed"] or Decimal("0.00"),
        "current_paid": invoice_summary["current_paid"] or Decimal("0.00"),
        "outstanding": invoice_summary["outstanding"] or Decimal("0.00"),
        "invoice_count": invoice_summary["invoice_count"],
        "collected": payment_summary["collected"] or Decimal("0.00"),
        "payment_count": payment_summary["payment_count"],
        "average_payment": payment_summary["average_payment"] or Decimal("0.00"),
        "overdue_balance": overdue_summary["balance"] or Decimal("0.00"),
        "overdue_count": overdue_summary["invoice_count"],
    }
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="school-{school.pk}-financial-report.csv"'
        writer = csv.writer(response)
        writer.writerow(["Financial report", _spreadsheet_safe(school.name)])
        writer.writerow(["Payments received in selected period (KES)", f'{summary["collected"]:.2f}'])
        writer.writerow(["Payment count", summary["payment_count"]])
        writer.writerow(["Billed on selected invoices (KES)", f'{summary["billed"]:.2f}'])
        writer.writerow(["Current paid on selected invoices (KES)", f'{summary["current_paid"]:.2f}'])
        writer.writerow(["Current outstanding balance (KES)", f'{summary["outstanding"]:.2f}'])
        writer.writerow(["Overdue balance (KES)", f'{summary["overdue_balance"]:.2f}'])
        writer.writerow([])
        writer.writerow(["Payment channel", "Payments", "Amount (KES)"])
        for row in channel_rows:
            writer.writerow(
                [
                    _spreadsheet_safe(row["channel_label"]),
                    row["payment_count"],
                    f'{row["amount"]:.2f}',
                ]
            )
        writer.writerow([])
        writer.writerow(["Class", "Invoices", "Billed (KES)", "Paid (KES)", "Outstanding (KES)"])
        for row in class_rows:
            writer.writerow(
                [
                    _spreadsheet_safe(row["school_class__name"]),
                    row["invoice_count"],
                    f'{row["billed"]:.2f}',
                    f'{row["paid"]:.2f}',
                    f'{row["outstanding"]:.2f}',
                ]
            )
        return response

    return render(
        request,
        "fees/financial_report.html",
        {
            "school": school,
            "filter_form": filter_form,
            "filters_valid": True,
            "summary": summary,
            "channel_rows": channel_rows,
            "class_rows": class_rows,
            "recent_payments": recent_payments[:25],
            "report_query": request.GET.urlencode(),
        },
    )


def _spreadsheet_safe(value):
    text = str(value)
    if text.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


@login_required
def invoice_detail_view(request, school_id, invoice_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    invoice = get_object_or_404(
        FeeInvoice.objects.select_related("student", "school_class", "term__academic_year"),
        pk=invoice_id,
        term__academic_year__school=school,
    )
    return render(
        request,
        "fees/invoice_detail.html",
        {
            "school": school,
            "invoice": invoice,
            "lines": invoice.lines.select_related("fee_item"),
            "payments": invoice.payments.select_related("received_by"),
        },
    )


@login_required
def payment_receipt_view(request, school_id, payment_id):
    school = get_object_or_404(School, pk=school_id)
    payment = get_object_or_404(
        FeePayment.objects.select_related(
            "invoice__student",
            "invoice__school_class",
            "invoice__term__academic_year",
            "received_by",
        ),
        pk=payment_id,
        invoice__term__academic_year__school=school,
    )
    is_guardian = request.user.role == "parent" and payment.invoice.student.guardian_links.filter(
        guardian__user=request.user,
        guardian__school=school,
        can_receive_updates=True,
    ).exists()
    if not is_guardian:
        _, membership = get_school_access(request.user, school.pk)
        forbidden = _manager_or_forbidden(request.user, membership)
        if forbidden:
            return forbidden
    return render(
        request,
        "fees/payment_receipt.html",
        {"school": school, "payment": payment, "invoice": payment.invoice},
    )


@login_required
@require_http_methods(["GET", "POST"])
def payment_create_view(request, school_id, invoice_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    invoice = get_object_or_404(
        FeeInvoice.objects.select_related("student", "term__academic_year"),
        pk=invoice_id,
        term__academic_year__school=school,
    )
    if request.method == "POST":
        with transaction.atomic():
            invoice = FeeInvoice.objects.select_for_update().get(pk=invoice.pk)
            form = FeePaymentForm(request.POST, invoice=invoice)
            if form.is_valid():
                payment = form.save(commit=False)
                payment.received_by = request.user
                payment.full_clean()
                payment.save()
            else:
                payment = None
        if payment:
            record_audit_event(
                actor=request.user,
                action="create",
                request=request,
                model_name="FeePayment",
                object_id=payment.pk,
                details=f"Received {payment.amount} {payment.get_channel_display()} for invoice {invoice.pk}",
            )
            messages.success(request, f"Payment recorded. Receipt {payment.receipt_number}.")
            return redirect("fees:invoice-detail", school_id=school.pk, invoice_id=invoice.pk)
    else:
        form = FeePaymentForm(invoice=invoice)
    return render(
        request,
        "fees/payment_form.html",
        {"school": school, "invoice": invoice, "form": form},
    )
