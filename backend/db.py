"""Centralized SQLite configuration, connection hardening, versioned migrations, and diagnostics."""

from __future__ import annotations

import os
import random
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "context_war.db"

BUSY_TIMEOUT_MS = int(os.getenv("CONTEXT_WAR_DB_BUSY_TIMEOUT_MS", "5000"))
CONNECT_TIMEOUT_S = float(os.getenv("CONTEXT_WAR_DB_CONNECT_TIMEOUT_S", "10.0"))

_INIT_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[str] = set()


def get_db_path() -> Path:
    """Resolve the configured SQLite database path consistently."""
    raw = (os.getenv("CONTEXT_WAR_DB_PATH") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (PROJECT_ROOT / p).resolve()
        else:
            p = p.resolve()
        return p
    return DEFAULT_DB_PATH.resolve()


# Backward-compatible module attribute
DB_PATH = get_db_path()


def _apply_connection_pragmas(conn: sqlite3.Connection) -> None:
    """Apply conservative per-connection reliability and integrity pragmas."""
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA synchronous = NORMAL")


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migration_v1_baseline(conn: sqlite3.Connection) -> None:
    """Baseline schema covering all existing Context War tables + safe legacy column adoption."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            question TEXT NOT NULL,
            decision TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            doc_count INTEGER NOT NULL,
            analysis_json TEXT NOT NULL,
            documents_json TEXT NOT NULL,
            owner_user_id INTEGER,
            org_id INTEGER,
            created_at TEXT NOT NULL
        );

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

        CREATE TABLE IF NOT EXISTS library_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_user_id INTEGER NOT NULL,
            doc_code TEXT NOT NULL,
            name TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            category TEXT NOT NULL,
            file_type TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            storage_rel_path TEXT NOT NULL,
            verification_status TEXT NOT NULL DEFAULT 'Unverified',
            extracted_text TEXT NOT NULL DEFAULT '',
            extraction_status TEXT NOT NULL DEFAULT 'pending',
            detected_category TEXT NOT NULL DEFAULT 'Unknown / Unclassified',
            extraction_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS telemetry_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            status TEXT NOT NULL,
            decision TEXT,
            error_category TEXT,
            error_message TEXT,
            extraction_ms REAL NOT NULL DEFAULT 0,
            resolution_ms REAL NOT NULL DEFAULT 0,
            evaluation_ms REAL NOT NULL DEFAULT 0,
            optimization_ms REAL NOT NULL DEFAULT 0,
            total_ms REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS decision_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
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
            created_at TEXT NOT NULL
        );
        """
    )

    # Non-destructive adoption of legacy pre-migration databases
    case_cols = _table_columns(conn, "cases")
    if "owner_user_id" not in case_cols:
        conn.execute("ALTER TABLE cases ADD COLUMN owner_user_id INTEGER")
    if "org_id" not in case_cols:
        conn.execute("ALTER TABLE cases ADD COLUMN org_id INTEGER")

    lib_cols = _table_columns(conn, "library_documents")
    if "extraction_status" not in lib_cols:
        conn.execute(
            "ALTER TABLE library_documents ADD COLUMN extraction_status TEXT NOT NULL DEFAULT 'pending'"
        )
    if "detected_category" not in lib_cols:
        conn.execute(
            "ALTER TABLE library_documents ADD COLUMN detected_category TEXT NOT NULL DEFAULT 'Unknown / Unclassified'"
        )
    if "extraction_json" not in lib_cols:
        conn.execute(
            "ALTER TABLE library_documents ADD COLUMN extraction_json TEXT NOT NULL DEFAULT '{}'"
        )

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_library_owner ON library_documents(owner_user_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_library_owner_hash ON library_documents(owner_user_id, content_hash)"
    )


def _migration_v2_query_indexes(conn: sqlite3.Connection) -> None:
    """Add non-destructive indexes aligned with actual Context War query patterns."""
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cases_case_id ON cases(case_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cases_scope ON cases(owner_user_id, org_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_decision_runs_case_id ON decision_runs(case_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_telemetry_created_at ON telemetry_events(created_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)"
    )


MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Connection], None]]] = [
    (1, "baseline_schema", _migration_v1_baseline),
    (2, "query_pattern_indexes", _migration_v2_query_indexes),
]
LATEST_SCHEMA_VERSION = MIGRATIONS[-1][0]


