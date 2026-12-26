"""M2-M3 end to end: analysis over real runs, search, behavior, isolation and exports."""

from __future__ import annotations

import csv
import json
from fractions import Fraction as F

import pytest
from conftest import ATLAS, design, ledger, scores, to_case, trace_case

import dreamlab as dl
from dreamlab import api
from dreamlab.errors import DreamLabError
from dreamlab.readers.base import AdapterSpec, ReaderResult, default_registry
from dreamlab.recovery.lexical import RecoveryResult
from dreamlab.schema.canonical import canonical_text
from dreamlab.schema.records import Budget

IDEAL = [{"id": "none"}, *({"id": n, "recovery": {"kind": "ideal_one", "rho": r}}
                           for n, r in (("half", "1/2"), ("nine", "9/10"), ("one", "1"))),
         {"id": "all", "recovery": {"kind": "ideal_all"}}]
LEX = [{"id": k, "recovery": {"kind": f"lexical_{k}"}} for k in ("only", "replace_one", "fusion")]


def go(case, d, out, adapters=None, **kw):
    run = api.run(api.plan(case, d, adapters=adapters), out=out, adapters=adapters)
    return run, api.analyze(run, **kw)


def pick(rows, **want):
    return [r for r in rows if all(r.get(k) == v for k, v in want.items())]


def registry(name, fn, deterministic=True, revision="1"):
    class Fake:
        def answer(self, view, *, seed):
            out = fn(view, seed)
            return out if isinstance(out, ReaderResult) else ReaderResult(out if isinstance(out, str) else canonical_text(out))
    return default_registry().add_reader(AdapterSpec(name, revision, deterministic), Fake)


@pytest.fixture(scope="module")
def ledger_down(tmp_path_factory):
    return go(ledger(), design(IDEAL), tmp_path_factory.mktemp("ledger") / "run")


@pytest.fixture(scope="module")
def atlas_run(tmp_path_factory):
    root = tmp_path_factory.mktemp("atlas")
    _, case = trace_case(out=root / "case")
    run, analysis = go(case, api.load_design(ATLAS / "design.json"), root / "run")
    api.report(analysis)
    return run, analysis


def test_M01_ledger_counts(ledger_down):
    run, a = ledger_down
    counts = run.plan.summary["counts"]
    assert (counts["decisions"], counts["distinct_sets"], counts["logical_observations"]) == (56, 93, 2790)
    assert len(pick(a.tables["swaps"], arm="none", law="mixed")) == 420
    for mode, cells in (("decisions", 336), ("downward", 558), ("full_game", 1536)):
        assert api.plan(ledger(), design([{"id": "x"}], coalitions={"mode": mode})).logical_observations == cells
    one = {"mode": "targets", "targets": [["A", "B", "D"]]}
    assert api.plan(ledger(), design([{"id": "x"}], coalitions=one)).logical_observations == 48


def test_M04_pipeline_reproduces_section_17(ledger_down):
    _, a = ledger_down
    want = {"none": ("3/5", ["ABD"], (21, 226, 173), "2/15"), "half": ("47/60", ["ABD"], (105, 225, 90), "11/180"),
            "nine": ("93/100", ["ABD", "ADG", "ADH"], (86, 276, 58), "7/900"),
            "one": ("1", ["ADG", "ADH", "AEG", "AEH"], (58, 269, 93), "0")}
    for arm, (best, winners, tally, gain) in want.items():
        row, = pick(a.tables["frontier"], row_type="arm", arm=arm, law="mixed")
        assert (row["B"], ["".join(s) for s in row["winners"]], row["W"]) == (F(best), winners, 1)
        assert row["label"] == "exact_optimum"
        pair, = pick(a.tables["sensitivity"], arm=arm, law_left="publish_heavy", law_right="reconcile_heavy")
        assert (pair["flip"], pair["same"], pair["tie"]) == tally
        assert pick(a.tables["sensitivity"], arm=arm, row_type="adaptation")[0]["gain"] == F(gain)
    assert all(r["delta"] == 0 for r in pick(a.tables["marginals"], arm="all"))


