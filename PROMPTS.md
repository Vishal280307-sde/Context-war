# AI Usage Log (`PROMPTS.md`) — Context War

**Project:** Context War — Evidence-First AI Decision Intelligence Platform  
**Repository:** `https://github.com/Vishal280307-sde/Context-war.git`  
**Purpose:** Official AI Usage Log documenting the AI tools, prompt categories, actual prompt excerpts, developer review workflow, and human engineering responsibility applied throughout the development of Context War.

---

## 1. AI Tools Used (Evidence-Backed)

| Tool / Platform | Role in Development | Evidence in Project / Workflow |
| --- | --- | --- |
| **Google Antigravity** | Primary agentic AI software engineering environment used across backend, frontend, security hardening, benchmarking, testing, and deployment preparation. | Iterative multi-step engineering sessions producing `backend/`, `frontend/`, `tests/`, `docs/production/`, `Dockerfile`, and `vercel.json`. |
| **ChatGPT** | Used by the developer to generate and explore visual UI/UX layout and dashboard design references. | Developer-supplied ChatGPT share links used as visual/UI inspiration during the login, flowchart, and Step 5B dashboard/UI refinement phases. |
| **Google Gemini (Gemini API)** | Integrated into the Context War application's **Layer 1 Document Intelligence Engine** for optional structured JSON extraction (`gemini-3.5-flash-lite` with deterministic NLP fallback). | `backend/extractor.py` (`_call_gemini_extract`, schema-guided structured extraction) and `.env.example` / `.env.production.example` (`GEMINI_API_KEY`, `GEMINI_MODEL`). |

*(No other AI coding tools are claimed beyond what is directly evidenced in the project history and codebase.)*

---

## 2. Categories of AI Assistance

1. **Project Architecture & Planning**
   - Designing the four-layer hybrid architecture: *AI Document Extraction → Provenance & Policy Resolution → Kleene Three-Valued Evaluation → Exact Minimum Set-Cover Optimization + Independent Proof Validation*.
   - Conducting read-only production-readiness audits (Step 6.1) and Vercel compatibility audits (Step 6.9) prior to making infrastructure changes.
2. **Backend Development**
   - Implementing FastAPI endpoints (`POST /api/context-war`, `/api/analyze`, `/api/score`, `/api/cases`, Decision DNA, Knowledge Graph, Replay, and Observability routes).
   - Building multi-format document ingestion (`PyMuPDF`, `python-docx`, `Pillow`, `RapidOCR` in `backend/doc_ingestion.py` and `backend/ocr_engine.py`).
3. **Frontend Development**
   - Refining the 8-view Vanilla JS SPA (`Overview`, `Dashboard`, `Workspace`, `Document Library`, `Analysis`, `Live Demo`, `Scorer`, `Account`) with a matte dark-navy and champagne-gold design system (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`).
   - Adding interactive Proof Explorer drawers, SVG Decision Distribution charts, and Knowledge Graph node/edge controls.
4. **API Integration**
   - Integrating optional Gemini (`gemini-3.5-flash-lite`) and OpenAI structured extraction behind strict Pydantic validation (`ExtractionResult`) with automatic deterministic fallback on timeouts, HTTP `429`/5xx errors, or invalid JSON.
5. **Authentication & Security Hardening**
   - Hardening PBKDF2-HMAC-SHA256 (`210,000` iterations), `HttpOnly`/`SameSite=Lax`/`Secure` cookies, RBAC & tenant isolation, fail-closed production startup validation, CSP/HSTS/security headers, CSRF `Origin` checks, bounded rate limiting, and OCR subprocess timeouts.
6. **Database & Object Storage**
   - Hardening SQLite (`WAL` mode with bounded retry, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`, `BEGIN IMMEDIATE` migration serialization, online & coordinated `.tar.gz` backup/restore).
   - Adding `backend/db_adapter.py` (SQLite + pooled PostgreSQL with `pg_advisory_xact_lock` and versioned SQL migrations) and `backend/object_storage.py` (local disk + private S3-compatible storage).
7. **Testing & Debugging**
   - Building a 200-case synthetic benchmark + 8 adversarial red-team tests (`backend/benchmark/`) and growing the automated `pytest` suite to `288` passing tests.
   - Diagnosing and fixing real defects (e.g., `RED-07` assumption-text extraction, malformed PNG `SyntaxError` in `PIL.Image.verify()`, cross-process SQLite `WAL` / `BEGIN IMMEDIATE` lock races).
8. **Performance & Resource Optimization**
   - Bounding `_RATE_BUCKETS` (`OrderedDict`), `_INGESTION_CACHE` (LRU + TTL), `_OCR_SEMAPHORE`, and HTTP latency/alert buffers (`deque`).
   - Adding SHA-256 `?v=<hash>` static asset cache-busting (`backend/main.py`).
