"""Setup, execution, resume, analyses and exports through the API, checked against the engine's own artifacts."""

from __future__ import annotations

import json
import re
import zipfile
from fractions import Fraction
from io import BytesIO

import pytest

pytest.importorskip("fastapi")

from studio_tools import EXAMPLES, Client, open_studio  # noqa: E402

import dreamlab as dl  # noqa: E402
from dreamlab.engine.store import Store  # noqa: E402
from dreamlab.providers.core import UncertainCall  # noqa: E402
from dreamlab.readers.base import default_registry  # noqa: E402

BUDGET = {"unit": "items", "mode": "exact", "limit": 2}


def plan_of(c, case, design="Atlas design"):
    return c.post("/plans", {"caseHandle": case, "designSource": c.example(design)}, status=201)


def freeze(c, label="Atlas case"):
    return c.post("/cases", {"source": c.example(label)}, status=201)["handle"]


def start(c, plan, status=202, key=None, **kw):
    return c.post("/runs", {"planHandle": plan["handle"], "expectedDigest": plan["digest"], **kw}, status=status, key=key)


def draft_of(c, through="e03", label="Atlas trace", session="demo", **kw):
    job = c.wait(c.post("/drafts", {"source": c.example(label), "session": session, "through": through, "builder": "rules",
                                    "budget": BUDGET, **kw}, status=202))
    assert job["phase"] == "succeeded", job
    return c.get(f"/drafts/{job['resource']['handle']}"), job


def test_both_atlas_paths_give_the_same_results(make):
    c = make()
    draft, job = draft_of(c)
    assert (job["resource"]["detail"]["status"], draft["constructionCalls"]) == ("eligible", 0)
    traced = c.post("/cases", {"draft": draft["handle"], "revision": draft["revision"]}, status=201)["handle"]
    runs = []
    for case in (freeze(c), traced):
        plan = plan_of(c, case)
        assert {k: plan["counts"][k] for k in ("logical_observations", "analytic", "reader_calls", "retrieval_calls",
                "external_calls_upper_bound")} == {"logical_observations": 105, "analytic": 63, "reader_calls": 42,
                                                   "retrieval_calls": 21, "external_calls_upper_bound": 0}
        assert plan["costUsdUpperBound"] == "0" and not plan["needsConfirmation"]
        done = c.wait(start(c, plan, analyzeAfter=True))
        assert done["phase"] == "succeeded" and done["counts"] == {"complete": 105}
        after = c.wait({"job": done["nextJob"]})
        assert after["resource"]["kind"] == "analysis"
        runs.append(done["resource"]["handle"])
    out = c.post("/compare", {"leftRun": runs[0], "rightRun": runs[1], "requireParity": True})
    assert out["parity"] is True and out["provenanceDiffers"] is True
    laws = c.example("Atlas workloads")
    job = c.wait(c.post(f"/runs/{runs[1]}/reweight", {"lawsSource": laws, "name": "sensitivity"}, status=202))
    q = {"table": "sensitivity", "filters": [{"column": "row_type", "value": "adaptation"}]}
    rows = c.post(f"/analyses/{job['resource']['handle']}/table", q)["rows"]
    gain = {r["values"]["arm"]: r["values"]["gain"]["exact"] for r in rows}
    assert [gain[k] for k in ("cov0", "cov50", "cov1")] == ["7/20", "7/40", "0"]
    acc = c.get(f"/runs/{runs[1]}")["accounting"]
    assert acc["external_calls"] == 0 and acc["reader_attempts"] == 21, "reweighting adds no calls"


def test_a_repeated_request_never_starts_a_second_run(make):
    c = make()
    plan = plan_of(c, freeze(c))
    first = start(c, plan, key="a" * 24)
    assert start(c, plan, key="a" * 24) == first
    assert start(c, plan, key="a" * 24, status=409, workers=2)["code"] == "KEY_REUSED"
    assert c.wait(first)["phase"] == "succeeded"
    assert start(c, plan, key="a" * 24) == first
    assert len(c.get("/runs")["runs"]) == 1


def test_a_stale_plan_is_refused(make):
    c = make()
    case = freeze(c)
    plan = plan_of(c, case)
    assert start(c, {**plan, "digest": "0" * 64}, status=409)["code"] == "PLAN_CHANGED"
    # A design file changed on disk after review stops the run before it creates anything.
    item = c.studio.ws.get(plan["handle"], "plan")
    body = json.loads(item.path.read_text())
    body["seed"] += 1
    item.path.write_text(json.dumps(body))
    job = c.wait(start(c, plan))
    assert job["phase"] == "failed" and job["error"]["code"] == "PLAN_CHANGED"
    assert c.get("/runs")["runs"] == []


