"""Typed operations shared by the Python API and the CLI."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .construct import model as model_builder
from .construct import rules as rules_builder
from .construct.draft import BuildOptions, Draft, case_from_draft, load_draft
from .design.plan import Plan, make_plan
from .engine.runner import Run, load_run, regrade, resume_run, run_plan
from .errors import DreamLabError
from .freeze import FrozenCase, check_case, freeze_case, load_frozen
from .ingest.trace import RedactionRule, read_prefix, redact, source_file_digest
from .providers.core import Provider
from .readers.base import Registry
from .schema.canonical import read_json
from .schema.records import CASE_SCHEMA, DRAFT_SCHEMA, Budget, Case, Design, LawFile, parse_record


def from_trace(source: Path, *, session: str | None = None, through: str, builder: str = "rules", budget: Budget,
               provider: Provider | None = None, extractor: Any = None, task_builder: Any = None,
               redaction: Sequence[RedactionRule] = (), role_map: Mapping[str, str] | None = None,
               **options: Any) -> Draft:
    """Construct an experiment from the past alone and return an editable draft."""
    opts = BuildOptions(**options)
    prefix = redact(read_prefix(Path(source), session=session, through=through, role_map=role_map), redaction)
    if builder == "rules":
        draft = rules_builder.build(prefix, budget, opts)
    elif builder == "model":
        draft = model_builder.build(prefix, budget, opts, provider=provider, extractor=extractor, tasks=task_builder)
    else:
        raise DreamLabError("SCHEMA_INVALID", "unknown builder", stage="construct", remedy="Use rules or model.")
    # The full-file hash is audit data. It stays out of the case so later messages cannot change any artifact.
    draft.diagnostics["source_file_digest"] = source_file_digest(Path(source))
    return draft


def load_case(path: Path) -> FrozenCase:
    return load_frozen(Path(path))


def read_case_input(path: Path, *, accept_provisional: bool = False) -> Case:
    if Path(path).is_dir():
        return load_frozen(Path(path)).case
    body = read_json(Path(path), stage="validate")
    schema = body.get("schema") if isinstance(body, dict) else None
    if schema == DRAFT_SCHEMA:
        return case_from_draft(Draft(body), accept_provisional=accept_provisional)
    if schema != CASE_SCHEMA:
        raise DreamLabError("SCHEMA_INVALID", "unsupported or missing case schema version", stage="validate",
                            object_id=Path(path).name, remedy=f'Set "schema" to "{CASE_SCHEMA}".')
    return parse_record(Case, body, stage="validate")


def freeze(case: Draft | Case | Path, *, out: Path | None = None, accept_provisional: bool = False) -> FrozenCase:
    if isinstance(case, Draft):
        case = case_from_draft(case, accept_provisional=accept_provisional)
    elif not isinstance(case, Case):
        case = read_case_input(Path(case), accept_provisional=accept_provisional)
    return freeze_case(case, Path(out) if out is not None else None)


def load_design(path: Path) -> Design:
    return parse_record(Design, read_json(Path(path), stage="design"), stage="design")


def load_laws(path: Path) -> LawFile:
    return parse_record(LawFile, read_json(Path(path), stage="laws"), stage="laws")


def plan(case: FrozenCase, design: Design, *, adapters: Registry | None = None) -> Plan:
    return make_plan(case, design, adapters)


def run(plan: Plan, *, out: Path, adapters: Registry | None = None, workers: int = 1) -> Run:
    return run_plan(plan, out=Path(out), adapters=adapters, workers=workers)


def resume(path: Path, *, adapters: Registry | None = None, case_dir: Path | None = None,
           retry_uncertain: bool = False, workers: int = 1) -> Run:
    return resume_run(Path(path), adapters=adapters, case_dir=case_dir, retry_uncertain=retry_uncertain,
                      workers=workers)


__all__ = ["check_case", "freeze", "from_trace", "load_case", "load_design", "load_draft", "load_laws", "load_run",
           "plan", "regrade", "resume", "run"]
