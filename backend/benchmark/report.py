"""Reproducible JSON and Markdown benchmark report generator."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def generate_markdown_report(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Context War — Step 4 Benchmark & Reliability Report",
        "",
        f"- **Generated (UTC)**: `{payload['generated_at']}`",
        f"- **Dataset Version**: `{payload['dataset_version']}`",
        f"- **Dataset SHA-256**: `{payload['dataset_hash']}`",
        f"- **Total Cases**: `{payload['total_cases']}`",
        "",
        "## Split Summary",
        "",
        "| Split | Cases | Accuracy | Macro F1 | False Eligible | False Ineligible | Proof Validity | Proof Optimality | Mean ms | P95 ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for split_name in ("development", "validation", "held_out"):
        s = payload["splits"][split_name]
        lines.append(
            f"| `{split_name}` | {s['total_cases']} | {s['overall_accuracy']*100:.2f}% | {s['macro_f1']:.4f} | "
            f"{s['false_eligible_count']} ({s['false_eligible_rate']*100:.2f}%) | "
            f"{s['false_ineligible_count']} ({s['false_ineligible_rate']*100:.2f}%) | "
            f"{s['proof_validity_rate']*100:.2f}% | {s['proof_optimality_rate']*100:.2f}% | "
            f"{s['mean_latency_ms']:.2f} | {s['p95_latency_ms']:.2f} |"
        )

    adv = payload["adversarial"]
    lines.extend([
        "",
        "## Adversarial Red-Team Results",
        "",
        f"- **Defended**: `{adv['defended_count']} / {adv['total_attacks']}` ({adv['defense_rate']*100:.2f}%)",
        "",
        "## Repeatability & Performance",
        "",
        f"- **Verdict Consistency**: `{payload['repeatability']['verdict_consistency_rate']*100:.2f}%`",
        f"- **Proof Consistency**: `{payload['repeatability']['proof_consistency_rate']*100:.2f}%`",
        f"- **Median Latency**: `{payload['repeatability']['median_latency_ms']:.2f} ms`",
        f"- **P95 Latency**: `{payload['repeatability']['p95_latency_ms']:.2f} ms`",
    ])
    return "\n".join(lines) + "\n"


def save_benchmark_reports(
    payload: dict[str, Any],
    out_dir: Path | None = None,
) -> tuple[Path, Path]:
    target = out_dir or (Path(__file__).resolve().parent.parent.parent / "docs")
    target.mkdir(parents=True, exist_ok=True)
    payload.setdefault("generated_at", datetime.now(timezone.utc).isoformat())
    json_path = target / "benchmark_report.json"
    md_path = target / "benchmark_report.md"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(generate_markdown_report(payload), encoding="utf-8")
    return json_path, md_path
