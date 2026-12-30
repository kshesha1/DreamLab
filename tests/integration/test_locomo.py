"""Independent checks for the small, offline citation experiment."""
from __future__ import annotations

import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from dreamlab.analysis import games
from dreamlab.analysis.optimize import argmax
from dreamlab.cli import main
from dreamlab.recovery.ideal import coverage
from dreamlab.studies.locomo import SAMPLE, measure


def test_readme_pilot(tmp_path):
    """A packaged entry point must work even when run outside this repository."""
    cli = Path(sys.executable).parent / "dreamlab"
    output = subprocess.check_output([str(cli), "measure"], cwd=tmp_path, text=True)
    assert "8/45" in output and "44/45" in output and "39/45" in output
    assert "No LLM ran" in output
    assert "In every winning set: D4:3 + D4:13" in output
    assert not list(tmp_path.iterdir())


def test_default_results_and_exact_credit():
    report = measure()
    assert (report["turns"], report["questions"], report["decisions"]) == (108, 45, 204156)
    assert report["excluded"] == {"other_category": 47, "no_valid_evidence": 2, "outside_or_unresolved": 105}
    assert [(r["covered"], len(r["winners"])) for r in report["best"]] == [(8, 7), (44, 4)]
    credit = {row["turn"]: Fraction(row["credit"]) for row in report["shapley"]}
    assert len(credit) == 108 and sum(credit.values()) == 1
    assert credit["D4:3"] == credit["D4:13"] == Fraction(7, 90)
    assert credit["D1:1"] == 0
    assert len(report["interactions"]) == 6
    assert {row["sii"] for row in report["interactions"]} == {"1/45"}


def write_case(tmp_path):
    # Exercise the raw format, using a repeated citation and a partially future task.
    turns = [{"dia_id": name, "text": "private text"} for name in ["a", "b", "c", "d"]]
    rows = [{"category": 1, "answer": "held out", "evidence": e}
            for e in [["a", "a"], ["a", "b"], ["c", "b", "a"], ["c", "z"]]]
    body = [{"sample_id": "demo", "conversation": {"session_1": turns, "session_2": [{"dia_id": "z"}]}, "qa": rows}]
    path = tmp_path / "study.json"
    path.write_text(json.dumps(body))
    return path


@pytest.mark.parametrize("budget", range(5))
def test_shortcut_matches_full_game_and_every_optimum(tmp_path, budget):
    report = measure(write_case(tmp_path), "demo", 1, budget)
    assert report["questions"] == 3 and report["excluded"] == {"outside_or_unresolved": 1}
    assert "held out" not in json.dumps(report) and "private text" not in json.dumps(report)
    players = ["a", "b", "c", "d"]
    for rho, row in enumerate(report["best"]):
        full = {s: sum(coverage(s, [q], rho) for q in ["a", "ab", "abc"]) / 3 for s in games.powerset(players)}
        best, winners = argmax({s: v for s, v in full.items() if len(s) == budget})
        assert row["covered"] == best * 3
        assert [frozenset(w) for w in row["winners"]] == winners
        if rho == 0:
            assert {i["turn"]: Fraction(i["credit"]) for i in report["shapley"]} == games.shapley(full, players)
            actual = {tuple(i["turns"]): Fraction(i["sii"]) for i in report["interactions"]}
            assert actual == {k: v for k, v in games.sii(full, players).items() if v}


def test_two_slots_and_no_writes(capsys):
    assert main(["measure", "--budget", "2", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and result["best"][0]["winners"] == [["D4:3", "D4:13"]]
    assert result["best"][0]["covered"] == 6


@pytest.mark.parametrize("args,code", [
    (["--sessions", "0"], "SCHEMA_INVALID"), (["--sample", "unknown"], "SCHEMA_INVALID"),
    (["--budget", "-1"], "INFEASIBLE_BUDGET"), (["--budget", "55"], "PLAN_TOO_LARGE"),
    (["--sessions", "19"], "PLAN_TOO_LARGE"), (["--data", "missing.json"], "SCHEMA_INVALID"),
])
def test_invalid_inputs_fail_explicitly(args, code, capsys):
    assert main(["measure", *args, "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == code


def test_projection_only_has_metadata():
    for sample in json.loads(SAMPLE.read_text()):
        assert set(sample) == {"sample_id", "conversation", "qa"}
        assert all(set(t) == {"dia_id"} for session in sample["conversation"].values() for t in session)
        assert all(set(q) == {"category", "evidence"} for q in sample["qa"])
