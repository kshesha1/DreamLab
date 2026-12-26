"""Transport types. Requests reject unknown fields; responses are separate, allowlisted projections."""

from __future__ import annotations

from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

API_SCHEMA = "dreamlab.studio/1"
Handle = Annotated[str, Field(pattern=r"^[a-z]{2,4}_[A-Za-z0-9_-]{6,40}$")]
Ident = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")]
Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")]
Ids = Annotated[list[Ident], Field(max_length=256)]
Digest = Annotated[str, Field(pattern=r"^[A-Za-z0-9:_-]{8,128}$")]
Count = Annotated[int, Field(ge=0)]


class Body(BaseModel):
    """A request body: strict types, no unknown fields."""
    model_config = ConfigDict(extra="forbid", strict=True, alias_generator=to_camel, populate_by_name=False)


class Out(BaseModel):
    model_config = ConfigDict(extra="forbid", alias_generator=to_camel, populate_by_name=True)


# ---------------------------------------------------------------- values

class Measured(Out):
    status: Literal["complete"] = "complete"
    decimal: str
    exact: str | None
    basis: Literal["analytic", "evidence", "behavior", "sampled"]
    unit: Literal["score", "difference", "variance", "se"]


class Absent(Out):
    status: Literal["missing", "unmeasured", "unavailable"]
    reason: str


Metric = Annotated[Measured | Absent, Field(discriminator="status")]


class ErrorBody(Out):
    namespace: Literal["engine", "studio"]
    code: str
    stage: str = ""
    object_id: str | None = None
    message: str
    remedy: str = ""
    details: Any = None


T = TypeVar("T")


class Envelope(Out, Generic[T]):
    schema_version: Literal["dreamlab.studio/1"] = Field(default="dreamlab.studio/1", alias="schema")
    data: T


class Failure(Out):
    schema_version: Literal["dreamlab.studio/1"] = Field(default="dreamlab.studio/1", alias="schema")
    error: ErrorBody


# ---------------------------------------------------------------- session and capabilities

class LaunchRequest(Body):
    secret: Annotated[str, Field(min_length=16, max_length=128)]


class SessionView(Out):
    csrf: str


class ProviderView(Out):
    alias: str
    evidence: str
    external: bool
    trust: str
    scope: list[str]
    max_calls: int
    max_cost_usd: str
    price_known: bool


class Limit(Out):
    page: int
    upload_bytes: int
    workers: int


class Capabilities(Out):
    engine: str
    api: str
    python: str
    sqlite: str
    fts5: bool
    read_only: bool
    can_create: bool
    can_resume: bool
    can_export: bool
    can_reveal_text: bool
    readers: list[str]
    recovery_kinds: list[str]
    providers: list[ProviderView]
    redaction_profiles: list[str]
    limits: Limit
    remote_enabled: bool


# ---------------------------------------------------------------- catalog

class Budget(Out):
    unit: str
    mode: str
    limit: int


class AnalysisRef(Out):
    handle: str
    name: str
    persisted: bool
    partial: bool


class RunSummary(Out):
    handle: str
    label: str
    origin: Literal["workspace", "registered"]
    status: str
    problem: ErrorBody | None
    writable: bool
    created: float | None
    revision: str | None
    counts: dict[str, int]
    observations: int | None
    tasks: int | None
    memories: int | None
    budget: Budget | None
    evidence: list[str]
    split: str | None
    analyses: list[AnalysisRef]


class RunList(Out):
    runs: list[RunSummary]
    next_cursor: str | None
    total: int


class RunDetail(RunSummary):
    accounting: dict[str, Any]
    failures: dict[str, int]
    limits: dict[str, Any]
    environment: dict[str, Any]
    limit_reached: bool
    plan_digest: str | None
    case_verified: bool
    retained_content: bool
    can_resume: bool
    can_analyze: bool
    can_regrade: bool


class SourceView(Out):
    handle: str
    kind: Literal["trace", "case", "design", "laws"]
    label: str
    example: bool
    status: Literal["ready", "invalid"]
    problem: ErrorBody | None
    sessions: list[SessionCheckpoints]


class SessionCheckpoints(Out):
    session: str
    checkpoints: list[str]


class SourceList(Out):
    sources: list[SourceView]


class SourceBody(Out):
    handle: str
    kind: str
    body: Any


class CaseView(Out):
    handle: str
    label: str
    validation: str
    capabilities: list[str]
    budget: Budget
    memories: int
    tasks: int
    memory_ids: list[str]
    task_ids: list[str]
    events: int
    laws: list[str]
    single_task: bool
    provisional: bool
    warnings: list[str]
    semantic_digest: str
    origin: Literal["workspace", "registered"]


