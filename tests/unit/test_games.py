"""M02, M03, M08 and the identities of sections 10-12. Expected numbers are literals from the spec."""

from __future__ import annotations

from fractions import Fraction as F
from itertools import permutations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dreamlab.analysis import games as g
from dreamlab.analysis.optimize import mixture, net_score, rescue_harm, reversal, task_variation
from dreamlab.design.coalitions import draw_pair_backgrounds, draw_permutations
from dreamlab.errors import DreamLabError

fs = frozenset


def game(players, fn):
    return {s: F(fn(s)) for s in g.powerset(players)}


@pytest.mark.parametrize("row,credit,index", [
    ((0, 0, 0, 1), (F(1, 2), F(1, 2)), 1), ((0, 1, 1, 1), (F(1, 2), F(1, 2)), -1),
    ((0, 1, 0, 0), (F(1, 2), F(-1, 2)), -1), ((1, 1, 1, 1), (0, 0), 0), ((0, 1, 1, 0), (0, 0), -2)])
def test_M03_control_games(row, credit, index):
    v = dict(zip([fs(), fs("i"), fs("j"), fs("ij")], map(F, row), strict=True))
    assert tuple(g.shapley(v, "ij").values()) == credit
    assert g.interaction(v, fs(), "i", "j") == g.interaction(v, fs(), "j", "i") == index
    assert g.sii(v, "ij") == {("i", "j"): index}


def test_M02_three_way_requirement():
    v = game("ABC", lambda s: len(s) == 3)
    assert set(g.shapley(v, "ABC").values()) == {F(1, 3)} and set(g.sii(v, "ABC").values()) == {F(1, 2)}


values = st.fractions(min_value=-1, max_value=1, max_denominator=12)
tables = st.lists(values, min_size=16, max_size=16).map(lambda x: dict(zip(g.powerset("abcd"), x, strict=True)))


@settings(max_examples=40)
@given(tables, tables, st.fractions(min_value=0, max_value=1, max_denominator=9))
def test_M02_axioms(v, w, p):
    credit = g.shapley(v, "abcd")
    assert sum(credit.values()) == v[fs("abcd")] - v[fs()]  # efficiency against a nonzero baseline
    brute = {i: F(0) for i in "abcd"}
    for order in permutations("abcd"):
        for k, i in enumerate(order):
            brute[i] += (v[fs(order[:k + 1])] - v[fs(order[:k])]) / 24
    assert credit == brute == {i: g.shapley(v, "dcba")[i] for i in "abcd"}
    mixed = mixture({"v": v, "w": w}, {"v": p, "w": 1 - p})
    other = g.shapley(w, "abcd")
    assert g.shapley(mixed, "abcd") == {i: p * credit[i] + (1 - p) * other[i] for i in "abcd"}
    a, b = g.sii(v, "abcd"), g.sii(w, "abcd")
    assert g.sii(mixed, "abcd") == {k: p * a[k] + (1 - p) * b[k] for k in a}
    reverse = g.sii(v, "dcba")
    assert all(reverse[j, i] == x for (i, j), x in a.items())


def test_M02_dummy_symmetry_and_edges():
    v = game("abz", lambda s: F(1, 4) + (F(1, 2) if {"a", "b"} <= s else 0))
    credit = g.shapley(v, "abz")
    assert credit == {"a": F(1, 4), "b": F(1, 4), "z": 0}
    assert g.shapley(v, "") == {} and g.shapley(v, "a", fs("b")) == {"a": F(1, 2)}


def test_M03_missing_operands_are_listed():
    v = game("ab", len)
    del v[fs("b")]
    for call in (lambda: g.shapley(v, "ab"), lambda: g.interaction(v, fs(), "a", "b"), lambda: g.sii(v, "ab")):
        with pytest.raises(DreamLabError) as e:
            call()
        assert e.value.code == "MISSING_OPERAND" and e.value.details == [["b"]]


