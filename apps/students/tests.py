from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from django.core.exceptions import ValidationError
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import AcademicYear, Exam, Mark, Term
from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.fees.models import FeeInvoice, FeePayment, InvoiceLine
from apps.organizations.models import School, SchoolMembership
from apps.school_structure.models import ClassSubject, SchoolClass, Stream, Subject, Teacher

from .forms import StudentForm
from .models import AdmissionApplication, Enrollment, Guardian, Student, StudentGuardian, StudentStatusEvent


class StudentManagementTests(TestCase):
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
        self.school_class = SchoolClass.objects.create(school=self.school, name="Grade 4", capacity=4)
        self.stream = Stream.objects.create(school_class=self.school_class, name="A")
        self.client.force_login(self.admin)

    def student_data(self, admission_number="KJA-1001", **overrides):
        return {
            "admission_number": admission_number,
            "first_name": "Nia",
            "last_name": "Otieno",
            "date_of_birth": "2016-05-10",
            "gender": "female",
            "nationality": "Kenyan",
            "address": "Kiambu",
            "admission_date": "2026-01-05",
            "previous_school": "",
            "medical_information": "Manager-only record",
            "status": "active",
            "current_class": self.school_class.pk,
            "stream": self.stream.pk,
            **overrides,
        }

    def application_data(self, **overrides):
        return {
            "desired_class": self.school_class.pk,
            "first_name": "Talia",
            "last_name": "Kamau",
            "date_of_birth": "2017-06-11",
            "gender": "female",
            "nationality": "Kenyan",
            "address": "Kiambu",
            "previous_school": "Sunrise Academy",
            "guardian_first_name": "Maya",
            "guardian_last_name": "Kamau",
            "guardian_relationship": "mother",
            "guardian_phone": "+254700000040",
            "guardian_email": "maya@example.test",
            "applicant_notes": "Applying for Grade 4.",
            **overrides,
        }

    def test_student_registration_creates_class_enrollment(self):
        response = self.client.post(
            reverse("students:create", args=[self.school.pk]),
            self.student_data(),
        )

        student = Student.objects.get(school=self.school, admission_number="KJA-1001")
        enrollment = Enrollment.objects.get(student=student)
        self.assertRedirects(
            response,
            reverse("students:detail", args=[self.school.pk, student.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(enrollment.school_class, self.school_class)
        self.assertEqual(enrollment.stream, self.stream)

    def test_student_registration_can_link_active_school_student_account(self):
        student_user = User.objects.create_user(
            username="learner-account",
            email="learner@example.test",
            password="test-pass-123",
            role="student",
        )
        SchoolMembership.objects.create(user=student_user, school=self.school, role="student")

        response = self.client.post(
            reverse("students:create", args=[self.school.pk]),
            self.student_data(user=student_user.pk),
        )

        student = Student.objects.get(admission_number="KJA-1001")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(student.user, student_user)

    def test_student_account_cannot_be_linked_to_multiple_student_records(self):
        student_user = User.objects.create_user(
            username="linked-learner",
            email="linked@example.test",
            password="test-pass-123",
            role="student",
        )
        SchoolMembership.objects.create(user=student_user, school=self.school, role="student")
        Student.objects.create(
            school=self.school,
            user=student_user,
            admission_number="KJA-1001",
            first_name="Nia",
            last_name="Otieno",
        )
        form = StudentForm(
            data=self.student_data("KJA-1002", user=student_user.pk),
            school=self.school,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("user", form.errors)
        self.assertEqual(Student.objects.filter(school=self.school).count(), 1)

    def test_student_profile_photo_upload_is_saved_and_displayed(self):
        image_buffer = BytesIO()
        Image.new("RGB", (1, 1), color="green").save(image_buffer, format="PNG")
        upload = SimpleUploadedFile(
            "student.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )

        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            form_data = self.student_data()
            form_data["profile_photo"] = upload
            response = self.client.post(
                reverse("students:create", args=[self.school.pk]),
                form_data,
            )
            student = Student.objects.get(school=self.school, admission_number="KJA-1001")
            detail_response = self.client.get(
                reverse("students:detail", args=[self.school.pk, student.pk])
            )

            self.assertEqual(response.status_code, 302)
            self.assertTrue(student.profile_photo.name.startswith("student_photos/"))
            self.assertContains(detail_response, student.profile_photo.url)
            self.assertContains(detail_response, f"Photo of {student.full_name}")

    def test_student_cannot_be_enrolled_in_another_school_class(self):
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Nia",
            last_name="Otieno",
        )
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 4")
        enrollment = Enrollment(student=student, school_class=other_class)

        with self.assertRaises(ValidationError):
            enrollment.full_clean()

    def test_changing_class_preserves_completed_enrollment_history(self):
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1007",
            first_name="Nia",
            last_name="Otieno",
        )
        previous_enrollment = Enrollment.objects.create(
            student=student,
            school_class=self.school_class,
            stream=self.stream,
            start_date="2026-01-05",
        )
        next_class = SchoolClass.objects.create(school=self.school, name="Grade 5", capacity=4)
        next_stream = Stream.objects.create(school_class=next_class, name="B")

        response = self.client.post(
            reverse("students:edit", args=[self.school.pk, student.pk]),
            self.student_data(
                "KJA-1007",
                current_class=next_class.pk,
                stream=next_stream.pk,
            ),
        )

        previous_enrollment.refresh_from_db()
        current_enrollment = student.enrollments.get(status="active")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(previous_enrollment.status, "completed")
        self.assertEqual(previous_enrollment.end_date, timezone.localdate())
        self.assertEqual(current_enrollment.school_class, next_class)
        self.assertEqual(current_enrollment.stream, next_stream)
        self.assertGreaterEqual(current_enrollment.start_date, previous_enrollment.end_date)

    def test_public_admission_application_can_be_submitted_and_tracked_by_reference(self):
        response = self.client.post(
            reverse("students:admission-apply", args=[self.school.pk]),
            self.application_data(),
        )
        application = AdmissionApplication.objects.get(school=self.school)
        status_response = self.client.get(
            reverse("students:admission-status", args=[application.reference])
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("students:admission-status", args=[application.reference]))
        self.assertEqual(application.status, "submitted")
        self.assertEqual(status_response.status_code, 200)
        self.assertContains(status_response, str(application.reference))
        self.assertContains(status_response, "Submitted")
        self.assertNotContains(status_response, "+254700000040")

    def test_application_form_rejects_class_from_another_school(self):
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 4")
        response = self.client.post(
            reverse("students:admission-apply", args=[self.school.pk]),
            self.application_data(desired_class=other_class.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AdmissionApplication.objects.exists())

    def test_accepting_application_creates_student_enrollment_and_primary_guardian(self):
        application = AdmissionApplication.objects.create(
            school=self.school,
            desired_class=self.school_class,
            first_name="Talia",
            last_name="Kamau",
            date_of_birth="2017-06-11",
            gender="female",
            nationality="Kenyan",
            address="Kiambu",
            previous_school="Sunrise Academy",
            guardian_first_name="Maya",
            guardian_last_name="Kamau",
            guardian_relationship="mother",
            guardian_phone="+254700000040",
            guardian_email="maya@example.test",
            applicant_notes="Applying for Grade 4.",
        )
        response = self.client.post(
            reverse("students:admission-review", args=[self.school.pk, application.pk]),
            {
                "decision": "accepted",
                "decision_notes": "Documents verified.",
                "admission_number": "KJA-2001",
                "school_class": self.school_class.pk,
                "stream": self.stream.pk,
                "admission_date": "2026-03-01",
            },
        )

        application.refresh_from_db()
        student = Student.objects.get(admission_number="KJA-2001", school=self.school)
        enrollment = Enrollment.objects.get(student=student)
        guardian_link = StudentGuardian.objects.get(student=student)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(application.status, "accepted")
        self.assertEqual(application.admitted_student, student)
        self.assertEqual(application.reviewed_by, self.admin)
        self.assertEqual(enrollment.school_class, self.school_class)
        self.assertEqual(enrollment.stream, self.stream)
        self.assertEqual(guardian_link.guardian.phone, "+254700000040")
        self.assertTrue(guardian_link.is_primary)

    def test_rejecting_application_does_not_create_student_or_guardian(self):
        application = AdmissionApplication.objects.create(
            school=self.school,
            desired_class=self.school_class,
            first_name="Talia",
            last_name="Kamau",
            guardian_first_name="Maya",
            guardian_last_name="Kamau",
            guardian_relationship="mother",
            guardian_phone="+254700000040",
        )
        response = self.client.post(
            reverse("students:admission-review", args=[self.school.pk, application.pk]),
            {
                "decision": "rejected",
                "decision_notes": "Incomplete documents.",
                "admission_number": "",
                "school_class": "",
                "stream": "",
                "admission_date": "",
            },
        )

        application.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(application.status, "rejected")
        self.assertFalse(Student.objects.filter(first_name="Talia").exists())
        self.assertFalse(Guardian.objects.filter(phone="+254700000040").exists())

    def test_application_acceptance_rejects_full_class_without_partial_records(self):
        self.school_class.capacity = 1
        self.school_class.save()
        existing_student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1999",
            first_name="Existing",
            last_name="Student",
        )
        Enrollment.objects.create(student=existing_student, school_class=self.school_class)
        application = AdmissionApplication.objects.create(
            school=self.school,
            desired_class=self.school_class,
            first_name="Talia",
            last_name="Kamau",
            guardian_first_name="Maya",
            guardian_last_name="Kamau",
            guardian_relationship="mother",
            guardian_phone="+254700000040",
        )

        response = self.client.post(
            reverse("students:admission-review", args=[self.school.pk, application.pk]),
            {
                "decision": "accepted",
                "decision_notes": "",
                "admission_number": "KJA-2001",
                "school_class": self.school_class.pk,
                "stream": "",
                "admission_date": "2026-03-01",
            },
        )

        application.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(application.status, "submitted")
        self.assertFalse(Student.objects.filter(admission_number="KJA-2001").exists())
        self.assertFalse(Guardian.objects.filter(phone="+254700000040").exists())

    def test_non_manager_cannot_review_admission_application(self):
        application = AdmissionApplication.objects.create(
            school=self.school,
            desired_class=self.school_class,
            first_name="Talia",
            last_name="Kamau",
            guardian_first_name="Maya",
            guardian_last_name="Kamau",
            guardian_relationship="mother",
            guardian_phone="+254700000040",
        )
        student_user = User.objects.create_user(
            username="admission-student",
            email="admission-student@example.test",
            password="StrongPass!452",
            role="student",
        )
        SchoolMembership.objects.create(user=student_user, school=self.school, role="student")
        self.client.force_login(student_user)

        response = self.client.get(
            reverse("students:admission-review", args=[self.school.pk, application.pk])
        )

        self.assertEqual(response.status_code, 403)

    def test_guardian_is_created_then_linked_to_student(self):
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1003",
            first_name="Nia",
            last_name="Otieno",
        )
        create_response = self.client.post(
            reverse("students:guardian-create", args=[self.school.pk]),
            {
                "first_name": "Maya",
                "last_name": "Otieno",
                "phone": "+254700000003",
                "email": "maya@example.test",
                "address": "Kiambu",
                "occupation": "Nurse",
                "emergency_contact": "on",
            },
        )
        guardian = Guardian.objects.get(school=self.school, phone="+254700000003")
        link_response = self.client.post(
            reverse("students:guardian-link", args=[self.school.pk, student.pk]),
            {
                "guardian": guardian.pk,
                "relationship": "mother",
                "is_primary": "on",
                "can_receive_updates": "on",
            },
        )

        self.assertEqual(create_response.status_code, 302)
        self.assertEqual(link_response.status_code, 302)
        self.assertTrue(StudentGuardian.objects.filter(student=student, guardian=guardian, is_primary=True).exists())
        detail_response = self.client.get(reverse("students:detail", args=[self.school.pk, student.pk]))
        self.assertContains(detail_response, "+254700000003")
        self.assertContains(detail_response, "maya@example.test")

    def test_primary_guardian_can_be_replaced_without_multiple_primaries(self):
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1007",
            first_name="Nia",
            last_name="Otieno",
        )
        first_guardian = Guardian.objects.create(
            school=self.school,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000007",
        )
        second_guardian = Guardian.objects.create(
            school=self.school,
            first_name="Ayo",
            last_name="Otieno",
            phone="+254700000008",
        )
        first_link = StudentGuardian.objects.create(
            student=student,
            guardian=first_guardian,
            relationship="mother",
            is_primary=True,
        )

        response = self.client.post(
            reverse("students:guardian-link", args=[self.school.pk, student.pk]),
            {
                "guardian": second_guardian.pk,
                "relationship": "father",
                "is_primary": "on",
                "can_receive_updates": "on",
            },
        )

        first_link.refresh_from_db()
        second_link = StudentGuardian.objects.get(student=student, guardian=second_guardian)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(first_link.is_primary)
        self.assertTrue(second_link.is_primary)
        self.assertEqual(student.guardian_links.filter(is_primary=True).count(), 1)

    def test_student_status_change_closes_enrollment_and_keeps_history(self):
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1004",
            first_name="Nia",
            last_name="Otieno",
        )
        enrollment = Enrollment.objects.create(student=student, school_class=self.school_class, stream=self.stream)

        response = self.client.post(
            reverse("students:edit", args=[self.school.pk, student.pk]),
            self.student_data(
                "KJA-1004",
                status="transferred",
                status_notes="Family moved out of the county.",
            ),
        )

        student.refresh_from_db()
        enrollment.refresh_from_db()
        event = StudentStatusEvent.objects.get(student=student)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(student.status, "transferred")
        self.assertEqual(enrollment.status, "completed")
        self.assertEqual(event.new_status, "transferred")
        self.assertEqual(event.notes, "Family moved out of the county.")

    def test_teacher_only_sees_assigned_students_and_not_medical_information(self):
        teacher_user = User.objects.create_user(
            username="teacher-user",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher_user, school=self.school, role="teacher")
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="T-001",
            employment_date="2020-01-01",
        )
        self.school_class.class_teacher = teacher
        self.school_class.save()
        student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1005",
            first_name="Nia",
            last_name="Otieno",
            medical_information="Sensitive note",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000005",
            email="guardian@example.test",
        )
        StudentGuardian.objects.create(
            student=student,
            guardian=guardian,
            relationship="mother",
            is_primary=True,
        )
        Enrollment.objects.create(student=student, school_class=self.school_class, stream=self.stream)
        subject = Subject.objects.create(school=self.school, name="Mathematics", code="MAT")
        ClassSubject.objects.create(
            school_class=self.school_class,
            subject=subject,
            teacher=teacher,
        )
        academic_year = AcademicYear.objects.create(
            school=self.school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        term = Term.objects.create(
            academic_year=academic_year,
            name="Term 1",
            start_date="2026-01-01",
            end_date="2026-04-30",
        )
        exam = Exam.objects.create(
            term=term,
            school_class=self.school_class,
            subject=subject,
            name="Mid-term",
            scheduled_date="2026-03-10",
            maximum_score=100,
        )
        Mark.objects.create(exam=exam, student=student, score=87, recorded_by=teacher_user)
        unassigned_class = SchoolClass.objects.create(school=self.school, name="Grade 5", capacity=4)
        unassigned_student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1006",
            first_name="Ayo",
            last_name="Njeri",
        )
        Enrollment.objects.create(student=unassigned_student, school_class=unassigned_class)

        self.client.force_login(teacher_user)
        list_response = self.client.get(reverse("students:list", args=[self.school.pk]))
        response = self.client.get(reverse("students:detail", args=[self.school.pk, student.pk]))
        unassigned_response = self.client.get(
            reverse("students:detail", args=[self.school.pk, unassigned_student.pk])
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list(list_response.context["students"]), [student])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Academic history")
        self.assertContains(response, "Mathematics")
        self.assertContains(response, "87.0%")
        self.assertNotContains(response, "Sensitive note")
        self.assertNotContains(response, "+254700000005")
        self.assertNotContains(response, "guardian@example.test")
        self.assertEqual(unassigned_response.status_code, 404)

    def test_student_members_cannot_read_or_manage_student_records(self):
        student_user = User.objects.create_user(
            username="student-member",
            email="member@example.test",
            password="StrongPass!452",
            role="student",
        )
        SchoolMembership.objects.create(user=student_user, school=self.school, role="student")

        self.client.force_login(student_user)
        list_response = self.client.get(reverse("students:list", args=[self.school.pk]))
        create_response = self.client.get(reverse("students:create", args=[self.school.pk]))

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(create_response.status_code, 403)

    def test_inactive_school_membership_cannot_read_student_records(self):
        self.admin.school_memberships.filter(school=self.school).update(is_active=False)

        response = self.client.get(reverse("students:list", args=[self.school.pk]))

        self.assertEqual(response.status_code, 404)

    def test_non_members_cannot_read_other_school_students(self):
        student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-1001",
            first_name="Ayo",
            last_name="Njeri",
        )

        response = self.client.get(reverse("students:detail", args=[self.other_school.pk, student.pk]))

        self.assertEqual(response.status_code, 404)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_manager_can_enable_guardian_portal_and_send_password_setup_link(self):
        guardian = Guardian.objects.create(
            school=self.school,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000008",
            email="maya.portal@example.test",
        )

        response = self.client.post(
            reverse("students:guardian-portal-account", args=[self.school.pk, guardian.pk])
        )

        guardian.refresh_from_db()
        self.assertRedirects(
            response,
            reverse("students:guardians", args=[self.school.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(guardian.user.role, "parent")
        self.assertEqual(guardian.user.email, guardian.email)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password-reset/", mail.outbox[0].body)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    @patch("apps.students.views.EmailMultiAlternatives.send", side_effect=OSError("SMTP unavailable"))
    def test_guardian_portal_shows_email_delivery_failure(self, send_email):
        guardian = Guardian.objects.create(
            school=self.school,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000011",
            email="maya.failed@example.test",
        )

        response = self.client.post(
            reverse("students:guardian-portal-account", args=[self.school.pk, guardian.pk]),
            follow=True,
        )

        self.assertContains(response, "the setup email could not be sent")
        self.assertNotContains(response, "A password setup link was sent")
        guardian.refresh_from_db()
        self.assertIsNotNone(guardian.user_id)
        send_email.assert_called_once()

    def test_guardian_portal_lists_only_linked_children_allowed_to_receive_updates(self):
        parent = User.objects.create_user(
            username="family-portal",
            email="family@example.test",
            password="StrongPass!452",
            role="parent",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000009",
            email="family@example.test",
        )
        first_student = Student.objects.create(
            school=self.school,
            admission_number="PORTAL-001",
            first_name="Nia",
            last_name="Otieno",
        )
        second_student = Student.objects.create(
            school=self.school,
            admission_number="PORTAL-002",
            first_name="Eli",
            last_name="Otieno",
        )
        hidden_student = Student.objects.create(
            school=self.school,
            admission_number="PORTAL-003",
            first_name="Noah",
            last_name="Otieno",
        )
        other_school_student = Student.objects.create(
            school=self.other_school,
            admission_number="PORTAL-004",
            first_name="Ari",
            last_name="Otieno",
        )
        for student in (first_student, second_student, hidden_student, other_school_student):
            StudentGuardian.objects.create(
                student=student,
                guardian=guardian,
                relationship="mother",
                can_receive_updates=student != hidden_student,
            )
        self.client.force_login(parent)

        response = self.client.get(reverse("students:guardian-portal"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nia Otieno")
        self.assertContains(response, "Eli Otieno")
        self.assertNotContains(response, "Noah Otieno")
        self.assertNotContains(response, "Ari Otieno")
        self.assertEqual(len(response.context["students"]), 2)
        denied_response = self.client.get(
            reverse("students:guardian-portal-student", args=[other_school_student.pk])
        )
        self.assertEqual(denied_response.status_code, 404)
        hidden_response = self.client.get(
            reverse("students:guardian-portal-student", args=[hidden_student.pk])
        )
        self.assertEqual(hidden_response.status_code, 404)

    def test_guardian_portal_shows_attendance_and_exam_progress_without_sensitive_data(self):
        parent = User.objects.create_user(
            username="progress-parent",
            email="progress@example.test",
            password="StrongPass!452",
            role="parent",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000010",
            email="progress@example.test",
        )
        student = Student.objects.create(
            school=self.school,
            admission_number="PORTAL-005",
            first_name="Nia",
            last_name="Otieno",
            medical_information="Sensitive medical note",
        )
        StudentGuardian.objects.create(
            student=student,
            guardian=guardian,
            relationship="mother",
        )
        Enrollment.objects.create(
            student=student,
            school_class=self.school_class,
            stream=self.stream,
            start_date="2026-01-05",
        )
        attendance_session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-03-01",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=attendance_session,
            student=student,
            status="present",
            marked_by=self.admin,
        )
        second_attendance_session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-03-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=second_attendance_session,
            student=student,
            status="absent",
            marked_by=self.admin,
        )
        academic_year = AcademicYear.objects.create(
            school=self.school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        term = Term.objects.create(
            academic_year=academic_year,
            name="Term 1",
            start_date="2026-01-01",
            end_date="2026-04-30",
        )
        invoice = FeeInvoice.objects.create(
            term=term,
            school_class=self.school_class,
            student=student,
            due_date="2026-03-30",
            created_by=self.admin,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Tuition",
            amount="10000.00",
        )
        FeePayment.objects.create(
            invoice=invoice,
            amount="2500.00",
            channel="mobile_money",
            reference="PRIVATE-PAYMENT-REFERENCE",
            receipt_number="GUARDIAN-RECEIPT-001",
            received_by=self.admin,
        )
        subject = Subject.objects.create(school=self.school, name="Mathematics", code="MATH")
        exam = Exam.objects.create(
            term=term,
            school_class=self.school_class,
            subject=subject,
            name="Mid-term",
            scheduled_date="2026-03-01",
            maximum_score=100,
            marks_status="approved",
        )
        Mark.objects.create(exam=exam, student=student, score=87, recorded_by=self.admin)
        second_exam = Exam.objects.create(
            term=term,
            school_class=self.school_class,
            subject=subject,
            name="Final",
            scheduled_date="2026-03-15",
            maximum_score=50,
        )
        Mark.objects.create(exam=second_exam, student=student, score=45, recorded_by=self.admin)
        self.client.force_login(parent)

        response = self.client.get(
            reverse("students:guardian-portal-student", args=[student.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Present")
        self.assertContains(response, "Attendance records")
        self.assertContains(response, "Average exam score")
        self.assertContains(response, "87.0%")
        self.assertContains(response, "Mathematics")
        self.assertContains(response, "87.0%")
        self.assertNotContains(response, "90.0%")
        self.assertNotContains(response, "Final")
        self.assertContains(response, "Tuition")
        self.assertContains(response, "KES 10000.00")
        self.assertContains(response, "KES 2500.00")
        self.assertContains(response, "KES 7500.00")
        self.assertContains(response, "Partial")
        self.assertContains(response, "GUARDIAN-RECEIPT-001")
        self.assertNotContains(response, "PRIVATE-PAYMENT-REFERENCE")
        payment_response = self.client.post(
            reverse(
                "fees:payment-create",
                args=[self.school.pk, invoice.pk],
            ),
            {"amount": "100", "channel": "cash"},
        )
        self.assertIn(payment_response.status_code, (403, 404))
        self.assertEqual(invoice.payments.count(), 1)
        self.assertNotContains(response, "Sensitive medical note")

    def test_non_guardian_account_cannot_open_guardian_portal(self):
        response = self.client.get(reverse("students:guardian-portal"))
        self.assertEqual(response.status_code, 403)

    def test_parent_dashboard_landing_redirects_to_family_portal_without_membership(self):
        parent = User.objects.create_user(
            username="landing-parent",
            email="landing@example.test",
            password="StrongPass!452",
            role="parent",
        )
        self.client.force_login(parent)

        response = self.client.get(reverse("dashboard:index"))

        self.assertRedirects(
            response,
            reverse("students:guardian-portal"),
            fetch_redirect_response=False,
        )
