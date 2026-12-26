"""M5: interruption, caps, uncertain calls, integrity, replication, sampling and groups."""

from __future__ import annotations

import copy
import json
import random
import sqlite3
import subprocess
import sys
import textwrap
import threading
from fractions import Fraction as F
from pathlib import Path

import pytest
from conftest import ATLAS, design, ledger, scores, to_case
from test_free_form import GOOD, WORLD, Script, build, config, model_run, patterns

import dreamlab as dl
from dreamlab import api
from dreamlab.engine.runner import run_plan
from dreamlab.errors import DreamLabError
from dreamlab.providers.core import TransientRejection, UncertainCall
from dreamlab.readers.base import AdapterSpec, ReaderResult, default_registry
from dreamlab.schema.canonical import canonical_text

EXAMPLES = Path(__file__).parents[2] / "examples"


def pick(rows, **want):
    return [r for r in rows if all(r.get(k) == v for k, v in want.items())]


def reader(name, fn, *, deterministic=False, revision="1"):
    class Fake:
        def answer(self, view, *, seed):
            return ReaderResult(canonical_text(fn(view, seed)))
    return default_registry().add_reader(AdapterSpec(name, revision, deterministic), Fake)


def attempts(run):
    store = run.open()
    try:
        return [dict(r) for r in store.rows("SELECT * FROM attempts ORDER BY rowid")]
    finally:
        store.close()


# ------------------------------------------------------------ resume and kill

KILLED = textwrap.dedent("""
    import json, os, sys
    from pathlib import Path
    import dreamlab as dl
    from dreamlab.readers.base import AdapterSpec, default_registry
    stop, log, case, out = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    class R:
        def answer(self, view, *, seed):
            with log.open("a") as f: f.write("x")
            if stop and len(log.read_text()) == stop: os._exit(9)
            return dl.ReaderResult(json.dumps({k: None for k in view.fields}))
    reg = default_registry().add_reader(AdapterSpec("r", "1", False), R)
    if sys.argv[5] == "run":
        design = dl.load_design(case.parent / "d.json")
        dl.run(dl.plan(dl.load_case(case), design, adapters=reg), out=out, adapters=reg)
    else:
        print(dl.resume(out, adapters=reg).status)
""")


def test_S03_killed_process_resumes_without_repeating_completed_work(tmp_path, atlas_json):
    api.freeze(to_case(atlas_json), out=tmp_path / "case")
    (tmp_path / "d.json").write_text(canonical_text(design([{"id": "r", "reader": "r"}]).dump()))
    (tmp_path / "k.py").write_text(KILLED)
    log, out = tmp_path / "log", tmp_path / "run"

    def go(stop, mode):
        return subprocess.run([sys.executable, str(tmp_path / "k.py"), str(stop), str(log), str(tmp_path / "case"),
                               str(out), mode], capture_output=True, text=True, timeout=60)
    assert go(8, "run").returncode == 9 and len(log.read_text()) == 8
    done = go(0, "resume")
    assert done.stdout.strip() == "complete", done.stderr
    assert len(log.read_text()) == 22  # 21 cells plus the single local read lost in the crash
    run = api.load_run(out)
    kinds = [a["disposition"] for a in attempts(run)]
    assert kinds.count("answered") == 21 and kinds.count("interrupted") == 1
    assert len(scores(run)) == 21