def test_17_4_b_to_g_decomposition(ledger_down):
    e = api.explain(ledger_down[1], target="ADG", arm="nine", law="mixed", versus="ABD")
    rows = {r["task"]: r["weighted"] for r in e.extra["task_ledger"]}
    assert rows["P1"] == "-3/100" and rows["T2"] == "3/100" and e.extra["contrast"]["total"] == "0"
    assert {rows[q] for q in ("P2", "R1", "R2", "T1")} == {"0"}


def test_17_3_explain_abd(ledger_down):
    e = api.explain(ledger_down[1], target="DAB", arm="none", law="mixed")
    assert e.target == ("A", "B", "D") and e.shapley == {"A": F(3, 10), "B": F(3, 20), "D": F(3, 20)}
    assert e.interactions == {("A", "B"): F(3, 10), ("A", "D"): F(3, 10), ("B", "D"): 0}


def test_global_diagnostic_is_labeled_and_never_competes(tmp_path):
    d = design(IDEAL[:1], coalitions={"mode": "full_game", "explain": "targets", "targets": [list("ABCDEFGH")]})
    _, a = go(ledger(), d, tmp_path / "r")
    rows = pick(a.tables["shapley"], law="mixed")
    assert {r["scope"] for r in rows} == {"global_diagnostic"}
    assert [r["credit"] for r in rows] == [F(x, 120) for x in (49, 18, 9, 27, 9, 4, 2, 2)]
    winner, = pick(a.tables["frontier"], row_type="arm", law="mixed")
    assert winner["winners"] == [["A", "B", "D"]] and len(a.table.decisions) == 56


def test_18_2_api_example(tmp_path):
    draft = dl.from_trace(ATLAS / "trace.jsonl", session="demo", through="e03", builder="rules",
                          budget=dl.Budget(unit="items", mode="exact", limit=2))
    case = dl.freeze(draft, out=tmp_path / "case")
    job = dl.plan(case, dl.load_design(ATLAS / "design.json"))
    assert job.logical_observations == 105
    result = dl.run(job, out=tmp_path / "run")
    analysis = dl.analyze(result)
    why = dl.explain(analysis, target=("m01", "m02"), task="q01", arm="cov0")
    assert why.baseline == 0 and why.shapley == {"m01": 0.5, "m02": 0.5}
    assert why.interactions[("m01", "m02")] == 1
    one = dl.explain(analysis, target=("m01", "m02"), task="q01", arm="cov1")
    assert [o["value"] for o in one.operands] == [0, 1, 1, 1] and one.interactions[("m01", "m02")] == -1
    assert one.shapley == why.shapley
    assert dl.report(analysis, out=tmp_path / "run" / "analysis" / "default").exists()
    assert result.manifest["accounting"]["external_calls"] == 0


def test_explanation_json_shape(atlas_run):
    out = api.explain(atlas_run[1], target=("m01", "m02"), task="q01", arm="cov0").to_json()
    want = {"arm": "cov0", "score_kind": "analytic_coverage", "scope": "local_exact", "target": ["m01", "m02"],
            "background": [], "task": "q01", "baseline": "0", "target_score": "1",
            "shapley": {"m01": "1/2", "m02": "1/2"},
            "interactions": [{"pair": ["m01", "m02"], "index": "sii", "value": "1"}], "efficiency_residual": "0",
            "complete": True}
    assert {k: out[k] for k in want} == want
    assert [(o["initial"], o["value"]) for o in out["operands"]] == [
        ([], "0"), (["m01"], "0"), (["m02"], "0"), (["m01", "m02"], "1")]
    assert all(o["trials"] for o in out["operands"])


