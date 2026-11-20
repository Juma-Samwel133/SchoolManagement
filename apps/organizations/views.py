from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.accounts.models import User
from apps.attendance.models import AttendanceSession
from apps.auditlog.services import record_audit_event
from apps.school_structure.models import Teacher
from apps.students.models import AdmissionApplication

from .forms import SchoolProfileForm, SchoolRegistrationForm
from .models import School, SchoolMembership


@require_http_methods(["GET", "POST"])
def school_registration_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")

    form = SchoolRegistrationForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            administrator = User.objects.create_user(
                username=form.cleaned_data["admin_username"],
                email=form.cleaned_data["admin_email"],
                first_name=form.cleaned_data["admin_first_name"],
                last_name=form.cleaned_data["admin_last_name"],
                password=form.cleaned_data["password1"],
                role="school_admin",
            )
            school = form.save()
            SchoolMembership.objects.create(
                user=administrator,
                school=school,
                role="school_admin",
            )

        login(request, administrator, backend="django.contrib.auth.backends.ModelBackend")
        record_audit_event(
            actor=administrator,
            action="create",
            request=request,
            model_name="School",
            object_id=school.pk,
            details=f"Registered school {school.code}",
        )
        messages.success(request, f"{school.name} has been registered.")
        return redirect("dashboard:index")

    return render(request, "organizations/register_school.html", {"form": form})


@login_required
def school_dashboard_view(request):
    if request.user.role == "super_admin":
        schools = School.objects.all()
    else:
        schools = School.objects.filter(
            members__user=request.user,
            members__is_active=True,
        ).distinct()
    school_id = request.GET.get("school_id")
    if school_id:
        school = get_object_or_404(schools, pk=school_id)
    else:
        school = schools.order_by("name").first()
    if school is None:
        return redirect("dashboard:index")

    members = school.members.filter(is_active=True)
    stats = {
        "students": school.students.filter(status="active").count(),
        "teachers": Teacher.objects.filter(school=school, is_active=True).count(),
        "staff": members.exclude(role__in=("student", "teacher")).count(),
        "members": members.count(),
        "classes": school.classes.filter(is_active=True).count(),
        "subjects": school.subjects.filter(is_active=True).count(),
    }
    can_manage = request.user.role == "super_admin" or members.filter(
        user=request.user,
        role__in=SchoolMembership.MANAGER_ROLES,
    ).exists()
    today = timezone.localdate()
    dashboard_metrics = {}
    if can_manage:
        recorded_classes = AttendanceSession.objects.filter(
            school_class__school=school,
            school_class__is_active=True,
            date=today,
        ).count()
        dashboard_metrics = {
            "pending_admissions": AdmissionApplication.objects.filter(
                school=school,
                status__in=("submitted", "under_review"),
            ).count(),
            "attendance_recorded": recorded_classes,
            "attendance_remaining": max(stats["classes"] - recorded_classes, 0),
        }
    return render(
        request,
        "organizations/dashboard.html",
        {
            "school": school,
            "stats": stats,
            "can_manage": can_manage,
            "dashboard_metrics": dashboard_metrics,
            "today": today,
            "schools": schools.order_by("name"),
        },
    )


@login_required
def school_list_view(request):
    if request.user.role == "super_admin":
        schools = School.objects.all().order_by("name")
    else:
        schools = School.objects.filter(
            members__user=request.user,
            members__is_active=True,
        ).distinct().order_by("name")
    return render(request, "organizations/school_list.html", {"schools": schools})


@login_required
@require_http_methods(["GET", "POST"])
def school_profile_view(request, school_id):
    if request.user.role == "super_admin":
        school = get_object_or_404(School, pk=school_id)
    else:
        membership = get_object_or_404(
            SchoolMembership.objects.select_related("school"),
            school_id=school_id,
            user=request.user,
            is_active=True,
        )
        if membership.role not in SchoolMembership.MANAGER_ROLES:
            return HttpResponseForbidden("You do not have permission to change this school's profile.")
        school = membership.school

    form = SchoolProfileForm(request.POST or None, request.FILES or None, instance=school)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            school = form.save()
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="School",
            object_id=school.pk,
            details=f"Updated school profile {school.code}",
        )
        messages.success(request, "School profile updated.")
        return redirect("organizations:dashboard")

    return render(request, "organizations/school_profile.html", {"form": form, "school": school})
