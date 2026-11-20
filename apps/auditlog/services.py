from .models import AuditLog


def record_audit_event(*, actor, action, request=None, model_name="", object_id="", details=""):
    ip_address = None
    user_agent = ""
    if request is not None:
        ip_address = request.META.get("REMOTE_ADDR")
        user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]

    return AuditLog.objects.create(
        actor=actor,
        action=action,
        model_name=model_name,
        object_id=str(object_id) if object_id else "",
        details=details,
        ip_address=ip_address,
        user_agent=user_agent,
    )
