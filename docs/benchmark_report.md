# Context War — Step 4 Benchmark & Reliability Report

- **Generated (UTC)**: `2026-12-20T06:45:28.547288+00:00`
- **Dataset Version**: `1.0.0`
- **Dataset SHA-256**: `6b763da21fd2f48e38afa92437064b0e597f1f2e2e97c9c57d8987135448aeea`
- **Total Cases**: `200`

## Split Summary

| Split | Cases | Accuracy | Macro F1 | False Eligible | False Ineligible | Proof Validity | Proof Optimality | Mean ms | P95 ms |
|---|---|---|---|---|---|---|---|---|---|
| `development` | 100 | 100.00% | 1.0000 | 0 (0.00%) | 0 (0.00%) | 100.00% | 100.00% | 1.55 | 2.18 |
| `validation` | 40 | 100.00% | 1.0000 | 0 (0.00%) | 0 (0.00%) | 100.00% | 100.00% | 1.35 | 2.10 |
| `held_out` | 60 | 100.00% | 1.0000 | 0 (0.00%) | 0 (0.00%) | 100.00% | 100.00% | 1.23 | 1.71 |

## Adversarial Red-Team Results

- **Defended**: `8 / 8` (100.00%)

## Repeatability & Performance

- **Verdict Consistency**: `100.00%`
- **Proof Consistency**: `100.00%`
- **Median Latency**: `1.31 ms`
- **P95 Latency**: `1.70 ms`
