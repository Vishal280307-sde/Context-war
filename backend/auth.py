"""Dual-Audience Authentication, Session Management, Organization Verification & RBAC."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .email_provider import get_email_provider
from .security_config import (
    allow_dev_token_exposure,
    is_production,
    validate_password_strength,
)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "context_war.db"

ACCESS_TTL_SECONDS = 3600  # 1 hour
REFRESH_TTL_SECONDS = 7 * 24 * 3600  # 7 days
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 60


class AccountType(str, Enum):
    INDIVIDUAL = "INDIVIDUAL"
    ORGANIZATION = "ORGANIZATION"


class OrgType(str, Enum):
    UNIVERSITY = "University"
    COLLEGE = "College"
    PLACEMENT_OFFICE = "Placement Office"
    EDUCATIONAL_INSTITUTION = "Educational Institution"
    ENTERPRISE = "Enterprise"
    OTHER = "Other"


class OrgVerificationStatus(str, Enum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"


class RoleType(str, Enum):
    INDIVIDUAL_USER = "INDIVIDUAL_USER"
    OWNER = "OWNER"
    ADMINISTRATOR = "ADMINISTRATOR"
    ANALYST = "ANALYST"
    VIEWER = "VIEWER"


# --- Pydantic Request Schemas ---

class IndividualRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=200)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)
    institution: Optional[str] = Field(default=None, max_length=160)
    designation: Optional[str] = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email address format")
        return cleaned

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class OrganizationRegisterRequest(BaseModel):
    organization_name: str = Field(..., min_length=2, max_length=160)
    official_email: str = Field(..., min_length=5, max_length=200)
    organization_type: OrgType = OrgType.UNIVERSITY
    administrator_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    contact_phone: Optional[str] = Field(default=None, max_length=40)

    @field_validator("official_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid organization email format")
        return cleaned

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=128)
    account_type: Optional[AccountType] = None


class VerifyTokenRequest(BaseModel):
    token: str = Field(..., min_length=8, max_length=256)


class PasswordResetRequestModel(BaseModel):
    email: str = Field(..., min_length=5, max_length=200)


class PasswordResetConfirmModel(BaseModel):
    token: str = Field(..., min_length=8, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    institution: Optional[str] = Field(default=None, max_length=160)
    designation: Optional[str] = Field(default=None, max_length=120)


class OrgVerifyActionRequest(BaseModel):
    status: Literal["VERIFIED", "REJECTED", "SUSPENDED", "PENDING_VERIFICATION"]
    reason: Optional[str] = Field(default=None, max_length=300)


class OrgMemberInviteRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=200)
    role: Literal["ADMINISTRATOR", "ANALYST", "VIEWER"]
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return validate_password_strength(v)


# --- Password Hashing (PBKDF2-HMAC-SHA256, 210,000 iterations) ---

def _hash_password(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210_000)
    return dk.hex(), salt.hex()


def _verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    dk_hex, _ = _hash_password(password, salt_hex)
    return hmac.compare_digest(dk_hex, stored_hash)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# --- Database Setup ---

def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS organizations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            org_uid TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            official_email TEXT UNIQUE NOT NULL,
            org_type TEXT NOT NULL,
            contact_phone TEXT,
            verification_status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION',
            verification_note TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_uid TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            account_type TEXT NOT NULL,
            role TEXT NOT NULL,
            org_id INTEGER,
            institution TEXT,
            designation TEXT,
            email_verified INTEGER NOT NULL DEFAULT 0,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            locked_until REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (org_id) REFERENCES organizations(id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            access_hash TEXT UNIQUE NOT NULL,
            refresh_hash TEXT UNIQUE NOT NULL,
            access_expires_at REAL NOT NULL,
            refresh_expires_at REAL NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS verification_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            purpose TEXT NOT NULL,
            token_hash TEXT UNIQUE NOT NULL,
            expires_at REAL NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS auth_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            org_id INTEGER,
            event TEXT NOT NULL,
            detail TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _log_auth_event(
    conn: sqlite3.Connection,
    event: str,
    user_id: Optional[int] = None,
    org_id: Optional[int] = None,
    detail: Optional[str] = None,
) -> None:
    conn.execute(
        "INSERT INTO auth_audit_logs (user_id, org_id, event, detail, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, org_id, event, detail, datetime.now(timezone.utc).isoformat()),
    )


def _issue_session(
    conn: sqlite3.Connection, user_id: int
) -> dict[str, Any]:
    raw_access = secrets.token_urlsafe(32)
    raw_refresh = secrets.token_urlsafe(32)
    now = time.time()
    conn.execute(
        """
        INSERT INTO sessions (user_id, access_hash, refresh_hash, access_expires_at, refresh_expires_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            _hash_token(raw_access),
            _hash_token(raw_refresh),
            now + ACCESS_TTL_SECONDS,
            now + REFRESH_TTL_SECONDS,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return {
        "access_token": raw_access,
        "refresh_token": raw_refresh,
        "expires_in": ACCESS_TTL_SECONDS,
    }


def _serialize_user(row: sqlite3.Row, org_row: Optional[sqlite3.Row] = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": row["id"],
        "user_uid": row["user_uid"],
        "email": row["email"],
        "full_name": row["full_name"],
        "account_type": row["account_type"],
        "role": row["role"],
        "org_id": row["org_id"],
        "institution": row["institution"],
        "designation": row["designation"],
        "email_verified": bool(row["email_verified"]),
        "created_at": row["created_at"],
    }
    if org_row is not None:
        data["organization"] = {
            "id": org_row["id"],
            "org_uid": org_row["org_uid"],
            "name": org_row["name"],
            "official_email": org_row["official_email"],
            "org_type": org_row["org_type"],
            "verification_status": org_row["verification_status"],
            "verification_note": org_row["verification_note"],
        }
    return data


# --- Core Auth Operations ---

def register_individual(req: IndividualRegisterRequest) -> dict[str, Any]:
    if req.password != req.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    email_provider = get_email_provider()
    conn = _get_conn()
    try:
        if conn.execute("SELECT id FROM users WHERE email = ?", (req.email,)).fetchone():
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        pw_hash, pw_salt = _hash_password(req.password)
        now_iso = datetime.now(timezone.utc).isoformat()
        user_uid = f"USR-{secrets.token_hex(4).upper()}"
        cur = conn.execute(
            """
            INSERT INTO users (
                user_uid, email, full_name, password_hash, password_salt,
                account_type, role, institution, designation, email_verified, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                user_uid,
                req.email,
                req.full_name.strip(),
                pw_hash,
                pw_salt,
                AccountType.INDIVIDUAL.value,
                RoleType.INDIVIDUAL_USER.value,
                req.institution,
                req.designation,
                now_iso,
            ),
        )
        user_id = cur.lastrowid
        raw_verify = secrets.token_urlsafe(32)
        conn.execute(
            "UPDATE verification_tokens SET used = 1 WHERE user_id = ? AND purpose = 'email_verify' AND used = 0",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO verification_tokens (user_id, purpose, token_hash, expires_at, created_at) VALUES (?, 'email_verify', ?, ?, ?)",
            (user_id, _hash_token(raw_verify), time.time() + 86400, now_iso),
        )
        email_provider.send_verification_email(req.email, raw_verify)
        _log_auth_event(conn, "INDIVIDUAL_REGISTERED", user_id=user_id, detail=user_uid)
        conn.commit()
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        payload: dict[str, Any] = {
            "user": _serialize_user(user_row),
            "email_verification_required": True,
            "message": "Registration successful. Verify your email before signing in.",
        }
        if allow_dev_token_exposure():
            payload["dev_verification_token"] = raw_verify
        return payload
    finally:
        conn.close()


def register_organization(req: OrganizationRegisterRequest) -> dict[str, Any]:
    email_provider = get_email_provider()
    conn = _get_conn()
    try:
        if conn.execute("SELECT id FROM users WHERE email = ?", (req.official_email,)).fetchone():
            raise HTTPException(status_code=409, detail="Email already registered.")
        if conn.execute("SELECT id FROM organizations WHERE official_email = ?", (req.official_email,)).fetchone():
            raise HTTPException(status_code=409, detail="Organization email already registered.")

        now_iso = datetime.now(timezone.utc).isoformat()
        org_uid = f"ORG-{secrets.token_hex(4).upper()}"
        org_cur = conn.execute(
            """
            INSERT INTO organizations (
                org_uid, name, official_email, org_type, contact_phone,
                verification_status, verification_note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                org_uid,
                req.organization_name.strip(),
                req.official_email,
                req.organization_type.value,
                req.contact_phone,
                OrgVerificationStatus.PENDING_VERIFICATION.value,
                "Awaiting independent administrator verification.",
                now_iso,
            ),
        )
        org_id = org_cur.lastrowid

        pw_hash, pw_salt = _hash_password(req.password)
        user_uid = f"USR-{secrets.token_hex(4).upper()}"
        u_cur = conn.execute(
            """
            INSERT INTO users (
                user_uid, email, full_name, password_hash, password_salt,
                account_type, role, org_id, institution, designation, email_verified, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Organization Owner', 0, ?)
            """,
            (
                user_uid,
                req.official_email,
                req.administrator_name.strip(),
                pw_hash,
                pw_salt,
                AccountType.ORGANIZATION.value,
                RoleType.OWNER.value,
                org_id,
                req.organization_name.strip(),
                now_iso,
            ),
        )
        user_id = u_cur.lastrowid
        raw_verify = secrets.token_urlsafe(32)
        conn.execute(
            "UPDATE verification_tokens SET used = 1 WHERE user_id = ? AND purpose = 'email_verify' AND used = 0",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO verification_tokens (user_id, purpose, token_hash, expires_at, created_at) VALUES (?, 'email_verify', ?, ?, ?)",
            (user_id, _hash_token(raw_verify), time.time() + 86400, now_iso),
        )
        email_provider.send_verification_email(req.official_email, raw_verify)
        _log_auth_event(conn, "ORGANIZATION_REGISTERED", user_id=user_id, org_id=org_id, detail=org_uid)
        conn.commit()
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        org_row = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
        payload: dict[str, Any] = {
            "user": _serialize_user(user_row, org_row),
            "organization_verification_status": OrgVerificationStatus.PENDING_VERIFICATION.value,
            "email_verification_required": True,
            "message": "Organization registered with status PENDING_VERIFICATION. Email verification and admin approval are required.",
        }
        if allow_dev_token_exposure():
            payload["dev_verification_token"] = raw_verify
        return payload
    finally:
        conn.close()


def verify_email_token(token: str) -> dict[str, Any]:
    conn = _get_conn()
    try:
        t_row = conn.execute(
            "SELECT * FROM verification_tokens WHERE token_hash = ? AND purpose = 'email_verify' AND used = 0",
            (_hash_token(token),),
        ).fetchone()
        if not t_row or t_row["expires_at"] < time.time():
            raise HTTPException(status_code=400, detail="Invalid or expired verification token.")
        conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (t_row["user_id"],))
        conn.execute("UPDATE verification_tokens SET used = 1 WHERE id = ?", (t_row["id"],))
        _log_auth_event(conn, "EMAIL_VERIFIED", user_id=t_row["user_id"])
        conn.commit()
        return {"verified": True, "message": "Email verified successfully."}
    finally:
        conn.close()