def run_migrations(conn: sqlite3.Connection) -> int:
    """Execute pending versioned migrations deterministically under BEGIN IMMEDIATE lock."""
    # Ensure schema_migrations table exists first, then serialize across processes via BEGIN IMMEDIATE.
    conn.execute("COMMIT" if conn.in_transaction else "SELECT 1")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        rows = conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version ASC"
        ).fetchall()
        applied = {int(r[0]) for r in rows}

        if applied and max(applied) > LATEST_SCHEMA_VERSION:
            raise RuntimeError(
                f"Unsupported database schema version {max(applied)} "
                f"(maximum supported by this build is {LATEST_SCHEMA_VERSION})."
            )

        for version, name, fn in MIGRATIONS:
            if version in applied:
                continue
            now = datetime.now(timezone.utc).isoformat()
            fn(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (version, name, now),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return LATEST_SCHEMA_VERSION


def _ensure_wal_mode(conn: sqlite3.Connection, max_attempts: int = 8) -> str:
    """Switch SQLite journal_mode to WAL with bounded backoff on transient lock contention."""
    for attempt in range(max_attempts):
        try:
            cur_row = conn.execute("PRAGMA journal_mode").fetchone()
            cur_mode = str(cur_row[0]).lower() if cur_row else ""
            if cur_mode in {"wal", "memory"}:
                return cur_mode
            mode_row = conn.execute("PRAGMA journal_mode = WAL").fetchone()
            mode = str(mode_row[0]).lower() if mode_row else ""
            if mode in {"wal", "memory"}:
                return mode
            raise RuntimeError(f"Unexpected SQLite journal_mode: {mode!r}")
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if ("locked" in msg or "busy" in msg) and attempt + 1 < max_attempts:
                delay = min(0.25, 0.02 * (2**attempt)) + random.uniform(0.0, 0.02)
                time.sleep(delay)
                continue
            raise
    raise RuntimeError("Failed to enable SQLite WAL mode after bounded retries.")


def initialize_database(db_path: Optional[Path] = None) -> Path:
    """Ensure DB directory exists, enable WAL mode, and apply pending migrations once per path."""
    target = (db_path or get_db_path()).resolve()
    key = str(target)
    with _INIT_LOCK:
        if key in _INITIALIZED_PATHS and target.exists():
            return target
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(key, timeout=CONNECT_TIMEOUT_S)
            try:
                _apply_connection_pragmas(conn)
                _ensure_wal_mode(conn)
                run_migrations(conn)
            finally:
                conn.close()
        except Exception as exc:
            raise RuntimeError(f"Failed to initialize SQLite database: {exc}") from exc
        _INITIALIZED_PATHS.add(key)
    return target


def reset_init_cache(db_path: Optional[Path] = None) -> None:
    """Clear initialization cache (intended for isolated pytest fixtures)."""
    with _INIT_LOCK:
        if db_path is None:
            _INITIALIZED_PATHS.clear()
        else:
            _INITIALIZED_PATHS.discard(str(db_path.resolve()))


def connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a new thread-safe SQLite connection with hardened pragmas and row factory."""
    target = initialize_database(db_path)
    conn = sqlite3.connect(str(target), timeout=CONNECT_TIMEOUT_S)
    conn.row_factory = sqlite3.Row
    _apply_connection_pragmas(conn)
    return conn


def checkpoint_wal(mode: str = "PASSIVE", db_path: Optional[Path] = None) -> dict[str, Any]:
    """Run a SQLite WAL checkpoint safely."""
    allowed = {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}
    norm = mode.strip().upper()
    if norm not in allowed:
        raise ValueError(f"Unsupported WAL checkpoint mode: {mode}")
    conn = connect(db_path)
    try:
        row = conn.execute(f"PRAGMA wal_checkpoint({norm})").fetchone()
        return {
            "mode": norm,
            "busy": int(row[0]) if row else 0,
            "log_frames": int(row[1]) if row else 0,
            "checkpointed_frames": int(row[2]) if row else 0,
        }
    finally:
        conn.close()


def get_db_diagnostics(
    deep_integrity: bool = False, db_path: Optional[Path] = None
) -> dict[str, Any]:
    """Return internal database diagnostics without exposing absolute filesystem paths."""
    target = (db_path or get_db_path()).resolve()
    try:
        conn = connect(target)
        try:
            conn.execute("SELECT 1").fetchone()
            jm_row = conn.execute("PRAGMA journal_mode").fetchone()
            fk_row = conn.execute("PRAGMA foreign_keys").fetchone()
            bt_row = conn.execute("PRAGMA busy_timeout").fetchone()
            sv_row = conn.execute(
                "SELECT MAX(version) FROM schema_migrations"
            ).fetchone()
            integrity = None
            if deep_integrity:
                ic_row = conn.execute("PRAGMA integrity_check").fetchone()
                integrity = str(ic_row[0]) if ic_row else "unknown"
        finally:
            conn.close()

        wal_file = Path(f"{target}-wal")
        result: dict[str, Any] = {
            "status": "ok",
            "accessible": True,
            "schema_version": int(sv_row[0]) if sv_row and sv_row[0] is not None else 0,
            "latest_schema_version": LATEST_SCHEMA_VERSION,
            "journal_mode": str(jm_row[0]).lower() if jm_row else "unknown",
            "foreign_keys": bool(fk_row[0]) if fk_row else False,
            "busy_timeout_ms": int(bt_row[0]) if bt_row else 0,
            "db_size_bytes": target.stat().st_size if target.exists() else 0,
            "wal_size_bytes": wal_file.stat().st_size if wal_file.exists() else 0,
        }
        if deep_integrity:
            result["integrity_check"] = integrity
        return result
    except Exception as exc:
        return {
            "status": "error",
            "accessible": False,
            "error": type(exc).__name__,
        }
