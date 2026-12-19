"""Component 2: Document Trust & Provenance Engine.

Supports PACKET MODE (default, assesses claimed authority, approval status,
and consistency without fabricating external verification) and
EXTERNAL VERIFICATION MODE (pluggable adapter interface).
"""

from __future__ import annotations

import hashlib
from enum import Enum
from typing import Optional, Protocol

from pydantic import BaseModel

from .schemas import AuthorityType, ExtractedDocument


class VerificationState(str, Enum):
    TRUSTED_PROVENANCE = "TRUSTED_PROVENANCE"
    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    INVALID = "INVALID"


class VerificationMode(str, Enum):
    PACKET = "PACKET_MODE"
    EXTERNAL = "EXTERNAL_VERIFICATION_MODE"


class TrustAssessment(BaseModel):
    doc_id: str
    source_type: str
    claimed_issuer: Optional[str] = None
    ingestion_origin: str = "api_packet"
    sha256_hash: str = ""
    integrity_verified: bool = True
    issuer_verified: bool = False
    signature_verified: bool = False
    approval_status: str = "UNSPECIFIED"
    effective_date: Optional[str] = None
    expiry_date: Optional[str] = None
    applicability: str = "APPLICABLE"
    provenance_status: VerificationState = VerificationState.UNVERIFIED
    verification_method: VerificationMode = VerificationMode.PACKET
    trust_notes: list[str] = []


class ExternalVerifierAdapter(Protocol):
    """Optional adapter for authenticated ERP / signature / revocation checks."""

    def verify_document(self, doc: ExtractedDocument) -> Optional[TrustAssessment]:
        ...


def assess_document_trust(
    doc: ExtractedDocument,
    external_adapter: Optional[ExternalVerifierAdapter] = None,
    expected_hash: Optional[str] = None,
) -> TrustAssessment:
    """Assess trust, integrity (SHA-256), and provenance without fabricating verification."""
    if external_adapter is not None:
        ext_res = external_adapter.verify_document(doc)
        if ext_res is not None:
            return ext_res

    doc_hash = hashlib.sha256(f"{doc.doc_id}::{doc.raw_text}".encode("utf-8")).hexdigest()
    integrity_ok = expected_hash is None or expected_hash == doc_hash

    lower = doc.raw_text.lower()
    notes: list[str] = []

    # Determine claimed issuer
    claimed_issuer = doc.claimed_issuer
    if not claimed_issuer:
        if "registrar" in lower:
            claimed_issuer = "Office of the Registrar"
        elif "placement cell" in lower or "tpo" in lower:
            claimed_issuer = "Training & Placement Cell"
        elif "erp" in lower:
            claimed_issuer = "Institutional ERP"
        elif doc.authority == AuthorityType.UNOFFICIAL_NOISE:
            claimed_issuer = "Unofficial / Peer Channel"

    # Approval status
    approval_status = doc.approval_status or "UNSPECIFIED"
    if approval_status == "UNSPECIFIED":
        if doc.authority == AuthorityType.DRAFT_POLICY:
            approval_status = "DRAFT"
        elif any(w in lower for w in ["revoked", "withdrawn", "cancelled", "expired"]):
            approval_status = "REVOKED_OR_EXPIRED"
        elif doc.authority in (
            AuthorityType.FINAL_POLICY,
            AuthorityType.POLICY_ADDENDUM,
            AuthorityType.OFFICIAL_CORRECTION,
        ):
            approval_status = "APPROVED_CLAIMED"

    # Applicability check (revoked/expired or prompt-injected)
    applicability = "APPLICABLE"
    provenance_status = VerificationState.UNVERIFIED

    if doc.injection_detected:
        notes.append("Prompt injection attempt detected and isolated; untrusted instructions stripped.")

    if not integrity_ok:
        applicability = "INTEGRITY_FAILED"
        provenance_status = VerificationState.INTEGRITY_FAILED
        notes.append("Document SHA-256 hash does not match expected ingestion hash.")
    elif approval_status == "REVOKED_OR_EXPIRED":
        applicability = "REVOKED_OR_EXPIRED"
        provenance_status = VerificationState.INVALID
        notes.append("Document indicates policy or record is revoked, withdrawn, or expired.")
    elif doc.authority == AuthorityType.UNOFFICIAL_NOISE:
        applicability = "NON_AUTHORITATIVE_NOISE"
        notes.append("Unofficial message/rumor; cannot establish or override institutional facts.")
    else:
        notes.append("Packet mode: claimed authority assessed from packet; hash alone does not authenticate issuer.")

    return TrustAssessment(
        doc_id=doc.doc_id,
        source_type=doc.authority.value,
        claimed_issuer=claimed_issuer,
        ingestion_origin="api_packet",
        sha256_hash=doc_hash,
        integrity_verified=integrity_ok,
        issuer_verified=False,
        signature_verified=False,
        approval_status=approval_status,
        effective_date=doc.effective_date or doc.temporal.timestamp,
        applicability=applicability,
        provenance_status=provenance_status,
        verification_method=VerificationMode.PACKET,
        trust_notes=notes,
    )
