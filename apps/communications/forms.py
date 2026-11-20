from django import forms

from .models import Announcement


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ("title", "message")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": "180"}),
            "message": forms.Textarea(attrs={"class": "form-control", "rows": "6"}),
        }

    def save(self, *, school, created_by):
        announcement = super().save(commit=False)
        announcement.school = school
        announcement.created_by = created_by
        announcement.is_published = True
        announcement.full_clean()
        announcement.save()
        return announcement
