from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.students.models import Student

from .models import Book, BookLoan


class LibraryWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="school-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        self.librarian = User.objects.create_user(
            username="school-librarian",
            email="librarian@example.test",
            password="StrongPass!452",
            role="librarian",
        )
        self.teacher = User.objects.create_user(
            username="school-teacher",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
        SchoolMembership.objects.create(user=self.librarian, school=self.school, role="librarian")
        SchoolMembership.objects.create(user=self.teacher, school=self.school, role="teacher")
        self.student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1001",
            first_name="Nia",
            last_name="Otieno",
        )
        self.second_student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Eli",
            last_name="Otieno",
        )
        self.book = Book.objects.create(
            school=self.school,
            title="The River Between",
            author="Ngugi wa Thiong'o",
            isbn="978-1-234567-89-0",
            category="Fiction",
            total_copies=1,
        )

    def test_librarian_can_view_catalog_and_issue_and_return_book(self):
        self.client.force_login(self.librarian)
        workspace_url = reverse("library:workspace", args=[self.school.pk])
        due_date = timezone.localdate() + timedelta(days=14)

        workspace = self.client.get(workspace_url)
        issue_response = self.client.post(
            reverse("library:loan-create", args=[self.school.pk]),
            {
                "book": self.book.pk,
                "student": self.student.pk,
                "due_date": due_date.isoformat(),
            },
        )

        loan = BookLoan.objects.get(book=self.book, student=self.student)
        self.assertEqual(workspace.status_code, 200)
        self.assertContains(workspace, "The River Between")
        self.assertContains(workspace, "1 / 1")
        self.assertRedirects(issue_response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(loan.issued_by, self.librarian)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 0)

        return_response = self.client.post(
            reverse("library:loan-return", args=[self.school.pk, loan.pk])
        )

        loan.refresh_from_db()
        self.book.refresh_from_db()
        self.assertRedirects(return_response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(loan.returned_by, self.librarian)
        self.assertEqual(loan.returned_on, timezone.localdate())
        self.assertEqual(self.book.available_copies, 1)

    def test_manager_can_add_book_and_isbn_is_unique_per_school(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("library:book-create", args=[self.school.pk]),
            {
                "title": "New title",
                "author": "Local Author",
                "isbn": "978-1-234567-89-0",
                "category": "Reference",
                "total_copies": 3,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "isbn",
            "A book with this ISBN is already in this school's catalog.",
        )
        self.assertFalse(Book.objects.filter(school=self.school, title="New title").exists())

        response = self.client.post(
            reverse("library:book-create", args=[self.other_school.pk]),
            {
                "title": "New title",
                "author": "Local Author",
                "isbn": "978-1-234567-89-0",
                "category": "Reference",
                "total_copies": 3,
            },
        )
        self.assertEqual(response.status_code, 404)

    def test_cannot_issue_more_copies_than_inventory_or_duplicate_open_loan(self):
        self.client.force_login(self.admin)
        issue_url = reverse("library:loan-create", args=[self.school.pk])
        due_date = (timezone.localdate() + timedelta(days=7)).isoformat()
        payload = {"book": self.book.pk, "student": self.student.pk, "due_date": due_date}

        first_response = self.client.post(issue_url, payload)
        duplicate_response = self.client.post(issue_url, payload)
        unavailable_response = self.client.post(
            issue_url,
            {"book": self.book.pk, "student": self.second_student.pk, "due_date": due_date},
        )

        self.assertEqual(first_response.status_code, 302)
        self.assertEqual(duplicate_response.status_code, 302)
        self.assertEqual(unavailable_response.status_code, 302)
        self.assertEqual(BookLoan.objects.filter(book=self.book, returned_on__isnull=True).count(), 1)

    def test_archived_books_cannot_be_issued(self):
        self.book.is_active = False
        self.book.save()
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("library:loan-create", args=[self.school.pk]),
            {
                "book": self.book.pk,
                "student": self.student.pk,
                "due_date": (timezone.localdate() + timedelta(days=7)).isoformat(),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(BookLoan.objects.filter(book=self.book).exists())

    def test_teacher_cannot_manage_library_and_foreign_students_cannot_borrow(self):
        self.client.force_login(self.teacher)
        forbidden = self.client.get(reverse("library:workspace", args=[self.school.pk]))
        self.assertEqual(forbidden.status_code, 403)

        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-1001",
            first_name="Ari",
            last_name="Njeri",
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("library:loan-create", args=[self.school.pk]),
            {
                "book": self.book.pk,
                "student": other_student.pk,
                "due_date": (timezone.localdate() + timedelta(days=7)).isoformat(),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(BookLoan.objects.filter(book=self.book, student=other_student).exists())
        self.assertEqual(
            self.client.get(reverse("library:workspace", args=[self.other_school.pk])).status_code,
            404,
        )
