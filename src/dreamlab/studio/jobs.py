"""One mutation at a time, on one worker thread, with a persisted record of every operation."""

from __future__ import annotations

import json
import queue
import threading
import time
from collections.abc import Callable
from functools import partial
from typing import Any

import dreamlab as dl

from .errors import StudioError, not_found, project
from .models import ErrorBody, JobView, Resource
from .workspace import Workspace

TERMINAL = {"succeeded", "incomplete", "failed", "interrupted", "requires_action"}
QUEUE_LIMIT = 32


class Outcome:
    def __init__(self, resource: Resource | None, phase: str = "succeeded", next_job: str | None = None) -> None:
        self.resource, self.phase, self.next_job = resource, phase, next_job


Work = Callable[[Callable[[str], None]], Outcome]


class Jobs:
    def __init__(self, ws: Workspace) -> None:
        self.ws = ws
        self._queue: queue.Queue[tuple[str, Work] | None] = queue.Queue()
        self._reconcile()
        self._thread = threading.Thread(target=self._loop, name="studio-worker", daemon=True)
        self._thread.start()

    def _reconcile(self) -> None:
        """Work that was open when the last process ended is reported as interrupted, never restarted."""
        for r in self.ws.rows("SELECT * FROM jobs"):
            if r["phase"] in TERMINAL:
                continue
            error = ErrorBody(namespace="studio", code="INTERRUPTED", message="The studio stopped before this finished.",
                              remedy="Open the run to see what was saved, then resume it." if r["run"] else "Start it again.")
            self._save(r["job"], phase="interrupted", error=error.model_dump_json(by_alias=True))

    def _save(self, job: str, **change: Any) -> None:
        change["updated"] = time.time()
        sets = ", ".join(f"{k}=?" for k in change)
        self.ws.execute(f"UPDATE jobs SET {sets} WHERE job=?", (*change.values(), job))

    def _phase(self, job: str, phase: str) -> None:
        self._save(job, phase=phase)

    def submit(self, operation: str, work: Work, *, run: str | None = None, planned: int | None = None) -> str:
        if self._queue.qsize() >= QUEUE_LIMIT:
            raise StudioError(409, "QUEUE_FULL", "Too many operations are waiting.", "Wait for one to finish.")
        job = self.ws.new_handle("jb")
        now = time.time()
        self.ws.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,NULL,NULL,NULL)",
                        (job, operation, "queued", now, now, run, planned, "{}"))
        self._queue.put((job, work))
        return job

    def _loop(self) -> None:
        while (entry := self._queue.get()) is not None:
            job, work = entry
            try:
                self._save(job, phase="validating")
                out = work(partial(self._phase, job))
                body = None if out.resource is None else out.resource.model_dump_json(by_alias=True)
                self._save(job, phase=out.phase, resource=body, next_job=out.next_job)
            except Exception as exc:  # noqa: BLE001 - a failed job must not stop the worker
                error = project(exc)[1]
                phase = "requires_action" if isinstance(exc, dl.DreamLabError) and exc.code == "UNCERTAIN_CALL" else "failed"
                self._save(job, phase=phase, error=error.model_dump_json(by_alias=True))

    def view(self, job: str) -> JobView:
        found = self.ws.rows("SELECT * FROM jobs WHERE job=?", (job,))
        if not found:
            raise not_found("job")
        r = found[0]
        counts = None
        if r["run"]:
            try:
                counts = self.ws.live_counts(self.ws.get(r["run"], "run"))
            except StudioError:
                counts = None
        return JobView(job=r["job"], operation=r["operation"], phase=r["phase"], terminal=r["phase"] in TERMINAL,
                       created=r["created"], updated=r["updated"], run=r["run"], counts=counts, planned=r["planned"],
                       resource=Resource.model_validate_json(r["resource"]) if r["resource"] else None,
                       error=ErrorBody.model_validate_json(r["error"]) if r["error"] else None, next_job=r["next_job"])

    def recent(self) -> list[JobView]:
        return [self.view(r["job"]) for r in self.ws.rows("SELECT job FROM jobs ORDER BY created DESC LIMIT 30")]

    def busy(self, run: str) -> bool:
        marks = ",".join("?" * len(TERMINAL))
        return bool(self.ws.rows(f"SELECT 1 FROM jobs WHERE run=? AND phase NOT IN ({marks})", (run, *TERMINAL)))

    def close(self) -> None:
        self._queue.put(None)
        self._thread.join(timeout=30)


def remembered(ws: Workspace, key: str, session: str, operation: str, fingerprint: str,
               act: Callable[[], tuple[int, dict[str, Any]]]) -> tuple[int, dict[str, Any]]:
    """Run a state change at most once per key. The key is reserved before anything happens."""
    fresh = ws.execute("INSERT OR IGNORE INTO requests VALUES(?,?,?,?,NULL,NULL,?)",
                       (key, session, operation, fingerprint, time.time()))
    if not fresh:
        old = ws.rows("SELECT * FROM requests WHERE key=?", (key,))[0]
        if (old["session"], old["operation"], old["digest"]) != (session, operation, fingerprint):
            raise StudioError(409, "KEY_REUSED", "This request key was already used for a different request.",
                              "Reload the page before trying again.")
        if old["status"] is None:
            raise StudioError(409, "IN_PROGRESS", "This request is already being handled.", "Check recent activity.")
        return old["status"], json.loads(old["response"])
    try:
        status, body = act()
    except Exception:
        # Nothing was created, so the same key may be used once the input is corrected.
        ws.execute("DELETE FROM requests WHERE key=?", (key,))
        raise
    ws.execute("UPDATE requests SET status=?, response=? WHERE key=?", (status, json.dumps(body), key))
    return status, body


__all__ = ["Jobs", "Outcome", "TERMINAL", "remembered"]
