from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.students.models import Guardian, Student, StudentGuardian

from .forms import TransportAssignmentForm
from .models import TransportAssignment, TransportRoute


class TransportWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="transport-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        self.teacher = User.objects.create_user(
            username="transport-teacher",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        self.parent = User.objects.create_user(
            username="transport-parent",
            email="parent@example.test",
            password="StrongPass!452",
            role="parent",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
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
        self.route = TransportRoute.objects.create(
            school=self.school,
            name="Thika Road",
            vehicle_registration="KDA 123A",
            driver_name="Peter Mwangi",
            driver_phone="+254700000003",
            capacity=1,
        )

    def test_manager_creates_route_and_rejects_duplicate_route_name(self):
        self.client.force_login(self.admin)
        route_url = reverse("transport:route-create", args=[self.school.pk])
        response = self.client.post(
            route_url,
            {
                "name": "Kikuyu",
                "vehicle_registration": "KDB 123B",
                "driver_name": "Amina Kamau",
                "driver_phone": "",
                "capacity": 12,
            },
        )
        self.assertRedirects(
            response,
            reverse("transport:workspace", args=[self.school.pk]),
            fetch_redirect_response=False,
        )
        self.assertTrue(TransportRoute.objects.filter(school=self.school, name="Kikuyu").exists())

        duplicate = self.client.post(
            route_url,
            {
                "name": "thika road",
                "vehicle_registration": "",
                "driver_name": "",
                "driver_phone": "",
                "capacity": 10,
            },
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertFormError(
            duplicate.context["form"],
            "name",
            "A route with this name already exists at this school.",
        )

    def test_manager_assigns_student_and_ends_assignment(self):
        self.client.force_login(self.admin)
        workspace_url = reverse("transport:workspace", args=[self.school.pk])
        assignment_url = reverse("transport:assignment-create", args=[self.school.pk])
        payload = {
            "route": self.route.pk,
            "student": self.student.pk,
            "pickup_point": "Mwiki stage",
            "dropoff_point": "School gate",
            "start_date": timezone.localdate().isoformat(),
        }
        form = TransportAssignmentForm(data=payload, school=self.school)
        self.assertTrue(form.is_valid(), form.errors)
        response = self.client.post(
            assignment_url,
            payload,
        )
        assignment = TransportAssignment.objects.get(student=self.student)
        self.assertRedirects(response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(assignment.assigned_by, self.admin)

        end_response = self.client.post(
            reverse("transport:assignment-end", args=[self.school.pk, assignment.pk])
        )
        assignment.refresh_from_db()
        self.assertRedirects(end_response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(assignment.end_date, timezone.localdate())

        replacement = self.client.post(
            assignment_url,
            {
                "route": self.route.pk,
                "student": self.student.pk,
                "pickup_point": "Mwiki stage",
                "dropoff_point": "",
                "start_date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(replacement.status_code, 302)
        self.assertEqual(
            TransportAssignment.objects.filter(student=self.student, end_date__isnull=True).count(),
            1,
        )

    def test_route_capacity_duplicate_assignment_and_foreign_student_are_rejected(self):
        self.client.force_login(self.admin)
        assignment_url = reverse("transport:assignment-create", args=[self.school.pk])
        payload = {
            "route": self.route.pk,
            "student": self.student.pk,
            "pickup_point": "Mwiki stage",
            "dropoff_point": "",
            "start_date": timezone.localdate().isoformat(),
        }
        first_response = self.client.post(assignment_url, payload)
        duplicate_response = self.client.post(assignment_url, payload)
        full_response = self.client.post(
            assignment_url,
            {
                **payload,
                "student": self.second_student.pk,
            },
        )
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-1001",
            first_name="Ari",
            last_name="Njeri",
        )
        other_route = TransportRoute.objects.create(
            school=self.other_school,
            name="Other route",
            capacity=2,
        )
        foreign_response = self.client.post(
            assignment_url,
            {
                **payload,
                "student": other_student.pk,
            },
        )

        self.assertEqual(first_response.status_code, 302)
        self.assertEqual(duplicate_response.status_code, 302)
        self.assertEqual(full_response.status_code, 302)
        self.assertEqual(foreign_response.status_code, 302)
        self.assertEqual(TransportAssignment.objects.filter(route=self.route, end_date__isnull=True).count(), 1)

        invalid_assignment = TransportAssignment(
            route=other_route,
            student=self.student,
            pickup_point="Other",
            start_date=timezone.localdate(),
        )
        with self.assertRaises(ValidationError):
            invalid_assignment.full_clean()

    def test_teacher_cannot_manage_transport_and_parent_sees_linked_student_route(self):
        self.client.force_login(self.teacher)
        self.assertEqual(
            self.client.get(reverse("transport:workspace", args=[self.school.pk])).status_code,
            403,
        )

        assignment = TransportAssignment.objects.create(
            route=self.route,
            student=self.student,
            pickup_point="Mwiki stage",
            dropoff_point="School gate",
            start_date=timezone.localdate(),
            assigned_by=self.admin,
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=self.parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000004",
            email=self.parent.email,
        )
        StudentGuardian.objects.create(
            student=self.student,
            guardian=guardian,
            relationship="mother",
            can_receive_updates=True,
        )
        self.client.force_login(self.parent)

        response = self.client.get(
            reverse("students:guardian-portal-student", args=[self.student.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "School transport")
        self.assertContains(response, "Thika Road")
        self.assertContains(response, "Mwiki stage")
        self.assertContains(response, "Peter Mwangi")
        assignment.end_date = timezone.localdate()
        assignment.save()
        ended_response = self.client.get(
            reverse("students:guardian-portal-student", args=[self.student.pk])
        )
        self.assertNotContains(ended_response, "School transport")

    def test_changing_student_status_ends_current_transport_assignment(self):
        assignment = TransportAssignment.objects.create(
            route=self.route,
            student=self.student,
            pickup_point="Mwiki stage",
            start_date=timezone.localdate(),
            assigned_by=self.admin,
        )
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("students:edit", args=[self.school.pk, self.student.pk]),
            {
                "admission_number": self.student.admission_number,
                "first_name": self.student.first_name,
                "last_name": self.student.last_name,
                "date_of_birth": "",
                "gender": "undisclosed",
                "nationality": "Kenyan",
                "address": "",
                "admission_date": timezone.localdate().isoformat(),
                "previous_school": "",
                "medical_information": "",
                "status": "transferred",
                "status_notes": "Family moved away.",
                "current_class": "",
                "stream": "",
            },
        )

        assignment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(assignment.end_date, timezone.localdate())
