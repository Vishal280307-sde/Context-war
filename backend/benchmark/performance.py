"""Repeatability, concurrency safety, and latency (median / P95) benchmark module."""

from __future__ import annotations

import statistics
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .dataset import BenchmarkCase
from .runner import run_single_benchmark_case


def run_repeatability_and_latency(
    cases: list[BenchmarkCase],
    repeats: int = 3,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run repeated evaluations to measure verdict consistency, proof consistency, and latency."""
    sample = cases[:12]
    all_durations: list[float] = []
    verdict_consistent = 0
    proof_consistent = 0

    for c in sample:
        runs = [run_single_benchmark_case(c, use_llm=False) for _ in range(repeats)]
        verdicts = {r.actual_decision for r in runs}
        proofs = {tuple(sorted(r.actual_proof)) for r in runs}
        if len(verdicts) == 1:
            verdict_consistent += 1
        if len(proofs) == 1:
            proof_consistent += 1
        all_durations.extend(r.duration_ms for r in runs)

    # Concurrent execution check
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        conc_results = list(pool.map(lambda c: run_single_benchmark_case(c, use_llm=False), sample))
    conc_ok = sum(1 for r in conc_results if r.proof_valid)

    all_durations.sort()
    n = len(all_durations)
    median_ms = statistics.median(all_durations) if n else 0.0
    p95_ms = all_durations[min(n - 1, int(0.95 * n))] if n else 0.0

    return {
        "cases_sampled": len(sample),
        "repeats_per_case": repeats,
        "verdict_consistency_rate": round(verdict_consistent / len(sample), 4) if sample else 0.0,
        "proof_consistency_rate": round(proof_consistent / len(sample), 4) if sample else 0.0,
        "median_latency_ms": round(median_ms, 2),
        "p95_latency_ms": round(p95_ms, 2),
        "concurrent_valid_proofs": conc_ok,
        "concurrent_total": len(conc_results),
    }
