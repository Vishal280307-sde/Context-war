"""Contextual AI Assistant grounded strictly in deterministic case analysis."""

from __future__ import annotations

import json
import os
import re

import httpx

from .schemas import AssistantRequest, AssistantResponse, DecisionType, ThreeValuedLogic


def _deterministic_answer(req: AssistantRequest) -> AssistantResponse:
    q = req.question.strip()
    lower = q.lower()
    analysis = req.analysis
    cited: list[str] = []

    # 1. Specific document inquiry (e.g. "Why was D2 ignored?")
    doc_refs = re.findall(r"\b(D\d+|DOC[-_]?\d+)\b", q, re.IGNORECASE)
    if doc_refs and any(k in lower for k in ["ignore", "supersed", "why", "status", "used", "selected", "not apply"]):
        target_id = doc_refs[0].upper()
        for ds in analysis.resolution.document_statuses:
            if ds.doc_id.upper() == target_id:
                cited.append(ds.doc_id)
                extra = f" Superseded by {ds.superseded_by}." if ds.superseded_by else ""
                in_ev = (
                    f" It WAS selected in the minimum evidence set ({', '.join(analysis.evidence)})."
                    if ds.doc_id in analysis.evidence
                    else " It was NOT needed in the minimum evidence set."
                )
                return AssistantResponse(
                    answer=f"{ds.doc_id} is classified as {ds.authority.value} with status {ds.status}.{extra} Reason: {ds.reason}{in_ev}",
                    cited_doc_ids=cited,
                )

    # 2. Why does the draft policy not apply?
    if "draft" in lower:
        drafts = [
            ds
            for ds in analysis.resolution.document_statuses
            if ds.authority.value == "DRAFT_POLICY"
        ]
        if not drafts:
            return AssistantResponse(
                answer="No draft policy documents were detected in this case.",
                cited_doc_ids=[],
            )
        lines = []
        for d in drafts:
            cited.append(d.doc_id)
            if d.superseded_by:
                cited.append(d.superseded_by)
                lines.append(f"{d.doc_id} is a Draft Policy and was superseded by Final Policy {d.superseded_by}.")
            else:
                lines.append(f"{d.doc_id} is a Draft Policy and cannot establish binding requirements without a Final Policy.")
        return AssistantResponse(answer=" ".join(lines), cited_doc_ids=list(dict.fromkeys(cited)))

    # 3. What evidence is missing / conflicts?
    if any(k in lower for k in ["missing", "insufficient", "unknown", "conflict", "lacking", "need"]):
        missing = analysis.evaluation.missing_attributes
        conflicts = analysis.evaluation.conflicting_attributes
        if not missing and not conflicts:
            return AssistantResponse(
                answer=f"No required evidence is missing or conflicting. All mandatory clauses are resolved, yielding {analysis.decision.value}.",
                cited_doc_ids=analysis.evidence,
            )
        parts = []
        if missing:
            parts.append(f"Missing required attributes: {', '.join(missing)}.")
        if conflicts:
            for attr in conflicts:
                fact = analysis.resolution.resolved_facts.get(attr)
                if fact:
                    cited.extend(fact.conflict_doc_ids)
                    parts.append(
                        f"Unresolved conflict on {attr} between {', '.join(fact.conflict_doc_ids)} (values: {fact.conflict_values})."
                    )
        return AssistantResponse(
            answer=" ".join(parts),
            cited_doc_ids=list(dict.fromkeys(cited or analysis.evidence)),
        )

    # 4. What single change would reverse the decision?
    if any(k in lower for k in ["reverse", "flip", "change", "become eligible", "become ineligible"]):
        if analysis.decision == DecisionType.ELIGIBLE:
            first_clause = next(
                (c for c in analysis.evaluation.clause_evaluations if c.result == ThreeValuedLogic.TRUE),
                None,
            )
            if first_clause:
                cited = [first_clause.source_doc_id]
                return AssistantResponse(
                    answer=(
                        f"The student is currently ELIGIBLE. Changing any mandatory attribute so that "
                        f"clause '{first_clause.description}' (from {first_clause.source_doc_id}) evaluates to FALSE "
                        f"(for example, lowering CGPA below the required threshold or adding an active backlog) "
                        f"would reverse the decision to INELIGIBLE."
                    ),
                    cited_doc_ids=cited,
                )
        elif analysis.decision == DecisionType.INELIGIBLE:
            failed = [c for c in analysis.evaluation.clause_evaluations if c.result == ThreeValuedLogic.FALSE]
            if len(failed) == 1:
                c = failed[0]
                cited = [c.source_doc_id]
                return AssistantResponse(
                    answer=(
                        f"Only one clause failed: '{c.description}' ({c.source_doc_id}). "
                        f"Updating {', '.join(c.required_attributes)} via an official record or correction to satisfy "
                        f"this condition would reverse the decision (to ELIGIBLE if no other clauses are unknown)."
                    ),
                    cited_doc_ids=cited,
                )
            elif len(failed) > 1:
                return AssistantResponse(
                    answer=(
                        f"{len(failed)} mandatory clauses failed ({', '.join(c.description for c in failed)}). "
                        f"A single attribute change cannot reverse the decision unless it resolves all failed clauses."
                    ),
                    cited_doc_ids=analysis.evidence,
                )
        else:
            missing = analysis.evaluation.missing_attributes
            conflicts = analysis.evaluation.conflicting_attributes
            return AssistantResponse(
                answer=(
                    f"The decision is currently INSUFFICIENT_INFO. Providing an official record for "
                    f"{', '.join(missing or conflicts)} would allow the deterministic engine to reach a definitive "
                    f"ELIGIBLE or INELIGIBLE verdict."
                ),
                cited_doc_ids=analysis.evidence,
            )

    # 5. Why was this evidence set selected?
    if any(k in lower for k in ["evidence set", "selected", "minimal", "why these", "why this evidence"]):
        reasons = [f"{doc_id}: {analysis.evidence_reasons.get(doc_id, '')}" for doc_id in analysis.evidence]
        return AssistantResponse(
            answer=f"{analysis.optimization_note} Selected [{', '.join(analysis.evidence)}]. " + " | ".join(reasons),
            cited_doc_ids=analysis.evidence,
        )

    # 6. General: Why eligible / ineligible / insufficient_info?
    clause_summaries = [
        f"{c.description} -> {c.result.value} (policy {c.source_doc_id})"
        for c in analysis.evaluation.clause_evaluations
    ]
    summary_text = (
        f"Decision: {analysis.decision.value.upper()}. {analysis.evaluation.reason_summary} "
        f"Minimum evidence: [{', '.join(analysis.evidence)}]."
    )
    if clause_summaries:
        summary_text += " Clause breakdown: " + "; ".join(clause_summaries) + "."
    return AssistantResponse(answer=summary_text, cited_doc_ids=analysis.evidence)