def test_M05_reweight_adds_no_calls(atlas_run):
    run, _ = atlas_run
    store = run.open()
    before = (store.result_digest(), store.one("SELECT COUNT(*) FROM attempts"))
    store.close()
    a = api.reweight(run, api.load_laws(ATLAS / "laws.json"), name="sensitivity")
    gains = {r["arm"]: r["gain"] for r in pick(a.tables["sensitivity"], row_type="adaptation")}
    assert gains["cov0"] == F(7, 20) and gains["cov1"] == 0
    best = {r["law"]: (r["B"], r["winners"]) for r in pick(a.tables["frontier"], row_type="arm", arm="cov0")}
    assert best == {"routing": (F(4, 5), [["m01", "m02"]]), "ownership": (F(4, 5), [["m02", "m03"]])}
    adapt, = pick(a.tables["sensitivity"], row_type="adaptation", arm="cov0")
    assert adapt["common"] == F(9, 20) and adapt["mix_origin"] == "declared"
    store = run.open()
    assert before == (store.result_digest(), store.one("SELECT COUNT(*) FROM attempts"))
    store.close()
    assert api.load_analysis(run, "sensitivity").id == a.id
    api.load_run(run.path)
    with pytest.raises(DreamLabError) as e:
        api.reweight(run, api.LawFile(laws=a.laws[:1]), name="sensitivity")
    assert e.value.code == "DESTINATION_CONFLICT"


def test_normalize_counts_is_explicit(tmp_path):
    f = tmp_path / "l.json"
    law = {"id": "seen", "origin": "empirical", "source": "log", "window": "w", "mapping": "m",
           "counts": {"q01": 3, "q02": 1, "q03": 0}}
    f.write_text(json.dumps({"laws": [law]}))
    with pytest.raises(DreamLabError):
        api.load_laws(f)
    out = api.load_laws(f, normalize_counts=True).laws[0]
    assert out.weights == {"q01": "3/4", "q02": "1/4", "q03": "0"} and out.denominator == 4


def test_S07_recompute_every_aggregate_from_exports(atlas_run):
    run, _ = atlas_run
    folder = run.path / "analysis" / "default"
    lineage = {r["id"]: r for r in map(json.loads, (folder / "lineage.jsonl").read_text().splitlines())}
    trials = {f"trial:{r['trial_id']}": F(r["score"]) for r in map(json.loads, (run.path / "trials.jsonl").read_text().splitlines())}
    assert len(trials) == 105

    def value(i):
        return trials[i] if i in trials else sum(
            F(w) * value(o) for o, w in zip(lineage[i]["operands"], lineage[i]["coefficients"], strict=True))
    assert len(lineage) > 500 and all(value(i) == F(r["value"]) for i, r in lineage.items())
    for name in ("shapley", "swaps", "interactions", "marginals", "sets", "cells", "budget_marginals"):
        for row in csv.DictReader((folder / f"{name}.csv").open()):
            assert row["lineage_key"] in lineage


def test_17_5_lexical_displacement(tmp_path):
    full = [{**a, "id": a["id"]} for a in LEX]
    _, a = go(ledger(), design(full), tmp_path / "a")
    only, = pick(a.tables["frontier"], row_type="arm", arm="only", law="mixed")
    assert only["B"] == only["E"] == 1 and only["tie_count"] == 56
    assert len([t for t in a.run.plan.trials if t.arm == "only"]) == 6
    _, b = go(ledger(paraphrase=True), design(full), tmp_path / "b")
    row, = pick(b.tables["recovery"], baseline_arm="only", treatment_arm="fusion", law="mixed", set=["A", "B", "D"])
    assert (row["baseline_score"], row["treatment_score"], row["rescue"], row["harm"]) == (1, F(17, 20), 0, F(3, 20))
    p2, = pick(b.tables["recovery"], baseline_arm="only", treatment_arm="fusion", task="P2", set=["A", "B", "D"])
    assert p2["final"] == ["A", "B", "F"]


def test_R06_rescue_minus_harm_and_accounting(tmp_path):
    arms = [{"id": f"{r}_{k}", "reader": r, "recovery": {"kind": x}} for r in ("ledger", "coverage")
            for k, x in (("none", "none"), ("swap", "lexical_replace_one"))]
    run, a = go(ledger(paraphrase=True), design(arms), tmp_path / "r")
    rows = [r for r in a.tables["recovery"] if r["rescue"] is not None]
    assert rows and all(r["rescue"] - r["harm"] == r["difference"] for r in rows)
    assert all(r["rescue"] + r["harm"] + r["both_correct"] + r["both_wrong"] == 1 for r in rows)
    assert any(r["harm"] for r in rows)
    store = run.open()
    for r in store.rows("SELECT body, elapsed FROM recoveries"):
        x = json.loads(r["body"])
        assert x["new_count"] == len(x["admitted"]) and x["lost_count"] == len(x["evicted"]) and r["elapsed"] >= 0
        assert {"ranked", "fetched", "final", "stop", "missing_before", "missing_after"} <= set(x)
    store.close()


