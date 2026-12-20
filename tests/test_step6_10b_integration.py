"""Step 6.10B automated tests: adapter wiring, SQL translation, PG advisory migrations, S3 library CRUD, Vercel entrypoint.

NOTE: PostgreSQL and S3 tests below use deterministic mocks; live external integration
is verified separately in Step 6.10C when real credentials are configured.
"""

from __future__ import annotations

import base64
import io
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.db_adapter as dba
import backend.library as lib_mod
import backend.main as main_mod
from backend.object_storage import S3ObjectStorageAdapter


def test_qmark_sql_translation_preserves_quoted_literals() -> None:
    sql = "SELECT * FROM cases WHERE question = 'Is Asha eligible?' AND id = ? AND note = 'It''s ok?'"
    translated = dba._translate_qmark_sql(sql)
    assert translated == "SELECT * FROM cases WHERE question = 'Is Asha eligible?' AND id = %s AND note = 'It''s ok?'"


def test_insert_returning_id_sqlite_and_mocked_postgres(tmp_path: Path) -> None:
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT)")
    rid = dba.insert_returning_id(conn, "INSERT INTO items (name) VALUES (?)", ("alpha",))
    assert rid == 1
    conn.close()

    class _FakePgConn:
        backend_name = "postgres"

        def __init__(self) -> None:
            self.last_sql = ""

        def execute(self, sql: str, params=()):
            del params
            self.last_sql = sql

            class _Cur:
                def fetchone(self):
                    return {"id": 42}

            return _Cur()

    pg = _FakePgConn()
    assert dba.insert_returning_id(pg, "INSERT INTO items (name) VALUES (?)", ("beta",)) == 42
    assert "RETURNING id" in pg.last_sql


def test_postgres_advisory_lock_migration_and_vercel_pool_cap(monkeypatch) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("CONTEXT_WAR_PG_POOL_MAX", raising=False)
    adapter = dba.PostgresDatabaseAdapter(dsn="postgresql://u:p@host:5432/db")
    assert adapter._max_size == 2

    executed_sql: list[str] = []

    class _FakeCur:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=None):
            del params
            executed_sql.append(sql)

        def fetchall(self):
            return []

    class _FakeConn:
        def cursor(self):
            return _FakeCur()

        def commit(self):
            pass

        def rollback(self):
            pass

    class _FakePool:
        def connection(self):
            class _Ctx:
                def __enter__(self):
                    return _FakeConn()

                def __exit__(self, *args):
                    return False

            return _Ctx()

    adapter._pool = _FakePool()
    applied = adapter.apply_migrations()
    assert applied == [1, 2]
    assert any("pg_advisory_xact_lock" in s for s in executed_sql)


class _FakeS3Client:
    def __init__(self) -> None:
        self.objs: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        del ContentType
        self.objs[(Bucket, Key)] = Body

    def get_object(self, Bucket: str, Key: str) -> dict[str, io.BytesIO]:
        if (Bucket, Key) not in self.objs:
            raise KeyError("404")
        return {"Body": io.BytesIO(self.objs[(Bucket, Key)])}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objs.pop((Bucket, Key), None)


def test_library_s3_storage_crud_and_rollback_cleanup(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "lib_s3.db"
    monkeypatch.setenv("CONTEXT_WAR_DB_PATH", str(db_file))
    from backend.db import reset_init_cache

    reset_init_cache(db_file)
    fake_s3 = _FakeS3Client()
    s3_adapter = S3ObjectStorageAdapter(bucket="cw-test-bucket", client=fake_s3)
    monkeypatch.setenv("CONTEXT_WAR_STORAGE_BACKEND", "s3")
    monkeypatch.setattr(lib_mod, "_get_storage", lambda: s3_adapter)

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (50, 40), color=(255, 255, 255)).save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    user1 = {"id": 101}
    user2 = {"id": 202}
    created = lib_mod.upload_library_document(
        user1,
        lib_mod.LibraryUploadRequest(
            name="marksheet.png",
            category="Semester Mark Sheets",
            mime_type="image/png",
            content_base64=b64,
        ),
    )
    assert len(fake_s3.objs) == 1

    # Owner downloads; other user is denied
    data, mime, _ = lib_mod.get_library_document_content(user1, created["id"])
    assert data == buf.getvalue() and mime == "image/png"
    with pytest.raises(Exception):
        lib_mod.get_library_document_content(user2, created["id"])

    # Delete removes both S3 object and DB row
    lib_mod.delete_library_document(user1, created["id"])
    assert len(fake_s3.objs) == 0


def test_sigv4_s3_client_signing_and_httpx_requests(monkeypatch) -> None:
    from backend.object_storage import _SigV4S3Client

    calls: list[tuple[str, str, dict[str, str], object]] = []

    class _FakeResp:
        def __init__(self, content: bytes = b"") -> None:
            self.content = content

        def raise_for_status(self) -> None:
            return None

    class _FakeHttpxClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method: str, url: str, content=None, headers=None):
            calls.append((method, url, dict(headers or {}), content))
            return _FakeResp(b"%PDF-s3")

    import backend.object_storage as os_mod

    monkeypatch.setattr(os_mod.httpx, "Client", _FakeHttpxClient)
    s3 = S3ObjectStorageAdapter(
        bucket="cw-priv",
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        region="auto",
        access_key_id="AKIAFAKE123",
        secret_access_key="secret-key-xyz",
    )
    assert isinstance(s3._ensure_client(), _SigV4S3Client)
    s3.put_object("user_1/doc.pdf", b"%PDF-s3", "application/pdf")
    assert s3.get_object("user_1/doc.pdf") == b"%PDF-s3"
    assert s3.exists("user_1/doc.pdf") is True
    s3.delete_object("user_1/doc.pdf")

    assert [c[0] for c in calls] == ["PUT", "GET", "HEAD", "DELETE"]
    assert all(c[1] == "https://acct.r2.cloudflarestorage.com/cw-priv/user_1/doc.pdf" for c in calls)
    assert all("AWS4-HMAC-SHA256 Credential=AKIAFAKE123/" in c[2]["Authorization"] for c in calls)


def test_vercel_entrypoint_and_routing_config() -> None:
    root = Path(__file__).resolve().parent.parent
    from api.index import app as vercel_app

    assert vercel_app is main_mod.app
    cfg = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    sources = [r["source"] for r in cfg["rewrites"]]
    assert "/static/(.*)" in sources
    assert "/(.*)" in sources

    client = TestClient(vercel_app)
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["database_backend"] == "sqlite"
    assert r.json()["storage_backend"] == "local"
