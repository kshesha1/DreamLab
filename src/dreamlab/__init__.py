"""DreamLab: measure what remembering changes, for which next requests, under which recovery."""

from .analysis.explain import Explanation
from .analysis.pipeline import Analysis
from .api import (
    aggregate,
    analyze,
    compare,
    explain,
    export_public,
    freeze,
    from_trace,
    load_analysis,
    load_case,
    load_design,
    load_laws,
    load_run,
    plan,
    regrade,
    report,
    resume,
    reweight,
    run,
    twin_score,
)
from .construct.draft import Draft
from .construct.model import CandidateView, Extractor, TaskBuilder
from .design.plan import Plan
from .engine.runner import Run
from .errors import DreamLabError
from .freeze import FrozenCase
from .grading.typed import Grade, grade
from .ingest.trace import PrefixView
from .providers.core import BridgeRequest, BridgeResponse, Provider, Transport, open_provider
from .readers.base import AdapterSpec, Reader, ReaderResult, ReaderView, Registry, default_registry
from .recovery.lexical import ReadOnlyIndex, RecoveryLimits, RecoveryResult, Retriever, SearchView
from .schema.records import Budget, Case, Design, Law, Limits
from .version import __version__

__all__ = [
    "AdapterSpec", "Analysis", "BridgeRequest", "BridgeResponse", "Budget", "CandidateView", "Case", "Design", "Draft",
    "DreamLabError", "Explanation", "Extractor", "FrozenCase", "Grade", "Law", "Limits", "Plan", "PrefixView", "Provider",
    "ReadOnlyIndex", "Reader", "ReaderResult", "ReaderView", "RecoveryLimits", "RecoveryResult", "Registry", "Retriever",
    "Run", "SearchView", "TaskBuilder", "Transport", "__version__", "aggregate", "analyze", "compare", "default_registry",
    "explain", "export_public", "freeze", "from_trace", "grade", "load_analysis", "load_case", "load_design", "load_laws",
    "load_run", "open_provider", "plan", "regrade", "report", "resume", "reweight", "run", "twin_score",
]