def test_reader_matches_coverage_but_only_by_reading_text(tmp_path):
    _, case = trace_case()
    arms = [{"id": "cov"}, {"id": "read", "reader": "assignment"}]
    got = scores(go(case, design(arms), tmp_path / "a")[0])
    assert all(got["cov", s, q, r, b][0] == n for (arm, s, q, r, b), (n, *_) in got.items() if arm == "read")
    blind = registry("blind", lambda v, seed: {f: None for f in v.fields})
    got = scores(go(case, design([{"id": "x", "reader": "blind"}]), tmp_path / "b", blind)[0])
    assert {x[2] for x in got.values()} == {"abstain"}


def test_R03_distractor_changes_grade_not_coverage(tmp_path):
    def distracted(view, seed):
        out = json.loads(default_registry().readers["assignment"].factory().answer(view, seed=seed).text)
        if any("owner" in e for e in view.evidence) and out.get("queue"):
            out["queue"] = "wrong-queue"
        return out
    _, case = trace_case(budget=Budget(mode="at_most", limit=3))
    reg = registry("distracted", distracted)
    laws = [{"id": "routing", "origin": "authored", "weights": {"q01": "1", "q02": "0", "q03": "0"}}]
    d = design([{"id": "cov"}, {"id": "read", "reader": "distracted"}])
    run, _ = go(case, d, tmp_path / "r", reg)
    a = api.analyze(run, laws=[api.parse_record(dl.Law, w, stage="t") for w in laws])
    hurt, = pick(a.tables["marginals"], arm="read", law="routing", background=["m01", "m02"], item="m03")
    same, = pick(a.tables["marginals"], arm="cov", law="routing", background=["m01", "m02"], item="m03")
    assert hurt["delta"] == -1 and same["delta"] == 0
    best, = pick(a.tables["frontier"], row_type="arm", arm="read")
    assert best["winners"] == [["m01", "m02"]]  # a shorter set wins in at-most mode
    api.report(a, out=tmp_path / "x")
    assert "-1" in {r["delta"] for r in csv.DictReader((tmp_path / "x" / "marginals.csv").open())}


def test_R03_memory_free_answer_gives_zero_credit(tmp_path, atlas_json):
    reg = registry("knows", lambda v, s: {"region": "eu-west-1", "queue": "ops-7", "owner": "Mira"}
                   and {f: {"region": "eu-west-1", "queue": "ops-7", "owner": "Mira"}[f] for f in v.fields})
    _, a = go(api.freeze(to_case(atlas_json)), design([{"id": "x", "reader": "knows"}]), tmp_path / "r", reg)
    e = api.explain(a, target=("m01", "m02"), task="q01", arm="x")
    assert e.baseline == 1 and set(e.shapley.values()) == {0} and e.efficiency_residual == 0


def test_R05_twins_change_only_supported_answers_and_are_replayed(tmp_path):
    base = ledger()
    d = design([{"id": "gold", "reader": "ledger", "final_limit": 8}], coalitions={"mode": "full_game", "explain": "off", "pairs": False})
    first = api.run(api.plan(base, d), out=tmp_path / "base")
    affected = {"A": {"P1", "P2", "R1", "T1"}, "B": {"P1"}, "C": {"P2"}, "D": {"R1", "R2"}, "E": {"R2"}, "F": {"T1"},
                "G": {"T2"}, "H": {"T2"}}
    for fact, tasks in affected.items():
        twin = ledger(twin=fact)
        assert {q for q in twin.keys if twin.keys[q].answer != base.keys[q].answer} == tasks
        assert twin.case.group_id == base.case.group_id and twin.semantic_digest != base.semantic_digest
        if fact in "AB":
            second = api.run(api.plan(twin, d), out=tmp_path / fact)
            got = dl.twin_score(first, second, arm="gold", initial="ABCDEFGH")
            assert all(x["both_correct"] for x in got.values()) and {q for q, x in got.items() if x["changed_answer"]} == tasks