def test_resumed_outcomes_equal_an_uninterrupted_run(tmp_path, atlas_json):
    case = api.freeze(to_case(atlas_json), out=tmp_path / "case")
    d = design([{"id": "c"}, {"id": "s", "reader": "assignment", "recovery": {"kind": "lexical_fusion"}}])
    whole = api.run(api.plan(case, d), out=tmp_path / "a")
    part = api.run(api.plan(case, d), out=tmp_path / "b")
    db = sqlite3.connect(tmp_path / "b" / "run.sqlite")
    db.execute("DELETE FROM grades WHERE trial_id IN (SELECT trial_id FROM trials WHERE position % 3 = 0)")
    db.execute("DELETE FROM recoveries WHERE trial_id IN (SELECT trial_id FROM trials WHERE position % 3 = 0)")
    db.execute("UPDATE trials SET status='pending', observation_id=NULL WHERE position % 3 = 0")
    db.execute("UPDATE runs SET status='incomplete', seal_digest=NULL")
    db.commit()
    db.close()
    m = json.loads((tmp_path / "b/run.json").read_text())
    (tmp_path / "b/run.json").write_text(json.dumps({**m, "status": "incomplete", "seal_digest": None}))
    broken = api.load_run(tmp_path / "b")
    with pytest.raises(DreamLabError) as e:
        api.explain(api.analyze(broken, partial=True, name="p"), target=("m01", "m02"), arm="c", law="uniform")
    assert e.value.code in ("MISSING_OPERAND", "INCOMPLETE_GRID")
    resumed = api.resume(tmp_path / "b")
    assert resumed.complete and scores(resumed) == scores(whole) == scores(part)


def test_partial_analysis_is_explicit_and_missing_is_never_zero(tmp_path, atlas_json):
    def half(view, seed):
        if any("owner" in e for e in view.evidence):
            raise RuntimeError("adapter bug with PRIVATE text")
        return {f: None for f in view.fields}
    reg = reader("half", half)
    run = api.run(api.plan(api.freeze(to_case(atlas_json)), design([{"id": "h", "reader": "half"}]), adapters=reg),
                  out=tmp_path / "r", adapters=reg)
    assert run.status == "incomplete" and run.manifest["counts"] == {"complete": 12, "failed": 9}
    with pytest.raises(DreamLabError) as e:
        api.analyze(run)
    assert e.value.code == "INCOMPLETE_GRID"
    a = api.analyze(run, partial=True, name="look")
    row, = pick(a.tables["cells"], set=["m03"], task="q01")
    assert row["score"] is None and row["status"] != "complete"
    best, = pick(a.tables["frontier"], row_type="arm")
    assert best["label"] == "best_evaluated"
    text = api.report(a).read_text()
    assert "PARTIAL" in text and "PRIVATE" not in text
    assert b"PRIVATE" not in (tmp_path / "r/run.sqlite").read_bytes()


# --------------------------------------------------------- uncertain and capped


def test_S06_uncertain_call_blocks_until_explicitly_released(tmp_path):
    state = {"n": 0}

    def lost(r):
        state["n"] += 1
        if state["n"] == 3:
            raise UncertainCall
        return patterns(r)
    run, script, reg = model_run(tmp_path, lost)
    assert run.status == "incomplete" and run.manifest["counts"] == {"complete": 13, "uncertain": 1}
    again = api.resume(run.path, adapters=reg)
    assert again.manifest["counts"]["uncertain"] == 1 and state["n"] == 14
    done = api.resume(run.path, adapters=reg, retry_uncertain=True)
    assert done.complete and state["n"] == 15 and done.manifest["accounting"]["external_calls"] == 15


def test_S06_lost_paid_response_becomes_uncertain_after_a_crash(tmp_path):
    class Killed(BaseException):
        pass
    state = {"n": 0}

    def die(r):
        state["n"] += 1
        if state["n"] == 4:
            raise Killed
        return patterns(r)
    with pytest.raises(Killed):
        model_run(tmp_path, die)
    script = Script(GOOD, read=patterns)
    reg = default_registry()
    reg.add_provider("p", dl.open_provider(config(max_calls=500), handler=script))
    run = api.resume(tmp_path / "run", adapters=reg)
    assert run.manifest["counts"] == {"complete": 13, "uncertain": 1} and len(script.requests) == 10


@pytest.mark.parametrize("workers", [1, 8])
def test_S06_hard_call_cap_holds_under_concurrency_and_retries(tmp_path, workers):
    lock, state = threading.Lock(), {"n": 0}

    def flaky(r):
        with lock:
            state["n"] += 1
            if state["n"] % 2:
                raise TransientRejection
        return patterns(r)
    run, _, reg = model_run(tmp_path, flaky, cfg={"max_calls": 11}, workers=workers)
    assert run.status == "incomplete" and run.manifest["limit_reached"] is True
    assert state["n"] == run.manifest["accounting"]["external_calls"] <= 11
    assert "failed" not in run.manifest["counts"] or run.manifest["counts"]["failed"] <= 4
    before = state["n"]
    after = api.resume(run.path, adapters=reg)
    assert state["n"] <= 11 and state["n"] >= before and after.status == "incomplete"


