"""Validate finiteness and compute cardinalities."""

from __future__ import annotations


def validate_finite(routes: list[dict], max_files: int = 100_000) -> int:
    """Validate all routes have finite params. Return total combination count."""
    total = 0
    for route in routes:
        card = 1
        for p in route["params"]:
            card *= len(p["values"])
        route["cardinality"] = card
        total += card

    if total > max_files:
        breakdown = "\n".join(
            f"  {r['path']}: {r['cardinality']} combinations" for r in routes
        )
        raise ValueError(
            f"Total files ({total}) exceeds max ({max_files}).\n{breakdown}"
        )
    return total
