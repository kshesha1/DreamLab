"""The provably best fixed memory for a known set of questions. Needs scipy (the notebook extra)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from importlib import import_module

from ..errors import DreamLabError


def best_set(questions: Sequence[Collection[str]], cost: Mapping[str, int], budget: float) -> set[str]:
    """Cover the most questions without spending more than the budget.

    Each turn and each question is a yes/no variable. A question may be "yes" only if all its turns are.
    The solver must prove the answer optimal, otherwise this raises.
    """
    np, sparse, optimize = (import_module(name) for name in ("numpy", "scipy.sparse", "scipy.optimize"))
    turns = sorted({turn for needed in questions for turn in needed})
    if not turns or budget < 0:
        return set()
    column = {turn: i for i, turn in enumerate(turns)}
    size = len(turns) + len(questions)

    # One row per (question, needed turn): question - turn <= 0. One last row: total cost <= budget.
    links = [(column[turn], len(turns) + q) for q, needed in enumerate(questions) for turn in set(needed)]
    rules = sparse.lil_matrix((len(links) + 1, size))
    for row, (needed_turn, question) in enumerate(links):
        rules[row, needed_turn], rules[row, question] = -1, 1
    for turn in turns:
        rules[len(links), column[turn]] = cost[turn]

    goal = np.zeros(size)
    goal[len(turns):] = -1  # the solver minimizes
    solved = optimize.milp(goal, integrality=np.ones(size), bounds=optimize.Bounds(0, 1),
                           constraints=optimize.LinearConstraint(rules.tocsr(), -np.inf, [0] * len(links) + [budget]),
                           options={"mip_rel_gap": 0})
    if solved.status != 0:
        raise DreamLabError("PLAN_TOO_LARGE", "the best set was not proven optimal", stage="locomo")
    return {turn for turn in turns if solved.x[column[turn]] > 0.5}