def login_user(req: LoginRequest, response: Response) -> dict[str, Any]:
    email = req.email.strip().lower()
    conn = _get_conn()
    try:
        user_row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user_row:
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        if req.account_type and user_row["account_type"] != req.account_type.value:
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password.",
            )

        now = time.time()
        if user_row["locked_until"] > now:
            wait_sec = int(user_row["locked_until"] - now) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Account temporarily locked due to failed attempts. Retry in {wait_sec}s.",
            )

        if not _verify_password(req.password, user_row["password_hash"], user_row["password_salt"]):
            attempts = int(user_row["failed_attempts"]) + 1
            locked_until = (now + LOCKOUT_SECONDS) if attempts >= MAX_LOGIN_ATTEMPTS else 0.0
            conn.execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                (0 if locked_until else attempts, locked_until, user_row["id"]),
            )
            _log_auth_event(conn, "LOGIN_FAILED", user_id=user_row["id"], org_id=user_row["org_id"])
            conn.commit()
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        if not user_row["email_verified"]:
            raise HTTPException(status_code=403, detail="Email address is not verified yet.")

        org_row = None
        if user_row["org_id"]:
            org_row = conn.execute("SELECT * FROM organizations WHERE id = ?", (user_row["org_id"],)).fetchone()
            if org_row and org_row["verification_status"] in ("REJECTED", "SUSPENDED"):
                raise HTTPException(
                    status_code=403,
                    detail=f"Organization access denied (status: {org_row['verification_status']}).",
                )

        conn.execute("UPDATE users SET failed_attempts = 0, locked_until = 0 WHERE id = ?", (user_row["id"],))
        tokens = _issue_session(conn, user_row["id"])
        _log_auth_event(conn, "LOGIN_SUCCESS", user_id=user_row["id"], org_id=user_row["org_id"])
        conn.commit()

        response.set_cookie(
            key="cw_access_token",
            value=tokens["access_token"],
            httponly=True,
            secure=is_production(),
            samesite="lax",
            max_age=ACCESS_TTL_SECONDS,
        )
        return {
            **tokens,
            "user": _serialize_user(user_row, org_row),
        }
    finally:
        conn.close()


