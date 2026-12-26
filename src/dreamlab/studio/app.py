"""The loopback HTTP layer. Handlers validate, call the SDK and return allowlisted projections."""

from __future__ import annotations

import json
import os
import platform
import re
import secrets
import shutil
import sqlite3
import threading
import zipfile
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

import dreamlab as dl

from ..design.plan import IDEAL
from ..engine.runner import regrade
from ..recovery.lexical import LEXICAL_KINDS
from ..reporting.report import markdown
from ..schema.canonical import digest, read_json, write_json
from ..version import __version__
from . import models as m
from .errors import StudioError, clean, not_found, project
from .jobs import Jobs, Outcome, remembered
from .views import View, aggregate, compare, twins
from .workspace import DOWNLOAD_SECONDS, UPLOAD_BYTES, Item, Workspace

STATIC = Path(__file__).parent / "static"
BUILD = "npm --prefix web ci && npm --prefix web run build:studio"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
KEY = re.compile(r"^[A-Za-z0-9_-]{16,80}$")
MISSING = f"""<!doctype html><meta charset="utf-8"><title>DreamLab studio</title>
<h1>The studio interface has not been built</h1><p>From the repository root, run:</p><pre>{BUILD}</pre>"""


@dataclass
class Access:
    """One launch secret, exchanged once for a session. Nothing here is ever logged or written to disk."""
    port: int
    dev_origin: str | None = None
    secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    sessions: dict[str, str] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def cookie(self) -> str:
        return f"dreamlab_studio_{self.port}"

    @property
    def origins(self) -> set[str]:
        own = {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}
        return own | ({self.dev_origin} if self.dev_origin else set())

    @property
    def hosts(self) -> set[str]:
        return {o.removeprefix("http://") for o in self.origins}

    def exchange(self, secret: str) -> tuple[str, str]:
        with self.lock:
            if not self.secret or not secrets.compare_digest(self.secret.encode(), secret.encode()):
                raise StudioError(401, "BAD_LAUNCH_LINK", "This launch link was already used or is not valid.",
                                  "Start dreamlab-studio again to get a new link.")
            self.secret = ""
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self.sessions[token] = csrf
            return token, csrf


@dataclass
class Studio:
    ws: Workspace
    jobs: Jobs
    access: Access
    views: OrderedDict[tuple[str, str], View] = field(default_factory=OrderedDict)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def view(self, handle: str) -> View:
        item, run, a, rev = self.ws.analysis(handle)
        with self.lock:
            held = self.views.get((handle, rev))
            if held is None or held.a is not a:
                held = self.views[handle, rev] = View(item, run, a, rev)
                while len(self.views) > 6:
                    self.views.popitem(last=False)
            held.item = item
            self.views.move_to_end((handle, rev))
            return held

    def close(self) -> None:
        self.jobs.close()
        self.ws.close()


def _studio(request: Request) -> Studio:
    s: Studio = request.app.state.studio
    return s


def _session(request: Request) -> str:
    s = _studio(request)
    token = request.cookies.get(s.access.cookie, "")
    if token not in s.access.sessions:
        raise StudioError(401, "NO_SESSION", "This browser has no studio session.",
                          "Open the link printed by dreamlab-studio.")
    return token


def _posting(request: Request, session: Annotated[str, Depends(_session)],
             token: Annotated[str, Header(alias="X-DreamLab-CSRF")] = "") -> str:
    if not secrets.compare_digest(_studio(request).access.sessions[session].encode(), token.encode()):
        raise StudioError(403, "BAD_TOKEN", "This request did not come from the studio page.", "Reload the page.")
    return session


def _writing(request: Request, session: Annotated[str, Depends(_posting)],
             key: Annotated[str, Header(alias="Idempotency-Key")] = "") -> tuple[str, str]:
    if _studio(request).ws.read_only:
        raise StudioError(403, "READ_ONLY", "This session is read-only.", "Restart without --read-only to make changes.")
    if not KEY.fullmatch(key):
        raise StudioError(422, "KEY_REQUIRED", "This change needs a request key.", "Reload the page.")
    return session, key


S = Annotated[Studio, Depends(_studio)]
Session = Annotated[str, Depends(_session)]
Posting = Annotated[str, Depends(_posting)]
Writing = Annotated[tuple[str, str], Depends(_writing)]
E = m.Envelope
Phase = Callable[[str], None]


def _reply(status: int, data: dict[str, Any]) -> JSONResponse:
    return JSONResponse({"schema": m.API_SCHEMA, "data": data}, status_code=status)


