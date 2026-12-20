"""FastAPI application for Context War."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .assistant import ask_assistant
from .auth import RoleType, get_optional_user
from .auth_routes import router as auth_router
from .decision_dna import (
    SimulationRequest,
    build_decision_dna,
    build_proof_explorer,
    simulate_case,
)
from .extractor import get_llm_provider_diagnostics
from .knowledge_graph import build_knowledge_graph
from .library_routes import library_router
from .mutation_engine import run_mutation_suite
from .observability import (
    classify_failure,
    emit_operational_alert,
    get_observability_metrics,
    get_storage_diagnostics,
    increment_in_flight,
    new_request_id,
    record_http_metric,
    resolve_request_id,
)
from .pipeline import run_context_war, run_full_pipeline
from .replay import compare_runs, list_case_runs, replay_decision_run, save_decision_run
from .schemas import (
    AssistantRequest,
    AssistantResponse,
    ContextWarRequest,
    ContextWarResponse,
    DocumentInput,
    FullAnalysisResponse,
    ScoreRequest,
    ScoreResult,
)
from .scorer import score_submission
from .db_adapter import get_database_adapter, get_db_backend, initialize_configured_database
from .object_storage import get_object_storage_adapter, get_storage_backend
from .security_config import (
    get_allowed_cors_origins,
    is_development,
    should_enable_hsts,
    should_enforce_strict_startup,
    validate_production_security_config,
    validate_production_startup_fatal,
    verify_secret_header,
)
from .storage import (
    get_case_by_case_id,
    get_case_by_id,
    get_dashboard_summary,
    save_case_result,
)
from .uncertainty import build_uncertainty_report

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
_SEC_LOGGER = logging.getLogger("context_war.security")


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    initialize_configured_database()
    fatal_errors = validate_production_startup_fatal()
    if fatal_errors and should_enforce_strict_startup():
        joined = "; ".join(fatal_errors)
        _SEC_LOGGER.error("security_startup_blocked: %s", joined)
        raise RuntimeError(f"Production security configuration invalid: {joined}")
    for msg in validate_production_security_config():
        _SEC_LOGGER.warning("security_config_warning: %s", msg)
    yield


app = FastAPI(
    title="Context War — Evidence & Decision Intelligence Platform",
    description="Hybrid AI + deterministic three-valued logic & exact minimum set-cover engine.",
    version="1.0.0",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(library_router)

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: OrderedDict[str, list[float]] = OrderedDict()
_MAX_RATE_BUCKET_KEYS = int(os.getenv("CONTEXT_WAR_MAX_RATE_KEYS", "2048"))
_RATE_WINDOW_S = 60.0

# CSP compatible with existing vanilla SPA (inline handlers + Google Fonts documented in Step 6.3 report)
_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "frame-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


def _check_rate_limit(client_key: str, limit: int, now: float) -> bool:
    """Thread-safe bounded sliding-window check; returns True if request is allowed."""
    window_start = now - _RATE_WINDOW_S
    with _RATE_LOCK:
        bucket = [t for t in _RATE_BUCKETS.get(client_key, []) if t >= window_start]
        if len(bucket) >= limit:
            _RATE_BUCKETS[client_key] = bucket
            _RATE_BUCKETS.move_to_end(client_key)
            return False
        bucket.append(now)
        _RATE_BUCKETS[client_key] = bucket
        _RATE_BUCKETS.move_to_end(client_key)
        while len(_RATE_BUCKETS) > _MAX_RATE_BUCKET_KEYS:
            _RATE_BUCKETS.popitem(last=False)
        return True


def _is_csrf_origin_allowed(request: Request) -> bool:
    """Defense-in-depth Origin check on state-changing cookie-authenticated API calls."""
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return True
    if not request.cookies.get("cw_access_token"):
        return True
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        return True
    allowed = set(get_allowed_cors_origins())
    if origin in allowed:
        return True
    host = (request.headers.get("host") or "").strip().lower()
    if host and origin.lower() in {f"http://{host}", f"https://{host}"}:
        return True
    return False


def _apply_security_headers(response: Any) -> Any:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
    if should_enable_hsts():
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.middleware("http")
async def rate_limit_and_safe_errors(request: Request, call_next: Any) -> Any:
    """Bounded rate limiter, CSRF Origin check, X-Request-ID correlation, metrics, and security headers."""
    req_id = resolve_request_id(request.headers.get("x-request-id"))
    start = time.perf_counter()

    def _finalize(resp: Any, err_cat: Optional[str] = None) -> Any:
        dur_ms = (time.perf_counter() - start) * 1000.0
        resp.headers.setdefault("X-Request-ID", req_id)
        try:
            record_http_metric(resp.status_code, dur_ms)
            if resp.status_code >= 500:
                emit_operational_alert(
                    f"http_5xx:{request.url.path}",
                    "error",
                    f"HTTP {resp.status_code} ({err_cat or 'server_error'}) on {request.method} {request.url.path}.",
                )
        except Exception:
            pass
        return _apply_security_headers(resp)

    if request.url.path.startswith("/api/"):
        if not _is_csrf_origin_allowed(request):
            return _finalize(
                JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin state-changing request rejected."},
                ),
                err_cat="csrf_rejected",
            )
        limit = int(os.getenv("CONTEXT_WAR_RATE_LIMIT", "600"))
        if limit > 0:
            client_ip = request.client.host if request.client else "unknown"
            if not _check_rate_limit(client_ip, limit, time.time()):
                return _finalize(
                    JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Please retry shortly."},
                        headers={"Retry-After": "60"},
                    ),
                    err_cat="rate_limited",
                )

    increment_in_flight(1)
    try:
        response = await call_next(request)
        return _finalize(response)
    except HTTPException:
        raise
    except Exception as exc:
        return _finalize(
            JSONResponse(
                status_code=500,
                content={"detail": f"Internal server error. Reference request ID: {req_id}."},
            ),
            err_cat=classify_failure(exc),
        )
    finally:
        increment_in_flight(-1)


@app.get("/health")
def health() -> dict[str, str]:
    """Lightweight liveness probe (no DB/OCR/LLM calls)."""
    return {"status": "ok", "service": "context-war"}


@app.get("/ready")
def ready() -> JSONResponse:
    """Lightweight readiness probe checking configured DB accessibility, storage & fatal config."""
    import tempfile

    from .db import get_db_path

    db_diag = get_database_adapter().diagnostics(deep_integrity=False)
    fatal_cfg = validate_production_startup_fatal() if should_enforce_strict_startup() else []

    storage_writable = False
    if get_storage_backend() == "s3":
        try:
            get_object_storage_adapter()
            storage_writable = True
        except Exception:
            storage_writable = False
    else:
        try:
            data_dir = get_db_path().parent
            data_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=str(data_dir), prefix=".ready_", delete=True):
                storage_writable = True
        except OSError:
            storage_writable = False

    is_ready = bool(db_diag.get("accessible")) and storage_writable and not fatal_cfg
    payload = {
        "status": "ready" if is_ready else "not_ready",
        "database_backend": get_db_backend(),
        "database_accessible": bool(db_diag.get("accessible")),
        "storage_backend": get_storage_backend(),
        "storage_writable": storage_writable,
        "config_valid": not fatal_cfg,
    }
    return JSONResponse(status_code=200 if is_ready else 503, content=payload)


@app.post("/api/context-war", response_model=ContextWarResponse)
def context_war_endpoint(request: ContextWarRequest) -> ContextWarResponse:
    """Strict Context War competition/production API contract."""
    req_id = new_request_id()
    timings: dict[str, float] = {}
    full = run_full_pipeline(request, request_id=req_id, timings_out=timings)
    if not full.evidence or len(full.evidence) > 5:
        raise HTTPException(
            status_code=422,
            detail="Evidence set validation failed: must contain between 1 and 5 valid IDs.",
        )
    valid_ids = {d.id for d in request.documents}
    if len(set(full.evidence)) != len(full.evidence) or any(
        d not in valid_ids for d in full.evidence
    ):
        raise HTTPException(
            status_code=500,
            detail="Internal evidence validation failed.",
        )
    docs_dump = [d.model_dump() for d in request.documents]
    analysis_dump = full.model_dump(mode="json")
    save_case_result(
        case_id=request.case_id,
        question=request.question,
        decision=full.decision.value,
        evidence=full.evidence,
        documents=docs_dump,
        analysis_dict=analysis_dump,
    )
    save_decision_run(
        request_id=req_id,
        case_id=request.case_id,
        question=request.question,
        documents=docs_dump,
        analysis_dict=analysis_dump,
        timings_ms=timings,
    )
    return ContextWarResponse(decision=full.decision, evidence=full.evidence)


def _require_audit_authorization(
    http_request: Request,
    x_audit_token: Optional[str],
    detail: str = "Unauthorized audit access.",
) -> Optional[dict[str, Any]]:
    """Fail closed in production; validate audit token using constant-time comparison."""
    configured, valid = verify_secret_header(x_audit_token, "CONTEXT_WAR_AUDIT_TOKEN")
    if configured:
        if not valid:
            raise HTTPException(status_code=401, detail=detail)
        return get_optional_user(http_request)
    if x_audit_token is not None:
        raise HTTPException(status_code=401, detail=detail)
    if is_development():
        return get_optional_user(http_request)
    raise HTTPException(status_code=401, detail=detail)


@app.get("/api/context-war/{case_id}/audit")
def context_war_audit_endpoint(
    case_id: str,
    http_request: Request,
    x_audit_token: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Return full internal audit trace for a previously analyzed case."""
    user = _require_audit_authorization(http_request, x_audit_token, "Unauthorized audit access.")
    record = get_case_by_case_id(case_id, user=user)
    if not record:
        raise HTTPException(status_code=404, detail=f"No audit record found for case_id '{case_id}'.")
    if record.get("_forbidden"):
        raise HTTPException(status_code=403, detail="Unauthorized: case belongs to another user or organization.")
    analysis = record["analysis"]
    return {
        "case_id": case_id,
        "decision": record["decision"],
        "evidence": record["evidence"],
        "document_classifications": [
            {"doc_id": d["doc_id"], "authority": d["authority"]}
            for d in analysis["extraction"]["documents"]
        ],
        "trust_assessments": analysis["resolution"].get("trust_assessments", []),
        "policy_relationships": analysis["resolution"].get("relationship_graph", []),
        "superseded_records": [
            d for d in analysis["resolution"]["document_statuses"] if d["status"] == "SUPERSEDED"
        ],
        "active_facts": analysis["resolution"]["resolved_facts"],
        "criterion_truth_values": analysis["evaluation"]["clause_evaluations"],
        "selected_proof_explanation": analysis["evidence_reasons"],
        "optimization_note": analysis["optimization_note"],
        "verification_status": analysis.get("verification_status", "verified"),
        "proof_validation": analysis.get("proof_validation", {}),
        "uncertainty": build_uncertainty_report(FullAnalysisResponse.model_validate(analysis)),
    }