class CaseList(Out):
    cases: list[CaseView]


# ---------------------------------------------------------------- drafts, cases and plans

class BudgetIn(Body):
    unit: Literal["items", "cost"]
    mode: Literal["exact", "at_most"]
    limit: Count


class Confirmation(Body):
    external_calls: Count | None = None
    cost_usd: Annotated[str, Field(max_length=40)] | None = None
    retain_content: bool | None = None
    uncertain_calls: Count | None = None


class DraftRequest(Body):
    source: Handle
    session: Annotated[str, Field(min_length=1, max_length=256)]
    through: Ident
    builder: Literal["rules", "model"]
    budget: BudgetIn
    redaction_profile: Name | None = None
    provider_alias: Name | None = None
    single_task: bool = False
    confirmation: Confirmation | None = None


class DraftView(Out):
    handle: str
    revision: str
    status: str
    reasons: list[str]
    provisional: bool
    builder: str
    case: dict[str, Any]
    review: dict[str, Any]
    verification: dict[str, str]
    diagnostics: dict[str, Any]
    construction_calls: int
    evidence: str


class TaskDecision(Body):
    decision: Literal["accept", "reject"]
    support: Literal["certified", "unknown"] | None = None


class ReviewIn(Body):
    reviewer: Annotated[str, Field(max_length=64)] | None = None
    tasks: dict[Ident, TaskDecision] = {}


class CaseEdits(Body):
    """The only parts of a draft a person may change. The original proposal is never accepted from a client."""
    events: list[dict[str, Any]] | None = None
    memories: list[dict[str, Any]] | None = None
    tasks: list[dict[str, Any]] | None = None
    private: dict[str, Any] | None = None
    budget: BudgetIn | None = None


class CaseRequest(Body):
    source: Handle | None = None
    draft: Handle | None = None
    revision: str | None = None
    case_edits: CaseEdits | None = None
    review: ReviewIn | None = None
    accept_provisional: bool = False


class PlanRequest(Body):
    case_handle: Handle
    design_source: Handle
    registry_alias: Literal["default"] | None = None


class PlannedArmView(Out):
    id: str
    reader: str
    recovery: str
    score_kind: str
    cells: int
    repeats: int
    order_blocks: int
    reader_invocations: int
    retrieval_calls: int
    external_calls_upper_bound: int
    price_known: bool | None
    context_tokens_upper_bound: int | None


class PlanView(Out):
    handle: str
    digest: str
    case_handle: str
    label: str
    mode: str
    counts: dict[str, int]
    cost_usd_upper_bound: str | None
    construction_calls: int
    limits: dict[str, Any]
    arms: list[PlannedArmView]
    laws: list[str]
    retain_content: bool
    needs_confirmation: bool
    warnings: list[str]


class PlanList(Out):
    plans: list[PlanView]


class RunRequest(Body):
    plan_handle: Handle
    expected_digest: Digest
    workers: Annotated[int, Field(ge=1, le=8)] = 1
    analyze_after: bool = False
    confirmation: Confirmation | None = None


class ResumeRequest(Body):
    expected_revision: str
    workers: Annotated[int, Field(ge=1, le=8)] = 1
    retry_uncertain: bool = False
    confirmation: Confirmation | None = None


class AnalysisRequest(Body):
    name: Name
    partial: bool = False
    epsilon: Annotated[str, Field(pattern=r"^\d+(\.\d+|/[1-9]\d*)?$", max_length=32)] | None = None


class ReweightRequest(Body):
    laws_source: Handle
    normalize_counts: bool = False
    name: Name
    epsilon: Annotated[str, Field(pattern=r"^\d+(\.\d+|/[1-9]\d*)?$", max_length=32)] | None = None


class RegradeRequest(Body):
    case_handle: Handle


class Empty(Body):
    pass


# ---------------------------------------------------------------- jobs

class Accepted(Out):
    """A queued operation. Poll the job for its outcome."""
    job: str
    phase: str
    resource: Resource | None = None


class Resource(Out):
    kind: Literal["draft", "run", "analysis", "download", "catalog", "grades"]
    handle: str | None
    detail: dict[str, Any] = {}


Phase = Literal["queued", "validating", "running", "analyzing", "reporting", "succeeded", "incomplete", "failed",
                "interrupted", "requires_action"]