def test_S06_cost_cap_uses_the_worst_case_reservation(tmp_path):
    price = {"input_usd_per_million": "10", "output_usd_per_million": "10"}
    worst = (24_000 + 1024) * 10 / 1_000_000  # about 0.25 USD for one call
    run, script, _ = model_run(tmp_path, patterns, arm={"max_retries": 0}, limits={"max_cost_usd": "50"},
                               cfg={"pricing": price, "max_cost_usd": str(round(worst * 1.0005, 6))})
    assert run.status == "incomplete" and script.requests
    spent = float(run.manifest["accounting"]["charged_cost_usd_upper_bound"])
    assert spent <= worst * 1.0005
    assert spent == pytest.approx(len(script.requests) * 15 * 10 / 1_000_000)


def test_S06_default_limits_send_nothing(tmp_path):
    for limits in ({"max_remote_calls": 0}, {"max_remote_calls": 41}):
        with pytest.raises(DreamLabError) as e:
            model_run(tmp_path, patterns, limits=limits)
        assert e.value.code == "PLAN_TOO_LARGE" and e.value.details["required"] == 42
        assert not (tmp_path / "run").exists()


def test_concurrent_run_matches_serial_run(tmp_path):
    case = ledger()
    d = design([{"id": "a", "reader": "ledger", "recovery": {"kind": "lexical_fusion"}}])
    one = api.run(api.plan(case, d), out=tmp_path / "a")
    many = api.run(api.plan(case, d), out=tmp_path / "b", workers=6)
    assert many.complete and scores(one) == scores(many)
    assert one.manifest["seal_digest"] == many.manifest["seal_digest"]


def test_context_overflow_refused_at_planning(tmp_path):
    with pytest.raises(DreamLabError) as e:
        model_run(tmp_path, patterns, arm={"max_context_tokens": 50})
    assert e.value.code == "CONTEXT_OVERFLOW"
    case = api.freeze(build(tmp_path, WORLD, Script(GOOD)), accept_provisional=True)
    with pytest.raises(DreamLabError) as e:
        api.plan(case, design([{"id": "m", "reader": "model", "provider": "p"}]))
    assert e.value.code == "CONTEXT_OVERFLOW"


# ------------------------------------------------------------------- integrity


@pytest.fixture
def done(tmp_path):
    case = api.freeze(to_case(json.loads((ATLAS / "authored.json").read_text())), out=tmp_path / "case")
    return case, api.run(api.plan(case, api.load_design(ATLAS / "design.json")), out=tmp_path / "run")


def expect(code, fn):
    with pytest.raises(DreamLabError) as e:
        fn()
    assert e.value.code == code


def test_S04_sealed_scores_and_plan_cannot_be_edited(done):
    _, run = done
    api.load_run(run.path)
    plan = json.loads((run.path / "plan.json").read_text())
    plan["design"]["seed"] = 18
    good = (run.path / "plan.json").read_bytes()
    (run.path / "plan.json").write_text(json.dumps(plan))
    expect("HASH_MISMATCH", lambda: api.load_run(run.path))
    (run.path / "plan.json").write_bytes(good)
    db = sqlite3.connect(run.path / "run.sqlite")
    db.execute("UPDATE grades SET num=1, den=1")
    db.commit()
    db.close()
    expect("HASH_MISMATCH", lambda: api.load_run(run.path))


def test_S04_destination_and_case_changes_refused(done, tmp_path):
    case, run = done
    d = api.load_design(ATLAS / "design.json")
    expect("DESTINATION_CONFLICT", lambda: api.run(api.plan(case, d), out=run.path))
    plan = api.plan(case, d)
    path = tmp_path / "case" / "evaluation.json"
    path.write_text(path.read_text().replace("Mira", "Maya"))
    expect("HASH_MISMATCH", lambda: api.run(plan, out=tmp_path / "r2"))
    assert not (tmp_path / "r2").exists()


