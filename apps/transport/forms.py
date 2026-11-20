from django import forms

from apps.students.models import Student

from .models import TransportAssignment, TransportRoute


class TransportRouteForm(forms.ModelForm):
    class Meta:
        model = TransportRoute
        fields = ("name", "vehicle_registration", "driver_name", "driver_phone", "capacity")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "vehicle_registration": forms.TextInput(attrs={"class": "form-control"}),
            "driver_name": forms.TextInput(attrs={"class": "form-control"}),
            "driver_phone": forms.TextInput(attrs={"class": "form-control"}),
            "capacity": forms.NumberInput(attrs={"class": "form-control", "min": "1", "step": "1"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if TransportRoute.objects.filter(school=self.school, name__iexact=name).exists():
            raise forms.ValidationError("A route with this name already exists at this school.")
        return name

    def save(self):
        route = super().save(commit=False)
        route.school = self.school
        route.full_clean()
        route.save()
        return route


class TransportAssignmentForm(forms.ModelForm):
    class Meta:
        model = TransportAssignment
        fields = ("route", "student", "pickup_point", "dropoff_point", "start_date")
        widgets = {
            "route": forms.Select(attrs={"class": "form-select"}),
            "student": forms.Select(attrs={"class": "form-select"}),
            "pickup_point": forms.TextInput(attrs={"class": "form-control"}),
            "dropoff_point": forms.TextInput(attrs={"class": "form-control"}),
            "start_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["route"].queryset = TransportRoute.objects.filter(
            school=school,
            is_active=True,
        ).order_by("name")
        assigned_student_ids = TransportAssignment.objects.filter(
            route__school=school,
            end_date__isnull=True,
        ).values("student_id")
        self.fields["student"].queryset = Student.objects.filter(
            school=school,
            status="active",
        ).exclude(pk__in=assigned_student_ids).order_by("last_name", "first_name")

    def clean(self):
        cleaned_data = super().clean()
        route = cleaned_data.get("route")
        if route and route.assignments.filter(end_date__isnull=True).count() >= route.capacity:
            self.add_error("route", "This route is at capacity.")
        return cleaned_data

    def save(self, *, assigned_by):
        assignment = super().save(commit=False)
        assignment.assigned_by = assigned_by
        assignment.full_clean()
        assignment.save()
        return assignment
