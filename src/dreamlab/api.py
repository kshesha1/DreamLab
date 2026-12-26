"""Typed operations shared by the Python API and the CLI."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

from .analysis.compare import aggregate, ordinary, parity, twin_score
from .analysis.explain import Explanation, explain_target
from .analysis.pipeline import Analysis, analyze_run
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
from .reporting.public import export_public
from .reporting.writers import persist, write_analysis, write_trials
from .schema.canonical import frac, read_json
from .schema.records import CASE_SCHEMA, DRAFT_SCHEMA, ID_PATTERN, Budget, Case, Design, Law, LawFile, parse_record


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


def load_laws(path: Path, *, normalize_counts: bool = False) -> LawFile:
    """Read workload laws. Counts become weights only on explicit request, with the denominator kept."""
    body = read_json(Path(path), stage="laws")
    if normalize_counts and isinstance(body, dict):
        for law in body.get("laws", []):
            counts = law.get("counts") if isinstance(law, dict) else None
            if "weights" in law or not isinstance(counts, dict):
                continue
            if any(type(c) is not int or c < 0 for c in counts.values()) or not sum(counts.values()):
                raise DreamLabError("INVALID_LAW", "counts must be nonnegative integers with a positive total",
                                    stage="laws", object_id=law.get("id"))
            total = sum(counts.values())
            law.setdefault("denominator", total)
            law["weights"] = {q: frac(Fraction(c, law["denominator"])) for q, c in counts.items()}
    return parse_record(LawFile, body, stage="laws")


def plan(case: FrozenCase, design: Design, *, adapters: Registry | None = None) -> Plan:
    return make_plan(case, design, adapters)


def run(plan: Plan, *, out: Path, adapters: Registry | None = None, workers: int = 1) -> Run:
    return run_plan(plan, out=Path(out), adapters=adapters, workers=workers)


def resume(path: Path, *, adapters: Registry | None = None, case_dir: Path | None = None,
           retry_uncertain: bool = False, workers: int = 1) -> Run:
    return resume_run(Path(path), adapters=adapters, case_dir=case_dir, retry_uncertain=retry_uncertain,
                      workers=workers)


def analyze(run: Run, *, laws: Sequence[Law] | None = None, mix: Mapping[str, Fraction] | None = None,
            name: str = "default", partial: bool = False, epsilon: Fraction | str = Fraction(0)) -> Analysis:
    """Derive every metric from stored outcomes. No reader or search can run from here."""
    if re.fullmatch(ID_PATTERN[1:-1], name) is None:
        raise DreamLabError("SCHEMA_INVALID", "invalid analysis name", stage="analyze")
    return analyze_run(run, laws=laws, mix=mix, name=name, partial=partial, epsilon=Fraction(epsilon))


def explain(analysis: Analysis, *, target: Sequence[str], arm: str, task: str | None = None, law: str | None = None,
            versus: Sequence[str] | None = None) -> Explanation:
    return explain_target(analysis, target=target, arm=arm, task=task, law=law, versus=versus)


def report(analysis: Analysis, *, out: Path | None = None) -> Path:
    """Write every table and the Markdown report. Rebuilding the same analysis is idempotent."""
    folder = Path(out) if out is not None else analysis.run.path / "analysis" / analysis.name
    old = folder / "digests.json"
    if old.exists() and read_json(old, stage="report").get("analysis_id") != analysis.id:
        raise DreamLabError("DESTINATION_CONFLICT", "a different analysis already uses this name", stage="report",
                            object_id=analysis.name, remedy="Choose a new --name.")
    write_trials(analysis.run, analysis.run.path / "trials.jsonl")
    persist(analysis, write_analysis(analysis, folder))
    return folder / "report.md"


def reweight(run: Run, laws: LawFile, *, name: str, epsilon: Fraction | str = Fraction(0)) -> Analysis:
    """A separate analysis over the same observations, with zero new calls."""
    if name == "default":
        raise DreamLabError("DESTINATION_CONFLICT", "the default analysis cannot be replaced", stage="reweight",
                            remedy="Choose another --name.")
    mix = {k: Fraction(v) for k, v in laws.mix_weights.items()} if laws.mix_weights else None
    analysis = analyze(run, laws=laws.laws, mix=mix, name=name, epsilon=epsilon)
    report(analysis)
    return analysis


def load_analysis(run: Run, name: str = "default") -> Analysis:
    """Recompute a saved analysis from its recorded laws and check that it is the same one."""
    path = run.path / "analysis" / name / "summary.json"
    if not path.exists():
        if name == "default":
            return analyze(run)
        raise DreamLabError("SCHEMA_INVALID", "no analysis has this name", stage="analyze", object_id=name)
    body = read_json(path, stage="analyze")
    mix = {k: Fraction(v) for k, v in body["mix_weights"].items()} if body["mix_origin"] == "declared" else None
    out = analyze(run, laws=[parse_record(Law, w, stage="analyze") for w in body["laws"]], mix=mix, name=name,
                  partial=body["status"] == "partial", epsilon=body["epsilon"])
    if out.id != body["analysis_id"]:
        raise DreamLabError("HASH_MISMATCH", "the saved analysis no longer matches its run", stage="analyze",
                            object_id=name, remedy="Rebuild it under a new name.")
    return out


def compare(left: Run, right: Run, *, require_parity: bool = False,
            id_map: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return parity(left, right, id_map) if require_parity else ordinary(left, right)


__all__ = ["aggregate", "analyze", "check_case", "compare", "explain", "export_public", "load_analysis", "reweight",
           "report", "twin_score", "freeze", "from_trace", "load_case", "load_design", "load_draft", "load_laws", "load_run",
           "plan", "regrade", "resume", "run"]
