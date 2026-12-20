"""Environment-aware security configuration, constant-time token verification, and password policy."""

from __future__ import annotations

import hmac
import os
from typing import Optional

_PLACEHOLDER_SECRETS = {
    "",
    "changeme",
    "change-me",
    "placeholder",
    "replace_me",
    "replace-with-secure-token",
    "your-token-here",
    "secret",
}


def get_app_env() -> str:
    """Return normalized environment mode; defaults to 'production' (fail-closed)."""
    raw = os.getenv("CONTEXT_WAR_ENV", "production").strip().lower()
    if raw in {"development", "dev", "test"}:
        return "development" if raw == "dev" else raw
    return "production"


def is_development() -> bool:
    return get_app_env() in {"development", "test"}


def is_production() -> bool:
    return not is_development()


def allow_dev_token_exposure() -> bool:
    """Dev token response shortcuts require explicit dev mode AND explicit opt-in flag."""
    if not is_development():
        return False
    return os.getenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "false").strip().lower() == "true"


def is_valid_configured_secret(secret: Optional[str]) -> bool:
    if not secret:
        return False
    cleaned = secret.strip()
    if len(cleaned) < 6:
        return False
    return cleaned.lower() not in _PLACEHOLDER_SECRETS


def verify_secret_header(provided: Optional[str], env_var: str) -> tuple[bool, bool]:
    """Validate a header token against an env var using constant-time comparison.

    Returns (is_configured, is_valid).
    """
    expected = (os.getenv(env_var) or "").strip()
    if not is_valid_configured_secret(expected):
        return False, False
    candidate = (provided or "").strip()
    if not candidate:
        return True, False
    return True, hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def validate_password_strength(password: str) -> str:
    """Enforce consistent password complexity across registration, invites, and resets."""
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    if password != password.strip():
        raise ValueError("Password must not start or end with whitespace.")
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValueError("Password must contain at least one letter and one number.")
    return password


def validate_production_startup_fatal() -> list[str]:
    """Return mandatory security errors that must block production startup (never echoes secret values)."""
    if not is_production():
        return []
    errors: list[str] = []
    if not is_valid_configured_secret(os.getenv("CONTEXT_WAR_AUDIT_TOKEN")):
        errors.append("CONTEXT_WAR_AUDIT_TOKEN is missing, too short, or uses a placeholder value.")
    if not is_valid_configured_secret(os.getenv("CONTEXT_WAR_ADMIN_TOKEN")):
        errors.append("CONTEXT_WAR_ADMIN_TOKEN is missing, too short, or uses a placeholder value.")
    if os.getenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "false").strip().lower() == "true":
        errors.append("CONTEXT_WAR_EXPOSE_DEV_TOKENS must not be enabled in production.")
    raw_origins = (os.getenv("CONTEXT_WAR_ALLOWED_ORIGINS") or "").strip()
    if raw_origins:
        for item in raw_origins.split(","):
            origin = item.strip()
            if not origin:
                continue
            if origin == "*":
                errors.append("CONTEXT_WAR_ALLOWED_ORIGINS must not contain wildcard '*'.")
            elif not (origin.startswith("http://") or origin.startswith("https://")):
                errors.append("CONTEXT_WAR_ALLOWED_ORIGINS contains an invalid origin scheme.")
    return errors


def should_enforce_strict_startup() -> bool:
    """Enforce fatal startup validation in production unless explicitly disabled for tests."""
    if not is_production():
        return False
    return os.getenv("CONTEXT_WAR_STRICT_STARTUP", "true").strip().lower() == "true"


def validate_production_security_config() -> list[str]:
    """Return non-fatal operational warnings in production (no secret values)."""
    if not is_production():
        return []
    warnings: list[str] = []
    if not get_allowed_cors_origins():
        warnings.append("CONTEXT_WAR_ALLOWED_ORIGINS is empty in production; cross-origin browser requests are disabled.")
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")):
        warnings.append("No LLM API key configured; extraction will use deterministic NLP fallback.")
    if not (os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM")):
        warnings.append("SMTP is not configured; email verification and password reset delivery are unavailable.")
    return warnings


def should_enable_hsts() -> bool:
    """Emit HSTS only in production when HTTPS is explicitly guaranteed by deployment config."""
    if not is_production():
        return False
    return os.getenv("CONTEXT_WAR_ENABLE_HSTS", "false").strip().lower() == "true"


def get_allowed_cors_origins() -> list[str]:
    """Parse comma-separated CONTEXT_WAR_ALLOWED_ORIGINS safely.

    In development, defaults to local localhost origins.
    In production, never silently falls back to wildcard '*'.
    """
    raw = (os.getenv("CONTEXT_WAR_ALLOWED_ORIGINS") or "").strip()
    if raw:
        origins: list[str] = []
        for item in raw.split(","):
            origin = item.strip().rstrip("/")
            if not origin or origin == "*":
                continue
            if origin.startswith("http://") or origin.startswith("https://"):
                origins.append(origin)
        return origins
    if is_development():
        return ["http://127.0.0.1:8000", "http://localhost:8000"]
    return []
