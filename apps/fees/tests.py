import csv
import io
from datetime import datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.academics.models import AcademicYear, Term
from apps.organizations.models import School, SchoolMembership
from apps.school_structure.models import SchoolClass
from apps.students.models import Enrollment, Guardian, Student, StudentGuardian

from .models import FeeInvoice, FeeItem, FeePayment, InvoiceLine


class FeeWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="school-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
        self.year = AcademicYear.objects.create(
            school=self.school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        self.term = Term.objects.create(
            academic_year=self.year,
            name="Term 1",
            start_date="2026-01-05",
            end_date="2026-04-10",
        )
        self.school_class = SchoolClass.objects.create(school=self.school, name="Grade 4")
        self.student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1001",
            first_name="Nia",
            last_name="Otieno",
        )
        Enrollment.objects.create(
            student=self.student,
            school_class=self.school_class,
            start_date="2026-01-05",
        )
        self.fee_item = FeeItem.objects.create(
            term=self.term,
            school_class=self.school_class,
            name="Tuition",
            amount="12000.00",
        )
        self.client.force_login(self.admin)

    def test_manager_creates_school_fee_schedule_item(self):
        response = self.client.post(
            reverse("fees:item-create", args=[self.school.pk]),
            {
                "term": self.term.pk,
                "school_class": self.school_class.pk,
                "name": "Library",
                "amount": "500",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            FeeItem.objects.filter(
                term=self.term,
                school_class=self.school_class,
                name="Library",
                amount="500.00",
            ).exists()
        )

    def test_fee_workspace_shows_school_scoped_collection_and_overdue_totals(self):
        invoice = FeeInvoice.objects.create(
            term=self.term,
            school_class=self.school_class,
            student=self.student,
            due_date=timezone.localdate() - timedelta(days=1),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=invoice, description="Tuition", amount="12000.00")
        FeePayment.objects.create(
            invoice=invoice,
            amount="2500.00",
            channel="cash",
            received_by=self.admin,
        )
        other_year = AcademicYear.objects.create(
            school=self.other_school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        other_term = Term.objects.create(
            academic_year=other_year,
            name="Term 1",
            start_date="2026-01-05",
            end_date="2026-04-10",
        )
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        Enrollment.objects.create(student=other_student, school_class=other_class, start_date="2026-01-05")
        other_invoice = FeeInvoice.objects.create(
            term=other_term,
            school_class=other_class,
            student=other_student,
            due_date=timezone.localdate() - timedelta(days=1),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=other_invoice, description="Tuition", amount="99999.00")

        response = self.client.get(reverse("fees:workspace", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["collection_summary"],
            {
                "billed": 12000,
                "collected": 2500,
                "outstanding": 9500,
                "overdue_balance": 9500,
                "overdue_count": 1,
            },
        )
        self.assertContains(response, "Overdue fee balances")
        self.assertContains(response, "KES 9500.00")
        self.assertEqual(list(response.context["overdue_invoices"]), [invoice])

    def test_manager_can_export_school_invoices_as_filtered_csv(self):
        self.student.first_name = "=SUM(1,1)"
        self.student.save(update_fields=["first_name"])
        invoice = FeeInvoice.objects.create(
            term=self.term,
            school_class=self.school_class,
            student=self.student,
            due_date=timezone.localdate(),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=invoice, description="Tuition", amount="12000.00")
        FeePayment.objects.create(
            invoice=invoice,
            amount="2500.00",
            channel="cash",
            received_by=self.admin,
        )
        other_year = AcademicYear.objects.create(
            school=self.other_school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        other_term = Term.objects.create(
            academic_year=other_year,
            name="Term 1",
            start_date="2026-01-05",
            end_date="2026-04-10",
        )
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        Enrollment.objects.create(student=other_student, school_class=other_class, start_date="2026-01-05")
        other_invoice = FeeInvoice.objects.create(
            term=other_term,
            school_class=other_class,
            student=other_student,
            due_date=timezone.localdate(),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=other_invoice, description="Tuition", amount="99999.00")

        response = self.client.get(
            reverse("fees:invoice-export", args=[self.school.pk]),
            {"term": self.term.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8"))))
        self.assertEqual(rows[0][0], "Student")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "'=SUM(1,1) Otieno")
        self.assertEqual(rows[1][6:10], ["12000.00", "2500.00", "9500.00", "Partial"])

        invalid_term_response = self.client.get(
            reverse("fees:invoice-export", args=[self.school.pk]),
            {"term": "not-a-term"},
        )
        self.assertEqual(invalid_term_response.status_code, 400)

    def test_invoice_generation_snapshots_fee_items_and_is_idempotent(self):
        FeeItem.objects.create(
            term=self.term,
            school_class=self.school_class,
            name="Meals",
            amount="2500.00",
        )
        response = self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": self.school_class.pk},
        )

        invoice = FeeInvoice.objects.get(term=self.term, student=self.student)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(invoice.total_amount, 14500)
        self.assertEqual(invoice.due_date.isoformat(), "2026-01-05")
        self.assertEqual(invoice.lines.count(), 2)

        self.fee_item.amount = "15000.00"
        self.fee_item.save()
        self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": self.school_class.pk},
        )
        invoice.refresh_from_db()
        self.assertEqual(FeeInvoice.objects.filter(term=self.term, student=self.student).count(), 1)
        self.assertEqual(invoice.total_amount, 14500)

    def test_invoice_generation_rejects_foreign_term_and_class(self):
        other_year = AcademicYear.objects.create(
            school=self.other_school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        other_term = Term.objects.create(
            academic_year=other_year,
            name="Term 1",
            start_date="2026-01-05",
            end_date="2026-04-10",
        )

        response = self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": other_term.pk, "school_class": self.school_class.pk},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(FeeInvoice.objects.exists())

        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        response = self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": other_class.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(FeeInvoice.objects.exists())

    def test_invoice_generation_only_bills_students_enrolled_during_term(self):
        student_before_term = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Ayo",
            last_name="Njeri",
        )
        Enrollment.objects.create(
            student=student_before_term,
            school_class=self.school_class,
            start_date="2025-01-01",
            end_date="2025-12-20",
            status="completed",
        )

        self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": self.school_class.pk},
        )

        self.assertTrue(FeeInvoice.objects.filter(term=self.term, student=self.student).exists())
        self.assertFalse(FeeInvoice.objects.filter(term=self.term, student=student_before_term).exists())

    def test_manual_partial_and_final_payments_update_balance_and_receipts(self):
        self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": self.school_class.pk},
        )
        invoice = FeeInvoice.objects.get(term=self.term, student=self.student)
        payment_url = reverse("fees:payment-create", args=[self.school.pk, invoice.pk])

        first_response = self.client.post(
            payment_url,
            {
                "amount": "5000",
                "channel": "mobile_money",
                "reference": "M-PESA-001",
            },
        )
        invoice.refresh_from_db()
        first_payment = invoice.payments.get()
        self.assertEqual(first_response.status_code, 302)
        self.assertEqual(invoice.balance, 7000)
        self.assertEqual(invoice.status, "partial")
        self.assertEqual(len(first_payment.receipt_number), 32)
        self.assertEqual(first_payment.received_by, self.admin)

        second_response = self.client.post(
            payment_url,
            {
                "amount": "7000",
                "channel": "bank_transfer",
                "reference": "BANK-001",
            },
        )
        invoice.refresh_from_db()
        self.assertEqual(second_response.status_code, 302)
        self.assertEqual(invoice.balance, 0)
        self.assertEqual(invoice.status, "paid")
        self.assertEqual(invoice.payments.count(), 2)

    def test_payment_cannot_exceed_invoice_balance(self):
        self.client.post(
            reverse("fees:invoice-generate", args=[self.school.pk]),
            {"term": self.term.pk, "school_class": self.school_class.pk},
        )
        invoice = FeeInvoice.objects.get(term=self.term, student=self.student)
        response = self.client.post(
            reverse("fees:payment-create", args=[self.school.pk, invoice.pk]),
            {"amount": "12000.01", "channel": "cash", "reference": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(FeePayment.objects.exists())

    def test_financial_report_filters_collections_and_exports_school_scoped_csv(self):
        invoice = FeeInvoice.objects.create(
            term=self.term,
            school_class=self.school_class,
            student=self.student,
            due_date=timezone.localdate() + timedelta(days=10),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=invoice, description="Tuition", amount="12000")
        cash_payment = FeePayment.objects.create(
            invoice=invoice,
            amount="2500",
            channel="cash",
            received_by=self.admin,
            reference="CASH-001",
        )
        old_payment = FeePayment.objects.create(
            invoice=invoice,
            amount="1000",
            channel="bank_transfer",
            received_by=self.admin,
            reference="BANK-001",
        )
        today = timezone.localdate()
        FeePayment.objects.filter(pk=cash_payment.pk).update(
            received_at=timezone.make_aware(
                datetime.combine(today, time.min)
            )
        )
        FeePayment.objects.filter(pk=old_payment.pk).update(
            received_at=timezone.make_aware(
                datetime.combine(today - timedelta(days=30), time.min)
            )
        )
        report_url = reverse("fees:financial-report", args=[self.school.pk])
        filters = {
            "term": self.term.pk,
            "school_class": self.school_class.pk,
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "channel": "cash",
        }

        response = self.client.get(report_url, filters)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["summary"]["collected"], 2500)
        self.assertEqual(response.context["summary"]["payment_count"], 1)
        self.assertEqual(response.context["summary"]["billed"], 12000)
        self.assertEqual(response.context["summary"]["current_paid"], 3500)
        self.assertEqual(response.context["summary"]["outstanding"], 8500)
        self.assertEqual(len(response.context["channel_rows"]), 1)
        self.assertEqual(response.context["channel_rows"][0]["channel"], "cash")
        self.assertEqual(len(response.context["recent_payments"]), 1)

        csv_response = self.client.get(report_url, {**filters, "format": "csv"})
        csv_rows = list(csv.reader(io.StringIO(csv_response.content.decode("utf-8"))))
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("financial-report.csv", csv_response["Content-Disposition"])
        self.assertIn(["Payments received in selected period (KES)", "2500.00"], csv_rows)
        self.assertIn(["Current outstanding balance (KES)", "8500.00"], csv_rows)

    def test_financial_report_rejects_reversed_dates_and_is_manager_only(self):
        report_url = reverse("fees:financial-report", args=[self.school.pk])
        invalid_response = self.client.get(
            report_url,
            {"start_date": "2026-03-20", "end_date": "2026-03-01"},
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertFalse(invalid_response.context["filters_valid"])
        invalid_csv_response = self.client.get(
            report_url,
            {"start_date": "2026-03-20", "end_date": "2026-03-01", "format": "csv"},
        )
        self.assertEqual(invalid_csv_response.status_code, 400)

        teacher = User.objects.create_user(
            username="finance-teacher",
            email="finance-teacher@example.test",
            password="test-password",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher, school=self.school, role="teacher")
        self.client.force_login(teacher)
        response = self.client.get(report_url)
        self.assertEqual(response.status_code, 403)

    def test_payment_receipt_is_school_scoped_and_available_to_linked_guardian(self):
        invoice = FeeInvoice.objects.create(
            term=self.term,
            school_class=self.school_class,
            student=self.student,
            due_date=timezone.localdate(),
            created_by=self.admin,
        )
        InvoiceLine.objects.create(invoice=invoice, description="Tuition", amount="12000")
        payment = FeePayment.objects.create(
            invoice=invoice,
            amount="2500",
            channel="cash",
            received_by=self.admin,
        )
        receipt_url = reverse("fees:payment-receipt", args=[self.school.pk, payment.pk])
        manager_response = self.client.get(receipt_url)
        self.assertEqual(manager_response.status_code, 200)
        self.assertContains(manager_response, payment.receipt_number)
        self.assertContains(manager_response, "KES 2500.00")

        parent = User.objects.create_user(
            username="receipt-parent",
            email="receipt-parent@example.test",
            password="test-password",
            role="parent",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000040",
        )
        StudentGuardian.objects.create(
            student=self.student,
            guardian=guardian,
            relationship="mother",
            can_receive_updates=True,
        )
        self.client.force_login(parent)
        guardian_response = self.client.get(receipt_url)
        self.assertEqual(guardian_response.status_code, 200)
        self.assertContains(guardian_response, payment.receipt_number)

        other_parent = User.objects.create_user(
            username="other-receipt-parent",
            email="other-receipt@example.test",
            password="test-password",
            role="parent",
        )
        self.client.force_login(other_parent)
        unauthorized_response = self.client.get(receipt_url)
        self.assertEqual(unauthorized_response.status_code, 404)

    def test_non_manager_cannot_view_fee_records(self):
        student_user = User.objects.create_user(
            username="student-user",
            email="student@example.test",
            password="StrongPass!453",
            role="student",
        )
        SchoolMembership.objects.create(user=student_user, school=self.school, role="student")
        self.client.force_login(student_user)

        response = self.client.get(reverse("fees:workspace", args=[self.school.pk]))
        export_response = self.client.get(reverse("fees:invoice-export", args=[self.school.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(export_response.status_code, 403)

    def test_payment_cannot_be_recorded_for_another_school_invoice(self):
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        other_invoice = FeeInvoice(
            term=Term.objects.create(
                academic_year=AcademicYear.objects.create(
                    school=self.other_school,
                    name="2027",
                    start_date="2027-01-01",
                    end_date="2027-12-31",
                ),
                name="Term 1",
                start_date="2027-01-05",
                end_date="2027-04-10",
            ),
            school_class=other_class,
            student=other_student,
            due_date="2027-01-05",
            created_by=self.admin,
        )
        Enrollment.objects.create(student=other_student, school_class=other_class, start_date="2027-01-05")
        other_invoice.full_clean()
        other_invoice.save()
        InvoiceLine.objects.create(invoice=other_invoice, description="Tuition", amount="100")

        response = self.client.get(
            reverse("fees:invoice-detail", args=[self.school.pk, other_invoice.pk])
        )

        self.assertEqual(response.status_code, 404)
