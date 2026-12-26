"""Workload mixtures, exact optimization, reversals and the ideal-recovery envelope."""

from __future__ import annotations

from collections.abc import Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import TypeVar

from ..errors import DreamLabError
from ..recovery.ideal import coverage, distance
from .games import Coalition, Game

K = TypeVar("K", bound=Hashable)
Law = Mapping[str, Fraction]
Supports = Mapping[str, Sequence[Collection[str]]]


def mixture(games: Mapping[str, Game], law: Law) -> dict[Coalition, Fraction]:
    """J(S;p) for every set measured on all positive-mass tasks. Weights attach by task ID."""
    if sum(law.values(), Fraction(0)) != 1 or any(w < 0 for w in law.values()):
        raise DreamLabError("INVALID_LAW", "weights must be nonnegative and sum exactly to one", stage="analyze")
    active = {q: w for q, w in law.items() if w}
    absent = sorted(q for q in active if q not in games)
    if absent:
        raise DreamLabError("INCOMPLETE_GRID", "the law gives mass to unmeasured tasks", stage="analyze",
                            details=absent, remedy="Measure these tasks in a new plan.")
    first, *rest = [games[q] for q in active]
    common = [s for s in first if all(s in g for g in rest)]
    return {s: sum((w * games[q][s] for q, w in active.items()), Fraction(0)) for s in common}


def argmax(scores: Mapping[K, Fraction]) -> tuple[Fraction, list[K]]:
    """Best value and every tied maximizer, keeping the mapping's canonical order."""
    if not scores:
        raise DreamLabError("INCOMPLETE_GRID", "no complete candidate decision is available", stage="analyze")
    best = max(scores.values())
    return best, [s for s, x in scores.items() if x == best]


def restrict(v: Game, family: Sequence[Coalition]) -> dict[Coalition, Fraction]:
    missing = [sorted(s) for s in family if s not in v]
    if missing:
        raise DreamLabError("INCOMPLETE_GRID", f"{len(missing)} decision(s) lack complete measurements",
                            stage="analyze", details=missing, remedy="Resume the run or measure the missing cells.")
    return {s: v[s] for s in family}


def hindsight(games: Mapping[str, Game], law: Law, family: Sequence[Coalition]) -> Fraction:
    """W: the evaluator benchmark that sees the task before choosing."""
    return sum((w * max(restrict(games[q], family).values()) for q, w in law.items() if w), Fraction(0))


def adaptation(rows: Mapping[str, Mapping[Coalition, Fraction]], mix: Mapping[str, Fraction]) \
        -> tuple[Fraction, Fraction, list[Coalition]]:
    """Return adapted value, best common value and the common winners. Gain is their difference."""
    adapted = sum((mix[z] * max(rows[z].values()) for z in mix), Fraction(0))
    first = next(iter(rows.values()))
    common, winners = argmax({s: sum((mix[z] * rows[z][s] for z in mix), Fraction(0)) for s in first})
    return adapted, common, winners


def sign(x: Fraction, tolerance: Fraction = Fraction(0)) -> int:
    return 0 if abs(x) <= tolerance else 1 if x > 0 else -1


def reversal(a: Fraction, b: Fraction, epsilon: Fraction = Fraction(0)) -> str:
    x, y = sign(a, epsilon), sign(b, epsilon)
    return "tie" if not x or not y else "flip" if x != y else "same"


def task_variation(deltas: Mapping[str, Fraction], law: Law) -> dict[str, Fraction]:
    """Spread across possible tasks. This is not the sampling variance of an estimate."""
    mean = sum((law[q] * d for q, d in deltas.items()), Fraction(0))
    return {"mean": mean, "variance": sum((law[q] * (d - mean) ** 2 for q, d in deltas.items()), Fraction(0)),
            "positive": sum((law[q] for q, d in deltas.items() if d > 0), Fraction(0)),
            "zero": sum((law[q] for q, d in deltas.items() if d == 0), Fraction(0)),
            "negative": sum((law[q] for q, d in deltas.items() if d < 0), Fraction(0))}