def _once(s: Studio, who: tuple[str, str], operation: str, body: Any, act: Callable[[], tuple[int, m.Out]]) -> JSONResponse:
    """State changes run at most once per key, operation and canonical request."""
    def run() -> tuple[int, dict[str, Any]]:
        status, out = act()
        return status, out.model_dump(mode="json", by_alias=True)
    return _reply(*remembered(s.ws, who[1], digest(who[0]), operation, digest(body), run))


def _queued(job: str) -> tuple[int, m.Out]:
    return 202, m.Accepted(job=job, phase="queued")


def _confirm(given: m.Confirmation | None, *, calls: int, cost: str | None, retain: bool, uncertain: int = 0) -> None:
    """External work and retained content need the same numbers the person was shown."""
    given = given or m.Confirmation()
    lacking = []
    if calls and given.external_calls != calls:
        lacking.append("externalCalls")
    if calls:
        if cost is None:
            raise StudioError(422, "PRICE_UNKNOWN", "This provider has no declared price, so its cost has no upper bound.",
                              "Declare pricing in the provider file.")
        try:
            same = given.cost_usd is not None and Decimal(given.cost_usd) == Decimal(cost)
        except InvalidOperation:
            same = False
        if not same:
            lacking.append("costUsd")
    if retain and not given.retain_content:
        lacking.append("retainContent")
    if uncertain and given.uncertain_calls != uncertain:
        lacking.append("uncertainCalls")
    if lacking:
        raise StudioError(409, "CONFIRMATION_REQUIRED", "This operation needs an explicit confirmation.",
                          "Review the limits and confirm them.",
                          {"missing": lacking, "externalCalls": calls, "costUsd": cost, "retainContent": retain,
                           "uncertainCalls": uncertain})


api = APIRouter(prefix="/api/v1", responses={"4XX": {"model": m.Failure}, "5XX": {"model": m.Failure}})


# ---------------------------------------------------------------- session

@api.post("/session")
def open_session(body: m.LaunchRequest, s: S) -> E[m.SessionView]:
    token, csrf = s.access.exchange(body.secret)
    out = _reply(200, {"csrf": csrf})
    out.set_cookie(s.access.cookie, token, httponly=True, samesite="strict", path="/")
    return out  # type: ignore[return-value]


@api.get("/session")
def read_session(session: Session, s: S) -> E[m.SessionView]:
    return E(data=m.SessionView(csrf=s.access.sessions[session]))


@api.get("/capabilities")
def capabilities(_: Session, s: S) -> E[m.Capabilities]:
    ws = s.ws
    registry = ws.registry
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        fts5 = True
    except sqlite3.OperationalError:
        fts5 = False
    finally:
        conn.close()
    free = not ws.read_only
    kinds = ["none", *IDEAL, *(LEXICAL_KINDS if fts5 else ()), *registry.retrievers]
    return E(data=m.Capabilities(
        engine=__version__, api=m.API_SCHEMA, python=platform.python_version(), sqlite=sqlite3.sqlite_version, fts5=fts5,
        read_only=ws.read_only, can_create=free, can_resume=free, can_export=free, can_reveal_text=True,
        readers=sorted({"coverage", *registry.readers, *(["model"] if registry.providers else [])}), recovery_kinds=kinds,
        providers=[m.ProviderView(alias=k, evidence=p.origin, external=p.external, trust=p.config.trust,
                                  scope=list(p.config.scope), max_calls=p.config.max_calls, max_cost_usd=p.config.max_cost_usd,
                                  price_known=p.max_call_cost() is not None) for k, p in sorted(registry.providers.items())],
        redaction_profiles=sorted(ws.redactions), limits=m.Limit(page=200, upload_bytes=UPLOAD_BYTES, workers=8),
        remote_enabled=ws.settings.allow_remote))


# ---------------------------------------------------------------- catalog

@api.get("/runs")
def list_runs(_: Session, s: S, cursor: Annotated[str | None, Query(pattern=r"^\d{1,6}$")] = None,
              limit: Annotated[int, Query(ge=1, le=100)] = 50,
              status: Annotated[str | None, Query(pattern=r"^[a-z]{1,20}$")] = None) -> E[m.RunList]:
    rows = [s.ws.summary(i) for i in s.ws.items("run") if (i.path / "run.json").is_file()]
    rows = [r for r in rows if status is None or r.status == status]
    at = int(cursor or 0)
    more = at + limit < len(rows)
    return E(data=m.RunList(runs=rows[at:at + limit], next_cursor=str(at + limit) if more else None, total=len(rows)))


@api.post("/catalog/rescan", status_code=202)
def rescan(body: m.Empty, session: Posting, s: S, key: Annotated[str, Header(alias="Idempotency-Key")] = "") -> E[m.Accepted]:
    if not KEY.fullmatch(key):
        raise StudioError(422, "KEY_REQUIRED", "This change needs a request key.", "Reload the page.")

    def work(phase: Phase) -> Outcome:
        return Outcome(m.Resource(kind="catalog", handle=None, detail=s.ws.scan()))
    return _once(s, (session, key), "rescan", {}, lambda: _queued(s.jobs.submit("rescan", work)))  # type: ignore[return-value]


