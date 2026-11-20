import logging
from decimal import Decimal
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Avg, Count, DecimalField, ExpressionWrapper, F, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.crypto import get_random_string
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_http_methods

from apps.academics.models import Mark, Term
from apps.accounts.models import User
from apps.auditlog.services import record_audit_event
from apps.fees.models import FeeInvoice
from apps.organizations.access import can_manage_school, get_school_access
from apps.organizations.models import School
from apps.school_structure.models import SchoolClass, Teacher

from .forms import (
    AdmissionApplicationForm,
    AdmissionDecisionForm,
    GuardianForm,
    StudentForm,
    StudentGuardianForm,
)
from .models import (
    AdmissionApplication,
    Enrollment,
    Guardian,
    Student,
    StudentGuardian,
    StudentStatusEvent,
)

logger = logging.getLogger(__name__)


def _student_queryset(user, school, membership):
    students = Student.objects.filter(school=school)
    if can_manage_school(user, membership):
        return students
    if membership and membership.role == "teacher":
        teacher = Teacher.objects.filter(school=school, user=user, is_active=True).first()
        if teacher:
            return students.filter(
                enrollments__status="active",
            ).filter(
                Q(enrollments__school_class__class_teacher=teacher)
                | Q(enrollments__school_class__class_subjects__teacher=teacher)
            ).distinct()
    return None


def _school_manager_or_forbidden(user, membership):
    return None if can_manage_school(user, membership) else HttpResponseForbidden(
        "You do not have permission to manage this school's student records."
    )


def _send_guardian_password_setup_email(request, user):
    context = {
        "domain": request.get_host(),
        "protocol": "https" if request.is_secure() else "http",
        "site_name": "SchoolHub",
        "user": user,
        "uid": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    }
    subject = "".join(
        render_to_string("accounts/password_reset_subject.txt", context).splitlines()
    )
    body = render_to_string("accounts/password_reset_email.html", context)
    message = EmailMultiAlternatives(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])
    if message.send(fail_silently=False) != 1:
        raise SMTPException("The email backend did not confirm delivery.")


