"""Independent Proof Validator — operates separately from the minimum-evidence optimizer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .schemas import (
    DecisionType,
    EvaluationResult,
    ResolutionResult,
    ThreeValuedLogic,
)

DISALLOWED_PROOF_STATUSES = {
    "IGNORED_NOISE",
    "ENTITY_MISMATCH",
    "SCOPE_MISMATCH",
    "REVOKED_EXPIRED",
}


class ProofValidationResult(BaseModel):
    status: Literal["passed", "failed"] = "passed"
    document_count: int = 0
    exceeds_limit: bool = False
    errors: list[str] = Field(default_factory=list)
    checked_rules: list[str] = Field(default_factory=list)


def validate_proof_independently(
    decision: DecisionType,
    evidence: list[str],
    evaluation: EvaluationResult,
    resolution: ResolutionResult,
    valid_doc_ids: list[str],
) -> ProofValidationResult:
    """Independently verify proof existence, authority, scope, coverage, consistency, and minimality."""
    errors: list[str] = []
    checked: list[str] = [
        "non_empty_evidence",
        "max_five_documents",
        "no_duplicate_ids",
        "ids_exist_in_packet",
        "no_disallowed_status_docs",
        "verdict_matches_evaluation",
        "binding_policy_required",
        "clause_coverage",
        "contradiction_freedom",
        "exact_minimality",
    ]

    valid_set = set(valid_doc_ids)
    status_by_doc = {ds.doc_id: ds.status for ds in resolution.document_statuses}
    exceeds_limit = len(evidence) > 5

    if not evidence:
        errors.append("Evidence set is empty.")
    if exceeds_limit:
        errors.append(f"Evidence count {len(evidence)} exceeds 5-document maximum.")
    if len(set(evidence)) != len(evidence):
        errors.append("Evidence contains duplicate document IDs.")
    unknown = [d for d in evidence if d not in valid_set]
    if unknown:
        errors.append(f"Unknown document IDs in evidence: {unknown}")

    # Check disallowed statuses for conclusive verdicts
    if decision in (DecisionType.ELIGIBLE, DecisionType.INELIGIBLE):
        bad_docs = [
            (d, status_by_doc[d])
            for d in evidence
            if d in status_by_doc and status_by_doc[d] in DISALLOWED_PROOF_STATUSES
        ]
        if bad_docs:
            formatted = ", ".join(f"{d} ({st})" for d, st in bad_docs)
            errors.append(f"Disallowed non-authoritative or out-of-scope document(s) in proof: {formatted}")

    # Verdict agreement with evaluation & binding policy
    if decision == DecisionType.ELIGIBLE:
        if resolution.document_statuses and not resolution.has_binding_policy:
            errors.append("ELIGIBLE verdict requires a binding policy.")
        if not evaluation.clause_evaluations:
            errors.append("ELIGIBLE verdict cannot be verified with zero evaluated policy clauses.")
        if evaluation.failed_clauses:
            errors.append("ELIGIBLE verdict contradicts failed mandatory clause(s).")
        if evaluation.missing_attributes or evaluation.conflicting_attributes:
            errors.append("ELIGIBLE verdict contradicts missing or conflicting attributes.")
        if any(ce.result != ThreeValuedLogic.TRUE for ce in evaluation.clause_evaluations):
            errors.append("ELIGIBLE verdict requires every mandatory clause to evaluate TRUE.")

    if decision == DecisionType.INELIGIBLE:
        if resolution.document_statuses and not resolution.has_binding_policy:
            errors.append("INELIGIBLE verdict requires a binding policy.")
        if not evaluation.failed_clauses or not any(
            ce.result == ThreeValuedLogic.FALSE for ce in evaluation.clause_evaluations
        ):
            errors.append("INELIGIBLE verdict requires at least one conclusively FALSE clause.")

    ev_set = set(evidence)

    def _is_sufficient(subset: set[str]) -> bool:
        if decision == DecisionType.ELIGIBLE:
            if not evaluation.clause_evaluations:
                return False
            for ce in evaluation.clause_evaluations:
                if ce.result != ThreeValuedLogic.TRUE:
                    continue
                if ce.source_doc_id not in subset:
                    return False
                if ce.supporting_fact_docs and not any(
                    set(opt).issubset(subset) for opt in ce.supporting_fact_docs
                ):
                    return False
            return True
        if decision == DecisionType.INELIGIBLE:
            for ce in evaluation.clause_evaluations:
                if ce.result != ThreeValuedLogic.FALSE:
                    continue
                if ce.source_doc_id in subset and (
                    not ce.disqualifying_fact_docs
                    or any(set(opt).issubset(subset) for opt in ce.disqualifying_fact_docs)
                ):
                    return True
            return False
        return len(subset) >= 1

    if not errors and not _is_sufficient(ev_set):
        errors.append(f"Evidence {evidence} does not prove decision {decision.value}.")

    # Verify exact minimality for conclusive verdicts
    if not errors and decision in (DecisionType.ELIGIBLE, DecisionType.INELIGIBLE):
        for doc_id in evidence:
            if _is_sufficient(ev_set - {doc_id}):
                errors.append(
                    f"Evidence {evidence} is not minimal: removing '{doc_id}' still yields a valid proof."
                )
                break

    return ProofValidationResult(
        status="passed" if not errors else "failed",
        document_count=len(evidence),
        exceeds_limit=exceeds_limit,
        errors=errors,
        checked_rules=checked,
    )
