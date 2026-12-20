# Context War — Step 6.1 Production Readiness & Deployment Architecture Audit

**Audit Type:** Read-only architecture, security, reliability, and deployment assessment  
**Branch Verified:** `feature/step-5a-integration-hardening`  
**Commit Verified:** `37a1b2b` (`feat(qa): Step 5B.6 cache-busting, Authority Trail responsive & accessibility pass`)  
**Working Tree:** Clean (no uncommitted modifications at audit start)  
**Assessment Verdict:** **NOT YET PRODUCTION-READY** — core decision engine, auth primitives, and frontend UX are mature and tested (`240` passing tests), but critical operational, database-concurrency, security-header, and deployment-packaging gaps must be resolved before serving real multi-user production traffic.

---

## 1. Executive Summary

Context War is a well-structured hybrid AI + deterministic campus placement eligibility engine built on FastAPI, vanilla JavaScript SPA, SQLite, PyMuPDF/python-docx/RapidOCR, and optional Gemini/OpenAI structured extraction.

### What Is Already Strong (Verified)
- **Strict API & deterministic reasoning core:** `POST /api/context-war` separates LLM extraction from deterministic policy resolution, Kleene three-valued logic, exact minimum set-cover proof optimization, and independent proof validation (`backend/pipeline.py`, `backend/evaluator.py`, `backend/optimizer.py`, `backend/proof_validator.py`).
- **Hardened auth primitives:** PBKDF2-HMAC-SHA256 with `210,000` iterations (`backend/auth.py:162`), `HttpOnly` + `SameSite=Lax` + `Secure` (in production) session cookies (`backend/auth.py:527-588`), constant-time secret header comparison via `hmac.compare_digest` (`backend/security_config.py:64`), fail-closed `CONTEXT_WAR_ENV` default (`production`), and no wildcard CORS fallback (`backend/security_config.py:90-108`).
- **File-upload safety guards:** `10 MB` upload cap (`backend/library.py:24`), magic-byte file signature checks (`validate_file_signature`), `MAX_PDF_PAGES=50` (`backend/doc_ingestion.py:19`), and `50 MB` DOCX zip-bomb guard (`backend/doc_ingestion.py:20`).
- **External call timeouts & structured logging:** Explicit timeouts on Gemini/OpenAI HTTP calls (`15s` in `backend/extractor.py:1029,1057`), assistant calls (`12s` in `backend/assistant.py:177`), and SMTP (`10s` in `backend/email_provider.py:39`); structured JSON logs omit raw document text (`backend/observability.py:65-74`).
- **Static asset cache invalidation:** SHA-256 content-hash `?v=<10-hex>` query versioning on `/static/styles.css` and `/static/app.js` with `Cache-Control: no-cache` on `GET /` (`backend/main.py:468-497`).

### Top Blockers Before Production Deployment
1. **SQLite concurrency & schema lifecycle:** No `PRAGMA journal_mode=WAL`, no `PRAGMA busy_timeout`, no `PRAGMA foreign_keys=ON`, hardcoded `DB_PATH` in multiple modules (`storage.py`, `observability.py`), and `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE` executed on every connection.
2. **Single-process mutable state:** Unbounded in-memory `_RATE_BUCKETS` (`backend/main.py:72`) and `_INGESTION_CACHE` (`backend/doc_ingestion.py:125`) cause memory growth over time and fail to share state across multiple workers.
3. **Missing deployment artifacts & dependency lockfile:** No `Dockerfile`, `docker-compose.yml`, `Procfile`, CI/CD workflow, or pinned lockfile (`requirements.txt` uses open `>=` ranges).
4. **Missing global security headers & startup config enforcement:** No `Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy`, or global `X-Content-Type-Options: nosniff`; `validate_production_security_config()` is never invoked at app startup; no FastAPI `lifespan` hook exists.
5. **Fake-positive health checks:** `GET /health` and `GET /api/observability/health` return static `"ok"` / `"ready"` strings without probing SQLite connectivity, disk writability, or RapidOCR availability.

