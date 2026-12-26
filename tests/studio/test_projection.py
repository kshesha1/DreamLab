"""Every number the studio returns equals the SDK's own value for the same real run."""

from __future__ import annotations

from fractions import Fraction

import pytest

pytest.importorskip("fastapi")

import dreamlab as dl  # noqa: E402
from dreamlab.reporting.writers import COLUMNS, decimal  # noqa: E402
from dreamlab.schema.canonical import frac  # noqa: E402


def same(metric, value, kind):
    if value is None:
        assert metric["status"] != "complete" and "decimal" not in metric
        return
    assert metric["decimal"] == decimal(value)
    assert metric["exact"] == (None if kind == "graded_behavior" else frac(value))


@pytest.mark.parametrize("name", ["atlas", "ledger", "reworded"])
def test_every_snapshot_matches_the_engine(shared, handles, name):
    _, handle, a = handles[name]
    t = a.table
    study = shared.get(f"/analyses/{handle}")
    assert [x["id"] for x in study["memories"]] == list(t.ids)
    sets = {(r["arm"], r["law"], tuple(r["set"])): r for r in a.tables["sets"]}
    marginals = {(r["arm"], r["law"] or r["task"], tuple(r["background"]), r["item"]): r for r in a.tables.get("marginals", [])}
    view = shared.studio.view(handle)
    from dreamlab.studio.models import SnapshotRequest
    checked = 0
    for (arm, law, ids), row in sets.items():
        item = t.ids[checked % len(t.ids)]
        body = {"arm": arm, "law": law, "active": list(ids), "inspectedItem": item}
        # The same projection the route returns, without 700 round trips. The route itself is checked below.
        out = view.snapshot(SnapshotRequest.model_validate(body)).model_dump(mode="json", by_alias=True)
        kind = t.arms[arm].score_kind
        same(out["aggregate"], row["score"], kind)
        assert (out["eligible"], out["cost"], out["estimateLabel"]) == (row["eligible"], row["cost"], row["label"])
        assert out["totalTasks"] == len(t.tasks)
        for q in out["tasks"]:
            c = t.cell(arm, frozenset(ids), q["task"])
            same(q["score"], c.mean, kind)
            assert (q["observed"], q["planned"]) == (c.observed, c.planned)
            assert Fraction(q["weight"]) == a.law_map[law][q["task"]]
        back = tuple(i for i in ids if i != item)
        want = marginals.get((arm, law, back, item))
        if want is None:
            assert out["impact"] is None and any("unavailable" in w for w in out["warnings"])
        else:
            same(out["impact"]["delta"], want["delta"], kind)
            same(out["impact"]["with"], want["score_with"], kind)
            same(out["impact"]["without"], want["score_without"], kind)
            assert out["impact"]["withEligible"] == (frozenset(back) | {item} in t.decisions)
        if checked == 3:
            assert shared.post(f"/analyses/{handle}/snapshot", body) == out
        checked += 1
    assert checked == len(a.tables["sets"])


@pytest.mark.parametrize("name", ["atlas", "ledger", "reworded"])
def test_tables_are_complete_and_typed(shared, handles, name):
    _, handle, a = handles[name]
    for table in COLUMNS:
        rows, cursor = [], None
        while True:
            page = shared.post(f"/analyses/{handle}/table", {"table": table, "limit": 200, "cursor": cursor})
            rows += page["rows"]
            cursor = page["nextCursor"]
            if cursor is None or len(rows) >= 600:
                break
        source = a.tables.get(table, [])
        assert page["total"] == len(source)
        for got, want in zip(rows, source, strict=False):
            for c in page["columns"]:
                v, w = got["values"][c["name"]], want.get(c["name"])
                if c["kind"] == "metric":
                    if w is None:
                        assert v["status"] != "complete"
                    else:
                        assert v["decimal"] == decimal(w)
                        if want.get("score_kind") == "graded_behavior" or want.get("method") == "monte_carlo":
                            assert v["exact"] is None
                elif c["kind"] == "count":
                    assert v == w