def refresh_session(refresh_token: str, response: Response) -> dict[str, Any]:
    conn = _get_conn()
    try:
        sess = conn.execute(
            "SELECT * FROM sessions WHERE refresh_hash = ? AND revoked = 0",
            (_hash_token(refresh_token),),
        ).fetchone()
        if not sess or sess["refresh_expires_at"] < time.time():
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token.")
        # Rotate: revoke old session and issue fresh tokens
        conn.execute("UPDATE sessions SET revoked = 1 WHERE id = ?", (sess["id"],))
        tokens = _issue_session(conn, sess["user_id"])
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (sess["user_id"],)).fetchone()
        org_row = (
            conn.execute("SELECT * FROM organizations WHERE id = ?", (user_row["org_id"],)).fetchone()
            if user_row["org_id"]
            else None
        )
        _log_auth_event(conn, "SESSION_REFRESHED", user_id=user_row["id"], org_id=user_row["org_id"])
        conn.commit()
        response.set_cookie(
            key="cw_access_token",
            value=tokens["access_token"],
            httponly=True,
            secure=is_production(),
            samesite="lax",
            max_age=ACCESS_TTL_SECONDS,
        )
        return {**tokens, "user": _serialize_user(user_row, org_row)}
    finally:
        conn.close()


def logout_session(access_token: Optional[str], response: Response) -> dict[str, str]:
    if access_token:
        conn = _get_conn()
        try:
            conn.execute("UPDATE sessions SET revoked = 1 WHERE access_hash = ?", (_hash_token(access_token),))
            conn.commit()
        finally:
            conn.close()
    response.delete_cookie(
        "cw_access_token",
        httponly=True,
        secure=is_production(),
        samesite="lax",
    )
    return {"message": "Logged out and session invalidated."}


