"""Pytest suite for Context War Step 4 benchmark integrity, oracle, metrics, adversarial & repeatability."""

from __future__ import annotations

from pathlib import Path

from backend.benchmark import (
    compute_dataset_hash,
    generate_benchmark_dataset,
    run_adversarial_suite,
    run_benchmark_split,
    run_repeatability_and_latency,
)
from backend.benchmark.ground_truth import exhaustive_minimum_proof_oracle
from backend.benchmark.report import generate_markdown_report


def test_dataset_integrity_size_splits_and_hash_reproducibility():
    ds1 = generate_benchmark_dataset(dev_count=100, val_count=40, held_out_count=60, seed=42)
    ds2 = generate_benchmark_dataset(dev_count=100, val_count=40, held_out_count=60, seed=42)

    assert len(ds1.cases) == 200
    assert len(ds1.split_cases("development")) == 100
    assert len(ds1.split_cases("validation")) == 40
    assert len(ds1.split_cases("held_out")) == 60

    ids = [c.case_id for c in ds1.cases]
    assert len(set(ids)) == 200
    assert ds1.dataset_hash() == ds2.dataset_hash()

    # Mutating a single case changes the SHA-256 integrity hash
    tampered = ds1.model_copy(deep=True)
    tampered.cases[0].question += " (tampered)"
    assert compute_dataset_hash(tampered.cases) != ds1.dataset_hash()


def test_independent_exhaustive_minimum_proof_oracle():
    # Policy D1, D2 proves both facts, D3 proves only CGPA, D4 proves only backlogs
    doc_ids = ["D1", "D2", "D3", "D4"]

    def is_valid(s: frozenset[str]) -> bool:
        has_policy = "D1" in s
        has_cgpa = "D2" in s or "D3" in s
        has_backlog = "D2" in s or "D4" in s
        return has_policy and has_cgpa and has_backlog

    oracle_proofs = exhaustive_minimum_proof_oracle(doc_ids, is_valid, max_size=5)
    assert oracle_proofs == [frozenset({"D1", "D2"})]


def test_benchmark_metrics_and_confusion_matrix_consistency():
    ds = generate_benchmark_dataset(dev_count=100, val_count=40, held_out_count=60, seed=42)
    summary, results = run_benchmark_split(ds.split_cases("development"), "development", use_llm=False)

    assert summary.total_cases == 100
    assert summary.completed_cases == 100
    cm_sum = sum(v for row in summary.confusion_matrix.values() for v in row.values())
    assert cm_sum == 100
    assert 0.0 <= summary.overall_accuracy <= 1.0
    assert 0.0 <= summary.macro_f1 <= 1.0
    assert summary.proof_validity_rate == 1.0
    assert len(results) == 100


def test_adversarial_suite_executes_and_reports_honest_results():
    adv = run_adversarial_suite()
    assert adv["total_attacks"] == 8
    assert 0 <= adv["defended_count"] <= 8
    assert len(adv["results"]) == 8


def test_repeatability_and_latency_metrics():
    ds = generate_benchmark_dataset(dev_count=100, val_count=40, held_out_count=60, seed=42)
    rep = run_repeatability_and_latency(ds.split_cases("development"), repeats=3, max_workers=4)

    assert rep["cases_sampled"] == 12
    assert rep["verdict_consistency_rate"] == 1.0
    assert rep["proof_consistency_rate"] == 1.0
    assert rep["concurrent_valid_proofs"] == rep["concurrent_total"]
    assert rep["median_latency_ms"] > 0
    assert rep["p95_latency_ms"] >= rep["median_latency_ms"]


def test_saved_benchmark_reports_exist_and_render_markdown():
    docs_dir = Path(__file__).resolve().parent.parent.parent / "docs"
    assert (docs_dir / "benchmark_report.json").is_file()
    assert (docs_dir / "benchmark_report.md").is_file()
    import json

    payload = json.loads((docs_dir / "benchmark_report.json").read_text(encoding="utf-8"))
    md = generate_markdown_report(payload)
    assert "Split Summary" in md
    assert "held_out" in md
