"""Decision DNA: Proof-Carrying Intelligence, Authority Trail, Proof Explorer & What-If Simulator."""

from __future__ import annotations

import copy
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from .pipeline import run_full_pipeline
from .schemas import (
    ContextWarRequest,
    DecisionType,
    DocumentInput,
    FullAnalysisResponse,
    PolicyRelationshipEdge,
    ThreeValuedLogic,
)


STATE_EXPLANATIONS: dict[DecisionType, str] = {
    DecisionType.ELIGIBLE: (
        "All applicable eligibility criteria are supported by authoritative records."
    ),
    DecisionType.INELIGIBLE: (
        "The student fails at least one required criterion. The selected evidence "
        "establishes the disqualifying condition."
    ),
    DecisionType.INSUFFICIENT_INFO: (
        "The available evidence does not establish all required conditions, or authoritative "
        "records remain in conflict. No unsupported assumption has been made."
    ),
}


class SimulationMutation(BaseModel):
    action: Literal["modify_doc", "add_doc", "remove_doc", "set_fact"]
    doc_id: Optional[str] = None
    text: Optional[str] = None
    attribute: Optional[str] = None
    value: Optional[Any] = None


class SimulationRequest(BaseModel):
    mutations: list[SimulationMutation] = Field(..., min_length=1)
    baseline_case_id: Optional[str] = None
    baseline_question: Optional[str] = None
    baseline_documents: Optional[list[DocumentInput]] = None


def _build_minimum_proof(
    analysis: FullAnalysisResponse, documents: list[DocumentInput]
) -> dict[str, Any]:
    doc_map = {d.id: d.text for d in documents}
    ext_map = {d.doc_id: d for d in analysis.extraction.documents}
    ds_map = {d.doc_id: d for d in analysis.resolution.document_statuses}
    ev_set = set(analysis.evidence)

    selected_items: list[dict[str, Any]] = []
    for doc_id in analysis.evidence:
        ext = ext_map.get(doc_id)
        ds = ds_map.get(doc_id)
        clauses_supported = [
            ce.description
            for ce in analysis.evaluation.clause_evaluations
            if ce.source_doc_id == doc_id
            or any(doc_id in opt for opt in ce.supporting_fact_docs)
            or any(doc_id in opt for opt in ce.disqualifying_fact_docs)
            or any(doc_id in opt for opt in ce.pending_fact_docs)
        ]
        attrs_established = [
            f"{attr} = {fact.value}"
            for attr, fact in analysis.resolution.resolved_facts.items()
            if doc_id in fact.proof_doc_ids
        ]
        corr_deps = [
            f"{attr}: {', '.join(fact.correction_chain)}"
            for attr, fact in analysis.resolution.resolved_facts.items()
            if doc_id in fact.proof_doc_ids and fact.correction_chain
        ]
        selected_items.append(
            {
                "doc_id": doc_id,
                "title": (doc_map.get(doc_id, "")[:90] + ("..." if len(doc_map.get(doc_id, "")) > 90 else "")),
                "full_text": doc_map.get(doc_id, ""),
                "evidence_type": ds.authority.value if ds else (ext.authority.value if ext else "UNKNOWN"),
                "policy_clauses_supported": list(dict.fromkeys(clauses_supported)),
                "student_attributes_established": attrs_established,
                "correction_dependencies": corr_deps,
                "reason_for_inclusion": analysis.evidence_reasons.get(
                    doc_id, ds.reason if ds else "Required proof record."
                ),
            }
        )

    excluded_items: list[dict[str, Any]] = []
    for d in documents:
        if d.id in ev_set:
            continue
        ds = ds_map.get(d.id)
        status = ds.status if ds else "EXCLUDED"
        if status == "ACTIVE":
            reason = "Valid record, but not needed in the mathematically smallest sufficient proof."
        else:
            reason = ds.reason if ds else "Excluded from minimal proof."
        excluded_items.append(
            {
                "doc_id": d.id,
                "evidence_type": ds.authority.value if ds else "UNKNOWN",
                "status": status,
                "reason_for_exclusion": reason,
            }
        )

    count = len(selected_items)
    noun = "document" if count == 1 else "documents"
    summary = f"These {count} {noun} form the minimum sufficient proof for this decision."

    valid_ids = {d.id for d in documents}
    proof_integrity = {
        "all_ids_in_packet": all(d in valid_ids for d in analysis.evidence),
        "within_five_limit": 1 <= len(analysis.evidence) <= 5,
        "unique_ids": len(set(analysis.evidence)) == len(analysis.evidence),
    }

    return {
        "selected_evidence": selected_items,
        "excluded_records": excluded_items,
        "proof_summary": summary,
        "proof_integrity": proof_integrity,
    }


