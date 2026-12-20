"""Lightweight Decision Observability & Structured Telemetry."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from .db import DB_PATH, get_db_path
from .db_adapter import db_connect

__all__ = ["DB_PATH"]

_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,64}$")
_METRICS_LOCK = threading.Lock()
_HTTP_TOTAL = 0
_HTTP_IN_FLIGHT = 0
_HTTP_STATUS_CLASSES: dict[str, int] = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
_HTTP_LATENCIES_MS: deque[float] = deque(maxlen=256)
_OP_COUNTERS: dict[str, int] = {
    "ocr_success": 0,
    "ocr_timeout": 0,
    "ocr_error": 0,
    "llm_success": 0,
    "llm_fallback": 0,
    "llm_error": 0,
    "backup_success": 0,
    "backup_failure": 0,
}

_ALERT_LOCK = threading.Lock()
_ALERT_COOLDOWN_S = float(os.getenv("CONTEXT_WAR_ALERT_COOLDOWN_S", "300"))
_ALERT_LAST_SENT: dict[str, float] = {}
_RECENT_ALERTS: deque[dict[str, Any]] = deque(maxlen=20)

_DISK_CACHE_LOCK = threading.Lock()
_DISK_CACHE_TTL_S = 30.0
_DISK_CACHE_VAL: Optional[tuple[float, dict[str, Any]]] = None
_DISK_WARN_PCT = float(os.getenv("CONTEXT_WAR_DISK_WARN_PCT", "85.0"))
_DISK_CRIT_PCT = float(os.getenv("CONTEXT_WAR_DISK_CRIT_PCT", "95.0"))

logger = logging.getLogger("context_war.observability")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(getattr(logging, os.getenv("CONTEXT_WAR_LOG_LEVEL", "INFO").upper(), logging.INFO))


def _get_conn() -> Any:
    return db_connect()


def new_request_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


def resolve_request_id(incoming: Optional[str]) -> str:
    """Accept a safe bounded incoming X-Request-ID or generate a fresh correlation ID."""
    if incoming:
        candidate = incoming.strip()
        if _REQ_ID_RE.match(candidate):
            return candidate
    return new_request_id()


def classify_failure(exc: BaseException) -> str:
    """Map an exception to a safe low-cardinality operational failure category."""
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return "timeout_error"
    if "sqlite" in name or "database" in name or "operationalerror" in name:
        return "database_unavailable"
    if "permission" in name or "oserror" in name or "filenotfound" in name:
        return "storage_unavailable"
    if "validation" in name or "valueerror" in name:
        return "validation_error"
    return "internal_error"


def emit_operational_alert(alert_key: str, severity: str, message: str) -> bool:
    """Emit a deduplicated structured alert log; returns True if emitted, False if suppressed by cooldown."""
    now = time.time()
    with _ALERT_LOCK:
        last = _ALERT_LAST_SENT.get(alert_key)
        if last is not None and (now - last) < _ALERT_COOLDOWN_S:
            return False
        _ALERT_LAST_SENT[alert_key] = now
        # Keep cooldown map bounded
        if len(_ALERT_LAST_SENT) > 128:
            oldest_key = min(_ALERT_LAST_SENT, key=lambda k: _ALERT_LAST_SENT[k])
            _ALERT_LAST_SENT.pop(oldest_key, None)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": "operational_alert",
            "alert_key": alert_key,
            "severity": severity,
            "message": message,
        }
        _RECENT_ALERTS.appendleft(entry)
    logger.warning(json.dumps(entry))
    return True


def record_http_metric(status_code: int, duration_ms: float) -> None:
    """Thread-safe bounded HTTP counter & latency recorder (zero high-cardinality labels)."""
    cls = f"{status_code // 100}xx"
    with _METRICS_LOCK:
        global _HTTP_TOTAL
        _HTTP_TOTAL += 1
        if cls in _HTTP_STATUS_CLASSES:
            _HTTP_STATUS_CLASSES[cls] += 1
        _HTTP_LATENCIES_MS.append(round(max(0.0, float(duration_ms)), 3))


def increment_in_flight(delta: int) -> None:
    with _METRICS_LOCK:
        global _HTTP_IN_FLIGHT
        _HTTP_IN_FLIGHT = max(0, _HTTP_IN_FLIGHT + delta)


def record_op_counter(name: str) -> None:
    """Increment a known low-cardinality operational event counter safely."""
    if name not in _OP_COUNTERS:
        return
    with _METRICS_LOCK:
        _OP_COUNTERS[name] += 1


def get_http_metrics_snapshot() -> dict[str, Any]:
    with _METRICS_LOCK:
        lats = sorted(_HTTP_LATENCIES_MS)
        n = len(lats)
        avg_ms = round(sum(lats) / n, 2) if n else 0.0
        p95_idx = min(n - 1, int(0.95 * (n - 1))) if n else 0
        p95_ms = round(lats[p95_idx], 2) if n else 0.0
        return {
            "total_requests": _HTTP_TOTAL,
            "in_flight": _HTTP_IN_FLIGHT,
            "status_classes": dict(_HTTP_STATUS_CLASSES),
            "sample_count": n,
            "avg_latency_ms": avg_ms,
            "p95_latency_ms": p95_ms,
        }


def get_storage_diagnostics(force_refresh: bool = False) -> dict[str, Any]:
    """Cached lightweight disk-usage check without exposing absolute filesystem paths."""
    global _DISK_CACHE_VAL
    now = time.time()
    with _DISK_CACHE_LOCK:
        if not force_refresh and _DISK_CACHE_VAL is not None:
            ts, cached = _DISK_CACHE_VAL
            if now - ts < _DISK_CACHE_TTL_S:
                return dict(cached)
    try:
        target_dir = get_db_path().parent
        target_dir.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(str(target_dir))
        used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total > 0 else 0.0
        status = "ok"
        if used_pct >= _DISK_CRIT_PCT:
            status = "critical"
            emit_operational_alert("disk_critical", "critical", f"Storage usage reached {used_pct}%.")
        elif used_pct >= _DISK_WARN_PCT:
            status = "warning"
        result: dict[str, Any] = {
            "status": status,
            "used_pct": used_pct,
            "free_mb": round(usage.free / (1024 * 1024), 1),
            "total_mb": round(usage.total / (1024 * 1024), 1),
        }
    except OSError:
        result = {"status": "unavailable"}

    with _DISK_CACHE_LOCK:
        _DISK_CACHE_VAL = (now, dict(result))
    return result


def record_telemetry(
    request_id: str,
    case_id: str,
    status: str,
    timings_ms: dict[str, float],
    decision: Optional[str] = None,
    error_category: Optional[str] = None,
    error_message: Optional[str] = None,
) -> None:
    """Persist telemetry and emit structured JSON log without sensitive document text."""
    now = datetime.now(timezone.utc).isoformat()
    log_payload = {
        "ts": now,
        "request_id": request_id,
        "case_id": case_id,
        "status": status,
        "decision": decision,
        "error_category": error_category,
        "timings_ms": {k: round(v, 3) for k, v in timings_ms.items()},
    }
    logger.info(json.dumps(log_payload))

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO telemetry_events (
                request_id, case_id, status, decision, error_category, error_message,
                extraction_ms, resolution_ms, evaluation_ms, optimization_ms, total_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                case_id,
                status,
                decision,
                error_category,
                error_message,
                round(timings_ms.get("extraction_ms", 0.0), 3),
                round(timings_ms.get("resolution_ms", 0.0), 3),
                round(timings_ms.get("evaluation_ms", 0.0), 3),
                round(timings_ms.get("optimization_ms", 0.0), 3),
                round(timings_ms.get("total_ms", 0.0), 3),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_observability_metrics(limit: int = 10) -> dict[str, Any]:
    """Compute real aggregated telemetry metrics from SQLite."""
    conn = _get_conn()
    try:
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successes,
                SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) AS failures,
                SUM(CASE WHEN error_category IN ('llm_error', 'schema_validation_error') THEN 1 ELSE 0 END) AS extraction_failures,
                SUM(CASE WHEN error_category = 'api_error' THEN 1 ELSE 0 END) AS api_errors,
                AVG(total_ms) AS avg_total_ms,
                AVG(extraction_ms) AS avg_extraction_ms,
                AVG(resolution_ms) AS avg_resolution_ms,
                AVG(evaluation_ms) AS avg_evaluation_ms,
                AVG(optimization_ms) AS avg_optimization_ms
            FROM telemetry_events
            """
        ).fetchone()

        recent_failures = conn.execute(
            """
            SELECT request_id, case_id, error_category, error_message, total_ms, created_at
            FROM telemetry_events
            WHERE status != 'success'
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()

        total = int(agg["total"] or 0)
        failures = int(agg["failures"] or 0)
        extraction_failures = int(agg["extraction_failures"] or 0)
        api_errors = int(agg["api_errors"] or 0)

        from .doc_ingestion import get_ingestion_cache_stats

        with _METRICS_LOCK:
            op_copy = dict(_OP_COUNTERS)
        with _ALERT_LOCK:
            alerts_copy = list(_RECENT_ALERTS)

        return {
            "total_analyses": total,
            "successful_analyses": int(agg["successes"] or 0),
            "failed_analyses": failures,
            "avg_processing_ms": round(float(agg["avg_total_ms"] or 0.0), 2),
            "layer_avg_ms": {
                "extraction": round(float(agg["avg_extraction_ms"] or 0.0), 2),
                "resolution": round(float(agg["avg_resolution_ms"] or 0.0), 2),
                "evaluation": round(float(agg["avg_evaluation_ms"] or 0.0), 2),
                "optimization": round(float(agg["avg_optimization_ms"] or 0.0), 2),
            },
            "extraction_failure_rate": round((extraction_failures / total) if total else 0.0, 4),
            "api_error_rate": round((api_errors / total) if total else 0.0, 4),
            "recent_failures": [dict(r) for r in recent_failures],
            "http_metrics": get_http_metrics_snapshot(),
            "operational_counters": op_copy,
            "storage": get_storage_diagnostics(),
            "ingestion_cache": get_ingestion_cache_stats(),
            "recent_alerts": alerts_copy,
        }
    finally:
        conn.close()
