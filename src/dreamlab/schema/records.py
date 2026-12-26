"""Versioned, strict, immutable input records."""

from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..errors import DreamLabError
from .canonical import canonical_text, frac, parse_fraction

CASE_SCHEMA = "dreamlab.case/1"
DRAFT_SCHEMA = "dreamlab.draft/1"
DESIGN_SCHEMA = "dreamlab.design/1"
PROVIDER_SCHEMA = "dreamlab.provider/1"
ID_PATTERN = r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$"

Id = Annotated[str, Field(pattern=ID_PATTERN)]
FieldName = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")]
FieldType = Literal["str", "int", "number", "bool"]
Role = Literal["user", "assistant", "tool", "system"]
Origin = Literal["authored", "generated_rule", "generated_model", "observed"]
Level = Literal["author_supplied", "rule_verified", "span_verified", "reviewed"]
RESERVED_DATA_KEYS = frozenset({"private", "supports", "answer_key", "expected_answer", "gold", "laws"})


class Record(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", populate_by_name=True)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


R = TypeVar("R", bound=Record)


def _path(loc: tuple[int | str, ...]) -> str:
    return "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in loc)


def parse_record(model: type[R], obj: Any, *, stage: str) -> R:
    """Validate through JSON so strict mode applies uniformly to files and Python dictionaries."""
    try:
        return model.model_validate_json(canonical_text(obj))
    except ValidationError as exc:
        issues = [{"path": _path(e["loc"]), "constraint": e["msg"]} for e in exc.errors(include_input=False)]
        code = "INVALID_LAW" if all(".laws" in i["path"] or ".weights" in i["path"] for i in issues) \
            else "SCHEMA_INVALID"
        raise DreamLabError(code, f"{issues[0]['path']}: {issues[0]['constraint']}", stage=stage,
                            details=issues, remedy="Correct the listed JSON paths.") from None
    except (TypeError, ValueError, UnicodeError):
        raise DreamLabError("SCHEMA_INVALID", "input is not representable as strict JSON", stage=stage) from None


class Event(Record):
    id: Id
    seq: Annotated[int, Field(ge=0)]
    role: Role
    text: Annotated[str, Field(min_length=1)]
    time: str | None = None
    tool_name: str | None = None
    call_id: str | None = None


class Citation(Record):
    event: Id
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]


class Memory(Record):
    id: Id
    event: Id
    start: Annotated[int, Field(ge=0)] | None = None
    end: Annotated[int, Field(ge=0)] | None = None
    cost: Annotated[int, Field(gt=0)]

    @model_validator(mode="after")
    def _span_pair(self) -> Memory:
        if (self.start is None) != (self.end is None):
            raise ValueError("start and end must be supplied together")
        return self


class Task(Record):
    id: Id
    request: Annotated[str, Field(min_length=1)]
    fields: Annotated[dict[FieldName, FieldType], Field(min_length=1)]
    data: dict[str, Any]
    instructions: str | None = None

    @field_validator("request")
    @classmethod
    def _nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("request is blank")
        return value

    @field_validator("data")
    @classmethod
    def _public(cls, value: dict[str, Any]) -> dict[str, Any]:
        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if RESERVED_DATA_KEYS & set(node):
                    raise ValueError("public data contains a reserved private field name")
                for child in node.values():
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)
        walk(value)
        return value


def typed_ok(value: Any, kind: str) -> bool:
    if kind == "str":
        return isinstance(value, str)
    if kind == "bool":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "int":
        return isinstance(value, int)
    if isinstance(value, Decimal):
        return value.is_finite()
    return isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))


