"""M01, M04, M06, M07, M09 against section 17 literals and the independent reference program."""

from __future__ import annotations

import subprocess
import sys
from collections import Counter
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path

import pytest
from conftest import ledger
from hypothesis import given
from hypothesis import strategies as st

from dreamlab.analysis import games as g
from dreamlab.analysis import optimize as o
from dreamlab.design.coalitions import closure, feasible_sets
from dreamlab.errors import DreamLabError
from dreamlab.recovery.ideal import coverage, distance
from dreamlab.schema.records import Budget

fs = frozenset
IDS = tuple("ABCDEFGH")
SUP = {q: [tuple(s)] for q, s in {"P1": "AB", "P2": "AC", "R1": "AD", "R2": "DE", "T1": "AF", "T2": "GH"}.items()}
TRIPLES = [fs(c) for c in combinations(IDS, 3)]


@pytest.fixture(scope="module")
def laws():
    return {w.id: w.p for w in ledger().laws}


def games(rho, players=IDS):
    return {q: {s: coverage(s, sup, F(rho)) for s in g.powerset(players)} for q, sup in SUP.items()}


def names(rows):
    return tuple("".join(sorted(s)) for s in rows)


def test_reference_program_output():
    out = subprocess.run([sys.executable, str(Path(__file__).with_name("reference_check.py"))],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    assert out[0] == "0 ('ABD',) 3/5 (21, 226, 173) 2/15" and out[-1] == "Reference checks passed."


def test_M01_counts():
    costs = dict.fromkeys(IDS, 1)
    triples = feasible_sets(IDS, costs, Budget(limit=3), 10_000)
    assert [len(x) for x in (triples, closure(triples, IDS, 10_000), closure([IDS], IDS, 10_000))] == [56, 93, 256]
    assert sum(len(set(a) & set(b)) == 2 for a, b in combinations(triples, 2)) == 420


@pytest.mark.parametrize("rho,best,winners,tally,gain", [
    ("0", "3/5", ("ABD",), (21, 226, 173), "2/15"), ("1/2", "47/60", ("ABD",), (105, 225, 90), "11/180"),
    ("9/10", "93/100", ("ABD", "ADG", "ADH"), (86, 276, 58), "7/900"),
    ("1", "1", ("ADG", "ADH", "AEG", "AEH"), (58, 269, 93), "0")])
def test_M04_every_recovery_row(laws, rho, best, winners, tally, gain):
    v = games(rho)
    rows = {z: o.restrict(o.mixture(v, p), TRIPLES) for z, p in laws.items()}
    top, ids = o.argmax(rows["mixed"])
    assert (top, names(ids)) == (F(best), winners)
    assert o.hindsight(v, laws["mixed"], TRIPLES) == 1
    counts = Counter()
    for s, t in combinations(TRIPLES, 2):
        if len(s & t) == 2:
            c, (i,), (j,) = s & t, s - t, t - s
            counts[o.reversal(g.swap(rows["publish_heavy"], c, i, j), g.swap(rows["reconcile_heavy"], c, i, j))] += 1
    assert (counts["flip"], counts["same"], counts["tie"]) == tally
    adapted, common, _ = o.adaptation(rows, dict.fromkeys(rows, F(1, 3)))
    assert adapted - common == F(gain)
    whole = g.shapley(o.mixture(v, laws["mixed"]), IDS)
    assert list(whole.values()) == [F(49, 120), F(3, 20), F(3, 40), F(9, 40), F(3, 40), F(1, 30), F(1, 60), F(1, 60)]


def test_13_3_top_individual_credit_is_not_the_optimum(laws):
    v = o.mixture(games(1), laws["mixed"])
    credit = g.shapley(v, IDS)
    top3 = fs(sorted(credit, key=lambda m: (-credit[m], m))[:3])
    assert top3 == fs("ABD") and v[top3] == F(29, 30) and v[fs("ADG")] == 1


def test_M04_exact_envelope(laws):
    segments = o.envelope(TRIPLES, SUP, laws["mixed"])
    assert [(str(s.low), str(s.high), names(s.winners)) for s in segments] == [
        ("0", "9/10", ("ABD",)), ("9/10", "9/10", ("ABD", "ADG", "ADH")), ("9/10", "1", ("ADG", "ADH")),
        ("1", "1", ("ADG", "ADH", "AEG", "AEH"))]
    assert o.coverage_game("ADG", SUP, laws["mixed"], F(19, 20)) == F(193, 200)
    assert o.envelope(TRIPLES, SUP, laws["mixed"], max_lines=3) is None


def test_17_2_values(laws):
    m = {z: o.restrict(o.mixture(games(0), p), TRIPLES) for z, p in laws.items()}
    assert [m["mixed"][fs(s)] for s in ("ABC", "ABD", "ADE", "ADG", "FGH")] == [
        F(9, 20), F(3, 5), F(9, 20), F(3, 10), F(1, 30)]
    assert sum(m["mixed"].values()) / 56 == F(6, 56)
    assert o.argmax(m["publish_heavy"]) == (F(4, 5), [fs("ABC")])
    assert o.argmax(m["reconcile_heavy"]) == (F(4, 5), [fs("ADE")])


def test_17_2_preference_crossover():
    signs = []
    for pub in (F(1, 2), F(3, 5), F(7, 10)):
        rec, aud = F(9, 10) - pub, F(1, 10)
        law = dict(zip(SUP, [x * w for x in (pub, rec, aud) for w in (F(2, 3), F(1, 3))], strict=True))
        d = g.swap(o.mixture(games(0), law), fs("AB"), "C", "D")
        assert d == pub - F(3, 5)
        signs.append(o.sign(d))
    assert signs == [-1, 0, 1]


def test_17_3_local_explanation(laws):
    v = o.mixture(games(0), laws["mixed"])
    assert g.shapley(v, "ABD") == {"A": F(3, 10), "B": F(3, 20), "D": F(3, 20)}
    assert g.sii(v, "ABD") == {("A", "B"): F(3, 10), ("A", "D"): F(3, 10), ("B", "D"): 0}


def test_10_2_pair_interaction_changes_sign_but_credit_does_not():
    for rho, sign in ((F(0), 1), (F(1, 2), 0), (F(1), -1)):
        v = games(rho)["P1"]
        assert g.interaction(v, fs(), "A", "B") == 1 - 2 * rho == sign
        assert g.shapley(v, "AB") == {"A": F(1, 2), "B": F(1, 2)}


def test_M06_alternative_supports():
    sup = [("A", "B"), ("C",)]
    assert [distance(s, sup) for s in ("", "A", "AB", "C")] == [1, 1, 0, 0]
    assert coverage("", sup, F(1, 3)) == F(1, 3) and coverage("", [()]) == 1
    assert coverage("", [("A", "B"), ("C", "D")], 1) == 0


@given(st.lists(st.integers(1, 6), min_size=1, max_size=7), st.integers(0, 12), st.booleans())
def test_M07_cost_families_match_brute_force(costs, limit, exact):
    ids = tuple(f"m{i}" for i in range(len(costs)))
    c = dict(zip(ids, costs, strict=True))
    budget = Budget(unit="cost", mode="exact" if exact else "at_most", limit=limit)
    brute = {s for s in (tuple(x) for k in range(len(ids) + 1) for x in combinations(ids, k))
             if (sum(c[m] for m in s) == limit if exact else sum(c[m] for m in s) <= limit)}
    if not brute:
        with pytest.raises(DreamLabError, match="INFEASIBLE"):
            feasible_sets(ids, c, budget, 10 ** 6)
    else:
        assert set(feasible_sets(ids, c, budget, 10 ** 6)) == brute


def test_M07_oversize_rejected_before_enumeration():
    ids = tuple(f"m{i}" for i in range(200))
    costs = dict.fromkeys(ids, 1)
    with pytest.raises(DreamLabError) as e:
        feasible_sets(ids, costs, Budget(limit=100), 20_000)
    assert e.value.code == "PLAN_TOO_LARGE" and e.value.details["required_sets"] > 10 ** 50
    with pytest.raises(DreamLabError):
        feasible_sets(ids, costs, Budget(unit="cost", mode="at_most", limit=100), 20_000)


def test_M09_missing_decision_is_never_zero():
    v = {fs("A"): F(1, 2)}
    with pytest.raises(DreamLabError) as e:
        o.restrict(v, [fs("A"), fs("B")])
    assert e.value.code == "INCOMPLETE_GRID" and e.value.details == [["B"]]
