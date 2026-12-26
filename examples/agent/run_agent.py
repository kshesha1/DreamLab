"""Connect an existing agent and an existing search tool to the same experiment.

`FakeAgent` stands in for your agent. It is a small program, not a language model.

    python examples/agent/run_agent.py OUTPUT_DIRECTORY
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import dreamlab as dl

ATLAS = Path(__file__).parents[1] / "atlas"


class FakeAgent:
    """Replace with a client for your agent. Start a new session here and turn off its own memory."""

    received: list[dict] = []

    def __init__(self) -> None:
        self.session: list[str] = []

    def ask(self, prompt: dict) -> str:
        assert not self.session, "a session was reused between trials"
        self.session.append(prompt["request"])
        FakeAgent.received.append(prompt)
        facts = dict(re.findall(r"The \w+ (\w+) is (\S+)\.", "\n".join(prompt["evidence"])))
        return json.dumps({f: facts.get(f) for f in prompt["fields"]})


class AgentReader:
    """DreamLab builds a new reader for every trial, so every trial gets a new agent session."""

    def __init__(self) -> None:
        self.agent = FakeAgent()

    def answer(self, view: dl.ReaderView, *, seed: int) -> dl.ReaderResult:
        # This view is all the agent may see: no memory IDs, evidence labels, answers or weights.
        return dl.ReaderResult(self.agent.ask(view.payload()))


class LongestMatch:
    """Your own search. It receives the request and the shared candidate pool, never the evidence labels."""

    def recover(self, active: frozenset[str], request: dl.SearchView, index: dl.ReadOnlyIndex,
                limits: dl.RecoveryLimits) -> dl.RecoveryResult:
        words = set(re.findall(r"\w+", request.request.lower()))
        ranked = tuple(sorted(index.ids, key=lambda m: (-len(words & set(re.findall(r"\w+", index.text(m).lower()))), m)))
        new = next((m for m in ranked if m not in active), None)
        if new is None or limits.final_limit == 0:
            return dl.RecoveryResult(tuple(sorted(active)), ranked=ranked, queries=1, stop="nothing_new")
        drop = tuple(m for m in reversed(ranked) if m in active)[:max(0, len(active) + 1 - limits.final_limit)]
        final = tuple(sorted((active - set(drop)) | {new}))
        return dl.RecoveryResult(final, ranked=ranked, fetched=ranked, admitted=(new,), evicted=drop, queries=1, stop="replaced")


def main(out: Path) -> dl.Analysis:
    registry = dl.default_registry()
    registry.add_reader(dl.AdapterSpec("my_agent", "2026-01", deterministic=False), AgentReader)
    registry.add_retriever(dl.AdapterSpec("my_search", "1", deterministic=True), LongestMatch())
    case = dl.freeze(ATLAS / "authored.json", out=out / "case")
    design = dl.Design.model_validate_json(json.dumps({
        "schema": "dreamlab.design/1", "seed": 17, "coalitions": {"mode": "downward"},
        "arms": [{"id": "alone", "reader": "my_agent", "recovery": {"kind": "none"}, "repeats": 2},
                 {"id": "with_search", "reader": "my_agent", "recovery": {"kind": "my_search"}, "repeats": 2}]}))
    analysis = dl.analyze(dl.run(dl.plan(case, design, adapters=registry), out=out / "run", adapters=registry))
    print(dl.report(analysis))
    print("The agent received only:", sorted(FakeAgent.received[0]))
    return analysis


if __name__ == "__main__":
    main(Path(sys.argv[1]))
