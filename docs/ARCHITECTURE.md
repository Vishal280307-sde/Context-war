# Context War Architecture

Context War separates **unstructured understanding** from **deterministic reasoning** and **exact proof optimization**.

## Six Logical Components

1. **Document Intelligence Engine (`backend/extractor.py`, `backend/schemas.py`)**
   - Extracts target entities (student name, roll number, company, drive, academic session), authority classification, temporal/override metadata, atomic student facts, and policy expression trees (`AND`, `OR`, `UNLESS`, `>=`, `>`, `<=`, `<`, `==`, `!=`, `IN`).
   - Validates all extracted JSON with Pydantic and strips/isolates prompt-injection payloads.

2. **Document Trust & Provenance Engine (`backend/provenance.py`)**
   - Evaluates `source_type`, `claimed_issuer`, `issuer_verified`, `signature_verified`, `approval_status`, `effective_date`, `applicability`, and `provenance_status` (`VERIFIED`, `UNVERIFIED`, `INVALID`).
   - Defaults to `PACKET_MODE` (never fabricates external verification) with a pluggable `ExternalVerifierAdapter` for `EXTERNAL_VERIFICATION_MODE`.

3. **Deterministic Policy & Fact Resolution Engine (`backend/resolver.py`)**
   - Filters out unofficial noise, revoked/expired documents, company/drive/session scope mismatches, and entity collisions.
   - Resolves Final > Draft policies, Policy Addendums (clause-level), Self-Contained & Delta-Dependent Corrections, temporal precedence, and equal-authority `CONFLICT`s.
   - Builds a typed `PolicyRelationshipEdge` graph (`DRAFT_OF`, `SUPERSEDES`, `CORRECTS`, `AMENDS`, `CONFLICTS_WITH`, `DERIVED_FROM`) and rejects invalid references and cyclic supersession chains.

4. **Deterministic Reasoning Engine (`backend/evaluator.py`)**
   - Implements three-valued Kleene logic (`TRUE`, `FALSE`, `UNKNOWN`) over policy expression trees.
   - Proven disqualifiers (`FALSE`) take precedence over unrelated missing attributes (`UNKNOWN`).

5. **Exact Minimum Evidence Optimizer (`backend/optimizer.py`)**
   - Exact branch-and-bound hitting-set / set-cover solver over proof options for up to 30 input documents.
   - Guarantees 1–5 unique valid document IDs from the original packet, deterministic tie-breaking, and controlled `insufficient_info` downgrade if minimal proof exceeds 5 records.

6. **API, Audit & Scorer (`backend/main.py`, `backend/scorer.py`, `backend/storage.py`)**
   - `POST /api/context-war`: strict `{"decision", "evidence"}` contract.
   - `GET /api/context-war/{case_id}/audit`: full internal audit trace with optional `X-Audit-Token` protection.
   - `POST /api/score`: exact 100-point evaluator (`40 + 120 * matching / (submitted + expected)`).
