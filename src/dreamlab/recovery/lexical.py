"""SQLite FTS5 ranking and the deterministic packing policies from section 9.3."""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any, Protocol

from ..errors import DreamLabError
from ..schema.canonical import digest

POLICY_VERSION = "lexical/1"
STOP_WORDS = frozenset((
    "a", "an", "and", "for", "give", "the", "in", "of", "its", "to", "what", "how", "that", "is", "was", "or",
))
LEXICAL_KINDS = ("lexical_only", "lexical_replace_one", "lexical_fusion")
FUSION_BONUS = Fraction(2, 5)
DEFAULT_COST_FUSION_DEPTH = 3
_CREATE = "CREATE VIRTUAL TABLE facts USING fts5(id UNINDEXED, body, tokenize='porter unicode61')"
_SEARCH = "SELECT id, bm25(facts) AS score FROM facts WHERE facts MATCH ? ORDER BY score ASC, id ASC"


def policy_digest(kind: str, params: Mapping[str, Any]) -> str:
    return digest([POLICY_VERSION, kind, dict(params), sorted(STOP_WORDS), "porter unicode61", str(FUSION_BONUS)])


def fts5_available() -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(_CREATE)
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()


def query_terms(request: str) -> list[str]:
    return list(dict.fromkeys(t for t in re.findall(r"[a-z0-9]+", request.lower()) if t not in STOP_WORDS))


@dataclass(frozen=True)
class SearchView:
    """All an ordinary retriever may know about the task."""

    request: str


@dataclass(frozen=True)
class RecoveryLimits:
    final_limit: int
    unit: str
    costs: Mapping[str, int]
    max_queries: int = 1
    candidate_depth: int | None = None


class ReadOnlyIndex:
    """One permitted corpus. Holds candidate IDs and text only, never supports or answers."""

    def __init__(self, corpus: Mapping[str, str]) -> None:
        self._corpus = dict(corpus)
        self.digest = digest(self._corpus)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        try:
            self._conn.execute(_CREATE)
        except sqlite3.OperationalError:
            raise DreamLabError("FTS5_UNAVAILABLE", "this SQLite build lacks FTS5", stage="recovery",
                                remedy="Use a Python build whose sqlite3 module includes FTS5.") from None
        self._conn.executemany("INSERT INTO facts VALUES (?, ?)", self._corpus.items())

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(self._corpus)

    def text(self, item: str) -> str:
        return self._corpus[item]

    def search(self, request: str) -> list[tuple[str, float]]:
        terms = query_terms(request)
        if not terms:
            return []
        with self._lock:
            rows = self._conn.execute(_SEARCH, (" OR ".join(f'"{t}"' for t in terms),)).fetchall()
        return [(str(i), float(s)) for i, s in rows]

    def close(self) -> None:
        self._conn.close()


@dataclass(frozen=True)
class RecoveryResult:
    final: tuple[str, ...]
    ranked: tuple[str, ...] = ()
    scores: tuple[float, ...] = ()
    fetched: tuple[str, ...] = ()
    admitted: tuple[str, ...] = ()
    evicted: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()
    queries: int = 0
    stop: str = "no_search"
    elapsed: float = field(default=0.0, compare=False)


class Retriever(Protocol):
    def recover(self, active: frozenset[str], request: SearchView, index: ReadOnlyIndex,
                limits: RecoveryLimits) -> RecoveryResult: ...


def _pack(order: Sequence[str], limits: RecoveryLimits) -> tuple[list[str], list[tuple[str, str]]]:
    kept: list[str] = []
    skipped: list[tuple[str, str]] = []
    used = 0
    for item in order:
        if used + limits.costs[item] <= limits.final_limit:
            kept.append(item)
            used += limits.costs[item]
        else:
            skipped.append((item, "over_capacity"))
    return kept, skipped


