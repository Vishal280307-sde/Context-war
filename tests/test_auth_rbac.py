"""Automated Tests for Dual-Audience Auth, Org Verification, Session Security & RBAC."""

from __future__ import annotations

import secrets
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def _uniq_email(prefix: str, domain: str = "example.edu") -> str:
    return f"{prefix}_{secrets.token_hex(4)}@{domain}"


def test_individual_register_verify_login_refresh_reset_logout():
    email = _uniq_email("student")
    pw = "StrongPass123!"

    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Rohan Kulkarni",
            "email": email,
            "password": pw,
            "confirm_password": pw,
            "institution": "State Tech",
            "designation": "Student",
        },
    )
    assert reg.status_code == 200
    tok = reg.json()["dev_verification_token"]

    # Unverified login blocked
    unver = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert unver.status_code == 403

    # Verify email
    ver = client.post("/api/auth/verify-email", json={"token": tok})
    assert ver.status_code == 200

    # Login succeeds
    login = client.post("/api/auth/login", json={"email": email, "password": pw, "account_type": "INDIVIDUAL"})
    assert login.status_code == 200
    access = login.json()["access_token"]
    refresh = login.json()["refresh_token"]

    # /me works
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == email

    # Refresh token rotation
    ref = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert ref.status_code == 200
    new_access = ref.json()["access_token"]
    # Old refresh token cannot be reused
    assert client.post("/api/auth/refresh", json={"refresh_token": refresh}).status_code == 401

    # Logout invalidates session
    out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {new_access}"})
    assert out.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code == 401

    # Password reset flow
    rst_req = client.post("/api/auth/password-reset/request", json={"email": email})
    assert rst_req.status_code == 200
    rst_tok = rst_req.json()["dev_reset_token"]
    rst_ok = client.post("/api/auth/password-reset/confirm", json={"token": rst_tok, "new_password": "NewPassword999!"})
    assert rst_ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": "NewPassword999!"}).status_code == 200


def test_login_brute_force_lockout():
    email = _uniq_email("brute")
    reg = client.post(
        "/api/auth/individual/register",
        json={"full_name": "Test User", "email": email, "password": "Password123!", "confirm_password": "Password123!"},
    )
    client.post("/api/auth/verify-email", json={"token": reg.json()["dev_verification_token"]})
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!"})
        assert r.status_code == 401
    locked = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert locked.status_code == 429


def test_organization_verification_states_rbac_and_tenant_isolation(monkeypatch):
    org_email = _uniq_email("placement", "mit.edu")
    pw = "OrgPass123!"
    reg = client.post(
        "/api/auth/organization/register",
        json={
            "organization_name": "MIT Placement Office",
            "official_email": org_email,
            "organization_type": "Placement Office",
            "administrator_name": "Dr. Rao",
            "password": pw,
        },
    )
    assert reg.status_code == 200
    # Must NEVER auto-verify just because of .edu email
    assert reg.json()["organization_verification_status"] == "PENDING_VERIFICATION"
    org_uid = reg.json()["user"]["organization"]["org_uid"]

    client.post("/api/auth/verify-email", json={"token": reg.json()["dev_verification_token"]})
    login = client.post("/api/auth/login", json={"email": org_email, "password": pw, "account_type": "ORGANIZATION"})
    assert login.status_code == 200
    owner_tok = login.json()["access_token"]

    # Admin verifies org
    monkeypatch.setenv("CONTEXT_WAR_ADMIN_TOKEN", "adm-sec")
    assert client.post(f"/api/auth/organization/{org_uid}/verify", json={"status": "VERIFIED"}).status_code == 401
    v_ok = client.post(
        f"/api/auth/organization/{org_uid}/verify",
        headers={"X-Admin-Token": "adm-sec"},
        json={"status": "VERIFIED", "reason": "Accredited institution"},
    )
    assert v_ok.status_code == 200
    assert v_ok.json()["verification_status"] == "VERIFIED"

    # Owner invites a VIEWER
    viewer_email = _uniq_email("viewer", "mit.edu")
    inv = client.post(
        "/api/auth/organization/members",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"full_name": "Audit Viewer", "email": viewer_email, "role": "VIEWER", "password": "ViewerPass123!"},
    )
    assert inv.status_code == 200
    v_login = client.post("/api/auth/login", json={"email": viewer_email, "password": "ViewerPass123!"})
    viewer_tok = v_login.json()["access_token"]

    # VIEWER cannot analyze a new case (403)
    v_analyze = client.post(
        "/api/analyze",
        headers={"Authorization": f"Bearer {viewer_tok}"},
        json={
            "case_id": "ORG-BLOCK-01",
            "question": "Does Asha qualify for Nexa?",
            "documents": [{"id": "D1", "text": "Nexa requires CGPA >= 7.0."}, {"id": "D2", "text": "Asha has a CGPA of 7.5."}],
        },
    )
    assert v_analyze.status_code == 403

    # OWNER creates an org case
    o_analyze = client.post(
        "/api/analyze",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "case_id": "ORG-PRIVATE-01",
            "question": "Does Asha qualify for Nexa?",
            "documents": [{"id": "D1", "text": "Nexa requires CGPA >= 7.0."}, {"id": "D2", "text": "Asha has a CGPA of 7.5."}],
        },
    )
    assert o_analyze.status_code == 200
    org_cases = client.get("/api/cases", headers={"Authorization": f"Bearer {owner_tok}"}).json()["recent_cases"]
    org_record_id = org_cases[0]["id"]

    # Unauthenticated client CANNOT access org case (403)
    anon_client = TestClient(app)
    assert anon_client.get(f"/api/cases/{org_record_id}").status_code == 403
    assert anon_client.get("/api/context-war/ORG-PRIVATE-01/decision-dna").status_code == 403

    # Suspended org blocked from login
    client.post(
        f"/api/auth/organization/{org_uid}/verify",
        headers={"X-Admin-Token": "adm-sec"},
        json={"status": "SUSPENDED"},
    )
    assert client.post("/api/auth/login", json={"email": org_email, "password": pw}).status_code == 403
