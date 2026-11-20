from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.accounts.models import User
from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.organizations.models import SchoolMembership

from .forms import ClassSubjectForm, SchoolClassForm, StreamForm, SubjectForm, TeacherForm, TimetableSlotForm
from .models import SchoolClass, Subject, Teacher, TimetableSlot


def _manager_or_forbidden(user, membership):
    return None if can_manage_school(user, membership) else HttpResponseForbidden(
        "You do not have permission to manage this school's academic structure."
    )


@login_required
def teacher_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if can_manage_school(request.user, membership):
        teachers = Teacher.objects.filter(school=school)
    elif membership and membership.role == "teacher":
        teachers = Teacher.objects.filter(school=school, user=request.user, is_active=True)
    else:
        return HttpResponseForbidden("You do not have access to this school's staff records.")
    teachers = teachers.select_related("user").order_by("user__last_name", "user__first_name")
    return render(
        request,
        "school_structure/teacher_list.html",
        {
            "school": school,
            "teachers": teachers,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def teacher_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = TeacherForm(request.POST or None, request.FILES or None, school=school)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = User.objects.create_user(
                username=form.cleaned_data["username"],
                email=form.cleaned_data["email"],
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
                password=form.cleaned_data["password"],
                phone=form.cleaned_data["phone"],
                role="teacher",
            )
            teacher = form.save(commit=False)
            teacher.user = user
            teacher.school = school
            teacher.full_clean()
            teacher.save()
            SchoolMembership.objects.create(user=user, school=school, role="teacher")
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Teacher",
            object_id=teacher.pk,
            details=f"Registered teacher {teacher.employee_id} at {school.code}",
        )
        messages.success(request, f"{user.get_full_name()} has been added to staff.")
        return redirect("school_structure:teachers", school_id=school.pk)
    return render(
        request,
        "school_structure/teacher_form.html",
        {"school": school, "form": form},
    )


@login_required
def class_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership) and not (
        membership and membership.role == "teacher"
    ):
        return HttpResponseForbidden("You do not have access to this school's classes.")
    classes = SchoolClass.objects.filter(school=school).select_related(
        "class_teacher__user",
    ).prefetch_related("streams").annotate(
        active_enrollment_count=Count(
            "enrollments",
            filter=Q(enrollments__status="active"),
            distinct=True,
        )
    )
    if membership and membership.role == "teacher" and not can_manage_school(request.user, membership):
        teacher = Teacher.objects.filter(school=school, user=request.user, is_active=True).first()
        if not teacher:
            classes = classes.none()
        else:
            classes = classes.filter(
                Q(class_teacher=teacher) | Q(class_subjects__teacher=teacher),
            ).distinct()
    return render(
        request,
        "school_structure/class_list.html",
        {
            "school": school,
            "classes": classes,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def class_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = SchoolClassForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        school_class = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="SchoolClass",
            object_id=school_class.pk,
            details=f"Created class {school_class.name} at {school.code}",
        )
        messages.success(request, f"Class {school_class.name} has been created.")
        return redirect("school_structure:classes", school_id=school.pk)
    return render(
        request,
        "school_structure/generic_form.html",
        {"school": school, "form": form, "heading": "Create class"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def stream_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = StreamForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        stream = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Stream",
            object_id=stream.pk,
            details=f"Created stream {stream} at {school.code}",
        )
        messages.success(request, f"Stream {stream.name} has been created.")
        return redirect("school_structure:classes", school_id=school.pk)
    return render(
        request,
        "school_structure/generic_form.html",
        {"school": school, "form": form, "heading": "Create stream"},
    )


@login_required
def subject_list_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if can_manage_school(request.user, membership):
        subjects = Subject.objects.filter(school=school)
    elif membership and membership.role == "teacher":
        teacher = Teacher.objects.filter(school=school, user=request.user, is_active=True).first()
        subjects = Subject.objects.filter(
            school=school,
            class_assignments__teacher=teacher,
        ).distinct() if teacher else Subject.objects.none()
    else:
        return HttpResponseForbidden("You do not have access to this school's subjects.")
    subjects = subjects.prefetch_related("class_assignments__school_class", "class_assignments__teacher__user")
    return render(
        request,
        "school_structure/subject_list.html",
        {
            "school": school,
            "subjects": subjects,
            "can_manage": can_manage_school(request.user, membership),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def subject_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = SubjectForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        subject = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="Subject",
            object_id=subject.pk,
            details=f"Created subject {subject.code} at {school.code}",
        )
        messages.success(request, f"Subject {subject.name} has been created.")
        return redirect("school_structure:subjects", school_id=school.pk)
    return render(
        request,
        "school_structure/generic_form.html",
        {"school": school, "form": form, "heading": "Create subject"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def class_subject_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = ClassSubjectForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        assignment = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="ClassSubject",
            object_id=assignment.pk,
            details=f"Assigned {assignment.subject.code} to {assignment.school_class.name}",
        )
        messages.success(request, "Subject and teacher assigned to the class.")
        return redirect("school_structure:subjects", school_id=school.pk)
    return render(
        request,
        "school_structure/generic_form.html",
        {"school": school, "form": form, "heading": "Assign subject to class"},
    )


@login_required
def timetable_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    if not can_manage_school(request.user, membership) and not (
        membership and membership.role == "teacher"
    ):
        return HttpResponseForbidden("You do not have access to this school's timetable.")
    slots = TimetableSlot.objects.filter(
        class_subject__school_class__school=school,
    ).select_related(
        "class_subject__school_class",
        "class_subject__subject",
        "class_subject__teacher__user",
    )
    if not can_manage_school(request.user, membership):
        slots = slots.filter(
            class_subject__teacher__user=request.user,
            class_subject__teacher__is_active=True,
        )
    return render(
        request,
        "school_structure/timetable.html",
        {
            "school": school,
            "slots": slots,
            "can_manage": can_manage_school(request.user, membership),
            "weekdays": TimetableSlot.WEEKDAY_CHOICES,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def timetable_slot_create_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    form = TimetableSlotForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        slot = form.save()
        record_audit_event(
            actor=request.user,
            action="create",
            request=request,
            model_name="TimetableSlot",
            object_id=slot.pk,
            details=f"Scheduled {slot.class_subject.subject.code} for {slot.class_subject.school_class.name} on {slot.get_weekday_display()}",
        )
        messages.success(request, "Timetable lesson has been created.")
        return redirect("school_structure:timetable", school_id=school.pk)
    return render(
        request,
        "school_structure/timetable_slot_form.html",
        {"school": school, "form": form, "heading": "Add timetable lesson"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def timetable_slot_update_view(request, school_id, slot_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    slot = get_object_or_404(
        TimetableSlot.objects.select_related("class_subject__school_class"),
        pk=slot_id,
        class_subject__school_class__school=school,
    )
    form = TimetableSlotForm(request.POST or None, instance=slot, school=school)
    if request.method == "POST" and form.is_valid():
        slot = form.save()
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="TimetableSlot",
            object_id=slot.pk,
            details=f"Updated timetable lesson {slot.class_subject.subject.code} for {slot.class_subject.school_class.name}",
        )
        messages.success(request, "Timetable lesson has been updated.")
        return redirect("school_structure:timetable", school_id=school.pk)
    return render(
        request,
        "school_structure/timetable_slot_form.html",
        {"school": school, "form": form, "heading": "Edit timetable lesson", "slot": slot},
    )


@login_required
@require_http_methods(["POST"])
def timetable_slot_delete_view(request, school_id, slot_id):
    school, membership = get_school_access(request.user, school_id)
    forbidden = _manager_or_forbidden(request.user, membership)
    if forbidden:
        return forbidden
    slot = get_object_or_404(
        TimetableSlot.objects.select_related("class_subject__school_class", "class_subject__subject"),
        pk=slot_id,
        class_subject__school_class__school=school,
    )
    description = str(slot)
    slot_id = slot.pk
    slot.delete()
    record_audit_event(
        actor=request.user,
        action="delete",
        request=request,
        model_name="TimetableSlot",
        object_id=slot_id,
        details=f"Removed timetable lesson {description}",
    )
    messages.success(request, "Timetable lesson has been removed.")
    return redirect("school_structure:timetable", school_id=school.pk)
