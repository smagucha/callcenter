"""Set-password invite links. A new user is created without a password and is emailed a link to choose one."""
import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

logger = logging.getLogger(__name__)


def invite_link(user):
    """settings.py needs FRONTEND_URL, e.g. "https://callcentre.example.go.ke".
    The token is single use (it stops working once the password is set) and expires after
    PASSWORD_RESET_TIMEOUT seconds (Django's default is 3 days)."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.FRONTEND_URL.rstrip('/')}/set-password?uid={uid}&token={token}"


def send_invite(user):
    """Email the set-password link. Returns True if the email was handed to the mail server."""
    days = max(getattr(settings, "PASSWORD_RESET_TIMEOUT", 259200) // 86400, 1)
    body = (
        f"Hello {user.first_name},\n\n"
        f"An account has been created for you on the Farmer Call Centre system "
        f"(role: {user.get_role_display()}).\n\n"
        f"Choose your password here:\n{invite_link(user)}\n\n"
        f"The link works once and expires in {days} days. If it has expired, ask a system "
        f"administrator to send you a new one.\n"
    )
    try:
        send_mail(
            "Your Farmer Call Centre account",
            body,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
        return True
    except Exception:
        logger.exception("Could not send the invite email to %s", user.email)
        return False
