"""FastAPI router for Dual-Audience Authentication, Organizations, and RBAC."""

from __future__ import annotations

import os
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel

from .auth import (
    IndividualRegisterRequest,
    LoginRequest,
    OrgMemberInviteRequest,
    OrgVerifyActionRequest,
    OrganizationRegisterRequest,
    PasswordResetConfirmModel,
    PasswordResetRequestModel,
    ProfileUpdateRequest,
    RoleType,
    VerifyTokenRequest,
    _extract_token_from_request,
    _get_conn,
    _hash_password,
    _log_auth_event,
    _serialize_user,
    confirm_password_reset,
    get_optional_user,
    login_user,
    logout_session,
    refresh_session,
    register_individual,
    register_organization,
    request_password_reset,
    require_authenticated_user,
    require_roles,
    verify_email_token,
)
from .security_config import verify_secret_header
from .storage import get_dashboard_summary

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class RefreshTokenBody(BaseModel):
    refresh_token: str


@router.post("/individual/register")
def individual_register_endpoint(req: IndividualRegisterRequest) -> dict[str, Any]:
    return register_individual(req)


@router.post("/organization/register")
def organization_register_endpoint(req: OrganizationRegisterRequest) -> dict[str, Any]:
    return register_organization(req)


@router.post("/verify-email")
def verify_email_endpoint(req: VerifyTokenRequest) -> dict[str, Any]:
    return verify_email_token(req.token)


@router.post("/login")
def login_endpoint(req: LoginRequest, response: Response) -> dict[str, Any]:
    return login_user(req, response)


@router.post("/refresh")
def refresh_endpoint(body: RefreshTokenBody, response: Response) -> dict[str, Any]:
    return refresh_session(body.refresh_token, response)


@router.post("/logout")
def logout_endpoint(request: Request, response: Response) -> dict[str, str]:
    token = _extract_token_from_request(request)
    return logout_session(token, response)


@router.post("/password-reset/request")
def password_reset_request_endpoint(req: PasswordResetRequestModel) -> dict[str, Any]:
    return request_password_reset(req.email)


@router.post("/password-reset/confirm")
def password_reset_confirm_endpoint(req: PasswordResetConfirmModel) -> dict[str, str]:
    return confirm_password_reset(req.token, req.new_password)


@router.get("/session")
def get_session_endpoint(request: Request) -> dict[str, Any]:
    """Return current session state without 401 noise for unauthenticated browsers."""
    user = get_optional_user(request)
    return {"authenticated": user is not None, "user": user}


@router.get("/me")
def get_me_endpoint(user: dict[str, Any] = Depends(require_authenticated_user)) -> dict[str, Any]:
    return {"user": user}


@router.patch("/me")
def update_me_endpoint(
    req: ProfileUpdateRequest,
    user: dict[str, Any] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    conn = _get_conn()
    try:
        if req.full_name is not None:
            conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (req.full_name.strip(), user["id"]))
        if req.institution is not None:
            conn.execute("UPDATE users SET institution = ? WHERE id = ?", (req.institution, user["id"]))
        if req.designation is not None:
            conn.execute("UPDATE users SET designation = ? WHERE id = ?", (req.designation, user["id"]))
        _log_auth_event(conn, "PROFILE_UPDATED", user_id=user["id"], org_id=user["org_id"])
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        org_row = (
            conn.execute("SELECT * FROM organizations WHERE id = ?", (row["org_id"],)).fetchone()
            if row["org_id"]
            else None
        )
        return {"user": _serialize_user(row, org_row)}
    finally:
        conn.close()


