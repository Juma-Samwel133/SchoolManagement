from django.core import mail
from django.contrib.sessions.models import Session
from django.test import Client, TestCase
from django.urls import reverse

from apps.auditlog.models import AuditLog

from .models import User


class AccountFlowTests(TestCase):
    def test_self_registration_cannot_assign_privileged_role(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "family-user",
                "first_name": "Family",
                "last_name": "Member",
                "email": "family@example.test",
                "password1": "StrongPass!452",
                "password2": "StrongPass!452",
                "role": "super_admin",
            },
        )

        user = User.objects.get(username="family-user")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(user.role, "parent")
        self.assertNotEqual(user.password, "StrongPass!452")
        self.assertTrue(user.check_password("StrongPass!452"))
        self.assertTrue(AuditLog.objects.filter(actor=user, action="create").exists())

    def test_login_logs_ip_and_rejects_external_next_redirect(self):
        user = User.objects.create_user(
            username="staff-user",
            email="staff@example.test",
            password="StrongPass!452",
            role="teacher",
        )

        response = self.client.post(
            reverse("accounts:login") + "?next=https://outside.example/",
            {"username": "staff-user", "password": "StrongPass!452"},
        )

        user.refresh_from_db()
        self.assertRedirects(response, reverse("dashboard:index"), fetch_redirect_response=False)
        self.assertEqual(user.last_login_ip, "127.0.0.1")
        self.assertTrue(AuditLog.objects.filter(actor=user, action="login").exists())

    def test_logout_requires_post_and_records_audit_event(self):
        user = User.objects.create_user(
            username="logout-user",
            email="logout@example.test",
            password="StrongPass!452",
        )
        self.client.force_login(user)

        get_response = self.client.get(reverse("accounts:logout"))
        post_response = self.client.post(reverse("accounts:logout"))

        self.assertEqual(get_response.status_code, 405)
        self.assertRedirects(post_response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertTrue(AuditLog.objects.filter(actor=user, action="logout").exists())

    def test_user_can_request_and_complete_email_verification(self):
        user = User.objects.create_user(
            username="verification-user",
            email="verify@example.test",
            password="StrongPass!452",
            role="parent",
        )
        self.client.force_login(user)
        profile_response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(profile_response.status_code, 200)
        self.assertContains(profile_response, "Send verification link")

        response = self.client.post(reverse("accounts:send_email_verification"))

        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("verify@example.test", mail.outbox[0].to)
        verification_url = mail.outbox[0].body.strip().splitlines()[-1]
        user.refresh_from_db()
        self.assertFalse(user.is_verified)

        response = self.client.get(verification_url)

        user.refresh_from_db()
        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        self.assertTrue(user.is_verified)
        self.assertTrue(AuditLog.objects.filter(actor=user, details="Verified email address").exists())

    def test_changing_profile_email_requires_reverification(self):
        user = User.objects.create_user(
            username="email-change-user",
            email="old@example.test",
            password="StrongPass!452",
            role="parent",
            is_verified=True,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("accounts:profile"),
            {
                "first_name": "Family",
                "last_name": "Member",
                "email": "new@example.test",
                "phone": "",
            },
        )

        user.refresh_from_db()
        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        self.assertEqual(user.email, "new@example.test")
        self.assertFalse(user.is_verified)

    def test_user_can_revoke_other_active_sessions_without_ending_current_session(self):
        user = User.objects.create_user(
            username="sessions-user",
            email="sessions@example.test",
            password="StrongPass!452",
            role="parent",
        )
        self.client.force_login(user)
        current_session_key = self.client.session.session_key
        other_client = Client()
        other_client.force_login(user)
        other_session_key = other_client.session.session_key
        sessions_response = self.client.get(reverse("accounts:active_sessions"))

        self.assertEqual(sessions_response.status_code, 200)
        self.assertContains(sessions_response, "This device")

        response = self.client.post(reverse("accounts:revoke_other_sessions"))

        self.assertRedirects(response, reverse("accounts:active_sessions"), fetch_redirect_response=False)
        self.assertTrue(Session.objects.filter(session_key=current_session_key).exists())
        self.assertFalse(Session.objects.filter(session_key=other_session_key).exists())
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)

    def test_invalid_email_verification_link_does_not_verify_account(self):
        user = User.objects.create_user(
            username="invalid-verification-user",
            email="invalid@example.test",
            password="StrongPass!452",
            role="parent",
        )

        response = self.client.get(reverse("accounts:verify_email", kwargs={"token": "invalid-token"}))

        user.refresh_from_db()
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertFalse(user.is_verified)