@api.get("/runs/{run}")
def read_run(run: str, _: Session, s: S) -> E[m.RunDetail]:
    return E(data=s.ws.detail(s.ws.get(run, "run")))


def _source_view(ws: Workspace, item: Item) -> m.SourceView:
    problem = ws.check_source(item)
    sessions = ws.checkpoints(item) if item.body["kind"] == "trace" and problem is None else {}
    return m.SourceView(handle=item.handle, kind=item.body["kind"], label=item.body["label"], example=item.body["example"],
                        status="invalid" if problem else "ready", problem=problem,
                        sessions=[m.SessionCheckpoints(session=k, checkpoints=v) for k, v in sessions.items()])


@api.get("/sources")
def list_sources(_: Session, s: S) -> E[m.SourceList]:
    s.ws.expire()
    return E(data=m.SourceList(sources=[_source_view(s.ws, i) for i in reversed(s.ws.items("source"))]))


@api.post("/sources", status_code=201)
def add_source(who: Writing, s: S, kind: Annotated[Literal["trace", "case", "design", "laws"], Form()],
               file: Annotated[UploadFile, File()]) -> E[m.SourceView]:
    data = file.file.read(UPLOAD_BYTES + 1)
    if len(data) > UPLOAD_BYTES:
        raise StudioError(413, "TOO_LARGE", "This file is over the 8 MB limit.", "Use a smaller file.")
    name = re.sub(r"[^\w .()-]", "_", (file.filename or "").replace("\\", "/").rpartition("/")[2])[:80] or "Untitled"
    suffix = Path(name).suffix.lower()
    if suffix not in ((".jsonl", ".json", ".txt") if kind == "trace" else (".json",)):
        raise StudioError(422, "WRONG_TYPE", "This file type is not supported here.",
                          "Use .jsonl, .json or .txt for a trace, and .json for everything else.")

    def act() -> tuple[int, m.Out]:
        return 201, _source_view(s.ws, s.ws.stage(kind, data, suffix, name))
    return _once(s, who, "source", [kind, name, digest(data.hex())], act)  # type: ignore[return-value]


@api.get("/sources/{source}")
def read_source(source: str, _: Session, s: S) -> E[m.SourceBody]:
    """For the local authoring screen. A trace is never returned, because it can hold messages after the checkpoint."""
    item = s.ws.get(source, "source")
    if item.body["kind"] == "trace":
        raise StudioError(403, "PRIVATE_SOURCE", "The contents of this file are not shown here.")
    return E(data=m.SourceBody(handle=item.handle, kind=item.body["kind"], body=read_json(item.path, stage="validate")))


# ---------------------------------------------------------------- drafts, cases and plans

@api.post("/drafts", status_code=202)
def build_draft(body: m.DraftRequest, who: Writing, s: S) -> E[m.Accepted]:
    ws = s.ws
    source = ws.source(body.source, "trace")
    provider = None
    if body.builder == "model":
        if body.provider_alias not in ws.registry.providers:
            raise StudioError(422, "UNKNOWN_PROVIDER", "The model builder needs a provider set up by the operator.",
                              "Start the studio with --provider NAME=FILE.")
        provider = ws.registry.providers[body.provider_alias]
        if provider.external:
            bound = str(provider.config.max_cost_usd) if provider.max_call_cost() is not None else None
            _confirm(body.confirmation, calls=provider.config.max_calls, cost=bound, retain=False)
    elif body.provider_alias is not None:
        raise StudioError(422, "UNUSED_PROVIDER", "The rules builder does not call a provider.", "Remove the provider.")
    if body.redaction_profile is not None and body.redaction_profile not in ws.redactions:
        raise StudioError(422, "UNKNOWN_REDACTION", "This redaction profile is not set up.", "Choose a listed profile.")
    known = ws.checkpoints(source)
    if body.through not in known.get(body.session, []):
        raise StudioError(422, "UNKNOWN_CHECKPOINT", "This session has no such event.", "Choose a listed checkpoint.")

    def work(phase: Phase) -> Outcome:
        phase("running")
        # The engine reads only up to the checkpoint. Later messages never reach a builder.
        draft = dl.from_trace(source.path, session=body.session, through=body.through, builder=body.builder,
                              budget=dl.Budget(**body.budget.model_dump()), provider=provider,
                              redaction=ws.redactions.get(body.redaction_profile or "", ()), single_task=body.single_task)
        handle = ws.new_handle("dr")
        out = ws.root / "drafts" / handle
        out.mkdir(mode=0o700)
        draft.write(out)
        ws.add("dr", "draft", {"path": str(out)}, handle=handle)
        return Outcome(m.Resource(kind="draft", handle=handle, detail={
            "status": draft.status, "reasons": [str(clean(r)) for r in draft.reasons], "provisional": draft.provisional}))
    return _once(s, who, "draft", body.model_dump(), lambda: _queued(s.jobs.submit("draft", work)))  # type: ignore[return-value]


