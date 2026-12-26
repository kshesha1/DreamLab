"""Verify Studio's integration targets on the existing checkout. No UI or provider required."""
from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import dreamlab as dl


def check(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def measure(root: Path, name: str, source: Path | dl.Draft, design: Path, count: int) -> Any:
    frozen = dl.freeze(source, out=root / (name + "-case"))
    plan = dl.plan(frozen, dl.load_design(design))
    check(plan.logical_observations == count, name + " observation count")
    check(all(not arm.external for arm in plan.arms), "Only offline arms are permitted")
    run = dl.run(plan, out=root / name)
    check(run.complete and run.manifest["accounting"]["external_calls"] == 0, name + " status or external call")
    analysis = dl.analyze(run)
    dl.report(analysis)
    return dl.load_analysis(dl.load_run(root / name))


def verify(repo: Path, root: Path) -> None:
    examples = repo.resolve(strict=True) / "examples"
    atlas, ledger = examples / "atlas", examples / "ledger"
    authored = measure(root, "atlas", atlas / "authored.json", atlas / "design.json", 105)
    draft = dl.from_trace(atlas / "trace.jsonl", session="demo", through="e03", builder="rules",
                          budget=dl.Budget(unit="items", mode="exact", limit=2))
    traced = measure(root, "traced", draft, atlas / "design.json", 105)
    comparison = dl.compare(authored.run, traced.run, require_parity=True)
    check(comparison["parity"] and comparison["provenance_differs"], "Atlas origin or outcome parity")
    counts = authored.run.plan.summary["counts"]
    check([counts[k] for k in ("decisions", "diagnostics", "analytic", "reader_calls", "retrieval_calls")]
          == [3, 4, 63, 42, 21], "Atlas plan")
    picked = ["m01", "m02"]
    scores = {r["arm"]: str(r["score"]) for r in authored.tables["sets"] if r["set"] == picked}
    check(scores == {"cov0": "1/3", "cov50": "2/3", "cov1": "1",
                     "rules0": "1/3", "rules_search": "2/3"}, "Atlas scores")
    impact = next(r for r in authored.tables["marginals"] if r["arm"] == "cov0" and r["law"] == "uniform"
                  and r["background"] == ["m01"] and r["item"] == "m02")
    check(impact["delta"] == Fraction(1, 3) and impact["score_without"] == 0, "Atlas diagnostic operand")
    sensitivity = dl.reweight(traced.run, dl.load_laws(atlas / "laws.json"), name="sensitivity")
    gain = {r["arm"]: str(r["gain"]) for r in sensitivity.tables["sensitivity"] if r["row_type"] == "adaptation"}
    check([gain[x] for x in ("cov0", "cov50", "cov1")] == ["7/20", "7/40", "0"], "Atlas reweighting")
    summary = dl.aggregate([authored], treatment=("rules_search", picked), baseline=("rules0", picked), law="uniform")
    check(summary["independent_groups"] == 1 and summary["mean"] == "1/3" and summary["se"] is None,
          "Group weighting or uncertainty")
    print("PASS | Atlas | 105 cells per path | parity, diagnostic operand, reweight, group summary")

    oracle = measure(root, "ledger", ledger / "authored.json", ledger / "oracle.json", 2232)
    table = {r["arm"]: r for r in oracle.tables["frontier"] if r["row_type"] == "arm" and r["law"] == "mixed"}
    for arm, score, winners in (
        ("none", "3/5", {"ABD"}), ("half", "47/60", {"ABD"}), ("nine", "93/100", {"ABD", "ADG", "ADH"}),
        ("one", "1", {"ADG", "ADH", "AEG", "AEH"}),
    ):
        row = table[arm]
        check(str(row["B"]) == score and {"".join(s) for s in row["winners"]} == winners, arm + " frontier")
    contrast = dl.explain(oracle, target=("A", "D", "G"), versus=("A", "B", "D"),
                          arm="nine", law="mixed").to_json()["contrast"]
    terms = {r["task"]: r["weighted"] for r in contrast["task_ledger"] if r["weighted"] != "0"}
    check(contrast["total"] == "0" and terms == {"P1": "-3/100", "T2": "3/100"}, "Contrast cancellation")
    print("PASS | Ledger | 2232 cells | all winners, breakpoint, signed contrast")

    words = measure(root, "words", ledger / "reworded.json", ledger / "behavior.json", 1680)
    alias = [r for r in words.tables["cells"] if r["arm"] == "search_only"]
    check(len(alias) == 6 and all(r["aliases_all_sets"] and not r["set"] for r in alias), "Search-only alias")
    rows = [r for r in words.tables["recovery"] if r["baseline_arm"] == "search_only"
            and r["treatment_arm"] == "fusion" and r["set"] == ["A", "B", "D"]]
    law = next(r for r in rows if r.get("law") == "mixed")
    task = next(r for r in rows if r.get("task") == "P2")
    check(law["baseline_score"] == 1 and law["treatment_score"] == Fraction(17, 20)
          and law["difference"] == Fraction(-3, 20), "Lexical displacement")
    check(task["fetched"] == ["A", "F", "C"] and task["final"] == ["A", "B", "F"]
          and task["admitted"] == ["F"] and task["evicted"] == ["D"], "P2 evidence trace")
    print("PASS | Reworded ledger | 1680 logical observations | alias, 15-point harm, evidence trace")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Root of the installed DreamLab source checkout")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dreamlab-frontend-") as temp:
        verify(args.checkout, Path(temp))