def test_R02_privileged_isolation(atlas_json, tmp_path):
    case = api.freeze(to_case(atlas_json))
    for kind in ({"kind": "ideal_one", "rho": "1"}, {"kind": "ideal_all"}):
        with pytest.raises(DreamLabError) as e:
            api.plan(case, design([{"id": "x", "reader": "assignment", "recovery": kind}]))
        assert e.value.code == "INCOMPATIBLE_ARM"
    seen = []

    class Spy:
        def recover(self, active, request, index, limits):
            seen.append((active, vars(request), {k for k in dir(index) if not k.startswith("_")}, vars(limits)))
            return RecoveryResult(tuple(sorted(active)))
    reg = default_registry().add_retriever(AdapterSpec("spy", "1", True), Spy())
    go(case, design([{"id": "x", "reader": "assignment", "recovery": {"kind": "spy"}}]), tmp_path / "r", reg)
    assert all(set(r) == {"request"} and attrs == {"ids", "text", "search", "close", "digest"} for _, r, attrs, _ in seen)
    assert "supports" not in str(seen)

    class Rogue:
        def recover(self, active, request, index, limits):
            return RecoveryResult(("zz",), admitted=("zz",), evicted=tuple(sorted(active)))
    reg = default_registry().add_retriever(AdapterSpec("rogue", "1", True), Rogue())
    with pytest.raises(DreamLabError) as e:
        go(case, design([{"id": "x", "reader": "assignment", "recovery": {"kind": "rogue"}}]), tmp_path / "q", reg)
    assert e.value.code == "BOUNDARY_VIOLATION" and e.value.exit_code == 6


def test_S05_reader_sees_exactly_one_request_and_no_private_data(atlas_json, tmp_path):
    atlas_json["private"]["laws"][0]["id"] = "LAWCANARY"
    atlas_json["events"].append({"id": "e04", "seq": 4, "role": "user", "text": "UNSELECTED_CANARY"})
    atlas_json["through"] = "e04"
    atlas_json["private"]["keys"]["q01"]["derivation"] = {"note": "KEYCANARY"}
    views, instances = [], []

    def spy(view, seed):
        views.append(view)
        view.data["leak"] = "BRANCH_SENTINEL"  # mutation must not reach a sibling trial
        return {f: None for f in view.fields}
    reg = registry("spy", spy, deterministic=False)
    entry = reg.readers["spy"]
    make = entry.factory
    reg.readers["spy"] = type(entry)(entry.spec, lambda: instances.append(1) or make())
    d = design([{"id": "x", "reader": "spy", "repeats": 2}])
    go(api.freeze(to_case(atlas_json)), d, tmp_path / "r", reg)
    assert len(views) == len(instances) == 42
    for v in views:
        assert set(vars(v)) == {"request", "instructions", "data", "fields", "evidence"}
        text = json.dumps([v.request, v.instructions, v.fields, list(v.evidence)])
        assert not any(x in text for x in ("CANARY", "m01", "e01", "1/3", "supports"))
        assert v.data == {"leak": "BRANCH_SENTINEL"} and sum(t["request"] in text for t in atlas_json["tasks"]) == 1


def test_unknown_support_is_not_empty_support(atlas_json, tmp_path):
    atlas_json["private"]["keys"]["q01"]["supports"] = None
    case = api.freeze(to_case(atlas_json))
    with pytest.raises(DreamLabError) as e:
        api.plan(case, design([{"id": "c"}]))
    assert e.value.code == "UNKNOWN_SUPPORT"
    run, a = go(case, design([{"id": "r", "reader": "assignment", "recovery": {"kind": "lexical_replace_one"}}]), tmp_path / "r")
    assert run.complete and pick(a.tables["frontier"], row_type="arm")[0]["B"] == F(2, 3)
    assert a.table.recoveries["r", frozenset(["m01"]), "q01", 0, 0]["covered_final"] is None
    atlas_json["private"]["keys"]["q01"]["supports"] = [[]]
    _, b = go(api.freeze(to_case(atlas_json)), design([{"id": "c"}]), tmp_path / "s")
    assert pick(b.tables["cells"], task="q01", set=[])[0]["score"] == 1


