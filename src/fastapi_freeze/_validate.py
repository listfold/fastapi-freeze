"""Validate finiteness and compute cardinalities."""

from __future__ import annotations

import math


def _cardinality(route: dict) -> int:
    if "urls" in route:
        return len(route["urls"])
    return math.prod(_size(p["values"]) for p in route["params"])


def _size(values) -> int:
    # len() of a range overflows past sys.maxsize; count it arithmetically.
    if isinstance(values, range):
        return max(0, -((values.start - values.stop) // values.step))
    return len(values)


def validate_finite(routes: list[dict], max_files: int = 100_000) -> int:
    """Return the total number of fragment files; raise if over max_files."""
    counts = {r["path"]: _cardinality(r) for r in routes}
    total = sum(counts.values())
    if total > max_files:
        breakdown = "\n".join(f"  {p}: {n} combinations" for p, n in counts.items())
        raise ValueError(
            f"Total files ({total}) exceeds max ({max_files}).\n{breakdown}"
        )
    return total