class JobView(Out):
    job: str
    operation: str
    phase: Phase
    terminal: bool
    created: float
    updated: float
    run: str | None
    counts: dict[str, int] | None
    planned: int | None
    resource: Resource | None
    error: ErrorBody | None
    next_job: str | None


class JobList(Out):
    jobs: list[JobView]


# ---------------------------------------------------------------- analysis projections

class MemoryRef(Out):
    id: str
    cost: int


class TaskRef(Out):
    id: str
    verification: str
    origin: str


class LawRef(Out):
    id: str
    origin: str
    weights: dict[str, str]
    denominator: int | None


class ArmRef(Out):
    id: str
    reader: str
    score_kind: str
    evidence_type: str
    recovery: str
    rho: str | None
    max_queries: int | None
    candidate_depth: int | None
    repeats: int
    blocks: int
    final_limit: int
    renderer: str
    alias_empty: bool
    deterministic: bool
    external: bool
    estimate_label: str
    baseline: str | None


class RecoveryPair(Out):
    baseline: str
    treatment: str
    comparison: str


class TableRef(Out):
    available: bool
    rows: int
    columns: list[ColumnRef]


class ColumnRef(Out):
    name: str
    kind: Literal["metric", "set", "sets", "text", "count", "flag", "json"]


class StudySelection(Out):
    arm: str
    law: str
    active: list[str]
    reason: str


class Study(Out):
    analysis: str
    run: str
    revision: str
    name: str
    label: str
    persisted: bool
    partial: bool
    status: str
    synthetic: bool | None
    budget: Budget
    mode: str
    complete_family: bool
    decisions: int
    diagnostics: int
    single_task: bool
    provisional: bool
    can_reveal: bool
    ordering: str
    memories: list[MemoryRef]
    tasks: list[TaskRef]
    laws: list[LawRef]
    mix: dict[str, str]
    mix_origin: str
    epsilon: str
    arms: list[ArmRef]
    targets: list[list[str]]
    background: list[str]
    supplied: dict[str, list[str]]
    tables: dict[str, TableRef]
    warnings: list[str]
    accounting: dict[str, Any]
    construction_calls: int
    seed: int
    plan_digest: str
    engine: str
    sqlite: str
    lookup: list[dict[str, Any]]
    recovery_pairs: list[RecoveryPair]
    initial: StudySelection


class SnapshotRequest(Body):
    arm: Ident
    law: Ident
    active: Ids
    inspected_item: Ident | None = None
    focus_task: Ident | None = None
    task_cursor: str | None = None
    limit: Annotated[int, Field(ge=1, le=200)] = 50


class TaskResult(Out):
    task: str
    score: Metric
    weight: str
    observed: int | None
    planned: int | None
    alias_of_empty: bool
    lineage_handle: str | None
    verification: str
    presentation: Literal["covered", "missing_support", "recoverable", "fractional", "behavior", "unknown"]


class Impact(Out):
    item: str
    background: list[str]
    with_: Metric = Field(alias="with")
    without: Metric
    delta: Metric
    with_eligible: bool
    without_eligible: bool
    added_cost: int
    task_variance: Metric | None
    mass_positive: str | None
    mass_zero: str | None
    mass_negative: str | None
    lineage_handle: str | None


class Destination(Out):
    active: list[str]
    eligible: bool
    cost: int


class ItemRow(Out):
    """One memory against the shown requests, holding every other active memory fixed."""
    item: str
    active: bool
    toggle: Destination | None
    replacements: list[Destination]
    delta: Metric
    tasks: dict[str, Metric]


class Snapshot(Out):
    analysis: str
    revision: str
    arm: str
    law: str
    active: list[str]
    eligible: bool
    cost: int
    aggregate: Metric
    replicate_se: Metric | None
    winner: bool | None
    tie_count: int | None
    estimate_label: str
    tasks: list[TaskResult]
    focus: TaskResult | None
    next_task_cursor: str | None
    total_tasks: int
    items: list[ItemRow]
    impact: Impact | None
    lineage_handle: str | None
    warnings: list[str]


class TableFilter(Body):
    column: Name
    op: Literal["eq", "contains", "missing"] = "eq"
    value: str | bool | int | list[str] | None = None


class TableSort(Body):
    column: Name
    descending: bool = False


class TableRequest(Body):
    table: Literal["cells", "sets", "marginals", "swaps", "shapley", "interactions", "budget_marginals", "frontier",
                   "recovery", "sensitivity"]
    filters: Annotated[list[TableFilter], Field(max_length=12)] = []
    sort: TableSort | None = None
    cursor: str | None = None
    limit: Annotated[int, Field(ge=1, le=200)] = 50