def _build_authority_trail(
    analysis: FullAnalysisResponse,
) -> dict[str, Any]:
    trust_map = {t["doc_id"]: t for t in analysis.resolution.trust_assessments}
    ds_map = {d.doc_id: d for d in analysis.resolution.document_statuses}
    edges: list[PolicyRelationshipEdge] = list(analysis.resolution.relationship_graph)

    # Add SUPPORTS edges from selected evidence to the final decision node
    for ev_id in analysis.evidence:
        edges.append(
            PolicyRelationshipEdge(
                source_doc_id=ev_id,
                relation="SUPPORTS",
                target_doc_id=f"DECISION:{analysis.decision.value.upper()}",
            )
        )

    docs_trail: list[dict[str, Any]] = []
    for ext in analysis.extraction.documents:
        ds = ds_map.get(ext.doc_id)
        trust = trust_map.get(ext.doc_id, {})
        doc_edges = [
            e.model_dump()
            for e in edges
            if e.source_doc_id == ext.doc_id or e.target_doc_id == ext.doc_id
        ]

        ver_status = trust.get("provenance_status", "UNVERIFIED")
        ver_label = (
            "Verified"
            if ver_status == "VERIFIED" and trust.get("issuer_verified")
            else ("Invalid" if ver_status == "INVALID" else "Unverified")
        )

        scope_parts = []
        if ext.entity.company:
            scope_parts.append(f"Company: {ext.entity.company}")
        if ext.entity.placement_drive:
            scope_parts.append(f"Drive: {ext.entity.placement_drive}")
        if ext.entity.academic_session:
            scope_parts.append(f"Session: {ext.entity.academic_session}")

        target_ent = ", ".join(
            p for p in [ext.entity.student_name, ext.entity.roll_number] if p
        ) or "General / Policy"

        docs_trail.append(
            {
                "doc_id": ext.doc_id,
                "claimed_issuing_authority": trust.get("claimed_issuer") or "Unspecified",
                "source_type": ext.authority.value,
                "approval_status": trust.get("approval_status", "UNSPECIFIED"),
                "verification_status": ver_label,
                "effective_date": trust.get("effective_date") or ext.effective_date or "Unspecified",
                "target_entity": target_ent,
                "applicable_scope": ", ".join(scope_parts) if scope_parts else "Target Drive Scope",
                "relationships": doc_edges,
                "resolution_outcome": ds.status if ds else "UNKNOWN",
                "resolution_reason": ds.reason if ds else "",
                "superseded_by": ds.superseded_by if ds else None,
                "in_minimum_proof": ext.doc_id in analysis.evidence,
            }
        )

    return {
        "documents": docs_trail,
        "relationship_graph": [e.model_dump() for e in edges],
        "accepted_ids": [d["doc_id"] for d in docs_trail if d["resolution_outcome"] == "ACTIVE"],
        "rejected_or_superseded_ids": [
            d["doc_id"] for d in docs_trail if d["resolution_outcome"] != "ACTIVE"
        ],
    }


def _build_sensitivity_hints(analysis: FullAnalysisResponse) -> list[str]:
    hints: list[str] = []
    if analysis.decision == DecisionType.ELIGIBLE:
        for ce in analysis.evaluation.clause_evaluations:
            if ce.result == ThreeValuedLogic.TRUE:
                hints.append(
                    f"Changing {', '.join(ce.required_attributes)} to violate '{ce.description}' would flip the decision to INELIGIBLE."
                )
        if analysis.resolution.resolved_facts:
            first_attr = next(iter(analysis.resolution.resolved_facts))
            hints.append(
                f"Removing the official record for '{first_attr}' would change the decision to INSUFFICIENT_INFO."
            )
    elif analysis.decision == DecisionType.INELIGIBLE:
        failed = [c for c in analysis.evaluation.clause_evaluations if c.result == ThreeValuedLogic.FALSE]
        if len(failed) == 1:
            hints.append(
                f"Updating {', '.join(failed[0].required_attributes)} to satisfy '{failed[0].description}' would flip the decision."
            )
        elif len(failed) > 1:
            hints.append(
                f"Multiple clauses failed ({len(failed)}); all failed conditions must be satisfied to become ELIGIBLE."
            )
    else:
        if analysis.evaluation.missing_attributes:
            hints.append(
                f"Supplying official records for {', '.join(analysis.evaluation.missing_attributes)} can resolve INSUFFICIENT_INFO."
            )
        if analysis.evaluation.conflicting_attributes:
            hints.append(
                f"Resolving equal-authority conflict on {', '.join(analysis.evaluation.conflicting_attributes)} via official correction can resolve INSUFFICIENT_INFO."
            )
    return hints


