from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.school_structure.models import ClassSubject

from .models import (
    Assignment,
    AssignmentSubmission,
    Course,
    Lesson,
    OnlineExam,
    OnlineExamQuestion,
)


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ("class_subject", "title", "description", "is_published")
        widgets = {
            "class_subject": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
        }

    def __init__(self, *args, school, teacher=None, **kwargs):
        self.school = school
        self.teacher = teacher
        super().__init__(*args, **kwargs)
        assignments = ClassSubject.objects.filter(
            school_class__school=school,
            school_class__is_active=True,
            subject__is_active=True,
        ).select_related("school_class", "subject", "teacher__user")
        if teacher:
            assignments = assignments.filter(
                Q(teacher=teacher) | Q(school_class__class_teacher=teacher)
            )
        assignments = assignments.filter(learning_course__isnull=True)
        if self.instance.pk:
            assignments = assignments | ClassSubject.objects.filter(
                pk=self.instance.class_subject_id,
                school_class__school=school,
            )
        self.fields["class_subject"].queryset = assignments.order_by(
            "school_class__name",
            "subject__name",
        )

    def clean_class_subject(self):
        class_subject = self.cleaned_data["class_subject"]
        existing = Course.objects.filter(class_subject=class_subject)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("A learning course already exists for this class and subject.")
        return class_subject


class LessonForm(forms.ModelForm):
    class Meta:
        model = Lesson
        fields = ("title", "content", "position", "resource_file", "is_published")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "content": forms.Textarea(attrs={"rows": 8, "class": "form-control"}),
            "position": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "resource_file": forms.ClearableFileInput(attrs={"accept": ".pdf"}),
        }

    def __init__(self, *args, course, **kwargs):
        self.course = course
        super().__init__(*args, **kwargs)
        self.fields["resource_file"].help_text = "Optional PDF file, up to 10 MB."
        if not self.instance.pk:
            self.fields["position"].initial = course.lessons.count() + 1

    def clean_position(self):
        position = self.cleaned_data["position"]
        existing = Lesson.objects.filter(course=self.course, position=position)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("Another lesson already uses this position.")
        return position


class AssignmentForm(forms.ModelForm):
    class Meta:
        model = Assignment
        fields = ("title", "instructions", "due_at", "maximum_score", "is_published")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "instructions": forms.Textarea(attrs={"rows": 5, "class": "form-control"}),
            "due_at": forms.DateTimeInput(
                attrs={"type": "datetime-local", "class": "form-control"},
                format="%Y-%m-%dT%H:%M",
            ),
            "maximum_score": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
        }

    def __init__(self, *args, course, **kwargs):
        self.course = course
        super().__init__(*args, **kwargs)
        self.fields["due_at"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S%z"]

    def clean_is_published(self):
        is_published = self.cleaned_data["is_published"]
        if is_published and not self.course.is_published:
            raise forms.ValidationError("Publish the course before publishing its assignments.")
        return is_published

    def clean_maximum_score(self):
        maximum_score = self.cleaned_data["maximum_score"]
        if self.instance.pk and self.instance.submissions.filter(score__gt=maximum_score).exists():
            raise forms.ValidationError(
                "The maximum score cannot be lower than a score already awarded."
            )
        return maximum_score


class OnlineExamForm(forms.ModelForm):
    class Meta:
        model = OnlineExam
        fields = ("title", "instructions", "opens_at", "closes_at", "is_published")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "instructions": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
            "opens_at": forms.DateTimeInput(attrs={"type": "datetime-local", "class": "form-control"}),
            "closes_at": forms.DateTimeInput(attrs={"type": "datetime-local", "class": "form-control"}),
        }

    def __init__(self, *args, course, **kwargs):
        self.course = course
        super().__init__(*args, **kwargs)
        self.fields["opens_at"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S%z"]
        self.fields["closes_at"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S%z"]

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("is_published") and not self.course.is_published:
            self.add_error("is_published", "Publish the course before publishing its exams.")
        if cleaned_data.get("is_published") and (
            not self.instance.pk or not self.instance.questions.exists()
        ):
            self.add_error("is_published", "Add at least one question before publishing this exam.")
        return cleaned_data


class OnlineExamQuestionForm(forms.ModelForm):
    class Meta:
        model = OnlineExamQuestion
        fields = (
            "prompt",
            "choice_a",
            "choice_b",
            "choice_c",
            "choice_d",
            "correct_choice",
            "points",
            "position",
        )
        widgets = {
            "prompt": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "choice_a": forms.TextInput(attrs={"class": "form-control"}),
            "choice_b": forms.TextInput(attrs={"class": "form-control"}),
            "choice_c": forms.TextInput(attrs={"class": "form-control"}),
            "choice_d": forms.TextInput(attrs={"class": "form-control"}),
            "correct_choice": forms.Select(attrs={"class": "form-select"}),
            "points": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
            "position": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
        }

    def __init__(self, *args, exam, **kwargs):
        self.exam = exam
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["position"].initial = exam.questions.count() + 1

    def clean_position(self):
        position = self.cleaned_data["position"]
        existing = OnlineExamQuestion.objects.filter(exam=self.exam, position=position)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise forms.ValidationError("Another question already uses this position.")
        return position


class AssignmentSubmissionForm(forms.ModelForm):
    class Meta:
        model = AssignmentSubmission
        fields = ("answer_text", "attachment")
        widgets = {
            "answer_text": forms.Textarea(attrs={"rows": 6, "class": "form-control"}),
            "attachment": forms.ClearableFileInput(attrs={"accept": ".pdf"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attachment"].help_text = "Optional PDF attachment, up to 10 MB."


class GradeSubmissionForm(forms.Form):
    score = forms.DecimalField(
        min_value=0,
        max_digits=7,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    feedback = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
    )

    def __init__(self, *args, submission, **kwargs):
        self.submission = submission
        super().__init__(*args, **kwargs)
        if not self.is_bound and submission.score is not None:
            self.initial.update(score=submission.score, feedback=submission.feedback)
        self.fields["score"].help_text = f"Maximum score: {submission.assignment.maximum_score}"

    def clean_score(self):
        score = self.cleaned_data["score"]
        if score > self.submission.assignment.maximum_score:
            raise ValidationError(
                f"The score cannot exceed {self.submission.assignment.maximum_score}."
            )
        return score


class OnlineExamAttemptForm(forms.Form):
    def __init__(self, *args, exam, **kwargs):
        self.exam = exam
        super().__init__(*args, **kwargs)
        for question in exam.questions.all():
            self.fields[f"question_{question.pk}"] = forms.ChoiceField(
                label=question.prompt,
                choices=[
                    ("a", question.choice_a),
                    ("b", question.choice_b),
                    ("c", question.choice_c),
                    ("d", question.choice_d),
                ],
                widget=forms.RadioSelect,
                required=True,
            )

    def answers_and_score(self):
        if not self.is_valid():
            raise ValueError("Validate the exam form before scoring answers.")

        answers = {}
        score = 0
        questions = {
            question.pk: question
            for question in OnlineExamQuestion.objects.filter(exam=self.exam)
        }
        for field_name, choice in self.cleaned_data.items():
            question_id = int(field_name.removeprefix("question_"))
            question = questions[question_id]
            answers[str(question_id)] = choice
            if choice == question.correct_choice:
                score += question.points
        return answers, score
