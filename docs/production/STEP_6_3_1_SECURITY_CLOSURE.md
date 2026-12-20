# Context War — Step 6.3.1 Security Closure

**Branch:** `feature/step-5a-integration-hardening`  
**Starting Commit:** `197ad65`  
**Scope:** Strict production startup validation, OCR subprocess/execution timeout and concurrency controls, malformed-PNG crash fix, CSP inline-handler audit, failed-ingestion cache exclusion, and direct-API cross-user isolation verification.

---

## 1. Initial Limitations & Root Causes
1. **Non-fatal production startup validation:** `lifespan` logged warnings for missing/placeholder audit/admin secrets, `CONTEXT_WAR_EXPOSE_DEV_TOKENS=true`, and invalid CORS origins instead of blocking startup.
2. **Unbounded OCR execution & malformed PNG crash:** `ocr_engine.py` lacked per-document timeout and concurrency controls. Additionally, `PIL.Image.verify()` raises `SyntaxError` on corrupted PNG CRC headers, which was not caught and triggered an unhandled HTTP `500`.
3. **CSP `'unsafe-inline'` dependency:** Audited exact inline handler count across the vanilla SPA:
   - `frontend/index.html`: **11** inline `on*=` attributes.
   - `frontend/app.js`: **64** inline `on*=` handlers inside dynamic HTML template strings (**75 total**).
4. **Failed ingestion caching:** `doc_ingestion.py` cached results unconditionally; failed or timed-out extractions should never stick in cache.

---

## 2. Changes Implemented
- **`backend/security_config.py` & `backend/main.py`:**
  - Added `validate_production_startup_fatal()` (fatal in production for missing/placeholder `CONTEXT_WAR_AUDIT_TOKEN`, missing/placeholder `CONTEXT_WAR_ADMIN_TOKEN`, `CONTEXT_WAR_EXPOSE_DEV_TOKENS=true`, and wildcard `*` or invalid origin scheme in `CONTEXT_WAR_ALLOWED_ORIGINS`).
  - Added `should_enforce_strict_startup()` (defaults to `true` in production; raises `RuntimeError` in FastAPI `lifespan` before accepting traffic without echoing secret values).
  - Kept `validate_production_security_config()` strictly for non-fatal operational warnings (empty CORS, optional LLM key missing, optional SMTP missing).
- **`backend/ocr_engine.py`:**
  - Added `OCR_TIMEOUT_S` (`CONTEXT_WAR_OCR_TIMEOUT_S`, default `30.0s`) and bounded semaphore `_OCR_SEMAPHORE` (`CONTEXT_WAR_MAX_CONCURRENT_OCR`, default `2`).
  - Added `run_subprocess_with_timeout(cmd, timeout_s, grace_s)` with graceful `terminate()`, forced `kill()` escalation, and handle cleanup.
  - Added `extract_text_with_timeout(provider, image_bytes, timeout_s)` returning `OCRResult(quality_status="timeout")` on timeout or queue expiration.
  - Added `SyntaxError` to `extract_text()`'s exception handler so corrupted PNG CRC headers return `quality_status="unreadable"` instead of HTTP `500`.
- **`backend/doc_ingestion.py`:**
  - Excluded `extraction_status in {"failed", "timeout"}` from `_cache_set()`.

---

## 3. CSP Audit & Remaining Inline Dependencies
- Structural directives remain enforced: `default-src 'self'`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`.
- `'unsafe-inline'` in `script-src`/`style-src` remains temporarily required because of the **75 audited inline handlers** (`11` in `index.html`, `64` in `app.js`). Removing it requires a dedicated future refactor migrating dynamic template `onclick` attributes to delegated `addEventListener` handlers.

---

## 4. Resource-Bound & Multi-Instance Limitations
- Rate limiting (`CONTEXT_WAR_MAX_RATE_KEYS=2048`) and ingestion caching (`CONTEXT_WAR_INGESTION_CACHE_MAX=128`, `TTL=1800s`) are **process-local** and safe for the planned single-worker SQLite deployment. Multi-worker or multi-replica deployments require shared state (e.g., Redis) or ingress-level rate limiting.
