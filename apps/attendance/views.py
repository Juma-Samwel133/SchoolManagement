import csv
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.school_structure.models import SchoolClass, Teacher
from apps.students.models import Student

from .forms import AttendanceRegisterForm, AttendanceReportForm
from .models import AttendanceRecord, AttendanceSession


def _teacher_can_take_attendance(user, school_class):
    teacher = Teacher.objects.filter(school=school_class.school, user=user, is_active=True).first()
    return bool(
        teacher
        and (
            school_class.class_teacher_id == teacher.pk
            or school_class.class_subjects.filter(teacher=teacher).exists()
        )
    )


def _students_enrolled_on(school_class, attendance_date):
    return Student.objects.filter(
        school=school_class.school,
        enrollments__school_class=school_class,
        enrollments__start_date__lte=attendance_date,
    ).filter(
        Q(enrollments__end_date__gte=attendance_date) | Q(enrollments__end_date__isnull=True),
    ).distinct().order_by("last_name", "first_name")


def _attendance_date(raw_date):
    if not raw_date:
        return timezone.localdate(), None
    try:
        return forms.DateField().clean(raw_date), None
    except ValidationError:
        return timezone.localdate(), "Enter a valid attendance date."


@login_required
@require_http_methods(["GET", "POST"])
def class_attendance_view(request, school_id, class_id):
    school, membership = get_school_access(request.user, school_id)
    school_class = get_object_or_404(SchoolClass, pk=class_id, school=school)
    can_manage = can_manage_school(request.user, membership)
    can_attend = membership and membership.role == "teacher" and _teacher_can_take_attendance(
        request.user,
        school_class,
    )
    if not can_manage and not can_attend:
        return HttpResponseForbidden("You do not have permission to access this class attendance register.")

    raw_date = request.POST.get("date") if request.method == "POST" else request.GET.get("date")
    selected_date, date_error = _attendance_date(raw_date)
    session = AttendanceSession.objects.filter(school_class=school_class, date=selected_date).first()
    students = list(_students_enrolled_on(school_class, selected_date))
    records = {
        record.student_id: record
        for record in session.records.select_related("student").all()
    } if session else {}
    form = AttendanceRegisterForm(
        request.POST or None,
        students=students,
        records=records,
        initial={"date": selected_date},
    )
    register_rows = [
        {
            "student": student,
            "status": form[f"status_{student.pk}"],
            "remarks": form[f"remarks_{student.pk}"],
        }
        for student in students
    ]

    if request.method == "POST" and form.is_valid():
        if not students:
            messages.error(request, "There are no students enrolled in this class on that date.")
        else:
            with transaction.atomic():
                session, created = AttendanceSession.objects.get_or_create(
                    school_class=school_class,
                    date=form.cleaned_data["date"],
                    defaults={"created_by": request.user},
                )
                for student in students:
                    record = records.get(student.pk) or AttendanceRecord(session=session, student=student)
                    record.status = form.cleaned_data[f"status_{student.pk}"]
                    record.remarks = form.cleaned_data[f"remarks_{student.pk}"]
                    record.marked_by = request.user
                    record.full_clean()
                    record.save()
            record_audit_event(
                actor=request.user,
                action="create" if created else "update",
                request=request,
                model_name="AttendanceSession",
                object_id=session.pk,
                details=f"{'Recorded' if created else 'Updated'} attendance for {school_class.name} on {session.date}",
            )
            messages.success(request, f"Attendance saved for {len(students)} students.")
            return redirect(
                "attendance:class-register",
                school_id=school.pk,
                class_id=school_class.pk,
            )

    recent_sessions = school_class.attendance_sessions.prefetch_related("records").all()[:20]
    return render(
        request,
        "attendance/class_register.html",
        {
            "school": school,
            "school_class": school_class,
            "selected_date": selected_date,
            "students": students,
            "session": session,
            "recent_sessions": recent_sessions,
            "form": form,
            "register_rows": register_rows,
            "can_manage": can_manage,
            "date_error": date_error,
        },
    )


