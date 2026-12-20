"""Isolated benchmark runner — executes cases through Context War pipeline without mutating production DB."""

from __future__ import annotations

import time
from typing import Any

from ..pipeline import run_full_pipeline
from ..schemas import ContextWarRequest
from .dataset import BenchmarkCase
from .metrics import CaseExecutionResult, SplitMetricsSummary, classify_failure, compute_split_metrics


def run_single_benchmark_case(case: BenchmarkCase, use_llm: bool = False) -> CaseExecutionResult:
    """Execute one benchmark case in complete isolation from production persistence."""
    req = ContextWarRequest(
        case_id=case.case_id,
        question=case.question,
        documents=case.documents,
    )
    t0 = time.perf_counter()
    full = run_full_pipeline(req, use_llm=use_llm, record_metrics=False)
    duration_ms = (time.perf_counter() - t0) * 1000.0

    valid_ids = {d.id for d in case.documents}
    actual_ev = list(full.evidence)
    actual_ev_set = set(actual_ev)
    expected_sets = [set(p) for p in case.expected_minimum_proofs]

    verdict_ok = full.decision == case.expected_decision
    proof_valid = full.verification_status == "verified" and full.proof_validation.get("status") == "passed"
    proof_opt = any(actual_ev_set == es for es in expected_sets) if expected_sets else proof_valid
    has_dup = len(actual_ev_set) != len(actual_ev)
    has_unk = any(d not in valid_ids for d in actual_ev)
    expected_union = set().union(*expected_sets) if expected_sets else set()
    has_irr = bool(expected_union) and any(d not in expected_union for d in actual_ev)

    fail_cat = classify_failure(
        expected_dec=case.expected_decision.value,
        actual_dec=full.decision.value,
        proof_valid=proof_valid,
        proof_optimal=proof_opt,
        scenario_type=case.scenario_type,
    )

    return CaseExecutionResult(
        case_id=case.case_id,
        split=case.split,
        scenario_type=case.scenario_type,
        seed=case.seed,
        expected_decision=case.expected_decision.value,
        actual_decision=full.decision.value,
        verdict_correct=verdict_ok,
        expected_minimum_proofs=case.expected_minimum_proofs,
        actual_proof=actual_ev,
        proof_valid=proof_valid,
        proof_optimal=proof_opt,
        has_duplicate_ids=has_dup,
        has_irrelevant_ids=has_irr,
        has_unknown_ids=has_unk,
        duration_ms=round(duration_ms, 2),
        extraction_provider=full.extraction.extraction_mode,
        extraction_method=full.extraction.extraction_mode,
        failure_category=fail_cat,
        diagnostics=full.optimization_note,
        attack_category=case.attack_category,
    )


def run_benchmark_split(
    cases: list[BenchmarkCase],
    split_name: str,
    use_llm: bool = False,
) -> tuple[SplitMetricsSummary, list[CaseExecutionResult]]:
    """Run all cases in a split and return aggregated metrics + individual case results."""
    results = [run_single_benchmark_case(c, use_llm=use_llm) for c in cases]
    summary = compute_split_metrics(split_name, results)
    return summary, results


def compare_gemini_vs_fallback(
    cases: list[BenchmarkCase],
    run_live_gemini: bool = False,
) -> dict[str, Any]:
    """Controlled comparison between deterministic fallback and Gemini extraction."""
    det_summary, _ = run_benchmark_split(cases, "deterministic_fallback", use_llm=False)
    report: dict[str, Any] = {
        "deterministic_fallback": det_summary.model_dump(),
        "gemini": None,
        "gemini_status": "skipped_offline_ci_mode",
    }
    if run_live_gemini:
        gem_summary, _ = run_benchmark_split(cases, "gemini_live", use_llm=True)
        report["gemini"] = gem_summary.model_dump()
        report["gemini_status"] = "executed"
    return report
