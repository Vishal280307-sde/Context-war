"""Comprehensive security test suite for production hardening, token safety, audit fail-closed, and RBAC."""

from __future__ import annotations

import secrets
import time
from typing import Any

from fastapi.testclient import TestClient

from backend import auth as auth_mod
from backend import email_provider as email_mod
from backend.main import app
from backend.security_config import allow_dev_token_exposure, is_production

client = TestClient(app)


class _CapturingEmailProvider(email_mod.EmailProvider):
    def __init__(self) -> None:
        self.sent_verifications: list[tuple[str, str]] = []
        self.sent_resets: list[tuple[str, str]] = []

    def send_verification_email(self, recipient: str, token: str) -> None:
        self.sent_verifications.append((recipient, token))

    def send_password_reset_email(self, recipient: str, token: str) -> None:
        self.sent_resets.append((recipient, token))


def _uniq_email(prefix: str, domain: str = "example.edu") -> str:
    return f"{prefix}_{secrets.token_hex(4)}@{domain}"


def test_production_defaults_and_no_dev_token_exposure(monkeypatch):
    # Unset CONTEXT_WAR_ENV must default to production (fail-closed)
    monkeypatch.delenv("CONTEXT_WAR_ENV", raising=False)
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")
    assert is_production() is True
    assert allow_dev_token_exposure() is False

    # Production without SMTP fails closed instead of fabricating email delivery
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM", raising=False)
    fail_reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Prod Student",
            "email": _uniq_email("prod_nosmtp"),
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert fail_reg.status_code == 503

    # Production with EmailProvider configured sends token out-of-band and omits dev_verification_token
    cap = _CapturingEmailProvider()
    monkeypatch.setattr(auth_mod, "get_email_provider", lambda: cap)

    email = _uniq_email("prod_ok")
    ok_reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Prod Student",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert ok_reg.status_code == 200
    body = ok_reg.json()
    assert "dev_verification_token" not in body
    assert len(cap.sent_verifications) == 1
    assert cap.sent_verifications[0][0] == email

    # Organization registration also omits dev_verification_token in production
    org_email = _uniq_email("prod_org", "uni.edu")
    org_reg = client.post(
        "/api/auth/organization/register",
        json={
            "organization_name": "Secure University",
            "official_email": org_email,
            "organization_type": "University",
            "administrator_name": "Admin User",
            "password": "StrongPass123!",
        },
    )
    assert org_reg.status_code == 200
    assert "dev_verification_token" not in org_reg.json()


def test_weak_password_rejected():
    res = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Weak Pass",
            "email": _uniq_email("weak"),
            "password": "onlyletters",
            "confirm_password": "onlyletters",
        },
    )
    assert res.status_code == 422


def test_password_reset_security_enumeration_expiration_reuse_and_rate_limit(monkeypatch):
    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    cap = _CapturingEmailProvider()
    monkeypatch.setattr(auth_mod, "get_email_provider", lambda: cap)
    auth_mod._RESET_RATE_BUCKETS.clear()

    email = _uniq_email("resetsec")
    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Reset User",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert reg.status_code == 200
    verify_tok = cap.sent_verifications[0][1]
    assert client.post("/api/auth/verify-email", json={"token": verify_tok}).status_code == 200

    # Login to create an active session
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert login.status_code == 200
    old_access = login.json()["access_token"]
    # Production cookie must have Secure attribute
    assert "secure" in login.headers.get("set-cookie", "").lower()

    # Unknown vs known email return identical non-enumerating message and never leak token
    unknown_rst = client.post("/api/auth/password-reset/request", json={"email": _uniq_email("nobody")})
    known_rst_1 = client.post("/api/auth/password-reset/request", json={"email": email})
    assert unknown_rst.status_code == 200
    assert known_rst_1.status_code == 200
    assert unknown_rst.json() == known_rst_1.json()
    assert "dev_reset_token" not in known_rst_1.json()
    tok_1 = cap.sent_resets[0][1]

    # Requesting a second reset token invalidates the first unused token
    known_rst_2 = client.post("/api/auth/password-reset/request", json={"email": email})
    assert known_rst_2.status_code == 200
    tok_2 = cap.sent_resets[1][1]
    assert client.post("/api/auth/password-reset/confirm", json={"token": tok_1, "new_password": "NewStrong99!"}).status_code == 400

    # Expired token rejected
    conn = auth_mod._get_conn()
    try:
        conn.execute(
            "UPDATE verification_tokens SET expires_at = ? WHERE token_hash = ?",
            (time.time() - 10, auth_mod._hash_token(tok_2)),
        )
        conn.commit()
    finally:
        conn.close()
    assert client.post("/api/auth/password-reset/confirm", json={"token": tok_2, "new_password": "NewStrong99!"}).status_code == 400

    # Issue fresh token, confirm reset, verify old session invalidated & token cannot be reused
    known_rst_3 = client.post("/api/auth/password-reset/request", json={"email": email})
    assert known_rst_3.status_code == 200
    tok_3 = cap.sent_resets[2][1]
    ok_confirm = client.post("/api/auth/password-reset/confirm", json={"token": tok_3, "new_password": "NewStrong99!"})
    assert ok_confirm.status_code == 200
    # Reused token fails
    assert client.post("/api/auth/password-reset/confirm", json={"token": tok_3, "new_password": "AnotherStrong99!"}).status_code == 400
    # Old session is invalidated
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_access}"}).status_code == 401

    # Rate limit triggers on excessive reset requests
    auth_mod._RESET_RATE_BUCKETS.clear()
    rl_email = _uniq_email("rl_reset")
    for _ in range(5):
        assert client.post("/api/auth/password-reset/request", json={"email": rl_email}).status_code == 200
    assert client.post("/api/auth/password-reset/request", json={"email": rl_email}).status_code == 429


