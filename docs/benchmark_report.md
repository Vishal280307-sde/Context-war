# Context War — Step 4 Benchmark & Reliability Report

- **Generated (UTC)**: `2026-12-20T06:35:52.795054+00:00`
- **Dataset Version**: `1.0.0`
- **Dataset SHA-256**: `6b763da21fd2f48e38afa92437064b0e597f1f2e2e97c9c57d8987135448aeea`
- **Total Cases**: `200`

## Split Summary

| Split | Cases | Accuracy | Macro F1 | False Eligible | False Ineligible | Proof Validity | Proof Optimality | Mean ms | P95 ms |
|---|---|---|---|---|---|---|---|---|---|
| `development` | 100 | 87.00% | 0.8858 | 0 (0.00%) | 0 (0.00%) | 100.00% | 94.00% | 1.50 | 1.93 |
| `validation` | 40 | 85.00% | 0.8643 | 0 (0.00%) | 0 (0.00%) | 100.00% | 92.50% | 1.09 | 1.54 |
| `held_out` | 60 | 86.67% | 0.8785 | 0 (0.00%) | 0 (0.00%) | 100.00% | 93.33% | 1.06 | 1.39 |

## Adversarial Red-Team Results

- **Defended**: `7 / 8` (87.50%)

## Repeatability & Performance

- **Verdict Consistency**: `100.00%`
- **Proof Consistency**: `100.00%`
- **Median Latency**: `1.19 ms`
- **P95 Latency**: `1.35 ms`
