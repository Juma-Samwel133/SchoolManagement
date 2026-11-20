from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from .forms import BookForm, BookLoanForm
from .models import Book, BookLoan


def _library_access(user, membership):
    return can_manage_school(user, membership) or (
        membership is not None and membership.role == "librarian"
    )


def _library_forbidden():
    return HttpResponseForbidden("You do not have permission to manage this school's library.")


@login_required
def library_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not _library_access(request.user, membership):
        return _library_forbidden()

    books = Book.objects.filter(school=school).annotate(
        available_count=F("total_copies") - Count(
            "loans",
            filter=Q(loans__returned_on__isnull=True),
        ),
    )
    search = request.GET.get("q", "").strip()
    if search:
        books = books.filter(
            Q(title__icontains=search)
            | Q(author__icontains=search)
            | Q(isbn__icontains=search)
            | Q(category__icontains=search)
        )
    loans = BookLoan.objects.filter(book__school=school).select_related(
        "book",
        "student",
    ).order_by("returned_on", "due_date", "book__title")[:100]
    return render(
        request,
        "library/workspace.html",
        {
            "school": school,
            "books": books,
            "loans": loans,
            "search": search,
            "book_count": Book.objects.filter(school=school).count(),
            "available_book_count": Book.objects.filter(
                school=school,
                is_active=True,
                total_copies__gt=0,
            ).count(),
            "book_form": BookForm(school=school),
            "loan_form": BookLoanForm(school=school),
            "active_loan_count": BookLoan.objects.filter(
                book__school=school,
                returned_on__isnull=True,
            ).count(),
            "overdue_loan_count": BookLoan.objects.filter(
                book__school=school,
                returned_on__isnull=True,
                due_date__lt=timezone.localdate(),
            ).count(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def book_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not _library_access(request.user, membership):
        return _library_forbidden()
    form = BookForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        book = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Book",
            object_id=book.pk,
            details=f"Added {book.title} to the library at {school.code}",
        )
        messages.success(request, f"{book.title} has been added to the catalog.")
        return redirect("library:workspace", school_id=school.pk)
    return render(request, "library/book_form.html", {"school": school, "form": form})


@login_required
@require_POST
def book_loan_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not _library_access(request.user, membership):
        return _library_forbidden()
    form = BookLoanForm(request.POST, school=school)
    if not form.is_valid():
        messages.error(request, "Select an available book, an active student, and a valid due date.")
        return redirect("library:workspace", school_id=school.pk)

    try:
        with transaction.atomic():
            locked_book = Book.objects.select_for_update().get(
                pk=form.cleaned_data["book"].pk,
                school=school,
            )
            form.instance.book = locked_book
            loan = form.save(issued_by=request.user)
    except ValidationError:
        messages.error(request, "That book is no longer available or the student already has it.")
        return redirect("library:workspace", school_id=school.pk)

    record_audit_event(
        actor=request.user,
        action="create",
        request=request,
        model_name="BookLoan",
        object_id=loan.pk,
        details=f"Issued {loan.book.title} to {loan.student.full_name} at {school.code}",
    )
    messages.success(request, f"{loan.book.title} has been issued to {loan.student.full_name}.")
    return redirect("library:workspace", school_id=school.pk)


@login_required
@require_POST
def book_loan_return_view(request, school_id, loan_id):
    school, membership = get_school_access(request.user, school_id)
    if not _library_access(request.user, membership):
        return _library_forbidden()
    with transaction.atomic():
        loan = get_object_or_404(
            BookLoan.objects.select_for_update().select_related("book", "student"),
            pk=loan_id,
            book__school=school,
            returned_on__isnull=True,
        )
        loan.returned_on = timezone.localdate()
        loan.returned_by = request.user
        loan.full_clean()
        loan.save(update_fields=("returned_on", "returned_by"))
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="BookLoan",
        object_id=loan.pk,
        details=f"Returned {loan.book.title} from {loan.student.full_name} at {school.code}",
    )
    messages.success(request, f"{loan.book.title} has been marked as returned.")
    return redirect("library:workspace", school_id=school.pk)
