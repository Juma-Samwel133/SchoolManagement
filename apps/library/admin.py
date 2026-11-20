from django.contrib import admin

from .models import Book, BookLoan


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "school", "isbn", "total_copies", "is_active")
    list_filter = ("school", "is_active", "category")
    search_fields = ("title", "author", "isbn")


@admin.register(BookLoan)
class BookLoanAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "issued_on", "due_date", "returned_on", "issued_by")
    list_filter = ("book__school", "issued_on", "due_date", "returned_on")
    search_fields = ("book__title", "student__admission_number", "student__first_name", "student__last_name")
