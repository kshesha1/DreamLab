"""Execution of a persisted plan with isolated trials and reserved external calls."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..design.plan import IDEAL, Plan, PlannedArm, make_plan, plan_from_data
from ..errors import DreamLabError
from ..freeze import FrozenCase, build_files, build_manifest, freeze_case, load_frozen
from ..grading.typed import grade, grader_revision
from ..providers.core import BridgeResponse, Provider, TransientRejection, TransportFailure, UncertainCall, backoff
from ..readers.base import RENDERER_VERSION, ReaderResult, ReaderView, Registry, default_registry, render
from ..readers.model import ModelReader, reader_request
from ..recovery.ideal import analytic_score, distance
from ..recovery.lexical import (
    LEXICAL_KINDS,
    LexicalRetriever,
    ReadOnlyIndex,
    RecoveryLimits,
    RecoveryResult,
    SearchView,
    check_result,
)
from ..schema.canonical import canonical_text, derive_seed, digest, read_json, text_digest, write_json
from ..schema.records import Design, parse_record
from ..version import __version__
from .store import Store, owner_token, pico

RUN_SCHEMA = "dreamlab.run/1"


@dataclass(frozen=True)
class Run:
    path: Path
    plan: Plan
    manifest: dict[str, Any]

    @property
    def status(self) -> str:
        return str(self.manifest["status"])

    @property
    def complete(self) -> bool:
        return self.status == "complete"

    def open(self) -> Store:
        return Store(self.path / "run.sqlite")


@dataclass
class _Context:
    plan: Plan
    case: FrozenCase
    registry: Registry
    store: Store
    out: Path
    index: ReadOnlyIndex | None
    displays: dict[int, list[str]]
    sleep: Callable[[float], None]
    cache: dict[str, tuple[dict[str, Any], ReaderResult]] = field(default_factory=dict)


def environment() -> dict[str, Any]:
    return {"python": platform.python_version(), "implementation": sys.implementation.name,
            "sqlite": sqlite3.sqlite_version, "platform": sys.platform, "dreamlab": __version__}


def display_order(ids: tuple[str, ...], ordering: str, blocks: int, seed: int) -> dict[int, list[str]]:
    """Source order, or cyclic shifts of one seeded permutation of the complete candidate pool."""
    if ordering == "source":
        return {0: list(ids)}
    base = sorted(ids, key=lambda m: derive_seed(seed, "display", m))
    n = len(base)
    return {b: base[b % n:] + base[:b % n] for b in range(blocks)}


def check_unmodified(case: FrozenCase) -> None:
    """Reject both on-disk and in-memory changes made after freezing."""
    fresh = build_manifest(case.case, build_files(case.case))
    if fresh != case.manifest:
        raise DreamLabError("HASH_MISMATCH", "the frozen case changed in memory", stage="execute")
    if case.path is not None and load_frozen(case.path).manifest != case.manifest:
        raise DreamLabError("HASH_MISMATCH", "the frozen case changed on disk", stage="execute")


def _recover(ctx: _Context, arm: PlannedArm, initial: frozenset[str], request: str) -> RecoveryResult:
    kind = arm.recovery["kind"]
    if kind == "none":
        return RecoveryResult(tuple(m for m in ctx.case.ids if m in initial))
    assert ctx.index is not None
    limits = RecoveryLimits(arm.final_limit, ctx.case.budget.unit, ctx.case.costs,
                            arm.recovery.get("max_queries", 1), arm.recovery.get("candidate_depth"))
    retriever: Any = LexicalRetriever(kind) if kind in LEXICAL_KINDS else ctx.registry.retrievers[kind][1]
    out: RecoveryResult = retriever.recover(initial, SearchView(request), ctx.index, limits)
    check_result(out, initial, ctx.index.ids, limits)
    return out


def _trace(ctx: _Context, arm: PlannedArm, initial: frozenset[str], rec: RecoveryResult,
           display: list[str], supports: Any) -> dict[str, Any]:
    before = after = None
    if supports is not None:
        before, after = distance(initial, supports), distance(rec.final, supports)
    return {"ranked": list(rec.ranked), "scores": [repr(round(s, 12)) for s in rec.scores],
            "fetched": list(rec.fetched), "admitted": list(rec.admitted), "evicted": list(rec.evicted),
            "final": [m for m in display if m in rec.final], "skipped": [list(s) for s in rec.skipped],
            "queries": rec.queries, "stop": rec.stop, "initial_count": len(initial),
            "corpus_digest": ctx.index.digest if ctx.index else None,
            "covered_initial": None if before is None else before == 0,
            "covered_final": None if after is None else after == 0,
            "missing_before": before, "missing_after": after,
            "new_count": len(rec.admitted), "lost_count": len(rec.evicted)}


def _ask(ctx: _Context, arm: PlannedArm, view: ReaderView, trial: Any) -> tuple[ReaderResult, float]:
    """One logical read: bounded retries for explicit rejections, never for answers."""
    provider: Provider | None = ctx.registry.providers.get(arm.provider) if arm.provider else None
    price = pico(provider.max_call_cost() or Decimal(0)) if provider else 0
    timeout = float(provider.config.timeout_seconds) if provider else None
    if arm.reader == "model":
        assert provider is not None
        reader: Any = ModelReader(provider)
        reader_request(provider, view, int(trial["seed"]))  # size and scope checks precede any send
    else:
        reader = ctx.registry.readers[arm.reader].factory()
    for attempt in range(1, arm.max_retries + 2):
        number = ctx.store.begin_attempt(trial["trial_id"], external=arm.external, price=price, timeout=timeout)
        start = time.perf_counter()
        try:
            result: ReaderResult = reader.answer(view, seed=int(trial["seed"]))
            if not isinstance(result, ReaderResult) or not isinstance(result.text, str):
                raise TransportFailure("adapter returned an invalid result")
        except TransientRejection:
            ctx.store.end_attempt(trial["trial_id"], number, "transient_rejection", cost=Decimal(0))
            if attempt > arm.max_retries:
                raise DreamLabError("PROVIDER_UNAVAILABLE", "every attempt was rejected") from None
            ctx.sleep(backoff(attempt))
            continue
        except UncertainCall:
            ctx.store.end_attempt(trial["trial_id"], number, "uncertain")
            raise
        except TransportFailure as exc:
            ctx.store.end_attempt(trial["trial_id"], number, "transport_failure")
            raise DreamLabError("PROVIDER_UNAVAILABLE", str(exc)) from None
        except Exception:
            ctx.store.end_attempt(trial["trial_id"], number, "adapter_error")
            raise
        cost = Decimal(0) if provider is None else provider.actual_cost(_as_response(result))
        ctx.store.end_attempt(trial["trial_id"], number, "answered", cost=cost, request_id=result.request_id,
                              response_digest=text_digest(result.text))
        return result, time.perf_counter() - start
    raise AssertionError("unreachable")


def _as_response(result: ReaderResult) -> BridgeResponse:
    return BridgeResponse(result.text, result.model_revision, result.input_tokens, result.output_tokens)


def _retain(ctx: _Context, observation: str, view: ReaderView, result: ReaderResult) -> str:
    folder = ctx.out / "private" / "content"
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(ctx.out / "private", 0o700)
    path = folder / f"{observation}.json"
    write_json(path, {"payload": view.payload(), "response": result.text})
    os.chmod(path, 0o600)
    return f"private/content/{observation}.json"


def _execute(ctx: _Context, arm: PlannedArm, trial: Any) -> dict[str, Any]:
    tid = trial["trial_id"]
    initial = frozenset(_ids(trial["set_key"]))
    task = next(t for t in ctx.case.tasks if t.id == trial["task_id"])
    key = ctx.case.keys[task.id]
    if arm.analytic:
        rho = Fraction(arm.recovery["rho"]) if "rho" in arm.recovery else None
        assert key.supports is not None
        value = analytic_score(arm.recovery["kind"], initial, key.supports, rho)
        return {"trial_id": tid, "status": "complete", "grade": {
            "revision": "coverage/1", "kind": arm.score_kind, "status": "exact", "num": value.numerator,
            "den": value.denominator, "fields": {}, "error": None}}
    display = ctx.displays[trial["order_block"] if ctx.plan.data["design"]["ordering"] == "balanced"
                           and arm.score_kind == "graded_behavior" else min(ctx.displays)]
    rec = _recover(ctx, arm, initial, task.request)
    out: dict[str, Any] = {"trial_id": tid, "status": "complete", "elapsed": rec.elapsed,
                           "recovery": _trace(ctx, arm, initial, rec, display, key.supports)}
    if arm.reader == "coverage":
        assert key.supports is not None
        covered = int(distance(rec.final, key.supports) == 0)
        out["grade"] = {"revision": "coverage/1", "kind": arm.score_kind, "status": "exact", "num": covered,
                        "den": 1, "fields": {}, "error": None}
        return out
    texts = {m.id: m.text for m in ctx.case.memories}
    view = render(task, rec.final, texts, display, arm.renderer, arm.final_limit)
    fingerprint = digest([view.digest, arm.reader_revision, RENDERER_VERSION, arm.provider_digest])
    # Only declared-deterministic readers may share an observation, and only for identical input bytes.
    cached = ctx.cache.get(fingerprint) if arm.deterministic else None
    if cached:
        out["observation"], result = cached
    else:
        result, elapsed = _ask(ctx, arm, view, trial)
        # A shared observation is named by its input, so workers may finish in any order. Each user of it
        # submits the same row and the store keeps the first.
        observation = digest([None if arm.deterministic else tid, fingerprint, "observation"])[:32]
        ref = _retain(ctx, observation, view, result) if ctx.plan.data["design"]["retain_content"] else None
        out["observation"] = {
            "id": observation, "fingerprint": fingerprint, "response_digest": text_digest(result.text),
            "payload_ref": ref, "elapsed": elapsed,
            "settings": {"model_revision": result.model_revision, "seed_honored": result.seed_honored,
                         "evidence_tokens_upper_bound": sum(len(e.encode()) for e in view.evidence)},
            "usage": {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens}}
        if arm.deterministic:
            ctx.cache[fingerprint] = (out["observation"], result)
    out["observation_id"] = out["observation"]["id"]
    g = grade(result.text, dict(task.fields), key)
    out["grade"] = {"revision": grader_revision(key), "kind": arm.score_kind, "status": g.status, "num": g.score,
                    "den": 1, "fields": {"correct": g.correct, "null": g.nulls}, "error": g.error}
    return out


def _ids(key: str) -> list[str]:
    return list(json.loads(key))


def _guarded(ctx: _Context, arm: PlannedArm, trial: Any) -> dict[str, Any]:
    """Technical failures become technical states. They never become zero scores."""
    tid = trial["trial_id"]
    try:
        return _execute(ctx, arm, trial)
    except UncertainCall:
        return {"trial_id": tid, "status": "uncertain", "failure": "UNCERTAIN_CALL"}
    except DreamLabError as exc:
        if exc.code in ("BOUNDARY_VIOLATION", "HASH_MISMATCH"):
            ctx.store.finish([{"trial_id": tid, "status": "failed", "failure": exc.code}])
            raise
        return {"trial_id": tid, "status": "failed", "failure": exc.code}
    except Exception as exc:  # noqa: BLE001 - adapter code is arbitrary; keep only its type name
        return {"trial_id": tid, "status": "failed", "failure": f"ADAPTER_{type(exc).__name__}"[:64]}


def _work(ctx: _Context, owner: str, limits: dict[str, Any]) -> bool:
    arms = {a.id: a for a in ctx.plan.arms}
    calls = {a.id: 1 + a.max_retries for a in arms.values()}
    price: dict[str, int] = {}
    provider_cap: int | None = None
    provider_cost: int | None = None
    for a in arms.values():
        p = ctx.registry.providers.get(a.provider) if a.provider else None
        price[a.id] = pico(p.max_call_cost() or Decimal(0)) if p else 0
        if p is not None and a.external:
            provider_cap = min(p.config.max_calls, provider_cap if provider_cap is not None else p.config.max_calls)
            cost = pico(Decimal(p.config.max_cost_usd))
            provider_cost = min(cost, provider_cost if provider_cost is not None else cost)
    max_calls = min(limits["max_remote_calls"], provider_cap if provider_cap is not None else 10 ** 9)
    budget = pico(Decimal(limits["max_cost_usd"]))
    max_pico = min(budget, provider_cost if provider_cost is not None else budget)
    blocked = False
    while True:
        rows, limited = ctx.store.claim(owner, calls=calls, price=price, max_calls=max_calls, max_pico=max_pico)
        blocked |= limited
        if not rows:
            return blocked
        ctx.store.finish([_guarded(ctx, arms[r["arm_id"]], r) for r in rows])


def _write_manifest(out: Path, plan: Plan, store: Store, case_ref: str, blocked: bool) -> dict[str, Any]:
    row = store.run
    used_calls, used_pico = store.usage()
    manifest = {
        "schema": RUN_SCHEMA, "run_id": row["run_id"], "plan_digest": plan.digest, "status": row["status"],
        "seal_digest": row["seal_digest"], "counts": store.counts(), "failures": {
            r[0]: r[1] for r in store.rows("SELECT failure, COUNT(*) FROM trials WHERE status IN ('failed','uncertain') "
                                           "GROUP BY failure ORDER BY failure")}, "case_ref": case_ref,
        "case_manifest_digest": plan.data["case"]["manifest_digest"], "limits": plan.data["design"]["limits"],
        "limit_reached": blocked, "environment": environment(),
        "accounting": {
            "logical_observations": len(plan.trials),
            "analytic_cells": store.one("SELECT COUNT(*) FROM trials WHERE analytic=1 AND status='complete'"),
            "independent_observations": store.one("SELECT COUNT(*) FROM observations"),
            "shared_observations": store.one("SELECT COUNT(*) FROM trials WHERE observation_id IS NOT NULL")
            - store.one("SELECT COUNT(DISTINCT observation_id) FROM trials"),
            "reader_attempts": store.one("SELECT COUNT(*) FROM attempts"),
            "external_calls": used_calls, "charged_cost_usd_upper_bound": str(Decimal(used_pico) / 10 ** 12),
            "unknown_cost_attempts": store.one("SELECT COUNT(*) FROM attempts WHERE external=1 AND "
                                               "disposition='answered' AND observed_cost_usd IS NULL"),
            "retrieval_calls": store.one("SELECT COUNT(*) FROM recoveries WHERE json_extract(body,'$.queries')>0")},
        "timing": {"created": row["created"], "sealed": row["sealed"]}}
    write_json(out / "run.json", manifest, pretty=True)
    return manifest


def _drive(plan: Plan, case: FrozenCase, registry: Registry, store: Store, out: Path, owner: str, case_ref: str,
           workers: int, sleep: Callable[[float], None]) -> Run:
    kinds = {a.recovery["kind"] for a in plan.arms}
    index = ReadOnlyIndex({m.id: m.text for m in case.memories}) if kinds - {"none", *IDEAL} else None
    design = plan.data["design"]
    blocks = max(a.blocks for a in plan.arms)
    ctx = _Context(plan, case, registry, store, out, index,
                   display_order(case.ids, design["ordering"], blocks, design["seed"]), sleep)
    blocked = False
    try:
        if workers == 1:
            blocked = _work(ctx, owner, design["limits"])
        else:
            with ThreadPoolExecutor(workers) as pool:
                blocked = any([f.result() for f in [pool.submit(_work, ctx, owner, design["limits"])
                                                    for _ in range(workers)]])
        check_unmodified(case)
    finally:
        if index:
            index.close()
    store.close_run()
    return Run(out, plan, _write_manifest(out, plan, store, case_ref, blocked))


def _require_bound(plan: Plan) -> None:
    for a in plan.arms:
        if not a.bound:
            raise DreamLabError("PROVIDER_UNAVAILABLE", "the arm's provider is not bound", stage="execute",
                                object_id=a.id, remedy="Pass --provider NAME=FILE or register it in Python.")
        if a.external and a.provider and plan.data["summary"]["arms"][a.id].get("price_known") is False:
            raise DreamLabError("LIMIT_REACHED", "the provider price is unknown under a monetary cap",
                                stage="execute", object_id=a.id, remedy="Declare token prices or a zero-cost loopback.")


def run_plan(plan: Plan, *, out: Path, adapters: Registry | None = None, workers: int = 1,
             sleep: Callable[[float], None] = time.sleep) -> Run:
    if plan.case is None or plan.design is None:
        raise DreamLabError("SCHEMA_INVALID", "a loaded plan needs its frozen case", stage="execute")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise DreamLabError("DESTINATION_CONFLICT", "run destination is not empty", stage="execute",
                            object_id=out.name, remedy="Choose a new directory, or use `dreamlab resume`.")
    check_unmodified(plan.case)
    registry = adapters or plan.registry or default_registry()
    if make_plan(plan.case, plan.design, registry).digest != plan.digest:
        raise DreamLabError("HASH_MISMATCH", "adapters or inputs differ from the plan", stage="execute",
                            remedy="Plan again with the adapters used for execution.")
    _require_bound(plan)
    out.mkdir(parents=True, exist_ok=True)
    case = plan.case
    if case.path is None:
        case = freeze_case(case.case, out / "private" / "case")
        os.chmod(out / "private", 0o700)
    assert case.path is not None
    case_ref = os.path.relpath(case.path.resolve(), out.resolve())
    plan.save(out / "plan.json")
    store = Store(out / "run.sqlite", create=True)
    try:
        owner = owner_token()
        store.initialize(plan, environment(), owner)
        _write_manifest(out, plan, store, case_ref, False)
        return _drive(plan, case, registry, store, out, owner, case_ref, workers, sleep)
    finally:
        store.close()


def load_run(path: Path) -> Run:
    manifest = read_json(path / "run.json", stage="load")
    if not isinstance(manifest, dict) or manifest.get("schema") != RUN_SCHEMA:
        raise DreamLabError("SCHEMA_INVALID", "unsupported run manifest", stage="load", object_id=path.name)
    plan = plan_from_data(read_json(path / "plan.json", stage="load"))
    run = Run(path, plan, manifest)
    store = run.open()
    try:
        row = store.run
        if row["plan_digest"] != plan.digest or manifest["plan_digest"] != plan.digest \
                or manifest["seal_digest"] != row["seal_digest"]:
            raise DreamLabError("HASH_MISMATCH", "plan, manifest and database disagree", stage="load",
                                object_id=path.name)
        store.verify_seal()
    finally:
        store.close()
    return run


def resume_run(path: Path, *, adapters: Registry | None = None, case_dir: Path | None = None, workers: int = 1,
               retry_uncertain: bool = False, sleep: Callable[[float], None] = time.sleep) -> Run:
    """Continue outstanding work only when the case, plan and adapter revisions are unchanged."""
    manifest = read_json(path / "run.json", stage="resume")
    saved = plan_from_data(read_json(path / "plan.json", stage="resume"))
    case = load_frozen(case_dir or (path / manifest["case_ref"]).resolve())
    registry = adapters or default_registry()
    fresh = make_plan(case, parse_record(Design, saved.data["design"], stage="resume"), registry)
    if fresh.digest != saved.digest:
        raise DreamLabError("HASH_MISMATCH", "the case, design or adapter revisions differ from this run",
                            stage="resume", remedy="Restore the original inputs or start a new run.")
    store = Store(path / "run.sqlite")
    try:
        if store.run["plan_digest"] != saved.digest:
            raise DreamLabError("HASH_MISMATCH", "database belongs to a different plan", stage="resume")
        if store.run["status"] == "complete":
            store.verify_seal()
            return Run(path, saved, manifest)
        _require_bound(fresh)
        owner = owner_token()
        store.take_over(owner)
        if retry_uncertain:
            store.release_uncertain()
        return _drive(fresh, case, registry, store, path, owner, manifest["case_ref"], workers, sleep)
    finally:
        store.close()


def regrade(run: Run, case: FrozenCase) -> dict[str, int]:
    """Grade retained responses under a new key revision, keeping the original grades."""
    store = run.open()
    try:
        rows = store.rows("SELECT t.trial_id, t.task_id, o.payload_ref FROM trials t JOIN observations o "
                          "USING(observation_id) WHERE t.status='complete'")
        if any(r["payload_ref"] is None for r in rows):
            raise DreamLabError("REPLAY_REQUIRED", "responses were not retained, so a new grade needs a replay",
                                stage="grade", remedy="Rerun with the new key, or use --retain-content next time.")
        tally: dict[str, int] = {}
        tasks = {t.id: t for t in case.tasks}
        with store.tx() as c:
            for r in rows:
                body = read_json(run.path / r["payload_ref"], stage="grade")
                key = case.keys[r["task_id"]]
                g = grade(body["response"], dict(tasks[r["task_id"]].fields), key)
                tally[g.status] = tally.get(g.status, 0) + 1
                c.execute("INSERT OR IGNORE INTO grades VALUES(?,?,?,?,?,?,?,?)",
                          (r["trial_id"], grader_revision(key), "graded_behavior", g.status, g.score, 1,
                           canonical_text({"correct": g.correct, "null": g.nulls}), g.error))
        return tally
    finally:
        store.close()


__all__ = ["Run", "load_run", "regrade", "resume_run", "run_plan"]