def test_review_edits_keep_the_original_and_require_decisions(make):
    c = make()
    draft, _ = draft_of(c)
    case = draft["case"]
    case["tasks"][0]["request"] += " Please."
    body = {"draft": draft["handle"], "revision": draft["revision"], "caseEdits": {"tasks": case["tasks"]}}
    first = case["tasks"][0]["id"]
    refused = c.post("/cases", body, status=422)
    assert (refused["code"], refused["objectId"]) == ("NEEDS_REVIEW", first)
    done = c.post("/cases", {**body, "review": {"tasks": {first: {"decision": "accept"}}}}, status=201)
    assert done["tasks"] == 3
    kept = c.get(f"/drafts/{draft['handle']}")
    assert kept["revision"] == draft["revision"] and not kept["case"]["tasks"][0]["request"].endswith("Please.")
    assert c.post("/cases", {**body, "revision": "old"}, status=409)["code"] == "STALE_REVISION"
    c.post("/cases", {**body, "caseEdits": {"metadata": {}}}, status=422)
    rejected = {q["id"]: {"decision": "reject"} for q in case["tasks"][1:]}
    few = c.post("/cases", {"draft": draft["handle"], "revision": draft["revision"], "review": {"tasks": rejected}}, status=422)
    assert few["code"] == "INSUFFICIENT_FUTURES"


def test_drafts_that_cannot_run_say_why(make):
    c = make()
    draft, _ = draft_of(c, label="Atlas trace", through="e01")
    out = c.post("/cases", {"draft": draft["handle"], "revision": draft["revision"]}, status=422)
    assert out["code"] == "INSUFFICIENT_FUTURES" and draft["status"] != "eligible"
    bad = c.post("/drafts", {"source": c.example("Atlas trace"), "session": "demo", "through": "e99", "builder": "rules",
                             "budget": BUDGET}, status=422)
    assert bad["code"] == "UNKNOWN_CHECKPOINT"


def test_redaction_and_uploads(make):
    from dreamlab.ingest.trace import load_redaction
    c = make(redactions={"owners": load_redaction(EXAMPLES / "edge_cases" / "redaction.json")})
    data = (EXAMPLES / "edge_cases" / "conflicting_trace.jsonl").read_bytes()
    src = c.upload("trace", "../../notes.jsonl", data)
    assert src["label"] == "notes.jsonl" and src["sessions"][0]["session"] == "fix"
    job = c.wait(c.post("/drafts", {"source": src["handle"], "session": "fix", "through": "e05", "builder": "rules",
                                    "budget": BUDGET, "redactionProfile": "owners"}, status=202))
    text = json.dumps(c.get(f"/drafts/{job['resource']['handle']}"))
    assert "Raj" not in text and "Ana" not in text and "[REDACTED]" in text
    broken = c.upload("design", "d.json", b"{\"schema\":\"nope\"}")
    assert broken["status"] == "invalid" and broken["problem"]["code"] == "SCHEMA_INVALID"
    assert c.upload("design", "d.exe", b"{}", status=422)["code"] == "WRONG_TYPE"
    assert c.upload("design", "d.json", b" " * (8 * 1024 * 1024 + 1), status=413)["code"] == "TOO_LARGE"


def scripted(read):
    """A paid-looking provider answered by a local function. Nothing leaves the process."""
    from dreamlab.schema.records import ProviderConfig, parse_record
    body = json.loads((EXAMPLES / "narrative" / "provider.json").read_text()) | {"max_calls": 500}

    def bind(memory, literal):
        return {"memory": memory, "literal": literal, "occurrence": 0, "op": "copy"}

    def handler(r):
        if r.operation == "extract":
            out = {"ambiguities": [], "candidates": [{"event": e["id"], "quote": q.strip(), "occurrence": 0}
                   for e in r.payload["events"] for q in re.findall(r"\S[^.]*\.", e["text"])]}
        elif r.operation == "construct":
            out = {"tasks": [{"request": q, "fields": {f: "str" for f in b}, "bindings": b, "uncertain": False,
                              "supports": [sorted({x["memory"] for x in b.values()})]} for q, b in (
                ("Which city was chosen for Borealis, and who receives escalations?",
                 {"city": bind("m01", "Oslo"), "contact": bind("m02", "Priya")}),
                ("Who receives escalations, and which day does support start?",
                 {"contact": bind("m02", "Priya"), "day": bind("m03", "Thursday")}))]}
        else:
            out = read(r)
        return dl.BridgeResponse(json.dumps(out), "scripted", 10, 5, "rid")
    return default_registry().add_provider("p", dl.open_provider(parse_record(ProviderConfig, body, stage="test"), handler=handler))


