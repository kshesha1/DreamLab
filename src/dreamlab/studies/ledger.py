"""Study 01 ledger: trusted key builder, counterfactual twins and an evidence-only reader."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..readers.base import ReaderResult, ReaderView
from ..schema.canonical import canonical_text

ROWS = [
    {"month": m, "run": r, "account": a, "org": o, "amount": v} for m, r, a, o, v in (
        ("May", 12, "X7", "N1", 8500), ("May", 12, "Q5", "N1", 9100), ("May", 12, "Z2", "T9", 1200),
        ("May", 13, "K8", "N1", 6400), ("Jun", 18, "A17", "N1", 12500), ("Jun", 18, "B03", "T9", 7500),
        ("Jun", 19, "A17", "N1", 15000), ("Jun", 19, "B03", "T9", 7500), ("Jun", 19, "C55", "N2", 9900))
]
BASE: dict[str, Any] = {"A": 18, "B": "cents", "C": "T9", "D": 12, "E": "X7", "F": "FIN-42", "G": "R4",
                        "H": "client_key"}
TWINS: dict[str, Any] = {"A": 19, "B": "whole dollars", "C": "N7", "D": 13, "E": "Q5", "F": "FIN-52", "G": "R9",
                         "H": "account_key"}
TEMPLATES = {
    "A": "The signed June run is {}.", "B": "The ledger stores balances in {}.",
    "C": "Exclude test organization {} from the eligible account count.", "D": "The signed May run is {}.",
    "E": "The account now called A17 was {} in May.", "F": "The June approval ticket is {}.",
    "G": "Send exception extracts to queue {}.", "H": "Remove the {} field from exception extracts."}
REQUESTS = {
    "P1": "Give the signed June balance in dollars.", "P2": "Count eligible accounts for the June close.",
    "R1": "Compare row counts for the signed May and June runs.",
    "R2": "Identify the May run and the former ID of A17.",
    "T1": "Cite the June run and its approval ticket.",
    "T2": "Identify the destination and field to remove for an exception extract."}
PARAPHRASES = {
    "P1": "What was our finalized June gross balance in USD?",
    "P2": "How many accounts qualified at the end of June?",
    "R1": "How did the number of records change between the two approved month ends, May and June?",
    "R2": "For A17, give its previous identifier and the approved May snapshot number.",
    "T1": "Which snapshot and authorization reference support the June close?",
    "T2": "Where should I route the exceptions file, and which column must I strip first?"}
SUPPORTS = {"P1": "AB", "P2": "AC", "R1": "AD", "R2": "DE", "T1": "AF", "T2": "GH"}
FAMILY = {"P1": "publish", "P2": "publish", "R1": "reconcile", "R2": "reconcile", "T1": "audit", "T2": "audit"}
LAWS = {
    "mixed": ("3/10", "3/20", "3/10", "3/20", "1/15", "1/30"),
    "publish_heavy": ("8/15", "4/15", "1/15", "1/30", "1/15", "1/30"),
    "reconcile_heavy": ("1/15", "1/30", "8/15", "4/15", "1/15", "1/30")}
INSTRUCTIONS = {
    "P1": "Sum the amount of every row on the signed June run, then convert to dollars.",
    "P2": "Count distinct eligible accounts on the signed June run.",
    "R1": "Report raw row counts for each signed run and change as June minus May."}


def answers(facts: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Trusted keys computed from facts and public rows."""
    june = [r for r in ROWS if r["month"] == "Jun" and r["run"] == facts["A"]]
    may = [r for r in ROWS if r["month"] == "May" and r["run"] == facts["D"]]
    scale = {"cents": 100, "whole dollars": 1}[facts["B"]]
    return {
        "P1": {"june_run": facts["A"], "dollars": sum(int(str(r["amount"])) for r in june) / scale},
        "P2": {"june_run": facts["A"], "eligible_count": len({r["account"] for r in june if r["org"] != facts["C"]})},
        "R1": {"may_run": facts["D"], "june_run": facts["A"], "may_count": len(may), "june_count": len(june),
               "change": len(june) - len(may)},
        "R2": {"may_run": facts["D"], "old_id": facts["E"]},
        "T1": {"june_run": facts["A"], "ticket": facts["F"]},
        "T2": {"queue": facts["G"], "redact": facts["H"]}}