def _load_case_models(
    case_id: str, user: Optional[dict[str, Any]] = None
) -> tuple[FullAnalysisResponse, list[DocumentInput], str]:
    record = get_case_by_case_id(case_id, user=user)
    if not record:
        raise HTTPException(status_code=404, detail=f"No case found for case_id '{case_id}'.")
    if record.get("_forbidden"):
        raise HTTPException(status_code=403, detail="Unauthorized: case belongs to another user or organization.")
    analysis = FullAnalysisResponse.model_validate(record["analysis"])
    docs = [DocumentInput.model_validate(d) for d in record["documents"]]
    return analysis, docs, record["question"]


@app.get("/api/context-war/{case_id}/decision-dna")
def get_decision_dna_endpoint(case_id: str, http_request: Request) -> dict[str, Any]:
    """Return the complete Decision DNA report for a previously analyzed case."""
    user = get_optional_user(http_request)
    analysis, docs, _ = _load_case_models(case_id, user=user)
    return build_decision_dna(analysis, docs)


@app.get("/api/context-war/{case_id}/authority-trail")
def get_authority_trail_endpoint(case_id: str, http_request: Request) -> dict[str, Any]:
    """Return the Authority Trail and document relationship graph for a case."""
    user = get_optional_user(http_request)
    analysis, docs, _ = _load_case_models(case_id, user=user)
    return build_decision_dna(analysis, docs)["authority_trail"]


