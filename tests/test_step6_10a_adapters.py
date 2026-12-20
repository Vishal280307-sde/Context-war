"""Step 6.10A automated tests: SQLite/PostgreSQL DB adapter & Local/S3 object-storage adapter.

NOTE: Live PostgreSQL and live S3 integration tests are NOT executed here because
no external database or object-storage service is provisioned on this host.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from backend.db import reset_init_cache
from backend.db_adapter import (
    PostgresDatabaseAdapter,
    SQLiteDatabaseAdapter,
    get_database_adapter,
    get_db_backend,
    list_postgres_migrations,
)
from backend.object_storage import (
    LocalDiskStorageAdapter,
    S3ObjectStorageAdapter,
    generate_storage_key,
    get_object_storage_adapter,
    get_storage_backend,
    validate_storage_key,
)


def test_db_backend_selection_and_validation(monkeypatch) -> None:
    monkeypatch.delenv("CONTEXT_WAR_DB_BACKEND", raising=False)
    assert get_db_backend() == "sqlite"
    assert isinstance(get_database_adapter(), SQLiteDatabaseAdapter)

    monkeypatch.setenv("CONTEXT_WAR_DB_BACKEND", "postgresql")
    assert get_db_backend() == "postgres"

    monkeypatch.setenv("CONTEXT_WAR_DB_BACKEND", "oracle")
    with pytest.raises(ValueError, match="Unsupported CONTEXT_WAR_DB_BACKEND"):
        get_db_backend()


def test_sqlite_adapter_transaction_commit_and_rollback(tmp_path: Path) -> None:
    db_file = tmp_path / "adapter.db"
    reset_init_cache(db_file)
    adapter = SQLiteDatabaseAdapter(db_path=db_file)

    with adapter.transaction() as conn:
        conn.execute(
            "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
            "VALUES ('ADP-1', 'Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
        )

    with pytest.raises(RuntimeError):
        with adapter.transaction() as conn:
            conn.execute(
                "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
                "VALUES ('ADP-RB', 'Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
            )
            raise RuntimeError("boom")

    diag = adapter.diagnostics()
    assert diag["backend"] == "sqlite"
    assert diag["accessible"] is True
    assert diag["journal_mode"] == "wal"

    c = adapter.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM cases WHERE case_id='ADP-1'").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM cases WHERE case_id='ADP-RB'").fetchone()[0] == 0
    finally:
        c.close()


def test_postgres_adapter_config_validation_and_migrations(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        PostgresDatabaseAdapter()

    with pytest.raises(ValueError, match="postgres:// or postgresql://"):
        PostgresDatabaseAdapter(dsn="mysql://user:pass@host/db")

    migs = list_postgres_migrations()
    assert [v for v, _, _ in migs] == [1, 2]
    sql_001 = migs[0][2].read_text(encoding="utf-8")
    for table in (
        "cases",
        "organizations",
        "users",
        "sessions",
        "verification_tokens",
        "auth_audit_logs",
        "library_documents",
        "telemetry_events",
        "decision_runs",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql_001


def test_storage_key_validation_and_generation() -> None:
    key = generate_storage_key(42, ".PDF")
    assert key.startswith("user_42/") and key.endswith(".pdf")
    for bad in ("", "/abs/path.pdf", "../evil.pdf", "user_1/../../etc/passwd", "user_1\\a.pdf", "a\x00b.pdf"):
        with pytest.raises(ValueError):
            validate_storage_key(bad)


def test_local_disk_storage_crud_and_isolation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("CONTEXT_WAR_STORAGE_BACKEND", raising=False)
    assert get_storage_backend() == "local"
    assert isinstance(get_object_storage_adapter(), LocalDiskStorageAdapter)

    store = LocalDiskStorageAdapter(base_dir=tmp_path / "files")
    k1 = generate_storage_key(1, ".txt")
    k2 = generate_storage_key(2, ".txt")
    store.put_object(k1, b"owner-1-secret", "text/plain")
    store.put_object(k2, b"owner-2-secret", "text/plain")

    assert store.exists(k1) is True
    assert store.get_object(k1) == b"owner-1-secret"
    assert store.get_object(k2) == b"owner-2-secret"

    store.delete_object(k1)
    assert store.exists(k1) is False
    with pytest.raises(FileNotFoundError):
        store.get_object(k1)
    # Idempotent delete
    store.delete_object(k1)


class _FakeS3Client:
    def __init__(self) -> None:
        self._objs: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        del ContentType
        self._objs[(Bucket, Key)] = Body

    def get_object(self, Bucket: str, Key: str) -> dict[str, io.BytesIO]:
        return {"Body": io.BytesIO(self._objs[(Bucket, Key)])}

    def head_object(self, Bucket: str, Key: str) -> dict[str, str]:
        if (Bucket, Key) not in self._objs:
            raise KeyError("404")
        return {"ETag": "mock"}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self._objs.pop((Bucket, Key), None)


def test_s3_adapter_mocked_crud_and_validation(monkeypatch) -> None:
    monkeypatch.delenv("S3_BUCKET", raising=False)
    with pytest.raises(ValueError, match="S3_BUCKET is required"):
        S3ObjectStorageAdapter()

    store = S3ObjectStorageAdapter(bucket="cw-private-test", client=_FakeS3Client())
    key = generate_storage_key(7, ".pdf")
    store.put_object(key, b"%PDF-mock", "application/pdf")
    assert store.exists(key) is True
    assert store.get_object(key) == b"%PDF-mock"
    store.delete_object(key)
    assert store.exists(key) is False
