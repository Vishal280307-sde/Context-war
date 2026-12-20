-- Context War PostgreSQL Migration 001: Baseline Schema
-- Mirrors backend/db.py SQLite v1 tables with PostgreSQL types, constraints, and foreign keys.

CREATE TABLE IF NOT EXISTS cases (
    id BIGSERIAL PRIMARY KEY,
    case_id TEXT NOT NULL,
    question TEXT NOT NULL,
    decision TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    doc_count INTEGER NOT NULL,
    analysis_json TEXT NOT NULL,
    documents_json TEXT NOT NULL,
    owner_user_id BIGINT,
    org_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS organizations (
    id BIGSERIAL PRIMARY KEY,
    org_uid TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    official_email TEXT UNIQUE NOT NULL,
    org_type TEXT NOT NULL,
    contact_phone TEXT,
    verification_status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION',
    verification_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    user_uid TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    account_type TEXT NOT NULL,
    role TEXT NOT NULL,
    org_id BIGINT REFERENCES organizations(id),
    institution TEXT,
    designation TEXT,
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sessions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    access_hash TEXT UNIQUE NOT NULL,
    refresh_hash TEXT UNIQUE NOT NULL,
    access_expires_at DOUBLE PRECISION NOT NULL,
    refresh_expires_at DOUBLE PRECISION NOT NULL,
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS verification_tokens (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    purpose TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    used BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS auth_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT,
    org_id BIGINT,
    event TEXT NOT NULL,
    detail TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS library_documents (
    id BIGSERIAL PRIMARY KEY,
    owner_user_id BIGINT NOT NULL,
    doc_code TEXT NOT NULL,
    name TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    category TEXT NOT NULL,
    file_type TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    content_hash TEXT NOT NULL,
    storage_rel_path TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'Unverified',
    extracted_text TEXT NOT NULL DEFAULT '',
    extraction_status TEXT NOT NULL DEFAULT 'pending',
    detected_category TEXT NOT NULL DEFAULT 'Unknown / Unclassified',
    extraction_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    status TEXT NOT NULL,
    decision TEXT,
    error_category TEXT,
    error_message TEXT,
    extraction_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    resolution_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    evaluation_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    optimization_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    total_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS decision_runs (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT UNIQUE NOT NULL,
    case_id TEXT NOT NULL,
    parent_request_id TEXT,
    question TEXT NOT NULL,
    documents_json TEXT NOT NULL,
    doc_hashes_json TEXT NOT NULL,
    extraction_schema_version TEXT NOT NULL,
    extraction_model TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    policy_resolution_version TEXT NOT NULL,
    decision TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    analysis_json TEXT NOT NULL,
    timings_json TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_library_owner ON library_documents(owner_user_id);
CREATE INDEX IF NOT EXISTS idx_library_owner_hash ON library_documents(owner_user_id, content_hash);
