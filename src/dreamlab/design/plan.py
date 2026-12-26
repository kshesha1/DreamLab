"""Dry-run planning. No search, generation, grading or reader call happens here."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations
from math import comb
from typing import Any

from ..errors import DreamLabError
from ..freeze import FrozenCase
from ..providers.core import Provider
from ..readers.base import RENDERER_VERSION, AdapterSpec, Registry, default_registry, render
from ..readers.model import model_spec, reader_request
from ..recovery.lexical import LEXICAL_KINDS, policy_digest
from ..schema.canonical import canonical_bytes, derive_seed, digest, text_digest, write_json
from ..schema.records import Arm, Design, Limits
from .coalitions import (
    Set,
    closure,
    draw_pair_backgrounds,
    draw_permutations,
    feasible_sets,
    is_feasible,
    set_order,
    subsets,
    too_large,
)

PLAN_SCHEMA = "dreamlab.plan/1"
IDEAL = ("ideal_one", "ideal_all")


@dataclass(frozen=True)
class PlannedArm:
    id: str
    reader: str
    reader_revision: str
    recovery: dict[str, Any]
    score_kind: str
    evidence_type: str
    deterministic: bool
    external: bool
    bound: bool
    repeats: int
    blocks: int
    final_limit: int
    renderer: str
    provider: str | None
    provider_digest: str | None
    max_retries: int
    max_context_tokens: int | None
    alias_empty: bool
    fingerprint: str

    @property
    def analytic(self) -> bool:
        return self.score_kind == "analytic_coverage"

    def dump(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class Trial:
    trial_id: str
    arm: str
    set: Set
    task: str
    repeat: int
    block: int
    position: int
    seed: int


@dataclass(frozen=True)
class Plan:
    data: dict[str, Any]
    trials: tuple[Trial, ...]
    arms: tuple[PlannedArm, ...]
    case: FrozenCase | None = field(default=None, repr=False)
    design: Design | None = field(default=None, repr=False)
    registry: Registry | None = field(default=None, repr=False)

    @property
    def digest(self) -> str:
        return str(self.data["plan_digest"])

    @property
    def logical_observations(self) -> int:
        return len(self.trials)

    @property
    def summary(self) -> dict[str, Any]:
        return dict(self.data["summary"])

    def save(self, path: Any) -> None:
        write_json(path, self.data)


def _reject(code: str, message: str, obj: str | None = None, details: Any = None, remedy: str = "") -> DreamLabError:
    return DreamLabError(code, message, stage="plan", object_id=obj, details=details, remedy=remedy)


def case_meta(case: FrozenCase) -> dict[str, Any]:
    """Evaluator metadata an analysis needs. Digests stand in for all text, answers and requests."""
    meta = case.metadata
    return {
        "case_id": case.case.case_id, "group_id": case.case.group_id, "split": case.case.split,
        "semantic_digest": case.semantic_digest, "manifest_digest": case.manifest["manifest_digest"],
        "laws_digest": case.manifest["laws_digest"], "provenance_digest": case.manifest["provenance_digest"],
        "budget": case.budget.dump(), "ids": list(case.ids), "costs": case.costs,
        "memory_digests": {m.id: digest([m.text, m.role, m.cost]) for m in case.memories},
        "tasks": {t.id: {
            "request_digest": text_digest(t.request),
            "payload_digest": digest({k: v for k, v in t.dump().items() if k != "id"}),
            "answer_digest": digest([case.keys[t.id].dump()["answer"], case.keys[t.id].tolerances or {}]),
            "supports": case.keys[t.id].dump()["supports"],
            "origin": meta.tasks[t.id].origin, "verification": meta.tasks[t.id].verification,
        } for t in case.tasks},
        "task_order": [t.id for t in case.tasks],
        "laws": [w.dump() for w in case.laws],
        "single_task": meta.single_task or len(case.tasks) < 2, "coverage_problem": case.coverage_problem(),
        "construction": {"builder": meta.builder_version, "calls": meta.construction_calls,
                         "usage": meta.construction_usage, "provider": meta.provider,
                         "warnings": len(meta.warnings), "assumptions": list(meta.assumptions),
                         "exclusions": len(meta.exclusions), "reviews": len(meta.reviews),
                         "post_generation_edit": meta.post_generation_edit}}


def resolve_arm(arm: Arm, case: FrozenCase, design: Design, registry: Registry) -> PlannedArm:
    kind = arm.recovery.kind
    custom = registry.retrievers.get(kind)
    if kind not in ("none", *IDEAL, *LEXICAL_KINDS) and custom is None:
        raise _reject("INCOMPATIBLE_ARM", "unknown recovery kind", arm.id, remedy="Register the retriever ID.")
    provider: Provider | None = None
    if arm.reader == "coverage":
        problem = case.coverage_problem()
        if problem:
            raise _reject("UNKNOWN_SUPPORT", f"privileged coverage is unavailable: {problem}", arm.id,
                          remedy="Review the support labels, or use a behavioral reader.")
        if arm.repeats != 1:
            raise _reject("INCOMPATIBLE_ARM", "deterministic coverage arms take exactly one repeat", arm.id)
        analytic = kind in ("none", *IDEAL)
        spec = AdapterSpec("coverage", "coverage/1", True)
        score_kind = "analytic_coverage" if analytic else "evidence_coverage"
        evidence = "analytic_coverage"
    else:
        if kind in IDEAL:
            raise _reject("INCOMPATIBLE_ARM", "ideal recovery is privileged and coverage-only", arm.id,
                          remedy="Use none or a lexical policy with behavioral readers.")
        if arm.reader == "model":
            if not arm.provider:
                raise _reject("INCOMPATIBLE_ARM", "a model reader must name a provider", arm.id)
            provider = registry.providers.get(arm.provider)
            spec = model_spec(provider) if provider else AdapterSpec("model", "model/1:unbound", False, True)
        elif arm.reader in registry.readers:
            spec = registry.readers[arm.reader].spec
        else:
            raise _reject("INCOMPATIBLE_ARM", "reader is not registered", arm.id, remedy="Register the adapter.")
        score_kind = "graded_behavior"
        evidence = "deterministic_reader" if spec.deterministic else "adapter_reader"
        if arm.reader == "model":
            origin = provider.origin if provider else "live"
            evidence = {"live": "model_reader", "recorded": "recorded_reader"}.get(origin, "synthetic_reader")
            if provider and provider.config.transport == "recorded" and arm.repeats > 1 \
                    and not provider.config.seed_supported:
                raise _reject("INCOMPATIBLE_ARM", "a transcript replays one answer per request, so repeats would not "
                              "be independent", arm.id, remedy="Use one repeat, or a live provider.")
    if (spec.external or arm.reader == "model") and arm.max_context_tokens is None:
        raise _reject("CONTEXT_OVERFLOW", "provider arms require max_context_tokens", arm.id,
                      remedy="Declare the reader's enforced context limit.")
    blocks = 1
    if score_kind == "graded_behavior" and design.ordering == "balanced":
        blocks = design.order_blocks or len(case.ids)
        if blocks % len(case.ids):
            raise _reject("INCOMPATIBLE_ARM", "order_blocks must be a multiple of the candidate count", arm.id)
    recovery = {k: v for k, v in arm.recovery.dump().items() if kind in LEXICAL_KINDS or custom or k != "max_queries"}
    final_limit = case.budget.limit if arm.final_limit is None else arm.final_limit
    recovery["policy_digest"] = custom[0].revision if custom else policy_digest(kind, arm.recovery.dump())
    physical = {"reader": spec.id, "revision": spec.revision, "prompt": spec.prompt_version, "recovery": recovery,
                "final_limit": final_limit, "renderer": f"{RENDERER_VERSION}:{arm.renderer}",
                "max_context_tokens": arm.max_context_tokens, "ordering": design.ordering}
    return PlannedArm(
        id=arm.id, reader=arm.reader, reader_revision=spec.revision, recovery=recovery, score_kind=score_kind,
        evidence_type=evidence, deterministic=spec.deterministic, external=spec.external,
        bound=arm.reader != "model" or provider is not None, repeats=arm.repeats, blocks=blocks,
        final_limit=final_limit, renderer=arm.renderer, provider=arm.provider,
        provider_digest=provider.digest if provider else None, max_retries=arm.max_retries if spec.external else 0,
        max_context_tokens=arm.max_context_tokens, alias_empty=kind == "lexical_only",
        fingerprint=digest(physical))


def build_family(case: FrozenCase, design: Design, cap: int) -> dict[str, Any]:
    c = design.coalitions
    ids, costs, budget = case.ids, case.costs, case.budget
    pos = {m: i for i, m in enumerate(ids)}
    order = set_order(ids)

    def canon(s: tuple[str, ...], label: str) -> Set:
        if len(set(s)) != len(s) or set(s) - set(ids):
            raise _reject("SCHEMA_INVALID", f"{label} has repeated or undeclared memory IDs")
        return tuple(sorted(s, key=pos.__getitem__))

    explain = c.explain or {"decisions": "off", "downward": "each_feasible", "full_game": "each_feasible"}.get(
        c.mode, "targets")
    targets = list(dict.fromkeys(canon(t, "target") for t in c.targets))
    compare = list(dict.fromkeys(canon(t, "compare set") for t in c.compare_sets))
    background = canon(c.background, "background")
    if c.mode in ("targets", "sampled") and not targets:
        raise _reject("SCHEMA_INVALID", f"mode {c.mode} must name its targets")
    if background and (explain != "targets" or any(set(background) & set(t) for t in targets)):
        raise _reject("SCHEMA_INVALID", "a background needs explicit targets that are disjoint from it")
    if any(not is_feasible(s, costs, budget) for s in compare):
        raise _reject("INFEASIBLE_BUDGET", "every comparison set must satisfy the budget")
    if c.mode != "full_game" and any(not is_feasible((*t, *background), costs, budget) for t in targets):
        raise _reject("INFEASIBLE_BUDGET", "every explained decision, with its background, must satisfy the budget",
                      remedy="Use mode full_game for a diagnostic target outside the budget.")

    draws: dict[str, Any] = {"permutations": [], "pairs": []}
    decisions: list[Set]
    if c.mode in ("decisions", "downward", "full_game"):
        if c.mode == "full_game" and 2 ** len(ids) > cap:
            raise too_large(2 ** len(ids), cap)
        if c.mode == "downward" and budget.unit == "items":
            need = sum(comb(len(ids), j) for j in range(min(len(ids), budget.limit) + 1))
            if need > cap:
                raise too_large(need, cap)
        decisions = feasible_sets(ids, costs, budget, cap)
        union = decisions if c.mode == "decisions" else \
            closure(decisions, ids, cap) if c.mode == "downward" else closure([ids], ids, cap)
    else:
        full = [canon((*t, *background), "target") for t in targets]
        decisions = sorted(set(full) | set(compare), key=order)
        if c.mode == "targets":
            union = sorted(set(closure(targets, ids, cap, background)) | set(decisions), key=order)
        else:
            sets: set[Set] = set(decisions) | {background}
            pair_list = c.pairs if isinstance(c.pairs, tuple) else None
            for t in targets:
                pairs = list(combinations(t, 2)) if c.pairs is True else \
                    [canon(p, "pair") for p in pair_list or () if set(p) <= set(t)]
                if c.pairs is True and len(t) > 12:
                    raise _reject("SCHEMA_INVALID", "large sampled targets need an explicit pair list")
                if len(t) * c.permutations > cap * 64:
                    raise too_large(len(t) * c.permutations, cap)
                for k, perm in enumerate(draw_permutations(t, c.permutations,
                                                           derive_seed(design.seed, "permutation", t))):
                    draws["permutations"].append({"id": f"p{k}", "target": list(t), "order": list(perm)})
                    sets |= {canon((*background, *perm[:j]), "path") for j in range(len(perm) + 1)}
                for pair in pairs:
                    i, j = pair
                    for k, bg in enumerate(draw_pair_backgrounds(t, (i, j), c.pair_draws,
                                                                 derive_seed(design.seed, "pair", t, pair))):
                        draws["pairs"].append({"id": f"b{k}", "target": list(t), "pair": [i, j],
                                               "background": list(bg)})
                        base = (*background, *bg)
                        sets |= {canon(s, "pair operand") for s in (base, (*base, i), (*base, j), (*base, i, j))}
                if len(sets) > cap:
                    raise too_large(f"more than {cap}", cap)
            union = sorted(sets, key=order)
    have = set(union)
    explained = [] if explain == "off" else targets if explain == "targets" else \
        [*decisions, *(t for t in targets if t not in set(decisions))]
    if explain == "targets" and not targets:
        raise _reject("SCHEMA_INVALID", "explain=targets needs targets")
    if c.mode != "sampled":
        for t in explained:
            missing = 2 ** len(t) - sum(canon((*background, *s), "target") in have for s in subsets_capped(t))
            if missing:
                raise _reject("MISSING_OPERAND", "a requested explanation lacks its subset controls",
                              details={"target": list(t), "missing_sets": missing},
                              remedy='Use mode "downward" or "targets".')
    pairs_out: Any = c.pairs
    if isinstance(c.pairs, tuple):
        pairs_out = [list(canon(p, "pair")) for p in c.pairs]
        for i, j in pairs_out:
            if c.mode != "sampled" and not any(
                    i not in s and j not in s and {canon((*s, i), "p"), canon((*s, j), "p"),
                                                   canon((*s, i, j), "p")} <= have for s in union):
                raise _reject("MISSING_OPERAND", "a requested pair has no complete four-cell background",
                              details={"pair": [i, j]}, remedy='Use mode "downward".')
    supplied = {}
    for name, s in design.supplied.items():
        row = canon(s, "supplied decision")
        if row not in have or not is_feasible(row, costs, budget):
            raise _reject("INFEASIBLE_BUDGET", "a supplied decision is infeasible or unmeasured", name)
        supplied[name] = list(row)
    full_f = c.mode in ("decisions", "downward", "full_game")
    return {"mode": c.mode, "explain": explain, "pairs": pairs_out, "background": list(background),
            "decisions": [list(s) for s in decisions], "diagnostics": [list(s) for s in union
                                                                      if s not in set(decisions)],
            "union": [list(s) for s in union], "targets": [list(t) for t in explained],
            "complete_decisions": full_f, "draws": draws, "supplied": supplied,
            "permutations": c.permutations, "pair_draws": c.pair_draws}


def subsets_capped(t: Set) -> Any:
    if len(t) > 20:
        raise too_large(f"2^{len(t)}", 2 ** 20)
    return subsets(t)


def _context_bound(arm: PlannedArm, case: FrozenCase, provider: Provider) -> int:
    """Upper bound on tokens for the largest possible request. One token spans at least one byte."""
    texts = {m.id: m.text for m in case.memories}
    size = {m: len(canonical_bytes(t)) for m, t in texts.items()}
    biggest = sorted(texts, key=lambda m: -size[m])
    chosen = biggest[:arm.final_limit] if case.budget.unit == "items" else biggest
    worst = 0
    for t in case.tasks:
        view = render(t, chosen, texts, case.ids, arm.renderer, max(arm.final_limit, len(chosen)))
        worst = max(worst, len(provider.transport.wire(reader_request(provider, view, 2 ** 63))))
    return worst + provider.config.max_output_tokens


def tighten(design: Design, max_cells: int | None = None, max_remote_calls: int | None = None,
            max_cost_usd: str | None = None) -> Design:
    """Invocation limits may only be lower than the design's."""
    old = design.limits
    new = Limits(max_cells=max_cells or old.max_cells,
                 max_remote_calls=old.max_remote_calls if max_remote_calls is None else max_remote_calls,
                 max_cost_usd=max_cost_usd or old.max_cost_usd)
    if new.max_cells > old.max_cells or new.max_remote_calls > old.max_remote_calls \
            or Decimal(new.max_cost_usd) > Decimal(old.max_cost_usd):
        raise _reject("LIMIT_REACHED", "invocation limits may only lower the design limits",
                      remedy="Write a new design with higher ceilings.")
    return design.model_copy(update={"limits": new})