@app.get("/api/context-war/{case_id}/proof-explorer")
def get_proof_explorer_endpoint(case_id: str, http_request: Request) -> dict[str, Any]:
    """Return interactive Proof Explorer data for all documents in the case."""
    user = get_optional_user(http_request)
    analysis, docs, _ = _load_case_models(case_id, user=user)
    return build_proof_explorer(analysis, docs)


@app.post("/api/context-war/{case_id}/simulate")
def simulate_case_endpoint(
    case_id: str, req: SimulationRequest, http_request: Request
) -> dict[str, Any]:
    """Run an isolated What-If simulation without mutating the stored baseline case."""
    if req.baseline_documents and req.baseline_question:
        docs = req.baseline_documents
        question = req.baseline_question
    else:
        user = get_optional_user(http_request)
        _, docs, question = _load_case_models(case_id, user=user)

    return simulate_case(
        case_id=case_id,
        question=question,
        baseline_documents=docs,
        mutations=req.mutations,
    )


@app.get("/api/context-war/{case_id}/knowledge-graph")
def get_knowledge_graph_endpoint(case_id: str, http_request: Request) -> dict[str, Any]:
    """Return the structured Evidence Knowledge Graph for a case."""
    user = get_optional_user(http_request)
    analysis, _, _ = _load_case_models(case_id, user=user)
    return build_knowledge_graph(analysis)


