from django import forms

from apps.students.models import Student

from .models import Book, BookLoan


class BookForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = ("title", "author", "isbn", "category", "total_copies")
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "author": forms.TextInput(attrs={"class": "form-control"}),
            "isbn": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.TextInput(attrs={"class": "form-control"}),
            "total_copies": forms.NumberInput(attrs={"class": "form-control", "min": "1", "step": "1"}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school

    def clean_isbn(self):
        isbn = self.cleaned_data["isbn"].strip()
        if isbn and Book.objects.filter(school=self.school, isbn__iexact=isbn).exclude(
            pk=self.instance.pk
        ).exists():
            raise forms.ValidationError("A book with this ISBN is already in this school's catalog.")
        return isbn

    def save(self, commit=True):
        book = super().save(commit=False)
        book.school = self.school
        if commit:
            book.full_clean()
            book.save()
        return book


class BookLoanForm(forms.ModelForm):
    class Meta:
        model = BookLoan
        fields = ("book", "student", "due_date")
        widgets = {
            "book": forms.Select(attrs={"class": "form-select"}),
            "student": forms.Select(attrs={"class": "form-select"}),
            "due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["book"].queryset = Book.objects.filter(
            school=school,
            is_active=True,
        ).order_by("title")
        self.fields["student"].queryset = Student.objects.filter(
            school=school,
            status="active",
        ).order_by("last_name", "first_name")

    def clean(self):
        cleaned_data = super().clean()
        book = cleaned_data.get("book")
        student = cleaned_data.get("student")
        if book and book.available_copies < 1:
            self.add_error("book", "No copies of this book are currently available.")
        if book and student and BookLoan.objects.filter(
            book=book,
            student=student,
            returned_on__isnull=True,
        ).exists():
            self.add_error("student", "This student already has an unreturned copy of this book.")
        return cleaned_data

    def save(self, *, issued_by):
        loan = super().save(commit=False)
        loan.issued_by = issued_by
        loan.full_clean()
        loan.save()
        return loan
