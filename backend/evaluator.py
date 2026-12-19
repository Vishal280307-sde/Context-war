"""Layer 3: Deterministic Three-Valued Logic Engine (TRUE / FALSE / UNKNOWN)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .schemas import (
    AtomicCondition,
    ClauseEvaluation,
    CompositeCondition,
    ConditionNode,
    DecisionType,
    EvaluationResult,
    ResolutionResult,
    ThreeValuedLogic,
)


@dataclass
class NodeEval:
    value: ThreeValuedLogic
    required_attrs: list[str] = field(default_factory=list)
    missing_attrs: list[str] = field(default_factory=list)
    conflict_attrs: list[str] = field(default_factory=list)
    # Each element in *_proof_options is a list of doc IDs (a valid proof option).
    # For a clause to be proven, we need at least one option from the chosen set.
    true_proof_options: list[list[str]] = field(default_factory=list)
    false_proof_options: list[list[str]] = field(default_factory=list)
    pending_proof_options: list[list[str]] = field(default_factory=list)
    conflict_proof_options: list[list[str]] = field(default_factory=list)


def kleene_and(a: ThreeValuedLogic, b: ThreeValuedLogic) -> ThreeValuedLogic:
    """Kleene strong three-valued conjunction (AND)."""
    if a == ThreeValuedLogic.FALSE or b == ThreeValuedLogic.FALSE:
        return ThreeValuedLogic.FALSE
    if a == ThreeValuedLogic.TRUE and b == ThreeValuedLogic.TRUE:
        return ThreeValuedLogic.TRUE
    return ThreeValuedLogic.UNKNOWN


def kleene_or(a: ThreeValuedLogic, b: ThreeValuedLogic) -> ThreeValuedLogic:
    """Kleene strong three-valued disjunction (OR)."""
    if a == ThreeValuedLogic.TRUE or b == ThreeValuedLogic.TRUE:
        return ThreeValuedLogic.TRUE
    if a == ThreeValuedLogic.FALSE and b == ThreeValuedLogic.FALSE:
        return ThreeValuedLogic.FALSE
    return ThreeValuedLogic.UNKNOWN


def kleene_not(a: ThreeValuedLogic) -> ThreeValuedLogic:
    """Kleene strong three-valued negation (NOT)."""
    if a == ThreeValuedLogic.TRUE:
        return ThreeValuedLogic.FALSE
    if a == ThreeValuedLogic.FALSE:
        return ThreeValuedLogic.TRUE
    return ThreeValuedLogic.UNKNOWN


def _compare(actual: Any, op: str, expected: Any) -> bool | None:
    if actual is None:
        return None
    try:
        if op == ">=":
            return float(actual) >= float(expected)
        if op == ">":
            return float(actual) > float(expected)
        if op == "<=":
            return float(actual) <= float(expected)
        if op == "<":
            return float(actual) < float(expected)
    except (TypeError, ValueError):
        return None
    if op == "==":
        if isinstance(expected, bool):
            return bool(actual) is expected
        if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
            return float(actual) == float(expected)
        return str(actual).strip().lower() == str(expected).strip().lower()
    if op == "!=":
        eq = _compare(actual, "==", expected)
        return None if eq is None else (not eq)
    if op == "IN":
        expected_list = [str(x).strip().upper() for x in (expected or [])]
        return str(actual).strip().upper() in expected_list
    raise ValueError(f"Unsupported operator: {op}")


def _combine_conjunction(option_lists: list[list[list[str]]]) -> list[list[str]]:
    """Cartesian product of proof options (for AND-like combination), deduplicated."""
    if not option_lists:
        return [[]]
    acc: list[list[str]] = [[]]
    for opts in option_lists:
        if not opts:
            continue
        next_acc: list[list[str]] = []
        for prefix in acc:
            for opt in opts:
                merged = list(dict.fromkeys(prefix + opt))
                next_acc.append(merged)
        acc = next_acc
    return acc


def _evaluate_node(node: ConditionNode, resolution: ResolutionResult) -> NodeEval:
    if isinstance(node, AtomicCondition):
        attr = node.attribute
        fact = resolution.resolved_facts.get(attr)
        if fact is None or fact.status == "UNKNOWN":
            pending_opts = [fact.pending_doc_ids] if (fact and fact.pending_doc_ids) else []
            return NodeEval(
                value=ThreeValuedLogic.UNKNOWN,
                required_attrs=[attr],
                missing_attrs=[attr],
                pending_proof_options=pending_opts,
            )
        if fact.status == "CONFLICT":
            return NodeEval(
                value=ThreeValuedLogic.UNKNOWN,
                required_attrs=[attr],
                conflict_attrs=[attr],
                conflict_proof_options=[fact.conflict_doc_ids] if fact.conflict_doc_ids else [],
            )

        passed = _compare(fact.value, node.operator, node.value)
        if passed is None:
            return NodeEval(
                value=ThreeValuedLogic.UNKNOWN,
                required_attrs=[attr],
                missing_attrs=[attr],
                pending_proof_options=[fact.proof_doc_ids] if fact.proof_doc_ids else [],
            )
        # Note: if multiple records agree on the exact same value, any single one (or the delta pair) suffices.
        # proof_doc_ids for delta corrections is [base, corr] (a single option).
        # For agreeing records, each individual doc_id can be its own proof option if they are independent!
        if len(fact.proof_doc_ids) > 1 and not fact.correction_chain:
            proof_opts = [[doc_id] for doc_id in fact.proof_doc_ids]
        else:
            proof_opts = [fact.proof_doc_ids]

        if passed:
            return NodeEval(
                value=ThreeValuedLogic.TRUE,
                required_attrs=[attr],
                true_proof_options=proof_opts,
            )
        return NodeEval(
            value=ThreeValuedLogic.FALSE,
            required_attrs=[attr],
            false_proof_options=proof_opts,
        )

    assert isinstance(node, CompositeCondition)
    child_evals = [_evaluate_node(c, resolution) for c in node.children]
    req_attrs = list(dict.fromkeys(a for ce in child_evals for a in ce.required_attrs))

    if node.kind == "AND":
        false_children = [ce for ce in child_evals if ce.value == ThreeValuedLogic.FALSE]
        if false_children:
            # Any single FALSE child falsifies the AND; collect all disqualifying options
            false_opts: list[list[str]] = []
            for fc in false_children:
                false_opts.extend(fc.false_proof_options)
            return NodeEval(
                value=ThreeValuedLogic.FALSE,
                required_attrs=req_attrs,
                false_proof_options=false_opts,
            )
        if all(ce.value == ThreeValuedLogic.TRUE for ce in child_evals):
            true_opts = _combine_conjunction([ce.true_proof_options for ce in child_evals])
            return NodeEval(
                value=ThreeValuedLogic.TRUE,
                required_attrs=req_attrs,
                true_proof_options=true_opts,
            )
        # UNKNOWN
        return NodeEval(
            value=ThreeValuedLogic.UNKNOWN,
            required_attrs=req_attrs,
            missing_attrs=list(dict.fromkeys(a for ce in child_evals for a in ce.missing_attrs)),
            conflict_attrs=list(dict.fromkeys(a for ce in child_evals for a in ce.conflict_attrs)),
            pending_proof_options=[o for ce in child_evals for o in ce.pending_proof_options],
            conflict_proof_options=[o for ce in child_evals for o in ce.conflict_proof_options],
        )

    if node.kind == "OR":
        true_children = [ce for ce in child_evals if ce.value == ThreeValuedLogic.TRUE]
        if true_children:
            true_opts = []
            for tc in true_children:
                true_opts.extend(tc.true_proof_options)
            return NodeEval(
                value=ThreeValuedLogic.TRUE,
                required_attrs=req_attrs,
                true_proof_options=true_opts,
            )
        if all(ce.value == ThreeValuedLogic.FALSE for ce in child_evals):
            false_opts = _combine_conjunction([ce.false_proof_options for ce in child_evals])
            return NodeEval(
                value=ThreeValuedLogic.FALSE,
                required_attrs=req_attrs,
                false_proof_options=false_opts,
            )
        return NodeEval(
            value=ThreeValuedLogic.UNKNOWN,
            required_attrs=req_attrs,
            missing_attrs=list(dict.fromkeys(a for ce in child_evals for a in ce.missing_attrs)),
            conflict_attrs=list(dict.fromkeys(a for ce in child_evals for a in ce.conflict_attrs)),
            pending_proof_options=[o for ce in child_evals for o in ce.pending_proof_options],
            conflict_proof_options=[o for ce in child_evals for o in ce.conflict_proof_options],
        )

    if node.kind == "UNLESS" and node.unless_condition is not None:
        main_eval = child_evals[0]
        exc_eval = _evaluate_node(node.unless_condition, resolution)
        all_req = list(dict.fromkeys(req_attrs + exc_eval.required_attrs))

        if exc_eval.value == ThreeValuedLogic.TRUE:
            return NodeEval(
                value=ThreeValuedLogic.TRUE,
                required_attrs=all_req,
                true_proof_options=exc_eval.true_proof_options,
            )
        if main_eval.value == ThreeValuedLogic.TRUE:
            return NodeEval(
                value=ThreeValuedLogic.TRUE,
                required_attrs=all_req,
                true_proof_options=main_eval.true_proof_options,
            )
        if exc_eval.value == ThreeValuedLogic.FALSE and main_eval.value == ThreeValuedLogic.FALSE:
            false_opts = _combine_conjunction(
                [main_eval.false_proof_options, exc_eval.false_proof_options]
            )
            return NodeEval(
                value=ThreeValuedLogic.FALSE,
                required_attrs=all_req,
                false_proof_options=false_opts,
            )
        return NodeEval(
            value=ThreeValuedLogic.UNKNOWN,
            required_attrs=all_req,
            missing_attrs=list(dict.fromkeys(main_eval.missing_attrs + exc_eval.missing_attrs)),
            conflict_attrs=list(dict.fromkeys(main_eval.conflict_attrs + exc_eval.conflict_attrs)),
            pending_proof_options=main_eval.pending_proof_options + exc_eval.pending_proof_options,
            conflict_proof_options=main_eval.conflict_proof_options + exc_eval.conflict_proof_options,
        )

    raise ValueError(f"Invalid CompositeCondition: {node.kind}")


def evaluate_policy(resolution: ResolutionResult) -> EvaluationResult:
    """Evaluate all active policy clauses using three-valued logic."""
    if not resolution.has_binding_policy:
        if resolution.draft_only_doc_ids:
            reason = (
                "Only draft policy documents were found; a draft alone cannot establish "
                "binding eligibility requirements."
            )
        else:
            reason = "No binding final policy document was found in the submitted records."
        return EvaluationResult(
            decision=DecisionType.INSUFFICIENT_INFO,
            clause_evaluations=[],
            missing_attributes=["binding_policy"],
            reason_summary=reason,
        )

    if not resolution.active_policies:
        return EvaluationResult(
            decision=DecisionType.INSUFFICIENT_INFO,
            clause_evaluations=[],
            missing_attributes=["policy_conditions"],
            reason_summary="No evaluable policy conditions were extracted from the binding policy.",
        )

    clause_evals: list[ClauseEvaluation] = []
    missing_all: list[str] = []
    conflict_all: list[str] = []
    failed_clauses: list[str] = []
    passed_clauses: list[str] = []

    for clause in resolution.active_policies:
        ne = _evaluate_node(clause.condition, resolution)
        desc = clause.condition.description or clause.clause_id

        ce = ClauseEvaluation(
            clause_id=clause.clause_id,
            description=desc,
            source_doc_id=clause.source_doc_id,
            result=ne.value,
            required_attributes=ne.required_attrs,
            missing_attributes=ne.missing_attrs,
            conflict_attributes=ne.conflict_attrs,
            supporting_fact_docs=ne.true_proof_options,
            disqualifying_fact_docs=ne.false_proof_options,
            pending_fact_docs=ne.pending_proof_options + ne.conflict_proof_options,
        )
        clause_evals.append(ce)

        if ne.value == ThreeValuedLogic.TRUE:
            passed_clauses.append(clause.clause_id)
        elif ne.value == ThreeValuedLogic.FALSE:
            failed_clauses.append(clause.clause_id)
        else:
            missing_all.extend(ne.missing_attrs)
            conflict_all.extend(ne.conflict_attrs)

    missing_all = list(dict.fromkeys(missing_all))
    conflict_all = list(dict.fromkeys(conflict_all))

    if failed_clauses:
        decision = DecisionType.INELIGIBLE
        reason = f"Student failed {len(failed_clauses)} mandatory policy clause(s)."
    elif missing_all or conflict_all:
        decision = DecisionType.INSUFFICIENT_INFO
        parts = []
        if missing_all:
            parts.append(f"missing evidence for {', '.join(missing_all)}")
        if conflict_all:
            parts.append(f"unresolved conflict for {', '.join(conflict_all)}")
        reason = "Cannot determine eligibility due to " + " and ".join(parts) + "."
    else:
        decision = DecisionType.ELIGIBLE
        reason = f"All {len(passed_clauses)} mandatory policy clause(s) are conclusively satisfied."

    return EvaluationResult(
        decision=decision,
        clause_evaluations=clause_evals,
        missing_attributes=missing_all,
        conflicting_attributes=conflict_all,
        failed_clauses=failed_clauses,
        passed_clauses=passed_clauses,
        reason_summary=reason,
    )
