"""Targeted tests for Step 5A full-stack integration hardening."""

from __future__ import annotations

import base64
import secrets
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.main import app
from backend.security_config import get_allowed_cors_origins

client = TestClient(app)


def _auth_header() -> dict[str, str]:
    email = f"s5a_{secrets.token_hex(4)}@example.edu"
    reg = client.post(
        "/api/auth/individual/register",
        json={
            "full_name": "Step5A Student",
            "email": email,
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert reg.status_code == 200
    client.post("/api/auth/verify-email", json={"token": reg.json()["dev_verification_token"]})
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_workspace_ingest_requires_auth_and_extracts_pdf():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Semester Mark Sheet\nStudent Name: Riya Sen\nAcademic Year: 2025-26\nCGPA: 8.3")
    pdf_bytes = doc.tobytes()

    unauth = client.post(
        "/api/library/workspace/ingest",
        json={"doc_id": "D1", "filename": "riya.pdf", "content_base64": base64.b64encode(pdf_bytes).decode()},
    )
    assert unauth.status_code == 401

    res = client.post(
        "/api/library/workspace/ingest",
        headers=_auth_header(),
        json={"doc_id": "D1", "filename": "riya.pdf", "content_base64": base64.b64encode(pdf_bytes).decode()},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["doc_id"] == "D1"
    assert body["file_type"] == "PDF"
    assert body["academic_fields"]["cgpa"] == 8.3


def test_benchmark_report_endpoint_ok_missing_and_malformed(tmp_path: Path, monkeypatch):
    # Existing real report returns 200 with real hash and splits
    ok = client.get("/api/benchmark/report")
    assert ok.status_code == 200
    data = ok.json()
    assert "dataset_hash" in data and "splits" in data
    assert "held_out" in data["splits"]

    # Missing report returns 404
    monkeypatch.setattr(main_mod, "BENCHMARK_REPORT_PATH", tmp_path / "missing.json")
    missing = client.get("/api/benchmark/report")
    assert missing.status_code == 404

    # Malformed JSON returns 500 safely without exposing paths
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not-valid-json", encoding="utf-8")
    monkeypatch.setattr(main_mod, "BENCHMARK_REPORT_PATH", bad_file)
    bad = client.get("/api/benchmark/report")
    assert bad.status_code == 500
    assert str(tmp_path) not in bad.text


def test_cors_origins_configuration(monkeypatch):
    # Production never falls back to wildcard '*'
    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    monkeypatch.delenv("CONTEXT_WAR_ALLOWED_ORIGINS", raising=False)
    assert get_allowed_cors_origins() == []

    monkeypatch.setenv("CONTEXT_WAR_ALLOWED_ORIGINS", "*, https://app.example.edu/ , http://bad")
    assert get_allowed_cors_origins() == ["https://app.example.edu", "http://bad"]

    # Development defaults to localhost origins
    monkeypatch.setenv("CONTEXT_WAR_ENV", "development")
    monkeypatch.delenv("CONTEXT_WAR_ALLOWED_ORIGINS", raising=False)
    dev_origins = get_allowed_cors_origins()
    assert "http://127.0.0.1:8000" in dev_origins
    assert "*" not in dev_origins


def test_library_crud_and_retry_error_codes():
    headers = _auth_header()
    assert client.patch("/api/library/documents/999999", headers=headers, json={"name": "x.pdf"}).status_code == 404
    assert client.delete("/api/library/documents/999999", headers=headers).status_code == 404
    assert client.post("/api/library/documents/999999/retry-extraction", headers=headers).status_code == 404
    assert TestClient(app).post("/api/library/documents/1/retry-extraction").status_code == 401
