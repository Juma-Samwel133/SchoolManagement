from django import forms

from apps.accounts.models import User
from apps.organizations.models import SchoolMembership
from apps.school_structure.models import SchoolClass, Stream

from .models import AdmissionApplication, Guardian, Student, StudentGuardian


class StudentForm(forms.ModelForm):
    status_notes = forms.CharField(
        required=False,
        label="Status change notes",
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    current_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.none(),
        required=False,
        empty_label="Not assigned",
    )
    stream = forms.ModelChoiceField(
        queryset=Stream.objects.none(),
        required=False,
        empty_label="No stream",
    )

    class Meta:
        model = Student
        fields = (
            "user",
            "admission_number",
            "first_name",
            "last_name",
            "date_of_birth",
            "gender",
            "nationality",
            "profile_photo",
            "address",
            "admission_date",
            "previous_school",
            "medical_information",
            "status",
        )
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "admission_date": forms.DateInput(attrs={"type": "date"}),
            "profile_photo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "medical_information": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        student_accounts = User.objects.filter(
            school_memberships__school=school,
            school_memberships__role="student",
            school_memberships__is_active=True,
            student_profile__isnull=True,
        )
        if self.instance.pk and self.instance.user_id:
            student_accounts = student_accounts | User.objects.filter(pk=self.instance.user_id)
        self.fields["user"].queryset = student_accounts.distinct().order_by("last_name", "first_name", "username")
        self.fields["user"].required = False
        self.fields["user"].empty_label = "No student account linked"
        self.fields["current_class"].queryset = SchoolClass.objects.filter(
            school=school,
            is_active=True,
        ).order_by("name")
        stream_queryset = Stream.objects.filter(school_class__school=school)
        current_enrollment = self.instance.current_enrollment if self.instance.pk else None
        self.current_enrollment = current_enrollment
        class_id = self.data.get("current_class") or getattr(current_enrollment, "school_class_id", None)
        if not self.is_bound and current_enrollment:
            self.initial["current_class"] = current_enrollment.school_class_id
            self.initial["stream"] = current_enrollment.stream_id
        if class_id:
            stream_queryset = stream_queryset.filter(school_class_id=class_id)
        self.fields["stream"].queryset = stream_queryset.order_by("name")

    def clean_admission_number(self):
        number = self.cleaned_data["admission_number"].strip().upper()
        existing = Student.objects.filter(school=self.school, admission_number__iexact=number)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("This admission number is already in use at this school.")
        return number

    def clean_profile_photo(self):
        photo = self.cleaned_data.get("profile_photo")
        if photo and photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Student photographs must be 5 MB or smaller.")
        return photo

    def clean(self):
        cleaned_data = super().clean()
        school_class = cleaned_data.get("current_class")
        stream = cleaned_data.get("stream")
        if school_class and cleaned_data.get("status", "active") == "active":
            active_enrollments = school_class.enrollments.filter(status="active")
            if self.current_enrollment:
                active_enrollments = active_enrollments.exclude(pk=self.current_enrollment.pk)
            if active_enrollments.count() >= school_class.capacity:
                self.add_error("current_class", "This class is at capacity.")
        if stream and school_class and stream.school_class_id != school_class.pk:
            self.add_error("stream", "Choose a stream belonging to the selected class.")
        elif stream and not school_class:
            self.add_error("current_class", "Choose the stream's class as well.")
        student_user = cleaned_data.get("user")
        if student_user and not SchoolMembership.objects.filter(
            user=student_user,
            school=self.school,
            role="student",
            is_active=True,
        ).exists():
            self.add_error("user", "Choose an active student account at this school.")
        return cleaned_data

    def save(self, commit=True):
        student = super().save(commit=False)
        student.school = self.school
        if commit:
            student.save()
        return student


class GuardianForm(forms.ModelForm):
    class Meta:
        model = Guardian
        fields = (
            "first_name",
            "last_name",
            "phone",
            "email",
            "address",
            "occupation",
            "emergency_contact",
        )

    def save(self, commit=True):
        guardian = super().save(commit=False)
        guardian.school = self.school
        if commit:
            guardian.save()
        return guardian

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)


class StudentGuardianForm(forms.ModelForm):
    class Meta:
        model = StudentGuardian
        fields = ("guardian", "relationship", "is_primary", "can_receive_updates")

    def __init__(self, *args, student, **kwargs):
        self.student = student
        super().__init__(*args, **kwargs)
        self.fields["guardian"].queryset = Guardian.objects.filter(school=student.school).order_by(
            "last_name",
            "first_name",
        )

    def clean_guardian(self):
        guardian = self.cleaned_data["guardian"]
        if self.student.guardian_links.filter(guardian=guardian).exists():
            raise forms.ValidationError("This guardian is already linked to the student.")
        return guardian

    def save(self, commit=True):
        link = super().save(commit=False)
        link.student = self.student
        if commit:
            link.full_clean()
            link.save()
        return link


class AdmissionApplicationForm(forms.ModelForm):
    class Meta:
        model = AdmissionApplication
        fields = (
            "desired_class",
            "first_name",
            "last_name",
            "date_of_birth",
            "gender",
            "nationality",
            "address",
            "previous_school",
            "guardian_first_name",
            "guardian_last_name",
            "guardian_relationship",
            "guardian_phone",
            "guardian_email",
            "applicant_notes",
        )
        widgets = {
            "desired_class": forms.Select(attrs={"class": "form-select"}),
            "date_of_birth": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "address": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "applicant_notes": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        self.fields["desired_class"].queryset = SchoolClass.objects.filter(
            school=school,
            is_active=True,
        ).order_by("name")

    def save(self, commit=True):
        application = super().save(commit=False)
        application.school = self.school
        if commit:
            application.full_clean()
            application.save()
        return application


class AdmissionDecisionForm(forms.Form):
    decision = forms.ChoiceField(
        choices=[
            ("under_review", "Mark under review"),
            ("accepted", "Accept and enroll"),
            ("rejected", "Reject"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    decision_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
    )
    admission_number = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    school_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    stream = forms.ModelChoiceField(
        queryset=Stream.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    admission_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        self.fields["school_class"].queryset = SchoolClass.objects.filter(
            school=school,
            is_active=True,
        ).order_by("name")
        class_id = self.data.get("school_class")
        if class_id:
            self.fields["stream"].queryset = Stream.objects.filter(
                school_class_id=class_id,
                school_class__school=school,
            ).order_by("name")
        else:
            self.fields["stream"].queryset = Stream.objects.none()

    def clean_admission_number(self):
        number = self.cleaned_data.get("admission_number", "").strip().upper()
        if number and Student.objects.filter(school=self.school, admission_number__iexact=number).exists():
            raise forms.ValidationError("This admission number is already in use at this school.")
        return number

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("decision") == "accepted":
            for field in ("admission_number", "school_class", "admission_date"):
                if not cleaned_data.get(field):
                    self.add_error(field, "This field is required to accept and enroll the applicant.")
        school_class = cleaned_data.get("school_class")
        stream = cleaned_data.get("stream")
        if cleaned_data.get("decision") == "accepted" and school_class:
            if school_class.enrollments.filter(status="active").count() >= school_class.capacity:
                self.add_error("school_class", "This class is at capacity.")
        if stream and school_class and stream.school_class_id != school_class.pk:
            self.add_error("stream", "Choose a stream belonging to the selected class.")
        return cleaned_data
