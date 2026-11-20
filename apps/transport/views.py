from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access

from .forms import TransportAssignmentForm, TransportRouteForm
from .models import TransportAssignment, TransportRoute


def _forbidden():
    return HttpResponseForbidden("You do not have permission to manage this school's transport.")


@login_required
def transport_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return _forbidden()
    routes = TransportRoute.objects.filter(school=school).annotate(
        active_count=Count("assignments", filter=Q(assignments__end_date__isnull=True))
    )
    route_count = routes.filter(is_active=True).count()
    assignments = TransportAssignment.objects.filter(route__school=school).select_related(
        "route",
        "student",
    )
    eligible_student_count = TransportAssignment.objects.filter(
        student__school=school,
        end_date__isnull=True,
    ).values("student_id").distinct().count()
    eligible_student_count = max(
        school.students.filter(status="active").count() - eligible_student_count,
        0,
    )
    return render(
        request,
        "transport/workspace.html",
        {
            "school": school,
            "routes": routes,
            "assignments": assignments,
            "assignment_form": TransportAssignmentForm(school=school),
            "route_count": route_count,
            "active_route_count": route_count,
            "eligible_student_count": eligible_student_count,
            "active_assignment_count": assignments.filter(end_date__isnull=True).count(),
            "today": timezone.localdate(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def transport_route_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return _forbidden()
    form = TransportRouteForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        route = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="TransportRoute",
            object_id=route.pk,
            details=f"Created transport route {route.name} at {school.code}",
        )
        messages.success(request, f"Transport route {route.name} has been created.")
        return redirect("transport:workspace", school_id=school.pk)
    return render(request, "transport/route_form.html", {"school": school, "form": form})


@login_required
@require_POST
def transport_assignment_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return _forbidden()
    form = TransportAssignmentForm(request.POST, school=school)
    if not form.is_valid():
        messages.error(request, "Choose an active route and an eligible student; check route capacity.")
        return redirect("transport:workspace", school_id=school.pk)

    try:
        with transaction.atomic():
            route = TransportRoute.objects.select_for_update().get(
                pk=form.cleaned_data["route"].pk,
                school=school,
                is_active=True,
            )
            form.instance.route = route
            assignment = form.save(assigned_by=request.user)
    except ValidationError:
        messages.error(request, "The route is full or the student already has an active transport assignment.")
        return redirect("transport:workspace", school_id=school.pk)

    record_audit_event(
        actor=request.user,
        action="create",
        request=request,
        model_name="TransportAssignment",
        object_id=assignment.pk,
        details=f"Assigned {assignment.student.full_name} to {route.name} at {school.code}",
    )
    messages.success(request, f"{assignment.student.full_name} has been assigned to {route.name}.")
    return redirect("transport:workspace", school_id=school.pk)


@login_required
@require_POST
def transport_assignment_end_view(request, school_id, assignment_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return _forbidden()
    assignment = get_object_or_404(
        TransportAssignment.objects.select_related("route", "student"),
        pk=assignment_id,
        route__school=school,
        end_date__isnull=True,
    )
    assignment.end_date = max(timezone.localdate(), assignment.start_date)
    assignment.full_clean()
    assignment.save(update_fields=("end_date",))
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="TransportAssignment",
        object_id=assignment.pk,
        details=f"Ended transport assignment for {assignment.student.full_name} on {assignment.route.name}",
    )
    messages.success(request, f"{assignment.student.full_name}'s route assignment has ended.")
    return redirect("transport:workspace", school_id=school.pk)
