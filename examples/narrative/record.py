"""Rebuild transcript.json from a small script. No language model is involved.

The script stands in for a provider. Its answers are synthetic, so nothing recorded here is
evidence about any model. Replaying the transcript still runs the real extraction, verification,
freezing, search and grading code, because only provider responses are recorded.

    python examples/narrative/record.py
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import replace
from pathlib import Path

import dreamlab as dl
from dreamlab.providers.recorded import TRANSCRIPT_SCHEMA, FakeTransport, entry
from dreamlab.schema.canonical import write_json

HERE = Path(__file__).parent


def _bind(memory: str, literal: str) -> dict:
    return {"memory": memory, "literal": literal, "occurrence": 0, "op": "copy"}


def _task(request: str, bindings: dict, supports: list) -> dict:
    return {"request": request, "fields": dict.fromkeys(bindings, "str"), "bindings": bindings,
            "supports": [supports], "uncertain": False}


PROPOSALS = [
    _task("Which city was chosen for Atlas, and who receives escalations?",
          {"city": _bind("m01", "Dublin"), "contact": _bind("m02", "Iris")}, ["m01", "m02"]),
    _task("Who receives escalations, and which day does support start?",
          {"contact": _bind("m02", "Iris"), "day": _bind("m03", "Monday")}, ["m02", "m03"]),
    # Deliberately invalid: this city never appears in the session, so the verifier must reject it.
    _task("Which backup city was chosen, and which day does support start?",
          {"city": _bind("m01", "Lisbon"), "day": _bind("m03", "Monday")}, ["m01", "m03"]),
]
PATTERNS = {"city": r"settled on (\w+)", "contact": r"escalations to (\w+)", "day": r"starts (\w+)"}


def script(request: dl.BridgeRequest) -> dl.BridgeResponse:
    payload = request.payload
    if request.operation == "extract":
        out: dict = {"ambiguities": [], "candidates": [
            {"event": e["id"], "quote": q, "occurrence": 0}
            for e in payload["events"] for q in re.findall(r"[^.]+\.", e["text"].strip())]}
        for c in out["candidates"]:
            c["quote"] = c["quote"].strip()
    elif request.operation == "construct":
        out = {"tasks": PROPOSALS}
    else:
        found = {f: re.search(PATTERNS[f], "\n".join(payload["evidence"])) for f in payload["fields"]}
        out = {f: m.group(1) if m else None for f, m in found.items()}
    return dl.BridgeResponse(json.dumps(out, sort_keys=True), "synthetic-script/1")


def main(target: Path = HERE / "transcript.json") -> None:
    entries: dict[str, dict] = {}

    def record(request: dl.BridgeRequest) -> dl.BridgeResponse:
        response = script(request)
        row = entry(request, response)
        entries[row["request_digest"]] = row
        return response

    provider = dl.open_provider(HERE / "provider_recorded.json", handler=record)
    provider = replace(provider, transport=FakeTransport(record, chat=False, external=False))
    draft = dl.from_trace(HERE / "trace.jsonl", session="ops-chat", through="e02", builder="model",
                          budget=dl.Budget(unit="items", mode="exact", limit=2), provider=provider)
    case = dl.freeze(draft, accept_provisional=True)
    registry = dl.default_registry()
    registry.add_provider("local", provider)
    with tempfile.TemporaryDirectory() as tmp:
        dl.run(dl.plan(case, dl.load_design(HERE / "design.json"), adapters=registry),
               out=Path(tmp) / "run", adapters=registry)
    write_json(target, {"schema": TRANSCRIPT_SCHEMA, "synthetic": True,
                        "note": "Scripted responses. No language model produced or was evaluated by this file.",
                        "entries": [entries[k] for k in sorted(entries)]}, pretty=True)
    print(f"Recorded {len(entries)} synthetic responses")


if __name__ == "__main__":
    main()
