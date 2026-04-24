"""
app/core/email.py

Async email sending via aiosmtplib.
"""

import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from app.config import settings

logger = logging.getLogger(__name__)


async def send_password_reset_email(to_email: str, reset_link: str) -> None:
    message = MIMEMultipart("alternative")
    message["Subject"] = "Reset your SpineXR password"
    message["From"] = settings.EMAIL_FROM
    message["To"] = to_email

    plain = (
        "Hello,\n\n"
        "You requested a password reset for your SpineXR account.\n\n"
        "Click the link below to reset your password (valid for 30 minutes):\n\n"
        f"{reset_link}\n\n"
        "If you did not request this, please ignore this email.\n\n"
        "— SpineXR Team"
    )

    html = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; color: #333;">
  <p>Hello,</p>
  <p>You requested a password reset for your SpineXR account.</p>
  <p>Click the link below to reset your password (valid for <strong>30 minutes</strong>):</p>
  <p><a href="{reset_link}">{reset_link}</a></p>
  <p>If you did not request this, please ignore this email.</p>
  <p>— SpineXR Team</p>
</body>
</html>"""

    message.attach(MIMEText(plain, "plain"))
    message.attach(MIMEText(html, "html"))

    smtp_kwargs: dict = {
        "hostname": settings.SMTP_HOST,
        "port": settings.SMTP_PORT,
        "start_tls": False,
    }
    if settings.SMTP_USER:
        smtp_kwargs["username"] = settings.SMTP_USER
    if settings.SMTP_PASSWORD:
        smtp_kwargs["password"] = settings.SMTP_PASSWORD

    await aiosmtplib.send(message, **smtp_kwargs)
    logger.info("password reset email sent to %s", to_email)
