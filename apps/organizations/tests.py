from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance.models import AttendanceSession
from apps.accounts.models import User
from apps.school_structure.models import SchoolClass, Teacher
from apps.students.models import AdmissionApplication, Student

from .models import School, SchoolMembership


class SchoolOnboardingTests(TestCase):
    def test_registration_creates_school_admin_and_membership(self):
        response = self.client.post(
            reverse("organizations:register"),
            {
                "name": "Kijani Academy",
                "code": "kijani-001",
                "registration_number": "EDU-001",
                "school_type": "primary",
                "is_private": "on",
                "curriculum": "CBC",
                "county": "Kiambu",
                "sub_county": "Thika",
                "region": "Central",
                "address": "Thika, Kenya",
                "phone": "+254700000001",
                "email": "office@kijani.example",
                "website": "https://kijani.example",
                "admin_username": "kijani-admin",
                "admin_email": "admin@kijani.example",
                "admin_first_name": "Amina",
                "admin_last_name": "Kamau",
                "password1": "StrongPass!452",
                "password2": "StrongPass!452",
            },
        )

        school = School.objects.get(code="KIJANI-001")
        administrator = User.objects.get(username="kijani-admin")
        self.assertRedirects(response, reverse("dashboard:index"), fetch_redirect_response=False)
        self.assertEqual(administrator.role, "school_admin")
        self.assertTrue(administrator.check_password("StrongPass!452"))
        self.assertTrue(
            SchoolMembership.objects.filter(
                school=school,
                user=administrator,
                role="school_admin",
                is_active=True,
            ).exists()
        )

    def test_registration_rejects_mismatched_passwords(self):
        response = self.client.post(
            reverse("organizations:register"),
            {
                "name": "Kijani Academy",
                "code": "KIJANI-002",
                "school_type": "primary",
                "admin_username": "kijani-admin",
                "admin_email": "admin@kijani.example",
                "admin_first_name": "Amina",
                "admin_last_name": "Kamau",
                "password1": "StrongPass!452",
                "password2": "DifferentPass!452",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(School.objects.filter(code="KIJANI-002").exists())
        self.assertFalse(User.objects.filter(username="kijani-admin").exists())
        self.assertContains(response, "The passwords do not match.")


class SchoolAccessTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="school-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        self.student = User.objects.create_user(
            username="student-user",
            email="student@example.test",
            password="StrongPass!452",
            role="student",
        )
        self.teacher = User.objects.create_user(
            username="teacher-user",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
        SchoolMembership.objects.create(user=self.student, school=self.school, role="student")
        SchoolMembership.objects.create(user=self.teacher, school=self.school, role="teacher")

    def test_dashboard_uses_real_school_member_counts(self):
        Student.objects.create(
            school=self.school,
            admission_number="KIJANI-1001",
            first_name="Nia",
            last_name="Otieno",
        )
        Teacher.objects.create(
            school=self.school,
            user=self.teacher,
            employee_id="T-001",
            employment_date="2020-01-01",
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("organizations:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["students"], 1)
        self.assertEqual(response.context["stats"]["teachers"], 1)
        self.assertEqual(response.context["stats"]["members"], 3)

    def test_manager_dashboard_shows_attendance_and_admission_work_to_do(self):
        first_class = SchoolClass.objects.create(school=self.school, name="Grade 4")
        SchoolClass.objects.create(school=self.school, name="Grade 5")
        AttendanceSession.objects.create(
            school_class=first_class,
            date=timezone.localdate(),
            created_by=self.admin,
        )
        AdmissionApplication.objects.create(
            school=self.school,
            desired_class=first_class,
            first_name="Talia",
            last_name="Kamau",
            guardian_first_name="Maya",
            guardian_last_name="Kamau",
            guardian_relationship="mother",
            guardian_phone="+254700000040",
            status="under_review",
        )
        self.client.force_login(self.admin)

        response = self.client.get(reverse("organizations:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["dashboard_metrics"]["pending_admissions"], 1)
        self.assertEqual(response.context["dashboard_metrics"]["attendance_recorded"], 1)
        self.assertEqual(response.context["dashboard_metrics"]["attendance_remaining"], 1)
        self.assertContains(response, "Applications to review")
        self.assertContains(response, "1 active class without today's attendance register.")
        self.assertContains(response, reverse("fees:workspace", args=[self.school.pk]))

    def test_teacher_dashboard_shows_teaching_links_without_manager_tools(self):
        self.client.force_login(self.teacher)

        response = self.client.get(reverse("organizations:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My timetable")
        self.assertContains(response, "Dashboard")
        self.assertContains(response, "My schools")
        self.assertNotContains(response, "Fees and invoices")
        self.assertNotContains(response, "Applications to review")

    def test_librarian_dashboard_links_to_library_workspace(self):
        librarian = User.objects.create_user(
            username="library-staff",
            email="library@example.test",
            password="StrongPass!452",
            role="librarian",
        )
        SchoolMembership.objects.create(user=librarian, school=self.school, role="librarian")
        self.client.force_login(librarian)

        response = self.client.get(reverse("organizations:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Library workspace")
        self.assertContains(response, reverse("library:workspace", args=[self.school.pk]))

    def test_school_data_is_not_visible_to_non_members(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("organizations:dashboard"),
            {"school_id": self.other_school.pk},
        )
        self.assertEqual(response.status_code, 404)

    def test_only_school_managers_can_edit_school_profile(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("organizations:profile", args=[self.school.pk]))
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("organizations:profile", args=[self.school.pk]),
            {
                "name": "Kijani Academy Updated",
                "school_type": "secondary",
                "curriculum": "CBC",
            },
        )
        self.assertRedirects(response, reverse("organizations:dashboard"), fetch_redirect_response=False)
        self.school.refresh_from_db()
        self.assertEqual(self.school.name, "Kijani Academy Updated")

    def test_api_lists_only_membership_scoped_schools(self):
        api_client = APIClient()
        self.assertEqual(api_client.get(reverse("api-schools")).status_code, 401)

        api_client.force_authenticate(self.admin)
        response = api_client.get(reverse("api-schools"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([school["id"] for school in response.data], [self.school.pk])

    def test_jwt_authentication_and_refresh_preserve_school_scoping(self):
        self.admin.set_password("StrongPass!452")
        self.admin.save(update_fields=["password"])
        api_client = APIClient()

        token_response = api_client.post(
            reverse("api-token-obtain"),
            {"username": "school-admin", "password": "StrongPass!452"},
            format="json",
        )

        self.assertEqual(token_response.status_code, 200)
        self.assertEqual(token_response.data["user"]["role"], "school_admin")
        self.assertEqual(token_response.data["user"]["school_ids"], [self.school.pk])
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}")
        schools_response = api_client.get(reverse("api-schools"))
        self.assertEqual(schools_response.status_code, 200)
        self.assertEqual([school["id"] for school in schools_response.data], [self.school.pk])

        refresh_response = api_client.post(
            reverse("api-token-refresh"),
            {"refresh": token_response.data["refresh"]},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, 200)
        self.assertIn("access", refresh_response.data)

    def test_health_api_checks_database(self):
        response = self.client.get(reverse("api-health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})
