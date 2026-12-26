"""Replication, held-out selection and aggregation over independent histories."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import sqrt
from typing import Any

from ..errors import DreamLabError
from .games import Coalition
from .optimize import argmax

Cube = Mapping[tuple[Coalition, str, int], Fraction]


def _score(cube: Cube, s: Coalition, law: Mapping[str, Fraction], repeats: Sequence[int]) -> Fraction:
    return sum((w * sum((cube[s, q, r] for r in repeats), Fraction(0)) / len(repeats)
                for q, w in law.items() if w), Fraction(0))


def cross_fit(cube: Cube, family: Sequence[Coalition], laws: Mapping[str, Mapping[str, Fraction]],
              mix: Mapping[str, Fraction], repeats: int) -> dict[str, Any]:
    """Choose on one parity fold, score on the other. Held-out gaps may be negative and are not clipped."""
    if repeats < 2:
        raise DreamLabError("INCOMPLETE_GRID", "held-out selection needs at least two independent repeats",
                            stage="analyze")
    folds = [[r for r in range(repeats) if r % 2 == k] for k in (0, 1)]
    out: dict[str, Any] = {"fold_sizes": [len(f) for f in folds], "laws": {}, "folds": []}
    sums = {z: {"fixed": Fraction(0), "per_task": Fraction(0), "adapted": Fraction(0)} for z in laws}
    common_total = Fraction(0)
    for k in (0, 1):
        train, held = folds[k], folds[1 - k]
        weight = Fraction(len(held), repeats)
        picks: dict[str, Coalition] = {}
        for z, law in laws.items():
            picks[z] = argmax({s: _score(cube, s, law, train) for s in family})[1][0]
            per_task = Fraction(0)
            for q, w in law.items():
                if w:
                    one = {q: Fraction(1)}
                    chosen = argmax({s: _score(cube, s, one, train) for s in family})[1][0]
                    per_task += w * _score(cube, chosen, one, held)
            sums[z]["fixed"] += weight * _score(cube, picks[z], law, held)
            sums[z]["per_task"] += weight * per_task
        shared = argmax({s: sum((mix[z] * _score(cube, s, laws[z], train) for z in mix), Fraction(0))
                         for s in family})[1][0]
        common_total += weight * sum((mix[z] * _score(cube, shared, laws[z], held) for z in mix), Fraction(0))
        out["folds"].append({"train": train, "held_out": held, "fixed": {z: sorted(s) for z, s in picks.items()},
                             "common": sorted(shared)})
    for z in laws:
        out["laws"][z] = {"fixed": sums[z]["fixed"], "per_task": sums[z]["per_task"],
                          "gap": sums[z]["per_task"] - sums[z]["fixed"]}
    out["adapted"] = sum((mix[z] * sums[z]["fixed"] for z in mix), Fraction(0))
    out["common"] = common_total
    out["adaptation_gain"] = out["adapted"] - common_total
    return out


def quantile(values: Sequence[float], p: float) -> float:
    """Linear interpolation between order statistics at (n-1)p, the common type-7 rule."""
    xs = sorted(values)
    at = (len(xs) - 1) * p
    low = int(at)
    high = min(low + 1, len(xs) - 1)
    return xs[low] + (xs[high] - xs[low]) * (at - low)


@dataclass(frozen=True)
class GroupSummary:
    groups: dict[str, Fraction]
    mean: Fraction
    sd: float | None
    se: float | None
    interval: tuple[float, float] | None
    notes: tuple[str, ...]


def group_summary(differences: Sequence[tuple[str, Fraction]], *, seed: int, resamples: int = 2000) -> GroupSummary:
    """Average siblings within a parent group, then weight independent groups equally."""
    if not differences:
        raise DreamLabError("INCOMPLETE_GRID", "no matched histories to aggregate", stage="analyze")
    raw: dict[str, list[Fraction]] = {}
    for group, d in differences:
        raw.setdefault(group, []).append(d)
    groups = {g: sum(x, Fraction(0)) / len(x) for g, x in sorted(raw.items())}
    values = list(groups.values())
    n = len(values)
    mean = sum(values, Fraction(0)) / n
    if n < 2:
        return GroupSummary(groups, mean, None, None, None,
                            ("One independent history gives no population interval.",))
    sd = sqrt(sum(((x - mean) ** 2 for x in values), Fraction(0)) / (n - 1))
    rng = random.Random(seed)
    floats = [float(x) for x in values]
    means = [sum(floats[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples)]
    notes = ("Fewer than 10 independent groups: exploratory evidence only.",) if n < 10 else ()
    return GroupSummary(groups, mean, sd, sd / sqrt(n), (quantile(means, 0.025), quantile(means, 0.975)), notes)
