"""Session, origin, containment and privacy rules of the loopback service."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from studio_tools import BASE, EXAMPLES, Client, open_studio  # noqa: E402

import dreamlab as dl  # noqa: E402
from dreamlab.studio.errors import StudioError, project  # noqa: E402


def tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() + str(p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_launch_secret_works_once_and_every_route_needs_a_session(make):
    c = make()
    fresh = Client(c.studio)
    assert fresh.http.post("/api/v1/session", json={"secret": "x" * 32}).status_code == 401
    assert fresh.http.post("/api/v1/session", json={"secret": c.studio.access.secret or "x" * 32}).status_code == 401
    for route in c.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/v1") or path == "/api/v1/session":
            continue
        for method in route.methods - {"HEAD"}:
            url = path.replace("{", "").replace("}", "")
            r = fresh.http.request(method, url, json={} if method == "POST" else None)
            assert r.status_code == 401, (method, path, r.text)


def test_cookie_and_headers(tmp_path):
    s = open_studio(tmp_path / "w")
    try:
        r = Client(s).http.post("/api/v1/session", json={"secret": s.access.secret})
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert r.headers["cache-control"] == "no-store" and "access-control-allow-origin" not in r.headers
        csp = r.headers["content-security-policy"]
        assert "default-src 'none'" in csp and "script-src 'self';" in csp and "http" not in csp
    finally:
        s.close()


@pytest.mark.parametrize("headers", [
    {"Host": "evil.example"}, {"Host": "127.0.0.1:9999"}, {"Origin": "http://evil.example"}, {"Origin": "null"},
    {"Origin": "http://127.0.0.1:9999"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}])
def test_other_hosts_and_origins_are_refused(make, headers):
    c = make()
    assert c.raw("GET", "/runs", headers=headers).status_code == 403
    assert c.raw("POST", "/catalog/rescan", json={}, headers=headers).status_code == 403


def test_changes_need_the_token_and_a_key(make):
    c = make()
    r = c.http.post("/api/v1/catalog/rescan", json={}, headers={"Idempotency-Key": "k" * 20})
    assert r.status_code == 403
    assert c.raw("POST", "/catalog/rescan", json={}).status_code == 422
    r = c.http.request("POST", "/api/v1/compare", json={}, headers={"Origin": "", "X-DreamLab-CSRF": c.csrf})
    assert r.status_code == 403


def test_unknown_fields_and_paths_are_rejected_without_echo(make):
    c = make()
    bad = c.post("/plans", {"caseHandle": "../../etc/passwd", "designSource": "/etc/passwd"}, status=422)
    assert "passwd" not in json.dumps(bad)
    c.post("/plans", {"caseHandle": "cs_abcdefgh", "designSource": "src_abcdefgh", "path": "/tmp"}, status=422)
    assert c.get("/runs/..%2f..%2fetc", status=404)["code"] == "NOT_FOUND"
    assert c.get("/runs/rn_doesnotexist", status=404)["message"].startswith("This run")


def test_registered_folders_are_never_written(studies, make):
    before = tree(studies)
    c = make(runs_roots=(studies / "runs",), cases_roots=(studies / "cases",))
    for r in c.get("/runs")["runs"]:
        assert r["origin"] == "registered" and not r["writable"]
        a = r["analyses"][0]["handle"]
        s = c.get(f"/analyses/{a}")
        c.post(f"/analyses/{a}/snapshot", {k: s["initial"][k] for k in ("arm", "law", "active")})
        c.post(f"/runs/{r['handle']}/analyses", {"name": "x"}, status=403)
        c.post(f"/runs/{r['handle']}/regrade", {"caseHandle": "cs_abcdefgh"}, status=403)
    assert tree(studies) == before


def test_links_out_of_a_registered_folder_are_ignored(studies, make, tmp_path):
    outside = tmp_path / "outside"
    shutil.copytree(studies / "runs" / "atlas", outside)
    root = tmp_path / "root"
    root.mkdir()
    (root / "linked").symlink_to(outside)
    inner = root / "inner"
    shutil.copytree(studies / "runs" / "atlas", inner)
    (inner / "run.json").unlink()
    (inner / "run.json").symlink_to(outside / "run.json")
    assert make(runs_roots=(root,)).get("/runs")["runs"] == []


def test_a_changed_run_is_refused_and_shows_no_score(studies, make, tmp_path):
    root = tmp_path / "root"
    shutil.copytree(studies / "runs" / "atlas", root / "a")
    c = make(runs_roots=(root,))
    a = c.get("/runs")["runs"][0]["analyses"][0]["handle"]
    first = c.get(f"/analyses/{a}")["revision"]
    body = json.loads((root / "a" / "run.json").read_text())
    body["seal_digest"] = "0" * 64
    (root / "a" / "run.json").write_text(json.dumps(body))
    r = c.get("/runs")["runs"][0]
    if r["problem"] is None:  # The manifest copy is advisory; the sealed database decides.
        assert r["revision"] != first
    plan = json.loads((root / "a" / "plan.json").read_text())
    plan["summary"]["counts"]["tasks"] = 99
    (root / "a" / "plan.json").write_text(json.dumps(plan))
    r = c.get("/runs")["runs"][0]
    assert r["status"] == "unreadable" and r["problem"]["code"] == "HASH_MISMATCH" and r["analyses"] == []
    assert c.get(f"/analyses/{a}", status=409)["code"] == "HASH_MISMATCH"


def test_read_only_session_changes_nothing(make, tmp_path, studies):
    c = make("own")
    shutil.copytree(studies / "runs" / "atlas", c.studio.ws.root / "runs" / "atlas")
    before = tree(tmp_path / "own")
    viewer = make("own", read_only=True)
    caps = viewer.get("/capabilities")
    assert caps["readOnly"] and not any(caps[k] for k in ("canCreate", "canResume", "canExport"))
    r = viewer.get("/runs")["runs"][0]
    assert not r["writable"]
    assert viewer.post(f"/analyses/{r['analyses'][0]['handle']}/exports", {"kind": "public"}, status=403)["code"] == "READ_ONLY"
    assert viewer.upload("laws", "l.json", b"{}", status=403)["code"] == "READ_ONLY"
    viewer.get(f"/analyses/{r['analyses'][0]['handle']}")
    after = tree(tmp_path / "own")
    assert after == before


def test_one_studio_per_workspace(make):
    make("one")
    with pytest.raises(StudioError) as e:
        make("one")
    assert e.value.body.code == "WORKSPACE_BUSY"


def test_handles_survive_a_restart(tmp_path, studies):
    seen = []
    for _ in range(2):
        s = open_studio(tmp_path / "w", runs_roots=(studies / "runs",))
        seen.append(sorted(r["handle"] for r in Client(s).login().get("/runs")["runs"]))
        s.close()
    assert seen[0] == seen[1] and len(seen[0]) == 3


def test_workspace_is_private(make, tmp_path):
    c = make("w")
    source = c.upload("trace", "t.txt", b"The code is 7.\n")
    assert os.stat(tmp_path / "w").st_mode & 0o077 == 0
    for p in (tmp_path / "w" / "staged").iterdir():
        assert p.stat().st_mode & 0o077 == 0 and "t.txt" not in p.name
    assert source["sessions"] == [{"session": "notes", "checkpoints": ["e01"]}]


def test_errors_never_carry_paths_or_exception_text(tmp_path):
    e = dl.DreamLabError("SCHEMA_INVALID", f"cannot read {tmp_path}/secret/file.json", stage="load",
                         object_id="/Users/someone/data.json", details={"file": "/private/var/x/y.sqlite"})
    body = project(e)[1].model_dump_json()
    assert str(tmp_path) not in body and "/Users" not in body and "/private" not in body
    body = project(RuntimeError("provider said CANARY-42"))[1].model_dump_json()
    assert "CANARY" not in body


def test_private_text_stays_out_of_every_ordinary_response(make, tmp_path):
    """Text, answers and supports appear only where a person asked for them."""
    body = json.loads((EXAMPLES / "atlas" / "authored.json").read_text())
    words = [e["text"] for e in body["events"]]
    c = make()
    source = c.upload("case", "case.json", json.dumps(body).encode())
    case = c.post("/cases", {"source": source["handle"]}, status=201)
    plan = c.post("/plans", {"caseHandle": case["handle"], "designSource": c.example("Atlas design")}, status=201)
    job = c.wait(c.post("/runs", {"planHandle": plan["handle"], "expectedDigest": plan["digest"], "analyzeAfter": True}, status=202))
    c.wait({"job": job["nextJob"]})
    run = job["resource"]["handle"]
    a = c.get(f"/runs/{run}")["analyses"][0]["handle"]
    study = c.get(f"/analyses/{a}")
    seen = [source, case, plan, job, study, c.get("/runs"), c.get(f"/runs/{run}"), c.get("/jobs"), c.get("/cases"), c.get("/sources")]
    pick = {"arm": "rules_search", "law": "uniform", "active": ["m01", "m02"]}
    seen.append(c.post(f"/analyses/{a}/snapshot", {**pick, "inspectedItem": "m01"}))
    seen += [c.post(f"/analyses/{a}/table", {"table": t, "limit": 200}) for t in study["tables"]]
    seen.append(c.post(f"/analyses/{a}/explain", {"arm": "rules_search", "target": ["m01", "m02"], "task": "q01"}))
    text = json.dumps(seen)
    for w in words:
        assert w not in text
    assert "payloadDigest" not in text and "payload_digest" not in text and "supports" not in text
    assert str(tmp_path) not in text and "/Users" not in text
    shown = c.post(f"/analyses/{a}/reveal", {"kind": "memories", "ids": ["m01"]})["texts"]
    assert list(shown) == ["m01"] and shown["m01"] in " ".join(words)
    c.post(f"/analyses/{a}/reveal", {"kind": "answers", "ids": ["q01"]}, status=422)
    c.post(f"/analyses/{a}/reveal", {"kind": "requests", "ids": ["q01", "nope"]}, status=404)


def test_trace_responses_never_preview_the_future(make):
    c = make()
    future = [json.loads(x)["text"] for x in (EXAMPLES / "atlas" / "trace.jsonl").read_text().splitlines()
              if json.loads(x)["id"] > "e03"]
    sources = json.dumps(c.get("/sources"))
    job = c.wait(c.post("/drafts", {"source": c.example("Atlas trace"), "session": "demo", "through": "e03", "builder": "rules",
                                    "budget": {"unit": "items", "mode": "exact", "limit": 2}}, status=202))
    draft = json.dumps(c.get(f"/drafts/{job['resource']['handle']}"))
    assert future
    for text in future:
        assert text not in sources and text not in draft


def test_missing_interface_says_how_to_build_it(make, tmp_path):
    c = make()
    c = Client(c.studio, static=tmp_path / "none")
    r = c.http.get("/")
    assert r.status_code == 503 and "npm --prefix web run build:studio" in r.text


def test_engine_import_needs_no_web_packages():
    code = ("import sys\nfor m in ('fastapi', 'uvicorn', 'starlette', 'python_multipart', 'multipart'):\n    sys.modules[m] = None\n"
            "import dreamlab, dreamlab.cli\nfrom dreamlab.studio import cli\n"
            "sys.exit(0 if cli.main(['--workspace', 'unused']) == 2 else 1)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0 and "dreamlab[studio]" in r.stderr and not Path("unused").exists()


def test_static_files_do_not_expose_the_workspace(make, tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<p>ok</p>")
    (tmp_path / "secret.txt").write_text("no")
    c = Client(make().studio, static=static)
    assert c.http.get("/").text == "<p>ok</p>"
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
        assert c.http.get(BASE + path).status_code in (400, 404)


def test_a_run_without_its_case_opens_without_text(studies, make, tmp_path):
    """The scores need no case folder. Private text does, and is offered only when the matching case is found."""
    c = make("alone", runs_roots=(studies / "runs",))
    alone = c.analysis_of("atlas")
    study = c.get(f"/analyses/{alone}")
    assert study["canReveal"] is False and study["arms"]
    c.post(f"/analyses/{alone}/reveal", {"kind": "memories", "ids": ["m01"]}, status=409)
    snap = c.post(f"/analyses/{alone}/snapshot", {"arm": "cov0", "law": "uniform", "active": ["m01", "m02"]})
    assert snap["aggregate"]["exact"] == "1/3"