_RESET_RATE_BUCKETS: dict[str, list[float]] = {}
MAX_RESET_REQUESTS_PER_WINDOW = 5
RESET_WINDOW_SECONDS = 900  # 15 minutes


def request_password_reset(email: str) -> dict[str, Any]:
    cleaned = email.strip().lower()
    now = time.time()
    bucket = [t for t in _RESET_RATE_BUCKETS.get(cleaned, []) if t >= now - RESET_WINDOW_SECONDS]
    if len(bucket) >= MAX_RESET_REQUESTS_PER_WINDOW:
        raise HTTPException(
            status_code=429,
            detail="Too many password reset requests. Please try again later.",
        )
    bucket.append(now)
    _RESET_RATE_BUCKETS[cleaned] = bucket

    email_provider = get_email_provider()
    generic_msg = "If an account with that email exists, a password reset link has been sent."

    conn = _get_conn()
    try:
        user_row = conn.execute("SELECT id FROM users WHERE email = ?", (cleaned,)).fetchone()
        if not user_row:
            return {"message": generic_msg}
        raw_token = secrets.token_urlsafe(32)
        conn.execute(
            "UPDATE verification_tokens SET used = 1 WHERE user_id = ? AND purpose = 'password_reset' AND used = 0",
            (user_row["id"],),
        )
        conn.execute(
            "INSERT INTO verification_tokens (user_id, purpose, token_hash, expires_at, created_at) VALUES (?, 'password_reset', ?, ?, ?)",
            (user_row["id"], _hash_token(raw_token), now + 1800, datetime.now(timezone.utc).isoformat()),
        )
        email_provider.send_password_reset_email(cleaned, raw_token)
        _log_auth_event(conn, "PASSWORD_RESET_REQUESTED", user_id=user_row["id"])
        conn.commit()
        payload: dict[str, Any] = {"message": generic_msg}
        if allow_dev_token_exposure():
            payload["dev_reset_token"] = raw_token
        return payload
    finally:
        conn.close()


