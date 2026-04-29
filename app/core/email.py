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


async def send_invite_email(to_email: str, full_name: str, accept_link: str) -> None:
    message = MIMEMultipart("alternative")
    message["Subject"] = "You're invited to SpineXR"
    message["From"] = settings.EMAIL_FROM
    message["To"] = to_email

    plain = (
        f"Hello {full_name},\n\n"
        "You have been invited to join SpineXR — a clinical decision support platform "
        "for spine X-ray AI assistance.\n\n"
        "Click the link below to set your password and activate your account "
        "(valid for 7 days):\n\n"
        f"{accept_link}\n\n"
        "If you were not expecting this invitation, please ignore this email.\n\n"
        "— SpineXR Team"
    )

    html = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; color: #333;">
  <p>Hello {full_name},</p>
  <p>You have been invited to join <strong>SpineXR</strong> — a clinical decision
     support platform for spine X-ray AI assistance.</p>
  <p>Click the link below to set your password and activate your account
     (valid for <strong>7 days</strong>):</p>
  <p><a href="{accept_link}">{accept_link}</a></p>
  <p>If you were not expecting this invitation, please ignore this email.</p>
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
    logger.info("invite email sent to %s", to_email)