def test_rows_sort_as_numbers_before_rounding(shared, handles):
    _, handle, _ = handles["atlas"]
    page = shared.post(f"/analyses/{handle}/table", {"table": "marginals", "sort": {"column": "delta"}, "limit": 200})
    values = [Fraction(r["values"]["delta"]["decimal"]) for r in page["rows"]]
    assert values == sorted(values) and values[0] < 0


def test_filters_and_cursors_are_bound(shared, handles):
    _, handle, _ = handles["ledger"]
    q = {"table": "sets", "filters": [{"column": "arm", "value": "nine"}, {"column": "set", "value": ["D", "A", "G"]}]}
    page = shared.post(f"/analyses/{handle}/table", q)
    assert page["total"] and all(r["values"]["set"] == ["A", "D", "G"] for r in page["rows"])
    first = shared.post(f"/analyses/{handle}/table", {"table": "sets"})
    shared.post(f"/analyses/{handle}/table", {"table": "cells", "cursor": first["nextCursor"]}, status=409)
    shared.post(f"/analyses/{handle}/table", {"table": "sets", "cursor": "nonsense"}, status=422)
    shared.post(f"/analyses/{handle}/table", {"table": "sets", "filters": [{"column": "score", "value": "1"}]}, status=422)
    shared.post(f"/analyses/{handle}/table", {"table": "secrets"}, status=422)
    shared.post(f"/analyses/{handle}/table", {"table": "sets", "limit": 201}, status=422)
    none = shared.post(f"/analyses/{handle}/table", {"table": "sets", "filters": [{"column": "arm", "value": "absent"}]})
    assert none["total"] == 0 and none["rows"] == []


def test_explanations_match(shared, handles):
    _, handle, a = handles["ledger"]
    body = {"arm": "nine", "target": ["A", "D", "G"], "law": "mixed", "versus": ["A", "B", "D"]}
    out = shared.post(f"/analyses/{handle}/explain", body)
    want = dl.explain(a, arm="nine", target=["A", "D", "G"], law="mixed", versus=["A", "B", "D"]).to_json()
    assert out["contrast"]["total"]["exact"] == want["contrast"]["total"] == "0"
    parts = {r["task"]: r["weighted"]["exact"] for r in out["contrast"]["ledger"]}
    assert parts["P1"] == "-3/100" and parts["T2"] == "3/100"
    assert {c["item"]: c["value"]["exact"] for c in out["shapley"]} == want["shapley"]
    assert sum(Fraction(c["value"]["exact"]) for c in out["shapley"]) == Fraction(want["target_score"]) - Fraction(want["baseline"])
    shared.post(f"/analyses/{handle}/explain", {"arm": "nine", "target": ["A"], "law": "mixed", "task": "P1"}, status=422)
    shared.post(f"/analyses/{handle}/explain", {"arm": "nine", "target": ["A"]}, status=422)


def test_behavior_never_claims_exactness(shared, handles):
    _, handle, _ = handles["reworded"]
    out = shared.post(f"/analyses/{handle}/explain", {"arm": "fusion", "target": ["A", "B", "D"], "task": "P2"})
    text = str(out)
    assert "'exact': '" not in text
    example = next(o["example"] for o in out["operands"] if o["initial"] == ["A", "B", "D"])
    assert (example["fetched"], example["admitted"], example["evicted"], example["final"]) == (
        ["A", "F", "C"], ["F"], ["D"], ["A", "B", "F"])


@pytest.mark.parametrize("name", ["atlas", "ledger", "reworded"])
def test_lineage_reaches_the_trials(shared, handles, name):
    _, handle, a = handles[name]
    t = a.table
    arm = next(iter(t.arms))
    s = t.order(t.decisions[0])
    snap = shared.post(f"/analyses/{handle}/snapshot", {"arm": arm, "law": a.laws[0].id, "active": s})
    top = shared.post(f"/analyses/{handle}/lineage", {"lineageHandle": snap["lineageHandle"]})
    assert top["value"] == snap["aggregate"]
    total = sum(Fraction(o["coefficient"]) * Fraction(o["value"]["decimal"]) for o in top["operands"])
    assert abs(total - Fraction(snap["aggregate"]["decimal"])) < Fraction(1, 10**9)
    cell = shared.post(f"/analyses/{handle}/lineage", {"lineageHandle": top["operands"][0]["lineageHandle"]})
    trial = cell["operands"][0]["trial"]
    assert trial["status"] == "complete" and trial["initial"] == ([] if t.arms[arm].alias_empty else s)
    shared.post(f"/analyses/{handle}/lineage", {"lineageHandle": "n999999999"}, status=404)