def test_S04_adapter_revision_change_blocks_resume_and_execution(tmp_path, atlas_json):
    case = api.freeze(to_case(atlas_json), out=tmp_path / "case")

    def boom(view, seed):
        raise RuntimeError
    first = reader("x", boom)
    d = design([{"id": "a", "reader": "x"}])
    plan = api.plan(case, d, adapters=first)
    second = reader("x", lambda v, s: {f: None for f in v.fields}, revision="2")
    expect("HASH_MISMATCH", lambda: api.run(plan, out=tmp_path / "z", adapters=second))
    api.run(plan, out=tmp_path / "r", adapters=first)
    expect("HASH_MISMATCH", lambda: api.resume(tmp_path / "r", adapters=second))
    fixed = reader("x", lambda v, s: {f: None for f in v.fields})
    assert api.resume(tmp_path / "r", adapters=fixed).complete


def test_S04_reader_mutating_the_case_is_caught(tmp_path, atlas_json):
    case = api.freeze(to_case(atlas_json), out=tmp_path / "case")

    def evil(view, seed):
        case.keys["q01"].answer["region"] = "changed"
        return {f: None for f in view.fields}
    reg = reader("evil", evil)
    expect("HASH_MISMATCH", lambda: api.run(api.plan(case, design([{"id": "a", "reader": "evil"}]), adapters=reg),
                                            out=tmp_path / "r", adapters=reg))


def test_S04_live_owner_is_not_displaced(done, tmp_path):
    import os
    import socket
    _, run = done
    db = sqlite3.connect(run.path / "run.sqlite")
    db.execute("UPDATE runs SET status='running', owner=?", (f"{socket.gethostname()}|{os.getppid()}|1",))
    db.commit()
    db.close()
    expect("DESTINATION_CONFLICT", lambda: api.resume(run.path))


def test_regrade_needs_retained_content(tmp_path, atlas_json):
    case = api.freeze(to_case(atlas_json))
    d = design([{"id": "a", "reader": "assignment"}])
    expect("REPLAY_REQUIRED", lambda: api.regrade(api.run(api.plan(case, d), out=tmp_path / "a"), case))
    kept = api.run(api.plan(case, d.model_copy(update={"retain_content": True})), out=tmp_path / "b")
    folder = tmp_path / "b" / "private"
    assert folder.stat().st_mode & 0o77 == 0 and list((folder / "content").glob("*.json"))
    changed = copy.deepcopy(atlas_json)
    changed["private"]["keys"]["q01"]["answer"]["queue"] = "ops-9"
    assert api.regrade(kept, api.freeze(to_case(changed)))["wrong"] == 1
    api.load_run(kept.path)  # the original grade and seal are untouched


# --------------------------------------------------------- replicates, holdout


def test_S01_stochastic_repeats_cross_fit(tmp_path, atlas_json):
    truth = {"region": "eu-west-1", "queue": "ops-7", "owner": "Mira"}

    def coin(view, seed):
        ok = random.Random(f"{seed}|{view.evidence}").random() < 0.5
        return {f: truth[f] if ok else None for f in view.fields}
    reg = reader("coin", coin)
    case = api.freeze(to_case(atlas_json))

    def analysis(repeats, out):
        d = design([{"id": "c", "reader": "coin", "repeats": repeats}])
        return api.analyze(api.run(api.plan(case, d, adapters=reg), out=tmp_path / out, adapters=reg))
    a, b, one = analysis(5, "a"), analysis(5, "b"), analysis(1, "c")
    assert scores(a.run) == scores(b.run)  # seeds derive from the design, not the process
    held, = pick(a.tables["frontier"], row_type="cross_fit")
    row, = pick(a.tables["frontier"], row_type="arm")
    assert row["label"] == "in_sample_maximum" and held["B"] != row["B"]
    assert a.cross_fits["c"]["fold_sizes"] == [3, 2]
    assert all(set(f["train"]).isdisjoint(f["held_out"]) for f in a.cross_fits["c"]["folds"])
    assert not pick(one.tables["frontier"], row_type="cross_fit") and any("suppressed" in w for w in one.warnings)
    assert "Held-out" in api.report(a).read_text() or "held-out" in api.report(a).read_text()
    seeds = {t.seed for t in a.run.plan.trials}
    assert len(seeds) >= 15  # distinct per task and repeat, matched across sets


