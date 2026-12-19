"""Layer 4: Exact Minimum Set-Cover Evidence Optimizer & Validator."""

from __future__ import annotations

from dataclasses import dataclass

from .schemas import (
    DecisionType,
    EvaluationResult,
    ResolutionResult,
    ThreeValuedLogic,
)


@dataclass
class OptimizationOutput:
    decision: DecisionType
    evidence: list[str]
    evidence_reasons: dict[str, str]
    optimization_note: str


def _solve_exact_hitting_set(
    requirements: list[list[frozenset[str]]],
    doc_order: list[str],
    max_size: int = 5,
) -> list[str] | None:
    """Exact minimum set-cover / hitting-set solver over proof options.

    Each element of `requirements` is a requirement that needs AT LEAST ONE
    proof option `opt` (a frozenset of doc IDs) to be fully contained in the
    chosen evidence set `S`.
    Returns the smallest valid set `S` (up to `max_size`), with deterministic
    tie-breaking (smallest size, then earliest in `doc_order`).
    """
    if not requirements:
        return []

    order_idx = {doc_id: idx for idx, doc_id in enumerate(doc_order)}

    # Deduplicate identical requirements
    unique_reqs: list[list[frozenset[str]]] = []
    seen_reqs: set[tuple[frozenset[str], ...]] = set()
    for req in requirements:
        key = tuple(sorted(req, key=lambda s: tuple(sorted(s))))
        if key not in seen_reqs:
            seen_reqs.add(key)
            unique_reqs.append(req)

    # Sort requirements by fewest options first (fail-first / tightest constraint first)
    unique_reqs.sort(key=lambda r: (len(r), min((len(o) for o in r), default=0)))

    best_solution: list[str] | None = None
    best_key: tuple[int, tuple[int, ...]] | None = None

    def sort_docs(s: set[str] | frozenset[str]) -> list[str]:
        return sorted(s, key=lambda d: (order_idx.get(d, 10**6), d))

    def search(req_idx: int, current: frozenset[str]) -> None:
        nonlocal best_solution, best_key

        if len(current) > max_size:
            return
        if best_solution is not None and len(current) >= len(best_solution):
            # Might still tie on len(current) if we don't prune at ==, so prune strictly >
            if len(current) > len(best_solution):
                return

        if req_idx == len(unique_reqs):
            ordered = sort_docs(current)
            cand_key = (len(ordered), tuple(order_idx.get(d, 10**6) for d in ordered))
            if best_key is None or cand_key < best_key:
                best_key = cand_key
                best_solution = ordered
            return

        req_options = unique_reqs[req_idx]
        # Check if already satisfied by `current`
        if any(opt.issubset(current) for opt in req_options):
            search(req_idx + 1, current)
            return

        # Try options sorted by how few NEW documents they add
        scored_opts = sorted(
            req_options,
            key=lambda opt: (
                len(opt - current),
                tuple(order_idx.get(d, 10**6) for d in sort_docs(opt)),
            ),
        )
        for opt in scored_opts:
            nxt = current | opt
            if len(nxt) <= max_size:
                search(req_idx + 1, nxt)

    search(0, frozenset())
    return best_solution


