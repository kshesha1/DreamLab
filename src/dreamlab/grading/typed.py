"""Strict parsing and exact typed grading. No repair, coercion or partial credit."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from ..schema.canonical import digest, strict_parse
from ..schema.records import Key, typed_ok

GRADER_VERSION = "typed/1"


@dataclass(frozen=True)
class Grade:
    status: str
    score: int
    correct: dict[str, bool] = field(default_factory=dict)
    nulls: dict[str, bool] = field(default_factory=dict)
    error: str | None = None


def grader_revision(key: Key) -> str:
    body = key.dump()
    return digest([GRADER_VERSION, body["answer"], body.get("tolerances", {})])


def _match(value: Any, gold: Any, kind: str, tolerance: Decimal) -> bool:
    if not typed_ok(value, kind):
        return False
    if kind != "number":
        return type(value) is type(gold) and bool(value == gold)
    try:
        return abs(Decimal(str(value)) - Decimal(str(gold))) <= tolerance
    except (ArithmeticError, ValueError):
        return False


def grade(text: str, fields: dict[str, str], key: Key) -> Grade:
    try:
        value = strict_parse(text, parse_float=Decimal)
    except (ValueError, InvalidOperation):
        return Grade("invalid", 0, error="not_strict_json")
    if not isinstance(value, dict):
        return Grade("invalid", 0, error="not_an_object")
    if set(value) != set(fields):
        return Grade("invalid", 0, error="missing_fields" if set(fields) - set(value) else "extra_fields")
    nulls = {f: value[f] is None for f in sorted(fields)}
    tolerances = {f: Decimal(t) for f, t in (key.tolerances or {}).items()}
    correct = {f: _match(value[f], key.answer[f], fields[f], tolerances.get(f, Decimal(0)))
               for f in sorted(fields)}
    if any(nulls.values()):
        return Grade("abstain", 0, correct, nulls)
    if all(correct.values()):
        return Grade("correct", 1, correct, nulls)
    wrong_type = any(not typed_ok(value[f], fields[f]) for f in fields)
    return Grade("wrong", 0, correct, nulls, "wrong_type" if wrong_type else "wrong_value")
