from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, DecimalField, ExpressionWrapper, F, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.organizations.models import School
from apps.school_structure.models import Teacher
from apps.attendance.models import AttendanceRecord

from apps.students.models import Student

from .forms import (
    AcademicYearForm,
    AnalyticsFilterForm,
    ExamForm,
    GradeBandForm,
    MarkForm,
    MarkReviewForm,
    ReportCardCommentForm,
    TermForm,
)
from .models import AcademicYear, Exam, GradeBand, Mark, ReportCardComment, Term


def _teacher_has_exam_access(user, exam):
    return Teacher.objects.filter(
        school=exam.school_class.school,
        user=user,
        is_active=True,
        subject_assignments__school_class=exam.school_class,
        subject_assignments__subject=exam.subject,
    ).exists()


def _manager_or_forbidden(user, membership):
    return None if can_manage_school(user, membership) else HttpResponseForbidden(
        "You do not have permission to manage this school's academic records."
    )


def _exam_access_or_forbidden(user, membership, exam):
    if can_manage_school(user, membership) or (
        membership and membership.role == "teacher" and _teacher_has_exam_access(user, exam)
    ):
        return None
    return HttpResponseForbidden("You do not have access to this exam.")


def _teacher_has_report_card_access(user, school, enrollments):
    class_ids = [enrollment.school_class_id for enrollment in enrollments]
    return Teacher.objects.filter(
        school=school,
        user=user,
        is_active=True,
        homeroom_classes__pk__in=class_ids,
    ).exists()


