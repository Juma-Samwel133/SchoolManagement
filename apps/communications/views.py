from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.students.models import StudentGuardian

from .forms import AnnouncementForm
from .models import Announcement


def _visible_parent_announcements(user):
    linked_schools = StudentGuardian.objects.filter(
        guardian__user=user,
        guardian__school_id=F("student__school_id"),
        can_receive_updates=True,
    ).values("student__school_id")
    return Announcement.objects.filter(
        school_id__in=linked_schools,
        is_published=True,
    ).select_related("school", "created_by")


@login_required
def announcement_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to manage school announcements.")
    announcements = Announcement.objects.filter(school=school).select_related("created_by")
    parent_count = StudentGuardian.objects.filter(
        student__school=school,
        guardian__school=school,
        can_receive_updates=True,
        guardian__user__isnull=False,
        guardian__user__role="parent",
    ).values("guardian__user_id").distinct().count()
    return render(
        request,
        "communications/workspace.html",
        {
            "school": school,
            "announcements": announcements,
            "parent_count": parent_count,
            "form": AnnouncementForm(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def announcement_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to publish school announcements.")
    form = AnnouncementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        announcement = form.save(school=school, created_by=request.user)
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Announcement",
            object_id=announcement.pk,
            details=f"Published school announcement at {school.code}: {announcement.title}",
        )
        messages.success(request, "Announcement published to linked families.")
        return redirect("communications:workspace", school_id=school.pk)
    return render(
        request,
        "communications/announcement_form.html",
        {"school": school, "form": form},
    )


@login_required
@require_POST
def announcement_toggle_view(request, school_id, announcement_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership):
        return HttpResponseForbidden("You do not have permission to manage school announcements.")
    announcement = get_object_or_404(Announcement, pk=announcement_id, school=school)
    announcement.is_published = not announcement.is_published
    announcement.save(update_fields=("is_published", "updated_at"))
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="Announcement",
        object_id=announcement.pk,
        details=(
            f"{'Published' if announcement.is_published else 'Archived'} "
            f"school announcement at {school.code}: {announcement.title}"
        ),
    )
    messages.success(
        request,
        f"Announcement {'published' if announcement.is_published else 'archived'}.",
    )
    return redirect("communications:workspace", school_id=school.pk)


@login_required
def parent_announcements_view(request):
    if request.user.role != "parent":
        return HttpResponseForbidden("School announcements are available to guardian accounts only.")
    announcements = _visible_parent_announcements(request.user)[:100]
    return render(
        request,
        "communications/parent_announcements.html",
        {"announcements": announcements},
    )
