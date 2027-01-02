"""The exact solver must agree with trying every possible set."""
from __future__ import annotations

import random
from itertools import combinations

import pytest

from dreamlab.studies.exact import best_set
from dreamlab.studies.locomo import SAMPLE, load_questions, measure

pytest.importorskip("scipy")


def covered(kept, questions):
    return sum(set(needed) <= set(kept) for needed in questions)


@pytest.mark.parametrize("seed", range(25))
def test_matches_every_set_with_unequal_costs(seed):
    rng = random.Random(seed)
    turns = list("abcdefgh")
    questions = [rng.sample(turns, rng.choice([1, 1, 2, 3, 4])) for _ in range(10)]
    cost = {turn: rng.randint(1, 9) for turn in turns}
    budget = rng.randint(0, 25) + 0.5
    best = max(covered(s, questions) for k in range(9) for s in combinations(turns, k)
               if sum(cost[t] for t in s) <= budget)
    kept = best_set(questions, cost, budget)
    assert sum(cost[t] for t in kept) <= budget
    assert covered(kept, questions) == best


@pytest.mark.parametrize("budget", [1, 2, 3])
def test_matches_the_exhaustive_pilot(budget):
    turns, questions, _ = load_questions(SAMPLE, "conv-26", 6)
    kept = best_set(list(questions.values()), dict.fromkeys(turns, 1), budget)
    assert covered(kept, questions.values()) == measure(budget=budget)["best"][0]["covered"]


def test_nothing_to_keep():
    assert best_set([], {}, 3) == set()
    assert best_set([["a"]], {"a": 1}, 0) == set()
