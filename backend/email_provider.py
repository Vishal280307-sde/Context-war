"""Email delivery provider interface for verification and password reset workflows."""

from __future__ import annotations

import os
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

from fastapi import HTTPException

from .security_config import is_development


class EmailProvider(ABC):
    @abstractmethod
    def send_verification_email(self, recipient: str, token: str) -> None:
        """Deliver an email verification token to the user."""

    @abstractmethod
    def send_password_reset_email(self, recipient: str, token: str) -> None:
        """Deliver a password reset token to the user."""


class SMTPEmailProvider(EmailProvider):
    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.sender = sender

    def _send(self, recipient: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=10) as client:
            client.starttls()
            if self.user and self.password:
                client.login(self.user, self.password)
            client.send_message(msg)

    def send_verification_email(self, recipient: str, token: str) -> None:
        self._send(
            recipient,
            "Context War — Verify Your Email Address",
            f"Your Context War email verification token is:\n\n{token}\n\nThis token expires in 24 hours.",
        )

    def send_password_reset_email(self, recipient: str, token: str) -> None:
        self._send(
            recipient,
            "Context War — Password Reset Request",
            f"Use this single-use token to reset your Context War password:\n\n{token}\n\nThis token expires in 30 minutes.",
        )


class DevNoOpEmailProvider(EmailProvider):
    """Explicit local-development-only provider when no SMTP server is configured."""

    def send_verification_email(self, recipient: str, token: str) -> None:
        return

    def send_password_reset_email(self, recipient: str, token: str) -> None:
        return


def get_email_provider() -> EmailProvider:
    host = (os.getenv("SMTP_HOST") or "").strip()
    sender = (os.getenv("SMTP_FROM") or "").strip()
    if host and sender:
        port = int(os.getenv("SMTP_PORT", "587"))
        user = (os.getenv("SMTP_USER") or "").strip()
        password = os.getenv("SMTP_PASSWORD") or ""
        return SMTPEmailProvider(host=host, port=port, user=user, password=password, sender=sender)

    if is_development():
        return DevNoOpEmailProvider()

    raise HTTPException(
        status_code=503,
        detail="Email delivery service is not configured for production.",
    )