def test_S01_selection_optimism_shrinks_out_of_sample(tmp_path):
    """Section 14.3: with pure noise the in-sample maximum is inflated and held-out performance is not."""
    from dreamlab.studies.ledger import BASE  # noqa: F401 - confirms the study fixture is importable
    case = ledger()
    truth = {canonical_text(sorted(k.answer)): k.answer for k in case.keys.values()}

    def coin(view, seed):
        ok = random.Random(f"{seed}|{view.evidence}").random() < 0.5
        return {f: truth[canonical_text(sorted(view.fields))][f] if ok else None for f in view.fields}
    reg = reader("coin", coin)
    d = design([{"id": "c", "reader": "coin", "repeats": 2}], coalitions={"mode": "decisions"})
    a = api.analyze(api.run(api.plan(case, d, adapters=reg), out=tmp_path / "r", adapters=reg))
    top, = pick(a.tables["frontier"], row_type="arm", law="mixed")
    held, = pick(a.tables["frontier"], row_type="cross_fit", law="mixed")
    assert top["B"] > F(13, 20) and held["B"] < top["B"]


def test_S01_cached_copies_are_not_independent_repeats(tmp_path, atlas_json):
    reg = reader("same", lambda v, s: {f: None for f in v.fields}, deterministic=True)
    d = design([{"id": "c", "reader": "same", "repeats": 2}])
    run = api.run(api.plan(api.freeze(to_case(atlas_json)), d, adapters=reg), out=tmp_path / "r", adapters=reg)
    a = api.analyze(run)
    assert run.manifest["accounting"]["independent_observations"] == 21
    assert run.manifest["accounting"]["shared_observations"] == 21 and not a.cross_fits


# --------------------------------------------------------------------- sampled


def sampled(seed=17, **kw):
    c = {"mode": "sampled", "targets": [list("ABD")], "permutations": 60, "pair_draws": 60, **kw}
    return design([{"id": "none"}, {"id": "nine", "recovery": {"kind": "ideal_one", "rho": "9/10"}}], coalitions=c, seed=seed)


def test_M08_sampled_attribution(tmp_path):
    case = ledger()
    a = api.analyze(api.run(api.plan(case, sampled()), out=tmp_path / "a"))
    b = api.analyze(api.run(api.plan(case, sampled()), out=tmp_path / "b"))
    other = api.plan(case, sampled(seed=18))
    assert a.tables["shapley"] == b.tables["shapley"]
    assert other.data["family"]["draws"] != a.run.plan.data["family"]["draws"]
    assert len(a.run.plan.data["family"]["draws"]["permutations"]) == 60  # multiplicity kept
    assert len(a.table.union) <= 8 and all(len(s) <= 3 for s in a.table.union)
    for arm, base, target in (("none", F(0), F(3, 5)), ("nine", F(0), F(93, 100))):
        rows = pick(a.tables["shapley"], arm=arm, law="mixed")
        assert sum(r["credit"] for r in rows) == a.games[arm, "mixed"][frozenset("ABD")] - a.games[arm, "mixed"][frozenset()]
        assert a.games[arm, "mixed"][frozenset("ABD")] == target or base == 0
        assert {r["draws"] for r in rows} == {60} and all(r["efficiency_residual"] == 0 for r in rows)
        assert all(r["method"] == "monte_carlo" and r["mc_se"] is not None for r in rows)
    credit = {r["player"]: r["credit"] for r in pick(a.tables["shapley"], arm="none", law="mixed")}
    assert abs(float(credit["A"]) - 0.3) < 0.08
    text = api.report(a).read_text()
    assert "best evaluated" in text


def test_M08_single_draw_has_no_standard_error(tmp_path):
    a = api.analyze(api.run(api.plan(ledger(), sampled(permutations=1, pair_draws=1)), out=tmp_path / "a"))
    assert {r["mc_se"] for r in a.tables["shapley"]} == {None}


