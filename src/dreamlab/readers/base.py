"""Reader views, rendering and the explicit adapter registry."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..errors import DreamLabError
from ..recovery.lexical import Retriever
from ..schema.canonical import canonical_bytes, digest_bytes
from ..schema.records import Task

RENDERER_VERSION = "render/1"
PLACEHOLDER = "[no statement in this slot]"


@dataclass(frozen=True)
class ReaderView:
    """The complete information available to a behavioral reader for one trial."""

    request: str
    instructions: str
    data: dict[str, Any]
    fields: dict[str, str]
    evidence: tuple[str, ...]

    def payload(self) -> dict[str, Any]:
        return {"request": self.request, "instructions": self.instructions, "data": copy.deepcopy(self.data),
                "fields": dict(self.fields), "evidence": list(self.evidence)}

    @property
    def digest(self) -> str:
        return digest_bytes(canonical_bytes(self.payload()))


@dataclass(frozen=True)
class ReaderResult:
    text: str
    model_revision: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    request_id: str | None = None
    seed_honored: bool | None = None


class Reader(Protocol):
    def answer(self, view: ReaderView, *, seed: int) -> ReaderResult: ...


@dataclass(frozen=True)
class AdapterSpec:
    id: str
    revision: str
    deterministic: bool
    external: bool = False
    prompt_version: str | None = None
    capabilities: tuple[str, ...] = ("typed_json",)


@dataclass(frozen=True)
class ReaderEntry:
    spec: AdapterSpec
    # A factory, not an instance: every trial gets a fresh reader so no session can persist.
    factory: Callable[[], Reader]


@dataclass
class Registry:
    """Trusted, in-process adapters. Designs refer to IDs only; nothing is imported from JSON."""

    readers: dict[str, ReaderEntry] = field(default_factory=dict)
    retrievers: dict[str, tuple[AdapterSpec, Retriever]] = field(default_factory=dict)
    providers: dict[str, Any] = field(default_factory=dict)

    def add_reader(self, spec: AdapterSpec, factory: Callable[[], Reader]) -> Registry:
        if spec.id in ("coverage", "model") or spec.id in self.readers:
            raise DreamLabError("DUPLICATE_ID", "reader ID is reserved or already registered", object_id=spec.id)
        self.readers[spec.id] = ReaderEntry(spec, factory)
        return self

    def add_retriever(self, spec: AdapterSpec, retriever: Retriever) -> Registry:
        reserved = ("none", "ideal_one", "ideal_all", "lexical_only", "lexical_replace_one", "lexical_fusion")
        if spec.id in reserved or spec.id in self.retrievers:
            raise DreamLabError("DUPLICATE_ID", "retriever ID is reserved or already registered", object_id=spec.id)
        self.retrievers[spec.id] = (spec, retriever)
        return self

    def add_provider(self, name: str, provider: Any) -> Registry:
        self.providers[name] = provider
        return self


def default_registry() -> Registry:
    from ..studies.ledger import LedgerReader
    from .assignment import AssignmentReader

    registry = Registry()
    registry.add_reader(AdapterSpec("assignment", "assignment/1", True), AssignmentReader)
    registry.add_reader(AdapterSpec("ledger", "ledger/1", True), LedgerReader)
    return registry


def order_ids(ids: Sequence[str], display: Sequence[str]) -> list[str]:
    """Restrict one full-pool display order to the evidence that is present."""
    present = set(ids)
    return [i for i in display if i in present]


def render(task: Task, final: Sequence[str], texts: Mapping[str, str], display: Sequence[str],
           renderer: str, slots: int) -> ReaderView:
    evidence = [texts[i] for i in order_ids(final, display)]
    if renderer == "padded":
        evidence += [PLACEHOLDER] * (slots - len(evidence))
    return ReaderView(task.request, task.instructions or "", copy.deepcopy(task.data), dict(task.fields),
                      tuple(evidence))