class TableRow(Out):
    lineage_handle: str | None
    values: dict[str, Any]


class TablePage(Out):
    table: str
    revision: str
    columns: list[ColumnRef]
    rows: list[TableRow]
    total: int
    next_cursor: str | None


class ExplainRequest(Body):
    arm: Ident
    target: Ids
    task: Ident | None = None
    law: Ident | None = None
    versus: Ids | None = None


class Evidence(Out):
    initial: list[str]
    ranked: list[str]
    fetched: list[str]
    admitted: list[str]
    evicted: list[str]
    final: list[str]
    stop: str | None
    covered_final: bool | None
    missing_after: int | None


class Operand(Out):
    initial: list[str]
    value: Metric
    trials: int | None
    observations: int | None
    outcomes: dict[str, int] | None
    example: Evidence | None
    lineage_handle: str | None


class Credit(Out):
    item: str
    value: Metric
    mc_se: str | None


class Interaction(Out):
    index: str
    pair: list[str]
    value: Metric


class LedgerRow(Out):
    task: str
    mass: str
    left: Metric
    right: Metric
    difference: Metric
    weighted: Metric


class Contrast(Out):
    left: list[str]
    right: list[str]
    total: Metric
    ledger: list[LedgerRow]


class ExplanationView(Out):
    arm: str
    score_kind: str
    scope: str
    target: list[str]
    background: list[str]
    task: str | None
    law: str | None
    baseline: Metric
    target_score: Metric
    shapley: list[Credit]
    interactions: list[Interaction]
    operands: list[Operand]
    efficiency_residual: Metric
    complete: bool
    draws: int | None
    pair_draws: int | None
    verification: list[str]
    ledger: list[LedgerRow]
    contrast: Contrast | None


class LineageRequest(Body):
    lineage_handle: Annotated[str, Field(pattern=r"^n\d{1,9}$")]
    cursor: str | None = None
    limit: Annotated[int, Field(ge=1, le=200)] = 50


class TrialView(Out):
    arm: str
    initial: list[str]
    task: str
    repeat: int
    order_block: int
    status: str
    failure: str | None
    grade: str | None
    score: Metric
    attempts: int
    shared: bool
    retrieval: Evidence | None


class LineageOperand(Out):
    label: str
    coefficient: str
    value: Metric
    lineage_handle: str | None
    trial: TrialView | None


class LineageView(Out):
    lineage_handle: str
    label: str
    formula: str
    value: Metric
    operands: list[LineageOperand]
    total: int
    next_cursor: str | None


class RevealRequest(Body):
    kind: Literal["memories", "requests"]
    ids: Annotated[list[Ident], Field(min_length=1, max_length=200)]


class RevealView(Out):
    texts: dict[str, str]


class CompareRequest(Body):
    left_run: Handle
    right_run: Handle
    require_parity: bool = False
    id_map: dict[Literal["memories", "tasks"], dict[Ident, Ident]] | None = None


class BestValue(Out):
    arm: str
    law: str
    left: Metric
    right: Metric
    left_winners: list[list[str]]
    right_winners: list[list[str]]


class CompareView(Out):
    parity: bool | None
    first_mismatch: str | None
    checks: list[str]
    provenance_differs: bool | None
    origins: dict[str, list[str]]
    differing_axes: list[str]
    best_values: list[BestValue]
    note: str


class TwinRequest(Body):
    original: Handle
    changed: Handle
    arm: Ident
    initial: Ids


class TwinRow(Out):
    task: str
    changed_answer: bool
    both_correct: bool


class TwinView(Out):
    rows: list[TwinRow]


class Method(Body):
    arm: Ident
    active: Ids


class AggregateRequest(Body):
    analysis_handles: Annotated[list[Handle], Field(min_length=1, max_length=100)]
    treatment: Method
    baseline: Method
    law: Ident


class HistoryRow(Out):
    case: str
    group: str
    split: str
    difference: Metric


class AggregateView(Out):
    population: str
    weighting: str
    mean: Metric
    independent_groups: int
    histories: list[HistoryRow]
    group_differences: dict[str, Metric]
    sd: Metric
    se: Metric
    bootstrap: list[str] | None
    notes: list[str]


class ExportRequest(Body):
    kind: Literal["public"]


class ReportView(Out):
    markdown: str


for _m in (SourceView, TableRef, Accepted):
    _m.model_rebuild()
