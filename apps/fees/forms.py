from django import forms

from django import forms

from apps.academics.models import Term
from apps.school_structure.models import SchoolClass

from .models import FeeItem, FeePayment


class FeeItemForm(forms.ModelForm):
    class Meta:
        model = FeeItem
        fields = ("term", "school_class", "name", "amount")
        widgets = {
            "term": forms.Select(attrs={"class": "form-select"}),
            "school_class": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "amount": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["term"].queryset = Term.objects.filter(academic_year__school=school)
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_active=True)

    def clean(self):
        cleaned_data = super().clean()
        term = cleaned_data.get("term")
        school_class = cleaned_data.get("school_class")
        if term and school_class and term.academic_year.school_id != self.school.pk:
            self.add_error("term", "Choose a term belonging to this school.")
        if term and school_class and school_class.school_id != self.school.pk:
            self.add_error("school_class", "Choose a class belonging to this school.")
        return cleaned_data

    def save(self, commit=True):
        fee_item = super().save(commit=False)
        if commit:
            fee_item.full_clean()
            fee_item.save()
        return fee_item


class InvoiceGenerationForm(forms.Form):
    term = forms.ModelChoiceField(queryset=Term.objects.none(), widget=forms.Select(attrs={"class": "form-select"}))
    school_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["term"].queryset = Term.objects.filter(
            academic_year__school=school,
        ).select_related("academic_year")
        self.fields["school_class"].queryset = SchoolClass.objects.filter(school=school, is_active=True)


class FeePaymentForm(forms.ModelForm):
    class Meta:
        model = FeePayment
        fields = ("amount", "channel", "reference")
        widgets = {
            "amount": forms.NumberInput(
                attrs={"class": "form-control", "min": "0.01", "step": "0.01"}
            ),
            "channel": forms.Select(attrs={"class": "form-select"}),
            "reference": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, invoice, **kwargs):
        self.invoice = invoice
        super().__init__(*args, **kwargs)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= 0:
            raise forms.ValidationError("The payment must be greater than zero.")
        if amount > self.invoice.balance:
            raise forms.ValidationError("The payment cannot exceed the invoice balance.")
        return amount

    def save(self, commit=True):
        payment = super().save(commit=False)
        payment.invoice = self.invoice
        if commit:
            payment.full_clean()
            payment.save()
        return payment


class FeeReportFilterForm(forms.Form):
    term = forms.ModelChoiceField(
        queryset=Term.objects.none(),
        required=False,
        empty_label="All terms",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    school_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.none(),
        required=False,
        empty_label="All classes",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    start_date = forms.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    end_date = forms.DateField(
        required=False,
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    channel = forms.ChoiceField(
        required=False,
        choices=[("", "All payment channels"), *FeePayment.CHANNEL_CHOICES],
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["term"].queryset = Term.objects.filter(
            academic_year__school=school,
        ).select_related("academic_year")
        self.fields["school_class"].queryset = SchoolClass.objects.filter(
            school=school,
        ).order_by("name")

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return cleaned_data
