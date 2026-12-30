"""Offline LoCoMo pilot. A memory is a turn. A task requires all of its cited turns."""

from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from math import comb
from pathlib import Path
from typing import Any

from ..analysis import games
from ..errors import DreamLabError
from ..recovery.ideal import coverage
from ..schema.canonical import read_json

SAMPLE = Path(__file__).with_name("locomo_sample.json")


def load_questions(path: Path, sample: str, sessions: int) -> tuple[list[str], dict[int, list[str]], dict[str, int]]:
    """Freeze the candidate pool before reading QA. Keys are 1-based question numbers."""
    data = read_json(path)
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise DreamLabError("SCHEMA_INVALID", "expected a LoCoMo JSON array", stage="locomo")
    matches = [row for row in data if row.get("sample_id") == sample]
    if len(matches) != 1:
        raise DreamLabError("SCHEMA_INVALID", "select one existing LoCoMo sample", stage="locomo")
    convo, questions = matches[0].get("conversation"), matches[0].get("qa")
    if not isinstance(convo, dict) or not isinstance(questions, list) or not 1 <= sessions <= len(convo):
        raise DreamLabError("SCHEMA_INVALID", "check conversation, session count and qa", stage="locomo")
    turns: list[str] = []
    for i in range(1, sessions + 1):
        session = convo.get(f"session_{i}")
        if not isinstance(session, list) or not session:
            raise DreamLabError("CHECKPOINT_MISSING", f"missing or empty session {i}", stage="locomo")
        for turn in session:
            key = turn.get("dia_id") if isinstance(turn, dict) else None
            if not isinstance(key, str) or not key.strip():
                raise DreamLabError("SCHEMA_INVALID", "each turn needs a dia_id", stage="locomo")
            turns.append(key)
    pool = set(turns)
    if len(pool) != len(turns):
        raise DreamLabError("DUPLICATE_ID", "duplicate dialogue ID", stage="locomo")

    included: dict[int, list[str]] = {}
    excluded = Counter[str]()
    for number, question in enumerate(questions, 1):
        if not isinstance(question, dict) or type(question.get("category")) is not int:
            raise DreamLabError("SCHEMA_INVALID", f"invalid category at question {number}", stage="locomo")
        refs = question.get("evidence")
        if question["category"] not in (1, 2, 3, 4):
            excluded["other_category"] += 1
        elif not isinstance(refs, list) or not refs or not all(isinstance(t, str) and t for t in refs):
            excluded["no_valid_evidence"] += 1
        elif not pool.issuperset(refs):
            excluded["outside_or_unresolved"] += 1
        else:
            included[number] = list(dict.fromkeys(refs))
    if not included:
        raise DreamLabError("INSUFFICIENT_FUTURES", "no questions with usable citations at this checkpoint", stage="locomo")
    return turns, included, dict(excluded)


def _best(turns: list[str], questions: dict[int, list[str]], budget: int) -> list[dict[str, Any]]:
    """Visit each fixed-size decision once. Count tasks missing zero or at most one turn."""
    groups = Counter(frozenset(refs) for refs in questions.values())
    top: list[dict[str, Any]] = [
        {"lookup": label, "covered": -1, "winners": []} for label in ("none", "ideal_one")
    ]
    for selected in combinations(turns, budget):
        held = frozenset(selected)
        covered = extra = 0
        for required, count in groups.items():
            missing = len(required - held)
            if missing == 0:
                covered += count
            elif missing == 1:
                extra += count
        for result, count in zip(top, (covered, covered + extra), strict=True):
            if count > result["covered"]:
                result.update(covered=count, winners=[])
            if count == result["covered"]:
                result["winners"].append(list(selected))
    for result in top:
        first, *rest = result["winners"]
        common = set(first)
        for winner in rest:
            common.intersection_update(winner)
        result["in_every_best_set"] = [t for t in first if t in common]
    return top


