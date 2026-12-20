"""Step 6.3.1 automated tests: strict startup validation, OCR timeout, isolation, CSP."""

from __future__ import annotations

import base64
import sys
import time
import uuid

import pytest
from fastapi.testclient import TestClient

import backend.doc_ingestion as di_mod
import backend.main as main_mod
from backend.ocr_engine import (
    OCRProvider,
    OCRResult,
    extract_text_with_timeout,
    run_subprocess_with_timeout,
)
from backend.security_config import (
    validate_production_security_config,
    validate_production_startup_fatal,
)


# ------------------------------------------------------------------
# Task A — Strict production startup validation
# ------------------------------------------------------------------
def _set_valid_prod(monkeypatch) -> None:
    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    monkeypatch.setenv("CONTEXT_WAR_STRICT_STARTUP", "true")
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "strong-audit-secret-xyz")
    monkeypatch.setenv("CONTEXT_WAR_ADMIN_TOKEN", "strong-admin-secret-xyz")
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "false")
    monkeypatch.setenv("CONTEXT_WAR_ALLOWED_ORIGINS", "https://app.example.edu")


def test_prod_startup_blocks_missing_audit_secret(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.delenv("CONTEXT_WAR_AUDIT_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="CONTEXT_WAR_AUDIT_TOKEN"):
        with TestClient(main_mod.app):
            pass


def test_prod_startup_blocks_missing_admin_secret(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.delenv("CONTEXT_WAR_ADMIN_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="CONTEXT_WAR_ADMIN_TOKEN"):
        with TestClient(main_mod.app):
            pass


def test_prod_startup_blocks_placeholder_secret_without_echo(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "changeme")
    with pytest.raises(RuntimeError) as exc_info:
        with TestClient(main_mod.app):
            pass
    assert "changeme" not in str(exc_info.value)


def test_prod_startup_blocks_dev_tokens_enabled(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")
    with pytest.raises(RuntimeError, match="CONTEXT_WAR_EXPOSE_DEV_TOKENS"):
        with TestClient(main_mod.app):
            pass


def test_prod_startup_blocks_wildcard_and_invalid_cors(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.setenv("CONTEXT_WAR_ALLOWED_ORIGINS", "*")
    assert any("wildcard" in e for e in validate_production_startup_fatal())
    with pytest.raises(RuntimeError, match="wildcard"):
        with TestClient(main_mod.app):
            pass

    monkeypatch.setenv("CONTEXT_WAR_ALLOWED_ORIGINS", "ftp://bad.example.edu")
    assert any("invalid origin scheme" in e for e in validate_production_startup_fatal())


def test_valid_prod_with_missing_optional_integrations_starts(monkeypatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_FROM", raising=False)
    assert validate_production_startup_fatal() == []
    warnings = validate_production_security_config()
    assert any("LLM" in w for w in warnings)
    assert any("SMTP" in w for w in warnings)
    with TestClient(main_mod.app) as client:
        assert client.get("/health").status_code == 200


# ------------------------------------------------------------------
# Task B — OCR subprocess timeout & concurrency safety
# ------------------------------------------------------------------
def test_subprocess_ok_and_timeout_termination() -> None:
    ok_res = run_subprocess_with_timeout(
        [sys.executable, "-c", "print('ocr_ok')"], timeout_s=5.0
    )
    assert ok_res["status"] == "ok"
    assert "ocr_ok" in str(ok_res["stdout"])

    to_res = run_subprocess_with_timeout(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        timeout_s=0.2,
        grace_s=0.2,
    )
    assert to_res["status"] == "timeout"
    assert to_res["terminated"] is True


class _SlowOCR(OCRProvider):
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        time.sleep(2.0)
        return OCRResult(text="late", confidence=0.9, line_count=1)


class _FastOCR(OCRProvider):
    def extract_text(self, image_bytes: bytes) -> OCRResult:
        return OCRResult(text="fast text", confidence=0.95, line_count=1)


def test_extract_text_with_timeout_releases_semaphore() -> None:
    slow_res = extract_text_with_timeout(_SlowOCR(), b"img", timeout_s=0.1)
    assert slow_res.quality_status == "timeout"
    assert slow_res.text == ""
    # Semaphore must remain usable for subsequent OCR calls
    fast_res = extract_text_with_timeout(_FastOCR(), b"img", timeout_s=2.0)
    assert fast_res.quality_status == "good"
    assert fast_res.text == "fast text"


def test_failed_ingestion_not_cached(monkeypatch) -> None:
    with di_mod._CACHE_LOCK:
        di_mod._INGESTION_CACHE.clear()
    # Invalid PDF bytes -> failed extraction status, must not pollute cache
    res = di_mod.ingest_document_bytes(b"not a pdf", "bad.pdf", doc_id="D-BAD", use_cache=True)
    assert res.extraction_status == "failed"
    assert di_mod.get_ingestion_cache_stats()["entries"] == 0


# ------------------------------------------------------------------
# Task C — CSP directive hardening invariants
# ------------------------------------------------------------------
def test_csp_retains_strict_structural_directives() -> None:
    client = TestClient(main_mod.app)
    csp = client.get("/health").headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "frame-ancestors 'none'" in csp


# ------------------------------------------------------------------
# Task D — Cross-user document isolation via direct API
# ------------------------------------------------------------------
def _register_and_login(client: TestClient, email: str, password: str = "SafePass123!") -> None:
    reg = client.post(
        "/api/auth/individual/register",
        json={"email": email, "full_name": "Test User", "password": password, "confirm_password": password},
    )
    assert reg.status_code in {200, 201}, reg.text
    token = reg.json().get("dev_verification_token")
    assert token, "Expected dev_verification_token in explicit development mode"
    ver = client.post("/api/auth/verify-email", json={"token": token})
    assert ver.status_code == 200, ver.text
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text


def test_cross_user_library_document_isolation(monkeypatch) -> None:
    monkeypatch.setenv("CONTEXT_WAR_ENV", "development")
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")
    suffix = uuid.uuid4().hex[:8]
    c_owner = TestClient(main_mod.app)
    c_other = TestClient(main_mod.app)
    _register_and_login(c_owner, f"owner_{suffix}@example.com")
    _register_and_login(c_other, f"other_{suffix}@example.com")

    # Generate a real valid PNG via Pillow
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color=(255, 255, 255)).save(buf, format="PNG")
    png_bytes = buf.getvalue()
    up = c_owner.post(
        "/api/library/documents",
        json={
            "name": f"priv_{suffix}.png",
            "category": "Identity Documents",
            "mime_type": "image/png",
            "content_base64": base64.b64encode(png_bytes).decode("ascii"),
        },
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["id"]

    # Owner can access and download
    assert c_owner.get(f"/api/library/documents/{doc_id}/content").status_code == 200

    # Other user is denied on every mutation/read endpoint
    assert c_other.get(f"/api/library/documents/{doc_id}/content").status_code in {403, 404}
    assert c_other.patch(f"/api/library/documents/{doc_id}", json={"name": "hacked.png"}).status_code in {403, 404}
    assert c_other.post(f"/api/library/documents/{doc_id}/retry-extraction").status_code in {403, 404}
    assert c_other.delete(f"/api/library/documents/{doc_id}").status_code in {403, 404}

    # Cleanup owner's test document
    assert c_owner.delete(f"/api/library/documents/{doc_id}").status_code == 200
