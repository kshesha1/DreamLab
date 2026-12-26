"""Exact availability engine from section 9.2. Privileged: it reads support labels."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from fractions import Fraction

Supports = Iterable[Collection[str]]


def distance(initial: Collection[str], supports: Supports) -> int:
    """Fewest missing units over the declared sufficient sets."""
    held = set(initial)
    return min(len(set(t) - held) for t in supports)


def coverage(initial: Collection[str], supports: Supports, rho: Fraction | int = 0) -> Fraction:
    """Expected evidence sufficiency with at most one perfectly targeted lookup of reliability rho."""
    missing = distance(initial, supports)
    return Fraction(1) if missing == 0 else Fraction(rho) if missing == 1 else Fraction(0)


def analytic_score(kind: str, initial: Collection[str], supports: Supports, rho: Fraction | None) -> Fraction:
    if kind == "none":
        return coverage(initial, supports)
    if kind == "ideal_one":
        assert rho is not None
        return coverage(initial, supports, rho)
    if kind == "ideal_all":
        return Fraction(1)
    raise ValueError(f"{kind} is not an analytic recovery rule")
