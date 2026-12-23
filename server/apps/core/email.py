import logging

import resend
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)


def send_branded_email(to_email, subject, template, context, reply_to=None):
    """Render `template` (extending email/_base.html) and send it via
    Resend's HTTP API, falling back to SMTP when RESEND_API_KEY isn't set.
    `to_email` may be one address or a list; `reply_to` is an optional address."""
    recipients = [to_email] if isinstance(to_email, str) else list(to_email)
    context = {
        **context,
        "logo_url": f"{settings.FRONTEND_BASE_URL}/images/logo.png",
        "year": timezone.now().year,
    }
    html_content = render_to_string(template, context)
    plain_content = strip_tags(html_content)

    if getattr(settings, "RESEND_API_KEY", ""):
        try:
            resend.api_key = settings.RESEND_API_KEY
            resend.Emails.send({
                "from": settings.DEFAULT_FROM_EMAIL,
                "to": recipients,
                "subject": subject,
                "html": html_content,
                "text": plain_content,
                **({"reply_to": [reply_to]} if reply_to else {}),
            })
            return
        except Exception:
            logger.exception("Failed to send email (Resend API) to %s", recipients)
    else:
        try:
            message = EmailMultiAlternatives(
                subject=subject,
                body=plain_content,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=recipients,
                reply_to=[reply_to] if reply_to else None,
            )
            message.attach_alternative(html_content, "text/html")
            message.send(fail_silently=True)
        except Exception:
            logger.exception("Failed to send email (SMTP) to %s", recipients)