def test_audit_and_admin_endpoints_fail_closed_in_production(monkeypatch):
    # Ensure a case exists
    client.post(
        "/api/context-war",
        json={
            "case_id": "SEC-AUDIT-01",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0."},
                {"id": "D2", "text": "Asha has a CGPA of 7.5."},
            ],
        },
    )

    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")

    # Missing audit token -> 401 fail closed
    monkeypatch.delenv("CONTEXT_WAR_AUDIT_TOKEN", raising=False)
    assert client.get("/api/context-war/SEC-AUDIT-01/audit").status_code == 401
    assert client.get("/api/context-war/SEC-AUDIT-01/history").status_code == 401

    # Empty or placeholder audit token -> 401 fail closed
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "")
    assert client.get("/api/context-war/SEC-AUDIT-01/audit").status_code == 401
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "changeme")
    assert client.get("/api/context-war/SEC-AUDIT-01/audit", headers={"X-Audit-Token": "changeme"}).status_code == 401

    # Valid audit token -> 200, wrong audit token -> 401
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "prod-audit-secret-999")
    assert client.get("/api/context-war/SEC-AUDIT-01/audit", headers={"X-Audit-Token": "wrong"}).status_code == 401
    assert client.get("/api/context-war/SEC-AUDIT-01/audit", headers={"X-Audit-Token": "prod-audit-secret-999"}).status_code == 200

    # Admin org verification fails closed when CONTEXT_WAR_ADMIN_TOKEN is missing/empty
    monkeypatch.delenv("CONTEXT_WAR_ADMIN_TOKEN", raising=False)
    assert client.post("/api/auth/organization/ORG-NONE/verify", json={"status": "VERIFIED"}).status_code == 401
    monkeypatch.setenv("CONTEXT_WAR_ADMIN_TOKEN", "")
    assert client.post("/api/auth/organization/ORG-NONE/verify", json={"status": "VERIFIED"}).status_code == 401


def test_mass_assignment_and_login_enumeration_prevention(monkeypatch):
    monkeypatch.setenv("CONTEXT_WAR_ENV", "development")
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")

    email = _uniq_email("massassign")
    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Student User",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    client.post("/api/auth/verify-email", json={"token": reg.json()["dev_verification_token"]})

    # Wrong account_type does not reveal registered account type (401 generic)
    wrong_type = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass123!", "account_type": "ORGANIZATION"},
    )
    assert wrong_type.status_code == 401
    assert wrong_type.json()["detail"] == "Invalid email or password."

    # Valid login
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert login.status_code == 200
    tok = login.json()["access_token"]

    # Mass assignment of role/org_id rejected
    esc = client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {tok}"},
        json={"full_name": "Updated", "role": "OWNER"},
    )
    assert esc.status_code == 422
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()["user"]
    assert me["role"] == "INDIVIDUAL_USER"