@app.get("/api/context-war/{case_id}/uncertainty")
def get_uncertainty_endpoint(case_id: str, http_request: Request) -> dict[str, Any]:
    """Return explicit attribute- and document-level uncertainty report."""
    user = get_optional_user(http_request)
    analysis, _, _ = _load_case_models(case_id, user=user)
    return build_uncertainty_report(analysis)


@app.get("/api/context-war/{case_id}/history")
def get_case_history_endpoint(
    case_id: str,
    http_request: Request,
    x_audit_token: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Return versioned historical decision runs for a case."""
    _require_audit_authorization(http_request, x_audit_token, "Unauthorized history access.")
    return {"case_id": case_id, "runs": list_case_runs(case_id)}


@app.post("/api/context-war/runs/{request_id}/replay")
def replay_run_endpoint(
    request_id: str,
    http_request: Request,
    x_audit_token: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Replay a historical decision run using its original packet and configuration."""
    _require_audit_authorization(http_request, x_audit_token, "Unauthorized replay access.")
    res = replay_decision_run(request_id)
    if not res:
        raise HTTPException(status_code=404, detail=f"Run '{request_id}' not found.")
    return res


@app.get("/api/context-war/compare")
def compare_runs_endpoint(run_a: str, run_b: str) -> dict[str, Any]:
    """Compare two stored decision runs."""
    res = compare_runs(run_a, run_b)
    if not res:
        raise HTTPException(status_code=404, detail="One or both run IDs not found.")
    return res


@app.post("/api/context-war/mutation-test")
def run_mutation_test_endpoint() -> dict[str, Any]:
    """Run the isolated automated mutation testing suite and return regression metrics."""
    return run_mutation_suite()


@app.get("/api/observability/metrics")
def observability_metrics_endpoint() -> dict[str, Any]:
    """Return real aggregated telemetry metrics across all layers."""
    return get_observability_metrics()


@app.get("/api/observability/health")
def observability_health_endpoint() -> dict[str, Any]:
    """Detailed health check for deterministic engine, storage, OCR, and LLM providers."""
    from .db import get_db_diagnostics

    llm_diag = get_llm_provider_diagnostics()
    db_diag = get_db_diagnostics(deep_integrity=False)
    overall = "ok" if db_diag.get("accessible") else "degraded"
    return {
        "status": overall,
        "deterministic_engine": "ready",
        "sqlite_storage": "ready" if db_diag.get("accessible") else "error",
        "database_diagnostics": {
            "schema_version": db_diag.get("schema_version"),
            "journal_mode": db_diag.get("journal_mode"),
            "foreign_keys": db_diag.get("foreign_keys"),
            "busy_timeout_ms": db_diag.get("busy_timeout_ms"),
        },
        "storage": get_storage_diagnostics(),
        "ocr_engine": "rapidocr_onnxruntime",
        "llm_extractor": llm_diag["active_provider"],
        "llm_diagnostics": llm_diag,
    }


BENCHMARK_REPORT_PATH = Path(__file__).resolve().parent.parent / "docs" / "benchmark_report.json"


@app.get("/api/benchmark/report")
def get_benchmark_report_endpoint() -> dict[str, Any]:
    """Read-only endpoint returning the actual measured Step 4 benchmark report (public, no secrets)."""
    import json

    if not BENCHMARK_REPORT_PATH.is_file():
        raise HTTPException(status_code=404, detail="Benchmark report not found.")
    try:
        data = json.loads(BENCHMARK_REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Benchmark report is unreadable or malformed.")
    if not isinstance(data, dict) or "splits" not in data or "dataset_hash" not in data:
        raise HTTPException(status_code=500, detail="Benchmark report failed schema validation.")
    return data


@app.post("/api/analyze", response_model=FullAnalysisResponse)
def analyze_endpoint(
    request: ContextWarRequest,
    http_request: Request,
    save: bool = Query(default=True),
) -> FullAnalysisResponse:
    """Run full 4-layer analysis and return complete trace for UI & audit."""
    user = get_optional_user(http_request)
    if user and user["role"] == RoleType.VIEWER.value:
        raise HTTPException(status_code=403, detail="Viewers have read-only access and cannot run new analyses.")
    req_id = new_request_id()
    timings: dict[str, float] = {}
    full = run_full_pipeline(request, request_id=req_id, timings_out=timings)
    if save:
        docs_dump = [d.model_dump() for d in request.documents]
        analysis_dump = full.model_dump(mode="json")
        save_case_result(
            case_id=request.case_id,
            question=request.question,
            decision=full.decision.value,
            evidence=full.evidence,
            documents=docs_dump,
            analysis_dict=analysis_dump,
            owner_user_id=user["id"] if user else None,
            org_id=user.get("org_id") if user else None,
        )
        save_decision_run(
            request_id=req_id,
            case_id=request.case_id,
            question=request.question,
            documents=docs_dump,
            analysis_dict=analysis_dump,
            timings_ms=timings,
        )
    return full


@app.post("/api/score", response_model=ScoreResult)
def score_endpoint(request: ScoreRequest) -> ScoreResult:
    """Evaluate a submission against expected decision and evidence."""
    return score_submission(request)


@app.post("/api/assistant", response_model=AssistantResponse)
def assistant_endpoint(request: AssistantRequest) -> AssistantResponse:
    """Contextual AI assistant grounded strictly in deterministic analysis output."""
    return ask_assistant(request)


@app.get("/api/cases")
def list_cases(http_request: Request) -> dict[str, Any]:
    """Return dashboard statistics and recent analyzed cases scoped to current user/org."""
    user = get_optional_user(http_request)
    return get_dashboard_summary(user=user)


@app.get("/api/cases/{record_id}")
def get_case(record_id: int, http_request: Request) -> dict[str, Any]:
    """Fetch a single saved case by database ID with authorization check."""
    user = get_optional_user(http_request)
    record = get_case_by_id(record_id, user=user)
    if not record:
        raise HTTPException(status_code=404, detail="Case record not found")
    if record.get("_forbidden"):
        raise HTTPException(status_code=403, detail="Unauthorized: case belongs to another user or organization.")
    return record


@app.get("/api/demo/asha-nexa")
def get_asha_nexa_demo() -> dict[str, Any]:
    """Return the Asha / Nexa live demonstration baseline packet."""
    return {
        "case_id": "DEMO-ASHA-NEXA",
        "question": "Does Asha qualify for the Nexa campus placement drive?",
        "documents": [
            {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
            {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
            {"id": "D3", "text": "Asha has a CGPA of 7.2."},
            {"id": "D5", "text": "Asha has zero active backlogs."},
        ],
        "expected": {
            "decision": "eligible",
            "evidence": ["D1", "D3", "D5"],
        },
        "experiments": [
            {
                "id": "exp1",
                "label": "Experiment 1: Lower CGPA to 6.8",
                "description": "Change D3 CGPA from 7.2 to 6.8 -> Expect INELIGIBLE with [D1, D3].",
                "documents": [
                    {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                    {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
                    {"id": "D3", "text": "Asha has a CGPA of 6.8."},
                    {"id": "D5", "text": "Asha has zero active backlogs."},
                ],
                "expected": {"decision": "ineligible", "evidence": ["D1", "D3"]},
            },
            {
                "id": "exp2",
                "label": "Experiment 2: Restore D3 & Remove D5",
                "description": "Restore D3 to 7.2 and remove D5 (backlogs unknown) -> Expect INSUFFICIENT_INFO.",
                "documents": [
                    {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                    {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
                    {"id": "D3", "text": "Asha has a CGPA of 7.2."},
                ],
                "expected": {"decision": "insufficient_info", "evidence": ["D1"]},
            },
        ],
    }


_ASSET_HASH_CACHE: dict[str, tuple[int, int, str]] = {}


def _get_asset_version(filename: str) -> str:
    """Return a short content hash for cache-busting, cached by (mtime_ns, size)."""
    path = FRONTEND_DIR / filename
    try:
        st = path.stat()
    except OSError:
        return "1"
    sig = (st.st_mtime_ns, st.st_size)
    cached = _ASSET_HASH_CACHE.get(filename)
    if cached and cached[0] == sig[0] and cached[1] == sig[1]:
        return cached[2]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
    _ASSET_HASH_CACHE[filename] = (sig[0], sig[1], digest)
    return digest


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def serve_index() -> HTMLResponse:
        html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        css_ver = _get_asset_version("styles.css")
        js_ver = _get_asset_version("app.js")
        html = html.replace('href="/static/styles.css"', f'href="/static/styles.css?v={css_ver}"')
        html = html.replace('src="/static/app.js"', f'src="/static/app.js?v={js_ver}"')
        return HTMLResponse(
            content=html,
            headers={"Cache-Control": "no-cache"},
        )
