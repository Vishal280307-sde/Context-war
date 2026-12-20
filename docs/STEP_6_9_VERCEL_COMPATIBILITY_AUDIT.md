# Context War — Step 6.9 Vercel Deployment Compatibility Audit

**Branch:** `feature/step-6-9-vercel-compatibility`  
**Starting `origin/main` Commit:** `1310394` (includes Step 6.8 `cb32191` & `BEGIN IMMEDIATE` migration fix)  
**Full Regression Baseline:** `pytest -p no:cacheprovider -q` → **`277 passed, 0 failed, 0 skipped, 1 warning in 36.59s`**  
**Application Code Modified:** None (audit-only)

---

## 1. Overall Compatibility Assessment
**Verdict: `PARTIAL` — Not drop-in ready for Vercel Serverless without external persistence.**

The **frontend SPA**, **FastAPI routing/decision engine**, and **Python dependency bundle size** can run on Vercel today, **but** SQLite persistence (`data/context_war.db`), local uploaded files (`data/library_files/`), and local backups (`data/backups/`) **FAIL** on Vercel's ephemeral serverless filesystem (only `/tmp` is writable, and it is wiped across cold starts and never shared across concurrent invocations).

---

## 2. Measured Python Package Sizes vs Official Vercel Limits
Measured directly on the local host (Windows Python `3.14`; Linux wheels may differ slightly):

| Package | Measured Uncompressed Size |
| --- | --- |
| `cv2` (`opencv-python`) | `126.2 MB` |
| `pymupdf` | `104.6 MB` |
| `onnxruntime` | `52.5 MB` |
| `numpy` | `31.4 MB` |
| `PIL` (`pillow`) | `15.6 MB` |
| `rapidocr_onnxruntime` | `13.2 MB` |
| `docx` (`python-docx`) | `2.3 MB` |
| `fastapi` | `1.7 MB` |
| **Total core measured stack** | **`~347.5 MB`** |

According to official Vercel documentation:
- Vercel's default Python serverless uncompressed bundle limit is **500 MB** (and **Large Functions** on Fluid Compute support up to **5 GB** via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`).
- Therefore, bundle size alone is **`PARTIAL` (fits under 500 MB default, monitor Linux wheel size via `VERCEL_ANALYZE_BUILD_OUTPUT=1`)**, **not** a hard block — though cold-start latency and CPU duration for OCR must be benchmarked on Vercel.

---

## 3. Component Compatibility Matrix

| Component | Existing Implementation | Vercel Compatibility | Risk | Required Change for Vercel |
| --- | --- | --- | --- | --- |
| **Frontend SPA** | `frontend/index.html`, `styles.css`, `app.js` (zero build step) | **PASS** | Low | Serve via Vercel static output / rewrite rules |
| **FastAPI Entrypoint** | `backend/main.py` (`app = FastAPI(...)`) | **PASS** | Low | Add thin `api/index.py` re-exporting `app` + `vercel.json` |
| **Decision Engine** | `evaluator.py`, `resolver.py`, `optimizer.py`, `proof_validator.py` | **PASS** | Low | None (pure Python, `~1.6–2.4 ms` warm) |
| **SQLite Database** | `data/context_war.db` (WAL, `BEGIN IMMEDIATE`, `foreign_keys`) | **FAIL** | **Critical** | Must migrate to managed **PostgreSQL** (e.g., Neon / Supabase / Vercel Postgres) |
| **Uploaded Document Storage** | `data/library_files/user_<id>/` | **FAIL** | **Critical** | Must move binary storage to object storage (e.g., **Vercel Blob** or **S3/R2**) |
| **Coordinated Backup/Restore** | Local `.tar.gz` under `data/backups/` | **FAIL** | High | Replace with managed DB snapshots/PITR + object storage versioning |
| **RapidOCR & PDF Ingestion** | `pymupdf`, `opencv-python`, `onnxruntime`, `rapidocr-onnxruntime` (`~347.5 MB`) | **PARTIAL** | Medium | Verify Linux wheels + cold-start latency; move OCR to a lightweight external worker only if timeouts/OOM occur |
| **Rate Limiter / Cache / Metrics** | Process-local `OrderedDict` / `deque` | **PARTIAL** | Medium | Safe for low-traffic preview; use Vercel Firewall / Redis (Upstash) for production |
| **Auth, Cookies, CSRF, CSP** | `HttpOnly`/`SameSite=Lax`/`Secure`, `Origin` check, CSP | **PASS** | Low | Set `CONTEXT_WAR_ALLOWED_ORIGINS` & `CONTEXT_WAR_ENABLE_HSTS=true` in Vercel env |
| **Startup Validation** | `lifespan` raises on missing/placeholder secrets | **PASS** | Low | Configure mandatory secrets in Vercel Project Environment Variables |
| **Health & Readiness** | `/health`, `/ready`, `/api/observability/health` | **PASS** | Low | Update `/ready` to probe Postgres + object storage after migration |

---

## 4. Recommended Minimum Vercel-First Architecture
To keep cost low, reliability high, and avoid unnecessary services:
1. **Frontend + FastAPI API:** Deploy on **Vercel** (static frontend + Python FastAPI entrypoint).
2. **Database:** Replace SQLite in production with a single managed **PostgreSQL** instance (free/low-cost tier on Neon or Supabase), keeping SQLite strictly for local dev/tests.
3. **Document Storage:** Replace local `data/library_files/` with **Vercel Blob** or **Cloudflare R2 / S3**.
4. **OCR:** Start with in-function OCR on Vercel Fluid Compute (verify Linux bundle & cold start first). **Only** split OCR into a separate worker if real PDFs hit timeout/memory limits.
5. **Backups:** Rely on managed PostgreSQL automated backups + object storage versioning instead of local `.tar.gz` archives.

*(No specific pricing figures are invented — verify current provider tiers on Vercel, Neon, Supabase, and R2 before provisioning.)*

---

## 5. Exact Blockers Before Step 6.10 (Vercel Preview Deployment)
1. **SQLite persistence blocker:** Data written to `data/context_war.db` will NOT persist across serverless invocations.
2. **Local upload storage blocker:** Files written to `data/library_files/` will disappear across invocations.
3. **Missing Vercel entrypoint & routing config:** No `api/index.py` or `vercel.json` yet (intentionally deferred until architecture approval).
4. **Unverified Linux bundle build:** Build logs with `VERCEL_ANALYZE_BUILD_OUTPUT=1` must confirm actual Linux wheel size and RapidOCR execution.

---

## 6. Recommended Implementation Sequence
1. **Step 6.10A — Storage & DB Abstraction:** Introduce minimal Postgres adapter (keeping SQLite fallback for local dev/pytest) and object-storage adapter (keeping local disk fallback for dev/pytest).
2. **Step 6.10B — Vercel Entrypoint & Preview Deploy:** Add `api/index.py` + `vercel.json`, configure Preview environment variables, deploy Preview, and run live smoke test (login, upload, OCR, analysis, proof explorer, restart persistence).
3. **Step 6.10C — Production Cutover:** Configure production domain (automatic Vercel HTTPS/TLS), HSTS, allowed origins, backup policy, and final acceptance verification.

**Step 6.10 has NOT been started. Waiting for approval before making any infrastructure changes.**