def three(s):
    return F(1, 8) + F(1, 2) * ({"A", "B"} <= s) + F(1, 4) * ("C" in s) - F(1, 8) * ({"B", "C"} <= s)


def test_M08_enumerated_orders_equal_exact():
    v = game("ABC", three)
    sampled = g.sampled_shapley(v, list(permutations("ABC")))
    assert {i: x.mean for i, x in sampled.items()} == g.shapley(v, "ABC")
    # Sizes 0 and 1 are equally likely, and both singletons-free backgrounds follow uniformly.
    assert g.sampled_sii(v, ("A", "B"), [(), "C"]).mean == g.sii(v, "ABC")["A", "B"]


def test_M08_fixed_seed_convergence_and_path_efficiency():
    v = game("ABC", three)
    exact, index = g.shapley(v, "ABC"), g.sii(v, "ABC")
    pooled = {i: [] for i in "ABC"}
    pair_pool = {k: [] for k in index}
    for seed in range(16):
        paths = draw_permutations(tuple("ABC"), 1024, seed)
        s = g.sampled_shapley(v, paths)
        assert sum(x.mean for x in s.values()) == v[fs("ABC")] - v[fs()]
        assert all(x.draws == 1024 and x.se is not None for x in s.values())
        for i in "ABC":
            pooled[i].append(s[i].mean)
        for k in index:
            pair_pool[k].append(g.sampled_sii(v, k, draw_pair_backgrounds(tuple("ABC"), k, 1024, seed)).mean)
    assert all(abs(sum(pooled[i]) / 16 - exact[i]) < F(3, 100) for i in "ABC")
    assert all(abs(sum(pair_pool[k]) / 16 - index[k]) < F(3, 100) for k in index)
    assert draw_permutations(tuple("ABC"), 50, 3) == draw_permutations(tuple("ABC"), 50, 3)


def test_M08_multiplicity_and_single_draw():
    v = game("AB", lambda s: F(len(s) == 2))
    dup = g.sampled_shapley(v, ["AB", "AB", "AB", "BA"])
    assert (dup["A"].mean, dup["B"].mean) == (F(1, 4), F(3, 4))
    assert g.sampled_shapley(v, ["AB"])["A"].se is None


def test_law_edges():
    a, b = {fs(): F(0)}, {fs("x"): F(1)}
    assert mixture({"a": a}, {"a": F(1), "gone": F(0)}) == a
    with pytest.raises(DreamLabError, match="unmeasured"):
        mixture({"a": a}, {"a": F(1, 2), "gone": F(1, 2)})
    with pytest.raises(DreamLabError):
        mixture({"a": a}, {"a": F(1, 2)})
    assert mixture({"a": a, "b": b}, {"a": F(1, 2), "b": F(1, 2)}) == {}


def test_variation_reversal_rescue_and_net():
    law = {"a": F(1, 2), "b": F(1, 4), "c": F(1, 4)}
    v = task_variation({"a": F(1), "b": F(-1), "c": F(0)}, law)
    assert v == {"mean": F(1, 4), "variance": F(11, 16), "positive": F(1, 2), "zero": F(1, 4), "negative": F(1, 4)}
    assert [reversal(F(a), F(b)) for a, b in ((1, -1), (1, 0), (-1, -2))] == ["flip", "tie", "same"]
    assert reversal(F(1, 100), F(-1), F(1, 50)) == "tie"
    r = rescue_harm({"a": F(0), "b": F(1), "c": F(1)}, {"a": F(1), "b": F(0), "c": F(1)}, law)
    assert r == {"rescue": F(1, 2), "harm": F(1, 4), "both_correct": F(1, 4), "both_wrong": 0}
    with pytest.raises(ValueError):
        rescue_harm({"a": F(1, 2)}, {"a": F(1)}, {"a": F(1)})
    assert net_score(F(1), cost=F(1), seconds=F(2), cost_rate=F(1, 10), second_rate=F(1, 100),
                     preparation_cost=F(4), reuse_count=2) == F(1) - F(3, 10) - F(2, 100)
