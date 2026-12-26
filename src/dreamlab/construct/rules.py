"""Offline deterministic builder `rules/v1`."""

from __future__ import annotations

import re
from collections import Counter
from itertools import combinations, product
from typing import Any

from ..errors import DreamLabError
from ..ingest.trace import PrefixView
from ..schema.canonical import text_digest
from ..schema.records import Budget
from .draft import BuildOptions, Draft, assemble
from .grammar import Assignment, parse_assignment
from .verify import PoolMemory, verify_rule_task

BUILDER = "rules/v1"


def cap(kind: str, count: int, limit: int) -> None:
    if count > limit:
        raise DreamLabError("CONSTRUCTION_LIMIT", f"{count} {kind} exceed the limit of {limit}",
                            stage="construct", details={"kind": kind, "count": count, "limit": limit},
                            remedy="Declare a --subjects filter, a narrower checkpoint, or a higher limit.")


def extract(prefix: PrefixView, options: BuildOptions) -> tuple[list[tuple[PoolMemory, Assignment]],
                                                                dict[str, Any], tuple[str, ...]]:
    trusted = ("user", "tool") + (("assistant",) if options.trust_assistant else ())
    skipped: Counter[str] = Counter()
    found: list[tuple[Assignment, str, int, int, str, str]] = []
    matched_events: set[str] = set()
    for e in prefix.events:
        for m in re.finditer(r"[^\r\n]+", e.text):
            line = m.group()
            text = line.strip()
            if not text:
                continue
            if e.role not in trusted:
                skipped[f"role_{e.role}"] += 1
                continue
            start = m.start() + line.index(text)
            parsed = parse_assignment(text)
            if parsed is None:
                marks = prefix.redacted_spans.get(e.id, ())
                hit = any(start < b and a < start + len(text) for a, b in marks)
                skipped["redacted" if hit else "unmatched_grammar"] += 1
            elif options.subjects and parsed.subject not in options.subjects:
                skipped["subject_filter"] += 1
            else:
                matched_events.add(e.id)
                found.append((parsed, e.id, start, start + len(text), e.role, text))

    values: dict[tuple[str, str], set[str]] = {}
    for parsed, *_ in found:
        values.setdefault(parsed[:2], set()).add(parsed.value)
    conflicts = [{"subject_digest": text_digest(k[0])[:12], "field": k[1],
                  "spans": [{"event": ev, "start": s, "end": t} for p, ev, s, t, _, _ in found if p[:2] == k]}
                 for k, v in values.items() if len(v) > 1]
    pool: list[tuple[PoolMemory, Assignment]] = []
    groups: dict[tuple[str, str], list[int]] = {}
    for parsed, ev, s, t, role, text in found:
        k = parsed[:2]
        if len(values[k]) > 1:
            continue
        cite = {"event": ev, "start": s, "end": t}
        if k in groups and options.duplicates == "collapse":
            old, assignment = pool[groups[k][0]]
            pool[groups[k][0]] = (PoolMemory(old.id, old.text, old.event, old.start, old.end, old.role,
                                             (*old.sources, cite)), assignment)
        else:
            groups.setdefault(k, []).append(len(pool))
            pool.append((PoolMemory(f"m{len(pool) + 1:02d}", text, ev, s, t, role, (cite,)), parsed))
    cap("candidates", len(pool), options.max_candidates)
    citations = Counter(p[:2] for p, *_ in found)
    kept = {c["event"] for m, _ in pool for c in m.sources}
    diagnostics = {
        "spans": {"matched": len(found), "unmatched": sum(skipped.values()),
                  "skipped_by_reason": dict(sorted(skipped.items()))},
        "source_coverage": {"events_in_prefix": len(prefix.events), "events_with_candidates": len(kept),
                            "events_only_quarantined": len(matched_events - kept),
                            "note": "Only lines in the rules/v1 grammar are found. Other facts may be missed."},
        "conflicts": conflicts,
        "duplicate_groups": sum(1 for k, n in citations.items() if n > 1 and len(values[k]) == 1),
    }
    return pool, diagnostics, trusted


def build(prefix: PrefixView, budget: Budget, options: BuildOptions) -> Draft:
    entries, diagnostics, trusted = extract(prefix, options)
    pool = {m.id: m for m, _ in entries}
    by_subject: dict[str, dict[str, list[str]]] = {}
    for memory, a in entries:
        by_subject.setdefault(a.subject, {}).setdefault(a.field, []).append(memory.id)
    plans = [(subject, f, g) for subject, fields in by_subject.items() for f, g in combinations(fields, 2)]
    cap("tasks", len(plans), options.max_tasks)
    proposals: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    for number, (subject, f, g) in enumerate(plans, 1):
        tid = f"q{number:02d}"
        request = f"For {subject}, return {f} and {g}."
        supports = [list(row) for row in product(by_subject[subject][f], by_subject[subject][g])]
        verdict = verify_rule_task(request, subject, (f, g), supports, pool, prefix, trusted)
        proposals.append({"id": tid, "request": request, "request_digest": text_digest(request),
                          "supports": supports, "decision": "accept" if verdict.accepted else "reject",
                          "codes": list(verdict.codes)})
        if verdict.accepted:
            accepted.append({
                "task": {"id": tid, "request": request, "fields": {f: "str", g: "str"}, "data": {}},
                "key": {"answer": verdict.answer, "supports": supports,
                        "derivation": {"rule": BUILDER, "fields": {
                            n: {"memories": by_subject[subject][n], "op": "copy"} for n in (f, g)}}},
                "origin": "generated_rule", "verification": "rule_verified"})
    return assemble(prefix, list(pool.values()), accepted, proposals, budget, options, builder=BUILDER,
                    method="grammar_line", diagnostics=diagnostics)
