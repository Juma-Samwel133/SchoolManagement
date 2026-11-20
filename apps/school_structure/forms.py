from django import forms
from django.contrib.auth import password_validation

from apps.accounts.models import User

from .models import ClassSubject, SchoolClass, Stream, Subject, Teacher, TimetableSlot


class TeacherForm(forms.ModelForm):
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    phone = forms.CharField(max_length=20, required=False)
    password = forms.CharField(widget=forms.PasswordInput)

    class Meta:
        model = Teacher
        fields = (
            "employee_id",
            "profile_photo",
            "date_of_birth",
            "gender",
            "address",
            "qualifications",
            "registration_number",
            "employment_date",
            "department",
        )
        widgets = {
            "profile_photo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "employment_date": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 2}),
            "qualifications": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_employee_id(self):
        employee_id = self.cleaned_data["employee_id"].strip().upper()
        existing = Teacher.objects.filter(school=self.school, employee_id__iexact=employee_id)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("This employee ID is already in use at this school.")
        return employee_id

    def clean_profile_photo(self):
        photo = self.cleaned_data.get("profile_photo")
        if photo and photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Teacher photographs must be 5 MB or smaller.")
        return photo

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        if password:
            candidate = User(
                username=cleaned_data.get("username", ""),
                email=cleaned_data.get("email", ""),
                first_name=cleaned_data.get("first_name", ""),
                last_name=cleaned_data.get("last_name", ""),
            )
            try:
                password_validation.validate_password(password, candidate)
            except forms.ValidationError as error:
                self.add_error("password", error)
        return cleaned_data


class SchoolClassForm(forms.ModelForm):
    class Meta:
        model = SchoolClass
        fields = ("name", "capacity", "class_teacher", "is_active")

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        self.fields["class_teacher"].queryset = Teacher.objects.filter(
            school=school,
            is_active=True,
        ).select_related("user")

    def save(self, commit=True):
        school_class = super().save(commit=False)
        school_class.school = self.school
        if commit:
            school_class.full_clean()
            school_class.save()
        return school_class


class StreamForm(forms.ModelForm):
    class Meta:
        model = Stream
        fields = ("school_class", "name")

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_active=True)


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ("name", "code", "department", "is_active")

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        existing = Subject.objects.filter(school=self.school, code__iexact=code)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("This subject code is already in use at this school.")
        return code

    def save(self, commit=True):
        subject = super().save(commit=False)
        subject.school = self.school
        if commit:
            subject.save()
        return subject


class ClassSubjectForm(forms.ModelForm):
    class Meta:
        model = ClassSubject
        fields = ("school_class", "subject", "teacher")

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_active=True)
        self.fields["subject"].queryset = Subject.objects.filter(school=school, is_active=True)
        self.fields["teacher"].queryset = Teacher.objects.filter(school=school, is_active=True).select_related("user")

    def clean(self):
        cleaned_data = super().clean()
        school_class = cleaned_data.get("school_class")
        subject = cleaned_data.get("subject")
        teacher = cleaned_data.get("teacher")
        if school_class and subject and school_class.school_id != subject.school_id:
            self.add_error("subject", "Choose a subject from this school's list.")
        if school_class and teacher and school_class.school_id != teacher.school_id:
            self.add_error("teacher", "Choose a teacher from this school's staff.")
        return cleaned_data


class TimetableSlotForm(forms.ModelForm):
    class Meta:
        model = TimetableSlot
        fields = ("class_subject", "weekday", "starts_at", "ends_at", "room")
        widgets = {
            "class_subject": forms.Select(attrs={"class": "form-select"}),
            "weekday": forms.Select(attrs={"class": "form-select"}),
            "starts_at": forms.TimeInput(attrs={"type": "time", "class": "form-control"}),
            "ends_at": forms.TimeInput(attrs={"type": "time", "class": "form-control"}),
            "room": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        assignments = ClassSubject.objects.filter(
            school_class__school=school,
            school_class__is_active=True,
            school_class__isnull=False,
            subject__is_active=True,
            teacher__is_active=True,
        ).select_related(
            "school_class",
            "subject",
            "teacher__user",
        ).order_by("school_class__name", "subject__name")
        self.fields["class_subject"].queryset = assignments

    def clean(self):
        cleaned_data = super().clean()
        assignment = cleaned_data.get("class_subject")
        if assignment and assignment.school_class.school_id != self.school.pk:
            self.add_error("class_subject", "Choose a class subject belonging to this school.")
        return cleaned_data

    def save(self, commit=True):
        slot = super().save(commit=False)
        if commit:
            slot.full_clean()
            slot.save()
        return slot
