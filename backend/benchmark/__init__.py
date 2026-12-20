"""Context War Step 4 — Automated Evaluation, Benchmarking, Adversarial Testing & Reliability."""

from .dataset import (
    DATASET_VERSION,
    BenchmarkCase,
    BenchmarkDataset,
    compute_dataset_hash,
)
from .case_generator import generate_benchmark_dataset
from .runner import run_benchmark_split, compare_gemini_vs_fallback
from .adversarial import run_adversarial_suite
from .performance import run_repeatability_and_latency
from .report import generate_markdown_report, save_benchmark_reports

__all__ = [
    "DATASET_VERSION",
    "BenchmarkCase",
    "BenchmarkDataset",
    "compute_dataset_hash",
    "generate_benchmark_dataset",
    "run_benchmark_split",
    "compare_gemini_vs_fallback",
    "run_adversarial_suite",
    "run_repeatability_and_latency",
    "generate_markdown_report",
    "save_benchmark_reports",
]
