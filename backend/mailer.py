"""Sends the sign-up and password links.

Settings come from .env: SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD and SMTP_FROM.
BUSINESSPULSE_EMAIL=console writes the message to the backend log instead, for a computer used
for development only: anyone who reads that log could use the link.
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

from dotenv import load_dotenv

from config import BASE_DIR

logger = logging.getLogger(__name__)


def mode() -> str | None:
    """'smtp', 'console', or None when email is not set up."""
    load_dotenv(BASE_DIR / ".env", override=False)
    if os.environ.get("BUSINESSPULSE_EMAIL", "").strip().lower() == "console":
        return "console"
    return "smtp" if os.environ.get("SMTP_HOST") else None


def link(page: str, token: str) -> str:
    """The token is after '#', which browsers do not send to servers or keep in their logs."""
    base = os.environ.get("BUSINESSPULSE_APP_URL", "http://localhost:3000").rstrip("/")
    return f"{base}/{page}#{token}"


def send(to: str, subject: str, text: str) -> None:
    """Never raises: a mail problem must not tell a visitor whether an account exists."""
    how = mode()
    if how == "console":
        # warning, so that it shows without extra log settings.
        logger.warning("EMAIL (console mode)\nTo: %s\nSubject: %s\n%s", to, subject, text)
        return
    if how is None:
        return
    message = EmailMessage()
    message["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER", "")
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
        with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            server.send_message(message)
    except (OSError, KeyError, ValueError, smtplib.SMTPException) as exc:
        logger.error("The email could not be sent: %s", type(exc).__name__)