---

## 2. Verified Architecture

| Layer | Key Modules | Responsibility |
| --- | --- | --- |
| **HTTP / API** | `backend/main.py`, `backend/auth_routes.py`, `backend/library_routes.py` | FastAPI app, CORS, sliding-window rate limiter, route registration, static SPA serving with asset hashing |
| **Auth & Security** | `backend/auth.py`, `backend/security_config.py`, `backend/email_provider.py` | PBKDF2-HMAC-SHA256 auth, cookie sessions, RBAC, email verification/reset, constant-time audit/admin tokens |
| **Ingestion & OCR** | `backend/doc_ingestion.py`, `backend/ocr_engine.py`, `backend/library.py` | Multi-format PDF/DOCX/image parsing, RapidOCR (`dpi=200`), SHA-256 content-hash caching, local disk storage |
| **Decision Engine** | `backend/pipeline.py`, `backend/extractor.py`, `backend/resolver.py`, `backend/evaluator.py`, `backend/optimizer.py`, `backend/proof_validator.py` | 4-layer extraction → provenance/policy resolution → Kleene 3-valued logic → exact min set-cover → proof validator |
| **Explainability** | `backend/decision_dna.py`, `backend/knowledge_graph.py`, `backend/uncertainty.py`, `backend/replay.py`, `backend/assistant.py` | Decision DNA, Knowledge Graph, Uncertainty report, run replay/diff, contextual Q&A assistant |
| **Persistence** | `backend/storage.py`, `backend/observability.py`, `backend/library.py`, `backend/auth.py`, `backend/replay.py` | Single SQLite file (`data/context_war.db`) + local binary storage (`data/library_files/user_<id>/`) |
| **Frontend** | `frontend/index.html`, `frontend/app.js`, `frontend/styles.css` | Vanilla JS SPA with 8 views, zero build step |

### Notable Architectural Gaps
- **No FastAPI `lifespan` hook:** Initialization happens lazily on every DB connection rather than cleanly at startup with graceful shutdown.
- **No reverse-proxy awareness:** `rate_limit_and_safe_errors` reads `request.client.host` directly (`backend/main.py:81`), so behind a reverse proxy all traffic may collapse into one IP bucket unless proxy headers are properly configured and trusted.
- **Synchronous handlers on CPU/IO work:** Document extraction, OCR (`dpi=200`), and external LLM HTTP calls execute synchronously inside FastAPI threadpool routes without a dedicated background worker queue or per-document OCR timeout.

---

## 3. Database & File Storage Assessment

### Database (`data/context_war.db`)
- **Hardcoded path:** `DB_PATH = Path(__file__).resolve().parent.parent / "data" / "context_war.db"` is duplicated in `backend/storage.py:11` and `backend/observability.py:13` with no `DATABASE_URL` or `CONTEXT_WAR_DB_PATH` env override.
- **Missing SQLite pragmas:**
  - `PRAGMA journal_mode=WAL` — **NOT SET** (concurrent reads/writes risk `database is locked` errors).
  - `PRAGMA busy_timeout` — **NOT SET** (writes fail immediately on lock contention).
  - `PRAGMA foreign_keys=ON` — **NOT SET** (relational integrity between users, orgs, sessions, and documents is not enforced by SQLite).
- **Schema migrations:** `_get_conn()` executes `CREATE TABLE IF NOT EXISTS` and `ALTER TABLE` dynamically per connection in `storage.py:18-40`, `library.py:104+`, and `observability.py:27-46`. No versioned migration framework (e.g., Alembic or numbered SQL migrations) exists.
- **Tenant isolation:** `storage.py:_scope_clause()` isolates cases by `org_id` or `owner_user_id`, while anonymous cases have `owner_user_id IS NULL AND org_id IS NULL` and are readable by anyone (`user_can_access_row`, `storage.py:135-144`).
- **Suitability verdict:** SQLite **is suitable** for single-node, low-to-moderate campus/hackathon deployments **once WAL mode, busy_timeout, foreign_keys, single-worker/controlled writes, and automated backups are added**. For multi-replica horizontal scaling or high concurrent ingestion, PostgreSQL is required.

