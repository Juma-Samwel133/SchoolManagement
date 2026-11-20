from django.urls import path

from . import views

app_name = "library"

urlpatterns = [
    path("schools/<int:school_id>/library/", views.library_workspace_view, name="workspace"),
    path("schools/<int:school_id>/library/books/new/", views.book_create_view, name="book-create"),
    path("schools/<int:school_id>/library/loans/new/", views.book_loan_create_view, name="loan-create"),
    path(
        "schools/<int:school_id>/library/loans/<int:loan_id>/return/",
        views.book_loan_return_view,
        name="loan-return",
    ),
]
