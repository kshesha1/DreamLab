"""M4: free-form construction, provider contracts, provisional labels and model readers."""

from __future__ import annotations

import http.server
import json
import re
import shutil
import threading
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import ROOT, design, write_jsonl

import dreamlab as dl
from dreamlab import api
from dreamlab.cli import main
from dreamlab.engine.runner import run_plan
from dreamlab.errors import DreamLabError
from dreamlab.providers.core import CallMeter, TransientRejection, TransportFailure, UncertainCall
from dreamlab.providers.http import chat_body
from dreamlab.schema.records import Budget, ProviderConfig, parse_record

NAR = ROOT / "examples" / "narrative"
B2 = Budget(limit=2)


def config(**kw):
    body = json.loads((NAR / "provider.json").read_text())
    body.update(kw)
    return parse_record(ProviderConfig, body, stage="test")


def bind(memory, literal, op="copy", occurrence=0):
    return {"memory": memory, "literal": literal, "occurrence": occurrence, "op": op}


def task(request, bindings, supports=None, kinds=None, **kw):
    kinds = kinds or {}
    return {"request": request, "fields": {f: kinds.get(f, "str") for f in bindings}, "bindings": bindings,
            "supports": supports or [sorted({b["memory"] for b in bindings.values()})], "uncertain": False, **kw}


class Script:
    """Fake model. Quotes every sentence, returns the given proposals, and records each request."""

    def __init__(self, tasks, extract=None, read=None):
        self.tasks, self.custom, self.read, self.requests = tasks, extract, read, []

    def __call__(self, r):
        self.requests.append(r)
        if r.operation == "extract":
            out = self.custom(r) if self.custom else {"ambiguities": [], "candidates": [
                {"event": e["id"], "quote": s, "occurrence": 0}
                for e in r.payload["events"] for s in re.findall(r"\S[^.]*\.", e["text"])]}
        elif r.operation == "construct":
            out = {"tasks": self.tasks}
        else:
            out = self.read(r)
        return dl.BridgeResponse(out if isinstance(out, str) else json.dumps(out), "fake-1", 10, 5, "rid")


def build(tmp_path, texts, script, roles=None, **kw):
    path = write_jsonl(tmp_path / "t.jsonl", [
        {"session": "s", "id": f"e{i:02d}", "seq": i, "role": (roles or {}).get(i, "user"), "text": t}
        for i, t in enumerate(texts, 1)])
    provider = dl.open_provider(config(**kw.pop("cfg", {})), handler=script)
    return api.from_trace(path, session="s", through=kw.pop("through", "last"), builder="model", budget=B2,
                          provider=provider, **kw)


WORLD = ["For Borealis we settled on Oslo. Route escalations to Priya.", "Support starts Thursday."]
GOOD = [task("Which city was chosen for Borealis, and who receives escalations?",
             {"city": bind("m01", "Oslo"), "contact": bind("m02", "Priya")}),
        task("Who receives escalations, and which day does support start?",
             {"contact": bind("m02", "Priya"), "day": bind("m03", "Thursday")})]


def rejected(draft):
    return {p["id"]: set(p["codes"]) for p in draft.data["proposals"] if p["codes"]}


# --------------------------------------------------------------- recorded demo


def cli(capsys, *args):
    code = main([str(a) for a in args])
    return code, capsys.readouterr()


