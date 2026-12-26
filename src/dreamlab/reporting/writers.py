"""Deterministic CSV, JSON and JSONL exports."""

from __future__ import annotations

import csv
import io
import json
import re
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..analysis.pipeline import Analysis
from ..engine.runner import Run
from ..schema.canonical import canonical_text, digest, digest_bytes, frac, write_bytes, write_json
from ..schema.records import json_schemas

B = ["case", "arm", "score_kind"]
COLUMNS: dict[str, list[str]] = {
    "cells": [*B, "set", "task", "order_count", "planned_k", "observed_k", "score", "replicate_sd", "status",
              "outcomes", "aliases_all_sets", "lineage_key"],
    "sets": [*B, "law", "set", "eligible", "cost", "score", "replicate_se", "winner", "tie_count", "label", "status",
             "lineage_key"],
    "marginals": [*B, "task", "law", "background", "item", "score_without", "score_with", "delta", "added_cost",
                  "task_variance", "mass_positive", "mass_zero", "mass_negative", "status", "lineage_key"],
    "swaps": [*B, "task", "law", "background", "item_i", "item_j", "score_i", "score_j", "delta", "cost_difference",
              "cost_matched", "task_variance", "mass_positive", "mass_zero", "mass_negative", "status", "lineage_key"],
    "shapley": [*B, "task", "law", "scope", "background", "target", "player", "baseline", "credit", "method", "draws",
                "mc_se", "efficiency_residual", "status", "lineage_key"],
    "interactions": [*B, "task", "law", "index", "pair", "background", "target", "value", "method", "draws", "mc_se",
                     "status", "lineage_key"],
    "budget_marginals": [*B, "law", "scope", "item", "versus", "value", "backgrounds", "possible_backgrounds",
                         "background_law", "winning_sets_with_item", "winning_sets", "status", "lineage_key"],
    "recovery": ["case", "baseline_arm", "treatment_arm", "comparison", "score_kind", "set", "eligible", "task", "law",
                 "baseline_score", "treatment_score", "difference", "rescue", "harm", "both_correct", "both_wrong",
                 "covered_initial", "covered_final", "missing_before", "missing_after", "fetched", "admitted", "evicted",
                 "final", "queries", "stop", "baseline_exposure", "treatment_exposure", "status", "lineage_key"],
    "frontier": ["row_type", *B, "law", "budget", "recovery", "family", "label", "supplied_name", "supplied", "P", "B",
                 "W", "E", "selection_gap", "commitment_gap", "preload_gain", "winners", "first_winner", "tie_count",
                 "rho_low", "rho_high", "B_high", "reference_marginals", "status", "lineage_key"],
    "sensitivity": ["row_type", "arm", "law_left", "law_right", "swaps", "flip", "same", "tie", "practical_flip",
                    "epsilon", "best_left", "best_right", "winners_left", "winners_right", "winner_overlap", "mix",
                    "mix_origin", "adapted", "common", "gain", "common_winners", "label", "lineage_key"],
}
EXACT = {"score", "score_without", "score_with", "delta", "score_i", "score_j", "baseline", "credit",
         "efficiency_residual", "value", "baseline_score", "treatment_score", "difference", "P", "B", "W", "E",
         "selection_gap", "commitment_gap", "preload_gain", "rho_low", "rho_high", "B_high", "adapted", "common", "gain",
         "best_left", "best_right"}
_NUMERIC = re.compile(r"-?\d+(\.\d+)?(e-?\d+)?(/\d+)?")


def decimal(x: Fraction | float | int) -> str:
    return format(float(x), ".12g")


def safe_text(text: str) -> str:
    """Stop spreadsheet programs from evaluating a text cell."""
    return "'" + text if text[:1] in "=+-@\t\r" and text and not _NUMERIC.fullmatch(text) else text


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (Fraction, float)):
        return decimal(value)
    if isinstance(value, (list, tuple, dict)):
        return canonical_text(value)
    return safe_text(str(value))