def _plain_reasons(rows: list[Any]) -> list[str]:
    return [r if isinstance(r, str) else json.dumps(clean(r), sort_keys=True) for r in rows]


@api.get("/drafts/{draft}")
def read_draft(draft: str, _: Session, s: S) -> E[m.DraftView]:
    """The private review surface. It is the only response that carries answers and supports."""
    d, revision = s.ws.draft(s.ws.get(draft, "draft"))
    case = d.data["case"]
    meta = case["metadata"]
    # The digest of the whole file depends on messages after the checkpoint, so it is not shown.
    notes = {k: v for k, v in d.diagnostics.items() if k != "source_file_digest"}
    return E(data=m.DraftView(
        handle=draft, revision=revision, status=d.status, reasons=_plain_reasons(d.reasons), provisional=d.provisional,
        builder=str(meta.get("builder_version")), review=d.data.get("review") or {},
        case={k: case.get(k) for k in ("case_id", "events", "memories", "tasks", "private", "budget")},
        verification={k: v["verification"] for k, v in meta["tasks"].items()}, diagnostics=clean(notes) or {},
        construction_calls=int(meta.get("construction_calls") or 0), evidence=str(meta.get("provider") and "model" or "rules")))


def _case_view(item: Item, case: dl.FrozenCase) -> m.CaseView:
    man, meta = case.manifest, case.metadata
    levels = {t.verification for t in meta.tasks.values()}
    warnings = [str(clean(str(w))) for w in meta.warnings]
    if problem := case.coverage_problem():
        warnings.append(f"Coverage arms are unavailable: {problem}.")
    if "span_verified" in levels:
        warnings.append("Some generated requests are only provisionally verified.")
    return m.CaseView(handle=item.handle, label=case.case.case_id, validation=man["validation_status"],
                      capabilities=[k for k, v in man["capabilities"].items() if v] if isinstance(man["capabilities"], dict)
                      else list(man["capabilities"]), budget=m.Budget(**case.budget.dump()), memories=len(case.memories),
                      tasks=len(case.tasks), memory_ids=list(case.ids), task_ids=[t.id for t in case.tasks],
                      events=len(case.case.events), laws=[w.id for w in case.laws],
                      single_task=meta.single_task or len(case.tasks) < 2, provisional="span_verified" in levels,
                      warnings=warnings, semantic_digest=case.semantic_digest,
                      origin="workspace" if item.body["own"] else "registered")


@api.get("/cases")
def list_cases(_: Session, s: S) -> E[m.CaseList]:
    out = []
    for item in s.ws.items("case"):
        try:
            out.append(_case_view(item, s.ws.case(item)))
        except (dl.DreamLabError, StudioError, OSError):
            continue  # An altered case cannot be used, so it is not offered.
    return E(data=m.CaseList(cases=out))


@api.post("/cases", status_code=201)
def freeze_case(body: m.CaseRequest, who: Writing, s: S) -> E[m.CaseView]:
    ws = s.ws
    if (body.source is None) == (body.draft is None):
        raise StudioError(422, "ONE_INPUT", "Freeze either a case file or a reviewed draft.")

    def act() -> tuple[int, m.Out]:
        handle = ws.new_handle("cs")
        out = ws.root / "cases" / handle
        if body.source is not None:
            case = dl.freeze(ws.source(body.source, "case").path, out=out)
        else:
            draft, revision = ws.draft(ws.get(body.draft or "", "draft"))
            if body.revision != revision:
                raise StudioError(409, "STALE_REVISION", "This draft changed since you opened it.", "Reopen the review.")
            edits = body.case_edits.model_dump(exclude_none=True) if body.case_edits else {}
            data = {**draft.data, "case": {**draft.data["case"], **edits},
                    "review": body.review.model_dump(exclude_none=True) if body.review else draft.data.get("review")}
            case = dl.freeze(dl.Draft(data, draft.diagnostics), out=out, accept_provisional=body.accept_provisional)
        item = ws.add("cs", "case", {"path": str(out), "root": str(ws.root / "cases"), "own": True},
                      natural=f"case:{out}", handle=handle)
        return 201, _case_view(item, case)
    return _once(s, who, "case", body.model_dump(), act)  # type: ignore[return-value]