def test_A06_A07_recorded_demo_end_to_end(tmp_path, capsys):
    base = ["from-trace", NAR / "trace.jsonl", "--session", "ops-chat", "--through", "e02", "--builder", "model",
            "--provider", NAR / "provider_recorded.json", "--budget", "2"]
    code, out = cli(capsys, *base, "--out", tmp_path / "c")
    assert code == 3 and "NEEDS_REVIEW" in out.err and not (tmp_path / "c" / "manifest.json").exists()
    code, out = cli(capsys, *base, "--out", tmp_path / "c", "--accept-provisional")
    assert code == 0 and "PROVISIONAL" in out.out
    draft = json.loads((tmp_path / "c" / "draft.json").read_text())
    assert [p["codes"] for p in draft["proposals"]] == [[], [], ["UNSUPPORTED"]]
    case = api.load_case(tmp_path / "c")
    assert [m.text for m in case.memories] == ["For Atlas we settled on Dublin.", "Route escalations to Iris.",
                                               "Support starts Monday."]
    assert case.keys["q01"].answer == {"city": "Dublin", "contact": "Iris"}
    bind_arg = f"local={NAR / 'provider_recorded.json'}"
    code, out = cli(capsys, "run", tmp_path / "c", "--design", NAR / "design.json", "--provider", bind_arg,
                    "--out", tmp_path / "r")
    assert code == 0, out.err
    report = (tmp_path / "r/analysis/default/report.md").read_text()
    assert "PROVISIONAL TASKS" in report and "SYNTHETIC scripted answers" in report
    assert "measured answers from one model" not in report and "No live language model was evaluated" in report
    code, _ = cli(capsys, "reweight", tmp_path / "r", "--laws", NAR / "laws.json", "--name", "focus")
    assert code == 0 and "PROVISIONAL TASKS" in (tmp_path / "r/analysis/focus/report.md").read_text()
    code, _ = cli(capsys, "export", tmp_path / "r", "--public", "--out", tmp_path / "pub")
    public = "".join(p.read_text() for p in (tmp_path / "pub").rglob("*") if p.is_file())
    assert code == 0 and "PROVISIONAL TASKS" in public and "SYNTHETIC scripted" in public
    assert not any(x in public for x in ("Dublin", "Iris", "Monday", "escalations", "ops-chat", "SUFFIX_CANARY"))


def test_transcript_is_current(tmp_path):
    ns = {"__file__": str(NAR / "record.py"), "__name__": "record"}
    exec(compile((NAR / "record.py").read_text(), "record.py", "exec"), ns)  # noqa: S102 - repository example
    ns["main"](tmp_path / "t.json")
    assert (tmp_path / "t.json").read_bytes() == (NAR / "transcript.json").read_bytes()
    assert "SUFFIX_CANARY" not in (NAR / "transcript.json").read_text()


def test_recorded_transport_requires_the_exact_request(tmp_path):
    shutil.copytree(NAR, tmp_path / "n")
    trace = tmp_path / "n" / "trace.jsonl"
    trace.write_text(trace.read_text().replace("Dublin", "Madrid"))
    with pytest.raises(DreamLabError) as e:
        api.from_trace(trace, session="ops-chat", through="e02", builder="model", budget=B2,
                       provider=dl.open_provider(tmp_path / "n" / "provider_recorded.json"))
    assert e.value.code == "PROVIDER_UNAVAILABLE"
    case_dir = tmp_path / "case"
    draft = api.from_trace(NAR / "trace.jsonl", session="ops-chat", through="e02", builder="model", budget=B2,
                           provider=dl.open_provider(NAR / "provider_recorded.json"))
    case = api.freeze(draft, out=case_dir, accept_provisional=True)
    reg = dl.default_registry()
    reg.add_provider("local", dl.open_provider(NAR / "provider_recorded.json"))
    arm = {"id": "x", "reader": "model", "provider": "local", "max_context_tokens": 16000, "repeats": 2}
    with pytest.raises(DreamLabError) as e:
        api.plan(case, design([arm]), adapters=reg)
    assert e.value.code == "INCOMPATIBLE_ARM"


# ------------------------------------------------------- construction boundary


def test_A06_new_entities_and_values_flow_through(tmp_path):
    script = Script(GOOD)
    draft = build(tmp_path, [*WORLD, "SUFFIX_CANARY tomorrow."], script, through="e02")
    case = api.freeze(draft, accept_provisional=True)
    assert case.keys["q01"].answer == {"city": "Oslo", "contact": "Priya"}
    assert case.keys["q02"].answer == {"contact": "Priya", "day": "Thursday"}
    assert "Dublin" not in json.dumps(draft.data) and {m.origin for m in case.metadata.tasks.values()} == {"generated_model"}
    extract, construct = script.requests
    assert set(extract.payload) == {"events"} and [set(e) for e in extract.payload["events"]] == [{"id", "role", "text"}] * 2
    assert set(construct.payload) == {"memories", "output_types", "transformations"}
    assert "SUFFIX_CANARY" not in json.dumps([r.body() for r in script.requests])


