"""Explicit Uncertainty Intelligence derived from deterministic resolution & 3-valued logic."""

from __future__ import annotations

from enum import Enum
from typing import Any

from .schemas import FullAnalysisResponse


class UncertaintyState(str, Enum):
    ESTABLISHED = "ESTABLISHED"
    MISSING = "MISSING"
    CONFLICT = "CONFLICT"
    UNVERIFIED = "UNVERIFIED"
    STALE = "STALE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


def build_uncertainty_report(analysis: FullAnalysisResponse) -> dict[str, Any]:
    """Build explicit attribute-level and document-level uncertainty report.

    Never generates arbitrary confidence percentages or treats MISSING as FALSE/TRUE.
    """
    trust_map = {t["doc_id"]: t for t in analysis.resolution.trust_assessments}
    ds_map = {d.doc_id: d for d in analysis.resolution.document_statuses}

    attributes: dict[str, dict[str, Any]] = {}

    # 1. Resolved or explicitly conflicting/pending attributes
    for attr, fact in analysis.resolution.resolved_facts.items():
        timestamps = [
            d.temporal.timestamp
            for d in analysis.extraction.documents
            if d.doc_id in fact.proof_doc_ids + fact.conflict_doc_ids and d.temporal.timestamp
        ]
        if fact.status == "CONFLICT":
            state = UncertaintyState.CONFLICT
            explanation = (
                f"Equal-authority records ({', '.join(fact.conflict_doc_ids)}) disagree on {attr} "
                f"without temporal or correction precedence."
            )
            prov_status = "UNVERIFIED"
        elif fact.status == "UNKNOWN":
            state = UncertaintyState.MISSING
            explanation = f"{attr} is explicitly pending or lacks a valid base record."
            prov_status = "UNVERIFIED"
        else:
            state = UncertaintyState.ESTABLISHED
            first_proof = fact.proof_doc_ids[0] if fact.proof_doc_ids else None
            prov_status = (
                trust_map.get(first_proof, {}).get("provenance_status", "UNVERIFIED")
                if first_proof
                else "UNVERIFIED"
            )
            explanation = (
                f"{attr} established as {fact.value} by {', '.join(fact.proof_doc_ids)} "
                f"(provenance: {prov_status})."
            )

        attributes[attr] = {
            "attribute": attr,
            "value": fact.value,
            "status": state.value,
            "supporting_doc_ids": fact.proof_doc_ids,
            "conflicting_doc_ids": fact.conflict_doc_ids,
            "provenance_status": prov_status,
            "timestamps": timestamps,
            "explanation": explanation,
        }

    # 2. Required by active policy clauses but completely absent -> MISSING
    for missing_attr in analysis.evaluation.missing_attributes:
        if missing_attr not in attributes:
            attributes[missing_attr] = {
                "attribute": missing_attr,
                "value": None,
                "status": UncertaintyState.MISSING.value,
                "supporting_doc_ids": [],
                "conflicting_doc_ids": [],
                "provenance_status": "UNVERIFIED",
                "timestamps": [],
                "explanation": (
                    f"Required by active policy, but no authoritative record for {missing_attr} "
                    "was provided. Never assumed satisfied."
                ),
            }

    # 3. Document-level STALE / NOT_APPLICABLE / UNVERIFIED classification
    document_states: list[dict[str, Any]] = []
    for ds in analysis.resolution.document_statuses:
        trust = trust_map.get(ds.doc_id, {})
        if ds.status in ("SUPERSEDED", "REVOKED_EXPIRED"):
            u_state = UncertaintyState.STALE
        elif ds.status in ("SCOPE_MISMATCH", "ENTITY_MISMATCH", "IGNORED_NOISE"):
            u_state = UncertaintyState.NOT_APPLICABLE
        elif ds.status == "CONFLICTING":
            u_state = UncertaintyState.CONFLICT
        elif trust.get("provenance_status") == "UNVERIFIED":
            u_state = UncertaintyState.UNVERIFIED
        else:
            u_state = UncertaintyState.ESTABLISHED

        document_states.append(
            {
                "doc_id": ds.doc_id,
                "uncertainty_state": u_state.value,
                "resolution_status": ds.status,
                "provenance_status": trust.get("provenance_status", "UNVERIFIED"),
                "reason": ds.reason,
            }
        )

    return {
        "case_id": analysis.case_id,
        "final_decision": analysis.decision.value,
        "attributes": attributes,
        "document_states": document_states,
        "summary": {
            "established_count": sum(1 for a in attributes.values() if a["status"] == "ESTABLISHED"),
            "missing_count": sum(1 for a in attributes.values() if a["status"] == "MISSING"),
            "conflict_count": sum(1 for a in attributes.values() if a["status"] == "CONFLICT"),
            "stale_docs": [d["doc_id"] for d in document_states if d["uncertainty_state"] == "STALE"],
            "not_applicable_docs": [d["doc_id"] for d in document_states if d["uncertainty_state"] == "NOT_APPLICABLE"],
        },
    }
