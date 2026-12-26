"""Strict trace readers that stop at the checkpoint and emit a fresh prefix object."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import DreamLabError
from ..schema.canonical import digest, digest_bytes, read_json, read_text, strict_loads
from ..schema.records import ID_PATTERN, Event, parse_record

ROLES = ("user", "assistant", "tool", "system")


@dataclass(frozen=True)
class PrefixView:
    """Everything construction may see. The suffix is never represented here, not even as a count."""

    session: str
    through: str
    events: tuple[Event, ...]
    source_format: str
    redactions: tuple[dict[str, Any], ...] = ()
    redacted_spans: Mapping[str, tuple[tuple[int, int], ...]] = field(default_factory=dict)

    @property
    def digest(self) -> str:
        return digest({"session": self.session, "events": [e.dump() for e in self.events]})

    def role_counts(self) -> dict[str, int]:
        return dict(sorted(Counter(e.role for e in self.events).items()))


def _fail(code: str, message: str, obj: str | None = None, remedy: str = "", details: Any = None) -> Any:
    raise DreamLabError(code, message, stage="ingest", object_id=obj, remedy=remedy, details=details)


def _text(record: Mapping[str, Any], role: str, where: str) -> str:
    value = record.get("text", record.get("content"))
    if role == "tool" and isinstance(value, Mapping):
        value = value.get("text")
    if not isinstance(value, str) or not value.strip():
        _fail("UNSUPPORTED_RECORD", "record needs nonempty string text", where,
              "Only string content is supported. Tool results may be an object with a string text member.")
    return str(value)


def _event(record: Any, index: int, assigned: bool, roles: Mapping[str, str]) -> dict[str, Any]:
    where = f"record-{index}"
    if not isinstance(record, dict):
        _fail("UNSUPPORTED_RECORD", "record is not a JSON object", where)
    role = roles.get(record.get("role", ""), record.get("role")) if isinstance(record.get("role"), str) else None
    if role not in ROLES:
        _fail("UNSUPPORTED_RECORD", "unrecognized role", where,
              "Use user, assistant, tool or system, or pass an explicit --role-map SOURCE=ROLE.")
    out: dict[str, Any] = {"id": f"e{index:02d}" if assigned else record.get("id"),
                           "seq": record.get("seq", index), "role": role, "text": _text(record, str(role), where)}
    if not isinstance(out["id"], str) or not re.fullmatch(ID_PATTERN[1:-1], out["id"]):
        _fail("SCHEMA_INVALID", "event ID is missing or invalid", where,
              "Give every record an ID, or none of them.")
    for name in ("time", "tool_name", "call_id"):
        if isinstance(record.get(name), str):
            out[name] = record[name]
    return out


def _jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Lazy line reader, so bytes after the checkpoint are never decoded."""
    if not path.is_file():
        _fail("SCHEMA_INVALID", "input file not found", path.name, "Check the path.")
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, 1):
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                _fail("UNSUPPORTED_RECORD", "record is not UTF-8 text", f"line-{number}")
            if line.strip():
                yield number, {"line": line}


def _session_of(line: str, number: int) -> str | None:
    record = strict_loads(line, stage="ingest", name=f"line-{number}")
    if not isinstance(record, dict) or not isinstance(record.get("session"), str):
        _fail("UNSUPPORTED_RECORD", "stream record needs a string session", f"line-{number}")
    return str(record["session"])


def _choose(found: Sequence[str], session: str | None) -> str:
    names = list(dict.fromkeys(found))
    if session is None:
        if len(names) != 1:
            _fail("SESSION_MISSING", "source has several sessions; choose one", None, "Pass --session.",
                  {"session_count": len(names)})
        return names[0]
    if session not in names:
        _fail("SESSION_MISSING", "requested session is not in the source", None, "Check --session.")
    return session


def _cut(records: Iterator[Any], through: str, roles: Mapping[str, str]) -> list[dict[str, Any]]:
    """Consume records only until the checkpoint. Nothing after it is parsed or validated."""
    out: list[dict[str, Any]] = []
    assigned: bool | None = None
    for index, record in enumerate(records, 1):
        if isinstance(record, dict):
            has_id = record.get("id") is not None
            assigned = not has_id if assigned is None else assigned
            if assigned == has_id:
                _fail("SCHEMA_INVALID", "event IDs are present on only some records", f"record-{index}",
                      "Give every record an ID, or none of them.")
        event = _event(record, index, bool(assigned), roles)
        if any(event["id"] == e["id"] for e in out):
            _fail("DUPLICATE_ID", "event ID repeats within the prefix", event["id"])
        if out and (not isinstance(event["seq"], int) or event["seq"] <= out[-1]["seq"]):
            _fail("SCHEMA_INVALID", "seq must strictly increase within the prefix", event["id"])
        out.append(event)
        if through != "last" and event["id"] == through:
            return out
    if through != "last" or not out:
        _fail("CHECKPOINT_MISSING", "checkpoint event is not in the selected session",
              through if re.fullmatch(ID_PATTERN[1:-1], through) else None,
              "Pass an event ID from this session, or `last` to treat the whole session as past.")
    return out