def write_csv(path: Path, name: str, rows: list[dict[str, Any]], exact: bool) -> None:
    header: list[str] = []
    for c in COLUMNS[name]:
        header += [c, f"{c}_exact"] if c in EXACT else [c]
    header.append("reason")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        fractional = exact and row.get("score_kind", "analytic_coverage") != "graded_behavior"
        out: list[str] = []
        for c in COLUMNS[name]:
            v = row.get(c)
            out.append(cell(v))
            if c in EXACT:
                out.append(frac(v) if isinstance(v, (Fraction, int)) and fractional else "")
        status = row.get("status", "complete")
        out.append("" if status == "complete" else "MISSING_OPERAND" if status == "missing" else str(status))
        writer.writerow(out)
    write_bytes(path, buffer.getvalue().encode("utf-8"))


def summary(a: Analysis) -> dict[str, Any]:
    t = a.table
    tables = a.tables

    def rows(name: str, **want: Any) -> list[dict[str, Any]]:
        return [r for r in tables.get(name, []) if all(r.get(k) == v for k, v in want.items())]

    def plain(row: dict[str, Any], keys: list[str]) -> dict[str, Any]:
        return {k: frac(row[k]) if isinstance(row.get(k), Fraction) else row.get(k) for k in keys}

    levels = {q: x["verification"] for q, x in t.meta["tasks"].items()}
    return {
        "schema": "dreamlab.analysis/1", "analysis_id": a.id, "name": a.name, "plan_digest": a.run.plan.digest,
        "seal_digest": a.run.manifest["seal_digest"], "case_semantic_digest": t.meta["semantic_digest"],
        "status": "partial" if a.partial else "complete", "independent_histories": 1,
        "population_interval": None, "population_reason": "One history supports no population claim.",
        "evidence_types": {x.id: x.evidence_type for x in t.arms.values()},
        "score_kinds": {x.id: x.score_kind for x in t.arms.values()},
        "verification": levels, "provisional": "span_verified" in levels.values(),
        "origins": {q: x["origin"] for q, x in t.meta["tasks"].items()},
        "laws": [w.dump() for w in a.laws], "mix_weights": {k: frac(v) for k, v in a.mix.items()},
        "mix_origin": a.mix_origin, "epsilon": frac(a.epsilon), "intervention_mode": t.family["mode"],
        "decisions": [plain(r, ["arm", "law", "label", "B", "W", "E", "commitment_gap", "winners", "status"])
                      for r in rows("frontier", row_type="arm")],
        "held_out": [plain(r, ["arm", "law", "label", "B", "W", "commitment_gap"])
                     for r in rows("frontier", row_type="cross_fit")],
        "adaptation": [plain(r, ["arm", "adapted", "common", "gain", "common_winners", "label"])
                       for r in rows("sensitivity", row_type="adaptation")],
        "accounting": a.run.manifest["accounting"], "construction": t.meta["construction"],
        "lookup": lookup_summary(a), "warnings": a.warnings, "analysis_new_reader_calls": 0,
        "table_rows": {k: len(v) for k, v in sorted(tables.items())}}


def lookup_summary(a: Analysis) -> list[dict[str, Any]]:
    """Lookup success given exactly one initially missing fact, with its denominator."""
    out = []
    for arm in a.table.arms.values():
        found = [x for (n, *_), x in a.table.recoveries.items() if n == arm.id and x["queries"] is not None]
        if not found or arm.recovery["kind"] == "none":
            continue
        known = [x for x in found if x["missing_before"] is not None]
        one = [x for x in known if x["missing_before"] == 1]
        out.append({"arm": arm.id, "recovery": arm.recovery["kind"], "searches": sum(x["queries"] for x in found),
                    "empty_results": sum(x["stop"] in ("no_hits", "empty_query") for x in found),
                    "one_missing_denominator": len(one) if known else None,
                    "one_missing_completed": sum(x["missing_after"] == 0 for x in one) if known else None,
                    "sets_with_evictions": sum(bool(x["evicted"]) for x in found)})
    return out