def test_atlas_gate(shared, handles):
    run, handle, _ = handles["atlas"]
    study = shared.get(f"/analyses/{handle}")
    assert study["initial"]["arm"] == "cov0" and study["initial"]["active"] == ["m01", "m02"]
    assert (study["decisions"], study["diagnostics"]) == (3, 4) and study["synthetic"] is True
    acc = shared.get(f"/runs/{run}")["accounting"]
    assert (acc["logical_observations"], acc["analytic_cells"], acc["external_calls"], acc["reader_attempts"],
            acc["retrieval_calls"], acc["shared_observations"]) == (105, 63, 0, 21, 21, 21)
    want = {"cov0": ("1/3", "33.3"), "cov50": ("2/3", "66.7"), "cov1": ("1", "100.0"), "rules0": (None, "33.3"),
            "rules_search": (None, "66.7")}
    for arm, (exact, percent) in want.items():
        out = shared.post(f"/analyses/{handle}/snapshot", {"arm": arm, "law": "uniform", "active": ["m02", "m01"],
                                                          "inspectedItem": "m02", "focusTask": "q01"})
        assert out["active"] == ["m01", "m02"] and out["aggregate"]["exact"] == exact and out["tieCount"] == 3
        assert f"{float(out['aggregate']['decimal']) * 100:.1f}" == percent
        if arm == "cov0":
            i = out["impact"]
            assert (i["background"], i["with"]["exact"], i["without"]["exact"], i["delta"]["exact"]) == (["m01"], "1/3", "0", "1/3")
            assert i["withEligible"] and not i["withoutEligible"]
            assert [q["score"]["exact"] for q in out["tasks"]] == ["1", "0", "0"]
            # Exact-two decisions cannot simply drop an item; every alternative is another measured pair.
            row = next(x for x in out["items"] if x["item"] == "m02")
            assert row["toggle"]["eligible"] is False
            assert all(d["eligible"] and "m02" not in d["active"] for d in row["replacements"]) and row["replacements"]


def test_ledger_gate(shared, handles):
    _, handle, _ = handles["ledger"]
    study = shared.get(f"/analyses/{handle}")
    assert (study["decisions"], study["diagnostics"]) == (56, 37)
    q = {"table": "frontier", "limit": 200, "filters": [{"column": "row_type", "value": "arm"}, {"column": "law", "value": "mixed"}]}
    rows = {r["values"]["arm"]: r["values"] for r in shared.post(f"/analyses/{handle}/table", q)["rows"]}
    want = {"none": ("3/5", {"ABD"}), "half": ("47/60", {"ABD"}), "nine": ("93/100", {"ABD", "ADG", "ADH"}),
            "one": ("1", {"ADG", "ADH", "AEG", "AEH"})}
    for arm, (best, winners) in want.items():
        assert rows[arm]["B"]["exact"] == best and {"".join(w) for w in rows[arm]["winners"]} == winners
    q["filters"][0]["value"] = "supplied"
    row = next(r["values"] for r in shared.post(f"/analyses/{handle}/table", q)["rows"] if r["values"]["arm"] == "none")
    assert row["supplied"] == ["A", "B", "C"]
    assert [row[k]["exact"] for k in ("P", "W", "selection_gap", "commitment_gap")] == ["9/20", "1", "3/20", "2/5"]


def test_reworded_gate(shared, handles):
    run, handle, _ = handles["reworded"]
    study = shared.get(f"/analyses/{handle}")
    assert study["persisted"] is False and shared.get(f"/runs/{run}")["accounting"]["logical_observations"] == 1680
    score = {}
    for arm in ("search_only", "fusion"):
        out = shared.post(f"/analyses/{handle}/snapshot", {"arm": arm, "law": "mixed", "active": ["A", "B", "D"]})
        score[arm] = float(out["aggregate"]["decimal"])
        assert out["aggregate"]["exact"] is None
        if arm == "search_only":
            assert all(q["aliasOfEmpty"] for q in out["tasks"]) and any("ignores" in w for w in out["warnings"])
    assert score["search_only"] == 1 and round((score["fusion"] - score["search_only"]) * 100, 6) == -15