def test_partial_analysis_resume_and_uncertain_calls(tmp_path):
    """A lost answer is shown as uncertain, and only an explicit, counted approval sends it again."""
    state = {"n": 0}

    def read(r):
        state["n"] += 1
        if state["n"] == 3:
            raise UncertainCall
        return {k: None for k in r.payload["fields"]}
    s = open_studio(tmp_path / "w", registry=scripted(read))
    c = Client(s).login()
    try:
        trace = "".join(json.dumps({"session": "s", "id": f"e0{i}", "seq": i, "role": "user", "text": t}) + "\n" for i, t in
                        enumerate(("For Borealis we settled on Oslo. Route escalations to Priya.", "Support starts Thursday."), 1))
        ask = {"source": c.upload("trace", "t.jsonl", trace.encode())["handle"], "session": "s", "through": "e02",
               "builder": "model", "providerAlias": "p", "budget": BUDGET}
        need = c.post("/drafts", ask, status=409)
        assert need["code"] == "CONFIRMATION_REQUIRED" and need["details"]["externalCalls"] == 500
        job = c.wait(c.post("/drafts", ask | {"confirmation": {"externalCalls": 500, "costUsd": "0"}}, status=202))
        draft = c.get(f"/drafts/{job['resource']['handle']}")
        assert draft["provisional"] and set(draft["verification"].values()) == {"span_verified"}
        body = {"draft": draft["handle"], "revision": draft["revision"]}
        assert c.post("/cases", body, status=422)["code"] == "NEEDS_REVIEW"
        case = c.post("/cases", {**body, "acceptProvisional": True}, status=201)
        assert case["provisional"]
        d = {"schema": "dreamlab.design/1", "seed": 17, "limits": {"max_cells": 200, "max_remote_calls": 500, "max_cost_usd": "0"},
             "arms": [{"id": "r", "reader": "model", "provider": "p", "recovery": {"kind": "none"}, "max_context_tokens": 16000}]}
        src = c.upload("design", "d.json", json.dumps(d).encode())
        plan = c.post("/plans", {"caseHandle": case["handle"], "designSource": src["handle"]}, status=201)
        calls = plan["counts"]["external_calls_upper_bound"]
        assert calls >= 14 and plan["needsConfirmation"]
        assert start(c, plan, status=409)["code"] == "CONFIRMATION_REQUIRED" and state["n"] == 0
        job = c.wait(start(c, plan, confirmation={"externalCalls": calls, "costUsd": plan["costUsdUpperBound"]}))
        assert job["phase"] == "requires_action" and job["counts"] == {"complete": 13, "uncertain": 1}
        run = job["resource"]["handle"]
        detail = c.get(f"/runs/{run}")
        assert detail["canResume"] and detail["analyses"] == []
        fail = c.wait(c.post(f"/runs/{run}/analyses", {"name": "default"}, status=202))
        assert fail["phase"] == "failed" and fail["error"]["code"] == "INCOMPLETE_GRID"
        c.post(f"/runs/{run}/analyses", {"name": "default", "partial": True}, status=422)
        part = c.wait(c.post(f"/runs/{run}/analyses", {"name": "partial", "partial": True}, status=202))
        a = part["resource"]["handle"]
        study = c.get(f"/analyses/{a}")
        assert study["partial"] and study["warnings"] and study["provisional"]
        sets = c.post(f"/analyses/{a}/table", {"table": "sets", "limit": 200})["rows"]
        gaps = [r["values"] for r in sets if r["values"]["score"]["status"] == "missing"]
        assert gaps and all("decimal" not in g["score"] and not g["winner"] for g in gaps)
        body = {"expectedRevision": detail["revision"], "confirmation": {"externalCalls": calls, "costUsd": "0"}}
        assert c.post(f"/runs/{run}/resume", body, status=409)["code"] == "STALE_REVISION"
        body["expectedRevision"] = c.get(f"/runs/{run}")["revision"]
        again = c.wait(c.post(f"/runs/{run}/resume", body, status=202))
        assert again["phase"] == "requires_action" and state["n"] == 14, "an uncertain call is never repeated by itself"
        body |= {"retryUncertain": True, "expectedRevision": c.get(f"/runs/{run}")["revision"]}
        need = c.post(f"/runs/{run}/resume", body, status=409)
        assert need["details"]["uncertainCalls"] == 1
        body["confirmation"]["uncertainCalls"] = 1
        done = c.wait(c.post(f"/runs/{run}/resume", body, status=202))
        assert done["phase"] == "succeeded" and state["n"] == 15
        assert c.get(f"/analyses/{a}", status=409)["code"] == "HASH_MISMATCH", "the partial view is out of date"
    finally:
        s.close()


def test_a_stopped_process_leaves_an_interrupted_job(tmp_path):
    s = open_studio(tmp_path / "w")
    s.ws.execute("INSERT INTO jobs VALUES('jb_interrupted1','run','running',1,1,NULL,105,'{}',NULL,NULL,NULL)")
    s.close()
    s = open_studio(tmp_path / "w")
    try:
        job = Client(s).login().get("/jobs/jb_interrupted1")
        assert job["phase"] == "interrupted" and job["terminal"] and job["error"]["code"] == "INTERRUPTED"
    finally:
        s.close()


