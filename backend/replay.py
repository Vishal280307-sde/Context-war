"""Decision Replay & Versioning Engine."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .evaluator import evaluate_policy
from .observability import new_request_id
from .optimizer import optimize_evidence, validate_proof
from .pipeline import run_full_pipeline
from .resolver import resolve_authority
from .schemas import ContextWarRequest, DocumentInput, ExtractionResult, FullAnalysisResponse

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "context_war.db"

EXTRACTION_SCHEMA_VERSION = "1.1.0"
DECISION_ENGINE_VERSION = "1.1.0"
POLICY_RESOLUTION_VERSION = "1.1.0"


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS decision_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT UNIQUE NOT NULL,
            case_id TEXT NOT NULL,
            parent_request_id TEXT,
            question TEXT NOT NULL,
            documents_json TEXT NOT NULL,
            doc_hashes_json TEXT NOT NULL,
            extraction_schema_version TEXT NOT NULL,
            extraction_model TEXT NOT NULL,
            engine_version TEXT NOT NULL,
            policy_resolution_version TEXT NOT NULL,
            decision TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            analysis_json TEXT NOT NULL,
            timings_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def compute_document_hashes(documents: list[dict[str, Any]]) -> dict[str, str]:
    """Compute deterministic SHA-256 content hashes for every document."""
    hashes: dict[str, str] = {}
    for d in documents:
        payload = f"{d['id']}::{d['text']}".encode("utf-8")
        hashes[d["id"]] = hashlib.sha256(payload).hexdigest()
    return hashes


def save_decision_run(
    request_id: str,
    case_id: str,
    question: str,
    documents: list[dict[str, Any]],
    analysis_dict: dict[str, Any],
    timings_ms: Optional[dict[str, float]] = None,
    parent_request_id: Optional[str] = None,
) -> dict[str, Any]:
    """Append an immutable versioned decision record."""
    now = datetime.now(timezone.utc).isoformat()
    doc_hashes = compute_document_hashes(documents)
    ext_mode = analysis_dict.get("extraction", {}).get("extraction_mode", "deterministic_nlp")
    ext_model = (
        f"llm:{os.getenv('OPENAI_MODEL', 'gpt-4o-mini')}"
        if ext_mode == "llm"
        else "deterministic_nlp:1.1.0"
    )
    decision = analysis_dict["decision"]
    evidence = analysis_dict["evidence"]

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO decision_runs (
                request_id, case_id, parent_request_id, question, documents_json, doc_hashes_json,
                extraction_schema_version, extraction_model, engine_version, policy_resolution_version,
                decision, evidence_json, analysis_json, timings_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                case_id,
                parent_request_id,
                question,
                json.dumps(documents),
                json.dumps(doc_hashes),
                EXTRACTION_SCHEMA_VERSION,
                ext_model,
                DECISION_ENGINE_VERSION,
                POLICY_RESOLUTION_VERSION,
                decision,
                json.dumps(evidence),
                json.dumps(analysis_dict),
                json.dumps(timings_ms or {}),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "request_id": request_id,
        "case_id": case_id,
        "doc_hashes": doc_hashes,
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "extraction_model": ext_model,
        "engine_version": DECISION_ENGINE_VERSION,
        "policy_resolution_version": POLICY_RESOLUTION_VERSION,
        "decision": decision,
        "evidence": evidence,
        "created_at": now,
    }


def _row_to_run(row: sqlite3.Row, include_analysis: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "request_id": row["request_id"],
        "case_id": row["case_id"],
        "parent_request_id": row["parent_request_id"],
        "question": row["question"],
        "documents": json.loads(row["documents_json"]),
        "doc_hashes": json.loads(row["doc_hashes_json"]),
        "extraction_schema_version": row["extraction_schema_version"],
        "extraction_model": row["extraction_model"],
        "engine_version": row["engine_version"],
        "policy_resolution_version": row["policy_resolution_version"],
        "decision": row["decision"],
        "evidence": json.loads(row["evidence_json"]),
        "timings_ms": json.loads(row["timings_json"]),
        "created_at": row["created_at"],
    }
    if include_analysis:
        out["analysis"] = json.loads(row["analysis_json"])
    return out


def get_decision_run(request_id: str, include_analysis: bool = True) -> Optional[dict[str, Any]]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM decision_runs WHERE request_id = ?", (request_id,)
        ).fetchone()
        return _row_to_run(row, include_analysis=include_analysis) if row else None
    finally:
        conn.close()


def list_case_runs(case_id: str, limit: int = 25) -> list[dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM decision_runs WHERE case_id = ? ORDER BY id DESC LIMIT ?",
            (case_id, limit),
        ).fetchall()
        return [_row_to_run(r, include_analysis=False) for r in rows]
    finally:
        conn.close()


def replay_decision_run(
    request_id: str,
    save_new_run: bool = True,
    use_stored_extraction: bool = True,
) -> Optional[dict[str, Any]]:
    """Re-run a historical decision using stored extraction (exact) or fresh extraction."""
    orig = get_decision_run(request_id, include_analysis=True)
    if not orig:
        return None

    orig_model = orig["extraction_model"]
    exact_available = True
    replay_mode = "stored_extraction" if use_stored_extraction else "fresh_extraction"
    replay_note = "Exact deterministic replay executed from preserved extraction JSON."

    version_changed = (
        orig["engine_version"] != DECISION_ENGINE_VERSION
        or orig["extraction_schema_version"] != EXTRACTION_SCHEMA_VERSION
        or orig["policy_resolution_version"] != POLICY_RESOLUTION_VERSION
    )

    docs = [DocumentInput.model_validate(d) for d in orig["documents"]]
    valid_doc_ids = [d.id for d in docs]
    new_req_id = new_request_id()
    timings: dict[str, float] = {}

    if use_stored_extraction and orig.get("analysis", {}).get("extraction"):
        stored_ext = ExtractionResult.model_validate(orig["analysis"]["extraction"])
        resolution = resolve_authority(stored_ext)
        evaluation = evaluate_policy(resolution)
        optimization = optimize_evidence(evaluation, resolution, valid_doc_ids)
        validate_proof(optimization.decision, optimization.evidence, evaluation, resolution, valid_doc_ids)
        replayed_analysis = FullAnalysisResponse(
            case_id=orig["case_id"],
            question=orig["question"],
            decision=optimization.decision,
            evidence=optimization.evidence,
            evidence_reasons=optimization.evidence_reasons,
            extraction=stored_ext,
            resolution=resolution,
            evaluation=evaluation,
            optimization_note=optimization.optimization_note,
        )
    else:
        use_llm = orig_model.startswith("llm:")
        if use_llm and not os.getenv("OPENAI_API_KEY"):
            exact_available = False
            replay_note = (
                f"Original run used external model '{orig_model}', which is unavailable without OPENAI_API_KEY; "
                "replayed using deterministic_nlp fallback."
            )
            use_llm = False
        req = ContextWarRequest(case_id=orig["case_id"], question=orig["question"], documents=docs)
        replayed_analysis = run_full_pipeline(
            req, use_llm=use_llm, record_metrics=True, request_id=new_req_id, timings_out=timings
        )

    if version_changed:
        replay_note = (
            f"Version mismatch detected (original engine {orig['engine_version']} vs current {DECISION_ENGINE_VERSION}); "
            "new result distinguished from historical record."
        )

    replayed_dict = replayed_analysis.model_dump(mode="json")

    if save_new_run:
        save_decision_run(
            request_id=new_req_id,
            case_id=orig["case_id"],
            question=orig["question"],
            documents=orig["documents"],
            analysis_dict=replayed_dict,
            timings_ms=timings,
            parent_request_id=request_id,
        )

    return {
        "original_request_id": request_id,
        "replayed_request_id": new_req_id,
        "case_id": orig["case_id"],
        "replay_mode": replay_mode,
        "exact_extraction_replay_available": exact_available,
        "version_changed": version_changed,
        "replay_note": replay_note,
        "original_decision": orig["decision"],
        "replayed_decision": replayed_analysis.decision.value,
        "original_evidence": orig["evidence"],
        "replayed_evidence": replayed_analysis.evidence,
        "matches_original": (
            orig["decision"] == replayed_analysis.decision.value
            and orig["evidence"] == replayed_analysis.evidence
        ),
        "comparison": _diff_analyses(orig["analysis"], replayed_dict, orig["doc_hashes"], compute_document_hashes(orig["documents"])),
    }


def compare_runs(run_a_id: str, run_b_id: str) -> Optional[dict[str, Any]]:
    """Compare two stored decision runs across documents, facts, policies, authority, evidence, and verdict."""
    run_a = get_decision_run(run_a_id, include_analysis=True)
    run_b = get_decision_run(run_b_id, include_analysis=True)
    if not run_a or not run_b:
        return None
    diff = _diff_analyses(run_a["analysis"], run_b["analysis"], run_a["doc_hashes"], run_b["doc_hashes"])
    diff["run_a"] = run_a_id
    diff["run_b"] = run_b_id
    diff["version_diff"] = {
        "engine_version": [run_a["engine_version"], run_b["engine_version"]],
        "schema_version": [run_a["extraction_schema_version"], run_b["extraction_schema_version"]],
        "extraction_model": [run_a["extraction_model"], run_b["extraction_model"]],
    }
    return diff


def _diff_analyses(
    a: dict[str, Any],
    b: dict[str, Any],
    hashes_a: dict[str, str],
    hashes_b: dict[str, str],
) -> dict[str, Any]:
    all_doc_ids = sorted(set(hashes_a.keys()) | set(hashes_b.keys()))
    changed_docs = [
        d for d in all_doc_ids if hashes_a.get(d) != hashes_b.get(d)
    ]

    facts_a = {k: v.get("value") for k, v in a.get("resolution", {}).get("resolved_facts", {}).items()}
    facts_b = {k: v.get("value") for k, v in b.get("resolution", {}).get("resolved_facts", {}).items()}
    changed_facts = [
        {"attribute": k, "run_a": facts_a.get(k), "run_b": facts_b.get(k)}
        for k in sorted(set(facts_a.keys()) | set(facts_b.keys()))
        if facts_a.get(k) != facts_b.get(k)
    ]

    pol_a = {c["clause_id"]: c["result"] for c in a.get("evaluation", {}).get("clause_evaluations", [])}
    pol_b = {c["clause_id"]: c["result"] for c in b.get("evaluation", {}).get("clause_evaluations", [])}
    changed_policies = [
        {"clause_id": k, "run_a": pol_a.get(k), "run_b": pol_b.get(k)}
        for k in sorted(set(pol_a.keys()) | set(pol_b.keys()))
        if pol_a.get(k) != pol_b.get(k)
    ]

    auth_a = {d["doc_id"]: d["status"] for d in a.get("resolution", {}).get("document_statuses", [])}
    auth_b = {d["doc_id"]: d["status"] for d in b.get("resolution", {}).get("document_statuses", [])}
    changed_authority = [
        {"doc_id": k, "run_a": auth_a.get(k), "run_b": auth_b.get(k)}
        for k in sorted(set(auth_a.keys()) | set(auth_b.keys()))
        if auth_a.get(k) != auth_b.get(k)
    ]

    return {
        "changed_documents": changed_docs,
        "changed_extracted_facts": changed_facts,
        "changed_policy_interpretations": changed_policies,
        "changed_authority_resolutions": changed_authority,
        "evidence_changed": a.get("evidence") != b.get("evidence"),
        "evidence_a": a.get("evidence"),
        "evidence_b": b.get("evidence"),
        "verdict_changed": a.get("decision") != b.get("decision"),
        "verdict_a": a.get("decision"),
        "verdict_b": b.get("decision"),
    }