### File Storage (`data/library_files/`)
- **Local filesystem only:** Files are stored in `data/library_files/user_<id>/` (`backend/library.py:23`). Without a persistent mounted volume (or S3-compatible object storage), uploads are **lost on container redeployment**.
- **Test-artifact pollution check:** Local `data/library_files/` currently contains directories for multiple historical test users (`user_27` through `user_199`). Production environments must isolate runtime data directories from test runs.
- **Backup & consistency:** No automated backup/restore script exists covering both `data/context_war.db` and `data/library_files/`. A crash between DB commit and disk write can leave orphaned files or dangling DB rows.

---

## 4. Security Assessment

| Area | Status | Evidence | Risk Class |
| --- | --- | --- | --- |
| Password hashing | Strong | `PBKDF2-HMAC-SHA256`, `210,000` iterations (`backend/auth.py:162`) | OK |
| Session cookies | Strong | `HttpOnly`, `SameSite=Lax`, `Secure` in production (`backend/auth.py:527-588`) | OK |
| Dev token exposure | Strong | Requires explicit `CONTEXT_WAR_ENV=development` AND `CONTEXT_WAR_EXPOSE_DEV_TOKENS=true` (`backend/security_config.py:37-41`) | OK |
| Secret comparison | Strong | `hmac.compare_digest` (`backend/security_config.py:64`) | OK |
| CORS policy | Strong | No wildcard `*` fallback in production (`backend/security_config.py:90-108`) | OK |
| Audit token fail-closed | Strong | `_require_audit_authorization()` fails closed in production (`backend/main.py:149-164`) | OK |
| Startup config check | Gap | `validate_production_security_config()` defined in `backend/security_config.py:78` but **never called on startup** | Config-dependent risk |
| Global HTTP security headers | Missing | `X-Content-Type-Options: nosniff` only set in `library_routes.py:71`; no HSTS, CSP, `X-Frame-Options`, or `Referrer-Policy` middleware | Missing defense-in-depth |
| Rate limiter | Weak | In-memory `_RATE_BUCKETS` (`backend/main.py:72`) has no eviction, is single-process, and trusts raw `request.client.host` | Availability / DoS risk |
| Public analysis endpoints | Design note | `POST /api/context-war`, `GET /api/cases`, `POST /api/analyze`, `POST /api/score`, `POST /api/assistant` do not require authentication | Config-dependent risk (quota/DB spam if exposed publicly) |
| Upload security | Strong baseline | `10 MB` cap, magic-byte signature validation, `50 MB` DOCX zip-bomb guard (`backend/library.py:24`, `backend/doc_ingestion.py:20`) | OK (add OCR timeout & image pixel-bomb cap) |
| Sensitive logs | Good baseline | Structured JSON log omits raw document text (`backend/observability.py:63-74`) | OK |
| Secret exposure check | Clean | `.env` is gitignored; no credentials included in this audit report | OK |

---

## 5. Document Processing & AI Reliability Assessment

- **Ingestion safeguards:** `MAX_PDF_PAGES=50` (env-configurable), `MAX_DOCX_UNCOMPRESSED_BYTES=50 MB`, and `10 MB` upload cap protect against basic oversized/zip-bomb payloads.
- **Unbounded ingestion cache:** `_INGESTION_CACHE` (`backend/doc_ingestion.py:125`) caches `IngestedDocumentResult` objects in RAM indefinitely with no max-size, LRU, or TTL eviction. Under sustained unique uploads, RSS memory will grow continuously.
- **OCR CPU/memory risk:** `page.get_pixmap(dpi=200)` (`backend/doc_ingestion.py:244`) + `RapidOCR()` (`backend/ocr_engine.py:72`) runs synchronously with **no per-page or per-document timeout** and no maximum image pixel dimensions (`PIL.Image.MAX_IMAGE_PIXELS` not explicitly tuned).
- **LLM reliability:** `extractor.py` enforces `timeout=15.0` on Gemini/OpenAI requests and falls back cleanly to deterministic NLP extraction when providers fail or are unconfigured. However, there is no exponential backoff/circuit breaker for repeated 429/5xx provider errors, and `POST /api/context-war` does not distinguish live-LLM vs fallback execution inside the strict competition response (by design; available in internal audit/telemetry).

