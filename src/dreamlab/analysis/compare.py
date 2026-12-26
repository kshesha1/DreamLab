"""Parity between construction paths, ordinary comparisons and aggregation over histories."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..engine.runner import Run
from ..errors import DreamLabError
from ..schema.canonical import diff_paths, frac
from .games import EMPTY
from .optimize import argmax, restrict
from .pipeline import Analysis, analyze_run
from .table import load_table
from .uncertainty import group_summary


def _align(left: Mapping[str, Any], right: Mapping[str, Any], label: str) -> tuple[dict[str, str] | None, str | None]:
    """One-to-one ID mapping by content. Ambiguity falls back to identical IDs."""
    if len(left) != len(right):
        return None, f"{label}: {len(left)} versus {len(right)} records"
    if all(left.get(k) == right.get(k) for k in left):
        return {k: k for k in left}, None
    pool: dict[Any, list[str]] = {}
    for k, v in right.items():
        pool.setdefault(v, []).append(k)
    out: dict[str, str] = {}
    for k, v in left.items():
        options = pool.get(v, [])
        if not options:
            return None, f"{label}: no counterpart for {k}"
        choice = k if k in options else options[0]
        options.remove(choice)
        out[k] = choice
    return out, None


def parity(left: Run, right: Run, id_map: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Compare content, keys, laws and outcomes. Origins and source hashes are expected to differ."""
    a, b = left.plan.data, right.plan.data
    ca, cb = a["case"], b["case"]
    checks: list[str] = []

    def result(problem: str | None) -> dict[str, Any]:
        return {"parity": problem is None, "first_mismatch": problem, "checks": checks,
                "origins": {"left": sorted({t["origin"] for t in ca["tasks"].values()}),
                            "right": sorted({t["origin"] for t in cb["tasks"].values()})},
                "provenance_differs": ca["provenance_digest"] != cb["provenance_digest"]}

    if ca["budget"] != cb["budget"]:
        return result("budget differs")
    checks.append("budget")
    given = id_map or {}
    memories, why = (dict(given["memories"]), None) if "memories" in given else _align(
        ca["memory_digests"], cb["memory_digests"], "candidate content")
    if memories is None:
        return result(why)
    if set(memories) != set(ca["ids"]) or set(memories.values()) != set(cb["ids"]) or any(
            ca["memory_digests"][x] != cb["memory_digests"][y] for x, y in memories.items()):
        return result("candidate content differs under the ID mapping")
    checks.append("candidate text, role and cost")
    tasks, why = (dict(given["tasks"]), None) if "tasks" in given else _align(
        {k: v["payload_digest"] for k, v in ca["tasks"].items()},
        {k: v["payload_digest"] for k, v in cb["tasks"].items()}, "task payload")
    if tasks is None:
        return result(why)
    if set(tasks) != set(ca["tasks"]) or set(tasks.values()) != set(cb["tasks"]):
        return result("task mapping is not one-to-one")
    for x, y in tasks.items():
        s, t = ca["tasks"][x], cb["tasks"][y]
        for name, text in (("payload_digest", "payload"), ("answer_digest", "answer key")):
            if s[name] != t[name]:
                return result(f"task {x}: {text} differs")
        mapped = None if s["supports"] is None else sorted(sorted(memories[m] for m in row) for row in s["supports"])
        other = None if t["supports"] is None else sorted(sorted(row) for row in t["supports"])
        if mapped != other:
            return result(f"task {x}: support sets differ")
    checks += ["task payloads", "answer keys", "support sets"]
    laws_a = {w["id"]: {tasks[q]: p for q, p in w["weights"].items()} for w in ca["laws"]}
    laws_b = {w["id"]: w["weights"] for w in cb["laws"]}
    if laws_a != laws_b and sorted(map(repr, (sorted(x.items()) for x in laws_a.values()))) != \
            sorted(map(repr, (sorted(x.items()) for x in laws_b.values()))):
        return result("workload laws differ")
    checks.append("workload laws")
    arms_a = {x["id"]: x["fingerprint"] for x in a["arms"]}
    arms_b = {x["id"]: x["fingerprint"] for x in b["arms"]}
    if arms_a != arms_b or a["design_digest"] != b["design_digest"]:
        return result("designs differ: " + ", ".join(diff_paths(a["design"], b["design"])[:5]))
    checks.append("design")
    ta, tb = load_table(left), load_table(right)
    if len(ta.trial_scores) != len(tb.trial_scores):
        return result("runs have different numbers of completed outcomes")
    for (arm, s, q, r, k), x in ta.trial_scores.items():
        y = tb.trial_scores.get((arm, frozenset(memories[m] for m in s), tasks[q], r, k))
        if x != y:
            return result(f"outcome differs at arm {arm}, set {ta.key(s)}, task {q}")
    checks.append(f"{len(ta.trial_scores)} intervention outcomes")
    return result(None)


