"""Layer 2: Deterministic Authority Resolution & Conflict Detection."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Optional

from .provenance import assess_document_trust
from .schemas import (
    ActivePolicyClause,
    AtomicCondition,
    AuthorityType,
    CompositeCondition,
    ConditionNode,
    DocumentResolutionStatus,
    ExtractedDocument,
    ExtractionResult,
    OverrideMode,
    PolicyRelationshipEdge,
    ResolutionResult,
    ResolvedFact,
    StudentFact,
    TargetEntity,
)


def _names_conflict(target_name: Optional[str], doc_name: Optional[str]) -> bool:
    """Return True if two student names clearly refer to different people."""
    if not target_name or not doc_name:
        return False
    t_parts = [p.lower() for p in target_name.split() if p]
    d_parts = [p.lower() for p in doc_name.split() if p]
    if not t_parts or not d_parts:
        return False
    # Exact match
    if t_parts == d_parts:
        return False
    # First name differs -> different person
    if t_parts[0] != d_parts[0]:
        return True
    # Both have last names and last names differ -> different person (e.g. Asha Verma vs Asha Nair)
    if len(t_parts) > 1 and len(d_parts) > 1 and t_parts[-1] != d_parts[-1]:
        return True
    return False


def _scope_matches(target: TargetEntity, doc_entity: TargetEntity) -> tuple[bool, str]:
    """Check whether company, placement drive, and academic session scopes match."""
    if target.company and doc_entity.company:
        if target.company.strip().lower() != doc_entity.company.strip().lower():
            return False, f"Scope mismatch: document targets company '{doc_entity.company}', not '{target.company}'."
    if target.placement_drive and doc_entity.placement_drive:
        if target.placement_drive.strip().lower() != doc_entity.placement_drive.strip().lower():
            return False, f"Scope mismatch: document targets drive '{doc_entity.placement_drive}', not '{target.placement_drive}'."
    if target.academic_session and doc_entity.academic_session:
        if target.academic_session.strip().lower() != doc_entity.academic_session.strip().lower():
            return False, f"Scope mismatch: document targets session '{doc_entity.academic_session}', not '{target.academic_session}'."
    return True, ""


def _entity_matches(target: TargetEntity, doc_entity: TargetEntity) -> bool:
    """Check whether a student record belongs to the target student."""
    if target.roll_number and doc_entity.roll_number:
        if target.roll_number.upper() != doc_entity.roll_number.upper():
            return False
    if _names_conflict(target.student_name, doc_entity.student_name):
        return False
    return True


def _condition_attributes(node: ConditionNode) -> list[str]:
    if isinstance(node, AtomicCondition):
        return [node.attribute]
    attrs: list[str] = []
    for child in node.children:
        attrs.extend(_condition_attributes(child))
    if node.unless_condition is not None:
        attrs.extend(_condition_attributes(node.unless_condition))
    return list(dict.fromkeys(attrs))


def _describe_condition(node: ConditionNode) -> str:
    if node.description:
        return node.description
    if isinstance(node, AtomicCondition):
        return f"{node.attribute} {node.operator} {node.value}"
    if node.kind == "UNLESS" and node.unless_condition:
        return f"({_describe_condition(node.children[0])}) UNLESS ({_describe_condition(node.unless_condition)})"
    joined = f" {node.kind} ".join(_describe_condition(c) for c in node.children)
    return joined


def resolve_authority(extraction: ExtractionResult) -> ResolutionResult:
    """Resolve policies, student facts, corrections, addendums, and conflicts deterministically."""
    target = extraction.target_entity
    doc_statuses: dict[str, DocumentResolutionStatus] = {}
    all_doc_ids = {d.doc_id for d in extraction.documents}
    trust_assessments = [assess_document_trust(d).model_dump(mode="json") for d in extraction.documents]
    relationship_graph: list[PolicyRelationshipEdge] = []
    invalid_refs: list[str] = []
    cyclic_refs: list[str] = []

    # Validate explicit target_doc_id references and detect cyclic supersession
    sup_edges: dict[str, str] = {}
    for doc in extraction.documents:
        t_id = doc.temporal.target_doc_id
        if t_id:
            if t_id not in all_doc_ids:
                invalid_refs.append(f"{doc.doc_id} -> {t_id} (nonexistent target)")
            else:
                sup_edges[doc.doc_id] = t_id

    for start in sup_edges:
        visited: set[str] = set()
        curr: Optional[str] = start
        while curr and curr in sup_edges:
            if curr in visited:
                cyclic_refs.append(f"Cycle detected involving {curr}")
                break
            visited.add(curr)
            curr = sup_edges[curr]

    final_policy_docs: list[ExtractedDocument] = []
    draft_policy_docs: list[ExtractedDocument] = []
    addendum_docs: list[ExtractedDocument] = []
    official_records: list[ExtractedDocument] = []
    official_corrections: list[ExtractedDocument] = []
    unofficial_docs: list[ExtractedDocument] = []
    mismatched_docs: list[ExtractedDocument] = []
    scope_mismatched_docs: list[ExtractedDocument] = []
    revoked_docs: list[ExtractedDocument] = []

    for doc in extraction.documents:
        claims: list[str] = []
        for cond in doc.policy_conditions:
            claims.append(_describe_condition(cond))
        for fact in doc.student_facts:
            if fact.is_pending:
                claims.append(f"{fact.attribute}: PENDING")
            elif fact.is_delta:
                sign = "+" if fact.delta_op == "ADD" else "-"
                claims.append(f"{fact.attribute}: {sign}{fact.delta_amount} (delta)")
            else:
                claims.append(f"{fact.attribute} = {fact.value}")

        if doc.is_revoked_or_expired:
            revoked_docs.append(doc)
            doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                doc_id=doc.doc_id,
                authority=doc.authority,
                status="REVOKED_EXPIRED",
                reason="Document is marked revoked, withdrawn, or expired.",
                extracted_claims=claims,
            )
            continue

        if doc.authority in (AuthorityType.UNOFFICIAL_NOISE, AuthorityType.UNKNOWN):
            unofficial_docs.append(doc)
            doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                doc_id=doc.doc_id,
                authority=doc.authority,
                status="IGNORED_NOISE",
                reason="Unofficial or unclassified communication cannot establish or override eligibility facts.",
                extracted_claims=claims,
            )
            continue

        scope_ok, scope_reason = _scope_matches(target, doc.entity)
        if not scope_ok:
            scope_mismatched_docs.append(doc)
            doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                doc_id=doc.doc_id,
                authority=doc.authority,
                status="SCOPE_MISMATCH",
                reason=scope_reason,
                extracted_claims=claims,
            )
            continue

        if doc.authority in (AuthorityType.OFFICIAL_RECORD, AuthorityType.OFFICIAL_CORRECTION):
            if not _entity_matches(target, doc.entity):
                mismatched_docs.append(doc)
                doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                    doc_id=doc.doc_id,
                    authority=doc.authority,
                    status="ENTITY_MISMATCH",
                    reason=(
                        f"Record belongs to {doc.entity.student_name or doc.entity.roll_number or 'another student'}, "
                        f"not target {target.student_name or target.roll_number}."
                    ),
                    extracted_claims=claims,
                )
                continue

        if doc.authority == AuthorityType.FINAL_POLICY:
            final_policy_docs.append(doc)
        elif doc.authority == AuthorityType.DRAFT_POLICY:
            draft_policy_docs.append(doc)
        elif doc.authority == AuthorityType.POLICY_ADDENDUM:
            addendum_docs.append(doc)
        elif doc.authority == AuthorityType.OFFICIAL_RECORD:
            official_records.append(doc)
        elif doc.authority == AuthorityType.OFFICIAL_CORRECTION:
            official_corrections.append(doc)

    # --- 1. POLICY RESOLUTION ---
    active_policies: list[ActivePolicyClause] = []
    superseded_policies: list[str] = []
    draft_only_doc_ids: list[str] = []

    # Sort final policies by timestamp if available (newest last)
    final_policy_docs.sort(key=lambda d: d.temporal.timestamp_epoch or 0.0)
    winning_final_doc: Optional[ExtractedDocument] = (
        final_policy_docs[-1] if final_policy_docs else None
    )

    if winning_final_doc:
        # Older final policies are superseded if a newer final policy exists with a timestamp
        for older in final_policy_docs[:-1]:
            if (winning_final_doc.temporal.timestamp_epoch or 0.0) > (older.temporal.timestamp_epoch or 0.0):
                superseded_policies.append(older.doc_id)
                doc_statuses[older.doc_id] = DocumentResolutionStatus(
                    doc_id=older.doc_id,
                    authority=older.authority,
                    status="SUPERSEDED",
                    superseded_by=winning_final_doc.doc_id,
                    reason=f"Superseded by newer final policy {winning_final_doc.doc_id}.",
                    extracted_claims=[_describe_condition(c) for c in older.policy_conditions],
                )
            else:
                # Both active if no temporal order
                for cond in older.policy_conditions:
                    active_policies.append(
                        ActivePolicyClause(
                            clause_id=cond.clause_id,
                            condition=cond,
                            source_doc_id=older.doc_id,
                        )
                    )
                doc_statuses[older.doc_id] = DocumentResolutionStatus(
                    doc_id=older.doc_id,
                    authority=older.authority,
                    status="ACTIVE",
                    reason="Active final policy.",
                    extracted_claims=[_describe_condition(c) for c in older.policy_conditions],
                )

        # Draft policies are superseded by final policy
        for draft in draft_policy_docs:
            superseded_policies.append(draft.doc_id)
            relationship_graph.append(
                PolicyRelationshipEdge(
                    source_doc_id=draft.doc_id,
                    relation="DRAFT_OF",
                    target_doc_id=winning_final_doc.doc_id,
                )
            )
            relationship_graph.append(
                PolicyRelationshipEdge(
                    source_doc_id=winning_final_doc.doc_id,
                    relation="SUPERSEDES",
                    target_doc_id=draft.doc_id,
                )
            )
            doc_statuses[draft.doc_id] = DocumentResolutionStatus(
                doc_id=draft.doc_id,
                authority=draft.authority,
                status="SUPERSEDED",
                superseded_by=winning_final_doc.doc_id,
                reason=f"Draft policy superseded by final policy {winning_final_doc.doc_id}.",
                extracted_claims=[_describe_condition(c) for c in draft.policy_conditions],
            )

        # Add clauses from winning final policy
        for cond in winning_final_doc.policy_conditions:
            active_policies.append(
                ActivePolicyClause(
                    clause_id=cond.clause_id,
                    condition=cond,
                    source_doc_id=winning_final_doc.doc_id,
                )
            )
        doc_statuses[winning_final_doc.doc_id] = DocumentResolutionStatus(
            doc_id=winning_final_doc.doc_id,
            authority=winning_final_doc.authority,
            status="ACTIVE",
            reason="Binding final policy.",
            extracted_claims=[_describe_condition(c) for c in winning_final_doc.policy_conditions],
        )

        # Apply Policy Addendums (modify only explicitly changed attributes/clauses)
        for add_doc in addendum_docs:
            add_claims = [_describe_condition(c) for c in add_doc.policy_conditions]
            if not add_doc.policy_conditions:
                doc_statuses[add_doc.doc_id] = DocumentResolutionStatus(
                    doc_id=add_doc.doc_id,
                    authority=add_doc.authority,
                    status="ACTIVE",
                    reason="Addendum acknowledged; no structured clause overrides extracted.",
                    extracted_claims=add_claims,
                )
                continue

            for new_cond in add_doc.policy_conditions:
                new_attrs = set(_condition_attributes(new_cond))
                replaced = False
                for idx, existing in enumerate(active_policies):
                    existing_attrs = set(_condition_attributes(existing.condition))
                    if new_attrs & existing_attrs:
                        relationship_graph.append(
                            PolicyRelationshipEdge(
                                source_doc_id=add_doc.doc_id,
                                relation="AMENDS",
                                target_doc_id=existing.source_doc_id,
                                attribute=",".join(sorted(new_attrs & existing_attrs)),
                            )
                        )
                        active_policies[idx] = ActivePolicyClause(
                            clause_id=new_cond.clause_id,
                            condition=new_cond,
                            source_doc_id=add_doc.doc_id,
                            superseded_doc_ids=[existing.source_doc_id],
                            modified_by_addendum=add_doc.doc_id,
                        )
                        replaced = True
                if not replaced:
                    active_policies.append(
                        ActivePolicyClause(
                            clause_id=new_cond.clause_id,
                            condition=new_cond,
                            source_doc_id=add_doc.doc_id,
                            modified_by_addendum=add_doc.doc_id,
                        )
                    )

            doc_statuses[add_doc.doc_id] = DocumentResolutionStatus(
                doc_id=add_doc.doc_id,
                authority=add_doc.authority,
                status="ACTIVE",
                reason="Policy addendum modifies only its explicitly updated clauses; unmodified clauses remain active.",
                extracted_claims=add_claims,
            )
    else:
        # No final policy! Drafts alone cannot establish binding requirements.
        for draft in draft_policy_docs:
            draft_only_doc_ids.append(draft.doc_id)
            doc_statuses[draft.doc_id] = DocumentResolutionStatus(
                doc_id=draft.doc_id,
                authority=draft.authority,
                status="DRAFT_NON_BINDING",
                reason="Draft policy alone cannot establish binding eligibility requirements without a final policy.",
                extracted_claims=[_describe_condition(c) for c in draft.policy_conditions],
            )
        for add_doc in addendum_docs:
            doc_statuses[add_doc.doc_id] = DocumentResolutionStatus(
                doc_id=add_doc.doc_id,
                authority=add_doc.authority,
                status="DRAFT_NON_BINDING",
                reason="Addendum has no binding base final policy.",
                extracted_claims=[_describe_condition(c) for c in add_doc.policy_conditions],
            )

    has_binding_policy = len(active_policies) > 0

    # --- 2. STUDENT FACT RESOLUTION ---
    facts_by_attr: dict[str, list[tuple[ExtractedDocument, StudentFact]]] = defaultdict(list)
    corrections_by_attr: dict[str, list[tuple[ExtractedDocument, StudentFact]]] = defaultdict(list)

    for doc in official_records:
        for fact in doc.student_facts:
            facts_by_attr[fact.attribute].append((doc, fact))

    for doc in official_corrections:
        for fact in doc.student_facts:
            corrections_by_attr[fact.attribute].append((doc, fact))

    all_attrs = set(facts_by_attr.keys()) | set(corrections_by_attr.keys())
    resolved_facts: dict[str, ResolvedFact] = {}

    superseded_fact_docs: dict[str, str] = {}
    conflicting_fact_docs: set[str] = set()

    for attr in sorted(all_attrs):
        base_entries = facts_by_attr.get(attr, [])
        corr_entries = corrections_by_attr.get(attr, [])

        # Separate pending markers from concrete values
        concrete_bases = [(d, f) for d, f in base_entries if not f.is_pending]
        pending_bases = [(d, f) for d, f in base_entries if f.is_pending]

        # First resolve base official records among themselves (temporal or conflict)
        winning_base: Optional[tuple[ExtractedDocument, StudentFact]] = None
        base_conflict_docs: list[str] = []
        base_conflict_vals: list[Any] = []
        base_superseded: list[str] = []

        if len(concrete_bases) == 1:
            winning_base = concrete_bases[0]
        elif len(concrete_bases) > 1:
            distinct_vals = {repr(f.value) for _, f in concrete_bases}
            if len(distinct_vals) == 1:
                # Multiple records agree on the exact same value; prefer earliest or any deterministic
                winning_base = concrete_bases[0]
            else:
                # Check if timestamps resolve the disagreement
                with_ts = [(d, f) for d, f in concrete_bases if f.timestamp_epoch is not None]
                if len(with_ts) == len(concrete_bases):
                    sorted_ts = sorted(concrete_bases, key=lambda x: x[1].timestamp_epoch or 0.0)
                    newest_ts = sorted_ts[-1][1].timestamp_epoch
                    ties = [x for x in sorted_ts if x[1].timestamp_epoch == newest_ts]
                    if len({repr(f.value) for _, f in ties}) == 1:
                        winning_base = ties[-1]
                        for d, _ in sorted_ts:
                            if d.doc_id != winning_base[0].doc_id:
                                base_superseded.append(d.doc_id)
                                superseded_fact_docs[d.doc_id] = winning_base[0].doc_id
                    else:
                        base_conflict_docs = [d.doc_id for d, _ in ties]
                        base_conflict_vals = [f.value for _, f in ties]
                else:
                    # Equal authority disagreement without temporal precedence -> CONFLICT
                    base_conflict_docs = [d.doc_id for d, _ in concrete_bases]
                    base_conflict_vals = [f.value for _, f in concrete_bases]

        # Now apply official corrections if present
        if corr_entries:
            # Sort corrections by timestamp if available
            corr_sorted = sorted(corr_entries, key=lambda x: x[1].timestamp_epoch or 0.0)
            corr_doc, corr_fact = corr_sorted[-1]

            if corr_fact.is_delta or corr_fact.override_mode == OverrideMode.DELTA_DEPENDENT:
                # DELTA_DEPENDENT: requires both base and correction document
                target_base: Optional[tuple[ExtractedDocument, StudentFact]] = None
                if corr_fact.target_doc_id:
                    for d, f in concrete_bases:
                        if d.doc_id == corr_fact.target_doc_id:
                            target_base = (d, f)
                            break
                if target_base is None:
                    target_base = winning_base

                if target_base is not None and isinstance(target_base[1].value, (int, float)):
                    base_val = float(target_base[1].value)
                    delta_amt = float(corr_fact.delta_amount or 0.0)
                    new_val = round(
                        base_val + delta_amt if corr_fact.delta_op == "ADD" else base_val - delta_amt,
                        4,
                    )
                    relationship_graph.append(
                        PolicyRelationshipEdge(
                            source_doc_id=corr_doc.doc_id,
                            relation="DERIVED_FROM",
                            target_doc_id=target_base[0].doc_id,
                            attribute=attr,
                        )
                    )
                    resolved_facts[attr] = ResolvedFact(
                        attribute=attr,
                        value=new_val,
                        status="ESTABLISHED",
                        proof_doc_ids=[target_base[0].doc_id, corr_doc.doc_id],
                        superseded_doc_ids=base_superseded,
                        previous_value=target_base[1].value,
                        corrected_value=new_val,
                        correction_chain=[
                            f"{target_base[0].doc_id} ({target_base[1].value}) + {corr_doc.doc_id} -> {new_val}"
                        ],
                    )
                else:
                    # Delta correction without a valid base record -> UNKNOWN
                    resolved_facts[attr] = ResolvedFact(
                        attribute=attr,
                        value=None,
                        status="UNKNOWN",
                        is_pending_explicit=True,
                        pending_doc_ids=[corr_doc.doc_id],
                    )
            else:
                # SELF_CONTAINED correction: correction doc alone proves the new value
                prev_val = winning_base[1].value if winning_base else None
                sup_ids = list(base_superseded)
                for d, _ in concrete_bases:
                    if d.doc_id not in sup_ids:
                        sup_ids.append(d.doc_id)
                        superseded_fact_docs[d.doc_id] = corr_doc.doc_id

                for sup_id in sup_ids:
                    relationship_graph.append(
                        PolicyRelationshipEdge(
                            source_doc_id=corr_doc.doc_id,
                            relation="CORRECTS",
                            target_doc_id=sup_id,
                            attribute=attr,
                        )
                    )

                resolved_facts[attr] = ResolvedFact(
                    attribute=attr,
                    value=corr_fact.value,
                    status="ESTABLISHED",
                    proof_doc_ids=[corr_doc.doc_id],
                    superseded_doc_ids=sup_ids,
                    previous_value=prev_val,
                    corrected_value=corr_fact.value,
                    correction_chain=[
                        f"{prev_val} -> {corr_fact.value} (corrected by {corr_doc.doc_id})"
                    ]
                    if prev_val is not None
                    else [f"Set to {corr_fact.value} by {corr_doc.doc_id}"],
                )
        elif base_conflict_docs:
            if len(base_conflict_docs) >= 2:
                for other_id in base_conflict_docs[1:]:
                    relationship_graph.append(
                        PolicyRelationshipEdge(
                            source_doc_id=base_conflict_docs[0],
                            relation="CONFLICTS_WITH",
                            target_doc_id=other_id,
                            attribute=attr,
                        )
                    )
            conflicting_fact_docs.update(base_conflict_docs)
            resolved_facts[attr] = ResolvedFact(
                attribute=attr,
                value=None,
                status="CONFLICT",
                conflict_doc_ids=base_conflict_docs,
                conflict_values=base_conflict_vals,
                superseded_doc_ids=base_superseded,
            )
        elif winning_base is not None:
            # Find all docs that establish the same value (for minimum set cover!)
            agreeing_docs = [
                d.doc_id
                for d, f in concrete_bases
                if repr(f.value) == repr(winning_base[1].value) and d.doc_id not in base_superseded
            ]
            resolved_facts[attr] = ResolvedFact(
                attribute=attr,
                value=winning_base[1].value,
                status="ESTABLISHED",
                proof_doc_ids=agreeing_docs or [winning_base[0].doc_id],
                superseded_doc_ids=base_superseded,
            )
        elif pending_bases:
            resolved_facts[attr] = ResolvedFact(
                attribute=attr,
                value=None,
                status="UNKNOWN",
                is_pending_explicit=True,
                pending_doc_ids=[d.doc_id for d, _ in pending_bases],
            )

    # Populate remaining document statuses for official records & corrections
    for doc in official_records + official_corrections:
        if doc.doc_id in doc_statuses:
            continue
        claims = []
        for f in doc.student_facts:
            if f.is_pending:
                claims.append(f"{f.attribute}: PENDING")
            elif f.is_delta:
                sign = "+" if f.delta_op == "ADD" else "-"
                claims.append(f"{f.attribute}: {sign}{f.delta_amount}")
            else:
                claims.append(f"{f.attribute} = {f.value}")

        if doc.doc_id in conflicting_fact_docs:
            doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                doc_id=doc.doc_id,
                authority=doc.authority,
                status="CONFLICTING",
                reason="Conflicts with another equally authoritative record without temporal precedence.",
                extracted_claims=claims,
            )
        elif doc.doc_id in superseded_fact_docs:
            # Check if ALL attributes in this doc were superseded, or only some
            doc_attrs = {f.attribute for f in doc.student_facts}
            still_used = any(
                doc.doc_id in resolved_facts[a].proof_doc_ids
                for a in doc_attrs
                if a in resolved_facts
            )
            if still_used:
                doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                    doc_id=doc.doc_id,
                    authority=doc.authority,
                    status="ACTIVE",
                    reason=f"Partially superseded by {superseded_fact_docs[doc.doc_id]}; remaining attributes stay active.",
                    extracted_claims=claims,
                )
            else:
                doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                    doc_id=doc.doc_id,
                    authority=doc.authority,
                    status="SUPERSEDED",
                    superseded_by=superseded_fact_docs[doc.doc_id],
                    reason=f"Superseded by {superseded_fact_docs[doc.doc_id]}.",
                    extracted_claims=claims,
                )
        else:
            doc_statuses[doc.doc_id] = DocumentResolutionStatus(
                doc_id=doc.doc_id,
                authority=doc.authority,
                status="ACTIVE",
                reason="Active official student record."
                if doc.authority == AuthorityType.OFFICIAL_RECORD
                else "Active official correction.",
                extracted_claims=claims,
            )

    ordered_statuses = [doc_statuses[d.doc_id] for d in extraction.documents if d.doc_id in doc_statuses]

    return ResolutionResult(
        target_entity=target,
        active_policies=active_policies,
        superseded_policies=superseded_policies,
        has_binding_policy=has_binding_policy,
        draft_only_doc_ids=draft_only_doc_ids,
        resolved_facts=resolved_facts,
        document_statuses=ordered_statuses,
        unofficial_ignored=[d.doc_id for d in unofficial_docs],
        entity_mismatched=[d.doc_id for d in mismatched_docs],
        scope_mismatched=[d.doc_id for d in scope_mismatched_docs],
        revoked_or_expired=[d.doc_id for d in revoked_docs],
        relationship_graph=relationship_graph,
        invalid_references_rejected=invalid_refs,
        cyclic_references_rejected=cyclic_refs,
        trust_assessments=trust_assessments,
    )