def build_decision_dna(
    analysis: FullAnalysisResponse, documents: list[DocumentInput]
) -> dict[str, Any]:
    """Build the complete Decision DNA report from deterministic backend analysis."""
    minimum_proof = _build_minimum_proof(analysis, documents)
    authority_trail = _build_authority_trail(analysis)
    sensitivity_hints = _build_sensitivity_hints(analysis)

    criteria = [
        {
            "clause_id": ce.clause_id,
            "description": ce.description,
            "source_doc_id": ce.source_doc_id,
            "status": (
                "PASSED"
                if ce.result == ThreeValuedLogic.TRUE
                else ("FAILED" if ce.result == ThreeValuedLogic.FALSE else "UNKNOWN")
            ),
            "required_attributes": ce.required_attributes,
            "missing_attributes": ce.missing_attributes,
            "conflict_attributes": ce.conflict_attributes,
        }
        for ce in analysis.evaluation.clause_evaluations
    ]

    return {
        "case_id": analysis.case_id,
        "question": analysis.question,
        "decision": analysis.decision.value,
        "decision_basis": STATE_EXPLANATIONS[analysis.decision],
        "reason_summary": analysis.evaluation.reason_summary,
        "policy_criteria": criteria,
        "minimum_proof": minimum_proof,
        "authority_trail": authority_trail,
        "decision_sensitivity": {
            "hints": sensitivity_hints,
            "mutable_facts": {
                k: {
                    "value": v.value,
                    "status": v.status,
                    "proof_doc_ids": v.proof_doc_ids,
                }
                for k, v in analysis.resolution.resolved_facts.items()
            },
        },
        "insufficient_info_details": {
            "missing_attributes": analysis.evaluation.missing_attributes,
            "conflicting_attributes": analysis.evaluation.conflicting_attributes,
            "unresolved_clauses": [
                c["description"] for c in criteria if c["status"] == "UNKNOWN"
            ],
        },
    }


def build_proof_explorer(
    analysis: FullAnalysisResponse, documents: list[DocumentInput]
) -> dict[str, Any]:
    """Build interactive Proof Explorer data for every document in the packet."""
    doc_map = {d.id: d.text for d in documents}
    ds_map = {d.doc_id: d for d in analysis.resolution.document_statuses}
    trust_map = {t["doc_id"]: t for t in analysis.resolution.trust_assessments}

    items: dict[str, dict[str, Any]] = {}
    for ext in analysis.extraction.documents:
        doc_id = ext.doc_id
        ds = ds_map.get(doc_id)
        trust = trust_map.get(doc_id, {})

        competing_records: list[dict[str, Any]] = []
        if ds and ds.status == "CONFLICTING":
            for attr, fact in analysis.resolution.resolved_facts.items():
                if doc_id in fact.conflict_doc_ids:
                    for idx, cid in enumerate(fact.conflict_doc_ids):
                        if cid != doc_id:
                            competing_records.append(
                                {
                                    "doc_id": cid,
                                    "attribute": attr,
                                    "value": fact.conflict_values[idx] if idx < len(fact.conflict_values) else None,
                                    "text": doc_map.get(cid, ""),
                                }
                            )

        items[doc_id] = {
            "doc_id": doc_id,
            "text": doc_map.get(doc_id, ext.raw_text),
            "authority": ext.authority.value,
            "status": ds.status if ds else "UNKNOWN",
            "verification_status": trust.get("provenance_status", "UNVERIFIED"),
            "extracted_claims": ds.extracted_claims if ds else [],
            "necessary_for_proof": doc_id in analysis.evidence,
            "reason": analysis.evidence_reasons.get(doc_id, ds.reason if ds else ""),
            "superseded_by": ds.superseded_by if ds else None,
            "competing_records": competing_records,
        }

    return {
        "case_id": analysis.case_id,
        "decision": analysis.decision.value,
        "evidence": analysis.evidence,
        "documents": items,
    }