def read_prefix(path: Path, *, session: str | None, through: str,
                role_map: Mapping[str, str] | None = None) -> PrefixView:
    roles = dict(role_map or {})
    if set(roles.values()) - set(ROLES):
        _fail("SCHEMA_INVALID", "role map targets must be user, assistant, tool or system")
    suffix = path.suffix.lower()
    records: Iterator[Any]
    if suffix == ".jsonl":
        if session is None:
            session = _choose([str(_session_of(r["line"], n)) for n, r in _jsonl(path)], None)
        chosen = session

        def stream() -> Iterator[Any]:
            seen = False
            for number, row in _jsonl(path):
                if _session_of(row["line"], number) == chosen:
                    seen = True
                    yield strict_loads(row["line"], stage="ingest", name=f"line-{number}")
            if not seen:
                _fail("SESSION_MISSING", "requested session is not in the source", None, "Check --session.")
        records = stream()
    elif suffix == ".json":
        body = read_json(path, stage="ingest")
        if not isinstance(body, dict) or not isinstance(body.get("session"), str) \
                or not isinstance(body.get("messages"), list):
            _fail("UNSUPPORTED_RECORD", 'expected {"session": ..., "messages": [...]}', path.name)
        session = _choose([body["session"]], session)
        records = iter(body["messages"])
    elif suffix == ".txt":
        if session is None:
            _fail("SESSION_MISSING", "plain text needs an explicit session", None, "Pass --session.")

        def lines() -> Iterator[Any]:
            for number, line in enumerate(read_text(path, stage="ingest").split("\n"), 1):
                if line.strip():
                    role, colon, text = line.strip().partition(":")
                    if not colon:
                        _fail("UNSUPPORTED_RECORD", "expected `role: text`", f"line-{number}")
                    yield {"role": role.strip(), "text": text.strip()}
        records = lines()
    else:
        _fail("UNSUPPORTED_RECORD", "unsupported source type", path.name, "Use .jsonl, .json or .txt.")
    assert session is not None
    events = tuple(parse_record(Event, e, stage="ingest") for e in _cut(records, through, roles))
    return PrefixView(session, events[-1].id, events, suffix[1:])


def source_file_digest(path: Path) -> str:
    return digest_bytes(path.read_bytes())


@dataclass(frozen=True)
class RedactionRule:
    id: str
    pattern: re.Pattern[str]
    replacement: str = "[REDACTED]"


def load_redaction(path: Path) -> tuple[RedactionRule, ...]:
    body = read_json(path, stage="redact")
    try:
        if body["schema"] != "dreamlab.redaction/1":
            raise ValueError
        rules = tuple(RedactionRule(str(r["id"]), re.compile(r["pattern"]), str(r.get("replacement", "[REDACTED]")))
                      for r in body["rules"])
    except (KeyError, TypeError, ValueError, re.error):
        raise DreamLabError("SCHEMA_INVALID", "invalid redaction configuration", stage="redact",
                            object_id=path.name) from None
    return rules


def redact(prefix: PrefixView, rules: Sequence[RedactionRule]) -> PrefixView:
    """Apply rules before extraction. The log records resulting locations and rule IDs, never originals."""
    if not rules:
        return prefix
    events: list[Event] = []
    log: list[dict[str, Any]] = []
    spans: dict[str, tuple[tuple[int, int], ...]] = {}
    for e in prefix.events:
        hits: list[tuple[int, int, RedactionRule]] = []
        for rule in rules:
            for m in rule.pattern.finditer(e.text):
                if m.end() > m.start() and all(m.end() <= a or m.start() >= b for a, b, _ in hits):
                    hits.append((m.start(), m.end(), rule))
        out, cursor, marks = "", 0, []
        for a, b, rule in sorted(hits, key=lambda h: h[0]):
            out += e.text[cursor:a]
            marks.append((len(out), len(out) + len(rule.replacement)))
            log.append({"event": e.id, "rule": rule.id, "start": len(out),
                        "end": len(out) + len(rule.replacement)})
            out += rule.replacement
            cursor = b
        out += e.text[cursor:]
        spans[e.id] = tuple(marks)
        events.append(e.model_copy(update={"text": out}))
    return PrefixView(prefix.session, prefix.through, tuple(events), prefix.source_format, tuple(log), spans)


__all__ = ["PrefixView", "RedactionRule", "load_redaction", "read_prefix", "redact",
           "source_file_digest"]
