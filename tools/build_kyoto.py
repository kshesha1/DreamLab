"""Offline reference exporter for the approved synthetic Kyoto fixture, using DreamLab.

Run with the backend environment. Does not import a UI server or use a provider.
The published projection has an explicit allowlist. It is not a generic public export.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import dreamlab as dl

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "examples" / "kyoto"
REFERENCE = ROOT / "web" / "src" / "fixtures" / "kyoto.scene.json"
EXPECTED = {
    "authored.json": "db0c755c6475ff05fdc17b815e6f3f117324f2ce87a2f935e6358c70f6729191",
    "design.json": "3c38a164c785995b774b7bea9cfafec8c873102172dc2d178ef79cf2ae4a252c",
}
FACTS = (("station", "Station", "Kyoto Station"), ("time", "Arrival time", "8:20 PM"), ("hotel", "Hotel", "Hotel Sora"))
TASKS = (
    ("pickup", "Train pickup", ["station", "time"], "tower"),
    ("checkin", "Late check-in", ["time", "hotel"], "pagoda"),
    ("route", "Directions", ["station", "hotel"], "bridge"),
)
ARM_IDS = ("none", "one")


def require(flag: bool, reason: str) -> None:
    if not flag:
        raise ValueError(reason)


def exact(value: Any) -> str:
    require(isinstance(value, Fraction), "Expected a completed arithmetic result")
    return str(value)


def check_inputs() -> None:
    for filename, sha in EXPECTED.items():
        content = (INPUTS / filename).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(content).hexdigest() == sha, "Use only the reviewed synthetic fixture")


def build() -> dict[str, Any]:
    check_inputs()
    with TemporaryDirectory(prefix="dreamlab-kyoto-") as work:
        root = Path(work)
        case = dl.freeze(INPUTS / "authored.json", out=root / "case")
        plan = dl.plan(case, dl.load_design(INPUTS / "design.json"))
        require(plan.logical_observations == 48, "Expected 48 coverage cells")
        require(all(arm.analytic and not arm.external for arm in plan.arms), "Coverage only")
        run = dl.run(plan, out=root / "run")
        require(run.complete and run.manifest["accounting"]["external_calls"] == 0, "Run incomplete or external")
        analysis = dl.analyze(run)
        dl.report(analysis)
        a = dl.load_analysis(dl.load_run(root / "run"))
        require(a.id == analysis.id, "Analysis changed after reload")
        require(tuple(f[0] for f in FACTS) == case.ids, "Memory order changed")
        require([m.text for m in case.memories] == [f[2] for f in FACTS], "Spans changed")
        tasks = {t.id: t.request for t in case.case.tasks}
        cells = {(r["arm"], tuple(r["set"]), r["task"]): r for r in a.tables["cells"]}
        states = []
        for r in a.tables["sets"]:
            arm, ids = r["arm"], tuple(r["set"])
            require(r["eligible"] and r["law"] == "uniform", "Unexpected decision family")
            results = []
            for q, _, _, _ in TASKS:
                val = exact(cells[arm, ids, q]["score"])
                base = exact(cells["none", ids, q]["score"])
                require(val in ("0", "1"), "This display requires binary coverage")
                state = "missing" if val == "0" else "recovered" if base == "0" else "covered"
                results.append({"task": q, "score": val, "state": state})
            count = sum(x["score"] == "1" for x in results)
            require(Fraction(count, 3) == r["score"], "Count and workload score disagree")
            states.append({"arm": arm, "active": list(ids), "score": exact(r["score"]), "covered": count, "results": results})
        impacts = []
        for r in a.tables["marginals"]:
            if r["law"] == "uniform":
                impacts.append({
                    "arm": r["arm"], "background": r["background"], "item": r["item"],
                    "without": exact(r["score_without"]), "with": exact(r["score_with"]), "delta": exact(r["delta"]),
                })
        details = []
        for arm in ARM_IDS:
            for q, _, pair, _ in TASKS:
                x = dl.explain(a, arm=arm, target=pair, task=q).to_json()
                require(x["complete"] and x["scope"] == "local_exact", "Missing pair explanation")
                record = {k: x[k] for k in ("arm", "task", "target", "scope", "background", "baseline",
                                           "target_score", "efficiency_residual", "shapley", "interactions")}
                record["operands"] = [{"initial": o["initial"], "value": o["value"]} for o in x["operands"]]
                details.append(record)
        payload = {
            "schema": "dreamlab.kyoto-scene/1",
            "engine": dl.__version__, "synthetic": True, "scoreKind": "analytic_coverage",
            "source": case.case.events[0].text,
            "law": {"id": "uniform", "origin": "assumed", "weights": {q: str(p) for q, p in a.law("uniform").p.items()}},
            "facts": [{"id": m, "label": title, "value": value} for m, title, value in FACTS],
            "tasks": [{"id": q, "label": title, "request": tasks[q], "pair": pair, "art": art} for q, title, pair, art in TASKS],
            "arms": [{"id": arm.id, "kind": arm.recovery["kind"], "rho": arm.recovery.get("rho")} for arm in plan.arms],
            "states": states, "impacts": impacts, "details": details,
        }
        validate(payload)
        return payload


def validate(payload: dict[str, Any]) -> None:
    """Independent small-game checks kept outside the frontend."""
    require([len(payload[k]) for k in ("states", "impacts", "details")] == [16, 24, 6], "Wrong row counts")
    by_key = {(s["arm"], tuple(s["active"])): s for s in payload["states"]}
    require(len(by_key) == 16, "Duplicate state")
    for (arm, ids), s in by_key.items():
        for result, (q, _, needs, _) in zip(s["results"], TASKS, strict=True):
            missing = len(set(needs) - set(ids))
            correct = missing <= int(arm == "one")
            require(result["task"] == q and int(result["score"]) == int(correct), "Cell mismatch")
            label = "covered" if not missing else "recovered" if correct else "missing"
            require(result["state"] == label, "Status mismatch")
    for row in payload["impacts"]:
        other = tuple(row["background"])
        target = tuple(f for f, _, _ in FACTS if f in (*other, row["item"]))
        off = by_key[row["arm"], other]["score"]
        on = by_key[row["arm"], target]["score"]
        require(off == row["without"] and on == row["with"], "Wrong marginal background")
        require(Fraction(on) - Fraction(off) == Fraction(row["delta"]), "Wrong marginal")
    for d in payload["details"]:
        require(len(d["operands"]) == 4 and set(d["shapley"].values()) == {"1/2"}, "Wrong pair attribution")
        require(d["interactions"][0]["value"] == ("1" if d["arm"] == "none" else "-1"), "Wrong SII")
    require([by_key[a, ids]["covered"] for a, ids in (
        ("none", ("station", "time", "hotel")), ("none", ("station", "hotel")), ("one", ("station", "hotel")),
    )] == [3, 1, 3], "Demo transition drift")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", type=Path, help="Write a new reference copy into a fresh path")
    args = parser.parse_args()
    payload = build()
    if args.write is not None:
        with args.write.open("x", encoding="utf-8") as file:
            file.write(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    else:
        require(json.loads(REFERENCE.read_text(encoding="utf-8")) == payload, "Kyoto snapshot drift. Inspect before replacing.")
    print("PASS | 48 cells | 16 scenes | 24 marginal effects | 6 pair explanations | 0 external calls")


if __name__ == "__main__":
    main()