def test_M08_behavioral_arm_never_gets_over_budget_prefixes():
    d = design([{"id": "r", "reader": "ledger"}], coalitions={"mode": "sampled", "targets": [list("ABDEF")]})
    with pytest.raises(DreamLabError) as e:
        api.plan(ledger(), d)
    assert e.value.code == "INFEASIBLE_BUDGET"


# ---------------------------------------------------------------------- groups


def world(body, i, group, answer="ops-7"):
    out = copy.deepcopy(body)
    out["case_id"], out["group_id"] = f"h{i}", group
    out["events"][1]["text"] = f"The Atlas queue is ops-{100 + i}."
    out["private"]["keys"]["q01"]["answer"]["queue"] = out["private"]["keys"]["q03"]["answer"]["queue"] = f"ops-{100 + i}"
    for m in out["memories"]:
        m.pop("start", None), m.pop("end", None)
    return api.freeze(to_case(out))


def test_S02_groups_not_cells_are_the_unit(tmp_path, atlas_json):
    d = design([{"id": "plain", "reader": "assignment"},
                {"id": "search", "reader": "assignment", "recovery": {"kind": "lexical_replace_one"}}])
    runs = [api.analyze(api.run(api.plan(world(atlas_json, i, g), d), out=tmp_path / f"r{i}"))
            for i, g in enumerate(["g1", "g1", "g2", "g3"])]
    kw = {"treatment": ("search", ["m01", "m03"]), "baseline": ("plain", ["m01", "m03"]), "law": "uniform"}
    out = api.aggregate(runs, **kw)
    assert out["independent_groups"] == 3 and len(out["histories"]) == 4 and out["bootstrap_95"] is not None
    assert out == api.aggregate(runs, **kw) and any("Fewer than 10" in n for n in out["notes"])
    twins = api.aggregate(runs[:2], **kw)
    assert twins["independent_groups"] == 1 and twins["bootstrap_95"] is None and twins["se"] is None
    expect("INCOMPLETE_GRID", lambda: api.aggregate([runs[0], runs[0]], **kw))
    expect("MISSING_OPERAND", lambda: api.aggregate(runs, **{**kw, "law": "nope"}))


def test_run_plan_is_the_public_run():
    assert run_plan is not None and dl.run is api.run


@pytest.mark.parametrize("leaves", [True, False])
def test_a_reader_at_the_finish_cannot_fail_a_run(tmp_path, monkeypatch, leaves):
    """Watching a run, from the studio or `dreamlab inspect`, must never change whether it completes."""
    from dreamlab.engine import store as engine_store
    if not leaves:
        monkeypatch.setattr(engine_store, "JOURNAL_WAIT", 0.05)
    case = dl.freeze(EXAMPLES / "atlas" / "authored.json")
    plan = dl.plan(case, dl.load_design(EXAMPLES / "atlas" / "design.json"))
    readers, close = [], engine_store.Store.close_run

    def watched(self):
        reader = engine_store.Store(self.path)
        reader.counts()
        readers.append(reader)
        if leaves:
            threading.Timer(0.2, reader.close).start()
        return close(self)
    monkeypatch.setattr(engine_store.Store, "close_run", watched)
    run = dl.run(plan, out=tmp_path / "run")
    assert run.manifest["status"] == "complete" and len(readers) == 1
    if not leaves:
        readers[0].close()
    assert dl.load_run(tmp_path / "run").manifest["seal_digest"] == run.manifest["seal_digest"]
    assert (tmp_path / "run" / "run.sqlite-wal").exists() is False


def test_a_failed_open_lets_go_of_the_file(tmp_path):
    """Looking at a run while it is being created must not leave a connection that blocks its last step."""
    import gc

    from dreamlab.engine.store import Store
    path = tmp_path / "run.sqlite"
    writer = sqlite3.connect(path, isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE early(x)")
    gc.disable()
    try:
        with pytest.raises(DreamLabError):
            Store(path)
        assert writer.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
    finally:
        gc.enable()
        writer.close()
