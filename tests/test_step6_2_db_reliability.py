"""Step 6.2 automated tests: SQLite hardening, migrations, concurrency, backup/restore, diagnostics."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.backup_restore import create_backup, restore_backup, verify_sqlite_integrity
from backend.db import (
    LATEST_SCHEMA_VERSION,
    checkpoint_wal,
    connect,
    get_db_diagnostics,
    initialize_database,
    reset_init_cache,
)
from backend.main import app


def test_connection_pragmas_and_wal_mode(tmp_path: Path) -> None:
    db_file = tmp_path / "hardened.db"
    reset_init_cache(db_file)
    conn = connect(db_file)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
    finally:
        conn.close()

    # Subsequent connection keeps per-connection pragmas enabled
    conn2 = connect(db_file)
    try:
        assert conn2.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn2.execute(
                "INSERT INTO sessions (user_id, access_hash, refresh_hash, access_expires_at, refresh_expires_at, created_at) "
                "VALUES (999999, 'a', 'b', 1.0, 2.0, '2026-01-01')"
            )
    finally:
        conn2.close()


def test_legacy_db_adoption_preserves_data_and_is_idempotent(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.db"
    # Simulate a pre-migration database missing owner_user_id and org_id on cases
    raw = sqlite3.connect(str(db_file))
    raw.execute(
        """
        CREATE TABLE cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            question TEXT NOT NULL,
            decision TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            doc_count INTEGER NOT NULL,
            analysis_json TEXT NOT NULL,
            documents_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    raw.execute(
        "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
        "VALUES ('LEGACY-1', 'Old Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
    )
    raw.commit()
    raw.close()

    reset_init_cache(db_file)
    initialize_database(db_file)
    # Repeated invocation must be a no-op
    initialize_database(db_file)

    conn = connect(db_file)
    try:
        row = conn.execute("SELECT case_id, decision, owner_user_id FROM cases WHERE case_id='LEGACY-1'").fetchone()
        assert row is not None
        assert row["decision"] == "eligible"
        assert row["owner_user_id"] is None
        ver = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        assert ver == LATEST_SCHEMA_VERSION
    finally:
        conn.close()


def test_unsupported_future_schema_version_rejected(tmp_path: Path) -> None:
    db_file = tmp_path / "future.db"
    raw = sqlite3.connect(str(db_file))
    raw.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    raw.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, 'future_mig', '2099-01-01T00:00:00Z')",
        (LATEST_SCHEMA_VERSION + 5,),
    )
    raw.commit()
    raw.close()

    reset_init_cache(db_file)
    with pytest.raises(RuntimeError, match="Unsupported database schema version"):
        initialize_database(db_file)


def test_concurrent_readers_writers_and_rollback(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent.db"
    reset_init_cache(db_file)
    initialize_database(db_file)

    errors: list[Exception] = []
    lock = threading.Lock()

    def write_case(idx: int) -> None:
        try:
            c = connect(db_file)
            try:
                c.execute(
                    "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
                    "VALUES (?, 'Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')",
                    (f"CONC-{idx}",),
                )
                c.commit()
            finally:
                c.close()
        except Exception as exc:
            with lock:
                errors.append(exc)

    def read_count(_: int) -> int:
        c = connect(db_file)
        try:
            return int(c.execute("SELECT COUNT(*) FROM cases").fetchone()[0])
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(write_case, i) for i in range(25)]
        readers = [pool.submit(read_count, i) for i in range(15)]
        for f in futs:
            f.result()
        for r in readers:
            assert r.result() >= 0

    assert not errors, f"Unexpected concurrency errors: {errors}"

    # Verify rollback leaves no partial record
    c = connect(db_file)
    try:
        try:
            c.execute(
                "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
                "VALUES ('ROLLBACK-1', 'Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
            )
            raise RuntimeError("Simulated mid-transaction failure")
        except RuntimeError:
            c.rollback()
        assert c.execute("SELECT COUNT(*) FROM cases WHERE case_id='ROLLBACK-1'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 25
    finally:
        c.close()

    cp = checkpoint_wal("PASSIVE", db_path=db_file)
    assert cp["mode"] == "PASSIVE"


def test_online_backup_restore_and_corrupt_rejection(tmp_path: Path) -> None:
    src_db = tmp_path / "src.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"
    reset_init_cache(src_db)

    c = connect(src_db)
    try:
        c.execute(
            "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
            "VALUES ('BK-001', 'Eligible?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
        )
        c.commit()
        # Keep src connection open to prove online backup safety
        res = create_backup(source_db=src_db, backup_dir=backup_dir)
    finally:
        c.close()

    assert res["status"] == "ok"
    assert res["integrity_check"] == "ok"
    backup_file = backup_dir / res["backup_file"]
    assert backup_file.is_file()

    # Restore into separate target DB
    r_res = restore_backup(backup_file, restored_db)
    assert r_res["status"] == "ok"
    rc = connect(restored_db)
    try:
        row = rc.execute("SELECT case_id, decision FROM cases WHERE case_id='BK-001'").fetchone()
        assert row is not None and row["decision"] == "eligible"
    finally:
        rc.close()

    # Corrupt backup must be rejected
    bad_file = tmp_path / "corrupt.db"
    bad_file.write_bytes(b"NOT A VALID SQLITE DATABASE FILE" * 20)
    ok, _ = verify_sqlite_integrity(bad_file)
    assert not ok
    with pytest.raises(ValueError, match="corrupt or invalid backup"):
        restore_backup(bad_file, tmp_path / "should_not_exist.db")
    assert not (tmp_path / "should_not_exist.db").exists()


def test_db_diagnostics_and_health_endpoint_no_path_leak(tmp_path: Path) -> None:
    db_file = tmp_path / "diag.db"
    reset_init_cache(db_file)
    diag = get_db_diagnostics(deep_integrity=True, db_path=db_file)
    assert diag["status"] == "ok"
    assert diag["accessible"] is True
    assert diag["journal_mode"] == "wal"
    assert diag["foreign_keys"] is True
    assert diag["busy_timeout_ms"] == 5000
    assert diag["integrity_check"] == "ok"
    assert "diag.db" not in str(diag)

    client = TestClient(app)
    res = client.get("/api/observability/health")
    assert res.status_code == 200
    body = res.json()
    assert body["sqlite_storage"] == "ready"
    assert body["database_diagnostics"]["journal_mode"] == "wal"
    assert body["database_diagnostics"]["foreign_keys"] is True
    assert "context_war.db" not in str(body)
