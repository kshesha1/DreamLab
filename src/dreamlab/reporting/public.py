"""Shareable export built from renamed records, never by editing private files."""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..analysis.games import Coalition
from ..analysis.pipeline import Analysis, analyze_table
from ..analysis.table import PayoffTable
from ..design.plan import Plan
from ..engine.runner import Run
from ..errors import DreamLabError
from ..recovery.lexical import LEXICAL_KINDS
from ..schema.canonical import write_bytes, write_json
from ..schema.records import Law, parse_record

WITHHELD = "withheld"
_READERS = {"coverage", "assignment", "ledger", "model"}
_KINDS = {"none", "ideal_one", "ideal_all", *LEXICAL_KINDS}


def _names(prefix: str, items: Any) -> dict[str, str]:
    return {x: f"{prefix}{i:02d}" for i, x in enumerate(items, 1)}


def _public_law(w: Law, name: str, task: dict[str, str]) -> Law:
    """Keep the origin and arithmetic. Withhold an empirical law's private source fields."""
    body: dict[str, Any] = {"id": name, "origin": w.origin, "weights": {task[q]: p for q, p in w.weights.items()}}
    if w.origin == "empirical":
        body.update(source=WITHHELD, window=WITHHELD, mapping=WITHHELD, denominator=w.denominator,
                    counts={task[q]: c for q, c in (w.counts or {}).items()})
    return parse_record(Law, body, stage="export")


def export_public(a: Analysis, out: Path, *, synthetic: bool = False) -> Path:
    """Write a content-free report with positional labels in place of every author-chosen name."""
    from .writers import write_analysis
    out = Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise DreamLabError("DESTINATION_CONFLICT", "export destination is not empty", stage="export",
                            remedy="Choose a new directory.")
    t = a.table
    mem, task = _names("k", t.ids), _names("t", t.tasks)
    arm, law = _names("a", t.arms), _names("w", [w.id for w in a.laws])
    supplied = _names("s", t.family["supplied"])

    def rename(s: Coalition) -> Coalition:
        return frozenset(mem[m] for m in s)

    def row(s: Any) -> list[str]:
        return [mem[m] for m in s]

    meta = t.meta
    laws = tuple(_public_law(w, law[w.id], task) for w in a.laws)
    case = {
        "case_id": "case01", "group_id": WITHHELD, "split": meta["split"], "semantic_digest": WITHHELD,
        "manifest_digest": WITHHELD, "laws_digest": WITHHELD, "provenance_digest": WITHHELD, "budget": meta["budget"],
        "ids": row(t.ids), "costs": {mem[m]: c for m, c in t.costs.items()}, "memory_digests": {},
        "tasks": {task[q]: {"supports": None if x["supports"] is None else [row(s) for s in x["supports"]],
                            "origin": x["origin"], "verification": x["verification"]} for q, x in meta["tasks"].items()},
        "task_order": [task[q] for q in t.tasks], "laws": [w.dump() for w in laws], "single_task": meta["single_task"],
        "coverage_problem": "withheld" if meta["coverage_problem"] else None,
        "construction": {"builder": meta["construction"]["builder"], "calls": meta["construction"]["calls"],
                         "usage": meta["construction"]["usage"], "provider": None, "exclusions":
                         meta["construction"]["exclusions"], "reviews": meta["construction"]["reviews"]}}
    f = copy.deepcopy(t.family)
    f.update({k: [row(s) for s in f[k]] for k in ("decisions", "diagnostics", "union", "targets")},
             background=row(f["background"]), supplied={supplied[k]: row(s) for k, s in f["supplied"].items()},
             pairs=f["pairs"] if isinstance(f["pairs"], bool) else [row(p) for p in f["pairs"]],
             draws={"permutations": [{**d, "target": row(d["target"]), "order": row(d["order"])}
                                     for d in f["draws"]["permutations"]],
                    "pairs": [{**d, "target": row(d["target"]), "pair": row(d["pair"]), "background": row(d["background"])}
                              for d in f["draws"]["pairs"]]})
    arms = tuple(replace(
        x, id=arm[x.id], reader=x.reader if x.reader in _READERS else "custom", reader_revision=WITHHELD, provider=None,
        provider_digest=None, fingerprint=WITHHELD,
        recovery={**{k: v for k, v in x.recovery.items() if k in ("rho", "max_queries", "candidate_depth")},
                  "kind": x.recovery["kind"] if x.recovery["kind"] in _KINDS else "custom"}) for x in t.arms.values())
    plan = Plan({"case": case, "family": f, "plan_digest": WITHHELD, "design": {"seed": t.plan.data["design"]["seed"]}},
                (), arms)
    keep = ("ranked", "fetched", "admitted", "evicted", "final")
    table = PayoffTable(
        plan,
        {(arm[n], rename(s), task[q]): replace(c, trials=(), observations=tuple(None for _ in c.observations))
         for (n, s, q), c in t.cells.items()},
        {(arm[n], rename(s), task[q], r, b): {**{k: v for k, v in x.items() if k not in ("corpus_digest", "scores")},
                                              **{k: row(x[k]) for k in keep},
                                              "skipped": [[mem[i], why] for i, why in x["skipped"]]}
         for (n, s, q, r, b), x in t.recoveries.items()},
        {(arm[n], rename(s), task[q], r, b): x for (n, s, q, r, b), x in t.trial_scores.items()})
    counts = a.run.manifest
    manifest = {"schema": counts["schema"], "status": counts["status"], "seal_digest": WITHHELD, "counts": counts["counts"],
                "accounting": counts["accounting"], "environment": counts["environment"], "plan_digest": WITHHELD}
    run = Run(out, plan, manifest)
    renamed = analyze_table(run, table, laws=laws, mix={law[k]: v for k, v in a.mix.items()} if a.mix_origin == "declared"
                            else None, name="public", partial=a.partial, epsilon=a.epsilon)
    renamed.synthetic = synthetic
    write_analysis(renamed, out)
    write_json(out / "manifest.json", {
        "schema": "dreamlab.public/1", "synthetic": synthetic or None, "environment": counts["environment"],
        "accounting": counts["accounting"], "labels": "Memories, tasks, arms and workloads use positional labels.",
        "removed": ["source text", "requests", "answers", "provider payloads", "content digests", "session and case names"]},
        pretty=True)
    write_bytes(out / "README.md", (
        b"# Public DreamLab export\n\nThis folder holds scores, positional labels and aggregates only. It has no source "
        b"quotations, requests or answers.\n\nRemoving text does not guarantee anonymity. Structure, counts and workload "
        b"weights can still identify a study to someone who knows it.\n"))
    return out
