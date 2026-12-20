"""Verdict metrics, proof metrics, confusion matrix, macro F1, and failure classification."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from ..schemas import DecisionType
from .dataset import FailureCategory

LABELS = [
    DecisionType.ELIGIBLE.value,
    DecisionType.INELIGIBLE.value,
    DecisionType.INSUFFICIENT_INFO.value,
]


class CaseExecutionResult(BaseModel):
    case_id: str
    split: str
    scenario_type: str
    seed: int
    expected_decision: str
    actual_decision: str
    verdict_correct: bool
    expected_minimum_proofs: list[list[str]]
    actual_proof: list[str]
    proof_valid: bool
    proof_optimal: bool
    has_duplicate_ids: bool = False
    has_irrelevant_ids: bool = False
    has_unknown_ids: bool = False
    duration_ms: float
    extraction_provider: str
    extraction_method: str
    failure_category: FailureCategory = "NONE"
    diagnostics: str = ""
    attack_category: Optional[str] = None


class SplitMetricsSummary(BaseModel):
    split: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    skipped_cases: int = 0
    overall_accuracy: float
    macro_f1: float
    per_class: dict[str, dict[str, Any]]
    confusion_matrix: dict[str, dict[str, int]]
    false_eligible_count: int
    false_eligible_rate: float
    false_eligible_case_ids: list[str] = Field(default_factory=list)
    false_ineligible_count: int
    false_ineligible_rate: float
    incorrect_insufficient_info_count: int
    proof_validity_rate: float
    proof_optimality_rate: float
    duplicate_doc_selection_rate: float
    irrelevant_doc_selection_rate: float
    unsupported_verdict_count: int
    failure_breakdown: dict[str, int] = Field(default_factory=dict)
    mean_latency_ms: float
    p95_latency_ms: float


def classify_failure(
    expected_dec: str,
    actual_dec: str,
    proof_valid: bool,
    proof_optimal: bool,
    scenario_type: str,
    extraction_error: bool = False,
) -> FailureCategory:
    if extraction_error:
        return "API_PROVIDER_FAILURE"
    if not proof_valid:
        return "PROOF_VALIDATION_FAILURE"
    if expected_dec != actual_dec:
        if "conflict" in scenario_type:
            return "POLICY_CONFLICT_FAILURE"
        if "entity" in scenario_type:
            return "ENTITY_RESOLUTION_FAILURE"
        if "draft" in scenario_type or "correction" in scenario_type or "temporal" in scenario_type:
            return "POLICY_AUTHORITY_FAILURE"
        if "missing" in scenario_type:
            return "UNKNOWN_HANDLING_FAILURE"
        return "EVALUATION_FAILURE"
    if not proof_optimal:
        return "OPTIMIZATION_FAILURE"
    return "NONE"


def compute_split_metrics(split: str, results: list[CaseExecutionResult]) -> SplitMetricsSummary:
    n = len(results)
    cm: dict[str, dict[str, int]] = {e: {a: 0 for a in LABELS} for e in LABELS}
    for r in results:
        if r.expected_decision in cm and r.actual_decision in cm[r.expected_decision]:
            cm[r.expected_decision][r.actual_decision] += 1

    per_class: dict[str, dict[str, Any]] = {}
    f1s: list[float] = []
    for lbl in LABELS:
        tp = cm[lbl][lbl]
        fp = sum(cm[e][lbl] for e in LABELS if e != lbl)
        fn = sum(cm[lbl][a] for a in LABELS if a != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_class[lbl] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }
        f1s.append(f1)

    correct = sum(1 for r in results if r.verdict_correct)
    false_elig_ids = [
        r.case_id for r in results if r.actual_decision == "eligible" and r.expected_decision != "eligible"
    ]
    false_inelig_count = sum(
        1 for r in results if r.actual_decision == "ineligible" and r.expected_decision != "ineligible"
    )
    inc_insuff = sum(
        1 for r in results if r.actual_decision == "insufficient_info" and r.expected_decision != "insufficient_info"
    )
    proof_valid_cnt = sum(1 for r in results if r.proof_valid)
    proof_opt_cnt = sum(1 for r in results if r.proof_optimal)
    dup_cnt = sum(1 for r in results if r.has_duplicate_ids)
    irr_cnt = sum(1 for r in results if r.has_irrelevant_ids)
    unsupported = sum(1 for r in results if r.verdict_correct and not r.proof_valid)

    failures: dict[str, int] = {}
    for r in results:
        if r.failure_category != "NONE":
            failures[r.failure_category] = failures.get(r.failure_category, 0) + 1

    durations = sorted(r.duration_ms for r in results)
    mean_ms = sum(durations) / n if n else 0.0
    p95_idx = min(n - 1, int(0.95 * n)) if n else 0
    p95_ms = durations[p95_idx] if n else 0.0

    return SplitMetricsSummary(
        split=split,
        total_cases=n,
        completed_cases=n,
        failed_cases=sum(1 for r in results if not (r.verdict_correct and r.proof_valid)),
        overall_accuracy=round(correct / n, 4) if n else 0.0,
        macro_f1=round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        per_class=per_class,
        confusion_matrix=cm,
        false_eligible_count=len(false_elig_ids),
        false_eligible_rate=round(len(false_elig_ids) / n, 4) if n else 0.0,
        false_eligible_case_ids=false_elig_ids,
        false_ineligible_count=false_inelig_count,
        false_ineligible_rate=round(false_inelig_count / n, 4) if n else 0.0,
        incorrect_insufficient_info_count=inc_insuff,
        proof_validity_rate=round(proof_valid_cnt / n, 4) if n else 0.0,
        proof_optimality_rate=round(proof_opt_cnt / n, 4) if n else 0.0,
        duplicate_doc_selection_rate=round(dup_cnt / n, 4) if n else 0.0,
        irrelevant_doc_selection_rate=round(irr_cnt / n, 4) if n else 0.0,
        unsupported_verdict_count=unsupported,
        failure_breakdown=failures,
        mean_latency_ms=round(mean_ms, 2),
        p95_latency_ms=round(p95_ms, 2),
    )