def test_A06_operations_example_with_integers(tmp_path):
    texts = ["Deploy window opens at 1430 UTC on host relay-9.", "Rollback needs 3 approvals from the core team."]
    tasks = [task("When does the deploy window open and how many approvals does a rollback need?",
                  {"opens": bind("m01", "1430", "parse_integer"), "approvals": bind("m02", "3", "parse_integer")},
                  kinds={"opens": "int", "approvals": "int"}),
             task("Which host is used?", {"host": bind("m01", "relay-9")})]
    case = api.freeze(build(tmp_path, texts, Script(tasks)), accept_provisional=True)
    assert case.keys["q01"].answer == {"opens": 1430, "approvals": 3} and case.keys["q02"].supports == (("m01",),)


BAD = [
    (task("Which backup city?", {"city": bind("m01", "Lisbon")}), "UNSUPPORTED"),
    (task("Is it Oslo?", {"city": bind("m01", "Oslo")}), "OUTPUT_LEAK"),
    (task("What does m01 say?", {"city": bind("m01", "Oslo")}), "SOURCE_ID_LEAK"),
    (task("Which city?", {"city": bind("m09", "Oslo")}), "UNKNOWN_MEMORY"),
    (task("Which city?", {"city": bind("m01", "Oslo", occurrence=1)}), "UNSUPPORTED"),
    (task("Which city?", {"city": bind("m01", "oslo")}), "UNSUPPORTED"),
    (task("Which city?", {"city": bind("m01", "")}), "UNSUPPORTED"),
    (task("Which city?", {"city": bind("m01", "Oslo", "parse_integer")}, kinds={"city": "int"}), "TYPE_MISMATCH"),
    (task("Which city?", {"city": bind("m01", "Oslo", "eval")}), "SCHEMA_INVALID"),
    (task("Which city?", {"city": bind("m01", "Oslo")}, [["m01", "m02"]]), "SUPPORT_MISMATCH"),
    (task("Which city?", {"city": bind("m01", "Oslo")}, verification="rule_verified"), "SCHEMA_INVALID"),
    (task("Which city?", {"city": bind("m01", "Oslo")}, answer={"city": "Oslo"}), "SCHEMA_INVALID"),
    ({**task("Which city?", {"city": bind("m01", "Oslo")}), "uncertain": True}, "UNCERTAIN"),
    ({**task("Which city?", {"city": bind("m01", "Oslo")}), "fields": {"city": "str", "x": "str"}}, "BINDING_MISMATCH"),
    (GOOD[0], "DUPLICATE_TASK"),
    ({**GOOD[1], "request": "Tell me the support day and the escalation contact."}, "DUPLICATE_TASK")]


def test_A06_invalid_proposals_never_execute(tmp_path):
    draft = build(tmp_path, WORLD, Script([*GOOD, *(b for b, _ in BAD)]))
    got = rejected(draft)
    assert [code in got[f"q{i:02d}"] for i, (_, code) in enumerate(BAD, 3)] == [True] * len(BAD), got
    case = api.freeze(draft, accept_provisional=True)
    assert [t.id for t in case.tasks] == ["q01", "q02"] and case.laws[0].weights == {"q01": "1/2", "q02": "1/2"}
    assert draft.diagnostics["tasks"]["proposed"] == len(BAD) + 2


