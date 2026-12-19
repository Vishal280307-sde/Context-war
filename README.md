# Context War — Evidence & Decision Intelligence Platform

**"Zero Guesswork. Every Verdict Proven."**

Context War is a hybrid AI and deterministic evidence-first decision intelligence platform built for campus placement eligibility verification. Given a case ID, a natural-language eligibility question, and up to 30 institutional documents (policies, drafts, addendums, student records, official corrections, and unofficial messages), Context War determines whether a student is **`eligible`**, **`ineligible`**, or **`insufficient_info`** and returns the mathematically smallest set of 1–5 distinct document IDs that prove the decision.

---

## Core Architecture

Context War separates unstructured document understanding from deterministic decision-making:

1. **Layer 1 — Document Intelligence & Extraction (`backend/extractor.py`)**
   - Extracts target entities (student name, roll number, company, placement drive), document classifications (`FINAL_POLICY`, `POLICY_ADDENDUM`, `OFFICIAL_CORRECTION`, `OFFICIAL_RECORD`, `DRAFT_POLICY`, `UNOFFICIAL_NOISE`, `UNKNOWN`), temporal metadata, override modes (`SELF_CONTAINED`, `DELTA_DEPENDENT`), structured policy rules, and atomic student facts.
   - Validates all extracted structures with Pydantic (`backend/schemas.py`) and treats document text as untrusted data to resist prompt injection.

2. **Layer 2 — Provenance & Deterministic Authority Resolution (`backend/provenance.py`, `backend/resolver.py`)**
   - Distinguishes claimed authority from verified provenance (`TRUSTED_PROVENANCE`, `UNVERIFIED`, `INTEGRITY_FAILED`, `SUPERSEDED`, `CONFLICTING`) using SHA-256 integrity checks.
   - Resolves policies (`FINAL_POLICY` supersedes `DRAFT_POLICY`; `POLICY_ADDENDUM` amends only targeted clauses), applies attribute-level `OFFICIAL_CORRECTION` records, prevents entity collisions, detects equal-authority conflicts (`CONFLICT`), and preserves missing attributes as `UNKNOWN` under open-world semantics.

3. **Layer 3 — Kleene Three-Valued Logic Evaluator (`backend/evaluator.py`)**
   - Evaluates active policy expressions deterministically using `TRUE`, `FALSE`, and `UNKNOWN` across `AND`, `OR`, `UNLESS`, `>=`, `>`, `<=`, `<`, `==`, `!=`, and `IN`.
   - Enforces precedence: a proven disqualifier yields `ineligible` even when unrelated attributes are missing; unresolved conflicts or missing required attributes yield `insufficient_info`.

4. **Layer 4 — Exact Minimum Evidence Optimizer (`backend/optimizer.py`)**
   - Solves exact minimum set cover over required policy clauses, student facts, and correction dependencies to return 1–5 unique document IDs present in the input packet with deterministic tie-breaking.

---

## Key Platform Capabilities

- **Official Scored Decision Endpoint**: `POST /api/context-war` returns `{ "decision": "...", "evidence": [...] }` strictly compliant with the 100-point scoring rubric (40 decision points + up to 60 minimal-evidence points).
- **Decision DNA & Interactive Proof Explorer (`backend/decision_dna.py`)**: Explains why each selected document is necessary, exposes excluded records, provides an interactive Authority Trail, and runs live backend "What If?" sensitivity simulations (`POST /api/context-war/{case_id}/simulate`).
- **Evidence Knowledge Graph & Uncertainty Intelligence (`backend/knowledge_graph.py`, `backend/uncertainty.py`)**: Visualizes document-entity-clause-fact relationships and explicit uncertainty states (`ESTABLISHED`, `MISSING`, `CONFLICT`, `UNVERIFIED`, `STALE`, `NOT_APPLICABLE`).
- **Decision Replay, Mutation Testing & Observability (`backend/replay.py`, `backend/mutation_engine.py`, `backend/observability.py`)**: Replays historical runs, compares decisions across runs, runs automated mutation tests, and tracks system metrics.
- **Dual-Audience Authentication & RBAC (`backend/auth.py`, `backend/auth_routes.py`)**: Individual and Organization registration/login, email verification, password reset, session/refresh tokens, and role-based access control (`INDIVIDUAL_USER`, `ORG_OWNER`, `ORG_ADMIN`, `ANALYST`, `VIEWER`).
- **Personal Student Document Library (`backend/library.py`, `backend/library_routes.py`)**: Owner-isolated repository for uploading PDF, DOC, DOCX, JPG, and PNG academic documents with SHA-256 duplicate prevention, 10 built-in + custom categories, search/filter/sort, preview/download/rename/re-categorize/delete, and selective attachment into Workspace cases.

---

## Project Structure

```text
context-war/
├── backend/
│   ├── main.py              # FastAPI app, middleware & core routes
│   ├── pipeline.py          # 4-layer orchestration pipeline
│   ├── extractor.py         # Structured claim & entity extraction
│   ├── provenance.py        # Trust, integrity & provenance checks
│   ├── resolver.py          # Authority, policy & fact resolution
│   ├── evaluator.py         # Kleene 3-valued logic engine
│   ├── optimizer.py         # Exact minimum set-cover solver
│   ├── decision_dna.py      # Decision DNA, Proof Explorer & What-If simulation
│   ├── knowledge_graph.py   # Evidence knowledge graph builder
│   ├── uncertainty.py       # Explicit uncertainty intelligence
│   ├── replay.py            # Decision replay & run comparison
│   ├── mutation_engine.py   # Automated mutation testing suite
│   ├── observability.py     # Request telemetry & metrics
│   ├── scorer.py            # Official 100-point local scorer
│   ├── assistant.py         # Grounded Case Q&A assistant
│   ├── auth.py              # Auth, sessions & RBAC helpers
│   ├── auth_routes.py       # Auth & organization API endpoints
│   ├── library.py           # Student Document Library storage & validation
│   ├── library_routes.py    # Document Library API endpoints
│   ├── storage.py           # SQLite persistence & tenant isolation
│   └── schemas.py           # Pydantic models
├── frontend/
│   ├── index.html           # Multi-view SPA shell & left sidebar
│   ├── styles.css           # Matte dark obsidian/gold design system
│   └── app.js               # Interactive workspace, DNA, library & visualizations
├── samples/
│   └── sample_30_docs.json  # Sample 30-document test packet
├── tests/
│   ├── test_context_war.py
│   ├── test_comprehensive_200.py
│   ├── test_decision_dna.py
│   ├── test_advanced_extensions.py
│   ├── test_auth_rbac.py
│   └── test_library.py
├── docs/
│   └── ARCHITECTURE.md
└── requirements.txt
```

---

## Running Locally

```bash
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

### Environment Variables

See `.env.example` for optional configuration (such as `CONTEXT_WAR_RATE_LIMIT` or LLM API keys if external extraction is enabled). Packet mode and deterministic evaluation work out of the box without external services.

---

## Running Tests

Run the full automated test suite:

```bash
pytest -p no:cacheprovider -q tests/
```
