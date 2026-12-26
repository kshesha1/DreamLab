"""Deterministic reader for `The S f is V.` evidence. It sees only its ReaderView."""

from __future__ import annotations

from ..construct.grammar import REQUEST, parse_assignment
from ..schema.canonical import canonical_text
from .base import ReaderResult, ReaderView


class AssignmentReader:
    def answer(self, view: ReaderView, *, seed: int) -> ReaderResult:
        subject = REQUEST.match(view.request)
        found: dict[str, set[str]] = {}
        for text in view.evidence:
            for line in text.splitlines():
                parsed = parse_assignment(line.strip())
                if parsed and subject and parsed.subject == subject["subject"]:
                    found.setdefault(parsed.field, set()).add(parsed.value)
        answer = {f: next(iter(found[f])) if len(found.get(f, ())) == 1 else None for f in view.fields}
        return ReaderResult(canonical_text(answer))
