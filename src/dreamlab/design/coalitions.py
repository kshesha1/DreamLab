"""Exact feasible families, diagnostic closures and sampled backgrounds."""

from __future__ import annotations

import random
from collections.abc import Iterable, Iterator, Mapping, Sequence
from itertools import combinations
from math import comb
from typing import Any

from ..errors import DreamLabError
from ..schema.records import Budget

Set = tuple[str, ...]


def too_large(required: Any, allowed: int) -> DreamLabError:
    return DreamLabError(
        "PLAN_TOO_LARGE", "the design needs more observations than its limit", stage="plan",
        details={"required_sets": required, "allowed_sets": allowed},
        remedy='Use mode "targets" with fewer players, mode "sampled", or raise limits.max_cells.')


def subsets(items: Sequence[str]) -> Iterator[Set]:
    """All subsets by size, then canonical order."""
    for k in range(len(items) + 1):
        yield from combinations(items, k)


def set_order(ids: Sequence[str]) -> Any:
    pos = {m: i for i, m in enumerate(ids)}
    return lambda s: (len(s), tuple(pos[m] for m in s))


def is_feasible(s: Iterable[str], costs: Mapping[str, int], budget: Budget) -> bool:
    total = sum(costs[m] for m in s)
    return total == budget.limit if budget.mode == "exact" else total <= budget.limit


def feasible_sets(ids: Sequence[str], costs: Mapping[str, int], budget: Budget, cap: int) -> list[Set]:
    """Every feasible decision, pruned by reachable remaining cost. Stops before exceeding cap."""
    n = len(ids)
    if budget.unit == "items":
        count = comb(n, budget.limit) if budget.mode == "exact" else \
            sum(comb(n, j) for j in range(min(n, budget.limit) + 1))
        if count > cap:
            raise too_large(count, cap)
    reach: list[set[int]] = [set() for _ in range(n + 1)]
    reach[n] = {0}
    if budget.mode == "exact":
        for i in range(n - 1, -1, -1):
            c = costs[ids[i]]
            reach[i] = reach[i + 1] | {r + c for r in reach[i + 1] if r + c <= budget.limit}
    out: list[Set] = []

    def walk(i: int, left: int, acc: Set) -> None:
        if budget.mode == "exact" and left not in reach[i]:
            return
        if i == n:
            out.append(acc)
            if len(out) > cap:
                raise too_large(f"more than {cap}", cap)
            return
        c = costs[ids[i]]
        if c <= left:
            walk(i + 1, left - c, (*acc, ids[i]))
        walk(i + 1, left, acc)

    walk(0, budget.limit, ())
    if not out:
        raise DreamLabError("INFEASIBLE_BUDGET", "no feasible decision set exists", stage="plan")
    return sorted(out, key=set_order(ids))


def closure(targets: Iterable[Set], ids: Sequence[str], cap: int, background: Set = ()) -> list[Set]:
    """Union of power sets of every target, each joined with a fixed background."""
    key = set_order(ids)
    pos = {m: i for i, m in enumerate(ids)}
    seen: set[Set] = set()
    for t in targets:
        if len(t) > 62 or 2 ** len(t) > max(cap, 1) * 4 and len(t) > 20:
            raise too_large(f"2^{len(t)}", cap)
        for s in subsets(t):
            seen.add(tuple(sorted((*s, *background), key=pos.__getitem__)))
            if len(seen) > cap:
                raise too_large(f"more than {cap}", cap)
    return sorted(seen, key=key)


def draw_permutations(target: Set, count: int, seed: int) -> list[Set]:
    rng = random.Random(seed)
    return [tuple(rng.sample(target, len(target))) for _ in range(count)]


def draw_pair_backgrounds(target: Set, pair: tuple[str, str], count: int, seed: int) -> list[Set]:
    """Size uniform on 0..t-2, then a uniform subset of that size: the SII weighting."""
    others = [m for m in target if m not in pair]
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        chosen = set(rng.sample(others, rng.randrange(len(others) + 1)))
        out.append(tuple(m for m in others if m in chosen))
    return out