def make_plan(case: FrozenCase, design: Design, registry: Registry | None = None) -> Plan:
    registry = registry or default_registry()
    arms = [resolve_arm(a, case, design, registry) for a in design.arms]
    limits = design.limits
    n_tasks = len(case.tasks)
    per_set = sum(n_tasks * a.repeats * a.blocks for a in arms if not a.alias_empty)
    fixed = sum(n_tasks * a.repeats * a.blocks for a in arms if a.alias_empty)
    cap = (limits.max_cells - fixed) // per_set if per_set else limits.max_cells
    if cap < 1:
        raise too_large("at least 1", max(cap, 0))
    family = build_family(case, design, cap)
    union = [tuple(s) for s in family["union"]]
    costs = case.costs
    top = max(sum(costs[m] for m in s) for s in union)
    for a in arms:
        if not a.analytic and not a.alias_empty and top > a.final_limit:
            raise _reject("INCOMPATIBLE_ARM", "a planned initial set exceeds this arm's final capacity", a.id,
                          details={"largest_initial": top, "final_limit": a.final_limit},
                          remedy="Declare a diagnostic final_limit in a separate arm, or use virtual coverage.")

    rows: list[tuple[str, tuple[Any, ...]]] = []
    for a in arms:
        for s in [()] if a.alias_empty else union:
            for t in case.tasks:
                for r in range(a.repeats):
                    for b in range(a.blocks):
                        key = (a.id, list(s), t.id, r, b)
                        rows.append((digest([case.semantic_digest, a.fingerprint, key])[:32], key))
    # Hash order gives a seeded traversal that is stable across Python versions.
    ranked = sorted(rows, key=lambda x: (digest([design.seed, "traversal", x[0]]), x[0]))
    trials = tuple(Trial(tid, k[0], tuple(k[1]), k[2], k[3], k[4], position,
                         derive_seed(design.seed, "reader", case.semantic_digest, k[2], k[4], k[3]))
                   for position, (tid, k) in enumerate(ranked))

    per_arm = {}
    calls_bound = 0
    cost_bound: Decimal | None = Decimal(0)
    for a in arms:
        cells = sum(1 for t in trials if t.arm == a.id)
        info: dict[str, Any] = {"cells": cells, "score_kind": a.score_kind, "reader": a.reader,
                                "recovery": a.recovery["kind"], "repeats": a.repeats, "order_blocks": a.blocks,
                                "reader_invocations": cells if a.score_kind == "graded_behavior" else 0,
                                "retrieval_calls": cells if a.recovery["kind"] not in ("none", *IDEAL) else 0,
                                "external_calls_upper_bound": 0}
        if a.external:
            calls = cells * (1 + a.max_retries)
            calls_bound += calls
            info["external_calls_upper_bound"] = calls
            provider = registry.providers.get(a.provider) if a.provider else None
            price = provider.max_call_cost() if provider else None
            cost_bound = None if price is None or cost_bound is None else cost_bound + price * calls
            info["price_known"] = price is not None
        if a.provider and registry.providers.get(a.provider):
            bound = _context_bound(a, case, registry.providers[a.provider])
            info["context_tokens_upper_bound"] = bound
            if a.max_context_tokens is not None and bound > a.max_context_tokens:
                raise _reject("CONTEXT_OVERFLOW", "the largest rendered request may exceed the context limit", a.id,
                              details={"upper_bound": bound, "limit": a.max_context_tokens})
        per_arm[a.id] = info
    if calls_bound > limits.max_remote_calls:
        raise _reject("PLAN_TOO_LARGE", "external calls, including retries, exceed max_remote_calls",
                      details={"required": calls_bound, "allowed": limits.max_remote_calls},
                      remedy="Declare a sufficient positive cap, lower max_retries, or shrink the design.")
    if cost_bound is not None and cost_bound > Decimal(limits.max_cost_usd):
        raise _reject("PLAN_TOO_LARGE", "the cost upper bound exceeds max_cost_usd",
                      details={"required_usd": str(cost_bound), "allowed_usd": limits.max_cost_usd})
    meta = case_meta(case)
    counts = {"decisions": len(family["decisions"]), "diagnostics": len(family["diagnostics"]),
              "distinct_sets": len(union), "tasks": n_tasks, "logical_observations": len(trials),
              "analytic": sum(v["cells"] for v in per_arm.values() if v["score_kind"] == "analytic_coverage"),
              "reader_calls": sum(v["reader_invocations"] for v in per_arm.values()),
              "retrieval_calls": sum(v["retrieval_calls"] for v in per_arm.values()),
              "external_calls_upper_bound": calls_bound,
              "cost_usd_upper_bound": None if cost_bound is None else str(cost_bound)}
    summary = {"case": meta["case_id"], "split": meta["split"], "budget": meta["budget"], "mode": family["mode"],
               "task_origins": {t: v["origin"] for t, v in meta["tasks"].items()},
               "verification": {t: v["verification"] for t, v in meta["tasks"].items()},
               "laws": [{"id": w["id"], "origin": w["origin"], "weights": w["weights"]} for w in meta["laws"]],
               "construction_calls": meta["construction"]["calls"], "counts": counts, "arms": per_arm,
               "limits": limits.dump()}
    data: dict[str, Any] = {
        "schema": PLAN_SCHEMA, "case": meta, "design": design.dump(), "design_digest": digest(design.dump()),
        "arms": [a.dump() for a in arms], "family": family, "summary": summary,
        "trials": [[t.trial_id, t.arm, list(t.set), t.task, t.repeat, t.block, t.position, t.seed] for t in trials]}
    data["plan_digest"] = digest(data)
    return Plan(data, trials, tuple(arms), case, design, registry)


def plan_from_data(data: Mapping[str, Any]) -> Plan:
    body = {k: v for k, v in data.items() if k != "plan_digest"}
    if data.get("schema") != PLAN_SCHEMA or digest(body) != data.get("plan_digest"):
        raise DreamLabError("HASH_MISMATCH", "plan is unsupported or was changed", stage="load")
    return Plan(dict(data), tuple(Trial(r[0], r[1], tuple(r[2]), *r[3:]) for r in data["trials"]),
                tuple(PlannedArm(**a) for a in data["arms"]))


__all__ = ["Plan", "PlannedArm", "Trial", "make_plan", "plan_from_data", "tighten"]
