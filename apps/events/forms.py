from django import forms

from .models import SchoolEvent


class SchoolEventForm(forms.ModelForm):
    class Meta:
        model = SchoolEvent
        fields = ("title", "description", "event_date", "starts_at", "ends_at", "location")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": "180"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": "4"}),
            "event_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "starts_at": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "ends_at": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "location": forms.TextInput(attrs={"class": "form-control"}),
        }

    def save(self, *, school, created_by):
        event = super().save(commit=False)
        event.school = school
        event.created_by = created_by
        event.is_published = True
        event.full_clean()
        event.save()
        return event