def confirm_password_reset(token: str, new_password: str) -> dict[str, str]:
    conn = _get_conn()
    try:
        t_row = conn.execute(
            "SELECT * FROM verification_tokens WHERE token_hash = ? AND purpose = 'password_reset' AND used = 0",
            (_hash_token(token),),
        ).fetchone()
        if not t_row or t_row["expires_at"] < time.time():
            raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
        pw_hash, pw_salt = _hash_password(new_password)
        conn.execute(
            "UPDATE users SET password_hash = ?, password_salt = ?, failed_attempts = 0, locked_until = 0 WHERE id = ?",
            (pw_hash, pw_salt, t_row["user_id"]),
        )
        conn.execute(
            "UPDATE verification_tokens SET used = 1 WHERE user_id = ? AND purpose = 'password_reset' AND used = 0",
            (t_row["user_id"],),
        )
        conn.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (t_row["user_id"],))
        _log_auth_event(conn, "PASSWORD_RESET_COMPLETED", user_id=t_row["user_id"])
        conn.commit()
        return {"message": "Password updated and existing sessions invalidated."}
    finally:
        conn.close()


def _extract_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return request.cookies.get("cw_access_token")


def get_optional_user(request: Request) -> Optional[dict[str, Any]]:
    raw_token = _extract_token_from_request(request)
    if not raw_token:
        return None
    conn = _get_conn()
    try:
        sess = conn.execute(
            "SELECT * FROM sessions WHERE access_hash = ? AND revoked = 0",
            (_hash_token(raw_token),),
        ).fetchone()
        if not sess or sess["access_expires_at"] < time.time():
            return None
        user_row = conn.execute("SELECT * FROM users WHERE id = ?", (sess["user_id"],)).fetchone()
        if not user_row:
            return None
        org_row = (
            conn.execute("SELECT * FROM organizations WHERE id = ?", (user_row["org_id"],)).fetchone()
            if user_row["org_id"]
            else None
        )
        return _serialize_user(user_row, org_row)
    finally:
        conn.close()


def require_authenticated_user(request: Request) -> dict[str, Any]:
    user = get_optional_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def require_roles(allowed_roles: set[str]):
    def _checker(user: dict[str, Any] = Depends(require_authenticated_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Insufficient permissions for role '{user['role']}'.",
            )
        return user

    return _checker