---

## 6. Deployment Compatibility

| Requirement | Current State | Production Requirement |
| --- | --- | --- |
| Python version | Developed/tested on Python `3.14` | Verify RapidOCR/ONNX wheel availability in target Linux container image (typically Python `3.11`/`3.12`) |
| Dependencies | `requirements.txt` uses unpinned `>=` ranges (9 packages) | Generate pinned lockfile (`requirements.lock` / `pip-compile` / `uv.lock`) |
| Containerization | Missing (`Dockerfile` / `.dockerignore` absent) | Add multi-stage non-root `Dockerfile` with persistent `/data` volume |
| ASGI server | Uvicorn (`--host 127.0.0.1 --port 8000` locally) | Run Uvicorn/Gunicorn with `--proxy-headers`, single worker for SQLite (or migrate to Postgres for multi-worker) |
| Env vars | `.env.example` exists | Enforce required production secrets at startup (`CONTEXT_WAR_ENV=production`, `CONTEXT_WAR_AUDIT_TOKEN`, `CONTEXT_WAR_ADMIN_TOKEN`, `CONTEXT_WAR_ALLOWED_ORIGINS`, SMTP, optional LLM key) |
| Static assets | Served by FastAPI with `?v=<sha256>` cache-busting | Ready as-is for PaaS/container; optional CDN offloading later |
| HTTPS / TLS | Assumed at reverse proxy (`Secure` cookies enabled in prod) | Configure TLS termination & HSTS at Nginx/Cloudflare/PaaS ingress |

---

## 7. Observability & Operations

- **What operators CAN diagnose today:**
  - Per-request `request_id` (`req-<hex>`) and per-layer timings (`extraction_ms`, `resolution_ms`, `evaluation_ms`, `optimization_ms`) emitted as structured JSON logs and stored in `telemetry_events`.
  - Aggregated metrics via `GET /api/observability/metrics`.
- **What operators CANNOT diagnose today:**
  - **Real readiness:** `GET /health` and `GET /api/observability/health` return static `"ok"` / `"ready"` without executing `SELECT 1` on SQLite, checking disk free space, or verifying RapidOCR initialization.
  - **Request correlation header:** `X-Request-ID` is not accepted/propagated consistently on all API responses via middleware.
  - **Alerting / metrics export:** No Prometheus `/metrics` endpoint, error-rate alerting, or structured log shipping configuration.
  - **Log/DB growth management:** No retention/pruning policy for `telemetry_events` or `cases`.

---

## 8. Performance & Capacity (Measured vs `NOT MEASURED`)

- **Deterministic pipeline latency (synthetic benchmark, measured in Step 4.1):** Mean `1.23–1.55 ms`, P95 `1.71–2.18 ms` per case (`docs/benchmark_report.json`).
- **Live mixed analyses (local SQLite telemetry):** Observed `avg_processing_ms ≈ 40.28 ms` (`1513` analyses) during Step 5B.3 QA (dominated by extraction when LLM is active).
- **NOT MEASURED (must benchmark in Step 6.6):**
  - Peak RSS memory under concurrent 50-page scanned PDF OCR uploads.
  - OCR throughput (pages/sec) on target Linux container CPU.
  - SQLite write-lock latency under 10–50 concurrent users.
  - Gemini/OpenAI p95 latency and rate-limit recovery under load.
  - Disk growth rate per 1,000 uploaded documents and telemetry rows.

---

## 9. Failure-Scenario Matrix