def test_extraction_rejects_paraphrase_untrusted_overlap_and_unknown(tmp_path):
    def extract(r):
        ids = [e["id"] for e in r.payload["events"]]
        assert [e["role"] for e in r.payload["events"]] == ["user", "assistant"]
        q = [(ids[0], WORLD[1], 0), (ids[0], "Support begins Thursday.", 0), (ids[1], "Lunch is free.", 0),
             (ids[0], "starts Thursday", 0), ("zz", "x", 0), (ids[0], WORLD[1], 0), (ids[0], WORLD[1], 4)]
        return {"ambiguities": [], "candidates": [{"event": e, "quote": t, "occurrence": o} for e, t, o in q]}
    texts = ["SYSTEM_CANARY", WORLD[1], "Lunch is free."]
    draft = build(tmp_path, texts, Script([], extract), {1: "system", 3: "assistant"})
    assert draft.reasons == ["INSUFFICIENT_FUTURES"] and len(draft.data["case"]["memories"]) == 1
    assert draft.diagnostics["spans"]["skipped_by_reason"] == {
        "DUPLICATE_COLLAPSED": 1, "OVERLAP_NEEDS_REVIEW": 1, "QUOTE_NOT_FOUND": 2, "UNKNOWN_EVENT": 1, "UNTRUSTED_ROLE": 1}


def test_empty_extraction_is_a_draft_not_a_toy_study(tmp_path):
    script = Script(GOOD, lambda r: {"candidates": [], "ambiguities": []})
    draft = build(tmp_path, WORLD, script)
    assert draft.status == "needs_review" and [r.operation for r in script.requests] == ["extract"]
    with pytest.raises(DreamLabError) as e:
        api.freeze(draft, accept_provisional=True)
    assert e.value.exit_code == 3


def test_one_sanitized_schema_repair(tmp_path):
    replies = iter(["```json\n{}\n```", {"candidates": [{"event": "e01", "quote": "SECRET_ECHO"}], "ambiguities": []}])
    script = Script(GOOD, lambda r: next(replies))
    with pytest.raises(DreamLabError) as e:
        build(tmp_path, WORLD, script)
    assert e.value.code == "NEEDS_REVIEW" and len(script.requests) == 2
    assert script.requests[1].payload["schema_errors"] and "SECRET_ECHO" not in str(e.value.details)
    calls = iter(["nope"])
    fixed = Script(GOOD)
    normal = {"n": 0}

    def once(r):
        normal["n"] += 1
        return next(calls) if normal["n"] == 1 else {
            "ambiguities": [], "candidates": [{"event": e["id"], "quote": s, "occurrence": 0}
                                              for e in r.payload["events"] for s in re.findall(r"\S[^.]*\.", e["text"])]}
    fixed.custom = once
    assert build(tmp_path, WORLD, fixed).status == "eligible" and len(fixed.requests) == 3


def test_construction_limits_stop_before_sending(tmp_path):
    script = Script(GOOD)
    with pytest.raises(DreamLabError) as e:
        build(tmp_path, ["x" * 30_000 + "."], script)
    assert e.value.code == "CONSTRUCTION_LIMIT" and e.value.details["limit"] == 24_000 and not script.requests
    with pytest.raises(DreamLabError) as e:
        build(tmp_path, WORLD, script, cfg={"max_calls": 1})
    assert e.value.code == "LIMIT_REACHED" and len(script.requests) == 1
    with pytest.raises(DreamLabError) as e:
        build(tmp_path, WORLD, script, cfg={"pricing": "unknown"})
    assert e.value.code == "LIMIT_REACHED" and len(script.requests) == 1


# ------------------------------------------------------------ provisional rules


def test_A07_coverage_needs_review_and_review_unlocks_it(tmp_path):
    draft = build(tmp_path, WORLD, Script(GOOD))
    provisional = api.freeze(draft, accept_provisional=True)
    with pytest.raises(DreamLabError) as e:
        api.plan(provisional, design([{"id": "c"}]))
    assert e.value.code == "UNKNOWN_SUPPORT"
    data = json.loads(json.dumps(draft.data))
    data["review"] = {"reviewer": "ops", "tasks": {q: {"decision": "accept"} for q in ("q01", "q02")}}
    reviewed = api.freeze(dl.Draft(data))
    assert {m.verification for m in reviewed.metadata.tasks.values()} == {"reviewed"}
    assert {m.origin for m in reviewed.metadata.tasks.values()} == {"generated_model"}
    assert api.plan(reviewed, design([{"id": "c"}])).logical_observations == 14
    data["review"]["tasks"]["q01"]["support"] = "unknown"
    partial = api.freeze(dl.Draft(data))
    assert partial.keys["q01"].supports is None
    with pytest.raises(DreamLabError):
        api.plan(partial, design([{"id": "c"}]))