def optimize_evidence(
    evaluation: EvaluationResult,
    resolution: ResolutionResult,
    valid_doc_ids: list[str],
) -> OptimizationOutput:
    """Select the mathematically minimal valid evidence set (1..5 unique valid IDs)."""
    valid_set = set(valid_doc_ids)
    reasons: dict[str, str] = {}

    if evaluation.decision == DecisionType.ELIGIBLE:
        # Every passed clause requires: its policy source_doc_id AND one supporting_fact_docs option.
        requirements: list[list[frozenset[str]]] = []
        for ce in evaluation.clause_evaluations:
            if ce.result != ThreeValuedLogic.TRUE:
                continue
            policy_set = frozenset({ce.source_doc_id})
            if ce.supporting_fact_docs:
                opts = [policy_set | frozenset(opt) for opt in ce.supporting_fact_docs]
            else:
                opts = [policy_set]
            requirements.append(opts)

        # First try within max_size = 5
        chosen = _solve_exact_hitting_set(requirements, valid_doc_ids, max_size=5)
        if chosen is not None and 1 <= len(chosen) <= 5:
            for doc_id in chosen:
                reasons[doc_id] = _build_doc_reason(doc_id, evaluation, resolution)
            return OptimizationOutput(
                decision=DecisionType.ELIGIBLE,
                evidence=chosen,
                evidence_reasons=reasons,
                optimization_note=(
                    f"Exact minimum set cover selected {len(chosen)} document(s) "
                    f"covering all {len(evaluation.passed_clauses)} mandatory clause(s)."
                ),
            )

        # Minimum proof exceeds 5 records: do NOT silently truncate and claim complete proof.
        exact_full = _solve_exact_hitting_set(requirements, valid_doc_ids, max_size=len(valid_doc_ids))
        partial = (exact_full or [])[:5]
        for doc_id in partial:
            reasons[doc_id] = _build_doc_reason(doc_id, evaluation, resolution)
        return OptimizationOutput(
            decision=DecisionType.INSUFFICIENT_INFO,
            evidence=partial,
            evidence_reasons=reasons,
            optimization_note=(
                f"Minimum complete proof requires {len(exact_full or [])} records (> 5 limit); "
                "downgraded to insufficient_info rather than silently truncating."
            ),
        )

    if evaluation.decision == DecisionType.INELIGIBLE:
        # Shortest valid proof of a single failed mandatory clause
        best_proof: list[str] | None = None
        best_clause_desc = ""
        for ce in evaluation.clause_evaluations:
            if ce.result != ThreeValuedLogic.FALSE:
                continue
            policy_set = frozenset({ce.source_doc_id})
            opts = (
                [policy_set | frozenset(opt) for opt in ce.disqualifying_fact_docs]
                if ce.disqualifying_fact_docs
                else [policy_set]
            )
            cand = _solve_exact_hitting_set([opts], valid_doc_ids, max_size=5)
            if cand is not None:
                if best_proof is None or len(cand) < len(best_proof):
                    best_proof = cand
                    best_clause_desc = ce.description

        if best_proof and 1 <= len(best_proof) <= 5:
            for doc_id in best_proof:
                reasons[doc_id] = _build_doc_reason(doc_id, evaluation, resolution)
            return OptimizationOutput(
                decision=DecisionType.INELIGIBLE,
                evidence=best_proof,
                evidence_reasons=reasons,
                optimization_note=(
                    f"Shortest disqualifying proof ({len(best_proof)} record(s)) "
                    f"for failed clause: {best_clause_desc}."
                ),
            )

    # INSUFFICIENT_INFO
    evidence_ids: list[str] = []
    if not resolution.has_binding_policy:
        if resolution.draft_only_doc_ids:
            evidence_ids = [d for d in resolution.draft_only_doc_ids if d in valid_set][:5]
        elif valid_doc_ids:
            evidence_ids = [valid_doc_ids[0]]
    else:
        # Cite only relevant policy docs + conflicting / pending records for UNKNOWN clauses
        needed: list[str] = []
        for ce in evaluation.clause_evaluations:
            if ce.result == ThreeValuedLogic.UNKNOWN:
                if ce.source_doc_id in valid_set:
                    needed.append(ce.source_doc_id)
                for opt in ce.pending_fact_docs:
                    for d in opt:
                        if d in valid_set:
                            needed.append(d)
        order_idx = {d: i for i, d in enumerate(valid_doc_ids)}
        evidence_ids = sorted(dict.fromkeys(needed), key=lambda d: order_idx.get(d, 10**6))[:5]
        if not evidence_ids and valid_doc_ids:
            evidence_ids = [valid_doc_ids[0]]

    for doc_id in evidence_ids:
        reasons[doc_id] = _build_doc_reason(doc_id, evaluation, resolution)

    return OptimizationOutput(
        decision=DecisionType.INSUFFICIENT_INFO,
        evidence=evidence_ids,
        evidence_reasons=reasons,
        optimization_note=(
            f"Selected {len(evidence_ids)} minimal record(s) establishing missing or conflicting requirements."
        ),
    )


def _build_doc_reason(
    doc_id: str, evaluation: EvaluationResult, resolution: ResolutionResult
) -> str:
    parts: list[str] = []
    for ce in evaluation.clause_evaluations:
        if ce.source_doc_id == doc_id:
            parts.append(f"Establishes active policy clause: {ce.description} ({ce.result.value})")
    for attr, fact in resolution.resolved_facts.items():
        if doc_id in fact.proof_doc_ids:
            parts.append(f"Establishes {attr} = {fact.value}")
        elif doc_id in fact.conflict_doc_ids:
            parts.append(f"Conflicting authoritative record for {attr}")
        elif doc_id in fact.pending_doc_ids:
            parts.append(f"Explicitly marks {attr} as pending/unavailable")
    if doc_id in resolution.draft_only_doc_ids:
        parts.append("Non-binding draft policy (no final policy present)")
    if not parts:
        for ds in resolution.document_statuses:
            if ds.doc_id == doc_id:
                parts.append(ds.reason)
                break
    return "; ".join(dict.fromkeys(parts)) or "Supporting evidence record."


def validate_proof(
    decision: DecisionType,
    evidence: list[str],
    evaluation: EvaluationResult,
    resolution: ResolutionResult,
    valid_doc_ids: list[str],
) -> tuple[bool, list[str]]:
    """Independently validate proof existence, uniqueness, 5-doc cap, coverage, and minimality."""
    errors: list[str] = []
    valid_set = set(valid_doc_ids)

    if not evidence:
        errors.append("Evidence set is empty.")
    if len(evidence) > 5:
        errors.append(f"Evidence count {len(evidence)} exceeds 5-document maximum.")
    if len(set(evidence)) != len(evidence):
        errors.append("Evidence contains duplicate document IDs.")
    unknown = [d for d in evidence if d not in valid_set]
    if unknown:
        errors.append(f"Unknown document IDs in evidence: {unknown}")

    ev_set = set(evidence)

    def _is_sufficient(subset: set[str]) -> bool:
        if decision == DecisionType.ELIGIBLE:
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

    # Verify exact minimality for ELIGIBLE and INELIGIBLE
    if not errors and decision in (DecisionType.ELIGIBLE, DecisionType.INELIGIBLE):
        for doc_id in evidence:
            if _is_sufficient(ev_set - {doc_id}):
                errors.append(
                    f"Evidence {evidence} is not minimal: removing '{doc_id}' still yields a valid proof."
                )
                break

    return len(errors) == 0, errors