@login_required
def academic_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership) and not (
        membership and membership.role == "teacher"
    ):
        return HttpResponseForbidden("You do not have access to academic records at this school.")
    years = AcademicYear.objects.filter(school=school).prefetch_related("terms__exams")
    exams = Exam.objects.filter(term__academic_year__school=school).select_related(
        "term",
        "school_class",
        "subject",
    )
    if not can_manage_school(request.user, membership):
        exams = exams.filter(
            school_class__class_subjects__teacher__user=request.user,
            school_class__class_subjects__teacher__is_active=True,
            school_class__class_subjects__subject_id=F("subject_id"),
        ).distinct()
    return render(
        request,
        "academics/workspace.html",
        {
            "school": school,
            "years": years,
            "exams": exams,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
def academic_analytics_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    can_manage = can_manage_school(request.user, membership)
    if not can_manage and not (membership and membership.role == "teacher"):
        return HttpResponseForbidden("You do not have access to academic analytics at this school.")

    exams = Exam.objects.filter(
        term__academic_year__school=school,
        marks_status="approved",
    )
    if not can_manage:
        exams = exams.filter(
            school_class__class_subjects__teacher__school=school,
            school_class__class_subjects__teacher__user=request.user,
            school_class__class_subjects__teacher__is_active=True,
            school_class__class_subjects__subject_id=F("subject_id"),
        ).distinct()

    filter_form = AnalyticsFilterForm(
        request.GET or None,
        school=school,
        exams=exams,
    )
    filters_valid = not filter_form.is_bound or filter_form.is_valid()
    marks = Mark.objects.filter(exam__in=exams)
    if filters_valid and filter_form.is_bound:
        filters = filter_form.cleaned_data
        if filters["academic_year"]:
            marks = marks.filter(exam__term__academic_year=filters["academic_year"])
        if filters["school_class"]:
            marks = marks.filter(exam__school_class=filters["school_class"])
        if filters["subject"]:
            marks = marks.filter(exam__subject=filters["subject"])
        student_query = filters["student"].strip()
        if student_query:
            marks = marks.filter(
                Q(student__first_name__icontains=student_query)
                | Q(student__last_name__icontains=student_query)
                | Q(student__admission_number__icontains=student_query)
            )
    elif not filters_valid:
        marks = marks.none()

    percentage = ExpressionWrapper(
        F("score") * 100 / F("exam__maximum_score"),
        output_field=DecimalField(max_digits=7, decimal_places=2),
    )
    summary = marks.aggregate(
        average_percentage=Avg(percentage),
        student_count=Count("student_id", distinct=True),
        exam_count=Count("exam_id", distinct=True),
        mark_count=Count("pk"),
    )
    trends = marks.values(
        "exam__term_id",
        "exam__term__name",
        "exam__term__academic_year__name",
        "exam__term__start_date",
    ).annotate(
        average_percentage=Avg(percentage),
        mark_count=Count("pk"),
    ).order_by("exam__term__start_date", "exam__term__name")
    class_comparisons = marks.values(
        "exam__school_class__name",
    ).annotate(
        average_percentage=Avg(percentage),
        student_count=Count("student_id", distinct=True),
        exam_count=Count("exam_id", distinct=True),
    ).order_by("exam__school_class__name")
    subject_comparisons = marks.values(
        "exam__subject__name",
    ).annotate(
        average_percentage=Avg(percentage),
        student_count=Count("student_id", distinct=True),
        exam_count=Count("exam_id", distinct=True),
    ).order_by("exam__subject__name")
    student_results = marks.values(
        "student_id",
        "student__first_name",
        "student__last_name",
        "student__admission_number",
    ).annotate(
        average_percentage=Avg(percentage),
        exam_count=Count("exam_id", distinct=True),
    ).order_by("-average_percentage", "student__last_name", "student__first_name")

    return render(
        request,
        "academics/analytics.html",
        {
            "school": school,
            "can_manage": can_manage,
            "filter_form": filter_form,
            "filters_valid": filters_valid,
            "summary": summary,
            "trends": trends,
            "class_comparisons": class_comparisons,
            "subject_comparisons": subject_comparisons,
            "student_results": student_results,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def report_card_view(request, school_id, student_id, term_id):
    if request.user.role == "parent":
        school, membership = get_object_or_404(School, pk=school_id), None
    else:
        school, membership = get_school_access(request.user, school_id)
    student = get_object_or_404(Student, pk=student_id, school=school)
    term = get_object_or_404(
        Term.objects.select_related("academic_year"),
        pk=term_id,
        academic_year__school=school,
    )
    enrollments = list(
        student.enrollments.filter(
            start_date__lte=term.end_date,
        ).filter(
            Q(end_date__gte=term.start_date) | Q(end_date__isnull=True),
        ).select_related("school_class", "stream")
    )
    if not enrollments:
        return HttpResponseForbidden("The student was not enrolled during this term.")

    can_manage = can_manage_school(request.user, membership)
    is_guardian = request.user.role == "parent" and student.guardian_links.filter(
        guardian__user=request.user,
        guardian__school=school,
        can_receive_updates=True,
    ).exists()
    is_teacher = (
        membership
        and membership.role == "teacher"
        and _teacher_has_report_card_access(request.user, school, enrollments)
    )
    if not (can_manage or is_guardian or is_teacher):
        return HttpResponseForbidden("You do not have access to this student's report card.")

    comment = ReportCardComment.objects.filter(student=student, term=term).select_related("author").first()
    can_edit_comment = can_manage or is_teacher
    comment_form = ReportCardCommentForm(
        request.POST or None,
        instance=comment,
    )
    if request.method == "POST":
        if not can_edit_comment:
            return HttpResponseForbidden("Only school managers and class teachers can update report comments.")
        if comment_form.is_valid():
            saved_comment = comment_form.save(commit=False)
            saved_comment.student = student
            saved_comment.term = term
            saved_comment.author = request.user
            saved_comment.full_clean()
            saved_comment.save()
            record_audit_event(
                actor=request.user,
                action="update" if comment else "create",
                request=request,
                model_name="ReportCardComment",
                object_id=saved_comment.pk,
                details=(
                    f"Updated term report comment for {student.admission_number} "
                    f"({term.name}, {term.academic_year.name})"
                ),
            )
            messages.success(request, "The report card comment has been saved.")
            return redirect(
                "academics:report-card",
                school_id=school.pk,
                student_id=student.pk,
                term_id=term.pk,
            )

    marks = list(
        Mark.objects.filter(
            student=student,
            exam__term=term,
            exam__term__academic_year__school=school,
            exam__marks_status="approved",
        ).select_related(
            "exam__school_class",
            "exam__subject",
            "recorded_by",
        ).order_by("exam__subject__name", "exam__scheduled_date", "exam__name")
    )
    grade_bands = list(GradeBand.objects.filter(school=school))
    percentages = [mark.percentage for mark in marks]
    average_percentage = (
        sum(percentages, start=0) / len(percentages)
        if percentages
        else None
    )
    overall_grade = next(
        (
            band
            for band in grade_bands
            if average_percentage is not None and average_percentage >= band.minimum_percentage
        ),
        None,
    )
    subject_data = {}
    for mark in marks:
        subject_summary = subject_data.setdefault(
            mark.exam.subject_id,
            {
                "subject": mark.exam.subject,
                "percentages": [],
                "scores": [],
            },
        )
        subject_summary["percentages"].append(mark.percentage)
        subject_summary["scores"].append(mark)
    subject_results = []
    for result in subject_data.values():
        subject_average = sum(result["percentages"], start=0) / len(result["percentages"])
        subject_results.append(
            {
                "subject": result["subject"],
                "average_percentage": subject_average,
                "grade": next(
                    (band for band in grade_bands if subject_average >= band.minimum_percentage),
                    None,
                ),
                "exam_count": len(result["scores"]),
            }
        )
    subject_results.sort(key=lambda result: result["subject"].name)

    term_attendance = AttendanceRecord.objects.filter(
        student=student,
        session__date__range=(term.start_date, term.end_date),
        session__school_class__school=school,
    ).select_related("session__school_class")
    attendance_records = [
        record
        for record in term_attendance
        if any(
            enrollment.school_class_id == record.session.school_class_id
            and enrollment.start_date <= record.session.date
            and (enrollment.end_date is None or enrollment.end_date >= record.session.date)
            for enrollment in enrollments
        )
    ]
    attendance_counts = {
        status: sum(record.status == status for record in attendance_records)
        for status, _ in AttendanceRecord.STATUS_CHOICES
    }
    attendance_count = len(attendance_records)
    attended_count = attendance_counts["present"] + attendance_counts["late"]
    attendance_percentage = attended_count * 100 / attendance_count if attendance_count else None
    return render(
        request,
        "academics/report_card.html",
        {
            "school": school,
            "student": student,
            "term": term,
            "enrollments": enrollments,
            "marks": marks,
            "subject_results": subject_results,
            "average_percentage": average_percentage,
            "overall_grade": overall_grade,
            "attendance_counts": attendance_counts,
            "attendance_count": attendance_count,
            "attended_count": attended_count,
            "attendance_percentage": attendance_percentage,
            "comment": comment,
            "comment_form": comment_form,
            "can_manage": can_manage,
            "can_edit_comment": can_edit_comment,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def academic_year_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = AcademicYearForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        year = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="AcademicYear",
            object_id=year.pk,
            details=f"Created academic year {year.name} at {school.code}",
        )
        messages.success(request, f"Academic year {year.name} has been created.")
        return redirect("academics:workspace", school_id=school.pk)
    return render(request, "academics/year_form.html", {"school": school, "form": form})


@login_required
@require_POST
def academic_year_set_current_view(request, school_id, year_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    year = get_object_or_404(AcademicYear, pk=year_id, school=school)
    with transaction.atomic():
        AcademicYear.objects.filter(school=school, is_current=True).exclude(pk=year.pk).update(is_current=False)
        year.is_current = True
        year.save(update_fields=["is_current"])
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="AcademicYear",
        object_id=year.pk,
        details=f"Set academic year {year.name} as current at {school.code}",
    )
    messages.success(request, f"{year.name} is now the current academic year.")
    return redirect("academics:workspace", school_id=school.pk)


@login_required
@require_http_methods(["GET", "POST"])
def term_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = TermForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        term = form.save(commit=False)
        term.full_clean()
        term.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Term",
            object_id=term.pk,
            details=f"Created term {term.name} in {term.academic_year.name}",
        )
        messages.success(request, f"{term.name} has been added.")
        return redirect("academics:workspace", school_id=school.pk)
    return render(request, "academics/term_form.html", {"school": school, "form": form})


@login_required
@require_http_methods(["GET", "POST"])
def exam_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = ExamForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        exam = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Exam",
            object_id=exam.pk,
            details=f"Scheduled {exam.name} for {exam.school_class.name}/{exam.subject.code}",
        )
        messages.success(request, f"{exam.name} has been scheduled.")
        return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)
    return render(request, "academics/exam_form.html", {"school": school, "form": form})


@login_required
def exam_detail_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(
        Exam.objects.select_related("term__academic_year", "school_class", "subject"),
        pk=exam_id,
        term__academic_year__school=school,
    )
    forbidden = _exam_access_or_forbidden(request.user, membership, exam)
    if forbidden:
        return forbidden
    marks = exam.marks.select_related("student", "recorded_by")
    can_manage = can_manage_school(request.user, membership)
    can_edit_marks = can_manage or exam.marks_status in {"draft", "revision"}
    return render(
        request,
        "academics/exam_detail.html",
        {
            "school": school,
            "exam": exam,
            "marks": marks,
            "can_manage": can_manage,
            "can_edit_marks": can_edit_marks,
            "can_submit_marks": (
                can_edit_marks
                and exam.marks_status in {"draft", "revision"}
                and (
                    can_manage
                    or (membership and membership.role == "teacher" and _teacher_has_exam_access(request.user, exam))
                )
            ),
            "review_form": MarkReviewForm(),
        },
    )


@login_required
def exam_report_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(
        Exam.objects.select_related("term__academic_year", "school_class", "subject"),
        pk=exam_id,
        term__academic_year__school=school,
    )
    forbidden = _exam_access_or_forbidden(request.user, membership, exam)
    if forbidden:
        return forbidden

    students = Student.objects.filter(
        school=school,
        enrollments__school_class=exam.school_class,
        enrollments__start_date__lte=exam.scheduled_date,
    ).filter(
        Q(enrollments__end_date__gte=exam.scheduled_date)
        | Q(enrollments__end_date__isnull=True),
    ).distinct().order_by("last_name", "first_name")
    marks = {
        mark.student_id: mark
        for mark in Mark.objects.filter(exam=exam).select_related("student")
    }
    grade_bands = list(GradeBand.objects.filter(school=school))
    grade_counts = {band.pk: 0 for band in grade_bands}
    rows = []
    percentages = []
    for student in students:
        mark = marks.get(student.pk)
        grade = None
        percentage = None
        if mark:
            percentage = mark.percentage
            percentages.append(percentage)
            grade = next(
                (band for band in grade_bands if percentage >= band.minimum_percentage),
                None,
            )
            if grade:
                grade_counts[grade.pk] += 1
        rows.append({"student": student, "mark": mark, "percentage": percentage, "grade": grade})

    average_percentage = sum(percentages, start=0) / len(percentages) if percentages else None
    grade_summary = [
        {"band": band, "count": grade_counts[band.pk]}
        for band in grade_bands
    ]
    return render(
        request,
        "academics/exam_report.html",
        {
            "school": school,
            "exam": exam,
            "rows": rows,
            "total_students": len(rows),
            "marked_count": len(percentages),
            "average_percentage": average_percentage,
            "grade_summary": grade_summary,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
def grade_band_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    grade_bands = GradeBand.objects.filter(school=school)
    return render(
        request,
        "academics/grade_band_list.html",
        {"school": school, "grade_bands": grade_bands},
    )


@login_required
@require_http_methods(["GET", "POST"])
def grade_band_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = GradeBandForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        grade_band = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="GradeBand",
            object_id=grade_band.pk,
            details=f"Created grade band {grade_band.label} at {school.code}",
        )
        messages.success(request, f"Grade band {grade_band.label} has been added.")
        return redirect("academics:grade-bands", school_id=school.pk)
    return render(
        request,
        "academics/grade_band_form.html",
        {"school": school, "form": form, "is_new": True},
    )


@login_required
@require_http_methods(["GET", "POST"])
def grade_band_update_view(request, school_id, band_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    grade_band = get_object_or_404(GradeBand, pk=band_id, school=school)
    form = GradeBandForm(request.POST or None, instance=grade_band, school=school)
    if request.method == "POST" and form.is_valid():
        grade_band = form.save()
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="GradeBand",
            object_id=grade_band.pk,
            details=f"Updated grade band {grade_band.label} at {school.code}",
        )
        messages.success(request, f"Grade band {grade_band.label} has been updated.")
        return redirect("academics:grade-bands", school_id=school.pk)
    return render(
        request,
        "academics/grade_band_form.html",
        {"school": school, "form": form, "grade_band": grade_band, "is_new": False},
    )


@login_required
@require_POST
def grade_band_delete_view(request, school_id, band_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    grade_band = get_object_or_404(GradeBand, pk=band_id, school=school)
    if grade_band.minimum_percentage == 0 and GradeBand.objects.filter(school=school).exclude(pk=grade_band.pk).exists():
        messages.error(request, "Keep a 0% baseline grade band while other grade bands are configured.")
        return redirect("academics:grade-bands", school_id=school.pk)
    label = grade_band.label
    band_id = grade_band.pk
    grade_band.delete()
    record_audit_event(
        actor=request.user,
        action="delete",
        request=request,
        model_name="GradeBand",
        object_id=band_id,
        details=f"Deleted grade band {label} at {school.code}",
    )
    messages.success(request, f"Grade band {label} has been deleted.")
    return redirect("academics:grade-bands", school_id=school.pk)


@login_required
@require_http_methods(["GET", "POST"])
def mark_create_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(Exam, pk=exam_id, term__academic_year__school=school)
    forbidden = _exam_access_or_forbidden(request.user, membership, exam)
    if forbidden:
        return forbidden
    can_manage = can_manage_school(request.user, membership)
    if exam.marks_status in {"submitted", "approved"} and not can_manage:
        return HttpResponseForbidden("Submitted or approved marks cannot be changed by teachers.")
    form = MarkForm(request.POST or None, exam=exam)
    if request.method == "POST" and form.is_valid():
        approval_reset = False
        with transaction.atomic():
            exam = Exam.objects.select_for_update().get(pk=exam.pk)
            if exam.marks_status in {"submitted", "approved"}:
                if not can_manage:
                    return HttpResponseForbidden("Submitted or approved marks cannot be changed by teachers.")
                approval_reset = True
                exam.marks_status = "draft"
                exam.marks_submitted_by = None
                exam.marks_submitted_at = None
                exam.marks_reviewed_by = None
                exam.marks_reviewed_at = None
                exam.marks_review_notes = ""
                exam.save(
                    update_fields=[
                        "marks_status",
                        "marks_submitted_by",
                        "marks_submitted_at",
                        "marks_reviewed_by",
                        "marks_reviewed_at",
                        "marks_review_notes",
                    ]
                )
            mark = form.save(commit=False)
            mark.recorded_by = request.user
            mark.full_clean()
            mark.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Mark",
            object_id=mark.pk,
            details=(
                f"Recorded {mark.score}/{exam.maximum_score} for {mark.student.admission_number}"
                + ("; exam approval reset to draft" if approval_reset else "")
            ),
        )
        messages.success(request, f"Mark recorded for {mark.student.full_name}.")
        return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)
    return render(
        request,
        "academics/mark_form.html",
        {"school": school, "exam": exam, "form": form, "is_new": True},
    )


@login_required
@require_http_methods(["GET", "POST"])
def mark_update_view(request, school_id, exam_id, mark_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(Exam, pk=exam_id, term__academic_year__school=school)
    forbidden = _exam_access_or_forbidden(request.user, membership, exam)
    if forbidden:
        return forbidden
    can_manage = can_manage_school(request.user, membership)
    if exam.marks_status in {"submitted", "approved"} and not can_manage:
        return HttpResponseForbidden("Submitted or approved marks cannot be changed by teachers.")
    mark = get_object_or_404(Mark, pk=mark_id, exam=exam)
    form = MarkForm(request.POST or None, exam=exam, instance=mark)
    if request.method == "POST" and form.is_valid():
        previous_score = mark.score
        previous_remarks = mark.remarks
        approval_reset = False
        with transaction.atomic():
            exam = Exam.objects.select_for_update().get(pk=exam.pk)
            if exam.marks_status in {"submitted", "approved"}:
                if not can_manage:
                    return HttpResponseForbidden("Submitted or approved marks cannot be changed by teachers.")
                approval_reset = True
                exam.marks_status = "draft"
                exam.marks_submitted_by = None
                exam.marks_submitted_at = None
                exam.marks_reviewed_by = None
                exam.marks_reviewed_at = None
                exam.marks_review_notes = ""
                exam.save(
                    update_fields=[
                        "marks_status",
                        "marks_submitted_by",
                        "marks_submitted_at",
                        "marks_reviewed_by",
                        "marks_reviewed_at",
                        "marks_review_notes",
                    ]
                )
            mark = form.save(commit=False)
            mark.recorded_by = request.user
            mark.full_clean()
            mark.save()
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="Mark",
            object_id=mark.pk,
            details=(
                f"Updated mark for {mark.student.admission_number}: "
                f"{previous_score} ({previous_remarks or 'no remarks'}) -> "
                f"{mark.score} ({mark.remarks or 'no remarks'})"
                + ("; exam approval reset to draft" if approval_reset else "")
            ),
        )
        messages.success(request, f"Mark updated for {mark.student.full_name}.")
        return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)
    return render(
        request,
        "academics/mark_form.html",
        {"school": school, "exam": exam, "form": form, "is_new": False},
    )


@login_required
@require_POST
def marks_submit_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(Exam, pk=exam_id, term__academic_year__school=school)
    forbidden = _exam_access_or_forbidden(request.user, membership, exam)
    if forbidden:
        return forbidden
    if not can_manage_school(request.user, membership) and not (
        membership and membership.role == "teacher" and _teacher_has_exam_access(request.user, exam)
    ):
        return HttpResponseForbidden("You do not have permission to submit marks for this exam.")

    with transaction.atomic():
        exam = Exam.objects.select_for_update().get(pk=exam.pk)
        if exam.marks_status not in {"draft", "revision"}:
            messages.error(request, "Only draft or returned marks can be submitted.")
            return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)

        enrolled_student_ids = set(
            Student.objects.filter(
                school=school,
                enrollments__school_class=exam.school_class,
                enrollments__start_date__lte=exam.scheduled_date,
            ).filter(
                Q(enrollments__end_date__gte=exam.scheduled_date)
                | Q(enrollments__end_date__isnull=True),
            ).values_list("pk", flat=True).distinct()
        )
        marked_student_ids = set(exam.marks.values_list("student_id", flat=True))
        missing_count = len(enrolled_student_ids - marked_student_ids)
        if not enrolled_student_ids or missing_count:
            messages.error(
                request,
                "Enter a mark for every student enrolled on the exam date before submitting "
                f"({missing_count} missing).",
            )
            return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)

        exam.marks_status = "submitted"
        exam.marks_submitted_by = request.user
        exam.marks_submitted_at = timezone.now()
        exam.marks_reviewed_by = None
        exam.marks_reviewed_at = None
        exam.marks_review_notes = ""
        exam.save(
            update_fields=[
                "marks_status",
                "marks_submitted_by",
                "marks_submitted_at",
                "marks_reviewed_by",
                "marks_reviewed_at",
                "marks_review_notes",
            ]
        )
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="Exam",
        object_id=exam.pk,
        details=(
            f"Marks status changed to submitted for approval: "
            f"{exam.name}/{exam.school_class.name}/{exam.subject.name}"
        ),
    )
    messages.success(request, "Marks were submitted to the school managers for approval.")
    return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)


@login_required
@require_POST
def marks_review_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    exam = get_object_or_404(Exam, pk=exam_id, term__academic_year__school=school)
    form = MarkReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose an approval decision and provide a reason if returning marks.")
        return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)

    with transaction.atomic():
        exam = Exam.objects.select_for_update().get(pk=exam.pk)
        if exam.marks_status != "submitted":
            messages.error(request, "Only submitted marks can be reviewed.")
            return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)
        exam.marks_status = form.cleaned_data["decision"]
        exam.marks_reviewed_by = request.user
        exam.marks_reviewed_at = timezone.now()
        exam.marks_review_notes = form.cleaned_data["notes"].strip()
        exam.save(
            update_fields=[
                "marks_status",
                "marks_reviewed_by",
                "marks_reviewed_at",
                "marks_review_notes",
            ]
        )

    decision_label = exam.get_marks_status_display()
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="Exam",
        object_id=exam.pk,
        details=(
            f"Marks status changed from submitted to {exam.marks_status} for {exam.name}: "
            f"{exam.marks_review_notes or 'No review notes'}"
        ),
    )
    messages.success(request, f"Marks {decision_label.lower()}.")
    return redirect("academics:exam-detail", school_id=school.pk, exam_id=exam.pk)