def rescue_harm(baseline: Mapping[str, Fraction], treatment: Mapping[str, Fraction], law: Law) -> dict[str, Fraction]:
    """Weighted paired categories for binary scores."""
    out = {"rescue": Fraction(0), "harm": Fraction(0), "both_correct": Fraction(0), "both_wrong": Fraction(0)}
    for q, w in law.items():
        if not w:
            continue
        y0, y1 = baseline[q], treatment[q]
        if {y0, y1} - {Fraction(0), Fraction(1)}:
            raise ValueError("rescue and harm need binary scores")
        out["rescue" if y1 > y0 else "harm" if y1 < y0 else "both_correct" if y0 else "both_wrong"] += w
    return out


def net_score(score: Fraction, *, cost: Fraction, seconds: Fraction, cost_rate: Fraction, second_rate: Fraction,
              preparation_cost: Fraction, reuse_count: int) -> Fraction:
    """Optional analysis-only net score. Every rate and the preparation reuse count must be explicit."""
    if reuse_count < 1:
        raise ValueError("reuse_count must be positive")
    return score - cost_rate * (cost + preparation_cost / reuse_count) - second_rate * seconds


# ------------------------------------------------------------ ideal_one envelope

@dataclass(frozen=True)
class Segment:
    """Winners on an open interval, or at an isolated point when low == high."""

    low: Fraction
    high: Fraction
    winners: tuple[Coalition, ...]
    value_low: Fraction
    value_high: Fraction


def affine(s: Collection[str], supports: Supports, law: Law) -> tuple[Fraction, Fraction]:
    """a + rho*b: mass already covered, and mass missing exactly one item."""
    a = b = Fraction(0)
    for q, w in law.items():
        if w:
            d = distance(s, supports[q])
            a += w if d == 0 else 0
            b += w if d == 1 else 0
    return a, b


def envelope(family: Iterable[Coalition], supports: Supports, law: Law,
             max_lines: int = 250) -> list[Segment] | None:
    """Exact upper envelope on [0,1], or None when there are too many distinct lines for this algorithm."""
    lines: dict[tuple[Fraction, Fraction], list[Coalition]] = {}
    for s in family:
        lines.setdefault(affine(s, supports, law), []).append(s)
    if len(lines) > max_lines:
        return None
    order = {s: i for i, s in enumerate(x for members in lines.values() for x in members)}

    def best(rho: Fraction) -> tuple[Fraction, frozenset[tuple[Fraction, Fraction]]]:
        value = max(a + b * rho for a, b in lines)
        return value, frozenset(k for k in lines if k[0] + k[1] * rho == value)

    cuts = {Fraction(0), Fraction(1)}
    keys = list(lines)
    for i, (a, b) in enumerate(keys):
        for a2, b2 in keys[:i]:
            if b != b2 and 0 <= (x := (a2 - a) / (b - b2)) <= 1:
                cuts.add(x)
    points = sorted(cuts)

    def members(ks: frozenset[tuple[Fraction, Fraction]]) -> tuple[Coalition, ...]:
        return tuple(sorted((s for k in ks for s in lines[k]), key=order.__getitem__))

    # Alternate point, open interval, point ... then merge neighbors with identical winners.
    pieces: list[tuple[Fraction, Fraction, frozenset[tuple[Fraction, Fraction]]]] = []
    for i, x in enumerate(points):
        pieces.append((x, x, best(x)[1]))
        if i + 1 < len(points):
            pieces.append((x, points[i + 1], best((x + points[i + 1]) / 2)[1]))
    merged = [pieces[0]]
    for low, high, win in pieces[1:]:
        if win == merged[-1][2]:
            merged[-1] = (merged[-1][0], high, win)
        else:
            merged.append((low, high, win))
    return [Segment(lo, hi, members(w), best(lo)[0], best(hi)[0]) for lo, hi, w in merged]


def coverage_game(s: Collection[str], supports: Supports, law: Law, rho: Fraction) -> Fraction:
    return sum((w * coverage(s, supports[q], rho) for q, w in law.items() if w), Fraction(0))
