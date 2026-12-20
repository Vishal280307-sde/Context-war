# Context War — Step 6.6 Real-World Validation Report

**Branch:** `feature/step-5a-integration-hardening`  
**Verified Baseline Commit:** `e1bf868` (descendant of `60241b1`, `ANC_60241b1=0`)  
**Host Environment:** Windows, Python `3.14` (Docker CLI **NOT installed** on this host)

---

## 1. Real Measured Local Performance & Workload Timings
Measured directly against `TestClient(app)` in deterministic mode (`CONTEXT_WAR_LLM_PROVIDER=deterministic`) and isolated temporary directories:

| Workload / Endpoint | Samples (`n`) | Mean (ms) | P95 (ms) | Status / Notes |
| --- | --- | --- | --- | --- |
| `GET /health` | 30 | `20.04` | `12.45` | HTTP `200` (cold first request raised mean above p95) |
| `GET /ready` | 30 | `27.11` | `29.50` | HTTP `200` (`SELECT 1` + temp write + config check) |
| `GET /api/observability/metrics` | 15 | `26.59` | `29.21` | HTTP `200` |
| `GET /api/benchmark/report` | 15 | `13.94` | `15.47` | HTTP `200` |
| `POST /api/context-war` (deterministic, incl. SQLite writes) | 15 | `102.98` | `133.64` | Decision `eligible`; inner pipeline `1.6–2.4 ms` warm (`18.5 ms` cold) |
| `ingest_document_bytes` (synthetic 1-page PDF) | 1 | `2584.06` | — | `partial` (cold OCR initialization) |
| `ingest_document_bytes` (synthetic DOCX) | 1 | `28.55` | — | `success` |
| `create_coordinated_backup` (temp DB + 1 PDF) | 1 | `169.50` | — | `4,244` byte `.tar.gz`, `integrity_check = ok` |
| `restore_coordinated_backup` (temp DB + 1 PDF) | 1 | `108.37` | — | `integrity_check = ok` |

*Note:* Synthetic benchmark accuracy (`100%` on `docs/benchmark_report.json`) is **not** claimed as real-world campus document accuracy.

---

## 2. Automated Verification Suite
Command:
```text
pytest -p no:cacheprovider -q tests
```
Exact result: **`277 passed, 0 failed, 0 skipped, 1 warning in 37.12s`** (`StarletteDeprecationWarning`).

Covers:
- Decision engine, Kleene logic, exact minimum set-cover optimizer, independent proof validator.
- Auth, PBKDF2-HMAC-SHA256, session expiry, RBAC, tenant & cross-user document isolation.
- Production startup fatal validation, security headers, CSP structural directives, CSRF `Origin` defense.
- SQLite WAL, `busy_timeout`, `foreign_keys`, versioned migrations, 3-process concurrent init, rollback, online & coordinated backup/restore, tamper rejection.
- OCR timeout, semaphore queue bounds, malformed PNG CRC handling, bounded LRU/TTL ingestion cache & rate limiter.
- `X-Request-ID`, bounded HTTP metrics, operational counters (`ocr_*`, `llm_*`, `backup_*`), disk monitor `OSError` fallback, alert deduplication, monitoring-fault isolation.

---

## 3. Blocked Tests (Docker Unavailable on Host)
- **Task A (Linux Python `3.12` wheel check & `docker compose build`)**: **BLOCKED** — Docker is not installed on this Windows host.
- **Task B (Live `docker compose up -d` + Caddy HTTPS reverse-proxy smoke test)**: **BLOCKED** — requires a Docker-capable Linux host with a domain/certificate.

---

## 4. Deployment Recommendation
- **Ready for:** Controlled single-node pilot deployment **immediately after** executing the pending Docker/Linux smoke tests in `docs/production/STEP_6_4_1_DEPLOYMENT_VERIFICATION.md`.
- **Not yet ready for:** Multi-replica horizontal scaling or high-concurrency institutional production without migrating SQLite → PostgreSQL and process-local rate-limit/cache/metrics → shared store (e.g., Redis).