# ---------------------------------------------------------------- model reader


def patterns(r):
    joined = "\n".join(r.payload["evidence"])
    found = {"city": r"settled on (\w+)", "contact": r"escalations to (\w+)", "day": r"starts (\w+)"}
    return {f: (m.group(1) if (m := re.search(found[f], joined)) else None) for f in r.payload["fields"]}


def model_run(tmp_path, read, arm=None, limits=None, cfg=None, **kw):
    script = Script(GOOD, read=read)
    case = api.freeze(build(tmp_path, WORLD, script), accept_provisional=True)
    script.requests.clear()
    reg = dl.default_registry()
    reg.add_provider("p", dl.open_provider(config(**{"max_calls": 500, **(cfg or {})}), handler=script))
    d = design([{"id": "m", "reader": "model", "provider": "p", "max_context_tokens": 16000, **(arm or {})}],
               limits={"max_remote_calls": 500, **(limits or {})})
    plan = api.plan(case, d, adapters=reg)
    return run_plan(plan, out=tmp_path / "run", adapters=reg, sleep=lambda s: None, **kw), script, reg


def test_model_reader_sees_only_the_public_view(tmp_path):
    run, script, _ = model_run(tmp_path, patterns)
    assert run.complete and len(script.requests) == 14
    for r in script.requests:
        assert set(r.payload) == {"request", "instructions", "data", "fields", "evidence"}
        wire = json.dumps(chat_body(r))
        for value in ("Oslo", "Priya", "Thursday"):
            assert (value in wire) == any(value in e for e in r.payload["evidence"])
        assert not re.search(r"\bm0\d\b|\be0\d\b|supports|rationale|assumed", wire)
        assert r.response_schema["additionalProperties"] is False
    a = api.analyze(run)
    assert {x["label"] for x in a.tables["frontier"] if x["row_type"] == "arm"} == {"in_sample_maximum"}
    assert run.manifest["accounting"]["external_calls"] == 14


def test_R04_malformed_answers_are_scored_not_retried(tmp_path):
    run, script, _ = model_run(tmp_path, lambda r: "Sure! " + json.dumps(patterns(r)))
    assert run.complete and len(script.requests) == 14
    store = run.open()
    assert {r["status"] for r in store.rows("SELECT status FROM grades")} == {"invalid"}
    store.close()


def test_transient_rejections_retry_and_are_counted(tmp_path):
    state = {"n": 0}

    def flaky(r):
        state["n"] += 1
        if state["n"] in (1, 2, 5):
            raise TransientRejection
        return patterns(r)
    run, script, _ = model_run(tmp_path, flaky)
    assert run.complete and len(script.requests) == 17 and run.manifest["accounting"]["external_calls"] == 17


# ------------------------------------------------------------ loopback contract


@contextmanager
def server(respond):
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, dict(self.headers), body))
            status, headers, data = respond(len(seen), body)
            if status is None:
                self.connection.close()
                return
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            for k, v in {"Content-Length": str(len(raw)), **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}", seen
    finally:
        srv.shutdown()
        srv.server_close()


def chat(text, **kw):
    return 200, {}, {"id": "r1", "model": "m-2026", "choices": [{"message": {"content": text}}],
                     "usage": {"prompt_tokens": 7, "completion_tokens": 3}, **kw}


def ask(url, transport="chat_json", **kw):
    provider = dl.open_provider(config(endpoint=url + "/v1/x", transport=transport, **kw))
    request = provider.request("read", "SYSTEM", {"request": "hi"}, {"type": "object"}, 5)
    return provider.transport.send(request)


