"""Private workspace: opaque handles, bounded discovery and verified access to engine artifacts.

The engine's directories stay the only store of measured values. This catalog holds names, handles and jobs.
Registered roots are read-only: opening a WAL database creates side files, so those runs are read from private copies.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import dreamlab as dl

from ..construct.draft import load_draft
from ..engine.store import Store
from ..ingest.trace import RedactionRule
from ..schema.canonical import digest, digest_bytes, read_json, strict_loads
from ..schema.records import CASE_SCHEMA, ID_PATTERN, parse_record
from .errors import StudioError, not_found, project
from .models import AnalysisRef, Budget, ErrorBody, RunDetail, RunSummary

MAX_DIRS, MAX_DEPTH, MAX_RUNS = 5000, 5, 1000
UPLOAD_BYTES = 8 * 1024 * 1024
STAGED_SECONDS = 24 * 3600
DOWNLOAD_SECONDS = 3600
RUN_FILES = ("run.json", "plan.json", "run.sqlite")
CASE_FILES = ("manifest.json", "case.json")

_DDL = """
CREATE TABLE IF NOT EXISTS items(handle TEXT PRIMARY KEY, kind TEXT NOT NULL, natural TEXT UNIQUE, body TEXT NOT NULL,
  created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS items_kind ON items(kind, created);
CREATE TABLE IF NOT EXISTS jobs(job TEXT PRIMARY KEY, operation TEXT NOT NULL, phase TEXT NOT NULL, created REAL NOT NULL,
  updated REAL NOT NULL, run TEXT, planned INTEGER, request TEXT NOT NULL, resource TEXT, error TEXT, next_job TEXT);
CREATE TABLE IF NOT EXISTS requests(key TEXT PRIMARY KEY, session TEXT NOT NULL, operation TEXT NOT NULL,
  digest TEXT NOT NULL, status INTEGER, response TEXT, created REAL NOT NULL);
"""


@dataclass(frozen=True)
class Item:
    handle: str
    kind: str
    body: dict[str, Any]
    created: float

    @property
    def path(self) -> Path:
        return Path(self.body["path"])


@dataclass
class Settings:
    workspace: Path
    runs_roots: tuple[Path, ...] = ()
    cases_roots: tuple[Path, ...] = ()
    read_only: bool = False
    examples: Path | None = None
    providers: Mapping[str, Path] = field(default_factory=dict)
    redactions: Mapping[str, Path] = field(default_factory=dict)
    allow_remote: bool = False


def _inside(path: Path, root: Path) -> bool:
    """The real location must be the root itself or lie below it, whatever links are involved."""
    try:
        return path.resolve(strict=True).is_relative_to(root)
    except OSError:
        return False


def _plain(folder: Path, names: tuple[str, ...]) -> bool:
    return all((folder / n).is_file() and not (folder / n).is_symlink() for n in names)


class Workspace:
    def __init__(self, settings: Settings, registry: dl.Registry, redactions: Mapping[str, tuple[RedactionRule, ...]]) -> None:
        self.settings, self.registry, self.redactions = settings, registry, dict(redactions)
        self.read_only = settings.read_only
        self._temp: tempfile.TemporaryDirectory[str] | None = None
        self._lock_file: Any = None
        self.runs_roots = [p.resolve(strict=True) for p in settings.runs_roots]
        self.cases_roots = [p.resolve(strict=True) for p in settings.cases_roots]
        if self.read_only:
            # A read-only session keeps its own catalog and copies, and never writes to the workspace it shows.
            self._temp = tempfile.TemporaryDirectory(prefix="dreamlab-studio-")
            if settings.workspace.is_dir():
                shown = settings.workspace.resolve(strict=True)
                self.runs_roots += [shown / "runs"] if (shown / "runs").is_dir() else []
                self.cases_roots += [shown / "cases"] if (shown / "cases").is_dir() else []
            root = Path(self._temp.name)
        else:
            root = settings.workspace
            root.mkdir(parents=True, exist_ok=True)
        self.root = root.resolve(strict=True)
        os.chmod(self.root, 0o700)
        if not self.read_only:
            self._take_lock()
        for name in ("staged", "drafts", "cases", "designs", "runs", "exports", "cache"):
            (self.root / name).mkdir(exist_ok=True, mode=0o700)
        self._db_lock = threading.RLock()
        self._db = sqlite3.connect(self.root / "studio.sqlite", check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_DDL)
        os.chmod(self.root / "studio.sqlite", 0o600)
        self._runs: OrderedDict[str, tuple[str, dl.Run]] = OrderedDict()
        self._analyses: OrderedDict[tuple[str, str, str], dl.Analysis] = OrderedDict()
        self._cache_lock = threading.RLock()
        self._examples: set[str] | None = None
        self.expire()
        self._register_examples()
        self.scan()

    def _take_lock(self) -> None:
        handle = open(self.root / "studio.lock", "w")  # noqa: SIM115 - held for the life of the process
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise StudioError(409, "WORKSPACE_BUSY", "Another studio is using this workspace.",
                              "Close it first, choose another workspace, or start with --read-only.") from None
        self._lock_file = handle

    def close(self) -> None:
        with self._db_lock:
            self._db.close()
        if self._lock_file:
            self._lock_file.close()
        if self._temp:
            self._temp.cleanup()

    # ------------------------------------------------------------ catalog

    def rows(self, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._db_lock:
            return self._db.execute(sql, args).fetchall()

    def execute(self, sql: str, args: tuple[Any, ...] = ()) -> int:
        with self._db_lock:
            return self._db.execute(sql, args).rowcount

    def add(self, prefix: str, kind: str, body: dict[str, Any], *, natural: str | None = None,
            handle: str | None = None) -> Item:
        """Register an artifact once. The same place on disk always keeps its handle."""
        with self._db_lock:
            if natural is not None:
                old = self._db.execute("SELECT * FROM items WHERE natural=?", (natural,)).fetchone()
                if old:
                    self._db.execute("UPDATE items SET body=? WHERE handle=?", (json.dumps(body), old["handle"]))
                    return Item(old["handle"], kind, body, old["created"])
            handle = handle or self.new_handle(prefix)
            now = time.time()
            self._db.execute("INSERT INTO items VALUES(?,?,?,?,?)", (handle, kind, natural, json.dumps(body), now))
        return Item(handle, kind, body, now)

    @staticmethod
    def new_handle(prefix: str) -> str:
        return f"{prefix}_{secrets.token_hex(9)}"

    def get(self, handle: str, kind: str) -> Item:
        found = self.rows("SELECT * FROM items WHERE handle=? AND kind=?", (handle, kind))
        if not found:
            raise not_found(kind)
        r = found[0]
        return Item(r["handle"], r["kind"], json.loads(r["body"]), r["created"])

    def items(self, kind: str) -> list[Item]:
        return [Item(r["handle"], r["kind"], json.loads(r["body"]), r["created"])
                for r in self.rows("SELECT * FROM items WHERE kind=? ORDER BY created DESC, handle", (kind,))]

    def update(self, item: Item, **change: Any) -> Item:
        body = {**item.body, **change}
        self.execute("UPDATE items SET body=? WHERE handle=?", (json.dumps(body), item.handle))
        return Item(item.handle, item.kind, body, item.created)

    def remove(self, item: Item) -> None:
        self.execute("DELETE FROM items WHERE handle=?", (item.handle,))

    def expire(self) -> None:
        now = time.time()
        for item in self.items("source"):
            if not item.body.get("example") and now - item.created > STAGED_SECONDS:
                item.path.unlink(missing_ok=True)
                self.remove(item)
        for item in self.items("download"):
            if now - item.created > DOWNLOAD_SECONDS:
                item.path.unlink(missing_ok=True)
                self.remove(item)

    # ------------------------------------------------------------ discovery

    def _walk(self, root: Path) -> Iterator[Path]:
        """Bounded, link-free walk of one registered root."""
        seen = 0
        queue = [(root, 0)]
        while queue:
            folder, depth = queue.pop(0)
            seen += 1
            if seen > MAX_DIRS:
                return
            yield folder
            if depth >= MAX_DEPTH:
                continue
            try:
                inner = sorted(e.path for e in os.scandir(folder) if e.is_dir(follow_symlinks=False)
                               and not e.name.startswith("."))
            except OSError:
                continue
            queue += [(Path(p), depth + 1) for p in inner]

    def scan(self) -> dict[str, int]:
        """Refresh handles for runs and cases below the authorized roots."""
        found: set[str] = set()
        count = {"runs": 0, "cases": 0}
        for root, own in [(self.root / "cases", True), (self.root / "runs", True),
                          *((p, False) for p in (*self.cases_roots, *self.runs_roots))]:
            for folder in self._walk(root):
                if _plain(folder, CASE_FILES) and _inside(folder, root):
                    count["cases"] += 1
                    found.add(self._note("cs", "case", folder, root, own))
                elif _plain(folder, RUN_FILES) and _inside(folder, root) and count["runs"] < MAX_RUNS:
                    count["runs"] += 1
                    found.add(self._note("rn", "run", folder, root, own))
        for kind in ("run", "case"):
            for item in self.items(kind):
                if item.handle not in found and not item.path.exists():
                    self.remove(item)
        return count

    def _note(self, prefix: str, kind: str, folder: Path, root: Path, own: bool) -> str:
        natural = f"{kind}:{folder.resolve()}"
        old = self.rows("SELECT handle, body FROM items WHERE natural=?", (natural,))
        extra = json.loads(old[0]["body"]) if old else {}
        return self.add(prefix, kind, {**extra, "path": str(folder), "root": str(root), "own": own}, natural=natural).handle

    def _register_examples(self) -> None:
        base = self.settings.examples
        if base is None:
            return
        shipped = [("atlas", "authored.json", "case", "Atlas case"), ("atlas", "design.json", "design", "Atlas design"),
                   ("atlas", "trace.jsonl", "trace", "Atlas trace"), ("atlas", "laws.json", "laws", "Atlas workloads"),
                   ("ledger", "authored.json", "case", "Ledger case"),
                   ("ledger", "reworded.json", "case", "Reworded ledger case"),
                   ("ledger", "oracle.json", "design", "Ledger design, analytic"),
                   ("ledger", "behavior.json", "design", "Ledger design, program reader"),
                   ("ledger", "laws.json", "laws", "Ledger workloads"),
                   ("narrative", "trace.jsonl", "trace", "Narrative trace"),
                   ("narrative", "design.json", "design", "Narrative design, recorded reader"),
                   ("kyoto", "authored.json", "case", "Kyoto case"), ("kyoto", "design.json", "design", "Kyoto design")]
        for folder, name, kind, label in shipped:
            path = base / folder / name
            if path.is_file():
                self.add("src", "source", {"path": str(path), "kind": kind, "label": label, "example": True},
                         natural=f"example:{folder}/{name}")

    # ------------------------------------------------------------ sources

    def stage(self, kind: str, data: bytes, suffix: str, label: str) -> Item:
        handle = self.new_handle("src")
        path = self.root / "staged" / f"{handle}{suffix}"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        return self.add("src", "source", {"path": str(path), "kind": kind, "label": label, "example": False}, handle=handle)

    def source(self, handle: str, kind: str) -> Item:
        item = self.get(handle, "source")
        if item.body["kind"] != kind:
            raise StudioError(422, "WRONG_SOURCE", f"This step needs a {kind} file.", f"Choose a {kind} source.")
        return item

    def checkpoints(self, item: Item) -> dict[str, list[str]]:
        """Session names and event IDs only. Later messages are never returned, not even as a preview."""
        path = item.path
        out: dict[str, list[Any]] = {}
        text = path.read_bytes().decode("utf-8")
        if path.suffix == ".jsonl":
            for number, line in enumerate(text.split("\n"), 1):
                if not line.strip():
                    continue
                try:
                    r = strict_loads(line, stage="ingest", name=f"line-{number}")
                    if not isinstance(r, dict) or not isinstance(r.get("session"), str):
                        raise dl.DreamLabError("UNSUPPORTED_RECORD", "stream record needs a string session", stage="ingest",
                                               object_id=f"line-{number}")
                except dl.DreamLabError:
                    if out:
                        break  # Checkpoints before a broken line stay usable, as they are in the engine.
                    raise
                out.setdefault(r["session"], []).append(r.get("id"))
        elif path.suffix == ".json":
            body = strict_loads(text, stage="ingest")
            if not isinstance(body, dict) or not isinstance(body.get("session"), str) \
                    or not isinstance(body.get("messages"), list):
                raise dl.DreamLabError("UNSUPPORTED_RECORD", 'expected {"session": ..., "messages": [...]}', stage="ingest")
            out[body["session"]] = [m.get("id") if isinstance(m, dict) else None for m in body["messages"]]
        else:
            out["notes"] = [None for line in text.split("\n") if line.strip()]
        ok = re.compile(ID_PATTERN)
        return {s: [i if isinstance(i, str) and ok.fullmatch(i) else f"e{n:02d}" for n, i in enumerate(ids, 1)]
                for s, ids in out.items()}

    def check_source(self, item: Item) -> ErrorBody | None:
        try:
            kind = item.body["kind"]
            if kind == "trace":
                self.checkpoints(item)
            elif kind == "case":
                body = read_json(item.path, stage="validate")
                if not isinstance(body, dict) or body.get("schema") != CASE_SCHEMA:
                    raise dl.DreamLabError("SCHEMA_INVALID", "unsupported or missing case schema version", stage="validate",
                                           remedy=f'Set "schema" to "{CASE_SCHEMA}".')
                dl.freeze(parse_record(dl.Case, body, stage="validate"))
            elif kind == "design":
                dl.load_design(item.path)
            else:
                dl.load_laws(item.path, normalize_counts=True)
        except (dl.DreamLabError, UnicodeDecodeError, AttributeError, TypeError, ValueError) as exc:
            if isinstance(exc, dl.DreamLabError):
                return project(exc)[1]
            return ErrorBody(namespace="studio", code="UNREADABLE", message="This file is not readable as the chosen kind.")
        return None

    # ------------------------------------------------------------ cases

    def case(self, item: Item) -> dl.FrozenCase:
        if not _inside(item.path, Path(item.body["root"])):
            raise StudioError(403, "OUTSIDE_ROOT", "This case is outside the registered folders.")
        return dl.load_case(item.path)

    def matching_case(self, run: Item, plan: dl.Plan) -> Item | None:
        """The frozen case with the plan's manifest digest, found only below registered roots."""
        want = plan.data["case"]["manifest_digest"]
        for item in self.items("case"):
            try:
                if read_json(item.path / "manifest.json", stage="load").get("manifest_digest") == want:
                    self.case(item)
                    return item
            except (dl.DreamLabError, StudioError, OSError, AttributeError):
                continue
        inner = run.path / "private" / "case"
        if _plain(inner, CASE_FILES) and _inside(inner, run.path.resolve()):
            try:
                if dl.load_case(inner).manifest["manifest_digest"] == want:
                    return self.add("cs", "case", {"path": str(inner), "root": run.body["root"], "own": run.body["own"]},
                                    natural=f"case:{inner.resolve()}")
            except dl.DreamLabError:
                return None
        return None

    # ------------------------------------------------------------ runs

    def _signature(self, item: Item) -> str:
        p = item.path
        parts: list[Any] = [digest_bytes((p / "run.json").read_bytes()), digest_bytes((p / "plan.json").read_bytes())]
        for f in ("run.sqlite", "run.sqlite-wal"):
            if (p / f).exists():
                st = (p / f).stat()
                parts.append([f, st.st_size, st.st_mtime_ns] if not item.body["own"] else [f, st.st_size])
        parts += [[s.parent.name, digest_bytes(s.read_bytes())] for s in sorted((p / "analysis").glob("*/summary.json"))]
        return digest(parts)[:24]

    def revision(self, item: Item) -> str:
        """Changes whenever the manifest, plan or any saved analysis changes."""
        p = item.path
        if not _inside(p, Path(item.body["root"])) or not _plain(p, RUN_FILES):
            raise not_found("run")
        return digest([digest_bytes((p / "run.json").read_bytes()), digest_bytes((p / "plan.json").read_bytes()), [
            [s.parent.name, digest_bytes(s.read_bytes())] for s in sorted((p / "analysis").glob("*/summary.json"))
            if not s.is_symlink()]])[:24]

    def run(self, item: Item) -> dl.Run:
        """A verified run. Registered roots are copied first, because opening the database would write to them."""
        rev = self.revision(item)
        with self._cache_lock:
            held = self._runs.get(item.handle)
            if held and held[0] == rev:
                self._runs.move_to_end(item.handle)
                return held[1]
            path = item.path if item.body["own"] else self._copy(item)
            run = dl.load_run(path)
            self._runs[item.handle] = (rev, run)
            while len(self._runs) > 32:
                self._runs.popitem(last=False)
            return run

    def _copy(self, item: Item) -> Path:
        out = self.root / "cache" / item.handle / self._signature(item)
        if (out / "ready").exists():
            return out
        shutil.rmtree(out.parent, ignore_errors=True)
        out.mkdir(parents=True, mode=0o700)
        for name in (*RUN_FILES, "run.sqlite-wal"):
            source = item.path / name
            if source.is_file() and not source.is_symlink():
                shutil.copyfile(source, out / name)
        for source in (item.path / "analysis").glob("*/summary.json"):
            if not source.is_symlink() and _inside(source, item.path.resolve()):
                (out / "analysis" / source.parent.name).mkdir(parents=True)
                shutil.copyfile(source, out / "analysis" / source.parent.name / "summary.json")
        (out / "ready").touch()
        return out

    def forget(self, handle: str) -> None:
        with self._cache_lock:
            self._runs.pop(handle, None)
            for key in [k for k in self._analyses if k[0] == handle]:
                del self._analyses[key]

    def saved_analyses(self, item: Item) -> list[AnalysisRef]:
        out = []
        for s in sorted((item.path / "analysis").glob("*/summary.json")):
            if s.is_symlink():
                continue
            try:
                body = read_json(s, stage="analyze")
                out.append(AnalysisRef(handle=self._analysis_handle(item, body["name"], True), name=body["name"],
                                       persisted=True, partial=body["status"] == "partial"))
            except (dl.DreamLabError, KeyError, TypeError):
                continue
        out.sort(key=lambda a: (a.name != "default", a.name))
        return out

    def _analysis_handle(self, item: Item, name: str, persisted: bool) -> str:
        return self.add("an", "analysis", {"run": item.handle, "name": name, "persisted": persisted},
                        natural=f"analysis:{item.handle}:{name}").handle

    def analysis(self, handle: str) -> tuple[Item, Item, dl.Analysis, str]:
        """(analysis item, run item, verified analysis, revision). Recomputed only when the run changed."""
        item = self.get(handle, "analysis")
        run_item = self.get(item.body["run"], "run")
        rev = self.revision(run_item)
        key = (run_item.handle, rev, item.body["name"])
        with self._cache_lock:
            found = self._analyses.get(key)
            if found is None:
                found = dl.load_analysis(self.run(run_item), name=item.body["name"])
                self._analyses[key] = found
                while len(self._analyses) > 6:
                    self._analyses.popitem(last=False)
            self._analyses.move_to_end(key)
        if self.revision(run_item) != rev:
            raise StudioError(409, "STALE_REVISION", "This run changed while it was being read.", "Reload the study.")
        saved = (run_item.path / "analysis" / item.body["name"] / "summary.json").exists()
        if saved != item.body["persisted"]:
            item = self.update(item, persisted=saved)
        return item, run_item, found, rev

    def summary(self, item: Item) -> RunSummary:
        base: dict[str, Any] = {
            "handle": item.handle, "label": "Unreadable run", "origin": "workspace" if item.body["own"] else "registered",
            "status": "unreadable", "problem": None, "writable": bool(item.body["own"]) and not self.read_only, "created": None,
            "revision": None, "counts": {}, "observations": None, "tasks": None, "memories": None, "budget": None,
            "evidence": [], "split": None, "analyses": []}
        try:
            base["revision"] = self.revision(item)
            run = self.run(item)
        except (dl.DreamLabError, StudioError, OSError, KeyError, TypeError, ValueError, sqlite3.Error) as exc:
            base["problem"] = project(exc)[1]
            return RunSummary(**base)
        meta, m = run.plan.data["case"], run.manifest
        analyses = self.saved_analyses(item)
        if run.complete and all(a.name != "default" for a in analyses):
            analyses.insert(0, AnalysisRef(handle=self._analysis_handle(item, "default", False), name="default",
                                           persisted=False, partial=False))
        base.update(label=meta["case_id"], status=run.status, created=m["timing"]["created"], counts=m["counts"],
                    observations=run.plan.logical_observations, tasks=len(meta["task_order"]), memories=len(meta["ids"]),
                    budget=Budget(**meta["budget"]), evidence=sorted({a.evidence_type for a in run.plan.arms}),
                    split=meta["split"], analyses=analyses)
        return RunSummary(**base)

    def detail(self, item: Item) -> RunDetail:
        s = self.summary(item)
        if s.problem:
            return RunDetail(**dict(s), accounting={}, failures={}, limits={}, environment={}, limit_reached=False,
                             plan_digest=None, case_verified=False, retained_content=False, can_resume=False,
                             can_analyze=False, can_regrade=False)
        run = self.run(item)
        m = run.manifest
        case = self.matching_case(item, run.plan)
        kept = bool(run.plan.data["design"]["retain_content"])
        env = {k: m["environment"].get(k) for k in ("python", "sqlite", "dreamlab")}
        return RunDetail(**dict(s), accounting=m["accounting"], failures={str(k): v for k, v in m["failures"].items()},
                         limits=m["limits"], environment=env, limit_reached=bool(m["limit_reached"]),
                         plan_digest=run.plan.digest, case_verified=case is not None, retained_content=kept,
                         can_resume=s.writable and not run.complete and case is not None, can_analyze=s.writable,
                         can_regrade=s.writable and run.complete and kept)

    def live_counts(self, item: Item) -> dict[str, int] | None:
        """Finished and waiting trials of an owned run, read from the engine's own store."""
        if not item.body["own"] or not (item.path / "run.sqlite").exists():
            return None
        try:
            store = Store(item.path / "run.sqlite")
        except (dl.DreamLabError, sqlite3.Error):
            return None
        try:
            return store.counts()
        except sqlite3.Error:
            return None
        finally:
            store.close()

    @property
    def example_cases(self) -> set[str]:
        """Semantic digests of the shipped, made-up cases. A run on one of them is labeled synthetic."""
        if self._examples is None:
            self._examples = set()
            for item in self.items("source"):
                if item.body.get("example") and item.body["kind"] == "case":
                    self._examples.add(dl.freeze(item.path).semantic_digest)
        return self._examples

    # ------------------------------------------------------------ drafts

    def draft(self, item: Item) -> tuple[dl.Draft, str]:
        body = load_draft(item.path / "draft.json")
        diagnostics = read_json(item.path / "diagnostics.json", stage="review")
        return dl.Draft(body.data, diagnostics), digest(body.data)[:24]


__all__ = ["DOWNLOAD_SECONDS", "Item", "Settings", "UPLOAD_BYTES", "Workspace"]