def ask_assistant(req: AssistantRequest) -> AssistantResponse:
    """Answer user questions strictly grounded in the deterministic analysis output."""
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            system_prompt = (
                "You are the Context War Contextual AI Assistant. "
                "Answer ONLY using the provided deterministic analysis JSON and documents. "
                "Never invent document IDs, values, or claim an unverified condition is proven."
            )
            payload = {
                "question": req.question,
                "decision": req.analysis.decision.value,
                "evidence": req.analysis.evidence,
                "evidence_reasons": req.analysis.evidence_reasons,
                "reason_summary": req.analysis.evaluation.reason_summary,
                "document_statuses": [d.model_dump() for d in req.analysis.resolution.document_statuses],
                "resolved_facts": {k: v.model_dump() for k, v in req.analysis.resolution.resolved_facts.items()},
            }
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {openai_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                        "temperature": 0,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": json.dumps(payload)},
                        ],
                    },
                )
                resp.raise_for_status()
                answer_text = resp.json()["choices"][0]["message"]["content"].strip()
                valid_ids = {d.id for d in req.documents}
                cited = [d for d in re.findall(r"\b(D\d+|DOC[-_]?\d+)\b", answer_text) if d in valid_ids]
                return AssistantResponse(
                    answer=answer_text,
                    cited_doc_ids=list(dict.fromkeys(cited)) or req.analysis.evidence,
                    mode="llm",
                )
        except Exception:
            pass
    return _deterministic_answer(req)
