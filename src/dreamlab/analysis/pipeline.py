"""Turn a sealed payoff table into every reported metric. This module cannot call a reader or search."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cached_property
from itertools import combinations
from typing import Any

from ..design.plan import PlannedArm
from ..engine.runner import Run
from ..errors import DreamLabError
from ..schema.canonical import digest, frac
from ..schema.records import Law, parse_record
from . import games as g
from . import optimize as o
from .games import EMPTY, Coalition
from .table import PayoffTable, load_table
from .uncertainty import cross_fit

ANALYSIS_VERSION = "analysis/1"
GRID = tuple(Fraction(x) for x in ("0", "1/4", "1/2", "3/4", "9/10", "1"))
Row = dict[str, Any]


@dataclass
class Analysis:
    run: Run
    name: str
    table: PayoffTable
    laws: tuple[Law, ...]
    mix: dict[str, Fraction]
    mix_origin: str
    partial: bool
    epsilon: Fraction
    tables: dict[str, list[Row]] = field(default_factory=dict)
    lineage: list[Row] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cross_fits: dict[str, Any] = field(default_factory=dict)
    synthetic: bool = False  # Set only by the operator, for a public export of made-up data.
    games: dict[tuple[str, str], dict[Coalition, Fraction]] = field(default_factory=dict)

    @cached_property
    def law_map(self) -> dict[str, dict[str, Fraction]]:
        return {w.id: w.p for w in self.laws}

    @property
    def id(self) -> str:
        return digest([ANALYSIS_VERSION, self.run.plan.digest, self.run.manifest["seal_digest"],
                       [w.dump() for w in self.laws], {k: frac(v) for k, v in self.mix.items()},
                       frac(self.epsilon), self.partial, self.name])[:32]

    def estimate_label(self, arm: str) -> str:
        """Only an exhaustive deterministic grid earns the word exact."""
        t = self.table
        if not t.family["complete_decisions"] or any(
                s not in t.game(arm, q) for s in t.decisions for q in t.tasks):
            return "best_evaluated"
        return "exact_optimum" if t.deterministic(arm) else "in_sample_maximum"

    def operand(self, arm: str, label: str, s: Coalition) -> str:
        if label in self.law_map:
            return f"J:{arm}:{label}:{self.table.key(s)}"
        return self.table.cell_key(arm, s, label)

    def law(self, name: str) -> Law:
        found = next((w for w in self.laws if w.id == name), None)
        if found is None:
            raise DreamLabError("INVALID_LAW", "law is not part of this analysis", stage="analyze", object_id=name,
                                details=[w.id for w in self.laws], remedy="Pass --analysis NAME or a listed law ID.")
        return found


class _Builder:
    def __init__(self, a: Analysis) -> None:
        self.a, self.t = a, a.table
        self.labels = [*[(q, "task") for q in self.t.tasks], *[(w.id, "law") for w in a.laws]]

    def add(self, name: str, row: Row) -> None:
        self.a.tables.setdefault(name, []).append(row)

    def trace(self, metric: str, formula: str, value: Fraction | None, operands: Sequence[tuple[str, Fraction]]) -> str:
        self.a.lineage.append({"id": metric, "formula": formula, "value": None if value is None else frac(value),
                               "operands": [i for i, _ in operands], "coefficients": [frac(w) for _, w in operands]})
        return metric

    def base(self, arm: str, label: str, kind: str) -> Row:
        return {"case": self.t.meta["case_id"], "arm": arm, "score_kind": self.t.arms[arm].score_kind,
                "task": label if kind == "task" else None, "law": label if kind == "law" else None}

    # ------------------------------------------------------------ cells and sets

    def cells(self) -> None:
        for arm in self.t.arms.values():
            for s in self.t.union if not arm.alias_empty else [EMPTY]:
                for q in self.t.tasks:
                    c = self.t.cells[arm.id, s, q]
                    key = self.t.cell_key(arm.id, s, q)
                    self.add("cells", {
                        "case": self.t.meta["case_id"], "arm": arm.id, "score_kind": arm.score_kind,
                        "set": self.t.order(s), "task": q, "order_count": arm.blocks, "planned_k": c.planned,
                        "observed_k": c.observed, "score": c.mean, "replicate_sd": c.replicate_sd,
                        "status": "complete" if c.mean is not None else "missing", "outcomes": c.statuses,
                        "aliases_all_sets": arm.alias_empty, "lineage_key": key})
                    self.trace(key, "cell_mean/1", c.mean, [(f"trial:{x}", Fraction(1, c.planned)) for x in c.trials])

    def sets(self) -> None:
        decisions = set(self.t.decisions)
        for arm in self.t.arms:
            label = self.a.estimate_label(arm)
            for law in self.a.laws:
                v = self.a.games[arm, law.id]
                have = {s: v[s] for s in self.t.decisions if s in v}
                best = max(have.values()) if len(have) == len(self.t.decisions) else None
                ties = sum(x == best for x in have.values()) if best is not None else None
                for s in self.t.union:
                    x = v.get(s)
                    self.add("sets", {
                        "case": self.t.meta["case_id"], "arm": arm, "score_kind": self.t.arms[arm].score_kind,
                        "law": law.id, "set": self.t.order(s), "eligible": s in decisions,
                        "cost": sum(self.t.costs[m] for m in s), "score": x,
                        "replicate_se": self._replicate_se(arm, s, law.p),
                        "winner": None if best is None else s in decisions and x == best, "tie_count": ties,
                        "label": label, "status": "complete" if x is not None else "missing",
                        "lineage_key": self.trace(
                            f"J:{arm}:{law.id}:{self.t.key(s)}", "expected_score/1", x,
                            [(self.t.cell_key(arm, s, q), w) for q, w in law.p.items() if w])})

    def _replicate_se(self, arm: str, s: Coalition, p: Mapping[str, Fraction]) -> float | None:
        spec = self.t.arms[arm]
        if spec.repeats < 2 or spec.deterministic:
            return None
        means = []
        for k in range(spec.repeats):
            total = Fraction(0)
            for q, w in p.items():
                c = self.t.cell(arm, s, q)
                x = c.per_repeat[k] if c else None
                if w and x is None:
                    return None
                total += w * (x or 0)
            means.append(total)
        return g.mean_se(means).se

    # ------------------------------------------------------------ fixed-background effects

    def _variation(self, arm: str, label: str, kind: str, plus: Coalition, minus: Coalition) -> Row:
        if kind != "law":
            return {}
        p = self.a.law_map[label]
        v = {q: self.t.game(arm, q) for q in p if p[q]}
        if any(plus not in x or minus not in x for x in v.values()):
            return {}
        spread = o.task_variation({q: x[plus] - x[minus] for q, x in v.items()}, p)
        return {"task_variance": spread["variance"], "mass_positive": spread["positive"], "mass_zero": spread["zero"],
                "mass_negative": spread["negative"]}

    def marginals(self) -> None:
        have = set(self.t.union)
        for arm in self.t.arms:
            for label, kind in self.labels:
                v = self.a.games[arm, label]
                for s in self.t.union:
                    for i in self.t.order(s):
                        c = s - {i}
                        if c not in have:
                            continue
                        ok = s in v and c in v
                        delta = v[s] - v[c] if ok else None
                        ops = [(self.a.operand(arm, label, s), Fraction(1)),
                               (self.a.operand(arm, label, c), Fraction(-1))]
                        self.add("marginals", {
                            **self.base(arm, label, kind), "background": self.t.order(c), "item": i,
                            "score_without": v.get(c), "score_with": v.get(s), "delta": delta,
                            "added_cost": self.t.costs[i], **self._variation(arm, label, kind, s, c),
                            "status": "complete" if ok else "missing",
                            "lineage_key": self.trace(
                                f"add:{arm}:{label}:{self.t.key(c)}:{i}", "addition/1", delta, ops)})

    def swaps(self) -> None:
        by_background: dict[Coalition, list[str]] = {}
        for s in self.t.decisions:
            for i in s:
                by_background.setdefault(s - {i}, []).append(i)
        for arm in self.t.arms:
            for label, kind in self.labels:
                v = self.a.games[arm, label]
                for c in sorted(by_background, key=lambda x: (len(x), self.t.order(x))):
                    for i, j in combinations(sorted(by_background[c]), 2):
                        left, right = c | {i}, c | {j}
                        ok = left in v and right in v
                        delta = v[left] - v[right] if ok else None
                        ops = [(self.a.operand(arm, label, left), Fraction(1)),
                               (self.a.operand(arm, label, right), Fraction(-1))]
                        gap = self.t.costs[i] - self.t.costs[j]
                        self.add("swaps", {
                            **self.base(arm, label, kind), "background": self.t.order(c), "item_i": i, "item_j": j,
                            "score_i": v.get(left), "score_j": v.get(right), "delta": delta, "cost_difference": gap,
                            "cost_matched": gap == 0, **self._variation(arm, label, kind, left, right),
                            "status": "complete" if ok else "missing",
                            "lineage_key": self.trace(
                                f"swap:{arm}:{label}:{self.t.key(c)}:{i}:{j}", "swap/1", delta, ops)})

    def interactions(self) -> None:
        wanted = self.t.family["pairs"]
        if wanted is False:
            return
        allowed = None if wanted is True else {frozenset(p) for p in wanted}
        have = set(self.t.union)
        for arm in self.t.arms:
            for label, kind in self.labels:
                v = self.a.games[arm, label]
                for c in self.t.union:
                    for i, j in combinations([m for m in self.t.ids if m not in c], 2):
                        if allowed is not None and frozenset((i, j)) not in allowed:
                            continue
                        four = [(c | {i, j}, 1), (c | {i}, -1), (c | {j}, -1), (c, 1)]
                        if any(s not in have for s, _ in four):
                            continue
                        value = g.interaction(v, c, i, j) if all(s in v for s, _ in four) else None
                        ops = [(self.a.operand(arm, label, s), Fraction(w)) for s, w in four]
                        self.add("interactions", {
                            **self.base(arm, label, kind), "index": "second_difference", "pair": [i, j],
                            "background": self.t.order(c), "target": None, "value": value, "method": "exact",
                            "draws": None, "mc_se": None, "status": "complete" if value is not None else "missing",
                            "lineage_key": self.trace(f"pair:{arm}:{label}:{self.t.key(c)}:{i}:{j}",
                                                      "second_difference/1", value, ops)})

    # ------------------------------------------------------------ attribution

    def attribution(self) -> None:
        family = self.t.family
        fixed = frozenset(family["background"])
        for arm in self.t.arms:
            for label, kind in self.labels:
                v = self.a.games[arm, label]
                for target in family["targets"]:
                    e = attribute(self.a, arm, label, tuple(target), fixed)
                    if e is None:
                        self.add("shapley", {**self.base(arm, label, kind), "scope": "unavailable", "background":
                                             self.t.order(fixed), "target": target, "player": None, "credit": None,
                                             "status": "missing"})
                        continue
                    key = self.t.key(frozenset(target))
                    full = fixed | frozenset(target)
                    residual = v[full] - v[fixed] - sum(e.credit.values(), Fraction(0))
                    for i in target:
                        ops = [(self.a.operand(arm, label, s), w) for s, w in e.credit_weights[i].items()]
                        self.add("shapley", {
                            **self.base(arm, label, kind), "scope": e.scope, "background": self.t.order(fixed),
                            "target": target, "player": i, "baseline": v[fixed], "credit": e.credit[i],
                            "method": e.method, "draws": e.draws, "mc_se": e.credit_se.get(i),
                            "efficiency_residual": residual, "status": "complete",
                            "lineage_key": self.trace(f"shapley:{arm}:{label}:{key}:{i}", f"shapley/{e.method}/1",
                                                      e.credit[i], ops)})
                    for (i, j), x in e.pairs.items():
                        ops = [(self.a.operand(arm, label, s), w) for s, w in e.pair_weights[i, j].items()]
                        self.add("interactions", {
                            **self.base(arm, label, kind), "index": "sii", "pair": [i, j],
                            "background": self.t.order(fixed), "target": target, "value": x, "method": e.method,
                            "draws": e.pair_draws, "mc_se": e.pair_se.get((i, j)), "status": "complete",
                            "lineage_key": self.trace(f"sii:{arm}:{label}:{key}:{i}:{j}", f"sii/{e.method}/1", x, ops)})

    def budget_marginals(self) -> None:
        decisions = self.t.decisions
        if all(not s for s in decisions):
            self.a.warnings.append("Budget marginals are unavailable at zero budget.")
            return
        for arm in self.t.arms:
            complete = self.a.estimate_label(arm) != "best_evaluated"
            for law in self.a.laws:
                v = self.a.games[arm, law.id]
                best = o.argmax({s: v[s] for s in decisions})[1] if all(s in v for s in decisions) else None
                for i in self.t.ids:
                    pairs = [(s, s - {i}) for s in decisions if i in s]
                    usable = [(s, c) for s, c in pairs if s in v and c in v]
                    if not pairs:
                        continue
                    full = complete and len(usable) == len(pairs)
                    value = sum((v[s] - v[c] for s, c in usable), Fraction(0)) / len(usable) if usable else None
                    w = Fraction(1, len(usable)) if usable else Fraction(0)
                    ops = [(self.a.operand(arm, law.id, x), k) for s, c in usable for x, k in ((s, w), (c, -w))]
                    self.add("budget_marginals", {
                        **self.base(arm, law.id, "law"), "item": i, "versus": None,
                        "scope": "budget_marginal" if full else "restricted_backgrounds", "value": value,
                        "backgrounds": len(usable), "possible_backgrounds": len(pairs),
                        "background_law": "uniform", "winning_sets_with_item": None if best is None else
                        sum(i in s for s in best), "winning_sets": None if best is None else len(best),
                        "status": "complete" if value is not None else "missing",
                        "lineage_key": self.trace(f"slot:{arm}:{law.id}:{i}", "budget_marginal/1", value, ops)})
                for i, j in combinations(sorted(self.t.ids), 2):
                    common = [c for c in (s - {i} for s in decisions if i in s and j not in s)
                              if c | {j} in set(decisions) and c | {i} in v and c | {j} in v]
                    if not common:
                        continue
                    w = Fraction(1, len(common))
                    value = sum((v[c | {i}] - v[c | {j}] for c in common), Fraction(0)) * w
                    ops = [(self.a.operand(arm, law.id, c | {m}), k) for c in common for m, k in ((i, w), (j, -w))]
                    self.add("budget_marginals", {
                        **self.base(arm, law.id, "law"), "item": i, "versus": j, "scope": "swap_average",
                        "value": value, "backgrounds": len(common), "possible_backgrounds": len(common),
                        "background_law": "uniform", "winning_sets_with_item": None, "winning_sets": None,
                        "status": "complete",
                        "lineage_key": self.trace(f"swapavg:{arm}:{law.id}:{i}:{j}", "swap_average/1", value, ops)})

    # ------------------------------------------------------------ decisions

    def frontier(self) -> None:
        t = self.t
        budget = t.meta["budget"]
        family = "all_feasible" if t.family["complete_decisions"] else "declared_comparison_list"
        for arm in t.arms:
            label = self.a.estimate_label(arm)
            for law in self.a.laws:
                v = self.a.games[arm, law.id]
                per_task = {q: t.game(arm, q) for q in t.tasks}
                row: Row = {"row_type": "arm", "case": t.meta["case_id"], "arm": arm,
                            "score_kind": t.arms[arm].score_kind, "law": law.id, "budget": budget,
                            "recovery": _recovery_name(t.arms[arm]), "family": family, "label": label,
                            "E": v.get(EMPTY)}
                try:
                    best, winners = o.argmax(o.restrict(v, t.decisions))
                    w = o.hindsight(per_task, law.p, t.decisions)
                except DreamLabError as exc:
                    self.add("frontier", {**row, "status": exc.code})
                    continue
                row.update(B=best, W=w, commitment_gap=w - best, winners=[t.order(s) for s in winners],
                           first_winner=t.order(winners[0]), tie_count=len(winners), status="complete",
                           preload_gain=None if EMPTY not in v else best - v[EMPTY],
                           lineage_key=self.trace(f"B:{arm}:{law.id}", "best_fixed_decision/1", best,
                                                  [(self.a.operand(arm, law.id, winners[0]), Fraction(1))]))
                self.trace(f"W:{arm}:{law.id}", "best_after_reveal/1", w, [
                    (t.cell_key(arm, max(t.decisions, key=per_task[q].__getitem__), q), p) for q, p in law.p.items() if p])
                self.add("frontier", row)
                for name, s in t.family["supplied"].items():
                    p = v.get(frozenset(s))
                    self.add("frontier", {**row, "row_type": "supplied", "supplied_name": name, "supplied": s, "P": p,
                                          "selection_gap": None if p is None else best - p})
        self._ideal_curve(family)
        self._held_out(family)

    def _ideal_curve(self, family: str) -> None:
        """Exact ideal-one frontier from support labels alone. It needs no additional cells."""
        t = self.t
        supports = t.supports
        if supports is None or not any(a.recovery["kind"] == "ideal_one" for a in t.arms.values()):
            return
        for law in self.a.laws:
            common = {"case": t.meta["case_id"], "score_kind": "analytic_coverage", "law": law.id,
                      "budget": t.meta["budget"], "recovery": "ideal_one", "family": family, "status": "complete"}
            segments = o.envelope(t.decisions, supports, law.p)
            if segments is None:
                self.a.warnings.append(f"Law {law.id}: more than 250 distinct lines, so only grid values are reported.")
            for s in segments or []:
                self.add("frontier", {
                    **common, "row_type": "envelope_point" if s.low == s.high else "envelope_interval",
                    "label": "exact_optimum" if t.family["complete_decisions"] else "best_evaluated",
                    "rho_low": s.low, "rho_high": s.high, "B": s.value_low, "B_high": s.value_high,
                    "winners": [t.order(x) for x in s.winners], "tie_count": len(s.winners)})
            reference = None
            for rho in GRID:
                v = {s: o.coverage_game(s, supports, law.p, rho) for s in t.decisions}
                best, winners = o.argmax(v)
                reference = reference or winners[0]
                w = sum((p * max(o.coverage_game(s, {q: supports[q]}, {q: Fraction(1)}, rho) for s in t.decisions)
                         for q, p in law.p.items() if p), Fraction(0))
                self.add("frontier", {
                    **common, "row_type": "grid", "label": "exact_optimum" if t.family["complete_decisions"] else
                    "best_evaluated", "rho_low": rho, "rho_high": rho, "B": best, "W": w,
                    "E": o.coverage_game(EMPTY, supports, law.p, rho), "commitment_gap": w - best,
                    "winners": [t.order(x) for x in winners], "tie_count": len(winners),
                    "supplied_name": "fixed_reference", "supplied": t.order(reference), "P": v[reference],
                    "selection_gap": best - v[reference], "reference_marginals": {
                        m: frac(v[reference] - o.coverage_game(reference - {m}, supports, law.p, rho))
                        for m in t.order(reference)}})

    def _held_out(self, family: str) -> None:
        t = self.t
        for arm, spec in t.arms.items():
            if spec.deterministic:
                continue
            if spec.repeats < 2:
                self.a.warnings.append(f"Arm {arm}: one repeat, so held-out selection values are suppressed.")
                continue
            cube: dict[tuple[Coalition, str, int], Fraction] = {}
            shared = missing = False
            for s in t.decisions:
                for q in t.tasks:
                    c = t.cell(arm, s, q)
                    for k in range(spec.repeats):
                        x = c.per_repeat[k] if c else None
                        if x is None:
                            missing = True
                        else:
                            cube[s, q, k] = x
                    ids = [i for i in (c.observations if c else ()) if i]
                    shared |= len(set(ids)) != len(ids)
            if missing or shared:
                self.a.warnings.append(f"Arm {arm}: held-out selection is unavailable because repeats are "
                                       + ("incomplete." if missing else "not independent observations."))
                continue
            fit = cross_fit(cube, t.decisions, self.a.law_map, self.a.mix, spec.repeats)
            self.a.cross_fits[arm] = fit
            for z, x in fit["laws"].items():
                self.add("frontier", {
                    "row_type": "cross_fit", "case": t.meta["case_id"], "arm": arm, "score_kind": spec.score_kind,
                    "law": z, "budget": t.meta["budget"], "recovery": _recovery_name(spec), "family": family,
                    "label": "held_out_selection_procedure", "B": x["fixed"], "W": x["per_task"],
                    "commitment_gap": x["gap"], "status": "complete"})

    def sensitivity(self) -> None:
        t = self.t
        if t.meta["single_task"]:
            self.a.warnings.append("Single-task diagnostic: claims about alternative futures are disabled.")
            return
        swaps: dict[tuple[str, str], dict[Any, Fraction | None]] = {}
        for r in self.a.tables.get("swaps", []):
            if r["law"]:
                swaps.setdefault((r["arm"], r["law"]), {})[tuple(r["background"]), r["item_i"], r["item_j"]] = r["delta"]
        for arm in t.arms:
            rows: dict[str, dict[Coalition, Fraction]] = {}
            for law in self.a.laws:
                v = self.a.games[arm, law.id]
                if all(s in v for s in t.decisions):
                    rows[law.id] = {s: v[s] for s in t.decisions}
            for x, y in combinations(rows, 2):
                left, right = swaps.get((arm, x), {}), swaps.get((arm, y), {})
                pairs = [(d, right[k]) for k, d in left.items() if d is not None and right.get(k) is not None]
                nominal = Counter(o.reversal(d, e) for d, e in pairs if e is not None)
                practical = Counter(o.reversal(d, e, self.a.epsilon) for d, e in pairs if e is not None)
                bx, wx = o.argmax(rows[x])
                by, wy = o.argmax(rows[y])
                self.add("sensitivity", {
                    "row_type": "law_pair", "arm": arm, "law_left": x, "law_right": y, "swaps": len(pairs),
                    "flip": nominal["flip"], "same": nominal["same"], "tie": nominal["tie"],
                    "practical_flip": practical["flip"], "epsilon": self.a.epsilon, "best_left": bx, "best_right": by,
                    "winners_left": [t.order(s) for s in wx], "winners_right": [t.order(s) for s in wy],
                    "winner_overlap": [t.order(s) for s in wx if s in set(wy)], "label": self.a.estimate_label(arm)})
            if len(rows) == len(self.a.laws) and len(rows) > 1:
                adapted, common, winners = o.adaptation(rows, self.a.mix)
                ops = [(self.a.operand(arm, z, s), w) for z, p in self.a.mix.items() for s, w in (
                    (o.argmax(rows[z])[1][0], p), (winners[0], -p))]
                self.add("sensitivity", {
                    "lineage_key": self.trace(f"G:{arm}", "adaptation_gain/1", adapted - common, ops),
                    "row_type": "adaptation", "arm": arm, "mix": {k: frac(v) for k, v in self.a.mix.items()},
                    "mix_origin": self.a.mix_origin, "adapted": adapted, "common": common, "gain": adapted - common,
                    "common_winners": [t.order(s) for s in winners], "label": self.a.estimate_label(arm)})

    # ------------------------------------------------------------ recovery contrasts

    def recovery(self) -> None:
        t = self.t
        arms = list(t.arms.values())
        for a in arms:
            for b in arms:
                kind = _comparable(a, b)
                if kind is None:
                    continue
                for s in t.union:
                    per_task: dict[str, Row] = {}
                    for q in t.tasks:
                        row = self._pair(a, b, s, q, kind)
                        per_task[q] = row
                        self.add("recovery", row)
                    for law in self.a.laws:
                        active = {q: w for q, w in law.p.items() if w}
                        out: Row = {**self._pair_base(a, b, s, kind), "law": law.id, "status": "complete"}
                        for name in ("baseline_score", "treatment_score", "difference", "rescue", "harm",
                                     "both_correct", "both_wrong", "covered_initial", "covered_final"):
                            xs = {q: per_task[q].get(name) for q in active}
                            out[name] = None if any(x is None for x in xs.values()) else \
                                sum((w * xs[q] for q, w in active.items()), Fraction(0))  # type: ignore[operator]
                        if out["difference"] is None:
                            out["status"] = "missing"
                        out["lineage_key"] = self.trace(
                            f"recovery:{a.id}:{b.id}:{law.id}:{t.key(s)}", "paired_recovery_difference/1", out["difference"],
                            [(self.a.operand(b.id, law.id, s), Fraction(1)), (self.a.operand(a.id, law.id, s), Fraction(-1))])
                        self.add("recovery", out)

    def _pair_base(self, a: PlannedArm, b: PlannedArm, s: Coalition, kind: str) -> Row:
        return {"case": self.t.meta["case_id"], "baseline_arm": a.id, "treatment_arm": b.id, "comparison": kind,
                "score_kind": b.score_kind, "set": self.t.order(s), "eligible": s in set(self.t.decisions)}

    def _pair(self, a: PlannedArm, b: PlannedArm, s: Coalition, q: str, kind: str) -> Row:
        t = self.t
        row: Row = {**self._pair_base(a, b, s, kind), "task": q}
        sa, sb = t.measured(a.id, s), t.measured(b.id, s)
        at = [(r, k) for r in range(b.repeats) for k in range(b.blocks)]
        xs = [(t.trial_scores.get((a.id, sa, q, r, k)), t.trial_scores.get((b.id, sb, q, r, k))) for r, k in at]
        traces = [x for r, k in at if (x := t.recoveries.get((b.id, sb, q, r, k)))]
        if traces:
            x = traces[0]
            supports = t.supports[q] if t.supports else None
            row.update(final=x["final"], fetched=x["fetched"], admitted=[m for m in x["final"] if m not in s],
                       evicted=[m for m in t.order(s) if m not in x["final"]], queries=x["queries"], stop=x["stop"],
                       missing_after=x["missing_after"])
            if supports is not None:
                gap = min(len(set(z) - s) for z in supports)
                row.update(missing_before=gap, covered_initial=Fraction(gap == 0),
                           covered_final=Fraction(x["missing_after"] == 0))
        if any(x is None or y is None for x, y in xs):
            row["status"] = "missing"
            return row
        n = len(xs)
        base = sum((x for x, _ in xs if x is not None), Fraction(0)) / n
        treated = sum((y for _, y in xs if y is not None), Fraction(0)) / n
        row.update(status="complete", baseline_score=base, treatment_score=treated, difference=treated - base,
                   baseline_exposure=len(at), treatment_exposure=len(at))
        if all(z in (0, 1) for pair in xs for z in pair) and "ideal" not in b.recovery["kind"]:
            row.update({name: Fraction(sum(pair == want for pair in xs), n) for name, want in
                        (("rescue", (0, 1)), ("harm", (1, 0)), ("both_correct", (1, 1)), ("both_wrong", (0, 0)))})
        return row


def _recovery_name(a: PlannedArm) -> str:
    return a.recovery["kind"] + (f"({a.recovery['rho']})" if "rho" in a.recovery else "")


def _comparable(a: PlannedArm, b: PlannedArm) -> str | None:
    """Pair arms only when every dimension except recovery agrees."""
    if a.id == b.id or any(getattr(a, n) != getattr(b, n) for n in (
            "reader", "reader_revision", "provider_digest", "final_limit", "renderer", "repeats", "blocks",
            "max_context_tokens")):
        return None
    left, right = a.recovery["kind"], b.recovery["kind"]
    if left == "none" and right != "none":
        return "system_comparison" if right == "lexical_only" else "same_preload_with_recovery"
    if left == "lexical_only" and right not in ("none", "lexical_only") and "ideal" not in right:
        return "same_search_with_preload" if right == "lexical_fusion" else "system_comparison"
    return None


@dataclass(frozen=True)
class Attribution:
    scope: str
    method: str
    credit: dict[str, Fraction]
    credit_weights: dict[str, dict[Coalition, Fraction]]
    credit_se: dict[str, float | None]
    draws: int | None
    pairs: dict[tuple[str, str], Fraction]
    pair_weights: dict[tuple[str, str], dict[Coalition, Fraction]]
    pair_se: dict[tuple[str, str], float | None]
    pair_draws: int | None


def attribute(a: Analysis, arm: str, label: str, target: tuple[str, ...], fixed: Coalition) -> Attribution | None:
    """The planned sampled estimate when a design asked for one, else exact credit, else None."""
    v = a.games[arm, label]
    t = a.table
    full = fixed | frozenset(target)
    draws = t.family["draws"]
    paths = [d["order"] for d in draws["permutations"] if tuple(d["target"]) == target]
    if not paths and len(target) <= 20 and all(fixed | s in v for s in g.powerset(target)):
        weights = {i: g.shapley_coefficients(target, i, fixed) for i in target}
        pair_weights = {(i, j): g.sii_coefficients(target, i, j, fixed) for i, j in combinations(target, 2)}
        scope = "local_exact" if full in set(t.decisions) else "global_diagnostic"
        return Attribution(scope, "exact", {i: g.combine(v, w) for i, w in weights.items()}, weights, {}, None,
                           {p: g.combine(v, w) for p, w in pair_weights.items()}, pair_weights, {}, None)
    if not paths or fixed != frozenset(t.family["background"]):
        return None
    if any(fixed | frozenset(p[:k]) not in v for p in paths for k in range(len(p) + 1)):
        return None
    credit = g.sampled_shapley(v, paths, fixed)
    k = Fraction(1, len(paths))
    credit_weights: dict[str, dict[Coalition, Fraction]] = {i: {} for i in target}
    for p in paths:
        for n, i in enumerate(p):
            before = fixed | frozenset(p[:n])
            w = credit_weights[i]
            w[before | {i}] = w.get(before | {i}, Fraction(0)) + k
            w[before] = w.get(before, Fraction(0)) - k
    by_pair: dict[tuple[str, str], list[Coalition]] = {}
    for d in draws["pairs"]:
        if tuple(d["target"]) == target:
            by_pair.setdefault((d["pair"][0], d["pair"][1]), []).append(frozenset(d["background"]))
    sampled = {p: g.sampled_sii(v, p, b, fixed) for p, b in by_pair.items()}
    pair_w: dict[tuple[str, str], dict[Coalition, Fraction]] = {}
    for (i, j), rows in by_pair.items():
        acc: dict[Coalition, Fraction] = {}
        for b in rows:
            for s, sgn in ((fixed | b | {i, j}, 1), (fixed | b | {i}, -1), (fixed | b | {j}, -1), (fixed | b, 1)):
                acc[s] = acc.get(s, Fraction(0)) + Fraction(sgn, len(rows))
        pair_w[i, j] = acc
    return Attribution("local_mc", "monte_carlo", {i: credit[i].mean for i in target}, credit_weights,
                       {i: credit[i].se for i in target}, len(paths), {p: s.mean for p, s in sampled.items()}, pair_w,
                       {p: s.se for p, s in sampled.items()}, t.family["pair_draws"] if sampled else None)


def analyze_run(run: Run, *, laws: Sequence[Law] | None = None, mix: Mapping[str, Fraction] | None = None,
                name: str = "default", partial: bool = False, epsilon: Fraction = Fraction(0)) -> Analysis:
    if not run.complete and not partial:
        raise DreamLabError("INCOMPLETE_GRID", "the run is incomplete", stage="analyze", object_id=run.path.name,
                            details={"counts": run.manifest["counts"], "failures": run.manifest.get("failures", {})},
                            remedy="Fix the listed failures and resume, or request an explicit partial report.")
    return analyze_table(run, load_table(run), laws=laws, mix=mix, name=name, partial=partial, epsilon=epsilon)


def analyze_table(run: Run, table: PayoffTable, *, laws: Sequence[Law] | None = None,
                  mix: Mapping[str, Fraction] | None = None, name: str = "default", partial: bool = False,
                  epsilon: Fraction = Fraction(0)) -> Analysis:
    chosen = tuple(laws) if laws is not None else tuple(
        parse_record(Law, w, stage="analyze") for w in table.meta["laws"])
    ids = [w.id for w in chosen]
    if len(set(ids)) != len(ids) or set(ids) & set(table.tasks):
        raise DreamLabError("INVALID_LAW", "law IDs must be unique and differ from task IDs", stage="analyze")
    for w in chosen:
        if set(w.weights) != set(table.tasks):
            raise DreamLabError("INVALID_LAW", "a law must list every task ID, including zero mass", stage="analyze",
                                object_id=w.id, details=sorted(set(w.weights) ^ set(table.tasks)))
    weights = dict(mix) if mix else dict.fromkeys(ids, Fraction(1, len(ids)))
    a = Analysis(run, name, table, chosen, weights, "declared" if mix else "assumed_equal", partial, epsilon)
    for arm in table.arms:
        for q in table.tasks:
            a.games[arm, q] = table.game(arm, q)
        for w in chosen:
            a.games[arm, w.id] = table.law_game(arm, w.p)
    if partial:
        a.warnings.append("PARTIAL: exploratory available-case output. It is not the primary statistic.")
    b = _Builder(a)
    for step in (b.cells, b.sets, b.marginals, b.swaps, b.attribution, b.interactions, b.budget_marginals,
                 b.frontier, b.sensitivity, b.recovery):
        step()
    return a
