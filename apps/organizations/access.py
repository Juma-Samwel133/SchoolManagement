from django.shortcuts import get_object_or_404

from .models import School, SchoolMembership


def get_school_access(user, school_id):
    if user.role == "super_admin":
        return get_object_or_404(School, pk=school_id), None

    membership = get_object_or_404(
        SchoolMembership.objects.select_related("school"),
        school_id=school_id,
        user=user,
        is_active=True,
    )
    return membership.school, membership


def can_manage_school(user, membership):
    return user.role == "super_admin" or (
        membership is not None and membership.role in SchoolMembership.MANAGER_ROLES
    )