PLANS = [
    ({"mode": "decisions", "explain": "each_feasible"}, "MISSING_OPERAND"),
    ({"mode": "decisions", "pairs": [["m01", "m02"]]}, "MISSING_OPERAND"),
    ({"mode": "targets"}, "SCHEMA_INVALID"), ({"mode": "targets", "targets": [["m01"]]}, "INFEASIBLE_BUDGET"),
    ({"mode": "targets", "targets": [["m01", "zz"]]}, "SCHEMA_INVALID"),
    ({"mode": "targets", "targets": [["m01"]], "background": ["m01"]}, "SCHEMA_INVALID"),
    ({"mode": "sampled", "targets": [["m01", "m02"]], "compare_sets": [["m03"]]}, "INFEASIBLE_BUDGET")]


@pytest.mark.parametrize("c,code", PLANS)
def test_plan_rejections(c, code, atlas_json):
    with pytest.raises(DreamLabError) as e:
        api.plan(api.freeze(to_case(atlas_json)), design([{"id": "c"}], coalitions=c))
    assert e.value.code == code


def test_M07_oversize_plan_and_capacity(atlas_json):
    case = api.freeze(to_case(atlas_json))
    with pytest.raises(DreamLabError) as e:
        api.plan(case, design([{"id": "c"}], limits={"max_cells": 20}))
    assert e.value.code == "PLAN_TOO_LARGE" and e.value.details == {"required_sets": 7, "allowed_sets": 6}
    with pytest.raises(DreamLabError) as e:
        api.plan(case, design([{"id": "c", "reader": "assignment"}], coalitions={"mode": "full_game"}))
    assert e.value.code == "INCOMPATIBLE_ARM"


def test_M07_zero_capacity_and_unequal_costs(tmp_path, atlas_json):
    atlas_json["budget"] = {"unit": "items", "mode": "exact", "limit": 0}
    _, a = go(api.freeze(to_case(atlas_json)), design([{"id": "c"}, {"id": "o", "recovery": {"kind": "ideal_one", "rho": "1"}}]), tmp_path / "z")
    assert pick(a.tables["frontier"], row_type="arm", arm="c")[0]["winners"] == [[]]
    assert not a.tables.get("budget_marginals") and any("zero budget" in w for w in a.warnings)
    atlas_json["budget"] = {"unit": "cost", "mode": "at_most", "limit": 3}
    atlas_json["memories"][0]["cost"] = 2
    atlas_json["memories"][1]["cost"] = 3
    _, b = go(api.freeze(to_case(atlas_json)), design([{"id": "c"}]), tmp_path / "c")
    assert b.table.decisions == tuple(map(frozenset, ([], ["m01"], ["m02"], ["m03"], ["m01", "m03"])))
    gaps = {(r["item_i"], r["item_j"]): (r["cost_difference"], r["cost_matched"]) for r in pick(b.tables["swaps"], law="uniform")}
    assert gaps["m01", "m02"] == (-1, False)


def test_M09_restricted_optimum_label(tmp_path):
    c = {"mode": "targets", "targets": [["A", "B", "D"]], "compare_sets": [["A", "D", "G"]]}
    run, a = go(ledger(), design(IDEAL[:1], coalitions=c), tmp_path / "r")
    row, = pick(a.tables["frontier"], row_type="arm", law="mixed")
    assert row["label"] == "best_evaluated" and row["family"] == "declared_comparison_list"
    with pytest.raises(DreamLabError) as e:
        api.explain(a, target="ADG", arm="none", law="mixed")
    assert e.value.code == "MISSING_OPERAND" and ["D", "G"] in e.value.details
    assert run.plan.logical_observations == 54