| # | Scenario | Existing Handling | Potential Impact | Recovery | Required Mitigation |
| --- | --- | --- | --- | --- | --- |
| 1 | DB unavailable / locked | No `WAL` or `busy_timeout`; HTTP 500 JSON | Failed writes & logins | Manual restart | Enable `WAL`, `busy_timeout`, readiness probe |
| 2 | Restart during upload | Partial disk write possible | Orphaned file or failed row | Manual cleanup | Write to temp file + atomic `os.replace`, DB transaction |
| 3 | AI provider timeout | `15s` timeout + deterministic fallback | Slower response, lower extraction richness | Automatic fallback | Add circuit breaker + provider health status |
| 4 | OCR failure | Caught per document; marked `failed`/`needs_review` | Unextracted text surfaced honestly | User retry via UI | Add per-document OCR timeout & memory cap |
| 5 | Disk full | Unhandled `OSError` → HTTP 500 | Uploads, DB writes, logs fail | Manual cleanup | Disk-space check in `/ready`, retention policy |
| 6 | Email provider down | `10s` SMTP timeout; provider interface | Verification/reset delayed | Manual retry | Queue/retry + operator error alert |
| 7 | Session expires mid-analysis | Frontend handles 401 on Library/History | Loss of unsaved Library edit | Re-login | Preserve Workspace state; surface clear prompt |
| 8 | Two users edit same resource | Last-write-wins `PATCH` | Silent overwrite | None | Add optimistic `updated_at` / ETag check |
| 9 | Multiple workers on SQLite | Unsafe without `WAL` / `busy_timeout` | `database is locked` errors | Retry | Single worker or PostgreSQL migration |
| 10 | File storage unavailable | Unhandled error → HTTP 500 | Preview/download/upload fail | Restore volume | Readiness check + backup/object storage |
| 11 | Malformed document | Magic-byte + ZIP-bomb + error handling | Safely rejected (`400`/`422`/`failed`) | None needed | Add image pixel-bomb cap |
| 12 | Incompatible schema deploy | Ad-hoc `ALTER TABLE` in `_get_conn()` | Partial migration failure | Manual SQL fix | Versioned migrations + pre-deploy backup |

---

## 10. Prioritized Risk Register

| ID | Category | Severity | Likelihood | Evidence | Impact | Recommended Fix | Phase |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R-01 | Database | **High** | High | No `WAL`, `busy_timeout`, or `foreign_keys` in `storage.py`, `library.py`, `observability.py` | Lock contention, broken referential integrity | Enable pragmas + centralize DB helper & `CONTEXT_WAR_DB_PATH` | 6.2 |
| R-02 | Memory | **High** | Medium | Unbounded `_INGESTION_CACHE` (`doc_ingestion.py:125`) & `_RATE_BUCKETS` (`main.py:72`) | Gradual OOM under long uptime | Replace with bounded LRU/TTL caches | 6.3 / 6.5 |
| R-03 | Deployment | **High** | High | No `Dockerfile`, lockfile, or persistent-volume config | Non-reproducible deploys, lost uploads | Add pinned deps, `Dockerfile`, volume & startup checks | 6.4 |
| R-04 | Security | **High** | Medium | Missing global HSTS, CSP, `X-Frame-Options`, `Referrer-Policy`, `nosniff` | Clickjacking, MIME sniffing, downgrade risk | Add global security-headers middleware | 6.3 |
| R-05 | Security | **Medium** | Medium | `validate_production_security_config()` never called on startup | Silent misconfiguration in prod | Call in FastAPI `lifespan`; fail/warn loudly | 6.3 |
| R-06 | Operations | **Medium** | High | Static `/health` & `/api/observability/health` responses | Orchestrator routes traffic to unhealthy pods | Implement real DB + storage `/ready` probe | 6.5 |
| R-07 | Security / Cost | **Medium** | Medium | Unauthenticated `/api/context-war`, `/api/analyze`, `/api/assistant` | External abuse / LLM quota burn | Enforce strict per-IP/per-route rate limits or API keys for public mode | 6.3 |
| R-08 | Reliability | **Medium** | Low | No OCR timeout or explicit image pixel limit | CPU/RAM stall on hostile images | Add per-doc timeout + `MAX_IMAGE_PIXELS` cap | 6.5 |
| R-09 | Data Safety | **Medium** | Medium | No automated DB + file backup/restore procedure | Permanent data loss on disk failure | Automated backup script & restore drill | 6.2 / 6.4 |
| R-10 | Database | **Low** | Low | Ad-hoc `CREATE/ALTER TABLE` per connection | Fragile schema upgrades | Versioned migrations run once at startup | 6.2 |