def _plan_view(handle: str, case: Item, plan: dl.Plan) -> m.PlanView:
    x = plan.summary
    counts = {k: v for k, v in x["counts"].items() if k != "cost_usd_upper_bound"}
    cost = x["counts"]["cost_usd_upper_bound"]
    retain = bool(plan.data["design"]["retain_content"])
    warnings = []
    if any(v == "span_verified" for v in x["verification"].values()):
        warnings.append("Some requests are only provisionally verified.")
    if x["mode"] == "sampled":
        warnings.append("Credits will be estimated from sampled orderings.")
    if any(not a.bound for a in plan.arms):
        warnings.append("A model condition has no provider here, so this plan cannot run.")
    return m.PlanView(
        handle=handle, digest=plan.digest, case_handle=case.handle, label=x["case"], mode=x["mode"], counts=counts,
        cost_usd_upper_bound=cost, construction_calls=x["construction_calls"], limits=x["limits"],
        laws=[w["id"] for w in x["laws"]],
        arms=[m.PlannedArmView(id=k, reader=v["reader"], recovery=v["recovery"], score_kind=v["score_kind"], cells=v["cells"],
                               repeats=v["repeats"], order_blocks=v["order_blocks"], reader_invocations=v["reader_invocations"],
                               retrieval_calls=v["retrieval_calls"], price_known=v.get("price_known"),
                               external_calls_upper_bound=v["external_calls_upper_bound"],
                               context_tokens_upper_bound=v.get("context_tokens_upper_bound")) for k, v in x["arms"].items()],
        retain_content=retain, needs_confirmation=retain or counts["external_calls_upper_bound"] > 0, warnings=warnings)


@api.post("/plans", status_code=201)
def make_plan(body: m.PlanRequest, who: Writing, s: S) -> E[m.PlanView]:
    ws = s.ws
    case = ws.get(body.case_handle, "case")
    source = ws.source(body.design_source, "design")

    def act() -> tuple[int, m.Out]:
        design = dl.load_design(source.path)
        plan = dl.plan(ws.case(case), design, adapters=ws.registry)
        handle = ws.new_handle("pl")
        kept = ws.root / "designs" / f"{handle}.json"
        write_json(kept, design.dump())
        view = _plan_view(handle, case, plan)
        ws.add("pl", "plan", {"path": str(kept), "case": case.handle, "digest": plan.digest,
                              "view": view.model_dump(mode="json", by_alias=True)}, handle=handle)
        return 201, view
    return _once(s, who, "plan", body.model_dump(), act)  # type: ignore[return-value]


@api.get("/plans")
def list_plans(_: Session, s: S) -> E[m.PlanList]:
    return E(data=m.PlanList(plans=[m.PlanView.model_validate(i.body["view"]) for i in s.ws.items("plan")[:50]]))


@api.get("/plans/{plan}")
def read_plan(plan: str, _: Session, s: S) -> E[m.PlanView]:
    return E(data=m.PlanView.model_validate(s.ws.get(plan, "plan").body["view"]))


# ---------------------------------------------------------------- execution

def _run_detail(run: dl.Run) -> dict[str, Any]:
    x = run.manifest
    return {"status": run.status, "counts": x["counts"], "failures": x["failures"], "limitReached": bool(x["limit_reached"])}


def _finished(s: Studio, item: Item, run: dl.Run, analyze_after: bool) -> Outcome:
    s.ws.forget(item.handle)
    left = run.manifest["counts"].get("uncertain", 0)
    phase = "succeeded" if run.complete else "requires_action" if left or run.manifest["limit_reached"] else "incomplete"
    follow = _analyze(s, item, "default", False, None) if analyze_after and run.complete else None
    return Outcome(m.Resource(kind="run", handle=item.handle, detail=_run_detail(run)), phase, follow)


@api.post("/runs", status_code=202)
def start_run(body: m.RunRequest, who: Writing, s: S) -> E[m.Accepted]:
    ws = s.ws
    item = ws.get(body.plan_handle, "plan")
    if body.expected_digest != item.body["digest"]:
        raise StudioError(409, "PLAN_CHANGED", "This is not the plan you reviewed.", "Plan again and review the counts.")
    view = m.PlanView.model_validate(item.body["view"])
    _confirm(body.confirmation, calls=view.counts["external_calls_upper_bound"], cost=view.cost_usd_upper_bound,
             retain=view.retain_content)

    def act() -> tuple[int, m.Out]:
        handle = ws.new_handle("rn")
        out = ws.root / "runs" / handle
        run_item = ws.add("rn", "run", {"path": str(out), "root": str(ws.root / "runs"), "own": True},
                          natural=f"run:{out}", handle=handle)

        def work(phase: Phase) -> Outcome:
            # The plan is rebuilt from its inputs, so any change to them stops the run before it starts.
            plan = dl.plan(ws.case(ws.get(item.body["case"], "case")), dl.load_design(item.path), adapters=ws.registry)
            if plan.digest != item.body["digest"]:
                raise StudioError(409, "PLAN_CHANGED", "The case, design or readers changed after planning.", "Plan again.")
            phase("running")
            return _finished(s, run_item, dl.run(plan, out=out, adapters=ws.registry, workers=body.workers),
                             body.analyze_after)
        return _queued(s.jobs.submit("run", work, run=handle, planned=view.counts["logical_observations"]))
    return _once(s, who, "run", body.model_dump(), act)  # type: ignore[return-value]