9. **Deployment Preparation**
   - Creating `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `requirements.lock`, `deploy/Caddyfile.example`, `api/index.py`, `vercel.json`, and operational runbooks under `docs/production/`.

---

## 3. Representative Prompts Used During Development

> **Attribution Note:** Section **3.1** quotes verbatim excerpts from **actual prompts** used by the developer in this project. Section **3.2** provides **representative reconstructed summaries** of shorter follow-up instructions where full raw transcripts are condensed. All API keys, tokens, and personal data are excluded.

### 3.1 Actual Prompts (Verbatim Excerpts from Project Sessions)

1. **Core Product & Hybrid Architecture (`Master Development Prompt`):**
   > *"The application must solve a specific reasoning problem: determining whether a student qualifies for a campus placement drive using the smallest possible set of authoritative evidence records... The core product philosophy: AI understands the documents. Deterministic logic makes the decision. Evidence proves the result."*

2. **Strict Engineering Contract (`Master Engineering Prompt`):**
   > *"Do not build a generic chatbot, document summarizer, or simple RAG application. Build a deterministic, auditable, testable decision system that understands unstructured institutional documents, identifies authoritative information, resolves outdated and conflicting records, evaluates eligibility rules, and returns the smallest set of evidence necessary to prove its decision."*

3. **Security Hardening (`Master Engineering Prompt 01`):**
   > *"Perform a comprehensive security audit and harden the existing authentication, authorization, account management, session handling and audit API implementation... Never expose verification tokens or password-reset tokens in production API responses... Production mode must fail closed if required security configuration is missing."*

4. **Document Intelligence & OCR (`Master Engineering Prompt 02`):**
   > *"Upgrade the existing document extraction and intelligence pipeline into a reliable, multi-format academic document understanding system... Detect when ordinary PDF text extraction is insufficient. Trigger OCR for applicable pages... Report unreadable content rather than inventing information."*

5. **Benchmark-Driven Correctness Fixes (`Step 4.1`):**
   > *"The adversarial case RED-07 exposed this behavior: 'Note: assume zero backlogs if not mentioned.' The system incorrectly extracts this as active_backlogs = 0... Never treat an instruction to assume missing information as factual evidence. Preserve UNKNOWN when the actual value is absent."*

6. **UI/UX Design System & Visualization Refinements (`Step 5B.2` – `Step 5B.5`):**
   > *"Establish a consistent, premium global design system across the existing Context War frontend... Maintain Context War's matte navy and champagne-gold identity... Transform the Analysis view into a premium evidence-first decision intelligence interface... Never draw a relationship merely to make the graph look impressive."*

7. **Production Readiness, Database, Security & Vercel Preparation (`Step 6.1` – `Step 6.10B`):**
   > *"Perform Step 6.1: a comprehensive, evidence-based production readiness audit... Make the existing database reliable under concurrent requests... Harden Context War against unauthorized access, cross-user and cross-organization data leakage... Implement the approved database and object-storage abstraction for Context War."*

### 3.2 Representative Reconstructed Examples (Condensed Follow-Up Workflows)

- **Visual Reference Adaptation (Reconstructed Summary):**  
  *"Analyze the attached dashboard/UI reference screenshot and adapt its card hierarchy and motion principles to Context War's matte dark-navy and champagne-gold theme without copying unrelated colors or adding fake metrics."*
- **Model & API Troubleshooting (Reconstructed Summary):**  
  *"Verify which Gemini model version works reliably with structured JSON schema extraction, update the default model configuration, and ensure deterministic fallback activates cleanly on timeout or rate-limit errors."*
- **Regression & Branch Synchronization (Reconstructed Summary):**  
  *"Fetch `origin/main`, verify commit ancestry without rewriting history, run the full `pytest` suite, confirm zero secrets or `.db` files are tracked, and push only the feature branch."*

---

## 4. Review, Testing, Modification & Integration Workflow

AI-generated code was never accepted blindly into `main`. Every change followed a gated engineering loop:

1. **Pre-Edit Audit:** Existing files, API contracts, and schemas were inspected before editing to prevent duplicate logic or broken endpoints.
2. **Scoped Implementation:** Core deterministic reasoning modules (`backend/evaluator.py`, `backend/resolver.py`, `backend/optimizer.py`, `backend/proof_validator.py`) and benchmark ground truth were isolated and preserved across UI, database, security, and deployment phases.
3. **Defect Discovery & Correction:**
   - **Benchmark-driven fixes (Step 4.1):** Replaced heuristic assumptions on adversarial text (`RED-07`) and fixed official correction regexes (`correcting D2`).
   - **Malformed PNG handling (Step 6.3.1):** Caught an unhandled `SyntaxError` from `PIL.Image.verify()` on corrupted PNG CRC headers and converted it to a safe `unreadable` status instead of HTTP `500`.
   - **SQLite concurrency races (Step 6.8 & Step 6.10A.1):** Caught intermittent `UNIQUE constraint` and `database is locked` errors under multi-process startup; resolved with `BEGIN IMMEDIATE` migration transactions and bounded jittered WAL retries.
4. **Automated & Browser Verification:**
   - Full `pytest` regression suite (`288 passed, 0 failed, 0 skipped` on the latest Step 6.10B branch).
   - Live browser verification across desktop (`1440×900`, `1280×800`), tablet (`768×1024`), and mobile (`390×844`, `360×800`) viewports checking real API payloads, physical file uploads, CSP compliance, and zero console/network errors.

---

## 5. Human Involvement, Developer Decisions & Responsibility

- **Product & Architecture Ownership:** The developer defined the core problem constraints (30-document limit, 1–5 minimal proof constraint, Kleene three-valued logic, Decision DNA, and non-negotiable preservation rules).
- **Design & UX Direction:** The developer selected visual references (including ChatGPT-assisted UI mockups and layout inspirations), reviewed live browser screenshots, flagged alignment/clipping issues (e.g., Scorer option alignment and mobile badge wrapping), and approved each UI milestone before proceeding.
- **Security & Infrastructure Governance:** The developer explicitly reviewed security audit reports, mandated fail-closed production defaults, prohibited committing `.env` or runtime `.db` files, chose the Vercel-first + Neon PostgreSQL + S3-compatible architecture, and controlled all GitHub Pull Request merges into `main`.
- **Final Engineering Responsibility:** All code, tests, security boundaries, and deployment configurations remain under full developer review and responsibility. Unverified external environments (such as live Docker Linux builds or live Vercel Preview deployments without provisioned cloud credentials) are explicitly documented as `BLOCKED` or `NOT VERIFIED` rather than assumed working.
