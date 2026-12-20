"""Benchmark dataset schemas, versioning, SHA-256 integrity hashing, and split enforcement."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..schemas import DecisionType, DocumentInput

DATASET_VERSION = "1.0.0"

BenchmarkSplit = Literal["development", "validation", "held_out"]

FailureCategory = Literal[
    "DOCUMENT_EXTRACTION_FAILURE",
    "OCR_FAILURE",
    "ENTITY_RESOLUTION_FAILURE",
    "POLICY_AUTHORITY_FAILURE",
    "POLICY_CONFLICT_FAILURE",
    "EVALUATION_FAILURE",
    "UNKNOWN_HANDLING_FAILURE",
    "OPTIMIZATION_FAILURE",
    "PROOF_VALIDATION_FAILURE",
    "LLM_SCHEMA_FAILURE",
    "LLM_UNSUPPORTED_FACT",
    "API_PROVIDER_FAILURE",
    "PERFORMANCE_FAILURE",
    "NONE",
]


class BenchmarkCase(BaseModel):
    case_id: str
    split: BenchmarkSplit
    scenario_type: str
    seed: int = 42
    question: str
    documents: list[DocumentInput]
    expected_decision: DecisionType
    # One or more equally minimal valid ground-truth proof sets (independent of optimizer)
    expected_minimum_proofs: list[list[str]] = Field(default_factory=list)
    required_conditions: list[str] = Field(default_factory=list)
    expected_conflicts: list[str] = Field(default_factory=list)
    explanation: str = ""
    attack_category: Optional[str] = None
    expected_failure_category: Optional[FailureCategory] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class BenchmarkDataset(BaseModel):
    version: str = DATASET_VERSION
    seed: int = 42
    cases: list[BenchmarkCase]

    def split_cases(self, split: BenchmarkSplit) -> list[BenchmarkCase]:
        return [c for c in self.cases if c.split == split]

    def dataset_hash(self) -> str:
        return compute_dataset_hash(self.cases)


def compute_dataset_hash(cases: list[BenchmarkCase]) -> str:
    """Compute stable SHA-256 hash over sorted benchmark cases to detect tampering."""
    canonical = [c.model_dump(mode="json") for c in sorted(cases, key=lambda x: x.case_id)]
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