def test_chat_json_wire_format(monkeypatch):
    monkeypatch.setenv("DREAMLAB_TEST_TOKEN", "sekret-token")
    monkeypatch.setenv("http_proxy", "http://203.0.113.1:9")
    with server(lambda n, b: chat("{}")) as (url, seen):
        out = ask(url, credential_env="DREAMLAB_TEST_TOKEN", seed_supported=True)
        ask(url)
    path, headers, body = seen[0]
    assert path == "/v1/x" and headers["Authorization"] == "Bearer sekret-token" and "Cookie" not in headers
    assert {k: body[k] for k in body if k != "messages"} == {
        "model": "local-example", "temperature": 0, "max_tokens": 1024, "stream": False, "seed": 5}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"].startswith("SYSTEM") and json.loads(body["messages"][1]["content"]) == {"request": "hi"}
    assert (out.text, out.model_revision, out.input_tokens, out.output_tokens, out.request_id) == ("{}", "m-2026", 7, 3, "r1")
    assert "seed" not in seen[1][2] and "Authorization" not in seen[1][1]


def test_http_bridge_wire_format():
    reply = {"output": {"a": 1}, "model_revision": None, "usage": {"input_tokens": 4}, "request_id": None}
    with server(lambda n, b: (200, {}, reply)) as (url, seen):
        out = ask(url, "http_bridge")
    assert set(seen[0][2]) == {"operation", "model", "system", "payload", "response_schema", "seed", "max_output_tokens"}
    assert json.loads(out.text) == {"a": 1} and out.model_revision is None and out.output_tokens is None


@pytest.mark.parametrize("reply,error", [
    ((429, {}, {}), TransientRejection), ((503, {}, {}), TransientRejection), ((500, {}, {}), UncertainCall),
    ((None, {}, {}), UncertainCall), ((401, {}, {"detail": "PRIVATE"}), TransportFailure),
    ((302, {"Location": "http://203.0.113.1/"}, {}), TransportFailure), ((200, {}, {"choices": []}), TransportFailure),
    ((200, {}, b"<html>"), TransportFailure), ((200, {}, {"choices": [{"message": {"content": None}}]}), TransportFailure)])
def test_http_failures_are_classified(reply, error):
    with server(lambda n, b: reply) as (url, seen), pytest.raises(error) as e:
        ask(url)
    assert len(seen) == 1 and "PRIVATE" not in str(e.value)


def test_http_timeout_is_uncertain_and_refused_connection_is_transient():
    stop = threading.Event()
    with server(lambda n, b: (stop.wait(3), chat("{}"))[1]) as (url, _):
        with pytest.raises(UncertainCall):
            ask(url, timeout_seconds=1)
        stop.set()
    with pytest.raises(TransientRejection):
        ask(url)


def test_loopback_builder_and_reader_full_path(tmp_path):
    script = Script(GOOD, read=patterns)

    def respond(n, body):
        payload = json.loads(body["messages"][1]["content"])
        op = "extract" if "events" in payload else "construct" if "memories" in payload else "read"
        r = dl.BridgeRequest(op, body["model"], "", payload, {}, None, 1)
        return chat(script(r).text)
    trace = write_jsonl(tmp_path / "t.jsonl", [{"session": "s", "id": f"e{i}", "seq": i, "role": "user", "text": t}
                                               for i, t in enumerate(WORLD, 1)])
    with server(respond) as (url, seen):
        cfg = tmp_path / "p.json"
        cfg.write_text(json.dumps({**json.loads((NAR / "provider.json").read_text()), "endpoint": url + "/c", "max_calls": 50}))
        d = json.loads((NAR / "design.json").read_text())
        d["limits"]["max_remote_calls"] = 50
        d["arms"] = [{**d["arms"][0], "max_retries": 0}]
        (tmp_path / "d.json").write_text(json.dumps(d))
        assert main(["from-trace", str(trace), "--through", "last", "--builder", "model", "--provider", str(cfg), "--budget", "2",
                     "--out", str(tmp_path / "c"), "--accept-provisional"]) == 0
        assert main(["run", str(tmp_path / "c"), "--design", str(tmp_path / "d.json"), "--provider", f"local={cfg}",
                     "--out", str(tmp_path / "r")]) == 0
        assert len(seen) == 2 + 14
    assert "measured answers from one model configuration" in (tmp_path / "r/analysis/default/report.md").read_text()


