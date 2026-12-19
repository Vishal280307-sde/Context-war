"""Structured Evidence Knowledge Graph derived deterministically from resolved case data."""

from __future__ import annotations

from typing import Any

from .schemas import AuthorityType, FullAnalysisResponse


def build_knowledge_graph(analysis: FullAnalysisResponse) -> dict[str, Any]:
    """Construct a deduplicated, source-verified Evidence Knowledge Graph."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def add_node(node_id: str, node_type: str, label: str, meta: dict[str, Any] | None = None) -> None:
        if node_id not in nodes:
            nodes[node_id] = {
                "id": node_id,
                "type": node_type,
                "label": label,
                "metadata": meta or {},
            }

    def add_edge(src: str, rel: str, tgt: str, source_doc_id: str | None = None) -> None:
        if src not in nodes or tgt not in nodes:
            return
        key = (src, rel, tgt)
        if key not in seen_edges:
            seen_edges.add(key)
            edge: dict[str, Any] = {"source": src, "relation": rel, "target": tgt}
            if source_doc_id:
                edge["derived_from_doc"] = source_doc_id
            edges.append(edge)

    valid_doc_ids = {d.doc_id for d in analysis.extraction.documents}
    ds_map = {d.doc_id: d for d in analysis.resolution.document_statuses}
    trust_map = {t["doc_id"]: t for t in analysis.resolution.trust_assessments}

    # Target entity nodes
    target = analysis.extraction.target_entity
    student_node_id = None
    if target.student_name or target.roll_number:
        s_label = target.student_name or target.roll_number or "Student"
        student_node_id = f"STUDENT:{s_label}"
        add_node(student_node_id, "Student", s_label, {"roll_number": target.roll_number})

    company_node_id = None
    if target.company:
        company_node_id = f"COMPANY:{target.company}"
        add_node(company_node_id, "Company", target.company)

    drive_node_id = None
    if target.placement_drive:
        drive_node_id = f"DRIVE:{target.placement_drive}"
        add_node(drive_node_id, "PlacementDrive", target.placement_drive)

    # Document & Policy nodes
    for ext in analysis.extraction.documents:
        ds = ds_map.get(ext.doc_id)
        trust = trust_map.get(ext.doc_id, {})
        if ext.authority in (AuthorityType.FINAL_POLICY, AuthorityType.DRAFT_POLICY, AuthorityType.POLICY_ADDENDUM):
            n_type = "Policy"
        elif ext.authority == AuthorityType.OFFICIAL_CORRECTION:
            n_type = "OfficialCorrection"
        else:
            n_type = "Document"

        doc_node_id = f"DOC:{ext.doc_id}"
        add_node(
            doc_node_id,
            n_type,
            ext.doc_id,
            {
                "authority": ext.authority.value,
                "status": ds.status if ds else "UNKNOWN",
                "in_evidence_set": ext.doc_id in analysis.evidence,
                "verification_status": trust.get("provenance_status", "UNVERIFIED"),
            },
        )

        # Claimed issuer node
        issuer = trust.get("claimed_issuer")
        if issuer:
            issuer_node = f"ISSUER:{issuer}"
            add_node(issuer_node, "Document", issuer, {"role": "claimed_issuer"})
            add_edge(doc_node_id, "DOCUMENT_ISSUED_BY", issuer_node, ext.doc_id)

        # Document references
        for ref_id in ext.referenced_doc_ids:
            if ref_id in valid_doc_ids:
                ref_node = f"DOC:{ref_id}"
                if ref_node in nodes:
                    add_edge(doc_node_id, "DOCUMENT_REFERENCES", ref_node, ext.doc_id)

        # Policy applies to Company / Drive
        if n_type == "Policy":
            if company_node_id:
                add_edge(doc_node_id, "POLICY_APPLIES_TO", company_node_id, ext.doc_id)
            if drive_node_id:
                add_edge(doc_node_id, "POLICY_APPLIES_TO", drive_node_id, ext.doc_id)

    # Second pass for references to docs defined later in list
    for ext in analysis.extraction.documents:
        for ref_id in ext.referenced_doc_ids:
            if ref_id in valid_doc_ids:
                add_edge(f"DOC:{ext.doc_id}", "DOCUMENT_REFERENCES", f"DOC:{ref_id}", ext.doc_id)

    # Relationship edges from Layer 2 resolver
    rel_map = {
        "SUPERSEDES": "DOCUMENT_SUPERSEDES",
        "DRAFT_OF": "DOCUMENT_SUPERSEDES",
        "CORRECTS": "DOCUMENT_CORRECTS",
        "DERIVED_FROM": "DOCUMENT_CORRECTS",
        "AMENDS": "DOCUMENT_SUPERSEDES",
        "CONFLICTS_WITH": "DOCUMENT_CONTRADICTS",
    }
    for edge in analysis.resolution.relationship_graph:
        if edge.source_doc_id in valid_doc_ids and edge.target_doc_id in valid_doc_ids:
            mapped = rel_map.get(edge.relation)
            if mapped:
                if edge.relation == "DRAFT_OF":
                    add_edge(f"DOC:{edge.target_doc_id}", mapped, f"DOC:{edge.source_doc_id}", edge.target_doc_id)
                else:
                    add_edge(f"DOC:{edge.source_doc_id}", mapped, f"DOC:{edge.target_doc_id}", edge.source_doc_id)

    # Policy Clauses
    for ce in analysis.evaluation.clause_evaluations:
        clause_node = f"CLAUSE:{ce.clause_id}"
        add_node(
            clause_node,
            "PolicyClause",
            ce.description,
            {"result": ce.result.value, "source_doc_id": ce.source_doc_id},
        )
        if ce.source_doc_id in valid_doc_ids:
            add_edge(f"DOC:{ce.source_doc_id}", "POLICY_CONTAINS", clause_node, ce.source_doc_id)

    # Student Attributes & Facts
    for attr, fact in analysis.resolution.resolved_facts.items():
        attr_node = f"ATTR:{attr}"
        add_node(
            attr_node,
            "StudentAttribute",
            f"{attr} = {fact.value}" if fact.status == "ESTABLISHED" else f"{attr} ({fact.status})",
            {"attribute": attr, "value": fact.value, "status": fact.status},
        )
        for p_doc in fact.proof_doc_ids:
            if p_doc in valid_doc_ids:
                add_edge(attr_node, "FACT_ESTABLISHED_BY", f"DOC:{p_doc}", p_doc)
                add_edge(f"DOC:{p_doc}", "DOCUMENT_SUPPORTS", attr_node, p_doc)
        for c_doc in fact.conflict_doc_ids:
            if c_doc in valid_doc_ids:
                add_edge(f"DOC:{c_doc}", "DOCUMENT_CONTRADICTS", attr_node, c_doc)

    # Evidence Set & Final Decision
    ev_set_node = f"EVIDENCE_SET:{analysis.case_id}"
    add_node(ev_set_node, "EvidenceSet", f"Minimum Proof [{', '.join(analysis.evidence)}]", {"evidence": analysis.evidence})

    decision_node = f"DECISION:{analysis.decision.value.upper()}"
    add_node(
        decision_node,
        "Decision",
        analysis.decision.value.upper(),
        {"case_id": analysis.case_id, "reason": analysis.evaluation.reason_summary},
    )
    add_edge(decision_node, "DECISION_DERIVED_FROM", ev_set_node)

    for ev_id in analysis.evidence:
        if ev_id in valid_doc_ids:
            add_edge(f"DOC:{ev_id}", "EVIDENCE_USED_IN", ev_set_node, ev_id)
            add_edge(f"DOC:{ev_id}", "DOCUMENT_SUPPORTS", decision_node, ev_id)

    return {
        "case_id": analysis.case_id,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": list(nodes.values()),
        "edges": edges,
    }
