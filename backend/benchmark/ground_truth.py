"""Independent exhaustive minimum-proof oracle for manageable synthetic cases."""

from __future__ import annotations

from itertools import combinations
from typing import Callable


def exhaustive_minimum_proof_oracle(
    doc_ids: list[str],
    is_valid_proof: Callable[[frozenset[str]], bool],
    max_size: int = 5,
) -> list[frozenset[str]]:
    """Exhaustively evaluate all subsets up to max_size to find true minimum proofs.

    Completely independent of backend.optimizer._solve_exact_hitting_set.
    Returns all valid proofs of the globally smallest cardinality (empty if none <= max_size).
    """
    upper = min(max_size, len(doc_ids))
    for k in range(1, upper + 1):
        found: list[frozenset[str]] = []
        for combo in combinations(doc_ids, k):
            subset = frozenset(combo)
            if is_valid_proof(subset):
                found.append(subset)
        if found:
            return found
    return []