@router.post("/organization/{org_uid}/verify")
def verify_organization_endpoint(
    org_uid: str,
    req: OrgVerifyActionRequest,
    x_admin_token: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Independent administrator verification of an organization (fails closed without valid admin token)."""
    configured, valid = verify_secret_header(x_admin_token, "CONTEXT_WAR_ADMIN_TOKEN")
    if not configured or not valid:
        raise HTTPException(status_code=401, detail="Unauthorized organization verification attempt.")
    conn = _get_conn()
    try:
        org_row = conn.execute("SELECT * FROM organizations WHERE org_uid = ?", (org_uid,)).fetchone()
        if not org_row:
            raise HTTPException(status_code=404, detail="Organization not found.")
        conn.execute(
            "UPDATE organizations SET verification_status = ?, verification_note = ? WHERE id = ?",
            (req.status, req.reason or f"Updated to {req.status} by verifier.", org_row["id"]),
        )
        _log_auth_event(conn, f"ORG_{req.status}", org_id=org_row["id"], detail=req.reason)
        conn.commit()
        updated = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_row["id"],)).fetchone()
        return {
            "org_uid": updated["org_uid"],
            "name": updated["name"],
            "verification_status": updated["verification_status"],
            "verification_note": updated["verification_note"],
        }
    finally:
        conn.close()


@router.post("/organization/members")
def invite_org_member_endpoint(
    req: OrgMemberInviteRequest,
    user: dict[str, Any] = Depends(require_roles({RoleType.OWNER.value, RoleType.ADMINISTRATOR.value})),
) -> dict[str, Any]:
    if not user.get("org_id"):
        raise HTTPException(status_code=403, detail="User does not belong to an organization.")
    if req.role == RoleType.ADMINISTRATOR.value and user["role"] != RoleType.OWNER.value:
        raise HTTPException(status_code=403, detail="Only Organization Owners can add Administrators.")

    email = req.email.strip().lower()
    conn = _get_conn()
    try:
        if conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="Email already registered.")
        import secrets
        from datetime import datetime, timezone

        pw_hash, pw_salt = _hash_password(req.password)
        user_uid = f"USR-{secrets.token_hex(4).upper()}"
        now_iso = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO users (
                user_uid, email, full_name, password_hash, password_salt,
                account_type, role, org_id, email_verified, created_at
            ) VALUES (?, ?, ?, ?, ?, 'ORGANIZATION', ?, ?, 1, ?)
            """,
            (user_uid, email, req.full_name.strip(), pw_hash, pw_salt, req.role, user["org_id"], now_iso),
        )
        _log_auth_event(conn, "ORG_MEMBER_ADDED", user_id=user["id"], org_id=user["org_id"], detail=f"{email}:{req.role}")
        conn.commit()
        member = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {"member": _serialize_user(member)}
    finally:
        conn.close()


@router.get("/organization/overview")
def organization_overview_endpoint(
    user: dict[str, Any] = Depends(
        require_roles({
            RoleType.OWNER.value,
            RoleType.ADMINISTRATOR.value,
            RoleType.ANALYST.value,
            RoleType.VIEWER.value,
        })
    ),
) -> dict[str, Any]:
    org_id = user.get("org_id")
    if not org_id:
        raise HTTPException(status_code=403, detail="Not an organization account.")

    conn = _get_conn()
    try:
        org_row = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
        members_rows = conn.execute(
            "SELECT id, user_uid, email, full_name, role, email_verified, created_at FROM users WHERE org_id = ? ORDER BY id ASC",
            (org_id,),
        ).fetchall()
        logs_rows = conn.execute(
            "SELECT event, detail, created_at FROM auth_audit_logs WHERE org_id = ? ORDER BY id DESC LIMIT 20",
            (org_id,),
        ).fetchall()
    finally:
        conn.close()

    dashboard = get_dashboard_summary(limit=25, user=user)
    return {
        "organization": {
            "id": org_row["id"],
            "org_uid": org_row["org_uid"],
            "name": org_row["name"],
            "official_email": org_row["official_email"],
            "org_type": org_row["org_type"],
            "verification_status": org_row["verification_status"],
            "verification_note": org_row["verification_note"],
        },
        "current_role": user["role"],
        "members": [dict(m) for m in members_rows],
        "audit_logs": [dict(l) for l in logs_rows],
        "cases": dashboard["recent_cases"],
        "stats": dashboard["stats"],
    }
