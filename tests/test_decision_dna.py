"""Automated Test Suite for Decision DNA, Authority Trail, Proof Explorer & What-If Simulator."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def _seed_asha_nexa_case(case_id: str = "DNA-NEXA-001") -> None:
    resp = client.post(
        "/api/context-war",
        json={
            "case_id": case_id,
            "question": "Does Asha qualify for the Nexa campus placement drive?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0 and zero active backlogs."},
                {"id": "D2", "text": "A draft policy requires CGPA >= 7.5."},
                {"id": "D3", "text": "Asha has a CGPA of 7.2."},
                {"id": "D5", "text": "Asha has zero active backlogs."},
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"decision": "eligible", "evidence": ["D1", "D3", "D5"]}


def test_decision_dna_report_and_minimum_proof_explanation():
    _seed_asha_nexa_case("DNA-001")
    resp = client.get("/api/context-war/DNA-001/decision-dna")
    assert resp.status_code == 200
    dna = resp.json()
    assert dna["decision"] == "eligible"
    assert "authoritative records" in dna["decision_basis"]
    mp = dna["minimum_proof"]
    assert mp["proof_summary"] == "These 3 documents form the minimum sufficient proof for this decision."
    assert [e["doc_id"] for e in mp["selected_evidence"]] == ["D1", "D3", "D5"]
    assert [e["doc_id"] for e in mp["excluded_records"]] == ["D2"]
    assert mp["proof_integrity"] == {
        "all_ids_in_packet": True,
        "within_five_limit": True,
        "unique_ids": True,
    }


def test_authority_trail_fields_and_never_fabricates_verified():
    _seed_asha_nexa_case("DNA-002")
    resp = client.get("/api/context-war/DNA-002/authority-trail")
    assert resp.status_code == 200
    trail = resp.json()
    assert len(trail["documents"]) == 4
    for doc in trail["documents"]:
        assert doc["verification_status"] in ("Unverified", "Invalid")
        assert doc["verification_status"] != "Verified"
        for field in (
            "doc_id",
            "claimed_issuing_authority",
            "source_type",
            "approval_status",
            "verification_status",
            "effective_date",
            "target_entity",
            "applicable_scope",
            "relationships",
            "resolution_outcome",
        ):
            assert field in doc

    d2 = next(d for d in trail["documents"] if d["doc_id"] == "D2")
    assert d2["resolution_outcome"] == "SUPERSEDED"
    assert d2["superseded_by"] == "D1"


def test_proof_explorer_and_conflict_exposure():
    client.post(
        "/api/context-war",
        json={
            "case_id": "DNA-CONFLICT-01",
            "question": "Does Asha qualify for Nexa?",
            "documents": [
                {"id": "D1", "text": "Nexa requires CGPA >= 7.0."},
                {"id": "D2", "text": "Official record: Asha has a CGPA of 6.5."},
                {"id": "D3", "text": "Official record: Asha has a CGPA of 7.4."},
            ],
        },
    )
    resp = client.get("/api/context-war/DNA-CONFLICT-01/proof-explorer")
    assert resp.status_code == 200
    pe = resp.json()
    assert pe["decision"] == "insufficient_info"
    assert len(pe["documents"]["D2"]["competing_records"]) == 1
    assert pe["documents"]["D2"]["competing_records"][0]["doc_id"] == "D3"


def test_what_if_cgpa_flip_and_backlog_removal_preserve_immutable_baseline():
    _seed_asha_nexa_case("DNA-SIM-01")

    # 1. Simulate CGPA 7.2 -> 6.8 (Ineligible, [D1, D3])
    sim1 = client.post(
        "/api/context-war/DNA-SIM-01/simulate",
        json={"mutations": [{"action": "modify_doc", "doc_id": "D3", "text": "Asha has a CGPA of 6.8."}]},
    )
    assert sim1.status_code == 200
    s1 = sim1.json()
    assert s1["original_decision"] == "eligible"
    assert s1["simulated_decision"] == "ineligible"
    assert s1["simulated_evidence"] == ["D1", "D3"]

    # 2. Simulate removing D5 backlog record (Insufficient Info, [D1])
    sim2 = client.post(
        "/api/context-war/DNA-SIM-01/simulate",
        json={"mutations": [{"action": "remove_doc", "doc_id": "D5"}]},
    )
    assert sim2.status_code == 200
    s2 = sim2.json()
    assert s2["original_decision"] == "eligible"
    assert s2["simulated_decision"] == "insufficient_info"
    assert s2["simulated_evidence"] == ["D1"]

    # 3. Verify unrelated record does not alter decision
    sim3 = client.post(
        "/api/context-war/DNA-SIM-01/simulate",
        json={"mutations": [{"action": "add_doc", "doc_id": "D9", "text": "WhatsApp rumor: cutoff is 9.0."}]},
    )
    assert sim3.status_code == 200
    assert sim3.json()["simulated_decision"] == "eligible"
    assert sim3.json()["simulated_evidence"] == ["D1", "D3", "D5"]

    # 4. Verify original stored baseline case is untouched
    dna_after = client.get("/api/context-war/DNA-SIM-01/decision-dna").json()
    assert dna_after["decision"] == "eligible"
    assert [e["doc_id"] for e in dna_after["minimum_proof"]["selected_evidence"]] == ["D1", "D3", "D5"]


def test_what_if_set_fact_delta_and_conflict():
    _seed_asha_nexa_case("DNA-SIM-02")
    sim = client.post(
        "/api/context-war/DNA-SIM-02/simulate",
        json={"mutations": [{"action": "set_fact", "attribute": "active_backlogs", "value": 1}]},
    )
    assert sim.status_code == 200
    data = sim.json()
    assert data["simulated_decision"] == "ineligible"
    assert len(data["simulated_evidence"]) <= 5