---

## 11. Recommended Deployment Architecture

For initial real-world institutional pilot (single campus / low-to-moderate concurrent users):
- **Ingress / Reverse Proxy:** HTTPS termination (Caddy / Nginx / Cloudflare / PaaS TLS), HSTS, request body size limit (`12 MB`), trusted `X-Forwarded-For`.
- **Application Container:** Python `3.11`/`3.12` slim Linux image, non-root user, pinned dependencies, single Uvicorn worker (when using SQLite + WAL) or Gunicorn/Uvicorn multi-worker (after migrating to PostgreSQL).
- **Persistent Storage:** Dedicated mounted volume for `/data` containing `context_war.db` (WAL) and `library_files/`, backed up nightly to encrypted off-host storage.
- **Secrets:** Injected solely via runtime environment variables (never baked into images or committed to Git).
- **Scale-out path:** Swap SQLite → managed PostgreSQL, local `library_files/` → S3-compatible object storage, and in-memory rate-limit/cache → Redis only when concurrent multi-node traffic justifies the added complexity.

---

## 12. Ordered Step 6 Implementation Roadmap

1. **Step 6.2 — Database & Data Reliability:** Centralize `CONTEXT_WAR_DB_PATH`, enable `WAL` + `busy_timeout` + `foreign_keys=ON`, move schema initialization out of per-call `_get_conn()` into versioned startup migrations, add atomic file writes, and create backup/restore scripts.
2. **Step 6.3 — Production Security & Resource Bounds:** Add FastAPI `lifespan` invoking `validate_production_security_config()`, add global security headers middleware, bound `_RATE_BUCKETS` and `_INGESTION_CACHE` (LRU/TTL), add proxy-header documentation, and tighten rate limits on unauthenticated AI endpoints.
3. **Step 6.4 — Deployment & Infrastructure Packaging:** Generate pinned dependency lockfile, add non-root `Dockerfile`, `.dockerignore`, `docker-compose.yml` (with persistent `/data` volume), and document production environment variables.
4. **Step 6.5 — Observability & Failure Recovery:** Upgrade `/api/observability/health` (and add `/ready`) to probe SQLite, disk space, and OCR availability; propagate `X-Request-ID` header; add OCR timeout/pixel guard and log/telemetry retention pruning.
5. **Step 6.6 — Real-World Load & Validation:** Measure all `NOT MEASURED` items (OCR peak RSS, concurrent SQLite writes, real scanned academic documents, LLM fallback latency) and execute a backup/restore drill.
6. **Step 6.7 — Production Acceptance Sign-Off:** Final security scan, deployment dry-run from clean container, and go-live checklist review.

---

## 13. Unverified Assumptions & `NOT MEASURED` Items

- Target cloud/PaaS provider, expected concurrent user count, and institutional compliance requirements (e.g., data residency, retention periods) are **unspecified**.
- RapidOCR/ONNX wheel compatibility on Linux Python `3.14` vs `3.11`/`3.12` is **unverified**.
- Real-world scanned academic document accuracy (outside the 200-case synthetic corpus) is **NOT MEASURED**.
- Peak memory/CPU under concurrent OCR uploads and SQLite write contention are **NOT MEASURED**.
- SMTP deliverability (SPF/DKIM/DMARC) against a live production mail provider is **unverified**.
