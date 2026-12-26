from __future__ import annotations

import copy
import importlib.util
import json
import socket
from pathlib import Path

import pytest

from dreamlab import api
from dreamlab.schema.records import Budget, Case, Design, parse_record
from dreamlab.studies.ledger import build_case

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "examples" / "atlas"
# The engine tests run without the web packages, so the studio fixtures load only when those are present.
pytest_plugins = ["studio_tools"] if importlib.util.find_spec("fastapi") else []


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch):
    """Any attempt to reach a non-loopback host fails the test."""
    real = socket.socket.connect

    def guard(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("network access attempted")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guard)


@pytest.fixture
def atlas_json():
    return json.loads((ATLAS / "authored.json").read_text())


@pytest.fixture
def atlas_design():
    return api.load_design(ATLAS / "design.json")


def to_case(body) -> Case:
    return parse_record(Case, copy.deepcopy(body), stage="test")


def design(arms, **kw) -> Design:
    rows = [{"id": a["id"], "reader": a.get("reader", "coverage"),
             "recovery": a.get("recovery", {"kind": "none"}),
             **{k: v for k, v in a.items() if k not in ("id", "reader", "recovery")}} for a in arms]
    return parse_record(Design, {"schema": "dreamlab.design/1", "seed": 17, "arms": rows, **kw}, stage="test")


def ledger(**kw):
    return api.freeze(to_case(build_case(**kw)))


def trace_case(path=ATLAS / "trace.jsonl", out=None, **kw):
    kw = {"session": "demo", "through": "e03", "budget": Budget(limit=2), **kw}
    draft = api.from_trace(path, **kw)
    return draft, api.freeze(draft, out=out)


def scores(run, arm=None):
    """Raw stored outcomes keyed by coordinates, read independently of the analysis code."""
    store = run.open()
    try:
        rows = store.rows("SELECT t.arm_id a, t.set_key s, t.task_id q, t.repeat r, t.order_block b, g.num n, g.den d,"
                          " g.status st FROM trials t JOIN grades g USING(trial_id)")
        return {(r["a"], tuple(json.loads(r["s"])), r["q"], r["r"], r["b"]): (r["n"], r["d"], r["st"])
                for r in rows if arm in (None, r["a"])}
    finally:
        store.close()


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path