def test_unmeasured_and_invalid_selections(shared, handles):
    _, handle, _ = handles["ledger"]
    ok = {"arm": "nine", "law": "mixed", "active": ["A", "B", "C"]}
    for bad, code in (({"active": ["A", "B", "C", "D"]}, "NOT_MEASURED"), ({"active": ["A", "A", "B"]}, "UNKNOWN_MEMORY"),
                      ({"active": ["A", "Z"]}, "UNKNOWN_MEMORY"), ({"arm": "x"}, "UNKNOWN_CONDITION"),
                      ({"law": "x"}, "UNKNOWN_WORKLOAD"), ({"focusTask": "x"}, "UNKNOWN_REQUEST")):
        assert shared.post(f"/analyses/{handle}/snapshot", {**ok, **bad}, status=422)["code"] == code
    page = shared.post(f"/analyses/{handle}/snapshot", {**ok, "limit": 2, "focusTask": "T2"})
    assert len(page["tasks"]) == 2 and page["focus"]["task"] == "T2" and page["totalTasks"] == 6
    rest = shared.post(f"/analyses/{handle}/snapshot", {**ok, "limit": 2, "taskCursor": page["nextTaskCursor"]})
    assert rest["aggregate"] == page["aggregate"] and rest["tasks"][0]["task"] != page["tasks"][0]["task"]


def test_compare_aggregate_and_twins(shared, handles):
    runs = {k: v[0] for k, v in handles.items()}
    out = shared.post("/compare", {"leftRun": runs["atlas"], "rightRun": runs["atlas"], "requireParity": True})
    assert out["parity"] is True and out["provenanceDiffers"] is False
    different = shared.post("/compare", {"leftRun": runs["ledger"], "rightRun": runs["reworded"]})
    assert different["parity"] is None and different["differingAxes"]
    agg = shared.post("/aggregate", {"analysisHandles": [handles["atlas"][1]], "law": "uniform",
                                     "treatment": {"arm": "rules_search", "active": ["m01", "m02"]},
                                     "baseline": {"arm": "rules0", "active": ["m01", "m02"]}})
    assert agg["mean"]["decimal"].startswith("0.3333") and agg["independentGroups"] == 1
    assert agg["se"]["status"] == "unavailable" and agg["bootstrap"] is None
    same = {"original": runs["atlas"], "changed": runs["atlas"], "arm": "cov0", "initial": ["m01", "m02"]}
    assert "twins must" in shared.post("/twins", same, status=422)["message"]


def test_twins_match_the_engine(make, tmp_path):
    from conftest import design, ledger
    d = design([{"id": "gold", "reader": "ledger", "final_limit": 8}],
               coalitions={"mode": "full_game", "explain": "off", "pairs": False})
    first = dl.run(dl.plan(ledger(), d), out=tmp_path / "runs" / "base")
    second = dl.run(dl.plan(ledger(twin="B"), d), out=tmp_path / "runs" / "twin")
    c = make(runs_roots=(tmp_path / "runs",))
    ids = {i.path.name: i.handle for i in c.studio.ws.items("run")}
    out = c.post("/twins", {"original": ids["base"], "changed": ids["twin"], "arm": "gold", "initial": list("ABCDEFGH")})
    want = dl.twin_score(first, second, arm="gold", initial="ABCDEFGH")
    assert {r["task"]: (r["changedAnswer"], r["bothCorrect"]) for r in out["rows"]} == {
        k: (v["changed_answer"], v["both_correct"]) for k, v in want.items()}


def test_a_program_reader_without_answers_is_not_called_exact(shared, handles):
    study = shared.get(f"/analyses/{handles['reworded'][1]}")
    assert {a["scoreKind"] for a in study["arms"]} == {"graded_behavior"}
    assert all(not a["external"] for a in study["arms"])
