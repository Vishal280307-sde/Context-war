"""Step 6.4 automated tests: deployment packaging, /ready probe, coordinated backup/restore & multi-process DB init."""

from __future__ import annotations

import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.coordinated_backup import create_coordinated_backup, restore_coordinated_backup
from backend.db import connect, reset_init_cache
from backend.main import app

ROOT = Path(__file__).resolve().parent.parent


def test_docker_and_packaging_invariants() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER appuser" in dockerfile
    assert '"--workers", "1"' in dockerfile
    assert "STOPSIGNAL SIGTERM" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "requirements.lock" in dockerfile

    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (".env", "data/", "*.db", "backups/", "tests/", ".git"):
        assert pattern in dockerignore, f"Missing {pattern} in .dockerignore"

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "context_war_data:/app/data" in compose
    assert "http://127.0.0.1:8000/ready" in compose

    env_tpl = (ROOT / ".env.production.example").read_text(encoding="utf-8")
    assert "CONTEXT_WAR_AUDIT_TOKEN=" in env_tpl
    assert "CONTEXT_WAR_ADMIN_TOKEN=" in env_tpl
    assert "CONTEXT_WAR_DB_PATH=/app/data/context_war.db" in env_tpl
    assert "AQ." not in env_tpl  # Zero real API keys

    caddy = (ROOT / "deploy" / "Caddyfile.example").read_text(encoding="utf-8")
    assert "max_size 16MB" in caddy
    assert "reverse_proxy context-war:8000" in caddy


def test_ready_endpoint_lightweight_and_no_path_leak() -> None:
    client = TestClient(app)
    res = client.get("/ready")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ready"
    assert body["database_accessible"] is True
    assert body["storage_writable"] is True
    assert body["config_valid"] is True
    assert "context_war.db" not in str(body)


def test_coordinated_backup_restore_rollback_and_tamper_rejection(tmp_path: Path) -> None:
    src_db = tmp_path / "src.db"
    src_lib = tmp_path / "src_lib"
    backup_dir = tmp_path / "backups"
    dst_db = tmp_path / "dst.db"
    dst_lib = tmp_path / "dst_lib"
    reset_init_cache(src_db)

    src_lib_user = src_lib / "user_1"
    src_lib_user.mkdir(parents=True)
    doc_file = src_lib_user / "transcript.txt"
    doc_file.write_text("CGPA: 8.6, Active Backlogs: 0", encoding="utf-8")

    conn = connect(src_db)
    try:
        conn.execute(
            "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
            "VALUES ('CBK-1', 'Q?', 'eligible', '[\"D1\"]', 1, '{}', '[]', '2026-01-01T00:00:00Z')"
        )
        conn.commit()
        bk = create_coordinated_backup(source_db=src_db, library_dir=src_lib, backup_dir=backup_dir)
    finally:
        conn.close()

    assert bk["status"] == "ok"
    assert bk["file_count"] == 1
    archive_path = backup_dir / bk["archive_file"]
    assert archive_path.is_file()

    # Seed existing healthy target DB so rollback copy preservation is verified
    reset_init_cache(dst_db)
    dc = connect(dst_db)
    try:
        dc.execute(
            "INSERT INTO cases (case_id, question, decision, evidence_json, doc_count, analysis_json, documents_json, created_at) "
            "VALUES ('OLD-1', 'Old?', 'ineligible', '[\"D1\"]', 1, '{}', '[]', '2025-01-01T00:00:00Z')"
        )
        dc.commit()
    finally:
        dc.close()

    rst = restore_coordinated_backup(archive_path, dst_db, dst_lib, preserve_rollback=True)
    assert rst["status"] == "ok"
    assert rst["restored_files"] == 1
    assert rst["rollback_file"] is not None
    assert (dst_db.parent / rst["rollback_file"]).is_file()
    assert (dst_lib / "user_1" / "transcript.txt").read_text(encoding="utf-8") == "CGPA: 8.6, Active Backlogs: 0"

    rc = connect(dst_db)
    try:
        assert rc.execute("SELECT COUNT(*) FROM cases WHERE case_id='CBK-1'").fetchone()[0] == 1
    finally:
        rc.close()

    # Corrupt archive must be rejected safely
    bad_arc = tmp_path / "bad.tar.gz"
    with tarfile.open(str(bad_arc), "w:gz") as tar:
        pass
    with pytest.raises(ValueError, match="incomplete"):
        restore_coordinated_backup(bad_arc, dst_db, dst_lib)


def test_cross_process_sqlite_initialization(tmp_path: Path) -> None:
    shared_db = tmp_path / "multi_proc.db"
    code = (
        f"import os; os.environ['CONTEXT_WAR_DB_PATH']={str(shared_db)!r}; "
        "from backend.db import connect, LATEST_SCHEMA_VERSION; "
        "c = connect(); "
        "v = c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]; "
        "c.close(); "
        "assert v == LATEST_SCHEMA_VERSION"
    )
    procs = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(3)]
    codes = [p.wait(timeout=15) for p in procs]
    assert codes == [0, 0, 0], f"Subprocess exit codes: {codes}"