def test_supplied_policy_gap(tmp_path):
    d = design(IDEAL[:1], supplied={"habit": ["A", "B", "C"]})
    _, a = go(ledger(), d, tmp_path / "r")
    row, = pick(a.tables["frontier"], row_type="supplied", law="mixed")
    assert (row["P"], row["selection_gap"], row["commitment_gap"]) == (F(9, 20), F(3, 20), F(2, 5))


def test_balanced_order_changes_only_display(tmp_path, atlas_json):
    orders = set()

    def look(view, seed):
        orders.add(view.evidence)
        return {f: None for f in view.fields}
    d = design([{"id": "x", "reader": "look"}], ordering="balanced")
    run, a = go(api.freeze(to_case(atlas_json)), d, tmp_path / "r", registry("look", look))
    assert run.plan.logical_observations == 63 and a.table.arms["x"].blocks == 3
    pairs = [o for o in orders if len(o) == 2]
    assert len(pairs) == 6  # each pair is seen in both orders across cyclic shifts


def test_deterministic_reports_and_public_redaction(tmp_path, atlas_run):
    run, a = atlas_run
    _, case = trace_case(out=tmp_path / "case")
    _, again = go(case, api.load_design(ATLAS / "design.json"), tmp_path / "again")
    api.report(again)
    for name in ("cells.csv", "shapley.csv", "swaps.csv", "recovery.csv", "frontier.csv", "lineage.jsonl", "report.md"):
        assert (tmp_path / "again/analysis/default" / name).read_bytes() == (run.path / "analysis/default" / name).read_bytes()
    laws = api.load_laws(ATLAS / "laws.json")
    out = api.export_public(api.analyze(run, laws=laws.laws, mix={"routing": F(1, 2), "ownership": F(1, 2)}), tmp_path / "pub")
    blob = "\n".join(p.read_text() for p in out.rglob("*") if p.is_file())
    private = ["Atlas", "eu-west-1", "ops-7", "Mira", "m01", "q01", "cov0", "rules_search", "demo", "routing", "ownership", run.plan.digest,
               case.semantic_digest, run.manifest["seal_digest"], *(t.trial_id for t in run.plan.trials)]
    assert not [x for x in private if x in blob]
    assert "4/5" in blob and "not guarantee anonymity" in blob
    for f in run.path.rglob("*"):
        if f.is_file() and f.suffix in (".json", ".jsonl", ".csv", ".md", ".sqlite"):
            assert b"eu-west-1" not in f.read_bytes() and b"The Atlas" not in f.read_bytes()


def test_csv_text_cells_cannot_become_formulas():
    from dreamlab.reporting.writers import cell
    assert cell("=1+1") == "'=1+1" and cell("-cmd") == "'-cmd" and cell("@x") == "'@x"
    assert cell("-1/2") == "-1/2" and cell(F(-1, 2)) == "-0.5" and cell(None) == ""


def test_parity_detects_first_mismatch(tmp_path, atlas_run, atlas_json):
    atlas_json["memories"] = [{**m, "id": f"x{m['id']}"} for m in atlas_json["memories"]]
    for k in atlas_json["private"]["keys"].values():
        k["supports"] = [[f"x{m}" for m in s] for s in k["supports"]]
    d = api.load_design(ATLAS / "design.json")
    renamed = api.run(api.plan(api.freeze(to_case(atlas_json)), d), out=tmp_path / "a")
    out = api.compare(atlas_run[0], renamed, require_parity=True)
    assert out["parity"], out
    atlas_json["events"][1]["text"] = "The Atlas queue is ops-8."
    atlas_json["private"]["keys"]["q01"]["answer"]["queue"] = atlas_json["private"]["keys"]["q03"]["answer"]["queue"] = "ops-8"
    other = api.run(api.plan(api.freeze(to_case(atlas_json)), d), out=tmp_path / "b")
    bad = api.compare(atlas_run[0], other, require_parity=True)
    assert not bad["parity"] and "candidate content" in bad["first_mismatch"]
    assert "case: semantic_digest" in api.compare(atlas_run[0], other)["differing_axes"]
