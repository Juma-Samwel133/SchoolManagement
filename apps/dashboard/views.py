from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.organizations.models import School


@login_required
def index_view(request):
    if request.user.role == "parent":
        return redirect("students:guardian-portal")
    if request.user.role == "super_admin":
        schools = School.objects.all().order_by("name")
    else:
        schools = School.objects.filter(
            members__user=request.user,
            members__is_active=True,
        ).distinct().order_by("name")

    if not schools.exists():
        return render(request, "dashboard/no_school.html")

    school_id = request.GET.get("school_id")
    if school_id:
        from django.shortcuts import get_object_or_404

        school = get_object_or_404(schools, pk=school_id)
        return redirect(f"/schools/dashboard/?school_id={school.pk}")
    return redirect("organizations:dashboard")
