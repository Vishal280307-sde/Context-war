"""Exact Context War Scoring Engine."""

from __future__ import annotations

from .schemas import DecisionType, ScoreRequest, ScoreResult


def score_submission(req: ScoreRequest) -> ScoreResult:
    """Compute exact Context War score (0..100).

    Formula:
      Decision score: 40 points if submitted_decision == expected_decision else 0.
      Evidence score: 120 * len(matching) / (len(submitted) + len(expected))
    Invalidation rules (score = 0):
      - Empty submitted_evidence
      - More than 5 submitted_evidence IDs
      - Duplicate IDs in submitted_evidence
      - Any ID not in valid_doc_ids
    """
    invalidation_reasons: list[str] = []
    submitted = req.submitted_evidence
    expected = req.expected_evidence
    valid_set = set(req.valid_doc_ids)

    if not submitted:
        invalidation_reasons.append("Evidence list cannot be empty.")
    if len(submitted) > 5:
        invalidation_reasons.append(f"Submitted {len(submitted)} evidence IDs; maximum allowed is 5.")
    if len(set(submitted)) != len(submitted):
        invalidation_reasons.append("Duplicate document IDs in submitted evidence.")
    unknown_ids = [d for d in submitted if d not in valid_set]
    if unknown_ids:
        invalidation_reasons.append(f"Unknown document ID(s) not in input packet: {', '.join(unknown_ids)}.")
    if req.submitted_decision not in (
        DecisionType.ELIGIBLE,
        DecisionType.INELIGIBLE,
        DecisionType.INSUFFICIENT_INFO,
    ):
        invalidation_reasons.append(f"Invalid decision value: {req.submitted_decision}")

    if invalidation_reasons:
        return ScoreResult(
            total_score=0.0,
            decision_score=0.0,
            evidence_score=0.0,
            matching_ids=[],
            is_valid=False,
            invalidation_reasons=invalidation_reasons,
        )

    decision_score = 40.0 if req.submitted_decision == req.expected_decision else 0.0
    submitted_set = set(submitted)
    expected_set = set(expected)
    matching = sorted(submitted_set & expected_set)

    denom = len(submitted) + len(expected)
    evidence_score = (120.0 * len(matching) / denom) if denom > 0 else 0.0
    total_score = round(decision_score + evidence_score, 2)

    return ScoreResult(
        total_score=total_score,
        decision_score=round(decision_score, 2),
        evidence_score=round(evidence_score, 2),
        matching_ids=matching,
        is_valid=True,
        invalidation_reasons=[],
    )
