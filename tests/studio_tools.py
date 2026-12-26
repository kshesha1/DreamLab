"""Fixtures for the studio tests. Loaded by conftest.py only when the web packages are installed."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dreamlab as dl
from dreamlab.readers.base import default_registry
from dreamlab.studio.app import Access, Studio, create_app
from dreamlab.studio.jobs import Jobs
from dreamlab.studio.workspace import Settings, Workspace

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


class Client:
    """The browser's side of the contract: cookie, token, origin and request keys."""

    def __init__(self, studio: Studio, static: Path | None = None) -> None:
        self.studio = studio
        self.app = create_app(studio, **({"static": static} if static else {}))
        self.http = TestClient(self.app, base_url=BASE, headers={"Origin": BASE}, raise_server_exceptions=False)
        self.csrf = ""

    def login(self) -> Client:
        r = self.http.post("/api/v1/session", json={"secret": self.studio.access.secret})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["data"]["csrf"]
        return self

    def raw(self, method, path, **kw):
        headers = {"X-DreamLab-CSRF": self.csrf, **kw.pop("headers", {})}
        return self.http.request(method, "/api/v1" + path, headers=headers, **kw)

    def get(self, path, status=200):
        r = self.raw("GET", path)
        assert r.status_code == status, r.text
        return r.json().get("data") or r.json().get("error")

    def post(self, path, body=None, status=200, key=None, **kw):
        kw = kw or {"json": body or {}}
        r = self.raw("POST", path, headers={"Idempotency-Key": key or uuid.uuid4().hex}, **kw)
        assert r.status_code == status, r.text
        return r.json().get("data") or r.json().get("error")

    def upload(self, kind, name, data, status=201):
        return self.post("/sources", status=status, data={"kind": kind}, files={"file": (name, data)})

    def wait(self, accepted, seconds=60):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            job = self.get(f"/jobs/{accepted['job']}")
            if job["terminal"]:
                return job
            time.sleep(0.02)
        raise AssertionError("job did not finish")

    def example(self, label):
        return next(s["handle"] for s in self.get("/sources")["sources"] if s["label"] == label)

    def analysis_of(self, label):
        run = next(r for r in self.get("/runs")["runs"] if r["label"] == label)
        return run["analyses"][0]["handle"]


def open_studio(workspace: Path, registry=None, redactions=None, port=PORT, **kw) -> Studio:
    settings = Settings(workspace, examples=EXAMPLES, **kw)
    ws = Workspace(settings, registry or default_registry(), redactions or {})
    return Studio(ws, Jobs(ws), Access(port))


@pytest.fixture
def make(tmp_path):
    """Open studios on temporary workspaces and close them all afterwards."""
    opened = []

    def build(name="work", **kw):
        s = open_studio(tmp_path / name, **kw)
        opened.append(s)
        return Client(s).login()
    yield build
    for s in opened:
        s.close()


def measure(root: Path, name: str, case: str, design: str, folder: str, report=True):
    frozen = dl.freeze(EXAMPLES / folder / case, out=root / "cases" / name)
    run = dl.run(dl.plan(frozen, dl.load_design(EXAMPLES / folder / design)), out=root / "runs" / name)
    if report:
        dl.report(dl.analyze(run))
    return run


@pytest.fixture(scope="session")
def studies(tmp_path_factory):
    """Real engine runs, made once with the SDK and shown through registered read-only folders."""
    root = tmp_path_factory.mktemp("studies")
    measure(root, "atlas", "authored.json", "design.json", "atlas")
    measure(root, "ledger", "authored.json", "oracle.json", "ledger")
    measure(root, "reworded", "reworded.json", "behavior.json", "ledger", report=False)
    return root


@pytest.fixture(scope="session")
def shared(studies, tmp_path_factory):
    s = open_studio(tmp_path_factory.mktemp("shared") / "work", runs_roots=(studies / "runs",),
                    cases_roots=(studies / "cases",))
    yield Client(s).login()
    s.close()


def label_of(root, name):
    return json.loads((root / "runs" / name / "plan.json").read_text())["case"]["case_id"]


@pytest.fixture(scope="session")
def handles(shared, studies):
    out = {}
    for name in ("atlas", "ledger", "reworded"):
        item = next(i for i in shared.studio.ws.items("run") if i.path.name == name)
        run = shared.get(f"/runs/{item.handle}")
        out[name] = (item.handle, run["analyses"][0]["handle"], dl.load_analysis(dl.load_run(shared.studio.ws.run(item).path)))
    return out
