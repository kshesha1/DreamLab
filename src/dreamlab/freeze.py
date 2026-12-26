"""Cross-record validation, normalization and the immutable frozen case directory."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any

from .errors import DreamLabError
from .schema.canonical import (
    canonical_bytes,
    digest,
    digest_bytes,
    read_json,
    strict_loads,
    text_digest,
    write_json,
)
from .schema.records import (
    CASE_SCHEMA,
    Budget,
    Case,
    Key,
    Law,
    Memory,
    Metadata,
    Task,
    TaskStatus,
    parse_record,
    typed_ok,
)
from .version import __version__

FROZEN_SCHEMA = "dreamlab.frozen/1"
CASE_FILES = ("snapshot.json", "tasks.json", "evaluation.json", "provenance.json", "case.json")


@dataclass(frozen=True)
class FrozenMemory:
    id: str
    text: str
    cost: int
    event: str
    seq: int
    role: str
    start: int
    end: int


def _issue(code: str, path: str, constraint: str, obj: str | None = None) -> dict[str, Any]:
    return {"code": code, "path": path, "constraint": constraint, "object_id": obj}


def _dups(ids: list[str]) -> list[str]:
    return sorted({i for i in ids if ids.count(i) > 1})


def subset_costs(costs: list[int], cap: int) -> set[int]:
    reach = {0}
    for c in costs:
        reach |= {r + c for r in reach if r + c <= cap}
    return reach


def check_case(case: Case) -> list[dict[str, Any]]:
    """Every cross-record violation, so an author can fix a file in one pass."""
    out: list[dict[str, Any]] = []
    events = {e.id: e for e in case.events}
    task_ids = [t.id for t in case.tasks]
    mem_ids = [m.id for m in case.memories]
    law_ids = [w.id for w in case.private.laws]
    for label, ids in (("events", [e.id for e in case.events]), ("memories", mem_ids), ("tasks", task_ids),
                       ("private.laws", law_ids)):
        out += [_issue("DUPLICATE_ID", f"$.{label}", "IDs must be unique", i) for i in _dups(ids)]
    for i, (a, b) in enumerate(zip(case.events, case.events[1:], strict=False)):
        if b.seq <= a.seq:
            out.append(_issue("SCHEMA_INVALID", f"$.events[{i + 1}].seq", "seq must strictly increase", b.id))
    if case.events[-1].id != case.through:
        out.append(_issue("CHECKPOINT_MISSING", "$.through", "through must be the last event", case.through))
    spans: list[tuple[str, int, int, str]] = []
    for i, m in enumerate(case.memories):
        event = events.get(m.event)
        if event is None:
            out.append(_issue("SPAN_INVALID", f"$.memories[{i}].event", "unknown event", m.id))
            continue
        start, end = (0, len(event.text)) if m.start is None or m.end is None else (m.start, m.end)
        if not 0 <= start < end <= len(event.text) or not event.text[start:end].strip():
            out.append(_issue("SPAN_INVALID", f"$.memories[{i}]", "span must be nonempty and inside the event",
                              m.id))
            continue
        spans.append((m.event, start, end, m.id))
    if not case.policies.overlaps_reviewed:
        for i, (ev, s, e, mid) in enumerate(spans):
            for ev2, s2, e2, _ in spans[:i]:
                if ev == ev2 and (s, e) != (s2, e2) and s < e2 and s2 < e:
                    out.append(_issue("CONFLICT", "$.memories", "overlapping unequal spans need "
                                      "policies.overlaps_reviewed=true", mid))
    for tid in sorted(set(task_ids) ^ set(case.private.keys)):
        out.append(_issue("SCHEMA_INVALID", "$.private.keys", "exactly one key per task is required", tid))
    for t in case.tasks:
        key = case.private.keys.get(t.id)
        if key is None:
            continue
        path = f"$.private.keys.{t.id}"
        if set(key.answer) != set(t.fields):
            out.append(_issue("SCHEMA_INVALID", f"{path}.answer", "answer fields must equal task fields", t.id))
        for name, kind in t.fields.items():
            if name in key.answer and not typed_ok(key.answer[name], kind):
                out.append(_issue("SCHEMA_INVALID", f"{path}.answer.{name}", f"expected type {kind}", t.id))
        for name in key.tolerances or {}:
            if t.fields.get(name) != "number":
                out.append(_issue("SCHEMA_INVALID", f"{path}.tolerances.{name}",
                                  "tolerance needs a number field", t.id))
        for row in key.supports or ():
            for mid in row:
                if mid not in mem_ids:
                    out.append(_issue("SCHEMA_INVALID", f"{path}.supports", "undeclared memory ID", t.id))
    for i, law in enumerate(case.private.laws):
        if set(law.weights) != set(task_ids):
            out.append(_issue("INVALID_LAW", f"$.private.laws[{i}].weights",
                              "weights must list every task ID, including zero mass", law.id))
    return out


def raise_issues(issues: list[dict[str, Any]], stage: str) -> None:
    if issues:
        first = issues[0]
        raise DreamLabError(first["code"], f"{first['path']}: {first['constraint']}", stage=stage,
                            object_id=first["object_id"], details=issues, remedy="Correct the listed records.")


def effective_costs(case: Case) -> dict[str, int]:
    return {m.id: 1 if case.budget.unit == "items" else m.cost for m in case.memories}


def reduce_supports(rows: Any) -> tuple[list[list[str]], bool]:
    """Remove duplicate sets and strict supersets. Returns the reduced list and whether it changed."""
    sets = sorted({frozenset(r) for r in rows}, key=lambda s: (len(s), sorted(s)))
    kept = [s for s in sets if not any(o < s for o in sets)]
    return [sorted(s) for s in kept], len(kept) != len(list(rows))


def task_content_digest(task: Task, key: Key, texts: dict[str, str]) -> str:
    used = sorted({m for row in key.supports or () for m in row})
    body = key.dump()
    body.pop("derivation", None)
    return digest([task.dump(), body, {m: texts.get(m) for m in used}])


def _number(value: Any) -> Any:
    return format(Decimal(str(value)).normalize(), "f") if isinstance(value, (int, float)) else value


def normalize(case: Case, *, source_format: str = "authored_json") -> Case:
    """Resolve spans, sort candidates, collapse duplicates, reduce supports and attach provenance."""
    raise_issues(check_case(case), "validate")
    events = {e.id: e for e in case.events}
    meta = case.metadata or Metadata(tool_version=__version__, source_format=source_format)
    warnings = list(meta.warnings)

    def text(m: Memory) -> str:
        return events[m.event].text[m.start:m.end]

    resolved = [Memory(id=m.id, event=m.event, start=0 if m.start is None else m.start,
                       end=len(events[m.event].text) if m.end is None else m.end, cost=m.cost)
                for m in case.memories]
    resolved.sort(key=lambda m: (events[m.event].seq, m.start or 0, m.end or 0, m.id))
    keep: list[Memory] = []
    alias: dict[str, str] = {}
    sources: dict[str, list[dict[str, Any]]] = {k: [c.dump() for c in v] for k, v in meta.sources.items()}
    for m in resolved:
        here = {"event": m.event, "start": m.start, "end": m.end}
        twin = next((k for k in keep if (k.event, k.start, k.end) == (m.event, m.start, m.end)
                     or (case.policies.duplicates == "collapse" and text(k).strip() == text(m).strip())), None)
        target = twin or m
        if twin is None:
            keep.append(m)
        else:
            if twin.cost != m.cost:
                raise_issues([_issue("CONFLICT", "$.memories", "duplicate evidence with unequal costs", m.id)],
                             "validate")
            warnings.append(f"collapsed duplicate memory {m.id} into {twin.id}")
        alias[m.id] = target.id
        cites = sources.setdefault(target.id, [])
        if here not in cites:
            cites.append(here)
    texts = {m.id: text(m) for m in keep}

    keys: dict[str, Any] = {}
    for tid, key in case.private.keys.items():
        body = key.dump()
        if key.supports is not None:
            rows = [[alias[m] for m in row] for row in key.supports]
            body["supports"], changed = reduce_supports([sorted(set(r)) for r in rows])
            if changed:
                warnings.append(f"reduced redundant support sets for {tid}")
        keys[tid] = body

    statuses: dict[str, Any] = {}
    reviews = list(meta.reviews)
    for t in case.tasks:
        current = task_content_digest(t, parse_record(Key, keys[t.id], stage="validate"), texts)
        old = meta.tasks.get(t.id)
        if old is None:
            old = TaskStatus(origin="authored", verification="author_supplied")
        elif old.content_digest not in (None, current):
            # A mechanical verification cannot survive an edit. Provisional labels stay provisional.
            level = old.verification if old.verification == "span_verified" else "author_supplied"
            reviews.append({"task": t.id, "action": "edited_after_export", "previous": old.verification})
            old = TaskStatus(origin=old.origin, verification=level, edited=True)
        statuses[t.id] = {**old.dump(), "content_digest": current}

    body = case.dump()
    body["memories"] = [m.dump() for m in keep]
    body["private"]["keys"] = keys
    meta_body = meta.dump()
    meta_body.update(tasks=statuses, reviews=reviews, warnings=list(dict.fromkeys(warnings)),
                     sources={m.id: sources[m.id] for m in keep})
    body["metadata"] = meta_body
    out = parse_record(Case, body, stage="validate")
    costs = list(effective_costs(out).values())
    if out.budget.mode == "exact" and out.budget.limit not in subset_costs(costs, out.budget.limit):
        raise DreamLabError("INFEASIBLE_BUDGET", "no candidate set meets the exact budget", stage="validate",
                            details={"limit": out.budget.limit, "available": sum(costs)},
                            remedy="Lower the budget or use mode at_most.")
    return out


@dataclass(frozen=True)
class FrozenCase:
    case: Case
    manifest: dict[str, Any]
    path: Path | None = None

    @cached_property
    def memories(self) -> tuple[FrozenMemory, ...]:
        events = {e.id: e for e in self.case.events}
        costs = effective_costs(self.case)
        return tuple(FrozenMemory(m.id, events[m.event].text[m.start:m.end], costs[m.id], m.event,
                                  events[m.event].seq, events[m.event].role, m.start or 0, m.end or 0)
                     for m in self.case.memories)

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(m.id for m in self.case.memories)

    @property
    def costs(self) -> dict[str, int]:
        return {m.id: m.cost for m in self.memories}

    @property
    def tasks(self) -> tuple[Task, ...]:
        return self.case.tasks

    @property
    def keys(self) -> dict[str, Key]:
        return self.case.private.keys

    @property
    def laws(self) -> tuple[Law, ...]:
        return self.case.private.laws

    @property
    def budget(self) -> Budget:
        return self.case.budget

    @property
    def metadata(self) -> Metadata:
        assert self.case.metadata is not None
        return self.case.metadata

    @property
    def semantic_digest(self) -> str:
        return str(self.manifest["semantic_digest"])

    def coverage_problem(self) -> str | None:
        """Why privileged coverage is unavailable, or None when every support label is usable."""
        unknown = [t.id for t in self.tasks if self.keys[t.id].supports is None]
        if unknown:
            return f"support is unknown for {', '.join(unknown)}"
        soft = [t for t, s in self.metadata.tasks.items() if s.verification == "span_verified"]
        return f"support is only provisional for {', '.join(soft)}" if soft else None


def semantic_content(case: Case) -> dict[str, Any]:
    events = {e.id: e for e in case.events}
    costs = effective_costs(case)
    return {
        "memories": [{"id": m.id, "text": events[m.event].text[m.start:m.end], "role": events[m.event].role,
                      "cost": costs[m.id]} for m in case.memories],
        "tasks": [t.dump() for t in case.tasks],
        "keys": {t: {"answer": {f: _number(v) if not isinstance(v, bool) else v for f, v in k.answer.items()},
                     "supports": None if k.supports is None else [list(s) for s in k.supports],
                     "tolerances": k.tolerances or {}} for t, k in case.private.keys.items()},
        "budget": case.budget.dump(),
    }


def build_files(case: Case) -> dict[str, Any]:
    assert case.metadata is not None
    events = {e.id: e for e in case.events}
    meta = case.metadata.dump()
    return {
        "snapshot.json": {
            "session": case.session, "through": case.through, "events": [e.dump() for e in case.events],
            "memories": [{**m.dump(), "text": events[m.event].text[m.start:m.end],
                          "text_digest": text_digest(events[m.event].text[m.start:m.end]),
                          "sources": meta["sources"][m.id]} for m in case.memories]},
        "tasks.json": {"tasks": [t.dump() for t in case.tasks]},
        "evaluation.json": {"keys": {k: v.dump() for k, v in case.private.keys.items()},
                            "laws": [w.dump() for w in case.private.laws],
                            "verification": {k: v.dump() for k, v in case.metadata.tasks.items()}},
        "provenance.json": {**meta, "source_text_digests": {e.id: text_digest(e.text) for e in case.events}},
        "case.json": case.dump(),
    }


def build_manifest(case: Case, files: dict[str, Any]) -> dict[str, Any]:
    assert case.metadata is not None
    meta = case.metadata
    levels = [s.verification for s in meta.tasks.values()]
    manifest: dict[str, Any] = {
        "schema": FROZEN_SCHEMA, "case_schema": CASE_SCHEMA, "case_id": case.case_id,
        "group_id": case.group_id, "split": case.split,
        "semantic_digest": digest(semantic_content(case)),
        "laws_digest": digest([w.dump() for w in case.private.laws]),
        "provenance_digest": digest_bytes(canonical_bytes(files["provenance.json"])),
        "construction_fingerprint": digest([meta.builder, meta.builder_version, meta.prefix_digest,
                                            meta.prompt_digests, meta.proposal_digest]),
        "validation_status": "provisional" if "span_verified" in levels else "valid",
        "files": {name: digest_bytes(canonical_bytes(body)) for name, body in files.items()},
        "counts": {"events": len(case.events), "memories": len(case.memories), "tasks": len(case.tasks),
                   "warnings": len(meta.warnings), "exclusions": len(meta.exclusions)},
    }
    problem = FrozenCase(case, manifest).coverage_problem()
    manifest["capabilities"] = ["behavioral_replay"] + ([] if problem else ["analytic_coverage"])
    manifest["manifest_digest"] = digest(manifest)
    return manifest


def freeze_case(case: Case, out: Path | None, *, source_format: str = "authored_json") -> FrozenCase:
    normal = normalize(case, source_format=source_format)
    files = build_files(normal)
    manifest = build_manifest(normal, files)
    if out is None:
        return FrozenCase(normal, manifest)
    if (out / "manifest.json").exists():
        old = read_json(out / "manifest.json", stage="freeze")
        if old != manifest:
            raise DreamLabError("DESTINATION_CONFLICT", "destination already holds a different frozen case",
                                stage="freeze", object_id=out.name, remedy="Choose a new output directory.")
        return load_frozen(out)
    for name, body in files.items():
        write_json(out / name, body)
    write_json(out / "manifest.json", manifest)
    return FrozenCase(normal, manifest, out)


def load_frozen(path: Path) -> FrozenCase:
    """Load a frozen directory, refusing drafts, missing files and any changed byte."""
    path = path.parent if path.name == "manifest.json" else path
    if not path.is_dir() or not (path / "manifest.json").exists():
        raise DreamLabError("SCHEMA_INVALID", "not a frozen case directory", stage="load", object_id=path.name,
                            remedy="Run `dreamlab freeze` first. Drafts and authored files are not executable.")
    manifest = read_json(path / "manifest.json", stage="load")
    if not isinstance(manifest, dict) or manifest.get("schema") != FROZEN_SCHEMA:
        raise DreamLabError("SCHEMA_INVALID", "unsupported frozen schema version", stage="load",
                            object_id=path.name)
    bad: list[str] = []
    body = {k: v for k, v in manifest.items() if k != "manifest_digest"}
    if digest(body) != manifest.get("manifest_digest"):
        bad.append("manifest.json")
    raw: dict[str, bytes] = {}
    for name in CASE_FILES:
        file = path / name
        if not file.exists() or digest_bytes(file.read_bytes()) != manifest.get("files", {}).get(name):
            bad.append(name)
        else:
            raw[name] = file.read_bytes()
    if bad:
        raise DreamLabError("HASH_MISMATCH", "frozen case files are missing or changed", stage="load",
                            object_id=path.name, details=bad, remedy="Freeze the edited case to a new directory.")
    case = parse_record(Case, strict_loads(raw["case.json"].decode("utf-8"), stage="load"), stage="load")
    files = build_files(case)
    if any(canonical_bytes(files[n]) != raw[n] for n in CASE_FILES) \
            or digest(semantic_content(case)) != manifest["semantic_digest"]:
        raise DreamLabError("HASH_MISMATCH", "frozen case files disagree with each other", stage="load",
                            object_id=path.name)
    return FrozenCase(case, manifest, path)