def test_public_export_is_positional_and_bound_to_the_session(make):
    c = make()
    plan = plan_of(c, freeze(c))
    run = c.wait(start(c, plan, analyzeAfter=True))
    job = c.wait({"job": run["nextJob"]})
    a = job["resource"]["handle"]
    out = c.wait(c.post(f"/analyses/{a}/exports", {"kind": "public"}, status=202))
    assert out["phase"] == "succeeded", out
    r = c.raw("GET", f"/downloads/{out['resource']['handle']}")
    assert r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"]
    with zipfile.ZipFile(BytesIO(r.content)) as z:
        body = "\n".join(z.read(n).decode() for n in z.namelist())
        assert [f["name"] for f in out["resource"]["detail"]["files"]] == z.namelist()
    source = json.loads((EXAMPLES / "atlas" / "authored.json").read_text())
    for word in [source["case_id"], "rules_search", "cov50", *(e["text"] for e in source["events"])]:
        assert word not in body
    from dreamlab.schema.canonical import digest
    c.studio.access.sessions["other"] = "t"
    item = c.studio.ws.get(out["resource"]["handle"], "download")
    c.studio.ws.update(item, session=digest("other"))
    c.get(f"/downloads/{item.handle}", status=404)
    report = c.post(f"/analyses/{a}/report")["markdown"]
    assert report.startswith("#") and "cov50" in report


def test_regrade_keeps_the_original_grades(make):
    c = make()
    design = json.loads((EXAMPLES / "atlas" / "design.json").read_text()) | {"retain_content": True}
    src = c.upload("design", "d.json", json.dumps(design).encode())
    case = freeze(c)
    plan = c.post("/plans", {"caseHandle": case, "designSource": src["handle"]}, status=201)
    assert plan["retainContent"] and start(c, plan, status=409)["details"]["missing"] == ["retainContent"]
    job = c.wait(start(c, plan, confirmation={"retainContent": True}, analyzeAfter=True))
    c.wait({"job": job["nextJob"]})
    run = job["resource"]["handle"]
    a = c.get(f"/runs/{run}")["analyses"][0]["handle"]
    before = c.post(f"/analyses/{a}/table", {"table": "cells", "limit": 200})["rows"]
    changed = json.loads((EXAMPLES / "atlas" / "authored.json").read_text())
    key = changed["private"]["keys"]["q01"]
    key["answer"] = {k: "nowhere" for k in key["answer"]}
    key["supports"] = None
    case2 = c.post("/cases", {"source": c.upload("case", "k.json", json.dumps(changed).encode())["handle"]}, status=201)
    out = c.wait(c.post(f"/runs/{run}/regrade", {"caseHandle": case2["handle"]}, status=202))
    assert out["phase"] == "succeeded" and sum(out["resource"]["detail"]["grades"].values()) == 42
    assert c.post(f"/analyses/{a}/table", {"table": "cells", "limit": 200})["rows"] == before


def test_recorded_demo_is_labeled_as_a_script(tmp_path):
    reg = default_registry().add_provider("local", dl.open_provider(EXAMPLES / "narrative" / "provider_recorded.json"))
    s = open_studio(tmp_path / "w", registry=reg)
    c = Client(s).login()
    try:
        assert c.get("/capabilities")["providers"][0]["external"] is False
        draft, _ = draft_of(c, label="Narrative trace", session="ops-chat", through="e02", builder="model", providerAlias="local")
        case = c.post("/cases", {"draft": draft["handle"], "revision": draft["revision"], "acceptProvisional": True}, status=201)
        plan = plan_of(c, case["handle"], "Narrative design, recorded reader")
        assert not plan["needsConfirmation"] and plan["counts"]["external_calls_upper_bound"] == 0
        job = c.wait({"job": c.wait(start(c, plan, analyzeAfter=True))["nextJob"]})
        study = c.get(f"/analyses/{job['resource']['handle']}")
        assert {a["evidenceType"] for a in study["arms"]} <= {"synthetic_reader", "recorded_reader"} and study["provisional"]
        assert {a["estimateLabel"] for a in study["arms"]} == {"in_sample_maximum"}
    finally:
        s.close()


def test_live_counts_come_from_the_engine_store(make):
    c = make()
    job = c.wait(start(c, plan_of(c, freeze(c))))
    run = c.studio.ws.get(job["resource"]["handle"], "run")
    store = Store(run.path / "run.sqlite")
    try:
        assert job["counts"] == store.counts()
    finally:
        store.close()
    assert Fraction(job["planned"]) == 105
