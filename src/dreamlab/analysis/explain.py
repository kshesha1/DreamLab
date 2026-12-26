"""Trace one number back to its operands, evidence and lookups."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from ..errors import DreamLabError
from ..schema.canonical import digest, frac
from . import games as g
from .games import Coalition
from .pipeline import Analysis, attribute


@dataclass(frozen=True)
class Explanation:
    arm: str
    score_kind: str
    scope: str
    target: tuple[str, ...]
    background: tuple[str, ...]
    task: str | None
    law: str | None
    baseline: Fraction
    target_score: Fraction
    shapley: dict[str, Fraction]
    interactions: dict[tuple[str, str], Fraction]
    operands: tuple[dict[str, Any], ...]
    efficiency_residual: Fraction
    complete: bool = True
    extra: dict[str, Any] = field(default_factory=dict)
    exact: bool = True

    def _num(self, x: Fraction) -> str:
        return frac(x) if self.exact else format(float(x), ".12g")

    def to_json(self) -> dict[str, Any]:
        n = self._num
        out: dict[str, Any] = {
            "arm": self.arm, "score_kind": self.score_kind, "scope": self.scope, "target": list(self.target),
            "background": list(self.background), "task": self.task, "baseline": n(self.baseline),
            "target_score": n(self.target_score), "shapley": {i: n(x) for i, x in self.shapley.items()},
            "interactions": [{"pair": list(p), "index": "sii", "value": n(x)} for p, x in self.interactions.items()],
            "operands": [{**o, "value": n(o["value"])} for o in self.operands],
            "efficiency_residual": n(self.efficiency_residual), "complete": self.complete, **self.extra}
        if self.law is not None:
            out["law"] = self.law
        return out

    def to_text(self) -> str:
        n = self._num
        where = f"task {self.task}" if self.task else f"law {self.law}"
        lines = [f"{self.scope} explanation of {{{', '.join(self.target)}}} for {where} under arm {self.arm} "
                 f"({self.score_kind})", f"Baseline {n(self.baseline)} -> target {n(self.target_score)}", "Operands:"]
        for o in self.operands:
            line = f"  initial {{{', '.join(o['initial'])}}} = {n(o['value'])}"
            if o.get("evidence"):
                e = o["evidence"][0]
                line += f"; final {{{', '.join(e['final'])}}}, admitted {e['admitted']}, evicted {e['evicted']}"
            lines.append(line)
        lines.append("Shapley credit: " + ", ".join(f"{i} {n(x)}" for i, x in self.shapley.items()))
        if self.interactions:
            lines.append("Pair interaction (SII): " + ", ".join(
                f"{i}+{j} {n(x)}" for (i, j), x in self.interactions.items()))
        for row in self.extra.get("task_ledger", []):
            lines.append(f"  {row['task']}: mass {row['mass']}, {row['left']} vs {row['right']}, "
                         f"weighted {row['weighted']}")
        return "\n".join(lines)


def contrast(a: Analysis, arm: str, law: str, left: Coalition, right: Coalition) -> dict[str, Any]:
    """Task-by-task ledger whose rows sum to the reported difference."""
    t = a.table
    p = a.law(law).p
    rows = []
    total = Fraction(0)
    show = frac if t.exact(arm) else (lambda x: format(float(x), ".12g"))
    for q, w in p.items():
        v = t.game(arm, q)
        if w:
            g.require(v, (left, right))
        elif left not in v or right not in v:
            continue
        d = v[left] - v[right]
        total += w * d
        rows.append({"task": q, "mass": frac(w), "left": show(v[left]), "right": show(v[right]),
                     "difference": show(d), "weighted": show(w * d), "left_key": t.cell_key(arm, left, q),
                     "right_key": t.cell_key(arm, right, q)})
    return {"left": t.order(left), "right": t.order(right), "total": show(total), "task_ledger": rows}


def _canonical(a: Analysis, ids: Sequence[str], label: str) -> tuple[str, ...]:
    if len(set(ids)) != len(ids) or set(ids) - set(a.table.ids):
        raise DreamLabError("SCHEMA_INVALID", f"{label} has repeated or undeclared memory IDs", stage="explain",
                            details=sorted(set(ids) - set(a.table.ids)))
    return tuple(a.table.order(frozenset(ids)))


def explain_target(a: Analysis, *, target: Sequence[str], arm: str, task: str | None = None, law: str | None = None,
                   versus: Sequence[str] | None = None) -> Explanation:
    t = a.table
    if (task is None) == (law is None):
        raise DreamLabError("SCHEMA_INVALID", "choose exactly one of a task or a law", stage="explain")
    if arm not in t.arms:
        raise DreamLabError("SCHEMA_INVALID", "unknown arm", stage="explain", object_id=arm, details=list(t.arms))
    if task is not None and task not in t.tasks:
        raise DreamLabError("SCHEMA_INVALID", "unknown task", stage="explain", object_id=task, details=list(t.tasks))
    label = task if task is not None else a.law(str(law)).id
    players = _canonical(a, target, "target")
    fixed = frozenset(t.family["background"]) if tuple(players) in {tuple(x) for x in t.family["targets"]} \
        else frozenset()
    if fixed & set(players):
        fixed = frozenset()
    v = a.games[arm, label]
    found = attribute(a, arm, label, players, fixed)
    if found is None:
        needed = [fixed | s for s in g.powerset(players)] if len(players) <= 12 else [fixed | set(players)]
        raise DreamLabError("MISSING_OPERAND", "attribution is unavailable because operands were not measured",
                            stage="explain", details=[t.order(s) for s in needed if s not in v],
                            remedy="Plan these sets with mode targets, then run a new experiment.")
    weights: dict[Coalition, None] = {}
    for w in (*found.credit_weights.values(), *found.pair_weights.values()):
        weights.update(dict.fromkeys(w))
    weights.update(dict.fromkeys((fixed, fixed | set(players))))
    pos = {s: i for i, s in enumerate(t.union)}
    operands = []
    spec = t.arms[arm]
    for s in sorted(weights, key=pos.__getitem__):
        row: dict[str, Any] = {"initial": t.order(s), "value": v[s], "lineage_key": a.operand(arm, label, s)}
        if task is not None:
            c = t.cell(arm, s, task)
            assert c is not None
            row.update(trials=list(c.trials), observations=[i for i in c.observations if i], outcomes=c.statuses)
            traces = [t.recoveries.get((arm, t.measured(arm, s), task, r, b))
                      for r in range(spec.repeats) for b in range(spec.blocks)]
            row["evidence"] = [{k: x[k] for k in ("final", "fetched", "admitted", "evicted", "ranked", "stop",
                                                  "covered_final", "missing_after")} for x in traces if x][:1]
        operands.append(row)
    full = fixed | frozenset(players)
    extra: dict[str, Any] = {
        "design": {"plan_digest": a.run.plan.digest, "arm_fingerprint": spec.fingerprint,
                   "recovery": spec.recovery["kind"], "final_limit": spec.final_limit, "repeats": spec.repeats,
                   "order_blocks": spec.blocks},
        "verification": sorted({x["verification"] for x in t.meta["tasks"].values()}), "analysis": a.name}
    if found.method == "monte_carlo":
        extra["sampling"] = {"draws": found.draws, "pair_draws": found.pair_draws,
                             "seed": a.run.plan.data["design"]["seed"], "rng": "python-random/mt19937",
                             "conditional_mc_se": found.credit_se}
    if law is not None:
        extra["law_digest"] = digest(a.law(law).dump())
        extra["ledger_ref"] = f"analysis/{a.name}/sets.csv"
    if versus is not None:
        if law is None:
            raise DreamLabError("SCHEMA_INVALID", "a contrast ledger needs --law", stage="explain")
        extra["contrast"] = contrast(a, arm, law, full, frozenset(_canonical(a, versus, "comparison set")))
        extra["task_ledger"] = extra["contrast"]["task_ledger"]
    elif law is not None:
        ledger = contrast(a, arm, law, full, fixed)
        extra["task_ledger"] = ledger["task_ledger"]
    return Explanation(arm, spec.score_kind, found.scope, players, tuple(t.order(fixed)), task, law, v[fixed], v[full],
                       found.credit, found.pairs, tuple(operands),
                       v[full] - v[fixed] - sum(found.credit.values(), Fraction(0)), True, extra, t.exact(arm))


def resolve_arm(a: Analysis, *, arm: str | None, recovery: str | None) -> str:
    """`--recovery KIND` picks a unique coverage arm, otherwise one unique matching arm."""
    if arm is not None:
        return arm
    arms = list(a.table.arms.values())
    if recovery is None:
        raise DreamLabError("SCHEMA_INVALID", "pass --arm or --recovery", stage="explain",
                            details=[x.id for x in arms])
    hits = [x for x in arms if x.recovery["kind"] == recovery]
    coverage = [x for x in hits if x.reader == "coverage"]
    chosen = coverage if len(coverage) == 1 else hits
    if len(chosen) != 1:
        raise DreamLabError("SCHEMA_INVALID", "the recovery kind does not name one arm", stage="explain",
                            details=[x.id for x in hits], remedy="Pass --arm with one of the listed IDs.")
    return chosen[0].id