def measure(path: Path = SAMPLE, sample: str = "conv-26", sessions: int = 6, budget: int = 3) -> dict[str, Any]:
    """Report exact Shapley values and best fixed sets under uniform question weights."""
    turns, questions, excluded = load_questions(path, sample, sessions)
    if not 0 <= budget <= len(turns):
        raise DreamLabError("INFEASIBLE_BUDGET", "budget must be between zero and the number of turns", stage="locomo")
    decisions = comb(len(turns), budget)
    if (decisions > 250_000 or decisions * max(len(questions), budget) > 12_000_000
            or max(map(len, questions.values())) > 10):
        raise DreamLabError("PLAN_TOO_LARGE", "this pilot is for small exact studies", stage="locomo",
                            remedy="Use fewer sessions or a smaller budget. No questions were silently sampled.")

    # Shapley is additive across questions. Uncited turns are null players for that
    # question, so an exact calculation needs only the cited turns, not 2**108 sets.
    credits = {turn: Fraction(0) for turn in turns}
    pairs: dict[tuple[str, str], Fraction] = defaultdict(Fraction)
    for refs in questions.values():
        values = {s: coverage(s, [refs]) for s in games.powerset(refs)}
        for turn, value in games.shapley(values, refs).items():
            credits[turn] += value / len(questions)
        for pair, interaction in games.sii(values, sorted(refs)).items():
            pairs[pair] += interaction / len(questions)

    ranking = sorted(turns, key=credits.__getitem__, reverse=True)
    singletons = sum(len(refs) == 1 for refs in questions.values())
    return {
        "metric": "joint_citation_coverage", "sample": sample, "sessions": sessions,
        "turns": len(turns), "budget": budget, "decisions": decisions, "weighting": "uniform",
        "questions": len(questions), "excluded": excluded, "evidence": {str(q): refs for q, refs in questions.items()},
        "best": _best(turns, questions, budget), "ideal_one_from_empty": singletons,
        "shapley": [{"turn": t, "credit": str(credits[t])} for t in ranking],
        "interactions": [{"turns": list(pair), "sii": str(score)} for pair, score in sorted(pairs.items(), key=lambda x: -x[1])],
    }


def summary(result: dict[str, Any]) -> str:
    total = result["questions"]
    lines = [
        f"LoCoMo {result['sample']} | first {result['sessions']} sessions | {result['turns']} turns | keep {result['budget']}",
        f"{total} equally weighted questions ({sum(result['excluded'].values())} excluded). "
        f"Sets tested: {result['decisions']:,}.",
        "A question counts when every cited turn is available. No LLM ran.",
    ]
    for row in result["best"]:
        label = "No lookup" if row["lookup"] == "none" else "One perfect lookup per question"
        winners = row["winners"]
        example = " + ".join(winners[0]) or "(empty)"
        lines.append(f"{label}: {row['covered']}/{total} ({row['covered'] / total:.1%}). "
                     f"Best sets: {len(winners)}. Example: {example}")
        if len(winners) > 1:
            common = " + ".join(row["in_every_best_set"]) or "none"
            lines.append(f"  In every winning set: {common}")
    lines.append(f"Even starting empty, one perfect lookup covers {result['ideal_one_from_empty']}/{total}.")
    lines.append("No lookup | Shapley credit over the full pool, in percentage points (first five shown)")
    for item in result["shapley"][:5]:
        refs = [q for q, ids in result["evidence"].items() if item["turn"] in ids]
        lines.append(f"  {item['turn']:<8} {float(Fraction(item['credit'])) * 100:6.2f}   "
                     f"Questions: {', '.join(refs) or 'none'}")
    if result["interactions"]:
        pair = result["interactions"][0]
        lines.append(f"Strongest pair (ties possible): {' + '.join(pair['turns'])}, "
                     f"interaction {float(Fraction(pair['sii'])) * 100:.2f} points.")
    return "\n".join([*lines, "Use --json for all ties, exact credits, interactions and evidence IDs."])