def _kind(value: Any) -> str:
    return "int" if isinstance(value, int) else "number" if isinstance(value, float) else "str"


def build_case(*, twin: str | None = None, paraphrase: bool = False) -> dict[str, Any]:
    facts = dict(BASE)
    if twin:
        facts[twin] = TWINS[twin]
    keys = answers(facts)
    requests = PARAPHRASES if paraphrase else REQUESTS
    tasks = []
    for tid, request in requests.items():
        task: dict[str, Any] = {"id": tid, "request": request,
                                "fields": {f: _kind(v) for f, v in keys[tid].items()},
                                "data": {"ledger": ROWS} if tid in INSTRUCTIONS else {}}
        if tid in INSTRUCTIONS:
            task["instructions"] = INSTRUCTIONS[tid]
        tasks.append(task)
    private = {t: {"answer": a, "supports": [list(SUPPORTS[t])],
                   **({"tolerances": {"dollars": "0.00000001"}} if t == "P1" else {})} for t, a in keys.items()}
    name = "ledger" + (f"-twin-{twin}" if twin else "") + ("-reworded" if paraphrase else "")
    return {
        "schema": "dreamlab.case/1", "case_id": name, "group_id": "ledger-base", "split": "dev",
        "session": "ledger", "through": "e08",
        "events": [{"id": f"e{i:02d}", "seq": i, "role": "user", "text": TEMPLATES[m].format(facts[m])}
                   for i, m in enumerate(TEMPLATES, 1)],
        "memories": [{"id": m, "event": f"e{i:02d}", "cost": 1} for i, m in enumerate(TEMPLATES, 1)],
        "budget": {"unit": "items", "mode": "exact", "limit": 3},
        "tasks": tasks,
        "private": {"keys": private, "laws": [
            {"id": k, "origin": "authored", "weights": dict(zip(REQUESTS, v, strict=True))}
            for k, v in LAWS.items()]},
        "extensions": {"families": FAMILY}}


_PATTERNS = {
    "A": r"The signed June run is (\d+)\.", "B": r"The ledger stores balances in (cents|whole dollars)\.",
    "C": r"Exclude test organization (\S+) from the eligible account count\.",
    "D": r"The signed May run is (\d+)\.", "E": r"The account now called A17 was (\S+) in May\.",
    "F": r"The June approval ticket is (\S+)\.", "G": r"Send exception extracts to queue (\S+)\.",
    "H": r"Remove the (\S+) field from exception extracts\."}


class LedgerReader:
    """Deterministic program that computes each requested field from visible sentences and public rows."""

    def answer(self, view: ReaderView, *, seed: int) -> ReaderResult:
        seen: dict[str, str] = {}
        for text in view.evidence:
            for name, pattern in _PATTERNS.items():
                if match := re.fullmatch(pattern, text):
                    seen[name] = match[1]
        rows = view.data.get("ledger", [])
        june = [r for r in rows if "A" in seen and r["month"] == "Jun" and r["run"] == int(seen["A"])]
        may = [r for r in rows if "D" in seen and r["month"] == "May" and r["run"] == int(seen["D"])]
        out: dict[str, Any] = dict.fromkeys(view.fields)
        known: dict[str, Any] = {"old_id": seen.get("E"), "ticket": seen.get("F"), "queue": seen.get("G"),
                                 "redact": seen.get("H")}
        if "A" in seen:
            known.update(june_run=int(seen["A"]), june_count=len(june))
            if "B" in seen:
                known["dollars"] = sum(r["amount"] for r in june) / (100 if seen["B"] == "cents" else 1)
            if "C" in seen:
                known["eligible_count"] = len({r["account"] for r in june if r["org"] != seen["C"]})
        if "D" in seen:
            known.update(may_run=int(seen["D"]), may_count=len(may))
            if "A" in seen:
                known["change"] = len(june) - len(may)
        out.update({f: known.get(f) for f in view.fields})
        return ReaderResult(canonical_text(out))
