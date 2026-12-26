"""Verification of proposed tasks. Shares no code with the proposers it checks."""

from __future__ import annotations

import re
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..errors import DreamLabError
from ..ingest.trace import PrefixView
from ..schema.canonical import canonical_text
from ..schema.records import Proposal, parse_record

_WORD = string.ascii_letters + string.digits + "_-"
_VALUE = _WORD + ".@/"


@dataclass(frozen=True)
class PoolMemory:
    id: str
    text: str
    event: str
    start: int
    end: int
    role: str
    sources: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class Verdict:
    codes: tuple[str, ...]
    answer: dict[str, Any] = field(default_factory=dict)
    supports: tuple[tuple[str, ...], ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def accepted(self) -> bool:
        return not self.codes


def split_statement(line: str) -> tuple[str, str, str] | None:
    """Independent character-level parser for `The S f is V.` used to re-derive rule-built keys."""
    if not line.startswith("The ") or not line.endswith("."):
        return None
    parts = line[4:-1].split(" ")
    if len(parts) != 4 or parts[2] != "is":
        return None
    subject, name, _, value = parts
    ok = (subject[:1] in set(string.ascii_letters) and subject and all(c in _WORD for c in subject)
          and name[:1] in set(string.ascii_lowercase) and name
          and all(c in string.ascii_lowercase + string.digits + "_" for c in name)
          and value and value[0] in string.ascii_letters + string.digits and all(c in _VALUE for c in value))
    return (subject, name, value) if ok else None


def standalone(value: str, text: str) -> bool:
    """Whether a complete value occurs in text without being part of a longer identifier."""
    return re.search(rf"(?<![A-Za-z0-9_@/-]){re.escape(value)}(?![A-Za-z0-9_@/-])", text) is not None


def _resolve(texts: Sequence[str], subject: str, name: str) -> str | None:
    found = {p[2] for p in map(split_statement, texts) if p and p[:2] == (subject, name)}
    return found.pop() if len(found) == 1 else None


def redacted(memory: PoolMemory, start: int, end: int, prefix: PrefixView) -> bool:
    a, b = memory.start + start, memory.start + end
    return any(a < y and x < b for x, y in prefix.redacted_spans.get(memory.event, ()))


def verify_rule_task(request: str, subject: str, fields: Sequence[str], supports: Sequence[Sequence[str]],
                     pool: Mapping[str, PoolMemory], prefix: PrefixView,
                     trusted: Sequence[str]) -> Verdict:
    codes: list[str] = []
    answer: dict[str, Any] = {}
    everything = [line.strip() for e in prefix.events if e.role in trusted
                  for line in re.split(r"[\r\n]+", e.text)]
    if request != f"For {subject}, return {fields[0]} and {fields[1]}." or fields[0] == fields[1]:
        codes.append("TEMPLATE_MISMATCH")
    for name in fields:
        value = _resolve(everything, subject, name)
        if value is None:
            codes.append("CONFLICT")
            continue
        answer[name] = value
        if standalone(value, request):
            codes.append("OUTPUT_LEAK")
    if codes:
        return Verdict(tuple(dict.fromkeys(codes)))
    for row in supports:
        texts = [pool[m].text for m in row]
        for i, mid in enumerate(row):
            parsed = split_statement(texts[i])
            if parsed is None or parsed[0] != subject or parsed[1] not in fields:
                codes.append("CROSS_SUBJECT")
                continue
            _, name, value = parsed
            at = pool[mid].text.rindex(value)
            if redacted(pool[mid], at, at + len(value), prefix):
                codes.append("REDACTED")
            swapped = [t if j != i else f"The {subject} {name} is {value}x." for j, t in enumerate(texts)]
            if _resolve(texts, subject, name) != answer[name] or _resolve(swapped, subject, name) == answer[name]:
                codes.append("VALUE_INSENSITIVE")
            if _resolve(texts[:i] + texts[i + 1:], subject, name) is not None:
                codes.append("SUPPORT_NOT_MINIMAL")
        if any(_resolve(texts, subject, name) is None for name in fields):
            codes.append("UNSUPPORTED")
    return Verdict(tuple(dict.fromkeys(codes)), answer, tuple(tuple(r) for r in supports))


def find_occurrence(text: str, literal: str, occurrence: int) -> int | None:
    """Non-overlapping, left-to-right, zero-based occurrence lookup."""
    if not literal:
        return None
    at = -1
    cursor = 0
    for _ in range(occurrence + 1):
        at = text.find(literal, cursor)
        if at < 0:
            return None
        cursor = at + len(literal)
    return at


def _conflicted(memory: PoolMemory, prefix: PrefixView) -> bool:
    mine = split_statement(memory.text.strip())
    if mine is None:
        return False
    for e in prefix.events:
        for line in re.split(r"[\r\n]+", e.text):
            other = split_statement(line.strip())
            if other and other[:2] == mine[:2] and other[2] != mine[2]:
                return True
    return False


def verify_proposal(raw: Any, pool: Mapping[str, PoolMemory], prefix: PrefixView) -> tuple[Proposal | None, Verdict]:
    """Mechanically resolve one free-form proposal. Question meaning stays unverified by design."""
    try:
        p = parse_record(Proposal, raw, stage="verify")
    except DreamLabError as exc:
        paths = [i["path"] for i in exc.details or []]
        return None, Verdict(("SCHEMA_INVALID",), notes=tuple(paths))
    codes: list[str] = []
    notes: list[str] = []
    answer: dict[str, Any] = {}
    if p.uncertain:
        codes.append("UNCERTAIN")
    if set(p.bindings) != set(p.fields):
        codes.append("BINDING_MISMATCH")
    for name, b in p.bindings.items():
        kind = p.fields.get(name)
        memory = pool.get(b.memory)
        if memory is None:
            codes.append("UNKNOWN_MEMORY")
            continue
        at = find_occurrence(memory.text, b.literal, b.occurrence)
        if at is None:
            codes.append("UNSUPPORTED")
            continue
        if redacted(memory, at, at + len(b.literal), prefix):
            codes.append("REDACTED")
        if _conflicted(memory, prefix):
            codes.append("CONFLICT")
        if b.op == "copy" and kind == "str":
            answer[name] = b.literal
        elif b.op == "parse_integer" and kind == "int" and re.fullmatch(r"[+-]?[0-9]{1,300}", b.literal):
            before = memory.text[at - 1] if at else " "
            after = memory.text[at + len(b.literal):][:1]
            if before.isalnum() or after.isalnum() or (after == "." and
                                                       memory.text[at + len(b.literal) + 1:][:1].isdigit()):
                codes.append("PARTIAL_INTEGER")
            answer[name] = int(b.literal)
        else:
            codes.append("TYPE_MISMATCH")
        if standalone(b.literal, p.request):
            codes.append("OUTPUT_LEAK")
    names = [*pool, *(e.id for e in prefix.events)]
    if any(standalone(i, p.request) for i in names):
        codes.append("SOURCE_ID_LEAK")
    needed = tuple(sorted({b.memory for b in p.bindings.values()}))
    proposed = {tuple(sorted(set(s))) for s in p.supports}
    if needed not in proposed:
        codes.append("SUPPORT_MISMATCH")
    elif len(proposed) > 1:
        notes.append("alternative support sets were dropped because no independent derivation exists")
    return p, Verdict(tuple(dict.fromkeys(codes)), answer, (needed,), tuple(notes))


def normalized_request(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def binding_signature(p: Proposal) -> str:
    """Same source literals under any field names or wording count as one task."""
    return canonical_text(sorted([b.memory, b.literal, b.occurrence, b.op] for b in p.bindings.values()))
