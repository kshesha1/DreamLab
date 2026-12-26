"""R01, R04 and the exact policy rules of sections 8.5 and 9.3."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from dreamlab.errors import DreamLabError
from dreamlab.grading.typed import grade
from dreamlab.readers.assignment import AssignmentReader
from dreamlab.readers.base import ReaderView
from dreamlab.recovery import lexical as lx
from dreamlab.schema.records import Key
from dreamlab.studies import ledger as study

FACTS = {k: t.format(study.BASE[k]) for k, t in study.TEMPLATES.items()}


@pytest.fixture(scope="module")
def index():
    return lx.ReadOnlyIndex(FACTS)


def limits(cap=3, costs=None, unit="items", depth=None):
    return lx.RecoveryLimits(cap, unit, costs or dict.fromkeys("ABCDEFGHxyz", 1), 1, depth)


@pytest.mark.parametrize("requests,expected", [
    (study.REQUESTS, "ABD CAF ADC EDA FAD HG"), (study.PARAPHRASES, "BAF AFC FAD EFD AF GH")])
def test_R01_first_three_hits(index, requests, expected):
    got = ["".join([i for i, _ in index.search(q)][:3]) for q in requests.values()]
    assert got == expected.split(), "ranking differs on this SQLite build; investigate before changing goldens"


def test_R01_query_construction(index):
    assert lx.query_terms("What is the A17's OWNER, a17?") == ["a17", "s", "owner"]
    assert index.search("the of and") == [] == index.search("日本語") == index.search("")
    assert index.search('" OR body:* NEAR( ; DROP TABLE facts --') is not None
    assert [i for i, _ in lx.ReadOnlyIndex({"b": "same word", "a": "same word"}).search("same")] == ["a", "b"]


def policy(kind, initial, ranked, **kw):
    r = lx.apply_policy(kind, frozenset(initial), list(ranked), limits(**kw))
    return "".join(sorted(r.final)), "".join(r.admitted), "".join(r.evicted), r.stop


@pytest.mark.parametrize("args,want", [
    (("lexical_only", "ABD", "FGH"), ("FGH", "FGH", "ABD", "matched")),
    (("lexical_only", "", "F"), ("F", "F", "", "matched")),
    (("lexical_replace_one", "ABD", "ABD"), ("ABD", "", "", "no_unseen_hit")),
    (("lexical_replace_one", "ABD", ""), ("ABD", "", "", "no_hits")),
    (("lexical_replace_one", "AB", "AC"), ("ABC", "C", "", "appended")),
    (("lexical_replace_one", "ABD", "ACB"), ("ABC", "C", "D", "replaced")),   # D is unranked, so worst
    (("lexical_replace_one", "ABD", "C"), ("ABC", "C", "D", "replaced")),     # all tie at infinity: largest ID
    (("lexical_replace_one", "ABD", "DBAC"), ("BCD", "C", "A", "replaced")),  # worst rank, forced even if worse
    (("lexical_fusion", "ABD", "AFC"), ("ABF", "F", "D", "fused")),           # D and B tie at 2/5; ID order keeps B
    (("lexical_fusion", "", ""), ("", "", "", "no_hits"))])
def test_R01_policies_on_frozen_rankings(args, want):
    assert policy(*args) == want


def test_R01_zero_capacity_and_overfull():
    for kind in lx.LEXICAL_KINDS:
        assert policy(kind, "", "ABC", cap=0)[0] == ""
    with pytest.raises(DreamLabError) as e:
        policy("lexical_replace_one", "ABDE", "C")
    assert e.value.code == "INCOMPATIBLE_ARM"


def test_R01_cost_packing_and_single_eviction():
    costs = {"x": 3, "y": 2, "z": 1, "A": 4, "B": 1}
    r = lx.apply_policy("lexical_only", frozenset(), list("xyz"), limits(4, costs, "cost"))
    assert r.final == ("x", "z") and r.skipped == (("y", "over_capacity"),)
    r = lx.apply_policy("lexical_replace_one", frozenset("AB"), list("yB"), limits(5, costs, "cost"))
    assert set(r.final) == {"B", "y"}  # removing B would not make room, so A is the only legal eviction
    r = lx.apply_policy("lexical_replace_one", frozenset("yz"), list("A"), limits(3, costs, "cost"))
    assert set(r.final) == {"y", "z"} and r.stop == "no_legal_substitution" and not r.admitted
    r = lx.apply_policy("lexical_fusion", frozenset("z"), list("xyAB"), limits(6, costs, "cost"))
    assert r.fetched == ("x", "y", "A") and set(r.final) == {"x", "y", "z"}


def test_R02_contract_violations_detected():
    base = lx.RecoveryResult(("A",), admitted=("A",), queries=1)
    corpus = frozenset("AB")
    lx.check_result(base, frozenset(), corpus, limits(1))
    for bad in (replace(base, final=("Z",), admitted=("Z",)), replace(base, final=("A", "B"), admitted=("A", "B")),
                replace(base, admitted=()), replace(base, queries=2), replace(base, ranked=("Z",)),
                replace(base, final=("A", "A"))):
        with pytest.raises(DreamLabError) as e:
            lx.check_result(bad, frozenset(), corpus, limits(1))
        assert e.value.code == "BOUNDARY_VIOLATION"


def test_fts5_missing_has_remedy(monkeypatch):
    monkeypatch.setattr(lx, "_CREATE", "CREATE VIRTUAL TABLE facts USING no_such_module(x)")
    assert not lx.fts5_available()
    with pytest.raises(DreamLabError) as e:
        lx.ReadOnlyIndex({"a": "b"})
    assert e.value.code == "FTS5_UNAVAILABLE" and e.value.exit_code == 4 and e.value.remedy


FIELDS = {"s": "str", "i": "int", "b": "bool", "n": "number"}
KEY = Key(answer={"s": "x", "i": 1, "b": True, "n": 200.0}, supports=None, tolerances={"n": "0.00000001"})
GOOD = {"s": "x", "i": 1, "b": True, "n": 200}


@pytest.mark.parametrize("change,status,error", [
    ({}, "correct", None), ({"n": 200.000000001}, "correct", None), ({"n": 200.0000001}, "wrong", "wrong_value"),
    ({"i": True}, "wrong", "wrong_type"), ({"b": 1}, "wrong", "wrong_type"), ({"i": 1.0}, "wrong", "wrong_type"),
    ({"i": "1"}, "wrong", "wrong_type"), ({"n": "200"}, "wrong", "wrong_type"), ({"n": True}, "wrong", "wrong_type"),
    ({"s": "X"}, "wrong", "wrong_value"), ({"s": None}, "abstain", None), ({"s": None, "i": 9}, "abstain", None),
    ({"z": 1}, "invalid", "extra_fields")])
def test_R04_typed_grades(change, status, error):
    g = grade(json.dumps({**GOOD, **change}), FIELDS, KEY)
    assert (g.status, g.error, g.score) == (status, error, int(status == "correct"))


@pytest.mark.parametrize("text", [
    "", "null", "[]", "3", "{", '{"s":"x"}', '```json\n{"s":"x"}\n```', json.dumps(GOOD) + " done",
    json.dumps(GOOD) * 2, '{"s":"x","s":"x","i":1,"b":true,"n":200}', '{"s":"x","i":1,"b":true,"n":NaN}',
    '{"s":"x","i":1,"b":true,"n":Infinity}', "[" * 100_000, '{"s":"x","b":true,"n":200,"i":' + "9" * 5000 + "}"])
def test_R04_invalid_structure(text):
    g = grade(text, FIELDS, KEY)
    assert (g.status, g.score) == ("invalid", 0)


def test_R04_extreme_numbers_do_not_crash():
    assert grade('{"s":"x","i":1,"b":true,"n":1e999999999}', FIELDS, KEY).status == "wrong"
    zero = Key(answer={"n": 0.3}, supports=None)
    assert grade('{"n":0.30}', {"n": "number"}, zero).score == 1
    assert grade('{"n":0.30000000000000004}', {"n": "number"}, zero).score == 0
    assert grade('  {"n":0.3}\n', {"n": "number"}, zero).score == 1


def test_assignment_reader_uses_only_visible_text():
    def ask(*evidence, request="For Atlas, return region and queue."):
        view = ReaderView(request, "", {}, {"region": "str", "queue": "str"}, evidence)
        return json.loads(AssignmentReader().answer(view, seed=0).text)
    r, q = "The Atlas region is eu.", "The Atlas queue is ops-7."
    assert ask(r, q) == {"region": "eu", "queue": "ops-7"}
    assert ask(r, q.replace("7", "8"))["queue"] == "ops-8"
    assert ask(r) == {"region": "eu", "queue": None}
    assert ask(r, r.replace("eu", "us"), q)["region"] is None
    assert ask(r.replace("Atlas", "Vega"), q)["region"] is None
    assert ask(r, q, request="Tell me things") == {"region": None, "queue": None}