@login_required
def attendance_report_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to view school attendance reports.")

    today = timezone.localdate()
    report_data = request.GET or {
        "start_date": (today - timedelta(days=6)).isoformat(),
        "end_date": today.isoformat(),
    }
    form = AttendanceReportForm(report_data)
    class_summaries = []
    student_summaries = []
    totals = {"sessions": 0, "present": 0, "late": 0, "absent": 0, "excused": 0}
    if form.is_valid():
        start_date = form.cleaned_data["start_date"]
        end_date = form.cleaned_data["end_date"]
        date_filter = Q(attendance_sessions__date__range=(start_date, end_date))
        record_filter = Q(attendance_sessions__date__range=(start_date, end_date))
        classes = SchoolClass.objects.filter(school=school).annotate(
            session_count=Count(
                "attendance_sessions",
                filter=date_filter,
                distinct=True,
            ),
            present_count=Count(
                "attendance_sessions__records",
                filter=record_filter & Q(attendance_sessions__records__status="present"),
                distinct=True,
            ),
            late_count=Count(
                "attendance_sessions__records",
                filter=record_filter & Q(attendance_sessions__records__status="late"),
                distinct=True,
            ),
            absent_count=Count(
                "attendance_sessions__records",
                filter=record_filter & Q(attendance_sessions__records__status="absent"),
                distinct=True,
            ),
            excused_count=Count(
                "attendance_sessions__records",
                filter=record_filter & Q(attendance_sessions__records__status="excused"),
                distinct=True,
            ),
        ).order_by("name")
        for school_class in classes:
            attended = school_class.present_count + school_class.late_count
            expected = attended + school_class.absent_count
            summary = {
                "school_class": school_class,
                "sessions": school_class.session_count,
                "present": school_class.present_count,
                "late": school_class.late_count,
                "absent": school_class.absent_count,
                "excused": school_class.excused_count,
                "attendance_rate": round(attended * 100 / expected, 1) if expected else None,
            }
            class_summaries.append(summary)
            totals["sessions"] += summary["sessions"]
            for status in ("present", "late", "absent", "excused"):
                totals[status] += summary[status]
        student_records = AttendanceRecord.objects.filter(
            session__school_class__school=school,
            student__school=school,
            session__date__range=(start_date, end_date),
        ).values(
            "student_id",
            "student__first_name",
            "student__last_name",
            "student__admission_number",
            "session__school_class_id",
            "session__school_class__name",
        ).annotate(
            present=Count("pk", filter=Q(status="present")),
            late=Count("pk", filter=Q(status="late")),
            absent=Count("pk", filter=Q(status="absent")),
            excused=Count("pk", filter=Q(status="excused")),
        ).order_by(
            "-absent",
            "-late",
            "student__last_name",
            "student__first_name",
        )
        for record in student_records:
            attended = record["present"] + record["late"]
            expected = attended + record["absent"]
            student_summaries.append(
                {
                    **record,
                    "attendance_rate": round(attended * 100 / expected, 1) if expected else None,
                }
            )

    return render(
        request,
        "attendance/report.html",
        {
            "school": school,
            "form": form,
            "class_summaries": class_summaries,
            "student_summaries": student_summaries,
            "totals": totals,
            "report_ready": form.is_valid(),
        },
    )


@login_required
@require_http_methods(["GET"])
def attendance_export_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to export school attendance records.")

    today = timezone.localdate()
    report_data = request.GET or {
        "start_date": (today - timedelta(days=6)).isoformat(),
        "end_date": today.isoformat(),
    }
    form = AttendanceReportForm(report_data)
    if not form.is_valid():
        return render(
            request,
            "attendance/report.html",
            {
                "school": school,
                "form": form,
                "class_summaries": [],
                "student_summaries": [],
                "totals": {"sessions": 0, "present": 0, "late": 0, "absent": 0, "excused": 0},
                "report_ready": False,
            },
        )

    records = AttendanceRecord.objects.filter(
        session__school_class__school=school,
        student__school=school,
        session__date__range=(form.cleaned_data["start_date"], form.cleaned_data["end_date"]),
    ).select_related(
        "session__school_class",
        "student",
    ).order_by(
        "session__date",
        "session__school_class__name",
        "student__last_name",
        "student__first_name",
    )
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="school-{school.pk}-attendance.csv"'
    writer = csv.writer(response)
    writer.writerow(["Date", "Class", "Student", "Admission number", "Status"])
    for record in records:
        writer.writerow(
            [
                record.session.date.isoformat(),
                _spreadsheet_safe(record.session.school_class.name),
                _spreadsheet_safe(record.student.full_name),
                _spreadsheet_safe(record.student.admission_number),
                record.get_status_display(),
            ]
        )
    return response


def _spreadsheet_safe(value):
    text = str(value)
    if text.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text
