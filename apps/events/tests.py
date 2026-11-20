from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.students.models import Guardian, Student, StudentGuardian

from .models import SchoolEvent


class SchoolEventWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="event-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        self.teacher = User.objects.create_user(
            username="event-teacher",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        self.parent = User.objects.create_user(
            username="event-parent",
            email="parent@example.test",
            password="StrongPass!452",
            role="parent",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
        SchoolMembership.objects.create(user=self.teacher, school=self.school, role="teacher")
        self.student = Student.objects.create(
            school=self.school,
            admission_number="KJA-2001",
            first_name="Nia",
            last_name="Otieno",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=self.parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000040",
            email=self.parent.email,
        )
        StudentGuardian.objects.create(
            student=self.student,
            guardian=guardian,
            relationship="mother",
            can_receive_updates=True,
        )

    def test_manager_can_publish_and_cancel_scheduled_event(self):
        self.client.force_login(self.admin)
        workspace_url = reverse("events:workspace", args=[self.school.pk])
        event_date = timezone.localdate() + timedelta(days=14)
        response = self.client.post(
            reverse("events:create", args=[self.school.pk]),
            {
                "title": "Sports day",
                "description": "Bring a water bottle.",
                "event_date": event_date.isoformat(),
                "starts_at": "09:00",
                "ends_at": "13:00",
                "location": "School field",
            },
        )
        event = SchoolEvent.objects.get(school=self.school)
        self.assertRedirects(response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(event.created_by, self.admin)
        self.assertTrue(event.is_published)

        cancel_response = self.client.post(
            reverse("events:toggle", args=[self.school.pk, event.pk])
        )
        event.refresh_from_db()
        self.assertRedirects(cancel_response, workspace_url, fetch_redirect_response=False)
        self.assertFalse(event.is_published)
        self.assertContains(self.client.get(workspace_url), "Cancelled")

    def test_event_rejects_invalid_time_ranges_and_partial_times(self):
        self.client.force_login(self.admin)
        event_url = reverse("events:create", args=[self.school.pk])
        base_payload = {
            "title": "Assembly",
            "description": "",
            "event_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "location": "",
        }
        backwards = self.client.post(
            event_url,
            {**base_payload, "starts_at": "13:00", "ends_at": "09:00"},
        )
        self.assertEqual(backwards.status_code, 200)
        self.assertFormError(
            backwards.context["form"],
            "ends_at",
            "The event end time must be after its start time.",
        )
        partial = self.client.post(
            event_url,
            {**base_payload, "starts_at": "09:00", "ends_at": ""},
        )
        self.assertFormError(
            partial.context["form"],
            "ends_at",
            "Enter both a start and end time, or leave both blank for an all-day event.",
        )
        self.assertFalse(SchoolEvent.objects.exists())

    def test_guardian_sees_only_future_published_events_from_linked_school(self):
        today = timezone.localdate()
        visible = SchoolEvent.objects.create(
            school=self.school,
            title="Parent meeting",
            event_date=today + timedelta(days=3),
            starts_at="16:00",
            ends_at="17:00",
            created_by=self.admin,
        )
        SchoolEvent.objects.create(
            school=self.school,
            title="Cancelled meeting",
            event_date=today + timedelta(days=4),
            is_published=False,
            created_by=self.admin,
        )
        SchoolEvent.objects.create(
            school=self.school,
            title="Past meeting",
            event_date=today - timedelta(days=1),
            created_by=self.admin,
        )
        SchoolEvent.objects.create(
            school=self.other_school,
            title="Other school meeting",
            event_date=today + timedelta(days=2),
            created_by=self.admin,
        )
        self.client.force_login(self.parent)

        response = self.client.get(reverse("events:parent-calendar"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, visible.title)
        self.assertNotContains(response, "Cancelled meeting")
        self.assertNotContains(response, "Past meeting")
        self.assertNotContains(response, "Other school meeting")
        self.assertEqual(list(response.context["events"]), [visible])

    def test_guardian_without_updates_and_non_guardian_cannot_read_calendar(self):
        link = self.student.guardian_links.get()
        link.can_receive_updates = False
        link.save(update_fields=("can_receive_updates",))
        SchoolEvent.objects.create(
            school=self.school,
            title="Hidden event",
            event_date=timezone.localdate() + timedelta(days=1),
            created_by=self.admin,
        )
        self.client.force_login(self.parent)
        response = self.client.get(reverse("events:parent-calendar"))
        self.assertContains(response, "No upcoming events")
        self.assertNotContains(response, "Hidden event")

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("events:parent-calendar")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("events:workspace", args=[self.school.pk])).status_code,
            403,
        )