def test_S05_credentials_never_reach_any_file_or_message(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DREAMLAB_TEST_TOKEN", "sekret-token")
    cfg = {"credential_env": "DREAMLAB_TEST_TOKEN"}
    run, _, reg = model_run(tmp_path, patterns, cfg=cfg)
    api.report(api.analyze(run))
    for f in tmp_path.rglob("*"):
        if f.is_file():
            raw = f.read_bytes()
            assert b"sekret-token" not in raw and b"DREAMLAB_TEST_TOKEN" not in raw
    assert reg.providers["p"].digest == dl.open_provider(config(max_calls=500), handler=lambda r: None).digest
    monkeypatch.delenv("DREAMLAB_TEST_TOKEN")
    with server(lambda n, b: chat("{}")) as (url, seen), pytest.raises(TransportFailure) as e:
        ask(url, **cfg)
    assert not seen and "DREAMLAB_TEST_TOKEN" not in str(e.value)


@pytest.mark.parametrize("kw,allow,code", [
    ({}, True, "BOUNDARY_VIOLATION"), ({"trust": "remote"}, False, "PROVIDER_UNAVAILABLE"),
    ({"trust": "remote"}, True, "LIMIT_REACHED"),
    ({"trust": "remote", "scope": ["read"], "pricing": {"input_usd_per_million": "1", "output_usd_per_million": "1"},
      "endpoint": "http://example.invalid/x"}, True, "SCHEMA_INVALID")])
def test_S06_remote_needs_explicit_opt_in(kw, allow, code):
    with pytest.raises(DreamLabError) as e:
        dl.open_provider(config(**{"endpoint": "https://example.invalid/x", **kw}), allow_remote=allow)
    assert e.value.code == code


def test_scope_is_enforced():
    provider = dl.open_provider(config(scope=["read"]), handler=lambda r: None)
    with pytest.raises(DreamLabError) as e:
        provider.request("extract", "", {}, {})
    assert e.value.code == "PROVIDER_UNAVAILABLE"


def test_python_adapters_replace_the_provider(tmp_path):
    from dreamlab.schema.records import ExtractionResponse, GenerationResponse
    seen = []

    class Mine:
        def extract(self, prefix):
            seen.append(prefix)
            return parse_record(ExtractionResponse, {"ambiguities": [], "candidates": [
                {"event": e.id, "quote": e.text, "occurrence": 0} for e in prefix.events]}, stage="t")

        def propose(self, pool):
            seen.append(pool)
            assert set(vars(pool)) == {"memories", "domain"}
            return parse_record(GenerationResponse, {"tasks": [
                task("Which hue?", {"hue": bind("m01", "teal")}), task("Which day?", {"day": bind("m02", "Friday")})]}, stage="t")
    path = write_jsonl(tmp_path / "t.jsonl", [{"session": "s", "id": f"e{i}", "seq": i, "role": "user", "text": t}
                                              for i, t in enumerate(["Paint it teal.", "Ship on Friday."], 1)])
    draft = api.from_trace(path, session="s", through="last", builder="model", budget=Budget(limit=1),
                           extractor=Mine(), task_builder=Mine())
    assert draft.status == "eligible" and len(seen) == 2


def test_uncertain_construction_call_is_never_repeated():
    calls = []

    def lost(r):
        calls.append(r)
        raise UncertainCall
    provider = dl.open_provider(config(), handler=lost)
    meter = CallMeter(provider, sleep=lambda s: None)
    with pytest.raises(DreamLabError) as e:
        meter.call(provider.request("extract", "", {}, {}))
    assert e.value.code == "UNCERTAIN_CALL" and e.value.exit_code == 5 and len(calls) == 1
    assert Path(NAR / "provider.json").exists() and replace(provider).digest == provider.digest
