from django import forms
from django.contrib.auth import password_validation

from apps.accounts.models import User

from .models import School


class SchoolRegistrationForm(forms.ModelForm):
    admin_username = forms.CharField(max_length=150)
    admin_email = forms.EmailField()
    admin_first_name = forms.CharField(max_length=150)
    admin_last_name = forms.CharField(max_length=150)
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    class Meta:
        model = School
        fields = (
            "name",
            "code",
            "registration_number",
            "school_type",
            "is_private",
            "curriculum",
            "county",
            "sub_county",
            "region",
            "address",
            "phone",
            "email",
            "website",
            "logo",
        )
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if School.objects.filter(code__iexact=code).exists():
            raise forms.ValidationError("A school with this code already exists.")
        return code

    def clean_admin_username(self):
        username = self.cleaned_data["admin_username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_admin_email(self):
        email = self.cleaned_data["admin_email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and logo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("School logos must be 5 MB or smaller.")
        return logo

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The passwords do not match.")
        elif password1:
            candidate = User(
                username=cleaned_data.get("admin_username", ""),
                email=cleaned_data.get("admin_email", ""),
                first_name=cleaned_data.get("admin_first_name", ""),
                last_name=cleaned_data.get("admin_last_name", ""),
            )
            try:
                password_validation.validate_password(password1, candidate)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data


class SchoolProfileForm(forms.ModelForm):
    class Meta:
        model = School
        fields = (
            "name",
            "registration_number",
            "school_type",
            "is_private",
            "curriculum",
            "county",
            "sub_county",
            "region",
            "address",
            "phone",
            "email",
            "website",
            "logo",
        )
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and logo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("School logos must be 5 MB or smaller.")
        return logo
