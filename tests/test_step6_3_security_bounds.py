"""Step 6.3 automated tests: startup validation, security headers, CSRF, bounded rate limiter & LRU/TTL cache."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

import backend.doc_ingestion as di_mod
import backend.main as main_mod
from backend.security_config import (
    should_enable_hsts,
    validate_production_security_config,
    validate_production_startup_fatal,
)


def test_production_startup_validation_flags_unsafe_config(monkeypatch) -> None:
    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "changeme")
    monkeypatch.delenv("CONTEXT_WAR_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("CONTEXT_WAR_EXPOSE_DEV_TOKENS", "true")
    monkeypatch.delenv("CONTEXT_WAR_ALLOWED_ORIGINS", raising=False)

    fatal = " | ".join(validate_production_startup_fatal())
    warnings = " | ".join(validate_production_security_config())
    assert "CONTEXT_WAR_AUDIT_TOKEN" in fatal
    assert "CONTEXT_WAR_ADMIN_TOKEN" in fatal
    assert "CONTEXT_WAR_EXPOSE_DEV_TOKENS" in fatal
    assert "CONTEXT_WAR_ALLOWED_ORIGINS" in warnings
    assert "changeme" not in fatal and "changeme" not in warnings  # Never echo secret values


def test_security_headers_and_conditional_hsts(monkeypatch) -> None:
    client = TestClient(main_mod.app)
    monkeypatch.setenv("CONTEXT_WAR_ENV", "development")
    monkeypatch.setenv("CONTEXT_WAR_ENABLE_HSTS", "true")
    res_dev = client.get("/health")
    assert res_dev.status_code == 200
    assert res_dev.headers.get("x-content-type-options") == "nosniff"
    assert res_dev.headers.get("x-frame-options") == "DENY"
    assert res_dev.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "default-src 'self'" in res_dev.headers.get("content-security-policy", "")
    assert "strict-transport-security" not in res_dev.headers
    assert should_enable_hsts() is False

    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    monkeypatch.setenv("CONTEXT_WAR_ENABLE_HSTS", "true")
    assert should_enable_hsts() is True
    res_prod = client.get("/health")
    assert "max-age=31536000" in res_prod.headers.get("strict-transport-security", "")


def test_csrf_cross_origin_rejected_for_cookie_auth(monkeypatch) -> None:
    monkeypatch.setenv("CONTEXT_WAR_ENV", "production")
    monkeypatch.setenv("CONTEXT_WAR_ALLOWED_ORIGINS", "https://trusted.example.edu")
    client = TestClient(main_mod.app)
    client.cookies.set("cw_access_token", "dummy-session-cookie")

    # Untrusted origin on state-changing API call must be blocked
    bad = client.post(
        "/api/score",
        json={
            "submitted_decision": "eligible",
            "expected_decision": "eligible",
            "submitted_evidence": ["D1"],
            "expected_evidence": ["D1"],
            "valid_doc_ids": ["D1"],
        },
        headers={"Origin": "https://evil.example.com"},
    )
    assert bad.status_code == 403

    # Trusted origin is allowed
    good = client.post(
        "/api/score",
        json={
            "submitted_decision": "eligible",
            "expected_decision": "eligible",
            "submitted_evidence": ["D1"],
            "expected_evidence": ["D1"],
            "valid_doc_ids": ["D1"],
        },
        headers={"Origin": "https://trusted.example.edu"},
    )
    assert good.status_code == 200


def test_rate_limiter_bounded_eviction_and_retry_after(monkeypatch) -> None:
    monkeypatch.setattr(main_mod, "_MAX_RATE_BUCKET_KEYS", 3)
    with main_mod._RATE_LOCK:
        main_mod._RATE_BUCKETS.clear()

    now = time.time()
    for i in range(6):
        assert main_mod._check_rate_limit(f"ip-{i}", limit=2, now=now) is True
    with main_mod._RATE_LOCK:
        assert len(main_mod._RATE_BUCKETS) <= 3

    # Exceed limit triggers 429 with Retry-After header
    monkeypatch.setenv("CONTEXT_WAR_RATE_LIMIT", "1")
    with main_mod._RATE_LOCK:
        main_mod._RATE_BUCKETS.clear()
    client = TestClient(main_mod.app)
    assert client.get("/api/cases").status_code == 200
    r2 = client.get("/api/cases")
    assert r2.status_code == 429
    assert r2.headers.get("retry-after") == "60"
    monkeypatch.setenv("CONTEXT_WAR_RATE_LIMIT", "600")


def test_ingestion_cache_lru_and_ttl_bounds(monkeypatch) -> None:
    monkeypatch.setattr(di_mod, "MAX_INGESTION_CACHE_ENTRIES", 2)
    monkeypatch.setattr(di_mod, "INGESTION_CACHE_TTL_S", 1)
    with di_mod._CACHE_LOCK:
        di_mod._INGESTION_CACHE.clear()

    sample = di_mod.IngestedDocumentResult(
        doc_id="D1",
        filename="a.txt",
        file_type="TXT",
        content_hash="h1",
        extraction_method="text",
        extraction_status="success",
        validation_status="valid",
        classification=di_mod.ClassificationResult(),
    )
    di_mod._cache_set("k1", sample)
    di_mod._cache_set("k2", sample)
    di_mod._cache_set("k3", sample)
    assert di_mod._cache_get("k1") is None  # evicted LRU
    assert di_mod._cache_get("k2") is not None
    assert di_mod._cache_get("k3") is not None

    stats = di_mod.get_ingestion_cache_stats()
    assert stats["entries"] == 2
    assert stats["max_entries"] == 2

    # Force TTL expiration
    with di_mod._CACHE_LOCK:
        di_mod._INGESTION_CACHE["k2"] = (time.time() - 5, sample)
    assert di_mod._cache_get("k2") is None
