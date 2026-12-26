"""Free-form builder. A model proposes; the separate verifier decides."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Protocol

from ..errors import DreamLabError
from ..ingest.trace import PrefixView
from ..providers.core import CallMeter, Provider
from ..schema.canonical import strict_loads, text_digest
from ..schema.records import Budget, Candidate, ExtractionResponse, GenerationResponse, R, parse_record
from .draft import BuildOptions, Draft, assemble
from .prompts import CONSTRUCT_SHAPE, CONSTRUCT_V1, EXTRACT_SHAPE, EXTRACT_V1, PROMPT_DIGESTS
from .rules import cap
from .verify import PoolMemory, Verdict, binding_signature, find_occurrence, normalized_request, verify_proposal

BUILDER = "model/v1"


@dataclass(frozen=True)
class CandidateView:
    """The only input to future construction: sealed statements and public domain text."""

    memories: tuple[tuple[str, str], ...]
    domain: str | None = None

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {"memories": [{"id": i, "text": t} for i, t in self.memories],
                               "output_types": ["str", "int"], "transformations": ["copy", "parse_integer"]}
        if self.domain:
            out["domain"] = self.domain
        return out


class Extractor(Protocol):
    def extract(self, prefix: PrefixView) -> ExtractionResponse: ...


class TaskBuilder(Protocol):
    def propose(self, pool: CandidateView) -> GenerationResponse: ...


@dataclass
class ProviderConstructor:
    """Extractor and TaskBuilder backed by one metered provider, with one schema repair per stage."""

    meter: CallMeter

    def _ask(self, operation: str, system: str, payload: dict[str, Any], shape: dict[str, Any],
             model: type[R]) -> R:
        provider = self.meter.provider
        errors: list[dict[str, str]] = []
        for repair in (False, True):
            body = {**payload, "schema_errors": errors} if repair else payload
            response = self.meter.call(provider.request(operation, system, body, shape))
            try:
                return parse_record(model, strict_loads(response.text, stage=operation), stage=operation)
            except DreamLabError as exc:
                # Paths and constraints only. Echoing content back could smuggle instructions.
                errors = [{"path": i["path"], "constraint": i["constraint"]} for i in exc.details or []][:20] \
                    or [{"path": "$", "constraint": "one strict JSON object is required"}]
        raise DreamLabError("NEEDS_REVIEW", f"{operation} response stayed invalid after one repair",
                            stage="construct", details=errors, remedy="Inspect the provider or author the case.")

    def extract(self, prefix: PrefixView) -> ExtractionResponse:
        opaque = {e.id: f"e{i:02d}" for i, e in enumerate(prefix.events, 1)}
        payload = {"events": [{"id": opaque[e.id], "role": e.role, "text": e.text}
                              for e in prefix.events if e.role != "system"]}
        out = self._ask("extract", EXTRACT_V1, payload, EXTRACT_SHAPE, ExtractionResponse)
        real = {v: k for k, v in opaque.items()}
        return ExtractionResponse(ambiguities=out.ambiguities, candidates=tuple(
            Candidate(event=real.get(c.event, "unknown"), quote=c.quote, occurrence=c.occurrence)
            for c in out.candidates))

    def propose(self, pool: CandidateView) -> GenerationResponse:
        return self._ask("construct", CONSTRUCT_V1, pool.payload(), CONSTRUCT_SHAPE, GenerationResponse)


def resolve(prefix: PrefixView, response: ExtractionResponse,
            options: BuildOptions) -> tuple[list[PoolMemory], dict[str, Any]]:
    events = {e.id: e for e in prefix.events}
    trusted = {"user", "tool"} | ({"assistant"} if options.trust_assistant else set())
    rejected: Counter[str] = Counter()
    kept: list[tuple[int, int, int, PoolMemory]] = []
    for c in response.candidates:
        event = events.get(c.event)
        if event is None:
            rejected["UNKNOWN_EVENT"] += 1
            continue
        if event.role not in trusted:
            rejected["UNTRUSTED_ROLE"] += 1
            continue
        at = find_occurrence(event.text, c.quote, c.occurrence) if c.quote.strip() else None
        if at is None:
            rejected["QUOTE_NOT_FOUND"] += 1
            continue
        end = at + len(c.quote)
        cite = {"event": event.id, "start": at, "end": end}
        new = PoolMemory("", c.quote, event.id, at, end, event.role, (cite,))
        same = next((i for i, (*_, m) in enumerate(kept) if (m.event, m.start, m.end) == (new.event, at, end)
                     or (options.duplicates == "collapse" and m.text.strip() == new.text.strip())), None)
        if same is not None:
            rejected["DUPLICATE_COLLAPSED"] += 1
            *where, old = kept[same]
            sources = old.sources if cite in old.sources else (*old.sources, cite)
            kept[same] = (where[0], where[1], where[2],
                          PoolMemory("", old.text, old.event, old.start, old.end, old.role, sources))
            continue
        if any(m.event == new.event and at < m.end and m.start < end for *_, m in kept):
            rejected["OVERLAP_NEEDS_REVIEW"] += 1
            continue
        kept.append((event.seq, at, end, new))
    kept.sort(key=lambda k: k[:3])
    cap("candidates", len(kept), options.max_candidates)
    pool = [PoolMemory(f"m{i:02d}", m.text, m.event, m.start, m.end, m.role, m.sources)
            for i, (*_, m) in enumerate(kept, 1)]
    covered = {m.event for m in pool}
    return pool, {
        "spans": {"proposed": len(response.candidates), "matched": len(pool),
                  "skipped_by_reason": dict(sorted(rejected.items()))},
        "ambiguity_count": len(response.ambiguities), "conflicts": [],
        "duplicate_groups": sum(len(m.sources) > 1 for m in pool),
        "source_coverage": {"events_in_prefix": len(prefix.events), "events_with_candidates": len(covered),
                            "note": "A model proposed these spans. Facts it did not quote are not represented."}}


def build(prefix: PrefixView, budget: Budget, options: BuildOptions, *, provider: Provider | None = None,
          extractor: Extractor | None = None, tasks: TaskBuilder | None = None) -> Draft:
    meter = CallMeter(provider) if provider else None
    if meter:
        backed = ProviderConstructor(meter)
        extractor, tasks = extractor or backed, tasks or backed
    if extractor is None or tasks is None:
        raise DreamLabError("PROVIDER_UNAVAILABLE", "the model builder needs a provider or Python adapters",
                            stage="construct", remedy="Pass --provider FILE.")
    pool, diagnostics = resolve(prefix, extractor.extract(prefix), options)
    by_id = {m.id: m for m in pool}
    raw = tasks.propose(CandidateView(tuple((m.id, m.text) for m in pool), options.domain)).tasks if pool else ()
    cap("tasks", len(raw), options.max_tasks)
    proposals: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    seen_text: dict[str, str] = {}
    seen_binding: dict[str, str] = {}
    variants: list[dict[str, str]] = []
    for number, body in enumerate(raw, 1):
        tid = f"q{number:02d}"
        proposal, verdict = verify_proposal(body, by_id, prefix)
        codes = list(verdict.codes)
        if proposal is not None and not codes:
            text, sig = normalized_request(proposal.request), binding_signature(proposal)
            twin = seen_text.get(text) or seen_binding.get(sig)
            if twin:
                codes.append("DUPLICATE_TASK")
                variants.append({"canonical": twin, "variant": tid, "request": proposal.request})
            else:
                seen_text[text] = seen_binding[sig] = tid
        request = proposal.request if proposal else ""
        proposals.append({"id": tid, "request": request, "request_digest": text_digest(request),
                          "supports": [list(s) for s in verdict.supports], "codes": codes,
                          "decision": "reject" if codes else "accept", "notes": list(verdict.notes)})
        if not codes and proposal is not None:
            accepted.append(_accept(tid, proposal, verdict))
    diagnostics["paraphrase_variants"] = [{"canonical": v["canonical"], "variant": v["variant"]} for v in variants]
    extra: dict[str, Any] = {"prompt_digests": PROMPT_DIGESTS}
    if meter:
        usage = meter.usage()
        extra.update(construction_calls=usage["calls"], construction_usage=usage,
                     provider={"config_digest": meter.provider.digest, "model": meter.provider.config.model,
                               "revisions": sorted({r.model_revision for r in meter.responses if r.model_revision})})
        diagnostics["construction"] = usage
    return assemble(prefix, pool, accepted, proposals, budget, options, builder=BUILDER,
                    method="model_quote_resolved_verbatim", diagnostics=diagnostics, extra_meta=extra)


def _accept(tid: str, p: Any, verdict: Verdict) -> dict[str, Any]:
    return {"task": {"id": tid, "request": p.request, "fields": dict(p.fields), "data": {}},
            "key": {"answer": verdict.answer, "supports": [list(s) for s in verdict.supports],
                    "derivation": {"rule": BUILDER, "fields": {k: b.dump() for k, b in p.bindings.items()}}},
            "origin": "generated_model", "verification": "span_verified"}
