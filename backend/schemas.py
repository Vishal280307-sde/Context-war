"""Pydantic schemas for Context War API, Layer 1 extraction, and analysis traces."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional, Union
from pydantic import BaseModel, Field, field_validator


class DecisionType(str, Enum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    INSUFFICIENT_INFO = "insufficient_info"


class AuthorityType(str, Enum):
    OFFICIAL_CORRECTION = "OFFICIAL_CORRECTION"
    POLICY_ADDENDUM = "POLICY_ADDENDUM"
    FINAL_POLICY = "FINAL_POLICY"
    OFFICIAL_RECORD = "OFFICIAL_RECORD"
    DRAFT_POLICY = "DRAFT_POLICY"
    UNOFFICIAL_NOISE = "UNOFFICIAL_NOISE"
    UNKNOWN = "UNKNOWN"


class OverrideMode(str, Enum):
    SELF_CONTAINED = "SELF_CONTAINED"
    DELTA_DEPENDENT = "DELTA_DEPENDENT"


class ThreeValuedLogic(str, Enum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


class DocumentInput(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    text: str = Field(..., min_length=1, max_length=10000)

    @field_validator("id")
    @classmethod
    def strip_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Document ID cannot be empty or whitespace")
        return cleaned


class ContextWarRequest(BaseModel):
    case_id: str = Field(..., min_length=1, max_length=128)
    question: str = Field(..., min_length=1, max_length=2000)
    documents: list[DocumentInput] = Field(..., min_length=1, max_length=30)

    @field_validator("documents")
    @classmethod
    def unique_doc_ids(cls, docs: list[DocumentInput]) -> list[DocumentInput]:
        seen: set[str] = set()
        for doc in docs:
            if doc.id in seen:
                raise ValueError(f"Duplicate document ID in request: {doc.id}")
            seen.add(doc.id)
        return docs


class ContextWarResponse(BaseModel):
    decision: DecisionType
    evidence: list[str] = Field(..., min_length=1, max_length=5)


class TargetEntity(BaseModel):
    student_name: Optional[str] = None
    roll_number: Optional[str] = None
    company: Optional[str] = None
    placement_drive: Optional[str] = None
    academic_session: Optional[str] = None


class TemporalInfo(BaseModel):
    timestamp: Optional[str] = None
    timestamp_epoch: Optional[float] = None
    target_doc_id: Optional[str] = None
    referenced_attribute: Optional[str] = None
    override_mode: Optional[OverrideMode] = None


class AtomicCondition(BaseModel):
    kind: Literal["atom"] = "atom"
    clause_id: str
    attribute: str
    operator: Literal[">=", ">", "<=", "<", "==", "!=", "IN"]
    value: Any
    description: Optional[str] = None
    source_doc_id: str = ""


class CompositeCondition(BaseModel):
    kind: Literal["AND", "OR", "UNLESS"]
    clause_id: str
    children: list["ConditionNode"] = Field(default_factory=list)
    unless_condition: Optional["ConditionNode"] = None
    description: Optional[str] = None
    source_doc_id: str = ""


ConditionNode = Union[AtomicCondition, CompositeCondition]
CompositeCondition.model_rebuild()


class StudentFact(BaseModel):
    attribute: str
    value: Any
    student_name: Optional[str] = None
    roll_number: Optional[str] = None
    source_doc_id: str
    timestamp: Optional[str] = None
    timestamp_epoch: Optional[float] = None
    is_pending: bool = False
    is_delta: bool = False
    delta_op: Optional[Literal["ADD", "SUB", "SET"]] = None
    delta_amount: Optional[float] = None
    target_doc_id: Optional[str] = None
    override_mode: Optional[OverrideMode] = None


class ExtractedDocument(BaseModel):
    doc_id: str
    raw_text: str
    authority: AuthorityType
    entity: TargetEntity = Field(default_factory=TargetEntity)
    temporal: TemporalInfo = Field(default_factory=TemporalInfo)
    policy_conditions: list[ConditionNode] = Field(default_factory=list)
    student_facts: list[StudentFact] = Field(default_factory=list)
    is_addendum_replace: bool = False
    addendum_target_attributes: list[str] = Field(default_factory=list)
    injection_detected: bool = False
    claimed_issuer: Optional[str] = None
    issuer_department: Optional[str] = None
    document_date: Optional[str] = None
    effective_date: Optional[str] = None
    approval_status: Optional[str] = None
    referenced_doc_ids: list[str] = Field(default_factory=list)
    is_revoked_or_expired: bool = False
    summary: str = ""


class ExtractionResult(BaseModel):
    case_id: str
    question: str
    target_entity: TargetEntity
    documents: list[ExtractedDocument]
    extraction_mode: Literal["llm", "llm_gemini", "llm_openai", "deterministic_nlp"] = "deterministic_nlp"


class ResolvedFact(BaseModel):
    attribute: str
    value: Any = None
    status: Literal["ESTABLISHED", "CONFLICT", "UNKNOWN"] = "UNKNOWN"
    proof_doc_ids: list[str] = Field(default_factory=list)
    superseded_doc_ids: list[str] = Field(default_factory=list)
    conflict_doc_ids: list[str] = Field(default_factory=list)
    conflict_values: list[Any] = Field(default_factory=list)
    previous_value: Optional[Any] = None
    corrected_value: Optional[Any] = None
    correction_chain: list[str] = Field(default_factory=list)
    is_pending_explicit: bool = False
    pending_doc_ids: list[str] = Field(default_factory=list)


class ActivePolicyClause(BaseModel):
    clause_id: str
    condition: ConditionNode
    source_doc_id: str
    superseded_doc_ids: list[str] = Field(default_factory=list)
    modified_by_addendum: Optional[str] = None
    mandatory: bool = True


class DocumentResolutionStatus(BaseModel):
    doc_id: str
    authority: AuthorityType
    status: Literal[
        "ACTIVE",
        "SUPERSEDED",
        "IGNORED_NOISE",
        "ENTITY_MISMATCH",
        "SCOPE_MISMATCH",
        "REVOKED_EXPIRED",
        "DRAFT_NON_BINDING",
        "CONFLICTING",
    ]
    superseded_by: Optional[str] = None
    reason: str
    extracted_claims: list[str] = Field(default_factory=list)


class PolicyRelationshipEdge(BaseModel):
    source_doc_id: str
    relation: Literal[
        "DRAFT_OF",
        "SUPERSEDES",
        "CORRECTS",
        "AMENDS",
        "SUPPORTS",
        "CONFLICTS_WITH",
        "DERIVED_FROM",
    ]
    target_doc_id: str
    attribute: Optional[str] = None


class ResolutionResult(BaseModel):
    target_entity: TargetEntity
    active_policies: list[ActivePolicyClause]
    superseded_policies: list[str] = Field(default_factory=list)
    has_binding_policy: bool = False
    draft_only_doc_ids: list[str] = Field(default_factory=list)
    resolved_facts: dict[str, ResolvedFact]
    document_statuses: list[DocumentResolutionStatus]
    unofficial_ignored: list[str] = Field(default_factory=list)
    entity_mismatched: list[str] = Field(default_factory=list)
    scope_mismatched: list[str] = Field(default_factory=list)
    revoked_or_expired: list[str] = Field(default_factory=list)
    relationship_graph: list[PolicyRelationshipEdge] = Field(default_factory=list)
    invalid_references_rejected: list[str] = Field(default_factory=list)
    cyclic_references_rejected: list[str] = Field(default_factory=list)
    trust_assessments: list[dict[str, Any]] = Field(default_factory=list)


class ClauseEvaluation(BaseModel):
    clause_id: str
    description: str
    source_doc_id: str
    result: ThreeValuedLogic
    required_attributes: list[str] = Field(default_factory=list)
    missing_attributes: list[str] = Field(default_factory=list)
    conflict_attributes: list[str] = Field(default_factory=list)
    supporting_fact_docs: list[list[str]] = Field(default_factory=list)
    disqualifying_fact_docs: list[list[str]] = Field(default_factory=list)
    pending_fact_docs: list[list[str]] = Field(default_factory=list)


class EvaluationResult(BaseModel):
    decision: DecisionType
    clause_evaluations: list[ClauseEvaluation]
    missing_attributes: list[str] = Field(default_factory=list)
    conflicting_attributes: list[str] = Field(default_factory=list)
    failed_clauses: list[str] = Field(default_factory=list)
    passed_clauses: list[str] = Field(default_factory=list)
    reason_summary: str


class FullAnalysisResponse(BaseModel):
    case_id: str
    question: str
    decision: DecisionType
    evidence: list[str]
    evidence_reasons: dict[str, str]
    extraction: ExtractionResult
    resolution: ResolutionResult
    evaluation: EvaluationResult
    optimization_note: str
    verification_status: Literal["verified", "unverified", "failed"] = "verified"
    proof_validation: dict[str, Any] = Field(default_factory=dict)
    expected_score: Optional[dict[str, Any]] = None


class ScoreRequest(BaseModel):
    submitted_decision: DecisionType
    submitted_evidence: list[str]
    expected_decision: DecisionType
    expected_evidence: list[str]
    valid_doc_ids: list[str]


class ScoreResult(BaseModel):
    total_score: float
    decision_score: float
    evidence_score: float
    matching_ids: list[str]
    is_valid: bool
    invalidation_reasons: list[str] = Field(default_factory=list)


class AssistantRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    analysis: FullAnalysisResponse
    documents: list[DocumentInput]


class AssistantResponse(BaseModel):
    answer: str
    cited_doc_ids: list[str] = Field(default_factory=list)
    mode: Literal["llm", "deterministic_grounded"] = "deterministic_grounded"