def _owned(s: Studio, run: str) -> Item:
    item = s.ws.get(run, "run")
    if not item.body["own"]:
        raise StudioError(403, "REGISTERED_RUN", "This run is in a registered folder, which the studio never changes.",
                          "Copy it into a workspace to work on it.")
    return item


@api.post("/runs/{run}/resume", status_code=202)
def resume_run(run: str, body: m.ResumeRequest, who: Writing, s: S) -> E[m.Accepted]:
    ws = s.ws
    item = _owned(s, run)

    def act() -> tuple[int, m.Out]:
        if s.jobs.busy(run):
            raise StudioError(409, "RUN_BUSY", "This run already has work in progress.", "Watch the open job.")
        if ws.revision(item) != body.expected_revision:
            raise StudioError(409, "STALE_REVISION", "This run changed since you opened it.", "Reload the run.")
        held = ws.run(item)
        case = ws.matching_case(item, held.plan)
        if case is None:
            raise StudioError(409, "CASE_MISSING", "The frozen case for this run is not in a registered folder.",
                              "Register its folder with --cases-root.")
        counts = held.plan.summary["counts"]
        uncertain = (ws.live_counts(item) or {}).get("uncertain", 0) if body.retry_uncertain else 0
        _confirm(body.confirmation, calls=counts["external_calls_upper_bound"], cost=counts["cost_usd_upper_bound"],
                 retain=False, uncertain=uncertain)

        def work(phase: Phase) -> Outcome:
            phase("running")
            ws.forget(item.handle)
            return _finished(s, item, dl.resume(item.path, adapters=ws.registry, case_dir=case.path, workers=body.workers,
                                                retry_uncertain=body.retry_uncertain), False)
        return _queued(s.jobs.submit("resume", work, run=run, planned=held.plan.logical_observations))
    return _once(s, who, f"resume:{run}", body.model_dump(), act)  # type: ignore[return-value]


def _saved(s: Studio, item: Item, a: dl.Analysis) -> Outcome:
    s.ws.forget(item.handle)
    found = next(x for x in s.ws.saved_analyses(item) if x.name == a.name)
    return Outcome(m.Resource(kind="analysis", handle=found.handle, detail={
        "name": a.name, "partial": a.partial, "warnings": list(a.warnings)}))


def _analyze(s: Studio, item: Item, name: str, partial: bool, epsilon: str | None) -> str:
    def work(phase: Phase) -> Outcome:
        phase("analyzing")
        a = dl.analyze(s.ws.run(item), name=name, partial=partial, epsilon=epsilon or "0")
        phase("reporting")
        dl.report(a)
        return _saved(s, item, a)
    return s.jobs.submit("analyze", work, run=item.handle)


@api.post("/runs/{run}/analyses", status_code=202)
def analyze_run(run: str, body: m.AnalysisRequest, who: Writing, s: S) -> E[m.Accepted]:
    item = _owned(s, run)
    if body.partial and body.name == "default":
        raise StudioError(422, "PARTIAL_NAME", "A partial analysis needs its own name.", "Try the name partial.")
    return _once(s, who, f"analyze:{run}", body.model_dump(),  # type: ignore[return-value]
                 lambda: _queued(_analyze(s, item, body.name, body.partial, body.epsilon)))


@api.post("/runs/{run}/reweight", status_code=202)
def reweight_run(run: str, body: m.ReweightRequest, who: Writing, s: S) -> E[m.Accepted]:
    ws = s.ws
    item, source = _owned(s, run), ws.source(body.laws_source, "laws")

    def work(phase: Phase) -> Outcome:
        phase("analyzing")
        laws = dl.load_laws(source.path, normalize_counts=body.normalize_counts)
        return _saved(s, item, dl.reweight(ws.run(item), laws, name=body.name, epsilon=body.epsilon or "0"))
    return _once(s, who, f"reweight:{run}", body.model_dump(),  # type: ignore[return-value]
                 lambda: _queued(s.jobs.submit("reweight", work, run=run)))


