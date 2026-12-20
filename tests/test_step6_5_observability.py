"""Step 6.5 automated tests: X-Request-ID, bounded metrics, alerts, disk monitor, fault tolerance."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

import backend.main as main_mod
import backend.observability as obs


def test_request_id_propagation_and_sanitization() -> None:
    client = TestClient(main_mod.app)
    r_gen = client.get("/health")
    assert r_gen.status_code == 200
    assert r_gen.headers.get("x-request-id", "").startswith("req-")

    r_echo = client.get("/health", headers={"X-Request-ID": "client-trace_1234"})
    assert r_echo.headers.get("x-request-id") == "client-trace_1234"

    # Reject overly long or malicious correlation IDs
    r_bad = client.get("/health", headers={"X-Request-ID": "bad\nheader<script>" * 10})
    assert r_bad.headers.get("x-request-id", "").startswith("req-")


def test_bounded_http_metrics_and_concurrency() -> None:
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(obs.record_http_metric, 200 if i % 5 else 500, float(i)) for i in range(400)]
        for f in futs:
            f.result()

    snap = obs.get_http_metrics_snapshot()
    assert snap["sample_count"] <= 256  # Strictly bounded deque
    assert snap["total_requests"] >= 400
    assert snap["p95_latency_ms"] >= snap["avg_latency_ms"] * 0.5
    assert snap["in_flight"] == 0


def test_alert_deduplication_cooldown(monkeypatch) -> None:
    with obs._ALERT_LOCK:
        obs._ALERT_LAST_SENT.clear()
        obs._RECENT_ALERTS.clear()
    monkeypatch.setattr(obs, "_ALERT_COOLDOWN_S", 300.0)

    assert obs.emit_operational_alert("test_key_1", "error", "First alert") is True
    assert obs.emit_operational_alert("test_key_1", "error", "Duplicate suppressed") is False
    assert obs.emit_operational_alert("test_key_2", "warning", "Distinct alert") is True


def test_disk_monitor_handles_oserror_and_no_path_leak(monkeypatch) -> None:
    def _boom(_path: str):
        raise OSError("disk unreachable")

    monkeypatch.setattr(obs.shutil, "disk_usage", _boom)
    res = obs.get_storage_diagnostics(force_refresh=True)
    assert res == {"status": "unavailable"}

    # Restore normal call and verify no absolute path leaked
    monkeypatch.undo()
    ok = obs.get_storage_diagnostics(force_refresh=True)
    assert ok["status"] in {"ok", "warning", "critical"}
    assert "context_war.db" not in str(ok)


def test_failure_classification_helper() -> None:
    assert obs.classify_failure(TimeoutError("slow")) == "timeout_error"
    assert obs.classify_failure(sqlite3.OperationalError("locked")) == "database_unavailable"
    assert obs.classify_failure(OSError("disk full")) == "storage_unavailable"
    assert obs.classify_failure(ValueError("bad input")) == "validation_error"
    assert obs.classify_failure(RuntimeError("oops")) == "internal_error"


def test_monitoring_failure_does_not_crash_app(monkeypatch) -> None:
    def _fail_metric(*_args, **_kwargs):
        raise RuntimeError("metrics subsystem down")

    monkeypatch.setattr(main_mod, "record_http_metric", _fail_metric)
    client = TestClient(main_mod.app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_observability_endpoints_preserve_contracts() -> None:
    client = TestClient(main_mod.app)
    m = client.get("/api/observability/metrics").json()
    for key in (
        "total_analyses",
        "successful_analyses",
        "failed_analyses",
        "avg_processing_ms",
        "layer_avg_ms",
        "http_metrics",
        "operational_counters",
        "storage",
        "ingestion_cache",
        "recent_alerts",
    ):
        assert key in m
    h = client.get("/api/observability/health").json()
    assert h["status"] in {"ok", "degraded"}
    assert "storage" in h
    assert "context_war.db" not in str(h)