def simulate_case(
    case_id: str,
    question: str,
    baseline_documents: list[DocumentInput],
    mutations: list[SimulationMutation],
) -> dict[str, Any]:
    """Run an isolated What-If simulation against an immutable baseline packet."""
    # 1. Evaluate immutable baseline
    baseline_req = ContextWarRequest(
        case_id=case_id,
        question=question,
        documents=copy.deepcopy(baseline_documents),
    )
    baseline_analysis = run_full_pipeline(baseline_req, use_llm=False)

    # 2. Apply mutations to a separate copy
    sim_docs: list[DocumentInput] = [DocumentInput(id=d.id, text=d.text) for d in baseline_documents]
    change_descriptions: list[str] = []

    for mut in mutations:
        if mut.action == "modify_doc" and mut.doc_id and mut.text:
            for idx, d in enumerate(sim_docs):
                if d.id == mut.doc_id:
                    change_descriptions.append(f"Modified {d.id}: '{d.text}' -> '{mut.text}'")
                    sim_docs[idx] = DocumentInput(id=d.id, text=mut.text)
                    break
        elif mut.action == "remove_doc" and mut.doc_id:
            before_len = len(sim_docs)
            sim_docs = [d for d in sim_docs if d.id != mut.doc_id]
            if len(sim_docs) < before_len:
                change_descriptions.append(f"Removed document {mut.doc_id}")
        elif mut.action == "add_doc" and mut.doc_id and mut.text:
            if not any(d.id == mut.doc_id for d in sim_docs) and len(sim_docs) < 30:
                sim_docs.append(DocumentInput(id=mut.doc_id, text=mut.text))
                change_descriptions.append(f"Added document {mut.doc_id}: '{mut.text}'")
        elif mut.action == "set_fact" and mut.attribute is not None:
            attr = mut.attribute
            val = mut.value
            target_student = baseline_analysis.extraction.target_entity.student_name or "Student"
            existing_fact = baseline_analysis.resolution.resolved_facts.get(attr)
            target_doc_id = mut.doc_id or (
                existing_fact.proof_doc_ids[0]
                if existing_fact and existing_fact.proof_doc_ids
                else f"SIM_{attr.upper()}"
            )
            if attr == "cgpa":
                text = (
                    f"{target_student} has a CGPA of {val}."
                    if existing_fact and existing_fact.proof_doc_ids
                    else f"Official correction: {target_student} has a CGPA of {val}."
                )
            elif attr == "active_backlogs":
                text = (
                    f"{target_student} has {val} active backlogs."
                    if existing_fact and existing_fact.proof_doc_ids
                    else f"Official correction: {target_student} has {val} active backlogs."
                )
            else:
                text = f"Official correction: {target_student} {attr} is {val}."

            existing_idx = next((i for i, d in enumerate(sim_docs) if d.id == target_doc_id), None)
            if existing_idx is not None:
                sim_docs[existing_idx] = DocumentInput(id=target_doc_id, text=text)
            elif len(sim_docs) < 30:
                sim_docs.append(DocumentInput(id=target_doc_id, text=text))
            change_descriptions.append(f"Simulated {attr} = {val} via {target_doc_id}")

    # 3. Run real backend engine on simulated packet
    sim_req = ContextWarRequest(
        case_id=f"{case_id}-SIM",
        question=question,
        documents=sim_docs,
    )
    sim_analysis = run_full_pipeline(sim_req, use_llm=False)

    # 4. Diff criteria
    orig_clauses = {c.description: c.result.value for c in baseline_analysis.evaluation.clause_evaluations}
    sim_clauses = {c.description: c.result.value for c in sim_analysis.evaluation.clause_evaluations}
    changed_criteria: list[dict[str, str]] = []
    for desc in dict.fromkeys(list(orig_clauses.keys()) + list(sim_clauses.keys())):
        o = orig_clauses.get(desc, "N/A")
        s = sim_clauses.get(desc, "N/A")
        if o != s:
            changed_criteria.append({"criterion": desc, "original": o, "simulated": s})

    if baseline_analysis.decision != sim_analysis.decision:
        why_changed = (
            f"Decision changed from {baseline_analysis.decision.value.upper()} to "
            f"{sim_analysis.decision.value.upper()} because: {sim_analysis.evaluation.reason_summary}"
        )
    else:
        why_changed = (
            f"Decision remained {sim_analysis.decision.value.upper()}. "
            f"{sim_analysis.evaluation.reason_summary}"
        )

    return {
        "case_id": case_id,
        "changes_applied": change_descriptions,
        "original_decision": baseline_analysis.decision.value,
        "simulated_decision": sim_analysis.decision.value,
        "original_evidence": baseline_analysis.evidence,
        "simulated_evidence": sim_analysis.evidence,
        "changed_criteria": changed_criteria,
        "why_changed": why_changed,
        "simulated_dna": build_decision_dna(sim_analysis, sim_docs),
        "simulated_documents": [d.model_dump() for d in sim_docs],
    }
