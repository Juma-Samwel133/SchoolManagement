from django.contrib import admin

from .models import FeeInvoice, FeeItem, FeePayment, InvoiceLine


@admin.register(FeeItem)
class FeeItemAdmin(admin.ModelAdmin):
    list_display = ("name", "term", "school_class", "amount")
    list_filter = ("term__academic_year__school", "term", "school_class")


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0


@admin.register(FeeInvoice)
class FeeInvoiceAdmin(admin.ModelAdmin):
    list_display = ("id", "student", "school_class", "term", "due_date", "created_at")
    list_filter = ("term__academic_year__school", "term", "school_class")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")
    inlines = [InvoiceLineInline]


@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "invoice", "amount", "channel", "received_by", "received_at")
    list_filter = ("invoice__term__academic_year__school", "channel", "received_at")
    search_fields = ("receipt_number", "reference", "invoice__student__admission_number")