@api.post("/runs/{run}/regrade", status_code=202)
def regrade_run(run: str, body: m.RegradeRequest, who: Writing, s: S) -> E[m.Accepted]:
    """Grade retained answers again under another key. The original grades stay in place."""
    ws = s.ws
    item, case = _owned(s, run), ws.get(body.case_handle, "case")

    def work(phase: Phase) -> Outcome:
        phase("running")
        tally = regrade(ws.run(item), ws.case(case))
        return Outcome(m.Resource(kind="grades", handle=run, detail={"grades": tally}))
    return _once(s, who, f"regrade:{run}", body.model_dump(),  # type: ignore[return-value]
                 lambda: _queued(s.jobs.submit("regrade", work, run=run)))


@api.get("/jobs")
def list_jobs(_: Session, s: S) -> E[m.JobList]:
    return E(data=m.JobList(jobs=s.jobs.recent()))


@api.get("/jobs/{job}")
def read_job(job: str, _: Session, s: S) -> E[m.JobView]:
    return E(data=s.jobs.view(job))


# ---------------------------------------------------------------- analyses

@api.get("/analyses/{analysis}")
def read_study(analysis: str, _: Session, s: S) -> E[m.Study]:
    v = s.view(analysis)
    known = v.t.meta["semantic_digest"] in s.ws.example_cases
    return E(data=v.study(can_reveal=s.ws.matching_case(v.run_item, v.a.run.plan) is not None,
                          synthetic=True if known else None))


@api.post("/analyses/{analysis}/snapshot")
def read_snapshot(analysis: str, body: m.SnapshotRequest, _: Posting, s: S) -> E[m.Snapshot]:
    return E(data=s.view(analysis).snapshot(body))


@api.post("/analyses/{analysis}/table")
def read_table(analysis: str, body: m.TableRequest, _: Posting, s: S) -> E[m.TablePage]:
    return E(data=s.view(analysis).table(body))


@api.post("/analyses/{analysis}/explain")
def read_explanation(analysis: str, body: m.ExplainRequest, _: Posting, s: S) -> E[m.ExplanationView]:
    return E(data=s.view(analysis).explain(body))


@api.post("/analyses/{analysis}/lineage")
def read_lineage(analysis: str, body: m.LineageRequest, _: Posting, s: S) -> E[m.LineageView]:
    return E(data=s.view(analysis).follow(body))


@api.post("/analyses/{analysis}/reveal")
def reveal(analysis: str, body: m.RevealRequest, _: Posting, s: S) -> E[m.RevealView]:
    """Selected memory or request text from the verified case. Answers and supports are never included."""
    v = s.view(analysis)
    found = s.ws.matching_case(v.run_item, v.a.run.plan)
    if found is None:
        raise StudioError(409, "CASE_MISSING", "The frozen case for this run is not in a registered folder.",
                          "Register its folder with --cases-root.")
    case = s.ws.case(found)
    known = {x.id: x.text for x in case.memories} if body.kind == "memories" else {t.id: t.request for t in case.tasks}
    if set(body.ids) - set(known):
        raise not_found("text")
    return E(data=m.RevealView(texts={i: known[i] for i in body.ids}))


@api.post("/analyses/{analysis}/report")
def private_report(analysis: str, body: m.Empty, _: Posting, s: S) -> E[m.ReportView]:
    """The engine's own report, for this person on this computer. It is not the public export."""
    return E(data=m.ReportView(markdown=markdown(s.view(analysis).a)))


