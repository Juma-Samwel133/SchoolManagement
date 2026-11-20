from django import forms

from apps.school_structure.models import ClassSubject, SchoolClass, Subject
from apps.students.models import Student

from .models import AcademicYear, Exam, GradeBand, Mark, ReportCardComment, Term


class AcademicYearForm(forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ("name", "start_date", "end_date")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        existing = AcademicYear.objects.filter(school=self.school, name__iexact=name)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("This academic year already exists at this school.")
        return name

    def save(self, commit=True):
        year = super().save(commit=False)
        year.school = self.school
        if commit:
            year.full_clean()
            year.save()
        return year


class TermForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ("academic_year", "name", "start_date", "end_date")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(school=school)


class GradeBandForm(forms.ModelForm):
    class Meta:
        model = GradeBand
        fields = ("label", "minimum_percentage")
        widgets = {
            "minimum_percentage": forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_label(self):
        label = self.cleaned_data["label"].strip()
        existing = GradeBand.objects.filter(school=self.school, label__iexact=label)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("This grade label is already configured for the school.")
        return label

    def clean(self):
        cleaned_data = super().clean()
        minimum = cleaned_data.get("minimum_percentage")
        existing_bands = GradeBand.objects.filter(school=self.school)
        if self.instance.pk:
            existing_bands = existing_bands.exclude(pk=self.instance.pk)
        if minimum is not None and minimum > 0 and not existing_bands.filter(minimum_percentage=0).exists():
            self.add_error("minimum_percentage", "Create a 0% baseline grade band before adding higher thresholds.")
        return cleaned_data

    def save(self, commit=True):
        grade_band = super().save(commit=False)
        grade_band.school = self.school
        if commit:
            grade_band.full_clean()
            grade_band.save()
        return grade_band


class ExamForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = ("term", "school_class", "subject", "name", "scheduled_date", "maximum_score")
        widgets = {"scheduled_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["term"].queryset = Term.objects.filter(academic_year__school=school).select_related(
            "academic_year"
        )
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_active=True)
        self.fields["subject"].queryset = Subject.objects.filter(school=school, is_active=True)

    def clean(self):
        cleaned_data = super().clean()
        school_class = cleaned_data.get("school_class")
        subject = cleaned_data.get("subject")
        if school_class and subject and not ClassSubject.objects.filter(
            school_class=school_class,
            subject=subject,
        ).exists():
            self.add_error("subject", "Assign this subject to the class before scheduling an exam.")
        return cleaned_data

    def save(self, commit=True):
        exam = super().save(commit=False)
        if commit:
            exam.full_clean()
            exam.save()
        return exam


class MarkForm(forms.ModelForm):
    class Meta:
        model = Mark
        fields = ("student", "score", "remarks")

    def __init__(self, *args, exam, **kwargs):
        super().__init__(*args, **kwargs)
        self.exam = exam
        self.instance.exam = exam
        enrolled_students = Student.objects.filter(
            school=exam.school_class.school,
            enrollments__school_class=exam.school_class,
            enrollments__start_date__lte=exam.scheduled_date,
        ).filter(
            enrollments__end_date__gte=exam.scheduled_date
        ) | Student.objects.filter(
            school=exam.school_class.school,
            enrollments__school_class=exam.school_class,
            enrollments__end_date__isnull=True,
            enrollments__start_date__lte=exam.scheduled_date,
        )
        self.fields["student"].queryset = enrolled_students.distinct().order_by("last_name", "first_name")

    def save(self, commit=True):
        mark = super().save(commit=False)
        mark.exam = self.exam
        if commit:
            mark.full_clean()
            mark.save()
        return mark


class MarkReviewForm(forms.Form):
    decision = forms.ChoiceField(
        choices=[
            ("approved", "Approve marks"),
            ("revision", "Return for corrections"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    notes = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("decision") == "revision" and not cleaned_data.get("notes", "").strip():
            self.add_error("notes", "Provide a reason when returning marks for corrections.")
        return cleaned_data


class AnalyticsFilterForm(forms.Form):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.none(),
        required=False,
        empty_label="All academic years",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    school_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.none(),
        required=False,
        empty_label="All classes",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        required=False,
        empty_label="All subjects",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    student = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Name or admission number"}
        ),
    )

    def __init__(self, *args, school, exams, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(
            school=school,
            pk__in=exams.values("term__academic_year_id"),
        ).order_by("-start_date", "name")
        self.fields["school_class"].queryset = SchoolClass.objects.filter(
            school=school,
            pk__in=exams.values("school_class_id"),
        ).order_by("name")
        self.fields["subject"].queryset = Subject.objects.filter(
            school=school,
            pk__in=exams.values("subject_id"),
        ).order_by("name")


class ReportCardCommentForm(forms.ModelForm):
    class Meta:
        model = ReportCardComment
        fields = ("comment",)
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "maxlength": "1500",
                    "placeholder": "Add the learner's term comment.",
                }
            ),
        }