def ordinary(left: Run, right: Run) -> dict[str, Any]:
    """Side-by-side values with every differing axis stated first."""
    a, b = left.plan.data, right.plan.data
    axes = [f"case: {p[2:]}" for p in diff_paths({k: a["case"][k] for k in (
        "semantic_digest", "budget", "group_id", "split", "laws")}, {k: b["case"][k] for k in (
            "semantic_digest", "budget", "group_id", "split", "laws")})]
    axes += [f"design: {p[2:]}" for p in diff_paths(a["design"], b["design"])]
    out = []
    x, y = analyze_run(left), analyze_run(right)
    for arm in x.table.arms:
        if arm in y.table.arms:
            for law in x.laws:
                if (arm, law.id) in y.games:
                    try:
                        u = argmax(restrict(x.games[arm, law.id], x.table.decisions))
                        w = argmax(restrict(y.games[arm, law.id], y.table.decisions))
                    except DreamLabError:
                        continue
                    out.append({"arm": arm, "law": law.id, "left_best": frac(u[0]), "right_best": frac(w[0]),
                                "left_winners": [x.table.order(s) for s in u[1]],
                                "right_winners": [y.table.order(s) for s in w[1]]})
    return {"parity": None, "differing_axes": axes, "best_values": out,
            "matched": not axes, "note": "Differences reflect every listed axis together."}


def aggregate(analyses: Sequence[Analysis], *, treatment: tuple[str, Sequence[str]],
              baseline: tuple[str, Sequence[str]], law: str, seed: int = 17) -> dict[str, Any]:
    """Paired comparison with one weight per independent parent group."""
    rows = []
    seen: set[str] = set()
    for a in analyses:
        meta = a.table.meta
        if meta["semantic_digest"] in seen:
            raise DreamLabError("INCOMPLETE_GRID", "the same history was supplied twice", stage="aggregate",
                                object_id=meta["case_id"], remedy="Pass one run per distinct case.")
        seen.add(meta["semantic_digest"])
        values = []
        for arm, s in (treatment, baseline):
            v = a.games.get((arm, law), {})
            key = frozenset(s) if s else EMPTY
            if key not in v:
                raise DreamLabError("MISSING_OPERAND", "a matched method is unmeasured in one history",
                                    stage="aggregate", object_id=meta["case_id"], details={"arm": arm, "set": list(s)})
            values.append(v[key])
        rows.append((meta["group_id"], values[0] - values[1], meta["case_id"], meta["split"]))
    out = group_summary([(r[0], r[1]) for r in rows], seed=seed)
    return {"population": "supplied histories only", "weighting": "equal per independent group after averaging siblings",
            "law": law, "treatment": {"arm": treatment[0], "set": list(treatment[1])},
            "baseline": {"arm": baseline[0], "set": list(baseline[1])}, "independent_groups": len(out.groups),
            "histories": [{"case": c, "group": g, "split": sp, "difference": frac(d)} for g, d, c, sp in rows],
            "group_differences": {k: frac(x) for k, x in out.groups.items()}, "mean": frac(out.mean), "sd": out.sd,
            "se": out.se, "bootstrap_95": None if out.interval is None else list(out.interval),
            "bootstrap": {"resamples": 2000, "seed": seed, "quantiles": "linear interpolation at (n-1)p"},
            "notes": list(out.notes)}


def twin_score(original: Run, changed: Run, *, arm: str, initial: Sequence[str]) -> dict[str, Any]:
    """A twin counts only when both independently executed answers are correct."""
    a, b = load_table(original), load_table(changed)
    if a.meta["group_id"] != b.meta["group_id"] or a.meta["semantic_digest"] == b.meta["semantic_digest"]:
        raise DreamLabError("SCHEMA_INVALID", "twins must share a group and differ in content", stage="compare")
    s = frozenset(initial)
    out: dict[str, Any] = {}
    for q in a.tasks:
        x, y = a.cell(arm, s, q), b.cell(arm, s, q)
        if x is None or y is None or x.mean is None or y.mean is None:
            raise DreamLabError("MISSING_OPERAND", "a twin observation is missing", stage="compare", object_id=q)
        out[q] = {"changed_answer": a.meta["tasks"][q]["answer_digest"] != b.meta["tasks"][q]["answer_digest"],
                  "both_correct": x.mean == 1 and y.mean == 1}
    return out