@login_required
def student_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    students = _student_queryset(request.user, school, membership)
    if students is None:
        return HttpResponseForbidden("You do not have access to student records at this school.")
    students = students.select_related("school").prefetch_related(
        "enrollments__school_class",
        "enrollments__stream",
    )
    query = request.GET.get("q", "").strip()
    if query:
        students = students.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(admission_number__icontains=query)
        )
    return render(
        request,
        "students/student_list.html",
        {
            "school": school,
            "students": students,
            "query": query,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def student_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden

    form = StudentForm(request.POST or None, request.FILES or None, school=school)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            student = form.save()
            school_class = form.cleaned_data.get("current_class")
            if school_class and student.status == "active":
                school_class = SchoolClass.objects.select_for_update().get(pk=school_class.pk)
                enrollment = Enrollment(
                    student=student,
                    school_class=school_class,
                    stream=form.cleaned_data.get("stream"),
                    start_date=student.admission_date,
                )
                enrollment.full_clean()
                enrollment.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Student",
            object_id=student.pk,
            details=f"Registered student {student.admission_number} at {school.code}",
        )
        messages.success(request, f"{student.full_name} has been registered.")
        return redirect("students:detail", school_id=school.pk, student_id=student.pk)
    return render(request, "students/student_form.html", {"school": school, "form": form, "is_new": True})


@login_required
@require_http_methods(["GET", "POST"])
def student_update_view(request, school_id, student_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    student = get_object_or_404(Student, pk=student_id, school=school)
    previous_status = student.status
    previous_enrollment = student.enrollments.filter(status="active").first()
    form = StudentForm(request.POST or None, request.FILES or None, instance=student, school=school)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            class_ids = {form.cleaned_data["current_class"].pk} if form.cleaned_data.get("current_class") else set()
            if previous_enrollment:
                class_ids.add(previous_enrollment.school_class_id)
            list(SchoolClass.objects.select_for_update().filter(pk__in=class_ids).order_by("pk"))
            student = form.save()
            new_class = form.cleaned_data.get("current_class")
            new_stream = form.cleaned_data.get("stream")
            if student.status in {"transferred", "graduated"} and previous_enrollment:
                previous_enrollment.status = "completed"
                previous_enrollment.end_date = timezone.localdate()
                previous_enrollment.save(update_fields=["status", "end_date"])
            if student.status != "active":
                from apps.transport.models import TransportAssignment

                assignments = TransportAssignment.objects.select_for_update().filter(
                    student=student,
                    end_date__isnull=True,
                )
                for assignment in assignments:
                    assignment.end_date = max(timezone.localdate(), assignment.start_date)
                    assignment.full_clean()
                    assignment.save(update_fields=["end_date"])
                    record_audit_event(
                        actor=request.user,
                        action="update",
                        request=request,
                        model_name="TransportAssignment",
                        object_id=assignment.pk,
                        details=(
                            f"Ended transport assignment for {student.full_name} "
                            f"after student status changed to {student.status}"
                        ),
                    )
            elif new_class:
                if (
                    previous_enrollment is None
                    or previous_enrollment.school_class_id != new_class.pk
                    or previous_enrollment.stream_id != getattr(new_stream, "pk", None)
                ):
                    if previous_enrollment:
                        previous_enrollment.status = "completed"
                        previous_enrollment.end_date = timezone.localdate()
                        previous_enrollment.save(update_fields=["status", "end_date"])
                    enrollment = Enrollment(
                        student=student,
                        school_class=new_class,
                        stream=new_stream,
                        start_date=timezone.localdate(),
                    )
                    enrollment.full_clean()
                    enrollment.save()
            if previous_status != student.status:
                StudentStatusEvent.objects.create(
                    student=student,
                    previous_status=previous_status,
                    new_status=student.status,
                    changed_by=request.user,
                    notes=form.cleaned_data.get("status_notes", ""),
                )
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="Student",
            object_id=student.pk,
            details=f"Updated student {student.admission_number}",
        )
        messages.success(request, f"{student.full_name}'s record has been updated.")
        return redirect("students:detail", school_id=school.pk, student_id=student.pk)
    return render(
        request,
        "students/student_form.html",
        {"school": school, "form": form, "student": student, "is_new": False},
    )


@login_required
def student_detail_view(request, school_id, student_id):
    school, membership = get_school_access(request.user, school_id)
    students = _student_queryset(request.user, school, membership)
    if students is None:
        return HttpResponseForbidden("You do not have access to this student's record.")
    student = get_object_or_404(
        students.select_related("school").prefetch_related(
            "guardian_links__guardian",
            "enrollments__school_class",
            "enrollments__stream",
            "status_history__changed_by",
        ),
        pk=student_id,
    )
    academic_history = Mark.objects.filter(
        student=student,
        exam__term__academic_year__school=school,
        exam__school_class__school=school,
        exam__subject__school=school,
    ).select_related(
        "exam__term__academic_year",
        "exam__school_class",
        "exam__subject",
    )
    manager = can_manage_school(request.user, membership)
    return render(
        request,
        "students/student_detail.html",
        {
            "school": school,
            "student": student,
            "can_manage": manager,
            "show_medical_information": manager,
            "academic_history": academic_history,
            "report_card_terms": Term.objects.filter(
                academic_year__school=school,
                exams__marks__student=student,
                exams__marks__exam__marks_status="approved",
            ).distinct().order_by("-start_date"),
        },
    )


@login_required
def guardian_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    guardians = Guardian.objects.filter(school=school).prefetch_related("student_links__student")
    return render(request, "students/guardian_list.html", {"school": school, "guardians": guardians})


@login_required
@require_http_methods(["POST"])
def guardian_portal_account_view(request, school_id, guardian_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    guardian = get_object_or_404(Guardian, pk=guardian_id, school=school)
    if not guardian.email:
        messages.error(request, f"Add an email address for {guardian.full_name} before enabling portal access.")
        return redirect("students:guardians", school_id=school.pk)

    users = User.objects.filter(email__iexact=guardian.email)
    if users.count() > 1:
        messages.error(request, "More than one account uses this email. Resolve the duplicate accounts before linking.")
        return redirect("students:guardians", school_id=school.pk)
    user = users.first()
    created = False
    if user and user.role != "parent":
        messages.error(request, "This email belongs to a non-guardian account and cannot be linked.")
        return redirect("students:guardians", school_id=school.pk)

    if guardian.user_id and guardian.user_id != getattr(user, "pk", None):
        messages.error(request, "This guardian is already linked to a different account.")
        return redirect("students:guardians", school_id=school.pk)

    if user is None:
        base_username = guardian.email.split("@", 1)[0].strip() or "guardian"
        username = base_username
        suffix = 1
        while User.objects.filter(username__iexact=username).exists():
            username = f"{base_username}{suffix}"
            suffix += 1
        user = User(
            username=username,
            email=guardian.email,
            first_name=guardian.first_name,
            last_name=guardian.last_name,
            role="parent",
        )
        user.set_password(get_random_string(48))
        with transaction.atomic():
            user.save()
            guardian.user = user
            guardian.save(update_fields=["user"])
        created = True
    elif guardian.user_id != user.pk:
        guardian.user = user
        guardian.save(update_fields=["user"])

    record_audit_event(
        actor=request.user,
        action="create" if created else "update",
        request=request,
        model_name="Guardian",
        object_id=guardian.pk,
        details=f"Linked guardian portal account for {guardian.full_name} at {school.code}",
    )
    try:
        _send_guardian_password_setup_email(request, user)
    except (OSError, SMTPException):
        logger.exception("Failed to send guardian password setup email for user %s", user.pk)
        messages.error(
            request,
            f"Portal access is linked to {user.email}, but the setup email could not be sent. "
            "Check the email configuration and resend the setup link.",
        )
    else:
        messages.success(
            request,
            f"Portal access is linked to {user.email}. A password setup link was sent to that email address.",
        )
    return redirect("students:guardians", school_id=school.pk)


@login_required
def guardian_portal_view(request):
    if request.user.role != "parent":
        return HttpResponseForbidden("The guardian portal is available to guardian accounts only.")
    links = StudentGuardian.objects.filter(
        guardian__user=request.user,
        guardian__school_id=F("student__school_id"),
        can_receive_updates=True,
    ).select_related(
        "student__school",
        "guardian",
    ).prefetch_related(
        "student__enrollments__school_class",
        "student__enrollments__stream",
    ).distinct()
    students = [
        {
            "student": link.student,
            "relationship": link.get_relationship_display(),
            "enrollment": next(
                (
                    enrollment
                    for enrollment in link.student.enrollments.all()
                    if enrollment.status == "active"
                ),
                None,
            ),
        }
        for link in links
    ]
    return render(request, "students/guardian_portal.html", {"students": students})


@login_required
def guardian_portal_student_view(request, student_id):
    if request.user.role != "parent":
        return HttpResponseForbidden("The guardian portal is available to guardian accounts only.")
    student = get_object_or_404(
        Student.objects.select_related("school").prefetch_related(
            "enrollments__school_class",
            "enrollments__stream",
        ),
        pk=student_id,
        guardian_links__guardian__user=request.user,
        guardian_links__guardian__school_id=F("school_id"),
        guardian_links__can_receive_updates=True,
    )
    attendance_records = student.attendance_records.select_related(
        "session__school_class",
    ).order_by("-session__date")[:30]
    marks = student.exam_marks.select_related(
        "exam__term__academic_year",
        "exam__school_class",
        "exam__subject",
    ).filter(exam__marks_status="approved")
    transport_assignment = None
    if student.status == "active":
        transport_assignment = student.transport_assignments.filter(
            end_date__isnull=True,
            route__is_active=True,
            route__school_id=student.school_id,
        ).select_related("route").first()
    attendance_summary = student.attendance_records.aggregate(
        total=Count("pk"),
        present=Count("pk", filter=Q(status="present")),
        late=Count("pk", filter=Q(status="late")),
        absent=Count("pk", filter=Q(status="absent")),
        excused=Count("pk", filter=Q(status="excused")),
    )
    academic_summary = marks.aggregate(
        result_count=Count("pk"),
        average_percentage=Avg(
            ExpressionWrapper(
                F("score") * 100 / F("exam__maximum_score"),
                output_field=DecimalField(max_digits=7, decimal_places=2),
            )
        ),
    )
    fee_invoices = FeeInvoice.objects.filter(
        student=student,
        term__academic_year__school_id=student.school_id,
        school_class__school_id=student.school_id,
    ).select_related(
        "term__academic_year",
        "school_class",
    ).prefetch_related(
        "lines",
        "payments",
    )
    fee_summaries = []
    today = timezone.localdate()
    for invoice in fee_invoices:
        total_amount = sum((line.amount for line in invoice.lines.all()), Decimal("0.00"))
        paid_amount = sum((payment.amount for payment in invoice.payments.all()), Decimal("0.00"))
        balance = total_amount - paid_amount
        if balance <= 0:
            status = "paid"
        elif paid_amount > 0:
            status = "partial"
        elif invoice.due_date < today:
            status = "overdue"
        else:
            status = "unpaid"
        fee_summaries.append(
            {
                "invoice": invoice,
                "total_amount": total_amount,
                "paid_amount": paid_amount,
                "balance": balance,
                "status": status,
                "lines": invoice.lines.all(),
                "payments": invoice.payments.all(),
            }
        )
    return render(
        request,
        "students/guardian_portal_student.html",
        {
            "student": student,
            "enrollments": student.enrollments.select_related("school_class", "stream"),
            "attendance_records": attendance_records,
            "marks": marks,
            "attendance_summary": attendance_summary,
            "academic_summary": academic_summary,
            "transport_assignment": transport_assignment,
            "fee_summaries": fee_summaries,
            "report_card_terms": Term.objects.filter(
                academic_year__school=student.school,
                exams__marks__student=student,
                exams__marks__exam__marks_status="approved",
            ).distinct().order_by("-start_date"),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def guardian_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = GuardianForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        guardian = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Guardian",
            object_id=guardian.pk,
            details=f"Registered guardian at {school.code}",
        )
        messages.success(request, f"{guardian.full_name} has been added.")
        return redirect("students:guardians", school_id=school.pk)
    return render(request, "students/guardian_form.html", {"school": school, "form": form})


@login_required
@require_http_methods(["GET", "POST"])
def guardian_link_view(request, school_id, student_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    student = get_object_or_404(Student, pk=student_id, school=school)
    form = StudentGuardianForm(request.POST or None, student=student)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            Student.objects.select_for_update().get(pk=student.pk)
            if form.cleaned_data["is_primary"]:
                student.guardian_links.filter(is_primary=True).update(is_primary=False)
            link = form.save()
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="StudentGuardian",
            object_id=link.pk,
            details=f"Linked guardian to student {student.admission_number}",
        )
        messages.success(request, "Guardian linked to the student.")
        return redirect("students:detail", school_id=school.pk, student_id=student.pk)
    return render(
        request,
        "students/guardian_link_form.html",
        {"school": school, "student": student, "form": form},
    )


@require_http_methods(["GET", "POST"])
def admission_application_create_view(request, school_id):
    school = get_object_or_404(School, pk=school_id)
    form = AdmissionApplicationForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        application = form.save()
        record_audit_event(
            actor=request.user if request.user.is_authenticated else None,
            action="create",
            request=request,
            model_name="AdmissionApplication",
            object_id=application.reference,
            details=f"Received an admission application at {school.code}",
        )
        messages.success(request, "Application submitted. Keep the reference below to check its status.")
        return redirect("students:admission-status", reference=application.reference)
    return render(
        request,
        "students/admission_application_form.html",
        {"school": school, "form": form},
    )


def admission_application_status_view(request, reference):
    application = get_object_or_404(AdmissionApplication, reference=reference)
    return render(
        request,
        "students/admission_application_status.html",
        {"application": application},
    )


@login_required
def admission_application_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    applications = AdmissionApplication.objects.filter(school=school).select_related(
        "desired_class",
        "reviewed_by",
        "admitted_student",
    )
    status = request.GET.get("status", "").strip()
    if status in dict(AdmissionApplication.STATUS_CHOICES):
        applications = applications.filter(status=status)
    query = request.GET.get("q", "").strip()
    if query:
        applications = applications.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(guardian_phone__icontains=query)
            | Q(reference__icontains=query)
        )
    return render(
        request,
        "students/admission_application_list.html",
        {
            "school": school,
            "applications": applications,
            "statuses": AdmissionApplication.STATUS_CHOICES,
            "selected_status": status,
            "query": query,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def admission_application_review_view(request, school_id, application_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _school_manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    application = get_object_or_404(
        AdmissionApplication.objects.select_related("desired_class", "admitted_student"),
        pk=application_id,
        school=school,
    )
    form = AdmissionDecisionForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            application = AdmissionApplication.objects.select_for_update().get(
                pk=application.pk,
                school=school,
            )
            if application.status in {"accepted", "rejected", "withdrawn"}:
                messages.error(request, "This application has already been finalized.")
                return redirect(
                    "students:admission-review",
                    school_id=school.pk,
                    application_id=application.pk,
                )
            decision = form.cleaned_data["decision"]
            if decision == "accepted":
                school_class = SchoolClass.objects.select_for_update().get(
                    pk=form.cleaned_data["school_class"].pk,
                    school=school,
                    is_active=True,
                )
                if school_class.enrollments.filter(status="active").count() >= school_class.capacity:
                    form.add_error("school_class", "This class is at capacity.")
                    return render(
                        request,
                        "students/admission_application_review.html",
                        {"school": school, "application": application, "form": form},
                    )
                student = Student(
                    school=school,
                    admission_number=form.cleaned_data["admission_number"],
                    first_name=application.first_name,
                    last_name=application.last_name,
                    date_of_birth=application.date_of_birth,
                    gender=application.gender,
                    nationality=application.nationality,
                    address=application.address,
                    admission_date=form.cleaned_data["admission_date"],
                    previous_school=application.previous_school,
                    status="active",
                )
                student.full_clean()
                student.save()
                enrollment = Enrollment(
                    student=student,
                    school_class=school_class,
                    stream=form.cleaned_data.get("stream"),
                    start_date=form.cleaned_data["admission_date"],
                )
                enrollment.full_clean()
                enrollment.save()
                guardian = Guardian.objects.create(
                    school=school,
                    first_name=application.guardian_first_name,
                    last_name=application.guardian_last_name,
                    phone=application.guardian_phone,
                    email=application.guardian_email,
                    address=application.address,
                )
                guardian_link = StudentGuardian(
                    student=student,
                    guardian=guardian,
                    relationship=application.guardian_relationship,
                    is_primary=True,
                )
                guardian_link.full_clean()
                guardian_link.save()
                application.admitted_student = student
            application.status = decision
            application.decision_notes = form.cleaned_data["decision_notes"]
            application.reviewed_by = request.user
            application.reviewed_at = timezone.now()
            application.full_clean()
            application.save(
                update_fields=[
                    "status",
                    "decision_notes",
                    "reviewed_by",
                    "reviewed_at",
                    "admitted_student",
                ]
            )
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="AdmissionApplication",
            object_id=application.reference,
            details=f"Marked admission application {application.reference} as {application.get_status_display()}",
        )
        messages.success(request, f"Application marked {application.get_status_display().lower()}.")
        return redirect(
            "students:admission-review",
            school_id=school.pk,
            application_id=application.pk,
        )
    return render(
        request,
        "students/admission_application_review.html",
        {"school": school, "application": application, "form": form},
    )
