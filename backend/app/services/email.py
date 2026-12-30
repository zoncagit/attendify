import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from app.config import get_settings

logger = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email. Runs in a background task, so errors are logged."""
    s = get_settings()
    if not s.smtp_server:
        # Whoever runs the app can pass on codes and links from its log.
        logger.warning("SMTP is not configured. Email to %s: %s\n%s", to, subject, body)
        return

    msg = EmailMessage()
    msg["From"] = formataddr((s.email_from_name, s.email_from or s.smtp_user))
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_server, s.smtp_port, timeout=15) as server:
            server.starttls()
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password.get_secret_value())
            server.send_message(msg)
    except (OSError, smtplib.SMTPException):
        logger.exception("Could not send email")
