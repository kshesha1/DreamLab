"""Immutable payoff table reconstructed from a run's stored outcomes."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from math import sqrt
from typing import Any

from ..design.plan import Plan, PlannedArm
from ..engine.runner import Run
from ..engine.store import set_key
from .games import EMPTY, Coalition
from .optimize import mixture


@dataclass(frozen=True)
class Cell:
    """One (arm, set, task) estimate. Missing repeats or blocks leave the mean undefined."""

    planned: int
    observed: int
    per_repeat: tuple[Fraction | None, ...]
    statuses: dict[str, int]
    trials: tuple[str, ...]
    observations: tuple[str | None, ...]

    @property
    def mean(self) -> Fraction | None:
        if self.observed != self.planned or any(x is None for x in self.per_repeat):
            return None
        return sum((x for x in self.per_repeat if x is not None), Fraction(0)) / len(self.per_repeat)

    @property
    def replicate_sd(self) -> float | None:
        xs = [x for x in self.per_repeat if x is not None]
        if len(xs) != len(self.per_repeat) or len(xs) < 2:
            return None
        m = sum(xs, Fraction(0)) / len(xs)
        return sqrt(sum(((x - m) ** 2 for x in xs), Fraction(0)) / (len(xs) - 1))


@dataclass(frozen=True)
class PayoffTable:
    plan: Plan
    cells: dict[tuple[str, Coalition, str], Cell]
    recoveries: dict[tuple[str, Coalition, str, int, int], dict[str, Any]]
    trial_scores: dict[tuple[str, Coalition, str, int, int], Fraction]

    @cached_property
    def arms(self) -> dict[str, PlannedArm]:
        return {a.id: a for a in self.plan.arms}

    @property
    def meta(self) -> dict[str, Any]:
        return dict(self.plan.data["case"])

    @property
    def family(self) -> dict[str, Any]:
        return dict(self.plan.data["family"])

    @cached_property
    def ids(self) -> tuple[str, ...]:
        return tuple(self.meta["ids"])

    @cached_property
    def tasks(self) -> tuple[str, ...]:
        return tuple(self.meta["task_order"])

    @cached_property
    def union(self) -> tuple[Coalition, ...]:
        return tuple(frozenset(s) for s in self.family["union"])

    @cached_property
    def decisions(self) -> tuple[Coalition, ...]:
        return tuple(frozenset(s) for s in self.family["decisions"])

    @cached_property
    def costs(self) -> dict[str, int]:
        return dict(self.meta["costs"])

    @cached_property
    def _keys(self) -> dict[Coalition, tuple[list[str], str]]:
        return {}

    def _known(self, s: Coalition) -> tuple[list[str], str]:
        found = self._keys.get(s)
        if found is None:
            row = [m for m in self.ids if m in s]
            found = self._keys[s] = (row, set_key(row))
        return found

    def order(self, s: Coalition) -> list[str]:
        return list(self._known(s)[0])

    def key(self, s: Coalition) -> str:
        return self._known(s)[1]

    def measured(self, arm: str, s: Coalition) -> Coalition:
        """Search-only arms ignore the initial set, so every set aliases the one stored observation."""
        return EMPTY if self.arms[arm].alias_empty else s

    def cell(self, arm: str, s: Coalition, task: str) -> Cell | None:
        return self.cells.get((arm, self.measured(arm, s), task))

    def cell_key(self, arm: str, s: Coalition, task: str) -> str:
        return f"U:{arm}:{task}:{self.key(self.measured(arm, s))}"

    @cached_property
    def _games(self) -> dict[tuple[str, str], dict[Coalition, Fraction]]:
        out: dict[tuple[str, str], dict[Coalition, Fraction]] = {}
        for arm in self.arms:
            for q in self.tasks:
                game: dict[Coalition, Fraction] = {}
                for s in self.union:
                    c = self.cell(arm, s, q)
                    if c is not None and c.mean is not None:
                        game[s] = c.mean
                out[arm, q] = game
        return out

    def game(self, arm: str, task: str) -> dict[Coalition, Fraction]:
        return self._games[arm, task]

    def law_game(self, arm: str, law: dict[str, Fraction]) -> dict[Coalition, Fraction]:
        return mixture({q: self.game(arm, q) for q in self.tasks}, law)

    def exact(self, arm: str) -> bool:
        return self.arms[arm].score_kind != "graded_behavior"

    def deterministic(self, arm: str) -> bool:
        return self.arms[arm].deterministic

    @property
    def supports(self) -> dict[str, list[list[str]]] | None:
        if self.meta["coverage_problem"]:
            return None
        return {q: t["supports"] for q, t in self.meta["tasks"].items()}


def load_table(run: Run) -> PayoffTable:
    store = run.open()
    try:
        rows = store.rows(
            "SELECT t.*, g.num, g.den, g.status AS grade, r.body AS recovery FROM trials t "
            "LEFT JOIN grades g ON g.trial_id=t.trial_id AND g.rowid=(SELECT MIN(rowid) FROM grades WHERE "
            "trial_id=t.trial_id) LEFT JOIN recoveries r ON r.trial_id=t.trial_id ORDER BY t.trial_id")
    finally:
        store.close()
    arms = {a.id: a for a in run.plan.arms}
    groups: dict[tuple[str, Coalition, str], list[Any]] = {}
    recoveries: dict[tuple[str, Coalition, str, int, int], dict[str, Any]] = {}
    scores: dict[tuple[str, Coalition, str, int, int], Fraction] = {}
    for r in rows:
        s = frozenset(json.loads(r["set_key"]))
        groups.setdefault((r["arm_id"], s, r["task_id"]), []).append(r)
        at = (r["arm_id"], s, r["task_id"], r["repeat"], r["order_block"])
        if r["recovery"]:
            recoveries[at] = json.loads(r["recovery"])
        if r["status"] == "complete" and r["num"] is not None:
            scores[at] = Fraction(r["num"], r["den"])
    cells: dict[tuple[str, Coalition, str], Cell] = {}
    for (arm, s, q), members in groups.items():
        spec = arms[arm]
        per_repeat: list[Fraction | None] = []
        for k in range(spec.repeats):
            xs = [scores.get((arm, s, q, k, b)) for b in range(spec.blocks)]
            known = [x for x in xs if x is not None]
            per_repeat.append(sum(known, Fraction(0)) / len(known) if len(known) == len(xs) else None)
        members.sort(key=lambda r: (r["repeat"], r["order_block"]))
        cells[arm, s, q] = Cell(
            spec.repeats * spec.blocks, sum((arm, s, q, r["repeat"], r["order_block"]) in scores for r in members),
            tuple(per_repeat), dict(sorted(Counter(r["grade"] or r["status"] for r in members).items())),
            tuple(r["trial_id"] for r in members), tuple(r["observation_id"] for r in members))
    return PayoffTable(run.plan, cells, recoveries, scores)
