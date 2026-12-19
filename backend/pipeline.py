"""Context War 4-Layer Decision Pipeline."""

from __future__ import annotations

import time
from typing import Optional

from .evaluator import evaluate_policy
from .extractor import extract_case
from .observability import new_request_id, record_telemetry
from .optimizer import optimize_evidence, validate_proof
from .resolver import resolve_authority
from .schemas import (
    ContextWarRequest,
    ContextWarResponse,
    FullAnalysisResponse,
)


def run_full_pipeline(
    request: ContextWarRequest,
    use_llm: bool = True,
    record_metrics: bool = True,
    request_id: Optional[str] = None,
    timings_out: Optional[dict[str, float]] = None,
) -> FullAnalysisResponse:
    """Execute all 4 layers deterministically and return the complete trace."""
    req_id = request_id or new_request_id()
    t0 = time.perf_counter()
    timings = {
        "extraction_ms": 0.0,
        "resolution_ms": 0.0,
        "evaluation_ms": 0.0,
        "optimization_ms": 0.0,
        "total_ms": 0.0,
    }

    try:
        te0 = time.perf_counter()
        extraction = extract_case(request, use_llm=use_llm)
        timings["extraction_ms"] = (time.perf_counter() - te0) * 1000.0

        tr0 = time.perf_counter()
        resolution = resolve_authority(extraction)
        timings["resolution_ms"] = (time.perf_counter() - tr0) * 1000.0

        tv0 = time.perf_counter()
        evaluation = evaluate_policy(resolution)
        timings["evaluation_ms"] = (time.perf_counter() - tv0) * 1000.0

        to0 = time.perf_counter()
        valid_doc_ids = [d.id for d in request.documents]
        optimization = optimize_evidence(evaluation, resolution, valid_doc_ids)
        is_valid_proof, proof_errors = validate_proof(
            optimization.decision,
            optimization.evidence,
            evaluation,
            resolution,
            valid_doc_ids,
        )
        if not is_valid_proof:
            raise ValueError(f"Independent proof validation failed: {'; '.join(proof_errors)}")
        timings["optimization_ms"] = (time.perf_counter() - to0) * 1000.0

        timings["total_ms"] = (time.perf_counter() - t0) * 1000.0
        if timings_out is not None:
            timings_out.update(timings)

        if record_metrics:
            record_telemetry(
                request_id=req_id,
                case_id=request.case_id,
                status="success",
                timings_ms=timings,
                decision=optimization.decision.value,
            )

        return FullAnalysisResponse(
            case_id=request.case_id,
            question=request.question,
            decision=optimization.decision,
            evidence=optimization.evidence,
            evidence_reasons=optimization.evidence_reasons,
            extraction=extraction,
            resolution=resolution,
            evaluation=evaluation,
            optimization_note=optimization.optimization_note,
        )
    except Exception as exc:
        timings["total_ms"] = (time.perf_counter() - t0) * 1000.0
        if timings_out is not None:
            timings_out.update(timings)
        if record_metrics:
            record_telemetry(
                request_id=req_id,
                case_id=request.case_id,
                status="failure",
                timings_ms=timings,
                error_category="deterministic_engine_error",
                error_message=str(exc)[:240],
            )
        raise


def run_context_war(
    request: ContextWarRequest, use_llm: bool = True
) -> ContextWarResponse:
    """Execute pipeline and return the strict API contract."""
    full = run_full_pipeline(request, use_llm=use_llm)
    return ContextWarResponse(decision=full.decision, evidence=full.evidence)
