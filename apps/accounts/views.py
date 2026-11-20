import logging
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.db import transaction
from django.core import signing
from django.core.mail import send_mail
from django.contrib.sessions.models import Session
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from apps.auditlog.services import record_audit_event

from .forms import AccountCreationForm, ProfileForm
from .models import User

logger = logging.getLogger(__name__)
EMAIL_VERIFICATION_SALT = "accounts.email-verification"
EMAIL_VERIFICATION_MAX_AGE = 60 * 60 * 24


class AuditedPasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        record_audit_event(
            actor=self.request.user,
            action="update",
            request=self.request,
            model_name="User",
            object_id=self.request.user.pk,
            details="Changed password",
        )
        return response


@require_http_methods(["GET", "POST"])
def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")

    form = AccountCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
        login(request, user)
        record_audit_event(actor=user, action="create", request=request, model_name="User", object_id=user.pk, details="Self-service account registration")
        messages.success(request, "Your account has been created.")
        return redirect("dashboard:index")

    return render(request, "accounts/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)
            user.last_login_ip = request.META.get("REMOTE_ADDR")
            user.save(update_fields=["last_login_ip"])
            record_audit_event(actor=user, action="login", request=request, model_name="User", object_id=user.pk)
            messages.success(request, f"Welcome back, {user.get_full_name() or user.username}.")
            next_url = request.GET.get("next", "")
            if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect("dashboard:index")

        messages.error(request, "Invalid username or password.")

    return render(request, "accounts/login.html")


@login_required
@require_http_methods(["POST"])
def logout_view(request):
    actor = request.user
    record_audit_event(actor=actor, action="logout", request=request, model_name="User", object_id=actor.pk)
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("accounts:login")


@login_required
@require_http_methods(["GET", "POST"])
def profile_view(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
        record_audit_event(actor=user, action="update", request=request, model_name="User", object_id=user.pk, details="Updated profile")
        messages.success(request, "Your profile has been updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form, "user": request.user})


@login_required
@require_http_methods(["POST"])
def send_email_verification_view(request):
    user = request.user
    if user.is_verified:
        messages.info(request, "Your email address is already verified.")
        return redirect("accounts:profile")
    if not user.email:
        messages.error(request, "Add an email address to your profile before verifying it.")
        return redirect("accounts:profile")

    token = signing.dumps(
        {"user_id": user.pk, "email": user.email},
        salt=EMAIL_VERIFICATION_SALT,
    )
    verification_url = request.build_absolute_uri(
        reverse("accounts:verify_email", kwargs={"token": token})
    )
    try:
        sent = send_mail(
            "Verify your SchoolHub email address",
            f"Hello {user.get_full_name() or user.username},\n\n"
            f"Verify your email address using this link within 24 hours:\n{verification_url}\n",
            None,
            [user.email],
            fail_silently=False,
        )
    except (OSError, SMTPException):
        logger.exception("Could not send email verification message for user %s", user.pk)
        messages.error(request, "We could not send the verification email. Please try again later.")
        return redirect("accounts:profile")
    if sent != 1:
        logger.error("Email verification message was not delivered for user %s", user.pk)
        messages.error(request, "We could not send the verification email. Please try again later.")
        return redirect("accounts:profile")

    record_audit_event(
        actor=user,
        action="update",
        request=request,
        model_name="User",
        object_id=user.pk,
        details="Requested email verification",
    )
    messages.success(request, f"A verification link was sent to {user.email}.")
    return redirect("accounts:profile")


@require_http_methods(["GET"])
def verify_email_view(request, token):
    try:
        payload = signing.loads(
            token,
            salt=EMAIL_VERIFICATION_SALT,
            max_age=EMAIL_VERIFICATION_MAX_AGE,
        )
    except signing.SignatureExpired:
        messages.error(request, "This verification link has expired. Request a new one from your profile.")
        return redirect("accounts:login")
    except signing.BadSignature:
        messages.error(request, "This verification link is invalid.")
        return redirect("accounts:login")

    user = get_object_or_404(
        User,
        pk=payload.get("user_id"),
        email=payload.get("email"),
        is_active=True,
    )
    if not user.is_verified:
        user.is_verified = True
        user.save(update_fields=["is_verified"])
        record_audit_event(
            actor=user,
            action="update",
            request=request,
            model_name="User",
            object_id=user.pk,
            details="Verified email address",
        )
        messages.success(request, "Your email address has been verified.")
    else:
        messages.info(request, "Your email address is already verified.")
    return redirect("accounts:profile" if request.user.is_authenticated else "accounts:login")


@login_required
def active_sessions_view(request):
    current_session_key = request.session.session_key
    active_sessions = []
    sessions = Session.objects.filter(expire_date__gt=timezone.now()).iterator()
    for session in sessions:
        session_data = session.get_decoded()
        if session_data.get("_auth_user_id") == str(request.user.pk):
            active_sessions.append(
                {
                    "is_current": session.session_key == current_session_key,
                    "expires_at": session.expire_date,
                }
            )
    return render(
        request,
        "accounts/active_sessions.html",
        {"active_sessions": active_sessions},
    )


@login_required
@require_http_methods(["POST"])
def revoke_other_sessions_view(request):
    current_session_key = request.session.session_key
    session_keys = []
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        session_data = session.get_decoded()
        if (
            session_data.get("_auth_user_id") == str(request.user.pk)
            and session.session_key != current_session_key
        ):
            session_keys.append(session.session_key)
    revoked_count = Session.objects.filter(session_key__in=session_keys).delete()[0]
    record_audit_event(
        actor=request.user,
        action="update",
        request=request,
        model_name="User",
        object_id=request.user.pk,
        details=f"Revoked {revoked_count} other active session(s)",
    )
    messages.success(request, f"Signed out {revoked_count} other active session(s).")
    return redirect("accounts:active_sessions")