@api.post("/analyses/{analysis}/exports", status_code=202)
def export(analysis: str, body: m.ExportRequest, who: Writing, s: S) -> E[m.Accepted]:
    ws = s.ws
    ws.get(analysis, "analysis")

    def work(phase: Phase) -> Outcome:
        phase("reporting")
        v = s.view(analysis)
        handle = ws.new_handle("dl")
        out = ws.root / "exports" / handle
        dl.export_public(v.a, out, synthetic=v.t.meta["semantic_digest"] in ws.example_cases)
        files = sorted(p for p in out.rglob("*") if p.is_file())
        archive = out.with_suffix(".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                z.writestr(zipfile.ZipInfo(str(p.relative_to(out)), (2000, 1, 1, 0, 0, 0)), p.read_bytes())
        os.chmod(archive, 0o600)
        listing = [{"name": str(p.relative_to(out)), "bytes": p.stat().st_size} for p in files]
        report = (out / "report.md").read_text("utf-8") if (out / "report.md").exists() else ""
        shutil.rmtree(out)
        ws.add("dl", "download", {"path": str(archive), "session": digest(who[0])}, handle=handle)
        return Outcome(m.Resource(kind="download", handle=handle, detail={
            "files": listing, "bytes": archive.stat().st_size, "expiresIn": DOWNLOAD_SECONDS, "report": report}))
    return _once(s, who, f"export:{analysis}", body.model_dump(),  # type: ignore[return-value]
                 lambda: _queued(s.jobs.submit("export", work)))


@api.get("/downloads/{download}", response_class=FileResponse)
def fetch(download: str, session: Session, s: S) -> FileResponse:
    s.ws.expire()
    item = s.ws.get(download, "download")
    if item.body["session"] != digest(session) or not item.path.is_file():
        raise not_found("download")
    return FileResponse(item.path, media_type="application/zip", filename="dreamlab-public.zip")


@api.post("/compare")
def compare_runs(body: m.CompareRequest, _: Posting, s: S) -> E[m.CompareView]:
    left, right = (s.ws.run(s.ws.get(x, "run")) for x in (body.left_run, body.right_run))
    return E(data=compare(left, right, body))


@api.post("/twins")
def twin_runs(body: m.TwinRequest, _: Posting, s: S) -> E[m.TwinView]:
    """Joint correctness on matched histories where one fact differs."""
    a, b = (s.ws.run(s.ws.get(x, "run")) for x in (body.original, body.changed))
    return E(data=twins(a, b, body))


@api.post("/aggregate")
def aggregate_studies(body: m.AggregateRequest, _: Posting, s: S) -> E[m.AggregateView]:
    if len(set(body.analysis_handles)) != len(body.analysis_handles):
        raise StudioError(422, "REPEATED_STUDY", "Each study can be included once.")
    return E(data=aggregate([s.view(h) for h in body.analysis_handles], body))


# ---------------------------------------------------------------- application

def _fail(status: int, body: m.ErrorBody) -> JSONResponse:
    return JSONResponse({"schema": m.API_SCHEMA, "error": body.model_dump(mode="json", by_alias=True)}, status_code=status)


def _guard(access: Access, request: Request) -> StudioError | None:
    """Exact host, exact origin, and no cross-site caller. This is checked before any handler runs."""
    if request.headers.get("host") not in access.hosts:
        return StudioError(403, "BAD_HOST", "The studio answers only on its own local address.")
    if not request.url.path.startswith("/api/"):
        return None
    origin = request.headers.get("origin")
    if (origin is not None and origin not in access.origins) or (origin is None and request.method != "GET"):
        return StudioError(403, "BAD_ORIGIN", "This request did not come from the studio page.")
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return StudioError(403, "BAD_ORIGIN", "This request did not come from the studio page.")
    if request.method not in ("GET", "HEAD"):
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            return StudioError(411, "LENGTH_REQUIRED", "This request has no declared size.")
        if int(size) > UPLOAD_BYTES + 65536:
            return StudioError(413, "TOO_LARGE", "This request is over the size limit.")
    return None


def create_app(studio: Studio | None = None, *, static: Path = STATIC) -> FastAPI:
    app = FastAPI(title="DreamLab studio", version="1", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.studio = studio

    @app.middleware("http")
    async def contain(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:  # noqa: BLE001 - never let a traceback or a path reach the page or the log
            return _fail(*project(exc))

    @app.middleware("http")
    async def protect(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        problem = _guard(request.app.state.studio.access, request)
        response = _fail(problem.status, problem.body) if problem else await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
            "Cross-Origin-Opener-Policy": "same-origin"})
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        rows = [{"field": ".".join(str(x) for x in e["loc"][1:]), "problem": e["msg"]} for e in exc.errors()][:20]
        return _fail(422, m.ErrorBody(namespace="studio", code="INVALID_REQUEST", message="This request is not valid.",
                                      remedy="Check the listed fields.", details=clean(rows)))

    @app.exception_handler(StarletteHTTPException)
    async def http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        body = not_found("page").body if exc.status_code == 404 else m.ErrorBody(
            namespace="studio", code="HTTP_ERROR", message="This request is not supported.")
        return _fail(exc.status_code, body)

    async def known(_: Request, exc: Exception) -> JSONResponse:
        return _fail(*project(exc))
    app.add_exception_handler(StudioError, known)
    app.add_exception_handler(dl.DreamLabError, known)

    app.include_router(api)
    if (static / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static, html=True))
    else:
        @app.get("/", include_in_schema=False)
        def missing() -> HTMLResponse:
            return HTMLResponse(MISSING, status_code=503)
    return app


def openapi() -> Mapping[str, Any]:
    """The checked API description. Browser types are generated from it."""
    return create_app(None).openapi()


__all__ = ["Access", "BUILD", "STATIC", "Studio", "create_app", "openapi"]