def write_trials(run: Run, path: Path) -> None:
    store = run.open()
    try:
        rows = store.rows(
            "SELECT t.*, g.status AS grade, g.num, g.den, g.kind, r.body AS recovery, (SELECT COUNT(*) FROM attempts x "
            "WHERE x.trial_id=t.trial_id) AS attempts, (SELECT x.observed_cost_usd FROM attempts x WHERE "
            "x.trial_id=t.trial_id AND x.disposition='answered') AS cost FROM trials t LEFT JOIN grades g ON "
            "g.trial_id=t.trial_id AND g.rowid=(SELECT MIN(rowid) FROM grades WHERE trial_id=t.trial_id) LEFT JOIN "
            "recoveries r ON r.trial_id=t.trial_id ORDER BY t.arm_id, t.set_key, t.task_id, t.repeat, t.order_block")
    finally:
        store.close()
    lines = []
    for r in rows:
        rec = json.loads(r["recovery"]) if r["recovery"] else None
        lines.append(canonical_text({
            "trial_id": r["trial_id"], "arm": r["arm_id"], "set": json.loads(r["set_key"]), "task": r["task_id"],
            "repeat": r["repeat"], "order_block": r["order_block"], "status": r["status"], "failure": r["failure"],
            "observation_id": r["observation_id"], "score_kind": r["kind"], "grade": r["grade"],
            "score": None if r["num"] is None else frac(Fraction(r["num"], r["den"])),
            "retrieval": None if rec is None else {k: rec[k] for k in (
                "final", "admitted", "evicted", "stop", "queries", "missing_before", "missing_after")},
            "attempts": r["attempts"], "observed_cost_usd": "0" if r["analytic"] or not r["external"] else r["cost"]}))
    write_bytes(path, ("\n".join(lines) + "\n").encode("utf-8"))


def write_analysis(a: Analysis, out: Path) -> dict[str, str]:
    from .report import markdown
    digests: dict[str, str] = {}
    for name in COLUMNS:
        write_csv(out / f"{name}.csv", name, a.tables.get(name, []), True)
    body = "\n".join(canonical_text(row) for row in a.lineage) + "\n"
    write_bytes(out / "lineage.jsonl", body.encode("utf-8"))
    write_json(out / "summary.json", summary(a), pretty=True)
    write_bytes(out / "report.md", markdown(a).encode("utf-8"))
    for file in sorted(out.iterdir()):
        if file.is_file() and file.name != "digests.json":
            digests[file.name] = digest_bytes(file.read_bytes())
    write_json(out / "digests.json", {"analysis_id": a.id, "files": digests}, pretty=True)
    return digests


def persist(a: Analysis, digests: dict[str, str]) -> None:
    """Append an analysis record. The seal covers trials only, so original results never change."""
    store = a.run.open()
    try:
        family = a.table.family
        draws = [(canonical_text(d["target"]), d["id"], {"order": d["order"], "weight": f"1/{family['permutations']}"})
                 for d in family["draws"]["permutations"]]
        draws += [(canonical_text([d["target"], d["pair"]]), d["id"],
                   {"background": d["background"], "weight": f"1/{family['pair_draws']}"})
                  for d in family["draws"]["pairs"]]
        store.save_analysis(a.id, a.name, {
            "laws_digest": digest([w.dump() for w in a.laws]), "epsilon": frac(a.epsilon), "partial": a.partial,
            "warnings": a.warnings, "outputs": digests, "labels": sorted({r["label"] for r in a.tables["sets"]})}, draws)
    finally:
        store.close()


def write_schemas(out: Path) -> None:
    for name, body in json_schemas().items():
        write_json(out / f"{name}.schema.json", body, pretty=True)