def _result(initial: frozenset[str], ranked: Sequence[str], final: Sequence[str], fetched: Sequence[str],
            skipped: Sequence[tuple[str, str]], stop: str) -> RecoveryResult:
    return RecoveryResult(tuple(final), tuple(ranked), (), tuple(fetched),
                          tuple(i for i in final if i not in initial),
                          tuple(sorted(initial - set(final))), tuple(skipped), 1, stop)


def apply_policy(kind: str, initial: frozenset[str], ranked: Sequence[str], limits: RecoveryLimits) -> RecoveryResult:
    """Pure packing over a fixed ranking, so policies are testable without an index."""
    costs, cap = limits.costs, limits.final_limit
    if sum(costs[i] for i in initial) > cap:
        raise DreamLabError("INCOMPATIBLE_ARM", "initial set exceeds the final capacity", stage="recovery")
    if kind == "lexical_only":
        depth = limits.candidate_depth or len(ranked)
        final, skipped = _pack(ranked[:depth], limits)
        return _result(initial, ranked, final, final, skipped, "matched" if ranked else "no_hits")
    if kind == "lexical_replace_one":
        rank = {item: i for i, item in enumerate(ranked)}
        unseen = next((i for i in ranked if i not in initial), None)
        if unseen is None:
            return _result(initial, ranked, sorted(initial), (), (), "no_unseen_hit" if ranked else "no_hits")
        used = sum(costs[i] for i in initial)
        if used + costs[unseen] <= cap:
            return _result(initial, ranked, [*sorted(initial), unseen], (unseen,), (), "appended")
        legal = [i for i in initial if used - costs[i] + costs[unseen] <= cap]
        if not legal:
            return _result(initial, ranked, sorted(initial), (unseen,), ((unseen, "no_legal_substitution"),),
                           "no_legal_substitution")
        out = max(legal, key=lambda i: (rank.get(i, float("inf")), i))
        return _result(initial, ranked, [*sorted(initial - {out}), unseen], (unseen,), (), "replaced")
    if kind == "lexical_fusion":
        depth = limits.candidate_depth or (cap if limits.unit == "items" else DEFAULT_COST_FUSION_DEPTH)
        hits = list(ranked[:depth])
        scores: dict[str, Fraction] = {i: FUSION_BONUS for i in initial}
        for r, item in enumerate(hits, 1):
            scores[item] = scores.get(item, Fraction(0)) + Fraction(1, r)
        final, skipped = _pack(sorted(scores, key=lambda i: (-scores[i], i)), limits)
        return _result(initial, ranked, final, hits, skipped, "fused" if hits else "no_hits")
    raise ValueError(f"unknown lexical policy {kind}")


@dataclass(frozen=True)
class LexicalRetriever:
    kind: str

    def recover(self, active: frozenset[str], request: SearchView, index: ReadOnlyIndex,
                limits: RecoveryLimits) -> RecoveryResult:
        start = time.perf_counter()
        rows = index.search(request.request)
        out = apply_policy(self.kind, active, [i for i, _ in rows], limits)
        return replace(out, scores=tuple(s for _, s in rows), elapsed=time.perf_counter() - start,
                       queries=1 if query_terms(request.request) else 0,
                       stop=out.stop if query_terms(request.request) else "empty_query")


def check_result(result: RecoveryResult, active: frozenset[str], corpus: frozenset[str],
                 limits: RecoveryLimits) -> None:
    """Enforce the recovery contract on built-in and user-supplied retrievers alike."""
    final = set(result.final)
    problems = []
    if len(final) != len(result.final):
        problems.append("final evidence repeats an ID")
    if (final | set(result.ranked) | set(result.fetched) | set(result.admitted)) - corpus:
        problems.append("an ID lies outside the approved corpus")
    elif sum(limits.costs[i] for i in final) > limits.final_limit:
        problems.append("final evidence exceeds the final limit")
    if set(result.admitted) != final - active or set(result.evicted) != active - final:
        problems.append("admitted or evicted IDs are inconsistent")
    if result.queries > limits.max_queries:
        problems.append("more queries than permitted")
    if problems:
        raise DreamLabError("BOUNDARY_VIOLATION", problems[0], stage="recovery", details=problems)
