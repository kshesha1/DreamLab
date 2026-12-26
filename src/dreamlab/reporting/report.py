"""Plain-language Markdown report. IDs and arithmetic only; no trace text."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from typing import Any

from ..analysis.games import EMPTY
from ..analysis.pipeline import Analysis

EVIDENCE = {
    "analytic_coverage": "modeled evidence sufficiency, not reader performance",
    "deterministic_reader": "answers from one specific deterministic program",
    "adapter_reader": "answers from one registered adapter",
    "recorded_reader": "replayed answers recorded earlier, not a live evaluation",
    "synthetic_reader": "SYNTHETIC scripted answers, not model performance",
    "model_reader": "measured answers from one model configuration"}


def esc(text: Any) -> str:
    out = str(text).replace("\\", "\\\\").replace("\n", " ")
    for c in "|*`<>[]#":
        out = out.replace(c, "\\" + c)
    return out


def braces(s: Sequence[str]) -> str:
    return "{" + ", ".join(esc(m) for m in s) + "}" if s else "{} (empty)"


def pct(x: Fraction | None, exact: bool = True) -> str:
    if x is None:
        return "unavailable"
    value = f"{float(x) * 100:.1f}%"
    return f"{value} ({x})" if exact and x.denominator not in (1,) else value


def sets(rows: Sequence[Sequence[str]], limit: int = 4) -> str:
    shown = ", ".join(braces(s) for s in rows[:limit])
    return shown + (f" and {len(rows) - limit} more tied sets" if len(rows) > limit else "")


def _pick(rows: list[dict[str, Any]], **want: Any) -> list[dict[str, Any]]:
    return [r for r in rows if all(r.get(k) == v for k, v in want.items())]


def markdown(a: Analysis) -> str:
    t = a.table
    meta = t.meta
    family = t.family
    manifest = a.run.manifest
    levels = {x["verification"] for x in meta["tasks"].values()}
    origins = sorted({x["origin"] for x in meta["tasks"].values()})
    law = a.laws[0]
    arms = list(t.arms.values())
    out: list[str] = [f"# DreamLab report: {esc(meta['case_id'])}", ""]
    if a.synthetic:
        out += ["> **SYNTHETIC EXAMPLE.** The conversation, requests and answers were made up to demonstrate the software. "
                "Nothing here measures a real user or a language model.", ""]
    if a.partial:
        out += ["> **PARTIAL RUN.** Exploratory available-case output. Missing cells are listed as missing, not zero.", ""]
    if "span_verified" in levels:
        out += ["> **PROVISIONAL TASKS.** A model proposed these questions. Values were found in the source, but nobody "
                "certified what the questions mean or that the evidence labels are right.", ""]
    if meta["single_task"]:
        out += ["> **SINGLE TASK.** Diagnostic only. Claims about alternative futures are disabled.", ""]

    counts = manifest["accounting"]
    out += ["## 1. What ran", "",
            f"- One frozen history, {len(t.ids)} candidate memories and {len(t.tasks)} possible next requests. "
            f"Task origin: {', '.join(origins)}. Verification: {', '.join(sorted(levels))}.",
            f"- Budget: {meta['budget']['mode'].replace('_', ' ')} {meta['budget']['limit']} {meta['budget']['unit']}. "
            f"Intervention mode `{family['mode']}`: {len(t.decisions)} decisions and "
            f"{len(t.union) - len(set(t.decisions) & set(t.union))} diagnostic sets.",
            f"- {counts['logical_observations']} logical observations: {counts['analytic_cells']} calculated, "
            f"{counts['independent_observations']} independent reader observations, "
            f"{counts['shared_observations']} reuses of identical deterministic input, "
            f"{counts['external_calls']} external calls."]
    out += [f"- Workload `{esc(w.id)}` is **{w.origin}**: "
            + ", ".join(f"{esc(q)} {p}" for q, p in w.weights.items())
            + ("." if w.origin == "empirical" else ". It is not an observed frequency.") for w in a.laws]
    out += ["", "| Arm | Reader | Recovery | Evidence type |", "| --- | --- | --- | --- |"]
    out += [f"| {esc(x.id)} | {esc(x.reader)} | {esc(x.recovery['kind'])}"
            + (f" (reliability {x.recovery['rho']})" if "rho" in x.recovery else "")
            + f" | {EVIDENCE[x.evidence_type]} |" for x in arms]

    out += ["", "## 2. What should occupy the slots under these assumptions?", "",
            "`Best` is the best fixed choice before the request is known. `After reveal` picks a set per task and is a "
            "benchmark, not a policy. `Empty` starts with nothing and keeps the same recovery.", "",
            "| Arm | Workload | Best set or ties | Best | After reveal | Commitment gap | Empty | Estimate |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in _pick(a.tables["frontier"], row_type="arm"):
        ex = t.exact(r["arm"])
        if r["status"] != "complete":
            out.append(f"| {esc(r['arm'])} | {esc(r['law'])} | unavailable ({r['status']}) | | | | | |")
            continue
        out.append(f"| {esc(r['arm'])} | {esc(r['law'])} | {sets(r['winners'])} | {pct(r['B'], ex)} | {pct(r['W'], ex)} | "
                   f"{pct(r['commitment_gap'], ex)} | {pct(r['E'], ex)} | {r['label'].replace('_', ' ')} |")
    supplied = _pick(a.tables["frontier"], row_type="supplied")
    out.append("")
    if supplied:
        out += [f"- Supplied set `{esc(r['supplied_name'])}` {braces(r['supplied'])} under {esc(r['arm'])}/{esc(r['law'])}: "
                f"{pct(r['P'])}, selection gap {pct(r['selection_gap'])}." for r in supplied]
    else:
        out.append("- No original decision was supplied, so the selection opportunity gap is unavailable.")
    for r in _pick(a.tables["frontier"], row_type="cross_fit"):
        out.append(f"- Held-out selection for {esc(r['arm'])}/{esc(r['law'])}: {pct(r['B'], False)} for the chosen fixed "
                   f"set, gap {pct(r['commitment_gap'], False)}. This scores the selection procedure and can be negative.")
    points = [r for r in a.tables["frontier"] if r["row_type"].startswith("envelope") and r["law"] == law.id]
    if points:
        out += ["", f"Exact winners as one ideal lookup improves (workload `{esc(law.id)}`):", "",
                "| Reliability | Winning sets | Best value |", "| --- | --- | --- |"]
        out += [f"| {r['rho_low']} | {sets(r['winners'])} | {r['B']} |" if r["rho_low"] == r["rho_high"] else
                f"| between {r['rho_low']} and {r['rho_high']} | {sets(r['winners'])} | {r['B']} to {r['B_high']} |"
                for r in points]

    out += ["", "## 3. Why?", ""] + _why(a, law.id)
    out += ["", "## 4. What changed when search was allowed?", ""] + _search(a, law.id)
    out += ["", "## 5. Where might this be misleading?", ""] + _limits(a)
    out += ["", "## 6. How to reproduce", "",
            f"- Case semantic digest `{meta['semantic_digest']}`", f"- Plan digest `{a.run.plan.digest}`",
            f"- Results seal `{manifest['seal_digest'] or 'not sealed'}`", f"- Analysis `{a.id}`",
            f"- DreamLab {manifest['environment']['dreamlab']}, Python {manifest['environment']['python']}, SQLite "
            f"{manifest['environment']['sqlite']}", "", "```bash",
            "dreamlab run CASE_DIR --design DESIGN.json --out NEW_RUN", "dreamlab report NEW_RUN",
            "dreamlab explain NEW_RUN --set IDS --law LAW --arm ARM", "```", "",
            "Tables in this folder: " + ", ".join(f"[{n}](./{n})" for n in (
                "cells.csv", "sets.csv", "marginals.csv", "swaps.csv", "shapley.csv", "interactions.csv",
                "budget_marginals.csv", "recovery.csv", "frontier.csv", "sensitivity.csv", "lineage.jsonl")) + ".",
            "Rows with a `lineage_key` resolve in `lineage.jsonl` to operands and coefficients."]
    return "\n".join(out) + "\n"


def _why(a: Analysis, law: str) -> list[str]:
    t = a.table
    arm = next((x for x in t.arms if a.estimate_label(x) != "best_evaluated"), next(iter(t.arms)))
    ex = t.exact(arm)
    front = _pick(a.tables["frontier"], row_type="arm", arm=arm, law=law)
    if not front or front[0]["status"] != "complete":
        return ["- Unavailable: the decision table for this workload is incomplete."]
    best = front[0]["first_winner"]
    key = frozenset(best)
    out: list[str] = []
    others = [s for s in t.decisions if s != key]
    v = a.games[arm, law]
    if others:
        rival = max(others, key=lambda s: v[s])
        rows = []
        for q in t.tasks:
            g = t.game(arm, q)
            rows.append(f"| {esc(q)} | {a.law_map[law][q]} | {pct(g[key], ex)} | {pct(g[rival], ex)} | "
                        f"{pct(a.law_map[law][q] * (g[key] - g[rival]), ex)} |")
        out += [f"{braces(best)} against the next evaluated choice {braces(t.order(rival))} under `{esc(arm)}`:", "",
                f"| Task | Mass | {braces(best)} | {braces(t.order(rival))} | Weighted difference |",
                "| --- | --- | --- | --- | --- |", *rows, "",
                "The two sets tie: gains and losses cancel." if v[key] == v[rival] else
                f"The rows sum to {pct(v[key] - v[rival], ex)}.", ""]
    credit = _pick(a.tables.get("shapley", []), arm=arm, law=law, target=best, status="complete")
    if credit:
        out.append(f"- Local Shapley credit within {braces(best)}, from a baseline of {pct(credit[0]['baseline'], ex)}: "
                   + ", ".join(f"{esc(r['player'])} {pct(r['credit'], ex)}" for r in credit)
                   + ". This divides the credit inside this set. It does not rank candidates for selection.")
    else:
        out.append("- Attribution unavailable: the required subset controls were not measured.")
    raw = [r for r in a.tables.get("interactions", []) if r["index"] == "second_difference" and r["arm"] == arm
           and r["law"] == law and r["value"] is not None]
    for word, chosen in (("Strongest positive", max(raw, key=lambda r: r["value"], default=None)),
                         ("Strongest negative", min(raw, key=lambda r: r["value"], default=None))):
        if chosen and (chosen["value"] > 0) == word.endswith("positive") and chosen["value"] != 0:
            meaning = "each adds more when the other is present" if chosen["value"] > 0 else \
                "each adds less when the other is present"
            out.append(f"- {word} interaction: {' + '.join(map(esc, chosen['pair']))} on background "
                       f"{braces(chosen['background'])}, {pct(chosen['value'], ex)}; {meaning}.")
        else:
            out.append(f"- {word} interaction: none observed.")
    signs = _sign_change(a)
    if signs:
        out.append(signs)
    pairs = _pick(a.tables.get("sensitivity", []), row_type="law_pair", arm=arm)
    if pairs:
        r = max(pairs, key=lambda x: x["flip"])
        out.append(f"- Contrasting workloads `{esc(r['law_left'])}` and `{esc(r['law_right'])}`: {r['flip']} of {r['swaps']} "
                   f"one-for-one swaps reverse. Best sets: {sets(r['winners_left'], 2)} versus {sets(r['winners_right'], 2)}.")
    gain = _pick(a.tables.get("sensitivity", []), row_type="adaptation", arm=arm)
    if gain:
        out.append(f"- Knowing the workload in advance is worth {pct(gain[0]['gain'], ex)} under "
                   f"{gain[0]['mix_origin'].replace('_', ' ')} workload weights.")
    elif not t.meta["single_task"]:
        out.append("- Only one workload was analyzed, so there is no workload contrast. Use `dreamlab reweight`.")
    return out


def _sign_change(a: Analysis) -> str | None:
    """A pair whose interaction reverses once recovery is allowed, which explains many changed winners."""
    by: dict[Any, dict[str, Fraction]] = {}
    for r in a.tables.get("interactions", []):
        if r["index"] == "second_difference" and r["task"] and r["value"] is not None:
            by.setdefault((r["task"], tuple(r["pair"]), tuple(r["background"])), {})[r["arm"]] = r["value"]
    for (q, pair, bg), values in by.items():
        up = next((n for n, x in values.items() if x > 0), None)
        down = next((n for n, x in values.items() if x < 0), None)
        if up and down:
            return (f"- Recovery changes how {esc(pair[0])} and {esc(pair[1])} work together on {esc(q)} (background "
                    f"{braces(bg)}): interaction {values[up]} under `{esc(up)}` but {values[down]} under `{esc(down)}`. "
                    "Needed together at first, they become replaceable once one can be looked up.")
    return None


def _search(a: Analysis, law: str) -> list[str]:
    from .writers import lookup_summary
    t = a.table
    rows = a.tables.get("recovery", [])
    out: list[str] = []
    looked = lookup_summary(a)
    for x in looked:
        if x["one_missing_denominator"]:
            out.append(f"- `{esc(x['arm'])}`: search completed the evidence in {x['one_missing_completed']} of "
                       f"{x['one_missing_denominator']} trials that started exactly one fact short. {x['searches']} searches, "
                       f"{x['empty_results']} empty, {x['sets_with_evictions']} trials lost a preloaded fact.")
        elif x["one_missing_denominator"] is None:
            out.append(f"- `{esc(x['arm'])}`: {x['searches']} searches, {x['empty_results']} empty. Lookup success is "
                       "unavailable because support labels are not certified.")
    real = [r for r in rows if r.get("task") and r.get("rescue") is not None and r["status"] == "complete"]
    n = len(real)
    if real:
        rescue = next((r for r in real if r["rescue"] and r["eligible"]
                       and r["comparison"] == "same_preload_with_recovery"),
                      next((r for r in real if r["rescue"]), None))
        harm = next((r for r in real if r["harm"] and r["eligible"]), next((r for r in real if r["harm"]), None))
        for word, r in (("rescue", rescue), ("harm", harm)):
            if r is None:
                out.append(f"- Search {word}: none observed in {n} matched task comparisons.")
            else:
                total = sum(bool(x[word]) for x in real)
                added, dropped = (braces(r[k]) if r[k] else "nothing" for k in ("admitted", "evicted"))
                out.append(f"- Search {word} example ({total} of {n} matched task comparisons): from {braces(r['set'])} on "
                           f"{esc(r['task'])}, `{esc(r['treatment_arm'])}` admitted {added}, dropped {dropped} and delivered "
                           f"{braces(r['final'])}; score {pct(r['baseline_score'])} to {pct(r['treatment_score'])}.")
    weighted = [r for r in rows if r.get("law") == law and r["eligible"] and r["status"] == "complete"]
    seen: set[tuple[str, str]] = set()
    if weighted:
        out += ["", "| Baseline | Treatment | Comparison | Largest gain | Largest loss |", "| --- | --- | --- | --- | --- |"]
        for r in weighted:
            k = (r["baseline_arm"], r["treatment_arm"])
            if k in seen:
                continue
            seen.add(k)
            mine = [x for x in weighted if (x["baseline_arm"], x["treatment_arm"]) == k]
            up, down = max(mine, key=lambda x: x["difference"]), min(mine, key=lambda x: x["difference"])
            out.append(f"| {esc(k[0])} | {esc(k[1])} | {r['comparison'].replace('_', ' ')} | "
                       + (f"{braces(up['set'])} +{pct(up['difference'])}" if up["difference"] > 0 else "none observed")
                       + " | " + (f"{braces(down['set'])} {pct(down['difference'])}" if down["difference"] < 0 else
                                  "none observed") + " |")
    if not looked and not weighted:
        out.append("- No recovery comparison was measured.")
    c, k = a.run.manifest["accounting"], t.meta["construction"]
    unknown = c["unknown_cost_attempts"]
    out += ["", f"- Costs, kept separate from accuracy: construction {k['calls']} calls once per case; retrieval "
            f"{c['retrieval_calls']} local searches; reader {c['reader_attempts']} attempts, {c['external_calls']} external, "
            f"charged at most ${c['charged_cost_usd_upper_bound']}"
            + (f"; {unknown} calls have unknown actual cost." if unknown else ".")]
    return out


def _limits(a: Analysis) -> list[str]:
    t = a.table
    meta = t.meta
    arms = list(t.arms.values())
    out = ["- One history is one independent unit, however many cells it has. No population interval is reported.",
           "- The workload weights are assumptions unless marked empirical. Rankings can change under other weights."]
    generated = sorted({x["origin"] for x in meta["tasks"].values()} - {"authored", "observed"})
    if generated:
        out.append(f"- Tasks were built automatically ({', '.join(generated)}). They test possible requests and say nothing "
                   "about how often a real user would ask them.")
    if any(x.evidence_type == "analytic_coverage" for x in arms):
        out.append("- Coverage arms check declared evidence labels. Having the evidence does not prove a reader uses it.")
    if any(x.recovery["kind"].startswith("ideal") for x in arms):
        out.append("- Ideal recovery knows what is missing. Its reliability is a parameter, not a search-engine measurement.")
    if any(x.recovery["kind"].startswith("lexical") for x in arms):
        out.append("- Lexical search is an English keyword baseline. Rewording requests can change its hits.")
    if not any(x.evidence_type == "model_reader" for x in arms):
        out.append("- No live language model was evaluated in this run.")
    if any(x.evidence_type == "synthetic_reader" for x in arms):
        out.append("- Scripted answers exercised the software. Their scores say nothing about any model.")
    if any(x.evidence_type == "adapter_reader" for x in arms):
        out.append("- A registered adapter answered. DreamLab cannot check whether it calls a language model.")
    behaviors = [x for x in arms if x.score_kind == "graded_behavior"]
    for x in behaviors:
        empty = [t.cell(x.id, EMPTY, q) for q in t.tasks]
        known = [c.mean for c in empty if c is not None and c.mean is not None]
        if len(known) == len(t.tasks):
            mean = sum(known, Fraction(0)) / len(known)
            note = " The task may be solvable without memory." if mean > Fraction(1, 2) and \
                x.recovery["kind"] == "none" else ""
            out.append(f"- Empty-preload control for `{esc(x.id)}`: {pct(mean)} averaged equally over tasks.{note}")
        else:
            out.append(f"- Empty-preload control for `{esc(x.id)}`: not measured.")
        out.append(f"- Display order for `{esc(x.id)}`: " + (
            f"{x.blocks} balanced blocks; subsets can keep residual position imbalance." if x.blocks > 1 else
            "source order only, so order sensitivity was not measured."))
        statuses: dict[str, int] = {}
        for (n, _, _), c in t.cells.items():
            if n == x.id:
                for k, z in c.statuses.items():
                    statuses[k] = statuses.get(k, 0) + z
        out.append(f"- Outcomes for `{esc(x.id)}`: " + ", ".join(f"{z} {k}" for k, z in sorted(statuses.items())) + ".")
    for r in _pick(a.tables["frontier"], row_type="arm"):
        if r["status"] == "complete" and r["B"] == 1 and r["E"] == 1:
            out.append(f"- Ceiling: `{esc(r['arm'])}` under `{esc(r['law'])}` is perfect even with nothing preloaded.")
    bad = {k: v for k, v in a.run.manifest["counts"].items() if k != "complete"}
    out.append("- Unresolved trials: " + (", ".join(f"{v} {k}" for k, v in bad.items()) if bad else "none") + ".")
    if meta["construction"]["exclusions"]:
        out.append(f"- Construction excluded {meta['construction']['exclusions']} proposed tasks. See the case diagnostics.")
    out += [f"- {esc(w)}" for w in a.warnings]
    return out
