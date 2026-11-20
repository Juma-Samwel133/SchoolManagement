from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.students.models import StudentGuardian

from .forms import SchoolEventForm
from .models import SchoolEvent


def _linked_schools(user):
    return StudentGuardian.objects.filter(
        guardian__user=user,
        guardian__school_id=F("student__school_id"),
        can_receive_updates=True,
    ).values("student__school_id")


@login_required
def event_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to manage school events.")
    events = SchoolEvent.objects.filter(school=school).select_related("created_by")
    return render(
        request,
        "events/workspace.html",
        {
            "school": school,
            "events": events,
            "upcoming_count": events.filter(
                is_published=True,
                event_date__gte=timezone.localdate(),
            ).count(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def event_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to schedule school events.")
    form = SchoolEventForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        event = form.save(school=school, created_by=request.user)
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="SchoolEvent",
            object_id=event.pk,
            details=f"Scheduled school event at {school.code}: {event.title}",
        )
        messages.success(request, "School event added to the family calendar.")
        return redirect("events:workspace", school_id=school.pk)
    return render(request, "events/event_form.html", {"school": school, "form": form})


@login_required
@require_POST
def event_toggle_view(request, school_id, event_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to manage school events.")
    event = get_object_or_404(SchoolEvent, pk=event_id, school=school)
    event.is_published = not event.is_published
    event.save(update_fields=("is_published", "updated_at"))
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="SchoolEvent",
        object_id=event.pk,
        details=f"{'Published' if event.is_published else 'Cancelled'} school event at {school.code}: {event.title}",
    )
    messages.success(request, f"Event {'published' if event.is_published else 'cancelled'}.")
    return redirect("events:workspace", school_id=school.pk)


@login_required
def parent_event_calendar_view(request):
    if request.user.role != "parent":
        return HttpResponseForbidden("The school events calendar is available to guardian accounts only.")
    events = SchoolEvent.objects.filter(
        school_id__in=_linked_schools(request.user),
        is_published=True,
        event_date__gte=timezone.localdate(),
    ).select_related("school").order_by("event_date", "starts_at", "title")[:100]
    return render(request, "events/parent_calendar.html", {"events": events})
