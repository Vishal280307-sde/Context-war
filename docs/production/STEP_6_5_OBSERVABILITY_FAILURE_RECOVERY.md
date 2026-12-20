# Context War — Step 6.5 Observability & Failure Recovery

**Branch:** `feature/step-5a-integration-hardening`  
**Starting Commit:** `7a2480d`  
**Scope:** Request correlation (`X-Request-ID`), bounded thread-safe HTTP/operational metrics, failure classification, deduplicated local alerting, cached disk-usage monitoring, and fault-tolerant middleware wrapped so monitoring failures never crash the application.

---

## 1. Request Correlation (`X-Request-ID`)
- `resolve_request_id()` (`backend/observability.py`) accepts safe incoming `X-Request-ID` headers matching `^[A-Za-z0-9._-]{4,64}$`; otherwise generates `req-<12-hex>`.
- Middleware (`backend/main.py`) sets `X-Request-ID` on every HTTP response and includes it in safe 500 error responses.

## 2. Bounded Metrics (`GET /api/observability/metrics`)
All existing keys (`total_analyses`, `successful_analyses`, `failed_analyses`, `avg_processing_ms`, `layer_avg_ms`, `extraction_failure_rate`, `api_error_rate`, `recent_failures`) are preserved. Added:
- `http_metrics`: `total_requests`, `in_flight`, `status_classes` (`2xx`/`3xx`/`4xx`/`5xx`), `sample_count`, `avg_latency_ms`, `p95_latency_ms` computed from a bounded `deque(maxlen=256)` under `_METRICS_LOCK`. Zero high-cardinality labels (no user/case/doc IDs or arbitrary URLs).
- `operational_counters`: low-cardinality counters (`ocr_success`, `ocr_timeout`, `ocr_error`, `llm_success`, `llm_fallback`, `llm_error`, `backup_success`, `backup_failure`).
- `storage`: cached (`30s` TTL) disk-usage summary (`status`, `used_pct`, `free_mb`, `total_mb`) via `shutil.disk_usage()`; returns `{"status": "unavailable"}` safely on `OSError`. Zero filesystem paths exposed.
- `ingestion_cache`: safe entry count / max / TTL stats from `backend/doc_ingestion.py`.
- `recent_alerts`: bounded `deque(maxlen=20)` of deduplicated local operational alerts.

## 3. Deduplicated Local Alerting
- `emit_operational_alert(alert_key, severity, message)` suppresses duplicate alerts inside `CONTEXT_WAR_ALERT_COOLDOWN_S` (default `300s`) and caps the cooldown map at `128` keys.
- Emits structured JSON warning logs (no secrets, cookies, document text, or paths).
- Disk critical threshold (`CONTEXT_WAR_DISK_CRIT_PCT`, default `95%`) and HTTP `5xx` responses automatically trigger deduplicated alerts.

## 4. Failure Classification & Safe Fault Tolerance
- `classify_failure(exc)` maps exceptions to low-cardinality categories (`timeout_error`, `database_unavailable`, `storage_unavailable`, `validation_error`, `internal_error`).
- Middleware wraps metric/alert recording in `try/except Exception` so monitoring outages cannot crash API responses.
- Configurable log level via `CONTEXT_WAR_LOG_LEVEL` (default `INFO`).

## 5. Health vs Readiness vs Diagnostics
- `GET /health`: lightweight process liveness (no DB/OCR/LLM calls).
- `GET /ready`: readiness (`200`/`503`) checking SQLite connectivity, storage writability, and fatal production config.
- `GET /api/observability/health`: dependency diagnostics including DB pragmas, disk `storage` summary, OCR engine name, and LLM provider diagnostics.

## 6. Known Limitations
- All in-memory metrics, alerts, and cooldown maps are **process-local** (aligned with the single-worker SQLite deployment profile).
- No third-party alert webhook / Prometheus exporter is bundled; external systems can scrape `/api/observability/metrics` or ingest stdout JSON logs.
- Docker container verification from Step 6.4.1 remains pending on a Docker-capable Linux host.
