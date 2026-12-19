"""Automated Tests for Replay, Knowledge Graph, Uncertainty, Mutation Testing, and Observability."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from backend.mutation_engine import run_mutation_suite

client = TestClient(app)


def test_replay_versioning_history_and_comparison(monkeypatch):
    r1 = client.post(
        "/api/context-war",
        json={
            "case_id": "REPLAY-001",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
                {"id": "D3", "text": "Asha has a CGPA of 7.2."},
                {"id": "D5", "text": "Asha has zero active backlogs."},
            ],
        },
    )
    assert r1.status_code == 200
    assert r1.json() == {"decision": "eligible", "evidence": ["D1", "D3", "D5"]}

    hist = client.get("/api/context-war/REPLAY-001/history")
    assert hist.status_code == 200
    runs = hist.json()["runs"]
    assert len(runs) >= 1
    orig_req_id = runs[0]["request_id"]
    assert len(runs[0]["doc_hashes"]) == 4

    rep = client.post(f"/api/context-war/runs/{orig_req_id}/replay")
    assert rep.status_code == 200
    rep_data = rep.json()
    assert rep_data["matches_original"] is True
    assert rep_data["replayed_decision"] == "eligible"
    assert rep_data["replayed_evidence"] == ["D1", "D3", "D5"]

    cmp_resp = client.get(
        f"/api/context-war/compare?run_a={orig_req_id}&run_b={rep_data['replayed_request_id']}"
    )
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert cmp_data["verdict_changed"] is False
    assert cmp_data["evidence_changed"] is False

    monkeypatch.setenv("CONTEXT_WAR_AUDIT_TOKEN", "audit-secret")
    assert client.get("/api/context-war/REPLAY-001/history").status_code == 401
    assert (
        client.get(
            "/api/context-war/REPLAY-001/history",
            headers={"X-Audit-Token": "audit-secret"},
        ).status_code
        == 200
    )


def test_evidence_knowledge_graph_nodes_edges_and_conflicts():
    client.post(
        "/api/context-war",
        json={
            "case_id": "KG-001",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
                {"id": "D3", "text": "Asha has a CGPA of 6.8."},
                {"id": "D4", "text": "Official correction to D3: Asha has a CGPA of 7.4."},
                {"id": "D5", "text": "Asha has zero active backlogs."},
            ],
        },
    )
    kg_resp = client.get("/api/context-war/KG-001/knowledge-graph")
    assert kg_resp.status_code == 200
    kg = kg_resp.json()
    node_ids = [n["id"] for n in kg["nodes"]]
    assert len(node_ids) == len(set(node_ids))
    relations = {e["relation"] for e in kg["edges"]}
    assert "DOCUMENT_SUPERSEDES" in relations
    assert "DOCUMENT_CORRECTS" in relations
    assert "FACT_ESTABLISHED_BY" in relations
    assert "EVIDENCE_USED_IN" in relations
    assert "DECISION_DERIVED_FROM" in relations


def test_uncertainty_intelligence_states():
    client.post(
        "/api/context-war",
        json={
            "case_id": "UNC-001",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                {"id": "D2", "text": "Draft policy: Nexa requires CGPA >= 8.0."},
                {"id": "D3", "text": "Asha has a CGPA of 7.2."},
                {"id": "D4", "text": "WhatsApp rumor: Asha has 2 backlogs."},
            ],
        },
    )
    unc_resp = client.get("/api/context-war/UNC-001/uncertainty")
    assert unc_resp.status_code == 200
    unc = unc_resp.json()
    assert unc["final_decision"] == "insufficient_info"
    assert unc["attributes"]["cgpa"]["status"] == "ESTABLISHED"
    assert unc["attributes"]["active_backlogs"]["status"] == "MISSING"
    assert "D2" in unc["summary"]["stale_docs"]
    assert "D4" in unc["summary"]["not_applicable_docs"]


def test_automated_mutation_testing_engine():
    report = run_mutation_suite()
    assert report["total_mutants"] >= 10
    assert report["surviving_mutants_count"] == 0
    assert report["mutation_coverage_pct"] == 100.0

    api_resp = client.post("/api/context-war/mutation-test")
    assert api_resp.status_code == 200
    assert api_resp.json()["mutation_coverage_pct"] == 100.0


def test_observability_metrics_and_health():
    client.post(
        "/api/context-war",
        json={
            "case_id": "OBS-001",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0."},
                {"id": "D2", "text": "Asha has a CGPA of 7.5."},
            ],
        },
    )
    m_resp = client.get("/api/observability/metrics")
    assert m_resp.status_code == 200
    m = m_resp.json()
    assert m["total_analyses"] >= 1
    assert m["successful_analyses"] >= 1
    assert m["avg_processing_ms"] >= 0.0
    assert set(m["layer_avg_ms"].keys()) == {
        "extraction",
        "resolution",
        "evaluation",
        "optimization",
    }

    h_resp = client.get("/api/observability/health")
    assert h_resp.status_code == 200
    assert h_resp.json()["status"] == "ok"