class Key(Record):
    answer: dict[FieldName, Any]
    supports: tuple[tuple[Id, ...], ...] | None
    # Extension to the published V1 field list: absolute tolerance per `number` field, default zero.
    tolerances: dict[FieldName, str] | None = None
    derivation: dict[str, Any] | None = None

    @field_validator("supports")
    @classmethod
    def _supports(cls, value: tuple[tuple[str, ...], ...] | None) -> tuple[tuple[str, ...], ...] | None:
        if value is not None:
            if not value:
                raise ValueError("an empty support list is invalid; use [[]] or null")
            for row in value:
                if len(set(row)) != len(row):
                    raise ValueError("repeated member within a support set")
        return value

    @field_validator("tolerances")
    @classmethod
    def _tolerances(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        for text in (value or {}).values():
            decimal_string(text)
        return value

    def dump(self) -> dict[str, Any]:
        out = super().dump()
        out["supports"] = None if self.supports is None else [list(s) for s in self.supports]
        return out


def decimal_string(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        raise ValueError("expected a decimal string") from None
    if not parsed.is_finite() or parsed < 0:
        raise ValueError("expected a finite nonnegative decimal string")
    return parsed


class Law(Record):
    id: Id
    origin: Literal["assumed", "authored", "empirical", "model_proposed"]
    weights: dict[Id, str]
    rationale: str | None = None
    source: str | None = None
    window: str | None = None
    mapping: str | None = None
    counts: dict[Id, Annotated[int, Field(ge=0)]] | None = None
    denominator: Annotated[int, Field(gt=0)] | None = None

    @field_validator("weights")
    @classmethod
    def _weights(cls, value: dict[str, str]) -> dict[str, str]:
        parsed = {k: parse_fraction(v) for k, v in value.items()}
        if sum(parsed.values(), Fraction(0)) != 1:
            raise ValueError("weights must sum exactly to one")
        return {k: frac(v) for k, v in parsed.items()}

    @model_validator(mode="after")
    def _empirical(self) -> Law:
        if self.origin == "empirical":
            if None in (self.source, self.window, self.mapping, self.counts, self.denominator):
                raise ValueError("empirical laws require source, window, mapping, counts and denominator")
            assert self.counts is not None and self.denominator is not None
            if sum(self.counts.values()) != self.denominator:
                raise ValueError("counts leave unassigned mass; add a residual task or a conditional population")
            if any(Fraction(self.counts.get(k, 0), self.denominator) != Fraction(v)
                   for k, v in self.weights.items()) or set(self.counts) - set(self.weights):
                raise ValueError("empirical weights must equal counts divided by denominator")
        return self

    @property
    def p(self) -> dict[str, Fraction]:
        return {k: Fraction(v) for k, v in self.weights.items()}


class Budget(Record):
    unit: Literal["items", "cost"] = "items"
    mode: Literal["exact", "at_most"] = "exact"
    limit: Annotated[int, Field(ge=0)]


class Policies(Record):
    duplicates: Literal["collapse", "keep"] = "collapse"
    overlaps_reviewed: bool = False


class TaskStatus(Record):
    origin: Origin
    verification: Level
    content_digest: str | None = None
    edited: bool = False


class Metadata(Record):
    tool: str = "dreamlab"
    tool_version: str
    source_format: str
    builder: str | None = None
    builder_version: str | None = None
    prefix_digest: str | None = None
    source_file_digest: str | None = None
    prompt_digests: dict[str, str] = {}
    provider: dict[str, Any] | None = None
    construction_calls: Annotated[int, Field(ge=0)] = 0
    construction_usage: dict[str, Any] | None = None
    tasks: dict[Id, TaskStatus] = {}
    sources: dict[Id, tuple[Citation, ...]] = {}
    extraction_method: str = "authored_span"
    assumptions: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    reviews: tuple[dict[str, Any], ...] = ()
    exclusions: tuple[dict[str, Any], ...] = ()
    redactions: tuple[dict[str, Any], ...] = ()
    proposal_digest: str | None = None
    single_task: bool = False
    provisional_accepted: bool = False
    post_generation_edit: bool = False
    counts: dict[str, Any] = {}


class Private(Record):
    keys: dict[Id, Key]
    laws: Annotated[tuple[Law, ...], Field(min_length=1)]


class Case(Record):
    schema_version: Literal["dreamlab.case/1"] = Field(alias="schema")
    case_id: Id
    group_id: Id
    split: Literal["dev", "test", "exploratory"]
    session: Annotated[str, Field(min_length=1)]
    through: Id
    events: Annotated[tuple[Event, ...], Field(min_length=1)]
    memories: Annotated[tuple[Memory, ...], Field(min_length=1)]
    budget: Budget
    tasks: Annotated[tuple[Task, ...], Field(min_length=1)]
    private: Private
    policies: Policies = Policies()
    metadata: Metadata | None = None
    extensions: dict[str, Any] | None = None

    def dump(self) -> dict[str, Any]:
        out = super().dump()
        out["private"]["keys"] = {k: v.dump() for k, v in self.private.keys.items()}
        return out


# ---------------------------------------------------------------- design

class Coalitions(Record):
    mode: Literal["decisions", "downward", "targets", "full_game", "sampled"] = "downward"
    explain: Literal["each_feasible", "targets", "off"] | None = None
    pairs: bool | tuple[tuple[Id, Id], ...] = True
    targets: tuple[tuple[Id, ...], ...] = ()
    compare_sets: tuple[tuple[Id, ...], ...] = ()
    permutations: Annotated[int, Field(gt=0)] = 128
    pair_draws: Annotated[int, Field(gt=0)] = 128
    background: tuple[Id, ...] = ()


class Recovery(Record):
    kind: Id
    rho: str | None = None
    max_queries: Literal[1] = 1
    candidate_depth: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _rho(self) -> Recovery:
        if self.kind == "ideal_one":
            if self.rho is None:
                raise ValueError("ideal_one requires rho")
            if parse_fraction(self.rho) > 1:
                raise ValueError("rho must lie in [0,1]")
        elif self.rho is not None:
            raise ValueError("rho applies only to ideal_one")
        return self


class Arm(Record):
    id: Id
    reader: Id
    recovery: Recovery
    repeats: Annotated[int, Field(gt=0)] = 1
    final_limit: Annotated[int, Field(ge=0)] | None = None
    max_context_tokens: Annotated[int, Field(gt=0)] | None = None
    provider: Id | None = None
    renderer: Literal["plain", "padded"] = "plain"
    max_retries: Annotated[int, Field(ge=0, le=2)] = 2


class Limits(Record):
    max_cells: Annotated[int, Field(gt=0)] = 20_000
    max_remote_calls: Annotated[int, Field(ge=0)] = 0
    max_cost_usd: str = "0"

    @field_validator("max_cost_usd")
    @classmethod
    def _cost(cls, value: str) -> str:
        decimal_string(value)
        return value


class Design(Record):
    schema_version: Literal["dreamlab.design/1"] = Field(alias="schema")
    seed: Annotated[int, Field(ge=0)]
    coalitions: Coalitions = Coalitions()
    ordering: Literal["source", "balanced"] = "source"
    order_blocks: Annotated[int, Field(gt=0)] | None = None
    arms: Annotated[tuple[Arm, ...], Field(min_length=1)]
    limits: Limits = Limits()
    retain_content: bool = False
    # Extension: named decisions already chosen by an external policy, scored as P in section 13.1.
    supplied: dict[Id, tuple[Id, ...]] = {}
    extensions: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _unique_arms(self) -> Design:
        ids = [a.id for a in self.arms]
        if len(set(ids)) != len(ids):
            raise ValueError("arm IDs must be unique")
        return self


class LawFile(Record):
    laws: Annotated[tuple[Law, ...], Field(min_length=1)]
    mix_weights: dict[Id, str] | None = None

    @model_validator(mode="after")
    def _mix(self) -> LawFile:
        ids = [law.id for law in self.laws]
        if len(set(ids)) != len(ids):
            raise ValueError("law IDs must be unique")
        if self.mix_weights is not None:
            parsed = {k: parse_fraction(v) for k, v in self.mix_weights.items()}
            if set(parsed) != set(ids) or sum(parsed.values(), Fraction(0)) != 1:
                raise ValueError("mix_weights must name every law and sum exactly to one")
        return self


# ---------------------------------------------------------------- construction

class Binding(Record):
    memory: Id
    literal: str
    occurrence: Annotated[int, Field(ge=0)]
    op: Literal["copy", "parse_integer"]


class Proposal(Record):
    request: Annotated[str, Field(min_length=1)]
    fields: Annotated[dict[FieldName, FieldType], Field(min_length=1)]
    bindings: dict[FieldName, Binding]
    supports: tuple[tuple[Id, ...], ...]
    uncertain: bool
    rationale: str | None = None


class Candidate(Record):
    event: Id
    quote: str
    occurrence: Annotated[int, Field(ge=0)]


class ExtractionResponse(Record):
    candidates: tuple[Candidate, ...]
    ambiguities: tuple[Any, ...] = ()


class GenerationResponse(Record):
    # Proposals are validated one by one so a single bad proposal is rejected, not the batch.
    tasks: tuple[dict[str, Any], ...]


class TraceEvent(Record):
    model_config = ConfigDict(strict=True, frozen=True, extra="allow")
    session: str
    id: Id | None = None
    seq: Annotated[int, Field(ge=0)] | None = None
    role: Role
    text: Any = None
    content: Any = None


class Pricing(Record):
    input_usd_per_million: str
    output_usd_per_million: str

    @field_validator("*")
    @classmethod
    def _decimal(cls, value: str) -> str:
        decimal_string(value)
        return value


class ProviderConfig(Record):
    schema_version: Literal["dreamlab.provider/1"] = Field(alias="schema")
    transport: Literal["chat_json", "http_bridge", "recorded"]
    model: Annotated[str, Field(min_length=1)]
    endpoint: str | None = None
    transcript: str | None = None
    credential_env: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")] | None = None
    trust: Literal["loopback", "remote", "offline"] = "loopback"
    scope: tuple[Literal["extract", "construct", "read"], ...] = ("extract", "construct", "read")
    timeout_seconds: Annotated[int, Field(gt=0)] = 60
    max_input_bytes: Annotated[int, Field(gt=0)] = 24_000
    max_output_tokens: Annotated[int, Field(gt=0)] = 1024
    max_calls: Annotated[int, Field(gt=0)] = 12
    max_cost_usd: str = "0"
    pricing: Literal["declared_local_zero", "unknown"] | Pricing = "unknown"
    seed_supported: bool = False

    @field_validator("max_cost_usd")
    @classmethod
    def _cost(cls, value: str) -> str:
        decimal_string(value)
        return value


SCHEMAS: dict[str, type[Record]] = {
    "case": Case, "design": Design, "laws": LawFile, "trace_event": TraceEvent, "provider": ProviderConfig,
    "extraction_response": ExtractionResponse, "generation_response": GenerationResponse, "proposal": Proposal,
}


def json_schemas() -> dict[str, dict[str, Any]]:
    return {name: model.model_json_schema(by_alias=True) for name, model in SCHEMAS.items()}
