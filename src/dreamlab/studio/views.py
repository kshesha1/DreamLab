"""Read-only projections of one verified analysis. Values are copied from the engine, never recomputed here."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Iterable, Sequence
from fractions import Fraction
from functools import cached_property
from typing import Any, Literal

import dreamlab as dl

from ..analysis.compare import twin_score
from ..analysis.games import Coalition
from ..analysis.pipeline import _comparable
from ..analysis.table import Cell
from ..engine.store import Store
from ..reporting.writers import COLUMNS, EXACT, decimal, lookup_summary
from ..schema.canonical import digest, frac
from . import models as m
from .errors import StudioError
from .workspace import Item

Unit = Literal["score", "difference", "variance", "se"]
Basis = Literal["analytic", "evidence", "behavior", "sampled"]
BASIS: dict[str, Basis] = {"analytic_coverage": "analytic", "evidence_coverage": "evidence", "graded_behavior": "behavior"}
DIFFERENCES = {"delta", "credit", "efficiency_residual", "difference", "selection_gap", "commitment_gap", "preload_gain",
               "gain", "value"}
SPREAD: dict[str, Unit] = {"replicate_sd": "se", "replicate_se": "se", "mc_se": "se", "task_variance": "variance"}
SHARES = {"mass_positive", "mass_zero", "mass_negative", "rescue", "harm", "both_correct", "both_wrong", "covered_initial",
          "covered_final"}
SET = {"set", "background", "target", "pair", "first_winner", "supplied", "fetched", "admitted",
       "evicted", "final"}
SETS = {"winners", "winners_left", "winners_right", "winner_overlap", "common_winners"}
FLAGS = {"eligible", "winner", "cost_matched", "aliases_all_sets"}
COUNTS = {"order_count", "planned_k", "observed_k", "cost", "tie_count", "added_cost", "cost_difference", "draws",
          "backgrounds", "possible_backgrounds", "winning_sets_with_item", "winning_sets", "missing_before", "missing_after",
          "queries", "baseline_exposure", "treatment_exposure", "swaps", "flip", "same", "tie", "practical_flip"}
JSONS = {"outcomes", "budget", "reference_marginals", "mix"}
SCORES = EXACT | {"epsilon"}
NOT_MEASURED = "This combination was not measured."
INCOMPLETE = "Some planned observations are missing."


def metric(x: Fraction | float | None, kind: str, unit: Unit = "score", *, sampled: bool = False, why: str = INCOMPLETE,
           status: Literal["missing", "unmeasured", "unavailable"] = "missing") -> m.Metric:
    """Exact strings only where the underlying quantity is exact. Behavioral means and sampled values stay decimal."""
    if x is None:
        return m.Absent(status=status, reason=why)
    basis: Basis = "sampled" if sampled else BASIS.get(kind, "behavior")
    exact = frac(x) if isinstance(x, (Fraction, int)) and basis in ("analytic", "evidence") else None
    return m.Measured(decimal=decimal(x), exact=exact, basis=basis, unit=unit)


def unavailable(why: str) -> m.Absent:
    return m.Absent(status="unavailable", reason=why)


def kind_of(name: str) -> str:
    for kind, names in (("set", SET), ("sets", SETS), ("flag", FLAGS), ("count", COUNTS), ("json", JSONS),
                        ("metric", SCORES | SHARES | set(SPREAD))):
        if name in names:
            return kind
    return "text"


def columns_of(table: str) -> list[m.ColumnRef]:
    return [m.ColumnRef(name=c, kind=kind_of(c)) for c in COLUMNS[table] if c not in ("case", "lineage_key")]


def cursor_out(stamp: str, offset: int) -> str:
    return base64.urlsafe_b64encode(json.dumps([stamp, offset]).encode()).decode().rstrip("=")


def cursor_in(cursor: str | None, stamp: str) -> int:
    if cursor is None:
        return 0
    try:
        got, offset = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, TypeError, binascii.Error):
        raise StudioError(422, "BAD_CURSOR", "This page marker is not valid.", "Return to the first page.") from None
    if got != stamp or type(offset) is not int or offset < 0:
        raise StudioError(409, "STALE_CURSOR", "The filters or the analysis changed since this page.",
                          "Return to the first page.")
    return offset


def evidence(row: dict[str, Any] | None, initial: list[str]) -> m.Evidence | None:
    if row is None:
        return None
    return m.Evidence(initial=initial, **{k: list(row[k]) for k in ("ranked", "fetched", "admitted", "evicted", "final")},
                      stop=row["stop"], covered_final=row["covered_final"], missing_after=row["missing_after"])


class View:
    """Keyed indexes over one immutable analysis."""

    def __init__(self, item: Item, run: Item, a: dl.Analysis, revision: str) -> None:
        self.item, self.run_item, self.a, self.t, self.revision = item, run, a, a.table, revision
        self.decisions = set(self.t.decisions)
        self.union = set(self.t.union)

    # ------------------------------------------------------------ indexes

    @cached_property
    def sets(self) -> dict[tuple[str, str, str], dict[str, Any]]:
        return {(r["arm"], r["law"], self.t.key(frozenset(r["set"]))): r for r in self.a.tables["sets"]}

    @cached_property
    def marginals(self) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        return {(r["arm"], r["task"] or r["law"], self.t.key(frozenset(r["background"])), r["item"]): r
                for r in self.a.tables.get("marginals", [])}

    @cached_property
    def lineage_at(self) -> dict[str, int]:
        return {r["id"]: i for i, r in enumerate(self.a.lineage)}

    @cached_property
    def trials(self) -> dict[str, dict[str, Any]]:
        store: Store = self.a.run.open()
        try:
            rows = store.rows("SELECT t.trial_id, t.arm_id, t.set_key, t.task_id, t.repeat, t.order_block, t.status, t.failure, "
                              "t.observation_id, g.status AS grade, (SELECT COUNT(*) FROM attempts x WHERE "
                              "x.trial_id=t.trial_id) AS attempts, (SELECT COUNT(*) FROM trials y WHERE "
                              "y.observation_id=t.observation_id) AS users FROM trials t LEFT JOIN grades g ON "
                              "g.trial_id=t.trial_id AND g.rowid=(SELECT MIN(rowid) FROM grades WHERE trial_id=t.trial_id)")
        finally:
            store.close()
        return {r["trial_id"]: dict(r) for r in rows}

    def lineage(self, key: str | None) -> str | None:
        at = self.lineage_at.get(key) if key else None
        return None if at is None else f"n{at}"

    def kind(self, arm: str) -> str:
        return self.t.arms[arm].score_kind

    # ------------------------------------------------------------ validation

    def coalition(self, ids: Sequence[str], label: str = "set") -> Coalition:
        if len(set(ids)) != len(ids) or set(ids) - set(self.t.ids):
            raise StudioError(422, "UNKNOWN_MEMORY", f"The {label} repeats a memory or names one outside this study.")
        return frozenset(ids)

    def need(self, value: str, known: Iterable[str], label: str) -> str:
        if value not in set(known):
            raise StudioError(422, f"UNKNOWN_{label.upper()}", f"This analysis has no such {label}.", "Choose a listed one.")
        return value

    # ------------------------------------------------------------ study

    def baseline(self, arm: str) -> str | None:
        """The no-lookup arm that matches this one in everything except recovery."""
        b = self.t.arms[arm]
        return next((a.id for a in self.t.arms.values() if a.recovery["kind"] == "none" and _comparable(a, b)), None)

    def initial(self) -> m.StudySelection:
        t, law = self.t, self.a.laws[0].id
        arms = list(t.arms.values())
        arm = next((x.id for x in arms if x.recovery["kind"] == "none" and x.analytic), arms[0].id)
        game = self.a.games[arm, law]
        for name, ids in t.family["supplied"].items():
            if frozenset(ids) in self.decisions and frozenset(ids) in game:
                return m.StudySelection(arm=arm, law=law, active=t.order(frozenset(ids)),
                                        reason=f"Opened on the supplied decision {name}.")
        done = next((s for s in t.decisions if s in game), None)
        first = done if done is not None else t.decisions[0]
        why = "Opened on the first allowed set in design order. It was not chosen for its score."
        if done is None:
            why = "Opened on the first allowed set. Its measurements are incomplete."
        return m.StudySelection(arm=arm, law=law, active=t.order(first), reason=why)

    def study(self, *, can_reveal: bool, synthetic: bool | None) -> m.Study:
        a, t = self.a, self.t
        meta, family, manifest = t.meta, t.family, a.run.manifest
        levels = {x["verification"] for x in meta["tasks"].values()}
        return m.Study(
            analysis=self.item.handle, run=self.run_item.handle, revision=self.revision, name=a.name, label=meta["case_id"],
            persisted=bool(self.item.body["persisted"]), partial=a.partial, status=a.run.status, synthetic=synthetic,
            budget=m.Budget(**meta["budget"]), mode=family["mode"], complete_family=family["complete_decisions"],
            decisions=len(t.decisions), diagnostics=len(family["diagnostics"]), single_task=meta["single_task"],
            provisional="span_verified" in levels, can_reveal=can_reveal, ordering=t.plan.data["design"]["ordering"],
            memories=[m.MemoryRef(id=i, cost=t.costs[i]) for i in t.ids],
            tasks=[m.TaskRef(id=q, verification=meta["tasks"][q]["verification"], origin=meta["tasks"][q]["origin"])
                   for q in t.tasks],
            laws=[m.LawRef(id=w.id, origin=w.origin, weights={q: frac(w.p[q]) for q in t.tasks}, denominator=w.denominator)
                  for w in a.laws],
            mix={k: frac(v) for k, v in a.mix.items()}, mix_origin=a.mix_origin, epsilon=frac(a.epsilon),
            arms=[m.ArmRef(id=x.id, reader=x.reader, score_kind=x.score_kind, evidence_type=x.evidence_type,
                           recovery=x.recovery["kind"], rho=x.recovery.get("rho"), max_queries=x.recovery.get("max_queries"),
                           candidate_depth=x.recovery.get("candidate_depth"), repeats=x.repeats, blocks=x.blocks,
                           final_limit=x.final_limit, renderer=x.renderer, alias_empty=x.alias_empty,
                           deterministic=x.deterministic, external=x.external, estimate_label=a.estimate_label(x.id),
                           baseline=self.baseline(x.id)) for x in t.arms.values()],
            targets=[list(x) for x in family["targets"][:200]], background=list(family["background"]),
            supplied={k: list(v) for k, v in family["supplied"].items()},
            tables={k: m.TableRef(available=bool(a.tables.get(k)), rows=len(a.tables.get(k, [])), columns=columns_of(k))
                    for k in COLUMNS},
            warnings=list(a.warnings), accounting=manifest["accounting"], construction_calls=meta["construction"]["calls"],
            seed=t.plan.data["design"]["seed"], plan_digest=a.run.plan.digest, engine=str(manifest["environment"]["dreamlab"]),
            sqlite=str(manifest["environment"]["sqlite"]), lookup=lookup_summary(a), initial=self.initial(),
            recovery_pairs=[m.RecoveryPair(baseline=x, treatment=y, comparison=z) for x, y, z in dict.fromkeys(
                (r["baseline_arm"], r["treatment_arm"], r["comparison"]) for r in a.tables.get("recovery", []))])

    # ------------------------------------------------------------ snapshot

    def _score(self, c: Cell | None, arm: str) -> m.Metric:
        if c is None:
            return m.Absent(status="unmeasured", reason=NOT_MEASURED)
        return metric(c.mean, self.kind(arm))

    def _presentation(self, arm: str, s: Coalition, q: str, c: Cell | None) -> str:
        """The label is resolved from evidence, separately from the number."""
        if c is None or c.mean is None:
            return "unknown"
        spec = self.t.arms[arm]
        if spec.score_kind == "graded_behavior":
            return "behavior"
        if c.mean == 0:
            return "missing_support"
        if c.mean < 1:
            return "fractional"
        if spec.analytic and spec.recovery["kind"] != "none":
            base = self.baseline(arm)
            before = self.t.cell(base, s, q) if base else None
            return "recoverable" if before is not None and before.mean == 0 else "covered"
        trace = self.t.recoveries.get((arm, self.t.measured(arm, s), q, 0, 0))
        if trace and trace["covered_initial"] is False and trace["covered_final"]:
            return "recoverable"
        return "covered"

    def task(self, arm: str, law: str, s: Coalition, q: str) -> m.TaskResult:
        c = self.t.cell(arm, s, q)
        return m.TaskResult(
            task=q, score=self._score(c, arm), weight=frac(self.a.law_map[law][q]), observed=c.observed if c else None,
            planned=c.planned if c else None, alias_of_empty=self.t.arms[arm].alias_empty,
            lineage_handle=self.lineage(self.t.cell_key(arm, s, q)) if c else None,
            verification=self.t.meta["tasks"][q]["verification"],
            presentation=self._presentation(arm, s, q, c))

    def _destination(self, s: Coalition) -> m.Destination:
        return m.Destination(active=self.t.order(s), eligible=s in self.decisions, cost=sum(self.t.costs[i] for i in s))

    def _item(self, arm: str, law: str, s: Coalition, i: str, tasks: Sequence[str]) -> m.ItemRow:
        t = self.t
        there = s ^ {i}
        want = i not in s
        near = sorted((d for d in t.decisions if (i in d) == want and d != there), key=lambda d: len(d ^ s))[:8]
        back = t.key(s - {i})

        def delta(label: str) -> m.Metric:
            r = self.marginals.get((arm, label, back, i))
            if r is None:
                return m.Absent(status="unmeasured", reason="One side of this comparison was not measured.")
            return metric(r["delta"], self.kind(arm), "difference")
        return m.ItemRow(item=i, active=i in s, toggle=self._destination(there) if there in self.union else None,
                         replacements=[self._destination(d) for d in near], delta=delta(law), tasks={q: delta(q) for q in tasks})

    def impact(self, arm: str, law: str, s: Coalition, i: str, warnings: list[str]) -> m.Impact | None:
        t = self.t
        without = s - {i}
        r = self.marginals.get((arm, law, t.key(without), i))
        if r is None:
            lacking = [x for x in (without | {i}, without) if x not in self.union]
            warnings.append("The effect of " + i + " here is unavailable. Not measured: "
                            + "; ".join("{" + ", ".join(t.order(x)) + "}" for x in lacking) + ".")
            return None
        k = self.kind(arm)

        def share(name: str) -> str | None:
            return None if r.get(name) is None else frac(r[name])
        return m.Impact(**{"with": metric(r["score_with"], k)}, item=i, background=t.order(without),
                        without=metric(r["score_without"], k), delta=metric(r["delta"], k, "difference"),
                        with_eligible=without | {i} in self.decisions, without_eligible=without in self.decisions,
                        added_cost=r["added_cost"], task_variance=None if r.get("task_variance") is None else
                        metric(r["task_variance"], k, "variance"), mass_positive=share("mass_positive"),
                        mass_zero=share("mass_zero"), mass_negative=share("mass_negative"),
                        lineage_handle=self.lineage(r["lineage_key"]))

    def snapshot(self, q: m.SnapshotRequest) -> m.Snapshot:
        t = self.t
        arm, law = self.need(q.arm, t.arms, "condition"), self.need(q.law, self.a.law_map, "workload")
        s = self.coalition(q.active)
        if s not in self.union:
            raise StudioError(422, "NOT_MEASURED", NOT_MEASURED, "Choose a measured set, or plan a new experiment.",
                              {"active": t.order(s)})
        if q.inspected_item:
            self.need(q.inspected_item, t.ids, "memory")
        if q.focus_task:
            self.need(q.focus_task, t.tasks, "request")
        row = self.sets[arm, law, t.key(s)]
        stamp = digest([self.revision, self.a.id, arm, law, t.order(s), q.limit])[:16]
        at = cursor_in(q.task_cursor, stamp)
        page = t.tasks[at:at + q.limit]
        warnings: list[str] = []
        spec = t.arms[arm]
        if spec.alias_empty:
            warnings.append("Search ignores the selected memories in this condition.")
        if row["score"] is None:
            warnings.append("This set has missing observations, so its score is not reported.")
        shown = [*page, *([q.focus_task] if q.focus_task and q.focus_task not in page else [])]
        return m.Snapshot(
            analysis=self.item.handle, revision=self.revision, arm=arm, law=law, active=t.order(s), eligible=row["eligible"],
            cost=row["cost"], aggregate=metric(row["score"], spec.score_kind),
            replicate_se=None if row["replicate_se"] is None else metric(row["replicate_se"], spec.score_kind, "se"),
            winner=row["winner"], tie_count=row["tie_count"], estimate_label=row["label"],
            tasks=[self.task(arm, law, s, x) for x in page],
            focus=self.task(arm, law, s, q.focus_task) if q.focus_task else None,
            next_task_cursor=cursor_out(stamp, at + q.limit) if at + q.limit < len(t.tasks) else None,
            total_tasks=len(t.tasks), items=[self._item(arm, law, s, i, shown) for i in t.ids],
            impact=self.impact(arm, law, s, q.inspected_item, warnings) if q.inspected_item else None,
            lineage_handle=self.lineage(row["lineage_key"]), warnings=warnings)

    # ------------------------------------------------------------ tables

    def _value(self, name: str, row: dict[str, Any]) -> Any:
        v = row.get(name)
        kind = kind_of(name)
        if kind == "metric":
            how = row.get("score_kind") or (self.kind(row["arm"]) if row.get("arm") in self.t.arms else "graded_behavior")
            if v is None:
                return unavailable("Not reported for this row.") if row.get("status", "complete") == "complete" \
                    else metric(None, how)
            unit: Unit = SPREAD.get(name) or ("difference" if name in DIFFERENCES else "score")
            return metric(v, how, unit, sampled=row.get("method") == "monte_carlo" and name in ("credit", "value", "mc_se"))
        if v is None:
            return None
        if kind == "set":
            return list(v)
        if kind == "sets":
            return [list(x) for x in v]
        if kind == "json":
            return {str(k): frac(x) if isinstance(x, Fraction) else x for k, x in v.items()} if isinstance(v, dict) else v
        return frac(v) if isinstance(v, Fraction) else v

    def table(self, q: m.TableRequest) -> m.TablePage:
        cols = columns_of(q.table)
        kinds = {c.name: c.kind for c in cols}
        rows = self.a.tables.get(q.table, [])
        for f in q.filters:
            if f.column not in kinds or kinds[f.column] in ("metric", "json", "sets"):
                raise StudioError(422, "BAD_FILTER", f"The {q.table} table cannot be filtered by {f.column}.")
            rows = [r for r in rows if _match(r.get(f.column), f, self.t.ids)]
        if q.sort:
            name = q.sort.column
            if kinds.get(name) not in ("metric", "count", "text", "flag"):
                raise StudioError(422, "BAD_SORT", f"The {q.table} table cannot be sorted by {name}.")
            have = [r for r in rows if r.get(name) is not None]
            rows = sorted(have, key=_sort_key(name), reverse=q.sort.descending) + [r for r in rows if r.get(name) is None]
        stamp = digest([self.revision, self.a.id, q.table, [f.model_dump() for f in q.filters],
                        q.sort.model_dump() if q.sort else None])[:16]
        at = cursor_in(q.cursor, stamp)
        page = rows[at:at + q.limit]
        return m.TablePage(
            table=q.table, revision=self.revision, columns=cols, total=len(rows),
            rows=[m.TableRow(lineage_handle=self.lineage(r.get("lineage_key")),
                             values={c.name: _plain(self._value(c.name, r)) for c in cols}) for r in page],
            next_cursor=cursor_out(stamp, at + q.limit) if at + q.limit < len(rows) else None)

    # ------------------------------------------------------------ explanation

    def _text(self, x: str | None, kind: str, unit: Unit = "score", *, sampled: bool = False) -> m.Metric:
        """Numbers the SDK already rendered: fractions for exact kinds, decimals for behavior."""
        if x is None:
            return metric(None, kind)
        if BASIS.get(kind) in ("analytic", "evidence") and not sampled:
            return metric(Fraction(x), kind, unit)
        return metric(float(Fraction(x)), kind, unit, sampled=sampled)

    def _ledger(self, rows: list[dict[str, Any]], kind: str) -> list[m.LedgerRow]:
        return [m.LedgerRow(task=r["task"], mass=r["mass"], left=self._text(r["left"], kind), right=self._text(r["right"], kind),
                            difference=self._text(r["difference"], kind, "difference"),
                            weighted=self._text(r["weighted"], kind, "difference")) for r in rows]

    def explain(self, q: m.ExplainRequest) -> m.ExplanationView:
        self.need(q.arm, self.t.arms, "condition")
        x = dl.explain(self.a, target=q.target, arm=q.arm, task=q.task, law=q.law, versus=q.versus).to_json()
        k, mc = x["score_kind"], x["scope"] == "local_mc"
        sampling = x.get("sampling") or {}
        contrast = x.get("contrast")
        operands = []
        for o in x["operands"]:
            seen = o.get("evidence") or []
            operands.append(m.Operand(
                initial=o["initial"], value=self._text(o["value"], k), trials=len(o["trials"]) if "trials" in o else None,
                observations=len(set(o["observations"])) if "observations" in o else None, outcomes=o.get("outcomes"),
                example=evidence(seen[0], o["initial"]) if seen else None, lineage_handle=self.lineage(o["lineage_key"])))
        ses = sampling.get("conditional_mc_se") or {}
        return m.ExplanationView(
            arm=x["arm"], score_kind=k, scope=x["scope"], target=x["target"], background=x["background"], task=x["task"],
            law=x.get("law"), baseline=self._text(x["baseline"], k), target_score=self._text(x["target_score"], k),
            shapley=[m.Credit(item=i, value=self._text(v, k, "difference", sampled=mc),
                              mc_se=None if ses.get(i) is None else decimal(ses[i])) for i, v in x["shapley"].items()],
            interactions=[m.Interaction(index=r["index"], pair=r["pair"],
                                        value=self._text(r["value"], k, "difference", sampled=mc)) for r in x["interactions"]],
            operands=operands, efficiency_residual=self._text(x["efficiency_residual"], k, "difference"), complete=x["complete"],
            draws=sampling.get("draws"), pair_draws=sampling.get("pair_draws"), verification=x["verification"],
            ledger=self._ledger(x.get("task_ledger") or [], k),
            contrast=None if contrast is None else m.Contrast(
                left=contrast["left"], right=contrast["right"], total=self._text(contrast["total"], k, "difference"),
                ledger=self._ledger(contrast["task_ledger"], k)))

    # ------------------------------------------------------------ lineage

    def _lineage_kind(self, key: str) -> str:
        parts = key.split(":")
        return next((self.kind(p) for p in parts[1:3] if p in self.t.arms), "graded_behavior")

    def _trial(self, trial: str) -> m.TrialView:
        r = self.trials[trial]
        initial = json.loads(r["set_key"])
        at = (r["arm_id"], frozenset(initial), r["task_id"], r["repeat"], r["order_block"])
        return m.TrialView(arm=r["arm_id"], initial=initial, task=r["task_id"], repeat=r["repeat"], order_block=r["order_block"],
                           status=r["status"], failure=r["failure"], grade=r["grade"], attempts=r["attempts"],
                           score=metric(self.t.trial_scores.get(at), self.kind(r["arm_id"])),
                           shared=bool(r["observation_id"]) and r["users"] > 1,
                           retrieval=evidence(self.t.recoveries.get(at), initial))

    def follow(self, q: m.LineageRequest) -> m.LineageView:
        at = int(q.lineage_handle[1:])
        if at >= len(self.a.lineage):
            raise StudioError(404, "NOT_FOUND", "This calculation is not part of the analysis.")
        row = self.a.lineage[at]
        stamp = digest([self.revision, self.a.id, q.lineage_handle])[:16]
        start = cursor_in(q.cursor, stamp)
        pairs = list(zip(row["operands"], row["coefficients"], strict=True))
        out = []
        for key, weight in pairs[start:start + q.limit]:
            if key.startswith("trial:"):
                trial = self._trial(key[6:])
                out.append(m.LineageOperand(label="Trial", coefficient=weight, value=trial.score, lineage_handle=None,
                                            trial=trial))
                continue
            child = self.lineage_at.get(key)
            value = self._text(self.a.lineage[child]["value"], self._lineage_kind(key)) if child is not None \
                else unavailable("This link is not part of the analysis.")
            out.append(m.LineageOperand(label=describe(key), coefficient=weight, value=value, lineage_handle=self.lineage(key),
                                        trial=None))
        return m.LineageView(lineage_handle=q.lineage_handle, label=describe(row["id"]), formula=row["formula"],
                             value=self._text(row["value"], self._lineage_kind(row["id"])), operands=out, total=len(pairs),
                             next_cursor=cursor_out(stamp, start + q.limit) if start + q.limit < len(pairs) else None)


def describe(key: str) -> str:
    """Name an engine metric ID in words."""
    head, *rest = key.split(":")
    sets = [("{" + ", ".join(json.loads(r)) + "}") if r.startswith("[") else r for r in rest]
    words = {"U": "Request score", "J": "Weighted score", "add": "Effect of adding", "swap": "Swap", "pair": "Pair difference",
             "shapley": "Shapley credit", "sii": "Shapley interaction", "slot": "Budget marginal", "swapavg": "Average swap",
             "B": "Best fixed choice", "W": "Choose after request", "G": "Adaptation gain", "recovery": "Lookup difference"}
    return f"{words.get(head, head)}: {' · '.join(sets)}"


def _plain(v: Any) -> Any:
    return v.model_dump(by_alias=True) if isinstance(v, (m.Measured, m.Absent)) else v


def _match(v: Any, f: m.TableFilter, ids: tuple[str, ...]) -> bool:
    if f.op == "missing":
        return v is None
    if f.op == "contains":
        return isinstance(v, (list, tuple)) and f.value in v
    if isinstance(f.value, list):
        want = [i for i in ids if i in f.value]
        return v is not None and [i for i in ids if i in set(v)] == want and len(set(f.value)) == len(want)
    return type(v) is type(f.value) and v == f.value


def _sort_key(name: str) -> Callable[[dict[str, Any]], Any]:
    def key(r: dict[str, Any]) -> Any:
        v = r[name]
        return v if isinstance(v, (int, float, Fraction)) else str(v)
    return key


# ---------------------------------------------------------------- across studies

def compare(left: dl.Run, right: dl.Run, q: m.CompareRequest) -> m.CompareView:
    names: dict[str, Any] | None = {str(k): v for k, v in q.id_map.items()} if q.id_map else None
    out = dl.compare(left, right, require_parity=q.require_parity, id_map=names)
    kinds = {a.id: a.score_kind for a in left.plan.arms}

    def num(x: str, arm: str) -> m.Metric:
        exact = kinds[arm] != "graded_behavior"
        return metric(Fraction(x) if exact else float(Fraction(x)), kinds[arm])
    return m.CompareView(
        parity=out["parity"], first_mismatch=out.get("first_mismatch"), checks=out.get("checks", []),
        provenance_differs=out.get("provenance_differs"), origins=out.get("origins", {}),
        differing_axes=out.get("differing_axes", []), note=out.get("note", ""),
        best_values=[m.BestValue(arm=r["arm"], law=r["law"], left=num(r["left_best"], r["arm"]),
                                 right=num(r["right_best"], r["arm"]), left_winners=r["left_winners"],
                                 right_winners=r["right_winners"]) for r in out.get("best_values", [])])


def twins(a: dl.Run, b: dl.Run, q: m.TwinRequest) -> m.TwinView:
    if q.arm not in {x.id for x in a.plan.arms} & {x.id for x in b.plan.arms}:
        raise StudioError(422, "UNKNOWN_CONDITION", "Both runs need this condition.")
    out = twin_score(a, b, arm=q.arm, initial=q.initial)
    return m.TwinView(rows=[m.TwinRow(task=k, changed_answer=v["changed_answer"], both_correct=v["both_correct"])
                            for k, v in out.items()])


def aggregate(views: Sequence[View], q: m.AggregateRequest) -> m.AggregateView:
    for v in views:
        v.need(q.law, v.a.law_map, "workload")
        for method in (q.treatment, q.baseline):
            v.need(method.arm, v.t.arms, "condition")
            v.coalition(method.active)
    out = dl.aggregate([v.a for v in views], treatment=(q.treatment.arm, q.treatment.active),
                       baseline=(q.baseline.arm, q.baseline.active), law=q.law)
    kinds = {v.kind(x.arm) for v in views for x in (q.treatment, q.baseline)}
    kind = "graded_behavior" if "graded_behavior" in kinds else sorted(kinds)[0]

    def num(x: str) -> m.Metric:
        return metric(Fraction(x) if kind != "graded_behavior" else float(Fraction(x)), kind, "difference")

    def spread(x: float | None) -> m.Metric:
        return unavailable("Needs at least two independent groups.") if x is None else metric(x, kind, "se")
    return m.AggregateView(
        population=out["population"], weighting=out["weighting"], mean=num(out["mean"]),
        independent_groups=out["independent_groups"],
        histories=[m.HistoryRow(case=r["case"], group=r["group"], split=r["split"], difference=num(r["difference"]))
                   for r in out["histories"]],
        group_differences={k: num(x) for k, x in out["group_differences"].items()}, sd=spread(out["sd"]), se=spread(out["se"]),
        bootstrap=None if out["bootstrap_95"] is None else [decimal(x) for x in out["bootstrap_95"]], notes=out["notes"])


__all__ = ["View", "aggregate", "compare", "describe", "metric", "twins"]
