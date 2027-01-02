"""Measure memory salience. Start with dreamlab measure for the offline LoCoMo pilot."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from . import api
from .construct.draft import Draft, case_from_draft
from .errors import DreamLabError
from .freeze import check_case, load_frozen
from .ingest.trace import load_redaction
from .providers.core import open_provider
from .readers.base import Registry, default_registry
from .recovery.lexical import fts5_available
from .schema.canonical import read_json, write_json
from .schema.records import CASE_SCHEMA, DRAFT_SCHEMA, Budget, Case, parse_record
from .version import __version__

Handler = Callable[[argparse.Namespace], "tuple[Any, str]"]


def _progress(message: str) -> None:
    print(message, file=sys.stderr)


def _registry(args: argparse.Namespace) -> Registry:
    registry = default_registry()
    for item in getattr(args, "provider", None) or []:
        name, sep, file = item.partition("=")
        if not sep:
            raise DreamLabError("SCHEMA_INVALID", "expected --provider NAME=FILE", stage="cli")
        registry.add_provider(name, open_provider(Path(file), allow_remote=args.allow_remote))
    return registry


def _budget(text: str) -> Budget:
    """`2`, `items:exact:2`, `items:at_most:3` or `cost:at_most:10`."""
    parts = text.split(":")
    if len(parts) == 1:
        parts = ["items", "exact", *parts]
    if len(parts) != 3 or not parts[2].isdecimal():
        raise DreamLabError("SCHEMA_INVALID", "budget must be N or UNIT:MODE:N", stage="cli")
    return parse_record(Budget, {"unit": parts[0], "mode": parts[1], "limit": int(parts[2])}, stage="cli")


def cmd_measure(args: argparse.Namespace) -> tuple[Any, str]:
    from .studies import locomo

    result = locomo.measure(args.data or locomo.SAMPLE, args.sample, args.sessions, args.budget)
    return result, locomo.summary(result)


def cmd_index(args: argparse.Namespace) -> tuple[Any, str]:
    from .studies.study_02 import MemoryIndex

    with MemoryIndex(args.data, args.sample, through=args.sessions) as history:
        matches = []
        if args.turn is not None:
            matches = [history.get_turn(args.turn)]
        elif args.search is not None:
            matches = history.search(args.search)
        result = {
            "sample": history.conversation_id, "as_of": history.as_of, "checkpoint_id": history.checkpoint_id,
            "sessions": [s.dump() for s in history.sessions], "turns": len(history.turns),
            "matches": [dict(t.dump(), key=t.key) for t in matches],
        }
        lines = [f"{history.conversation_id} | {len(history.sessions)} sessions | {len(history.turns)} candidate memories",
                 f"Through {history.as_of}"]
        lines.extend(f"{t.key}  {t.line}" for t in matches)
        if args.search is not None and not matches:
            lines.append("No matches in these sessions.")
        return result, "\n".join(lines)


def cmd_doctor(args: argparse.Namespace) -> tuple[Any, str]:
    registry = _registry(args)
    fts = fts5_available()
    info = {"dreamlab": __version__, "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
            "fts5": fts, "readers": ["coverage", "model", *sorted(registry.readers)],
            "providers": {n: {"transport": p.config.transport, "external": p.external,
                              "scope": list(p.config.scope), "credential_configured": bool(p.config.credential_env)}
                          for n, p in registry.providers.items()}}
    lines = [f"DreamLab {__version__} on Python {info['python']}", f"SQLite {sqlite3.sqlite_version}, FTS5 "
             + ("available" if fts else "MISSING (lexical arms will fail, coverage arms still work)"),
             "Readers: " + ", ".join(info["readers"])]  # type: ignore[arg-type]
    lines += [f"Provider {n}: {v['transport']}, external={v['external']}"
              for n, v in info["providers"].items()]  # type: ignore[attr-defined]
    return info, "\n".join(lines)


def cmd_validate(args: argparse.Namespace) -> tuple[Any, str]:
    path = Path(args.case)
    if path.is_dir() or path.name == "manifest.json":
        frozen = load_frozen(path)
        info = {"kind": "frozen", "valid": True, "capabilities": frozen.manifest["capabilities"],
                "validation_status": frozen.manifest["validation_status"], "issues": []}
        return info, f"Frozen case is intact. Supported: {', '.join(info['capabilities'])}"
    body = read_json(path, stage="validate")
    schema = body.get("schema") if isinstance(body, dict) else None
    if schema == DRAFT_SCHEMA:
        case = case_from_draft(Draft(body), accept_provisional=args.accept_provisional)
        kind = "draft"
    elif schema == CASE_SCHEMA:
        case, kind = parse_record(Case, body, stage="validate"), "case"
    else:
        raise DreamLabError("SCHEMA_INVALID", "unsupported or missing schema version", stage="validate")
    issues = check_case(case)
    if issues:
        raise DreamLabError(issues[0]["code"], f"{len(issues)} validation failure(s)", stage="validate",
                            details=issues, object_id=issues[0]["object_id"], remedy="Correct the listed records.")
    capabilities = api.freeze(case).manifest["capabilities"]
    return ({"kind": kind, "valid": True, "issues": [], "capabilities": capabilities},
            f"Valid {kind}. Supported: {', '.join(capabilities)}")


def cmd_from_trace(args: argparse.Namespace) -> tuple[Any, str]:
    out = Path(args.out)
    provider = None
    if args.builder == "model":
        if not args.provider:
            raise DreamLabError("PROVIDER_UNAVAILABLE", "the model builder needs --provider FILE", stage="construct")
        provider = open_provider(Path(args.provider[-1].partition("=")[2] or args.provider[-1]),
                                 allow_remote=args.allow_remote)
    roles = dict(item.split("=", 1) for item in args.role_map or [])
    draft = api.from_trace(
        Path(args.source), session=args.session, through=args.through, builder=args.builder,
        budget=_budget(args.budget), provider=provider, role_map=roles,
        redaction=load_redaction(Path(args.redact)) if args.redact else (), case_id=args.case_id,
        group_id=args.group_id, split=args.split, max_candidates=args.max_candidates, max_tasks=args.max_tasks,
        single_task=args.single_task, duplicates=args.duplicates, trust_assistant=args.trust_assistant,
        subjects=tuple(args.subjects.split(",")) if args.subjects else (),
        domain=Path(args.domain).read_text("utf-8") if args.domain else None)
    if (out / "draft.json").exists() and read_json(out / "draft.json") != draft.data:
        raise DreamLabError("DESTINATION_CONFLICT", "destination already holds a different draft", stage="construct",
                            object_id=out.name, remedy="Choose a new output directory.")
    draft.write(out)
    tasks = draft.diagnostics["tasks"]
    text = [f"Draft: {tasks['accepted']} of {tasks['proposed']} proposed futures verified, "
            f"{len(draft.data['case']['memories'])} candidate memories.",
            f"Source coverage: {draft.diagnostics['source_coverage']['events_with_candidates']} of "
            f"{draft.diagnostics['source_coverage']['events_in_prefix']} events produced candidates."]
    if draft.diagnostics.get("conflicts"):
        text.append(f"Quarantined {len(draft.diagnostics['conflicts'])} field(s) with conflicting values. "
                    "See diagnostics.json.")
    info: dict[str, Any] = {"status": draft.status, "reasons": draft.reasons, "frozen": False,
                            "diagnostics": draft.diagnostics}
    if args.draft_only:
        return info, "\n".join([*text, "Draft only. Nothing was frozen."])
    if draft.reasons:
        raise DreamLabError(draft.reasons[-1], "the draft needs review before it can run", stage="construct",
                            object_id=out.name, details={"reasons": draft.reasons, "tasks": tasks},
                            remedy="See draft.json and diagnostics.json.")
    frozen = api.freeze(draft, out=out, accept_provisional=args.accept_provisional)
    info.update(frozen=True, semantic_digest=frozen.semantic_digest,
                validation_status=frozen.manifest["validation_status"])
    if draft.provisional:
        text.append("PROVISIONAL: question meaning and evidence labels were not certified.")
    text.append("Workload weights are assumed uniform. They are not observed frequencies.")
    return info, "\n".join([*text, f"Frozen {frozen.semantic_digest[:12]} in {out.name}"])


def cmd_freeze(args: argparse.Namespace) -> tuple[Any, str]:
    frozen = api.freeze(Path(args.case), out=Path(args.out), accept_provisional=args.accept_provisional)
    info = {"case_id": frozen.case.case_id, "semantic_digest": frozen.semantic_digest,
            "validation_status": frozen.manifest["validation_status"], "warnings": list(frozen.metadata.warnings)}
    return info, "\n".join([f"Frozen {frozen.case.case_id} ({frozen.semantic_digest[:12]})",
                            *(f"warning: {w}" for w in frozen.metadata.warnings)])


def _planned(args: argparse.Namespace) -> tuple[Any, Registry]:
    from .design.plan import tighten
    registry = _registry(args)
    design = tighten(api.load_design(Path(args.design)), args.max_cells, args.max_remote_calls, args.max_cost_usd)
    if getattr(args, "retain_content", False):
        design = design.model_copy(update={"retain_content": True})
    return api.plan(api.load_case(Path(args.case)), design, adapters=registry), registry


def plan_text(summary: dict[str, Any]) -> str:
    c = summary["counts"]
    lines = [f"Case {summary['case']} ({summary['split']}), budget {summary['budget']['mode']} "
             f"{summary['budget']['limit']} {summary['budget']['unit']}, mode {summary['mode']}",
             f"Sets: {c['decisions']} decisions + {c['diagnostics']} diagnostics = {c['distinct_sets']}; "
             f"tasks: {c['tasks']}",
             f"Logical observations: {c['logical_observations']} ({c['analytic']} analytic, "
             f"{c['reader_calls']} reader cells, {c['retrieval_calls']} searches)",
             f"External calls upper bound: {c['external_calls_upper_bound']}; cost upper bound: "
             f"{'unknown' if c['cost_usd_upper_bound'] is None else '$' + c['cost_usd_upper_bound']}",
             "Laws: " + ", ".join(f"{w['id']} ({w['origin']})" for w in summary["laws"]),
             f"Task origins: {', '.join(sorted(set(summary['task_origins'].values())))}; construction calls "
             f"already made: {summary['construction_calls']}"]
    lines += [f"  {n}: {a['reader']} / {a['recovery']}, {a['cells']} cells, repeats {a['repeats']}, "
              f"order blocks {a['order_blocks']}" for n, a in summary["arms"].items()]
    return "\n".join(lines)


def cmd_plan(args: argparse.Namespace) -> tuple[Any, str]:
    plan, _ = _planned(args)
    if args.out:
        write_json(Path(args.out), plan.data)
    return {"plan_digest": plan.digest, **plan.summary}, plan_text(plan.summary)


def _finish_run(run: Any) -> tuple[Any, str]:
    counts, m = run.manifest["counts"], run.manifest
    info = {"run_id": m["run_id"], "status": run.status, "counts": counts, "failures": m["failures"],
            "accounting": m["accounting"],
            "seal_digest": m["seal_digest"]}
    if not run.complete:
        code = "UNCERTAIN_CALL" if counts.get("uncertain") else "LIMIT_REACHED" if m["limit_reached"] \
            else "EXECUTION_FAILED"
        raise DreamLabError(code, "the run is incomplete and resumable", stage="execute", object_id=run.path.name,
                            details=info, remedy="Fix the cause, then use `dreamlab resume`. Unknown outcomes need "
                            "--retry-uncertain after reconciliation.")
    a = m["accounting"]
    return info, (f"Run complete: {a['logical_observations']} logical observations, "
                  f"{a['independent_observations']} independent reader observations, {a['external_calls']} external "
                  f"calls. Sealed {m['seal_digest'][:12]}.")


def _headline(analysis: Any) -> str:
    rows = [r for r in analysis.tables["frontier"] if r["row_type"] == "arm" and r["status"] == "complete"]
    lines = []
    for r in rows:
        shown = " or ".join("{" + ", ".join(s) + "}" for s in r["winners"][:3])
        more = f" (+{len(r['winners']) - 3} tied)" if len(r["winners"]) > 3 else ""
        lines.append(f"  {r['arm']} / {r['law']}: best {shown}{more} = {float(r['B']):.4g} [{r['label']}]")
    return "\n".join(lines)


def _report_after(run: Any, info: Any, text: str) -> tuple[Any, str]:
    analysis = api.analyze(run)
    path = api.report(analysis)
    info["report"] = "analysis/default/" + path.name
    return info, "\n".join([text, _headline(analysis), f"Report: {path}"])


def cmd_run(args: argparse.Namespace) -> tuple[Any, str]:
    plan, registry = _planned(args)
    _progress(f"running {plan.logical_observations} logical observations")
    run = api.run(plan, out=Path(args.out), adapters=registry, workers=args.workers)
    return _report_after(run, *_finish_run(run))


def cmd_resume(args: argparse.Namespace) -> tuple[Any, str]:
    run = api.resume(Path(args.run), adapters=_registry(args), workers=args.workers,
                     case_dir=Path(args.case) if args.case else None, retry_uncertain=args.retry_uncertain)
    return _report_after(run, *_finish_run(run))


def cmd_report(args: argparse.Namespace) -> tuple[Any, str]:
    run = api.load_run(Path(args.run))
    if args.partial and not run.complete:
        analysis = api.analyze(run, partial=True, name="partial")
        analysis.name = f"partial-{analysis.id[:8]}"
    else:
        analysis = api.load_analysis(run, args.analysis)
    path = api.report(analysis)
    return ({"report": str(path), "analysis": analysis.name, "status": "partial" if analysis.partial else "complete"},
            f"{_headline(analysis)}\nReport: {path}")


def cmd_reweight(args: argparse.Namespace) -> tuple[Any, str]:
    run = api.load_run(Path(args.run))
    laws = api.load_laws(Path(args.laws), normalize_counts=args.normalize_counts)
    analysis = api.reweight(run, laws, name=args.name, epsilon=args.epsilon)
    gains = {r["arm"]: str(r["gain"]) for r in analysis.tables.get("sensitivity", []) if r["row_type"] == "adaptation"}
    info = {"analysis": args.name, "analysis_id": analysis.id, "new_reader_calls": 0, "new_retrieval_calls": 0,
            "adaptation_gain": gains}
    lines = [f"Analysis {args.name}: 0 new reader calls, 0 new searches", _headline(analysis)]
    lines += [f"  {n}: knowing the workload in advance is worth {x}" for n, x in gains.items()]
    return info, "\n".join(lines)


def _split(text: str | None) -> list[str]:
    return [x for x in (text or "").split(",") if x]


def cmd_explain(args: argparse.Namespace) -> tuple[Any, str]:
    from .analysis.explain import resolve_arm
    run = api.load_run(Path(args.run))
    analysis = api.load_analysis(run, args.analysis)
    arm = resolve_arm(analysis, arm=args.arm, recovery=args.recovery)
    found = api.explain(analysis, target=_split(args.set), arm=arm, task=args.task, law=args.law,
                        versus=_split(args.versus) if args.versus is not None else None)
    info, text = found.to_json(), found.to_text()
    if args.show_content:
        case = api.load_case((run.path / run.manifest["case_ref"]).resolve())
        if case.manifest["manifest_digest"] != run.manifest["case_manifest_digest"]:
            raise DreamLabError("HASH_MISMATCH", "the local case differs from the one that was run", stage="explain")
        wanted = {m for o in info["operands"] for m in o["initial"]} | {
            m for o in info["operands"] for e in o.get("evidence", []) for m in e["final"]}
        content = {"memories": {m.id: m.text for m in case.memories if m.id in wanted},
                   "request": next((t.request for t in case.tasks if t.id == args.task), None)}
        info["private_content"] = content
        text += "\nPrivate content:\n" + "\n".join(f"  {k}: {v}" for k, v in content["memories"].items())  # type: ignore[union-attr]
    return info, text


def cmd_compare(args: argparse.Namespace) -> tuple[Any, str]:
    left, right = api.load_run(Path(args.left)), api.load_run(Path(args.right))
    out = api.compare(left, right, require_parity=args.parity,
                      id_map=read_json(Path(args.map)) if args.map else None)
    if args.parity:
        if not out["parity"]:
            raise DreamLabError("PARITY_MISMATCH", str(out["first_mismatch"]), stage="compare", details=out,
                                remedy="Inspect the first mismatch, or supply --map for different IDs.")
        return out, ("PARITY: the runs are semantically equivalent.\nChecked: " + "; ".join(out["checks"])
                     + f"\nTask origins: {out['origins']['left']} versus {out['origins']['right']}")
    lines = ["Differing axes: " + ("; ".join(out["differing_axes"]) or "none")]
    lines += [f"  {r['arm']} / {r['law']}: best {r['left_best']} versus {r['right_best']}" for r in out["best_values"]]
    return out, "\n".join(lines)


def cmd_export(args: argparse.Namespace) -> tuple[Any, str]:
    if not args.public:
        raise DreamLabError("SCHEMA_INVALID", "only redacted exports are supported", stage="export",
                            remedy="Pass --public. Private files already live in the run directory.")
    run = api.load_run(Path(args.run))
    out = api.export_public(api.load_analysis(run, args.analysis), Path(args.out), synthetic=args.synthetic)
    return ({"out": str(out), "anonymity_guaranteed": False},
            f"Public export: {out}\nText was removed, but structure and counts are not a guarantee of anonymity.")


def _method(text: str) -> tuple[str, list[str]]:
    arm, _, ids = text.partition(":")
    return arm, _split(ids)


def cmd_aggregate(args: argparse.Namespace) -> tuple[Any, str]:
    analyses = [api.load_analysis(api.load_run(Path(p)), args.analysis) for p in args.runs]
    out = api.aggregate(analyses, treatment=_method(args.treatment), baseline=_method(args.baseline), law=args.law,
                        seed=args.seed)
    interval = out["bootstrap_95"]
    return out, "\n".join([f"Mean paired difference {out['mean']} over {out['independent_groups']} independent group(s)",
                           "95% bootstrap interval: " + (f"{interval[0]:.4g} to {interval[1]:.4g}" if interval else
                                                         "unavailable"), *out["notes"]])


def cmd_schemas(args: argparse.Namespace) -> tuple[Any, str]:
    from .reporting.writers import write_schemas
    write_schemas(Path(args.out))
    return {"out": args.out}, f"Wrote JSON Schemas to {args.out}"


def _remote(p: argparse.ArgumentParser) -> None:
    p.add_argument("--provider", action="append", metavar="NAME=FILE", help="bind a provider configuration")
    p.add_argument("--allow-remote", action="store_true", help="permit configured non-loopback endpoints")


def _plan_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("case")
    p.add_argument("--design", required=True)
    p.add_argument("--max-cells", type=int)
    p.add_argument("--max-remote-calls", type=int)
    p.add_argument("--max-cost-usd")
    _remote(p)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dreamlab", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Handler, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text)
        p.add_argument("--json", action="store_true", help="machine-readable stdout")
        p.set_defaults(handler=handler)
        return p

    p = add("measure", cmd_measure, "start here: measure LoCoMo citation coverage offline")
    p.add_argument("--data", type=Path, help="local locomo10.json (default: bundled conv-26 evidence IDs)")
    p.add_argument("--sample", default="conv-26", help="conversation ID (default: conv-26)")
    p.add_argument("--sessions", type=int, default=6, help="include this many sessions from the start (default: 6)")
    p.add_argument("--budget", type=int, default=3, help="exact number of dialogue turns to keep (default: 3)")
    p = add("index", cmd_index, "inspect the LoCoMo dialogue available to Study 02")
    p.add_argument("--data", type=Path, help="full LoCoMo JSON file (default: work/locomo/locomo10.json)")
    p.add_argument("--sample", default="conv-26", help="conversation ID (default: conv-26)")
    p.add_argument("--sessions", type=int, help="stop after this session (default: all)")
    view = p.add_mutually_exclusive_group()
    view.add_argument("--turn", help="show an original turn, e.g. D4:3")
    view.add_argument("--search", help="show up to five matching turns")
    p = add("doctor", cmd_doctor, "check runtime capabilities")
    _remote(p)
    p = add("validate", cmd_validate, "check a draft, case or frozen directory")
    p.add_argument("case")
    p.add_argument("--accept-provisional", action="store_true")
    p = add("from-trace", cmd_from_trace, "construct an experiment from a conversation or tool trace")
    p.add_argument("source")
    p.add_argument("--session")
    p.add_argument("--through", required=True, help="inclusive checkpoint event ID, or `last`")
    p.add_argument("--builder", choices=("rules", "model"), default="rules")
    p.add_argument("--budget", required=True, help="N (exact items) or UNIT:MODE:N")
    p.add_argument("--out", required=True)
    p.add_argument("--draft-only", action="store_true")
    p.add_argument("--accept-provisional", action="store_true")
    p.add_argument("--single-task", action="store_true", help="permit one future, for diagnostics only")
    p.add_argument("--duplicates", choices=("collapse", "keep"), default="collapse")
    p.add_argument("--trust-assistant", action="store_true", help="treat assistant statements as sources")
    p.add_argument("--subjects", help="comma-separated subject filter")
    p.add_argument("--max-candidates", type=int, default=32)
    p.add_argument("--max-tasks", type=int, default=64)
    p.add_argument("--case-id")
    p.add_argument("--group-id")
    p.add_argument("--split", choices=("dev", "test", "exploratory"), default="exploratory")
    p.add_argument("--redact", help="redaction rules file")
    p.add_argument("--role-map", action="append", metavar="SOURCE=ROLE")
    p.add_argument("--domain", help="public domain description for the model builder")
    _remote(p)
    p = add("freeze", cmd_freeze, "compile an authored case or reviewed draft")
    p.add_argument("case")
    p.add_argument("--out", required=True)
    p.add_argument("--accept-provisional", action="store_true")
    p = add("plan", cmd_plan, "count an experiment without running it")
    _plan_args(p)
    p.add_argument("--out")
    p = add("run", cmd_run, "execute a design")
    _plan_args(p)
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--retain-content", action="store_true", help="store prompts and answers under private/")
    p = add("resume", cmd_resume, "continue outstanding work")
    p.add_argument("run")
    p.add_argument("--case", help="frozen case directory, if it moved")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--retry-uncertain", action="store_true", help="repeat calls whose outcome is unknown")
    _remote(p)
    p = add("report", cmd_report, "rebuild a report from sealed records")
    p.add_argument("run")
    p.add_argument("--analysis", default="default")
    p.add_argument("--partial", action="store_true", help="exploratory output for an incomplete run")
    p = add("reweight", cmd_reweight, "analyze new workloads without new calls")
    p.add_argument("run")
    p.add_argument("--laws", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--epsilon", default="0", help="practical indifference threshold")
    p.add_argument("--normalize-counts", action="store_true", help="turn integer counts into exact weights")
    p = add("explain", cmd_explain, "trace one result to its operands")
    p.add_argument("run")
    p.add_argument("--set", required=True, help="comma-separated memory IDs")
    p.add_argument("--versus", help="second set for a task-by-task contrast ledger")
    p.add_argument("--task")
    p.add_argument("--law")
    p.add_argument("--arm")
    p.add_argument("--recovery")
    p.add_argument("--analysis", default="default")
    p.add_argument("--show-content", action="store_true", help="include private text from the local case")
    p = add("compare", cmd_compare, "compare two runs")
    p.add_argument("left")
    p.add_argument("right")
    p.add_argument("--parity", action="store_true")
    p.add_argument("--map", help="explicit ID mapping file")
    p = add("export", cmd_export, "write a redacted, shareable report")
    p.add_argument("run")
    p.add_argument("--public", action="store_true")
    p.add_argument("--synthetic", action="store_true", help="label the export as made-up example data")
    p.add_argument("--out", required=True)
    p.add_argument("--analysis", default="default")
    p = add("aggregate", cmd_aggregate, "paired comparison across independent histories")
    p.add_argument("runs", nargs="+")
    p.add_argument("--treatment", required=True, metavar="ARM:IDS")
    p.add_argument("--baseline", required=True, metavar="ARM:IDS")
    p.add_argument("--law", required=True)
    p.add_argument("--analysis", default="default")
    p.add_argument("--seed", type=int, default=17)
    p = add("schemas", cmd_schemas, "write generated JSON Schemas")
    p.add_argument("--out", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        info, text = args.handler(args)
    except DreamLabError as exc:
        body = {"ok": False, "error": exc.to_json()}
        if args.json:
            print(json.dumps(body, ensure_ascii=False, sort_keys=True))
        else:
            print(f"error {exc.code}: {exc.message}", file=sys.stderr)
            for issue in exc.details[:20] if isinstance(exc.details, list) else []:
                print(f"  {json.dumps(issue, ensure_ascii=False)}", file=sys.stderr)
            if exc.remedy:
                print(f"  {exc.remedy}", file=sys.stderr)
        return exc.exit_code
    print(json.dumps({"ok": True, **info}, ensure_ascii=False, sort_keys=True) if args.json else text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
