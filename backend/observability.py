"""Lightweight Decision Observability & Structured Telemetry."""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "context_war.db"

logger = logging.getLogger("context_war.observability")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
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
        )
        """
    )
    conn.commit()
    return conn


def new_request_id() -> str:
    return f"req-{uuid.uuid4().hex[:12]}"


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
        }
    finally:
        conn.close()
