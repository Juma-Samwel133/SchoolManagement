from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.students.models import Guardian, Student, StudentGuardian

from .models import Announcement


class AnnouncementWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="school-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        self.teacher = User.objects.create_user(
            username="school-teacher",
            email="teacher@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        self.parent = User.objects.create_user(
            username="family-parent",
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
        self.guardian = Guardian.objects.create(
            school=self.school,
            user=self.parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000001",
            email=self.parent.email,
        )
        StudentGuardian.objects.create(
            student=self.student,
            guardian=self.guardian,
            relationship="mother",
            can_receive_updates=True,
        )

    def test_manager_can_publish_and_archive_announcement(self):
        self.client.force_login(self.admin)
        workspace_url = reverse("communications:workspace", args=[self.school.pk])
        create_response = self.client.post(
            reverse("communications:create", args=[self.school.pk]),
            {"title": "School closes early", "message": "Pickup is at 2:00 pm."},
        )
        announcement = Announcement.objects.get(school=self.school)

        self.assertRedirects(create_response, workspace_url, fetch_redirect_response=False)
        self.assertEqual(announcement.created_by, self.admin)
        self.assertTrue(announcement.is_published)
        self.assertContains(self.client.get(workspace_url), "School closes early")

        archive_response = self.client.post(
            reverse("communications:toggle", args=[self.school.pk, announcement.pk])
        )
        announcement.refresh_from_db()

        self.assertRedirects(archive_response, workspace_url, fetch_redirect_response=False)
        self.assertFalse(announcement.is_published)

        republish_response = self.client.post(
            reverse("communications:toggle", args=[self.school.pk, announcement.pk])
        )
        announcement.refresh_from_db()
        self.assertRedirects(republish_response, workspace_url, fetch_redirect_response=False)
        self.assertTrue(announcement.is_published)

    def test_guardian_sees_published_notices_only_from_linked_school(self):
        visible = Announcement.objects.create(
            school=self.school,
            title="School trip",
            message="Return forms by Friday.",
            created_by=self.admin,
        )
        Announcement.objects.create(
            school=self.school,
            title="Old notice",
            message="This notice is archived.",
            is_published=False,
            created_by=self.admin,
        )
        Announcement.objects.create(
            school=self.other_school,
            title="Other school notice",
            message="This is for a different school.",
            created_by=self.admin,
        )
        self.client.force_login(self.parent)

        response = self.client.get(reverse("communications:parent-announcements"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, visible.title)
        self.assertNotContains(response, "Old notice")
        self.assertNotContains(response, "Other school notice")
        self.assertEqual(list(response.context["announcements"]), [visible])

    def test_guardian_without_update_permission_does_not_see_notices(self):
        link = self.student.guardian_links.get(guardian=self.guardian)
        link.can_receive_updates = False
        link.save(update_fields=("can_receive_updates",))
        Announcement.objects.create(
            school=self.school,
            title="Private family notice",
            message="Not available through this guardian link.",
            created_by=self.admin,
        )
        self.client.force_login(self.parent)

        response = self.client.get(reverse("communications:parent-announcements"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No announcements yet")
        self.assertNotContains(response, "Private family notice")

    def test_non_manager_cannot_manage_announcements_and_non_parent_cannot_read(self):
        workspace_url = reverse("communications:workspace", args=[self.school.pk])
        create_url = reverse("communications:create", args=[self.school.pk])
        self.client.force_login(self.teacher)

        self.assertEqual(self.client.get(workspace_url).status_code, 403)
        self.assertEqual(
            self.client.post(create_url, {"title": "Blocked", "message": "Blocked"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("communications:parent-announcements")).status_code,
            403,
        )
        self.assertFalse(Announcement.objects.exists())
