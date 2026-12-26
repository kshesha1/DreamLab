"""Pure cooperative-game measurements over exact payoff maps."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import comb, sqrt

from ..errors import DreamLabError

Coalition = frozenset[str]
Game = Mapping[Coalition, Fraction]
EMPTY: Coalition = frozenset()


def powerset(players: Sequence[str]) -> list[Coalition]:
    return [frozenset(c) for k in range(len(players) + 1) for c in combinations(players, k)]


def require(v: Game, operands: Iterable[Coalition]) -> None:
    missing = [sorted(s) for s in dict.fromkeys(operands) if s not in v]
    if missing:
        raise DreamLabError("MISSING_OPERAND", f"{len(missing)} required coalition(s) were not measured",
                            stage="analyze", details=missing, remedy="Measure these sets in a new plan.")


def _disjoint(players: Sequence[str], background: Coalition) -> None:
    if len(set(players)) != len(players) or background & set(players):
        raise ValueError("players must be distinct and disjoint from the background")


def addition(v: Game, background: Coalition, i: str) -> Fraction:
    _disjoint([i], background)
    require(v, (background, background | {i}))
    return v[background | {i}] - v[background]


def removal(v: Game, target: Coalition, i: str) -> Fraction:
    if i not in target:
        raise ValueError("the removed item must belong to the target")
    return addition(v, target - {i}, i)


def swap(v: Game, background: Coalition, i: str, j: str) -> Fraction:
    _disjoint([i, j], background)
    require(v, (background | {i}, background | {j}))
    return v[background | {i}] - v[background | {j}]


def interaction(v: Game, background: Coalition, i: str, j: str) -> Fraction:
    _disjoint([i, j], background)
    b = background
    require(v, (b, b | {i}, b | {j}, b | {i, j}))
    return v[b | {i, j}] - v[b | {i}] - v[b | {j}] + v[b]


def shapley_coefficients(players: Sequence[str], i: str, background: Coalition = EMPTY) -> dict[Coalition, Fraction]:
    """Weight on every operand of player i's exact credit, for computation and for lineage."""
    others = [p for p in players if p != i]
    out: dict[Coalition, Fraction] = {}
    for a in powerset(others):
        w = Fraction(1, len(players) * comb(len(others), len(a)))
        out[background | a | {i}] = w
        out[background | a] = -w
    return out


def sii_coefficients(players: Sequence[str], i: str, j: str,
                     background: Coalition = EMPTY) -> dict[Coalition, Fraction]:
    others = [p for p in players if p not in (i, j)]
    out: dict[Coalition, Fraction] = {}
    for a in powerset(others):
        w = Fraction(1, (len(players) - 1) * comb(len(others), len(a)))
        b = background | a
        out[b | {i, j}] = out[b] = w
        out[b | {i}] = out[b | {j}] = -w
    return out


def combine(v: Game, coefficients: Mapping[Coalition, Fraction]) -> Fraction:
    require(v, coefficients)
    return sum((w * v[s] for s, w in coefficients.items()), Fraction(0))


def shapley(v: Game, players: Sequence[str], background: Coalition = EMPTY) -> dict[str, Fraction]:
    """Exact Shapley credit in the restricted game on `players` over a fixed background."""
    _disjoint(players, background)
    require(v, (background | s for s in powerset(players)))
    return {i: combine(v, shapley_coefficients(players, i, background)) for i in players}


def sii(v: Game, players: Sequence[str], background: Coalition = EMPTY) -> dict[tuple[str, str], Fraction]:
    """Order-two Shapley interaction index for every unordered pair."""
    _disjoint(players, background)
    require(v, (background | s for s in powerset(players)))
    return {(i, j): combine(v, sii_coefficients(players, i, j, background)) for i, j in combinations(players, 2)}


@dataclass(frozen=True)
class Sampled:
    mean: Fraction
    se: float | None
    draws: int


def mean_se(values: Sequence[Fraction]) -> Sampled:
    """Conditional Monte Carlo standard error on a fixed payoff table. Null for a single draw."""
    k = len(values)
    mean = sum(values, Fraction(0)) / k
    if k < 2:
        return Sampled(mean, None, k)
    var = sum(((x - mean) ** 2 for x in values), Fraction(0)) / (k - 1)
    return Sampled(mean, sqrt(var / k), k)


def sampled_shapley(v: Game, permutations: Sequence[Sequence[str]],
                    background: Coalition = EMPTY) -> dict[str, Sampled]:
    """Average complete-path contributions. Duplicate paths keep their multiplicity."""
    if not permutations:
        raise ValueError("at least one permutation is required")
    players = sorted(permutations[0])
    prefixes = [[background | frozenset(p[:k]) for k in range(len(p) + 1)] for p in permutations]
    if any(sorted(p) != players for p in permutations):
        raise ValueError("every path must contain the same complete player set")
    require(v, (s for path in prefixes for s in path))
    credit: dict[str, list[Fraction]] = {i: [] for i in players}
    for perm, path in zip(permutations, prefixes, strict=True):
        for k, i in enumerate(perm):
            credit[i].append(v[path[k + 1]] - v[path[k]])
    return {i: mean_se(x) for i, x in credit.items()}


def sampled_sii(v: Game, pair: tuple[str, str], backgrounds: Sequence[Iterable[str]],
                fixed: Coalition = EMPTY) -> Sampled:
    return mean_se([interaction(v, fixed | frozenset(b), *pair) for b in backgrounds])
