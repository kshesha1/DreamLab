"""Editable drafts, review rules and the shared assembly used by both builders."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import DreamLabError
from ..freeze import task_content_digest
from ..ingest.trace import PrefixView
from ..schema.canonical import diff_paths, digest, frac, read_json, write_json
from ..schema.records import CASE_SCHEMA, DRAFT_SCHEMA, Budget, Case, Key, Task, parse_record
from ..version import __version__
from .verify import PoolMemory


@dataclass(frozen=True)
class BuildOptions:
    case_id: str | None = None
    group_id: str | None = None
    split: str = "exploratory"
    max_candidates: int = 32
    max_tasks: int = 64
    single_task: bool = False
    duplicates: str = "collapse"
    trust_assistant: bool = False
    subjects: tuple[str, ...] = ()
    domain: str | None = None
    accept_provisional: bool = False


@dataclass(frozen=True)
class Draft:
    data: dict[str, Any]
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return str(self.data["status"])

    @property
    def reasons(self) -> list[str]:
        return list(self.data["reasons"])

    @property
    def provisional(self) -> bool:
        return any(t["verification"] == "span_verified" for t in self.data["case"]["metadata"]["tasks"].values())

    def write(self, out: Path) -> None:
        write_json(out / "draft.json", self.data, pretty=True)
        write_json(out / "diagnostics.json", self.diagnostics, pretty=True)


def slug(text: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-.")
    base = base if base[:1].isalpha() else f"s-{base}".rstrip("-")
    return base[:64]


def uniform(ids: Sequence[str]) -> dict[str, Any]:
    weight = frac(1) if len(ids) == 1 else f"1/{len(ids)}"
    return {"id": "uniform", "origin": "assumed", "weights": {i: weight for i in ids},
            "rationale": "Equal mass over verified tasks. This is an assumption, not an observed frequency."}


def assemble(prefix: PrefixView, pool: Sequence[PoolMemory], accepted: Sequence[dict[str, Any]],
             proposals: Sequence[dict[str, Any]], budget: Budget, options: BuildOptions, *, builder: str,
             method: str, diagnostics: dict[str, Any], extra_meta: dict[str, Any] | None = None) -> Draft:
    reasons: list[str] = []
    if not pool:
        reasons.append("NEEDS_REVIEW")
    if len(accepted) < 2 and not (options.single_task and accepted):
        reasons.append("INSUFFICIENT_FUTURES")
    texts = {m.id: m.text for m in pool}
    statuses: dict[str, Any] = {}
    for a in accepted:
        task = parse_record(Task, a["task"], stage="construct")
        key = parse_record(Key, a["key"], stage="construct")
        statuses[task.id] = {"origin": a["origin"], "verification": a["verification"], "edited": False,
                             "content_digest": task_content_digest(task, key, texts)}
    case_id = options.case_id or slug(prefix.session)
    case: dict[str, Any] = {
        "schema": CASE_SCHEMA, "case_id": case_id, "group_id": options.group_id or case_id,
        "split": options.split, "session": prefix.session, "through": prefix.through,
        "events": [e.dump() for e in prefix.events],
        "memories": [{"id": m.id, "event": m.event, "start": m.start, "end": m.end, "cost": 1} for m in pool],
        "budget": budget.dump(),
        "tasks": [a["task"] for a in accepted],
        "private": {"keys": {a["task"]["id"]: a["key"] for a in accepted},
                    "laws": [uniform([a["task"]["id"] for a in accepted])] if accepted else []},
        "policies": {"duplicates": options.duplicates, "overlaps_reviewed": False},
        "metadata": {
            "tool": "dreamlab", "tool_version": __version__, "source_format": prefix.source_format,
            "builder": builder.split("/")[0], "builder_version": builder, "prefix_digest": prefix.digest,
            "extraction_method": method, "tasks": statuses, "single_task": options.single_task,
            "sources": {m.id: list(m.sources) for m in pool}, "redactions": list(prefix.redactions),
            "assumptions": ["Uniform workload weights are assumed, not observed.",
                            f"Budget {budget.unit}/{budget.mode}/{budget.limit} was supplied by the operator."],
            "exclusions": [{"request_digest": p["request_digest"], "codes": p["codes"]}
                           for p in proposals if p["codes"]],
            **(extra_meta or {}),
        },
    }
    proposal_digest = digest([case["memories"], list(proposals)])
    case["metadata"]["proposal_digest"] = proposal_digest
    data: dict[str, Any] = {
            "schema": DRAFT_SCHEMA, "status": "needs_review" if reasons else "eligible", "reasons": reasons,
            "builder": builder, "case": case, "original_case": copy.deepcopy(case),
            "original_digest": digest(case), "proposals": list(proposals),
            "review": {"reviewer": None, "tasks": {}}}
    diagnostics = {"schema": "dreamlab.diagnostics/1", "status": data["status"], "reasons": reasons,
                   "builder": builder, "event_counts": prefix.role_counts(), **diagnostics,
                   "tasks": {"proposed": len(proposals), "accepted": len(accepted),
                             "rejected_by_code": dict(sorted(Counter(
                                 c for p in proposals for c in p["codes"]).items()))},
                   "answered_fields": sorted({f for a in accepted for f in a["task"]["fields"]}),
                   "verification_levels": dict(Counter(a["verification"] for a in accepted)),
                   "weighting": "uniform over verified tasks (assumed)",
                   "quality": quality(pool, accepted)}
    return Draft(data, diagnostics)


def quality(pool: Sequence[PoolMemory], accepted: Sequence[dict[str, Any]]) -> dict[str, Any]:
    used = [m for a in accepted for row in a["key"]["supports"] or [] for m in row]
    sizes = Counter(len(row) for a in accepted for row in a["key"]["supports"] or [])
    first_two = {m.id for m in pool[:2]}
    return {"singleton_tasks": sizes.get(1, 0), "multi_fact_tasks": sum(v for k, v in sizes.items() if k > 1),
            "support_sizes": {str(k): v for k, v in sorted(sizes.items())},
            "span_reuse": dict(sorted(Counter(used).items())),
            "untouched_candidates": [m.id for m in pool if m.id not in used],
            "untouched_fraction": frac(0) if not pool else f"{sum(m.id not in used for m in pool)}/{len(pool)}",
            "only_first_two_memories": bool(len(pool) > 2 and used and set(used) <= first_two)}


def load_draft(path: Path) -> Draft:
    return Draft(read_json(path, stage="review"))


def _need_review(message: str, obj: str | None = None, details: Any = None) -> DreamLabError:
    return DreamLabError("NEEDS_REVIEW", message, stage="freeze", object_id=obj, details=details,
                         remedy='Edit draft.json and record review.tasks.<id> = {"decision":"accept"}.')


def case_from_draft(draft: Draft, *, accept_provisional: bool = False) -> Case:
    """Turn an automatic or reviewed draft into case input, never upgrading a label implicitly."""
    data = draft.data
    if not isinstance(data, dict) or data.get("schema") != DRAFT_SCHEMA or not isinstance(data.get("case"), dict) \
            or not isinstance(data.get("original_case"), dict):
        raise DreamLabError("SCHEMA_INVALID", "not a supported draft", stage="freeze")
    original: dict[str, Any] = data["original_case"]
    if digest(original) != data.get("original_digest"):
        raise DreamLabError("HASH_MISMATCH", "the preserved original proposal was altered", stage="freeze",
                            remedy="Edit only `case` and `review`.")
    case = copy.deepcopy(data["case"])
    review = data.get("review") or {}
    decisions: Mapping[str, Any] = review.get("tasks") or {}
    if case.get("metadata") != original["metadata"]:
        raise DreamLabError("HASH_MISMATCH", "draft provenance metadata was altered", stage="freeze",
                            remedy="Record decisions under `review`, not in metadata.")
    meta = case["metadata"]
    edits = diff_paths(original, case)

    removed = [t for t, d in decisions.items() if d.get("decision") == "reject"]
    if removed:
        case["tasks"] = [t for t in case["tasks"] if t["id"] not in removed]
        for tid in removed:
            case["private"]["keys"].pop(tid, None)
            meta["tasks"].pop(tid, None)
        if case["private"]["laws"] == original["private"]["laws"] and case["tasks"]:
            case["private"]["laws"] = [uniform([t["id"] for t in case["tasks"]])]
    if not case["memories"] or not case["tasks"]:
        raise DreamLabError("INSUFFICIENT_FUTURES", "draft has no executable tasks", stage="freeze",
                            details=data.get("reasons"), remedy="Add reviewed tasks or author a case.")
    if len(case["tasks"]) < 2 and not meta["single_task"]:
        raise DreamLabError("INSUFFICIENT_FUTURES", "fewer than two verified futures", stage="freeze",
                            remedy="Add reviewed tasks, or rebuild with --single-task for diagnostics only.")

    base_mem = {m["id"]: m for m in original["memories"]}
    changed_mem = {m["id"] for m in case["memories"] if base_mem.get(m["id"]) != m}
    texts_changed = case["events"] != original["events"]
    base_tasks = {t["id"]: t for t in original["tasks"]}
    reviews: list[dict[str, Any]] = list(meta.get("reviews", []))
    for t in case["tasks"]:
        tid = t["id"]
        key = case["private"]["keys"].get(tid, {})
        used = {m for row in key.get("supports") or [] for m in row}
        edited = (t != base_tasks.get(tid) or key != original["private"]["keys"].get(tid)
                  or texts_changed or bool(used & changed_mem))
        choice = decisions.get(tid)
        old = meta["tasks"].get(tid)
        if choice is None:
            if edited:
                raise _need_review("an edited or added task has no review decision", tid)
            if old and old["verification"] == "span_verified" and not accept_provisional:
                raise DreamLabError("NEEDS_REVIEW", "generated tasks are only provisionally verified",
                                    stage="freeze", object_id=tid,
                                    remedy="Review the draft, or pass --accept-provisional to keep the label.")
            continue
        if choice.get("decision") != "accept":
            raise _need_review("review decision must be accept or reject", tid)
        if choice.get("support") == "unknown":
            key["supports"] = None
        meta["tasks"][tid] = {"origin": old["origin"] if old else "authored", "verification": "reviewed",
                              "edited": edited}
        reviews.append({"task": tid, "action": "accepted", "reviewer": review.get("reviewer"),
                        "edited_paths": [p for p in edits], "support": choice.get("support", "certified")})
    if edits and not any(r.get("action") == "accepted" for r in reviews):
        reviews.append({"action": "edited", "edited_paths": edits})
    meta["reviews"] = reviews
    meta["post_generation_edit"] = bool({m["id"] for m in case["memories"]} - set(base_mem))
    meta["provisional_accepted"] = any(t["verification"] == "span_verified" for t in meta["tasks"].values())
    meta["sources"] = {k: v for k, v in meta["sources"].items() if k in {m["id"] for m in case["memories"]}
                       and k not in changed_mem}
    return parse_record(Case, case, stage="freeze")
