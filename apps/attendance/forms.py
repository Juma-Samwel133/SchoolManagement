from datetime import timedelta

from django import forms
from django.utils import timezone

from .models import AttendanceRecord


class AttendanceRegisterForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}))

    def __init__(self, *args, students, records=None, **kwargs):
        super().__init__(*args, **kwargs)
        records = records or {}
        for student in students:
            record = records.get(student.pk)
            self.fields[f"status_{student.pk}"] = forms.ChoiceField(
                label="Attendance",
                choices=[("", "Select status"), *AttendanceRecord.STATUS_CHOICES],
                required=True,
                initial=record.status if record else None,
                widget=forms.Select(attrs={"class": "form-select"}),
            )
            self.fields[f"remarks_{student.pk}"] = forms.CharField(
                label="Notes",
                required=False,
                max_length=255,
                initial=record.remarks if record else "",
                widget=forms.TextInput(attrs={"class": "form-control"}),
            )


class AttendanceReportForm(forms.Form):
    start_date = forms.DateField(
        label="From",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    end_date = forms.DateField(
        label="To",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )

    def __init__(self, *args, **kwargs):
        today = timezone.localdate()
        kwargs.setdefault(
            "initial",
            {"start_date": today - timedelta(days=6), "end_date": today},
        )
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return cleaned_data
